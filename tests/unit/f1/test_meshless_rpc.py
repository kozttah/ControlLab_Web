"""Meshless RPC validation, trajectory/summary separation, and passive replay."""

import itertools
import sys
from types import ModuleType

import pytest

from control_lab.core.rpc import dispatch_rpc

PREFIX = "optimal_control.meshless_"


def request(operation, payload, **callbacks):
    return dispatch_rpc(
        {
            "request_id": "rpc",
            "project_id": "p5",
            "project_revision": 0,
            "api_version": "1.0",
            "operation": operation,
            "payload": payload,
            "options": {},
            "timeout_policy": {"hard_timeout_ms": 30000},
        },
        **callbacks,
    )


def problem(n=6):
    return {
        "mode": "meshless",
        "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(n)],
        "actions": [{"name": "u", "lower": -1, "upper": 1}],
        "dynamics": ["u", *["0"] * (n - 1)],
        "target": {"lower": [-0.1] * n, "upper": [0.1] * n},
        "dt": 0.1,
        "test_battery": {
            "initial_states": [[0.5] * n, [-0.5] * n],
            "arrival_timeout": 2,
            "post_contact_window": 1,
        },
    }


@pytest.mark.parametrize("n", [5, 6, 12, 20, 21])
def test_prepare(n):
    p = problem(n)
    output = request(PREFIX + "prepare", {"problem": p})
    if n in (5, 21):
        assert output["error"]["code"] == "VALIDATION_ERROR"
        return
    assert output["status"] == "success"
    config = output["result"]
    assert not config["budget"]["use_gauss_newton"]
    assert config["budget"]["critic_parameters"] == (n + 1) * 32 + 33 * 32 + 33
    p["use_gauss_newton"] = True
    changed = request(PREFIX + "prepare", {"problem": p})["result"]
    assert changed["config_hash"] != config["config_hash"]
    assert (
        changed["budget"]["estimated_dynamics_evaluations"]
        > (config["budget"]["estimated_dynamics_evaluations"])
    )


def test_budget_refusal_precedes_model_import():
    p = problem(20)
    p["test_battery"]["post_contact_window"] = 900
    result = request(PREFIX + "train", {"problem": p})
    assert result["error"]["code"] == "RESOURCE_LIMIT"


@pytest.fixture
def stub_train(monkeypatch):
    backend = ModuleType("control_lab.optimization.optimal_control.meshless_gpi")

    def run(problem, _actor, *, progress, cancelled):
        return {
            "status": "completed_without_issues",
            "runs": [
                {"reason": "observation_complete", "stayed": True, "times": [0.0]}
                for _ in problem.test_battery.initial_states
            ],
        }

    def train(p, *, progress, cancelled):
        def network(hidden, outputs):
            widths = (len(p.states), *hidden, outputs)
            dims = list(itertools.pairwise(widths))
            return {
                "weights": [[[0] * b for _ in range(a)] for a, b in dims],
                "biases": [[0] * b for _, b in dims],
            }

        if progress:
            progress({"kind": "meshless_train", "completed": 1, "total": 1})
        return {
            "actor": network(p.actor_hidden_layers, len(p.actions)),
            "critic": network(p.critic_hidden_layers, 1),
            "diagnostic": run(p, None, progress=progress, cancelled=cancelled),
        }

    backend.meshless_actor = lambda _p, weights: weights
    backend.train_meshless_gpi = train
    backend.diagnose_meshless_actor = run
    monkeypatch.setitem(sys.modules, backend.__name__, backend)


@pytest.mark.parametrize("custom", [False, True])
def test_train_reopen_and_diagnose(stub_train, custom):
    p = problem()
    if custom:
        p.update(actor_hidden_layers=[16, 8, 4], critic_hidden_layers=[128])
    updates = []
    r = request(PREFIX + "train", {"problem": p}, progress=updates.append)
    assert r["status"] == "warning" and updates
    data = r["result"]
    assert data["diagnostic"]["runs"][0]["times"] == [0.0]
    snapshot = data["workspace_snapshot"]
    assert "times" not in snapshot["diagnostic"]["runs"][0]
    exported = request("io.export_ctrlab", {"project": {}, "meshless_control": snapshot})
    imported = request("io.import_ctrlab", {"bytes_base64": exported["result"]["bytes_base64"]})
    assert imported["result"]["meshless_control"] == snapshot
    p["test_battery"]["post_contact_window"] += 1
    redo = request(PREFIX + "diagnose", {"problem": p, "weights": data["weights"]})["result"]
    assert redo["weights_hash"] == data["weights_hash"]
    assert redo["diagnostic_hash"] != data["diagnostic_hash"]
    p["actor_hidden_layers"] = [1]
    stale = request(PREFIX + "diagnose", {"problem": p, "weights": data["weights"]})
    assert stale["error"]["code"] == "VALIDATION_ERROR"


