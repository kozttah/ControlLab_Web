"""Stationary bench RPC, trusted session scope, and passive file round-trip."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import jsonschema
import pytest
from referencing import Registry, Resource

from control_lab.core.rpc import SUPPORTED_OPERATIONS, dispatch_rpc
from control_lab.core.rpc_support import RPC_API_VERSION
from control_lab.diagnostics import strict_json_loads

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = {
    f.name: strict_json_loads(f.read_text()) for f in (ROOT / "contracts/schemas").glob("*.json")
}
REGISTRY = Registry().with_resources(
    (doc["$id"], Resource.from_contents(doc)) for doc in SCHEMAS.values()
)
RESPONSE_VALIDATOR = jsonschema.Draft202012Validator(
    SCHEMAS["rpc_response.schema.json"], registry=REGISTRY
)


def problem(*, two_d=False, adaptive=False):
    states = [{"name": "x", "lower": -1, "upper": 1}]
    if two_d:
        states.append({"name": "y", "lower": -1, "upper": 1})
    return {
        "states": states,
        "actions": [{"name": "u", "lower": -1, "upper": 1}],
        "dynamics": ["u", "-y"] if two_d else ["u"],
        "target": {"lower": [0, 0] if two_d else [0], "upper": [0, 0] if two_d else [0]},
        "dt": 0.125,
        "grid": {
            "kind": "adaptive" if adaptive else "uniform",
            "points": [5, 5] if two_d else [17],
            "action_points": [3],
        },
        "model_revision": 12,
    }


def call(action, payload, *, project="scientific", revision=2, **kwargs):
    reply = dispatch_rpc(
        {
            "request_id": "req",
            "project_id": project,
            "project_revision": revision,
            "api_version": RPC_API_VERSION,
            "operation": action,
            "payload": payload,
            "options": {},
            "timeout_policy": {"hard_timeout_ms": 30000},
        },
        **kwargs,
    )
    RESPONSE_VALIDATOR.validate(reply)
    return reply


def solve(p=None, **kwargs):
    p = problem() if p is None else p
    return call("optimal_control.solve", {"problem": p}, **kwargs)


def simulate(sol, *, x=None, horizon=0.25, **kwargs):
    return call(
        "optimal_control.rollout",
        {
            "problem": sol["problem"],
            "solution_token": sol["solution_token"],
            "initial_state": [0.75] if x is None else x,
            "horizon": horizon,
        },
        **kwargs,
    )


def test_prepare_registry_default_and_normalized_hash():
    assert {
        "optimal_control.prepare",
        "optimal_control.solve",
        "optimal_control.rollout",
    } <= SUPPORTED_OPERATIONS
    reply = call("optimal_control.prepare", {"problem": problem()})
    assert reply["status"] == "success"
    data = reply["result"]
    assert data["cost_assurance"] == "time_minimum" and data["dynamics_is_affine_in_actions"]
    assert data["budget"]["nodes"] == 17 and data["budget"]["pairs"] == 51
    assert reply["provenance"]["model_revision"] == 12
    assert len(data["config_hash"]) == 64
    again = call("optimal_control.prepare", {"problem": data["problem"]})["result"]
    assert again["config_hash"] == data["config_hash"]
    old = call("worker.ping", {})
    assert old["status"] == "success"
    assert "optimal_control.solve" in old["result"]["supported_operations"]


def test_solve_rollout_reuses_memory_without_copying_nodal_values(monkeypatch):
    events = []
    data = solve(progress=events.append)["result"]
    assert data["status"] == data["policy_status"] == "converged"
    assert data["adaptive_status"] is None
    assert data["plot"] is None and data["nodes"] == 17 and data["actions"] == 3
    assert len(data["solution_token"]) == 48 and events[0]["kind"] == "policy"
    snapshot = data["workspace_snapshot"]
    assert snapshot["requires_recalculation"]
    assert not {"values", "policy", "solution_token"} & snapshot["result"].keys()

    def unexpected(*args, **kwargs):
        pytest.fail("Observation must not call solve_policy")

    monkeypatch.setattr("control_lab.core.rpc_optimal_control.solve_policy", unexpected)
    a = simulate(data)["result"]
    b = simulate(data, horizon=0.75)["result"]
    assert a["stop_reason"] == "simulation_horizon" and a["times"][-1] == 0.25
    assert b["stop_reason"] == "target_reached" and b["times"][-1] == 0.75
    assert a["states"] == b["states"][: len(a["states"])]
    assert len(b["actions"]) + 1 == len(b["times"])
    assert b["accumulated_cost"] == pytest.approx(0.75)
    assert b["actions"][0] == [-1]


def test_cache_replaces_rejects_every_wrong_identity_and_forged_values():
    data = solve()["result"]
    for kwargs in ({"project": "other"}, {"revision": 3}):
        reply = simulate(data, **kwargs)
        assert reply["error"]["code"] == "VALIDATION_ERROR"
        assert reply["error"]["parameters"]["requires_recalculation"]
    for field, new in (("model_revision", 13), ("dt", 0.25)):
        wrong = deepcopy(data)
        wrong["problem"][field] = new
        assert simulate(wrong)["error"]["parameters"]["field"] == "solution_token"
    wrong = deepcopy(data)
    wrong["solution_token"] = "a" * 48
    assert simulate(wrong)["status"] == "failure"
    forged = call(
        "optimal_control.rollout",
        {
            "problem": data["problem"],
            "solution_token": data["solution_token"],
            "initial_state": [0.75],
            "horizon": 1,
            "values": [0.0] * 17,
        },
    )
    assert forged["error"]["code"] == "VALIDATION_ERROR"
    second = solve()["result"]
    assert second["solution_token"] != data["solution_token"]
    assert simulate(data)["status"] == "failure"
    assert simulate(second)["status"] == "success"


def test_validation_budget_cancellation_and_no_convergence_claim():
    p = problem()
    p["dynamics"] = ["__import__('os')"]
    assert solve(p)["error"]["parameters"]["field"] == "dynamics[0]"
    data = solve()["result"]
    cancelled = solve(cancel_check=lambda: True)
    assert cancelled["error"]["code"] == "CANCELLED"
    assert simulate(data)["status"] == "failure"
    cancelled_rollout = simulate(solve()["result"], cancel_check=lambda: True)
    assert cancelled_rollout["status"] == "inconclusive"
    assert cancelled_rollout["result"]["stop_reason"] == "cancelled"
    assert simulate(solve()["result"], horizon=1e8)["error"]["code"] == "RESOURCE_LIMIT"
    assert simulate(solve()["result"], x=[True])["error"]["code"] == "VALIDATION_ERROR"
    assert (
        simulate(solve()["result"], x=[1.25])["result"]["stop_reason"]
        == "initial_state_outside_domain"
    )
    p = problem()
    p["options"] = {"max_value_iterations": 1}
    reply = solve(p)
    assert reply["status"] == "inconclusive"
    assert reply["result"]["status"] == "partial"
    assert reply["result"]["policy_status"] == "value_iteration_limit"
    assert reply["result"]["solution_token"] is None


def test_plot_adaptive_and_substatus():
    p = problem(two_d=True, adaptive=True)
    p["options"] = {"max_refinements": 0, "adaptive_tolerance": 0.00001}
    events = []
    reply = solve(p, progress=events.append)
    r = reply["result"]
    assert r["policy_status"] == "converged"
    assert r["adaptive_status"] == "refinement_limit" and r["status"] == "partial"
    assert r["solution_token"] is not None
    assert events[-1]["kind"] == "adaptive"
    assert r["adaptive_history"][-1]["sampled_defect"] > 0.00001
    plot = r["plot"]
    assert len(plot["values"]) == len(plot["y"])
    assert all(len(row) == len(plot["x"]) for row in plot["values"])
    assert all(0 <= z <= 1 for row in plot["values"] for z in row)
    assert plot["interpolation"] == "mesh_linear"
    assert plot["mesh"]["triangles"] and len(plot["mesh"]["nodes"]) == r["nodes"]
    samples = plot["mesh"]["values"]
    assert len(samples) == r["nodes"] and all(0 <= v <= 1 for v in samples)
    target = plot["mesh"]["nodes"].index([0.0, 0.0])
    assert samples[target] == 0.0
    observed = simulate(r, x=[0, 0])
    assert observed["result"]["stop_reason"] == "target_reached"
    assert observed["diagnostics"]["adaptive_status"] == "refinement_limit"
    assert "adaptive_indicator_not_met" in observed["result"]["warnings"]


def test_plot_labels_bounded_sampling_and_keeps_policy_unchanged(monkeypatch):
    from control_lab.core import rpc_optimal_control

    for adaptive in (False, True):
        p = problem(two_d=True, adaptive=adaptive)
        p["options"] = {"max_refinements": 0}
        prev = solve(p)["result"]
        assert prev["plot"]["interpolation"] == "mesh_linear"
        with monkeypatch.context() as m:
            m.setattr(rpc_optimal_control, "_MAX_PLOT_AXIS", 7 if adaptive else 3)
            m.setattr(rpc_optimal_control, "_MAX_MESH_NODES", 3)
            bounded = solve(p)["result"]
        assert bounded["plot"]["mesh"] is None
        assert bounded["plot"]["interpolation"] == "sampled"
        count = 7 if adaptive else 3
        assert len(bounded["plot"]["x"]) == len(bounded["plot"]["y"]) == count
        assert bounded["plot"]["x"][0] == prev["plot"]["x"][0]
        assert bounded["plot"]["x"][-1] == prev["plot"]["x"][-1]
        for key in ("nodes", "policy_status", "residual", "workspace_snapshot"):
            assert bounded[key] == prev[key]


def test_ctrlab_extension_roundtrip_and_lightweight():
    data = solve()["result"]
    snapshot = data["workspace_snapshot"]
    for light in (False, True):
        out = call(
            "io.export_ctrlab",
            {
                "project": {},
                "optimal_control": snapshot,
                "optimal_control_config_only": light,
            },
        )
        files = out["result"]
        reply = call("io.import_ctrlab", {"bytes_base64": files["bytes_base64"]})
        loaded = reply["result"]["optimal_control"]
        assert loaded["problem"] == snapshot["problem"]
        assert loaded["requires_recalculation"] is True
        assert ("result" in loaded) is not light
        assert "solution_token" not in loaded
        assert not reply["result"]["code_executed"]
    plain = call("io.export_ctrlab", {"project": {}})["result"]
    loaded = call("io.import_ctrlab", {"bytes_base64": plain["bytes_base64"]})["result"]
    assert "optimal_control" not in loaded


def test_payload_schema_separates_stationary_solve_and_observation():
    schema = jsonschema.Draft202012Validator(SCHEMAS["rpc_request.schema.json"], registry=REGISTRY)
    envelope = {
        "request_id": "req",
        "project_id": "scientific",
        "project_revision": 2,
        "api_version": RPC_API_VERSION,
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 30_000},
        "operation": "optimal_control.solve",
        "payload": {"problem": problem()},
    }
    schema.validate(envelope)
    envelope["payload"]["horizon"] = 0.75
    assert not schema.is_valid(envelope)
    envelope["operation"] = "optimal_control.rollout"
    envelope["payload"].update(solution_token="a" * 48, initial_state=[0.75], step=0.1)
    schema.validate(envelope)
    envelope["payload"]["values"] = [0.0, 1.0]
    assert not schema.is_valid(envelope)


def test_bounded_history_preserves_level_changes_and_terminal_iteration():
    from control_lab.core.rpc_optimal_control import _bounded_history

    history = [{"level": i // 1000, "i": i} for i in range(9000)]
    short = _bounded_history(history)
    assert len(short) <= 512 and len(short) > 480
    assert short[0] == history[0] and short[-1] == history[-1]
    indices = {row["i"] for row in short}
    assert all(k - 1 in indices and k in indices for k in range(1000, 9000, 1000))


def test_value_view_reuses_solution_and_rejects_invalid_scope():
    data = solve(problem(two_d=True))["result"]
    payload = {
        "problem": data["problem"],
        "solution_token": data["solution_token"],
        "axes": [0, 1],
        "mode": "section",
        "fixed_state": [0.0, 0.0],
    }
    operation = "optimal_control.value_view"
    reply = call(operation, payload)
    assert reply["status"] == "success"
    view = reply["result"]
    assert view["axes"] == [0, 1]
    assert view["mode"] == "section"
    assert len(view["plot"]["values"]) == len(view["plot"]["y"])
    assert call(operation, payload, project="other")["error"]["parameters"][
        "requires_recalculation"
    ]
    for key, value in (
        ("axes", [0, 0]),
        ("axes", [False, 1]),
        ("axes", [0, 2]),
        ("mode", "unknown"),
        ("fixed_state", [0.0]),
        ("fixed_state", [0.0, 2.0]),
    ):
        result = call(operation, {**payload, key: value})
        assert result["error"]["code"] == "VALIDATION_ERROR"
    assert call(operation, {**payload, "mode": "projection"})["result"]["mode"] == "projection"
    assert simulate(data, x=[0.5, 0.0])["status"] == "success"