def test_already_cancelled(stub_train):
    r = request(PREFIX + "train", {"problem": problem()}, cancel_check=lambda: True)
    assert r["error"]["code"] == "CANCELLED"


def test_signed_zero_survives_browser_json_roundtrip(stub_train):
    p = problem()
    data = request(PREFIX + "train", {"problem": p})["result"]
    weights = data["weights"]
    weights["actor"]["biases"][0][0] = -0.0
    returned = request(PREFIX + "diagnose", {"problem": p, "weights": weights})
    assert returned["result"]["weights_hash"] == data["weights_hash"]


def test_preview_counts_and_memory_follow_topology():
    p = problem()
    pre = request(PREFIX + "prepare", {"problem": p})["result"]
    p.update(actor_hidden_layers=[16, 8, 4], critic_hidden_layers=[128, 8])
    changed = request(PREFIX + "prepare", {"problem": p})["result"]
    assert changed["config_hash"] != pre["config_hash"]
    assert changed["problem"]["actor_hidden_layers"] == [16, 8, 4]
    assert changed["problem"]["critic_hidden_layers"] == [128, 8]
    budget = changed["budget"]
    assert budget["actor_parameters"] == 7 * 16 + 17 * 8 + 9 * 4 + 5
    assert budget["critic_parameters"] == 7 * 128 + 129 * 8 + 9
    assert budget["estimated_bytes"] > pre["budget"]["estimated_bytes"]
    assert (
        budget["estimated_dynamics_evaluations"] == pre["budget"]["estimated_dynamics_evaluations"]
    )


@pytest.mark.parametrize("field", ["actor_hidden_layers", "critic_hidden_layers"])
def test_preview_rejects_equality_of_points_and_parameters(field):
    p = problem()
    p.update(actor_hidden_layers=[1], critic_hidden_layers=[1])
    p[field] = [16]  # 16 * 7 + 17 * 1 == 129.
    p["training"] = {"points": 129}
    result = request(PREFIX + "prepare", {"problem": p})
    assert result["error"]["code"] == "VALIDATION_ERROR"
    assert result["error"]["parameters"]["field"] == "training.points"


def test_enumeration_is_diagnostic_only_and_budgeted():
    p = problem()
    pre = request(PREFIX + "prepare", {"problem": p})["result"]
    p["test_battery"].update(action_selection="actor", action_points=5)
    actor = request(PREFIX + "prepare", {"problem": p})["result"]
    assert actor == pre
    p["test_battery"]["action_selection"] = "enumeration"
    p["test_battery"]["arrival_timeout"] = 2.05
    p["test_battery"]["post_contact_window"] = 1.05
    enum = request(PREFIX + "prepare", {"problem": p})["result"]
    assert enum["config_hash"] == pre["config_hash"]
    assert enum["budget"]["diagnostic_joint_actions"] == 5
    assert enum["budget"]["estimated_diagnostic_candidate_evaluations"] == 2 * (21 + 11) * 5
    assert (
        enum["budget"]["estimated_dynamics_evaluations"]
        > pre["budget"]["estimated_dynamics_evaluations"]
    )


@pytest.mark.parametrize("points", [4, "5", 5.0, False, 7])
def test_malformed_battery_action_points(points):
    p = problem()
    p["test_battery"].update(action_selection="enumeration", action_points=points)
    result = request(PREFIX + "prepare", {"problem": p})
    assert result["error"]["code"] == "VALIDATION_ERROR"


def test_joint_action_cap_before_training():
    p = problem()
    p["actions"] += [dict(name=f"u{i}", lower=-1, upper=1) for i in range(3)]
    p["test_battery"].update(action_selection="enumeration", action_points=3)
    result = request(PREFIX + "prepare", {"problem": p})
    assert result["result"]["budget"]["diagnostic_joint_actions"] == 81
    p["test_battery"]["action_points"] = 5
    result = request(PREFIX + "train", {"problem": p})
    assert result["error"]["code"] == "RESOURCE_LIMIT"


def test_enum_diagnoses_frozen_critic_without_actor_then_reopens(stub_train):
    def enumerate_policy(problem, actor, critic, *, progress, cancelled):
        assert actor is None and critic["weights"]
        assert problem.test_battery.action_points == 3
        return {
            "status": "completed_with_issues",
            "runs": [
                {"reason": "no_admissible_action", "stayed": False}
                for _ in problem.test_battery.initial_states
            ],
        }

    sys.modules[
        "control_lab.optimization.optimal_control.meshless_gpi"
    ].diagnose_meshless_policy = enumerate_policy
    p = problem()
    data = request(PREFIX + "train", {"problem": p})["result"]
    p["test_battery"]["action_selection"] = "enumeration"
    enum = request(PREFIX + "diagnose", {"problem": p, "weights": data["weights"]})["result"]
    assert enum["weights_hash"] == data["weights_hash"]
    assert enum["diagnostic_hash"] != data["diagnostic_hash"]
    assert enum["diagnostic"]["runs"][0]["reason"] == "no_admissible_action"
    snapshot = enum["workspace_snapshot"]
    exported = request("io.export_ctrlab", {"project": {}, "meshless_control": snapshot})
    imported = request("io.import_ctrlab", {"bytes_base64": exported["result"]["bytes_base64"]})
    assert imported["result"]["meshless_control"] == snapshot


def test_post_training_view_and_rollout_use_snapshot_without_retraining():
    from copy import deepcopy

    from control_lab.core.meshless import MeshlessProblem

    p = problem()
    p.update(actor_hidden_layers=[4], critic_hidden_layers=[4])
    obj = MeshlessProblem.from_dict(p)

    def network(hidden, outputs):
        dims = list(itertools.pairwise((len(obj.states), *hidden, outputs)))
        return {
            "weights": [[[0] * b for _ in range(a)] for a, b in dims],
            "biases": [[0] * b for _, b in dims],
        }

    weights = {
        "synthesis_hash": obj.synthesis_hash,
        "actor": network(obj.actor_hidden_layers, 1),
        "critic": network(obj.critic_hidden_layers, 1),
    }
    before = deepcopy(weights)
    payload = {
        "problem": p,
        "weights": weights,
        "axes": [0, 2],
        "mode": "section",
        "fixed_state": [0.0] * 6,
    }
    view = request(PREFIX + "value_view", payload)
    assert view["status"] == "warning", view
    assert view["result"]["axes"] == [0, 2]
    assert view["result"]["mode"] == "section"
    invalid = request(PREFIX + "value_view", {**payload, "axes": [2, 2]})
    assert invalid["error"]["code"] == "VALIDATION_ERROR"
    stale = request(
        PREFIX + "value_view", {**payload, "weights": {**weights, "synthesis_hash": "bad"}}
    )
    assert stale["error"]["code"] == "VALIDATION_ERROR"
    rollout = request(
        PREFIX + "rollout",
        {
            "problem": p,
            "weights": weights,
            "initial_state": [0.5] * 6,
        },
    )
    assert rollout["status"] == "warning", rollout
    assert rollout["result"]["trajectory"]["states"][0] == [0.5] * 6
    assert rollout["result"]["weights_hash"]
    assert weights == before
    invalid = request(
        PREFIX + "rollout",
        {
            "problem": p,
            "weights": weights,
            "initial_state": [2.0] * 6,
        },
    )
    assert invalid["error"]["code"] == "VALIDATION_ERROR"


def test_post_training_rollout_optional_absolute_horizon():
    from control_lab.core.meshless import MeshlessProblem

    p = problem()
    p["dynamics"] = ["0"] * 6
    parsed = MeshlessProblem.from_dict(p)

    def network(hidden, outputs):
        dims = list(itertools.pairwise((6, *hidden, outputs)))
        return {
            "weights": [[[0.0] * b for _ in range(a)] for a, b in dims],
            "biases": [[0.0] * b for _, b in dims],
        }

    weights = {
        "synthesis_hash": parsed.synthesis_hash,
        "actor": network(parsed.actor_hidden_layers, 1),
        "critic": network(parsed.critic_hidden_layers, 1),
    }
    body = {"problem": p, "weights": weights, "initial_state": [0.3] * 6}
    baseline = request(PREFIX + "rollout", body)
    assert baseline["status"] in ("success", "warning"), baseline
    assert baseline["result"]["trajectory"]["reason"] == "arrival_timeout"
    custom = request(PREFIX + "rollout", {**body, "horizon": 0.25})
    assert custom["status"] in ("success", "warning"), custom
    result = custom["result"]
    assert result["weights_hash"] == baseline["result"]["weights_hash"]
    assert result["trajectory"]["times"] == [0.0, 0.1, 0.2, 0.25]
    assert result["trajectory"]["reason"] == "simulation_horizon"
    for value in (0, -1, True, "1", None):
        invalid = request(PREFIX + "rollout", {**body, "horizon": value})
        assert invalid["error"]["code"] == "VALIDATION_ERROR", invalid
    too_long = request(PREFIX + "rollout", {**body, "horizon": 410})
    assert too_long["error"]["code"] == "RESOURCE_LIMIT", too_long
