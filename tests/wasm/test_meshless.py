"""Meshless budget and nonlinear profiles on the real Pyodide RPC Worker."""

import math

import pytest


def meshless_problem(n, gn, profile):
    """A coupled, damped nonlinear ring with one bounded actuator."""
    return {
        "mode": "meshless",
        "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(n)],
        "actions": [{"name": "u", "lower": -1, "upper": 1}],
        "dynamics": [f"-x{i} + 0.2*sin(x{(i + 1) % n}) + 0.1*u" for i in range(n)],
        "target": {"lower": [-0.15] * n, "upper": [0.15] * n},
        "dt": 0.1,
        "profile": profile,
        "use_gauss_newton": gn,
        "training": {"points": 2000, "updates": 2, "warmup": 0, "validation_points": 64},
        "test_battery": {
            "initial_states": [[0.45] * n, [-0.55] * n],
            "arrival_timeout": 3,
            "post_contact_window": 0.5,
        },
    }


def meshless_request(mode, problem):
    tag = f"{problem['profile']}-{len(problem['states'])}-{problem['use_gauss_newton']}"
    return {
        "request_id": f"f9-meshless-{tag}-{mode}",
        "project_id": f"f9-meshless-{tag}",
        "project_revision": 0,
        "api_version": "1.0",
        "operation": f"optimal_control.meshless_{mode}",
        "payload": {"problem": problem},
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 120_000},
    }


@pytest.mark.parametrize("n", [6, 12, 20])
@pytest.mark.parametrize(("gn", "profile"), [(False, "mobile"), (True, "desktop")])
def test_real_meshless_worker_profiles(browser_harness, n, gn, profile):
    h = browser_harness
    h.page.set_viewport_size({"width": 390 if profile == "mobile" else 1180, "height": 850})
    p = meshless_problem(n, gn, profile)
    prepared = h.rpc(meshless_request("prepare", p))
    assert prepared["status"] == "success", prepared
    plan = prepared["result"]["budget"]
    assert plan["profile"] == profile and plan["use_gauss_newton"] is gn
    assert plan["critic_parameters"] == (n + 1) * 32 + 33 * 32 + 33
    assert 0 < plan["estimated_bytes"] < (64 if profile == "mobile" else 256) * 1024**2
    alternate = h.rpc(meshless_request("prepare", {**p, "use_gauss_newton": not gn}))
    costs = [plan, alternate["result"]["budget"]]
    costs.sort(key=lambda x: x["use_gauss_newton"])
    assert costs[0]["estimated_dynamics_evaluations"] < costs[1]["estimated_dynamics_evaluations"]
    response = h.rpc(meshless_request("train", p))
    assert response["status"] == "warning", response
    result = response["result"]
    assert result["weights_hash"] == result["weights"]["weights_hash"]
    assert result["history"]
    if not gn:
        assert all(row.get("gn_accepted", 0) == 0 for row in result["history"])
    diag = result["diagnostic"]
    assert diag["status"].startswith("completed_") and len(diag["runs"]) == 2
    for run in diag["runs"]:
        assert len(run["times"]) >= 2
        assert all(math.isfinite(t) for t in run["times"])
    h.record(
        f"meshless-{n}d-{profile}-gn-{gn}", {"budget": plan, "diagnostic_status": diag["status"]}
    )


def test_meshless_refusal_is_memory_specific(browser_harness):
    p = meshless_problem(20, False, "mobile")
    p["training"].update(points=4096, batch_size=512)
    p["test_battery"].update(
        initial_states=[[0.2 + i / 100] * 20 for i in range(32)],
        arrival_timeout=34,
        post_contact_window=1,
        substeps=1,
    )
    for mode in ("prepare", "train"):
        response = browser_harness.rpc(meshless_request(mode, p))
        assert response["error"]["code"] == "RESOURCE_LIMIT", response
        params = response["error"]["parameters"]
        assert params["estimated_bytes"] > params["max_bytes"] == 64 * 1024**2
        assert params["trace_points"] <= params["max_trace_points"]
        assert params["estimated_dynamics_evaluations"] <= params["max_dynamics_evaluations"]
    assert (
        browser_harness.rpc(meshless_request("prepare", {**p, "profile": "desktop"}))["status"]
        == "success"
    )


def _actor_at_knots(knots):
    """Build scalar logit spline in the first coordinate of [-1, 1]^6."""
    w0, w1, w2 = (
        [[0.0] * 32 for _ in range(6)],
        [[0.0] * 32 for _ in range(32)],
        [[0.0] for _ in range(32)],
    )
    b0, b1 = [0.0] * 32, [0.0] * 32
    ys = [math.atanh(u) for _, u in knots]
    incoming = 0.0
    for i, ((x, _), (next_x, _)) in enumerate(zip(knots, knots[1:])):
        slope = (ys[i + 1] - ys[i]) / (next_x - x)
        w0[0][i], b0[i], w1[i][i], w2[i][0] = 1.0, -x, 1.0, slope - incoming
        incoming = slope
    return {"weights": [w0, w1, w2], "biases": [b0, b1, [ys[0]]]}


@pytest.mark.parametrize("case", ["exit_return", "no_arrival", "domain_exit"])
def test_real_meshless_bad_policies(browser_harness, case):
    p = meshless_problem(6, False, "desktop")
    p.update(dynamics=["u", "0", "0", "0", "0", "0"], dt=1)
    p["target"] = {"lower": [-0.05] * 6, "upper": [0.05] * 6}
    start = 0.9 if case == "domain_exit" else 0.3
    p["test_battery"].update(
        initial_states=[[start, marker, 0, 0, 0, 0] for marker in [0, 0.02]],
        arrival_timeout=1,
        post_contact_window=2,
    )
    if case == "exit_return":
        actor = _actor_at_knots([(0.01, 0.08), (0.09, -0.08), (0.3, -0.29)])
    else:
        actor = _actor_at_knots([(0, 0.25 if case == "domain_exit" else 0)])
    critic = _actor_at_knots([(0, 0)])
    critic["biases"][-1][0] = 20
    if case == "domain_exit":
        assert start + 0.25 > 1
        # Invalid fixed action has Bellman target 1 at both initial states.
        # The fitted constant critic is sigmoid(20), near that sentinel.
        defect = 1 - 1 / (1 + math.exp(-20))
        assert 0 < defect < 3e-9

    h = browser_harness
    pre = h.rpc(meshless_request("prepare", p))
    req = meshless_request("diagnose", p)
    req["payload"]["weights"] = {
        "synthesis_hash": pre["result"]["config_hash"],
        "actor": actor,
        "critic": critic,
    }
    response = h.rpc(req)
    assert response["status"] == "warning", response
    diag = response["result"]["diagnostic"]
    assert diag["status"] == "completed_with_issues"
    assert len(diag["runs"]) == 2
    for row in diag["runs"]:
        if case == "exit_return":
            assert row["reached"] and row["window_completed"]
            assert row["exits"] == row["returns"] == 1
            assert row["final_in_target"] and not row["uninterrupted"]
            assert row["arrival_cost"] == row["arrival_time"] == 1
        else:
            assert row["reason"] == ("arrival_timeout" if case == "no_arrival" else case)
            assert not row["reached"] and not row["window_completed"]


def test_real_meshless_paired_gn(browser_harness):
    h = browser_harness
    paired = {}
    for gn in (False, True):
        p = meshless_problem(6, gn, "desktop")
        p["training"]["seed"] = 73
        response = h.rpc(meshless_request("train", p))
        assert response["status"] == "warning", response
        result = response["result"]
        diag = result["diagnostic"]
        assert diag["status"].startswith("completed_")
        assert result["problem"]["training"]["seed"] == 73
        assert [run["initial_state"] for run in diag["runs"]] == p["test_battery"]["initial_states"]
        paired[str(gn)] = {
            key: diag[key] for key in ("arrived", "windows_completed", "uninterrupted")
        }
        paired[str(gn)]["gn_accepted"] = sum(row["gn_accepted"] for row in result["history"])
    assert paired["False"]["gn_accepted"] == 0
    h.record("meshless-6d-paired-seed-73", paired)


def test_custom_actor_exact_multilayer_action_in_real_worker(browser_harness):
    """The real actor uses all configured layers, the fixed tanh and box scaling."""
    p = meshless_problem(6, False, "desktop")
    p.update(
        dynamics=["u", "0", "0", "0", "0", "0"],
        actions=[{"name": "u", "lower": -2, "upper": 1}],
        actor_hidden_layers=[2, 3, 2],
        critic_hidden_layers=[1],
        dt=0.5,
    )
    p["test_battery"].update(
        initial_states=[[0.3, 0, 0, 0, 0, 0], [0.4, 0, 0, 0, 0, 0.02]],
        arrival_timeout=1,
    )
    h = browser_harness
    pre = h.rpc(meshless_request("prepare", p))
    assert pre["status"] == "success", pre
    plan = pre["result"]["budget"]
    assert (plan["actor_parameters"], plan["critic_parameters"]) == (14 + 9 + 8 + 3, 9)
    req = meshless_request("diagnose", p)
    req["payload"]["weights"] = {
        "synthesis_hash": pre["result"]["config_hash"],
        "actor": {
            "weights": [
                [[1, -1]] + [[0, 0]] * 5,
                [[2, 0, 0], [0, 0, 0]],
                [[1, 0], [0, 0], [0, 0]],
                [[1], [0]],
            ],
            "biases": [[0.4, 0], [-0.8, 0, 0], [-0.2, 0], [0.1]],
        },
        "critic": {"weights": [[[0]] * 6, [[0]]], "biases": [[0], [0]]},
    }
    response = h.rpc(req)
    assert response["status"] == "warning", response
    runs = response["result"]["diagnostic"]["runs"]
    assert len(runs) == 2
    for run, x0 in zip(runs, (0.3, 0.4), strict=True):
        # On these samples the logit is exactly 2*x0 - 0.1 by direct algebra.
        # The input box is [-2, 1]; the plant is an integrator with held input.
        u = -0.5 + 1.5 * math.tanh(2 * x0 - 0.1)
        assert run["actions"][0] == pytest.approx([u], rel=1e-12, abs=1e-12)
        assert run["states"][1][0] == pytest.approx(x0 + 0.5 * u, rel=1e-12, abs=1e-12)


@pytest.mark.parametrize("levels", [3, 5])
def test_enumeration_analytic_actions_before_and_after_contact(browser_harness, levels):
    """Distinguish both grids from a fixed actor without training either network."""
    p = meshless_problem(6, False, "desktop")
    p.update(dynamics=["u", "0", "0", "0", "0", "0"], dt=1)
    p["actions"] = [{"name": "u", "lower": -0.2, "upper": 0.4}]
    p["target"] = {"lower": [-0.075] * 6, "upper": [0.075] * 6}
    p["test_battery"].update(
        initial_states=[[0.45, marker, 0, 0, 0, 0] for marker in [0, 0.02]],
        arrival_timeout=4,
        post_contact_window=1,
        action_selection="enumeration",
        action_points=levels,
    )
    h = browser_harness
    prepared = h.rpc(meshless_request("prepare", p))
    assert prepared["status"] == "success", prepared
    response = meshless_request("diagnose", p)
    response["payload"]["weights"] = {
        "synthesis_hash": prepared["result"]["config_hash"],
        "actor": _actor_at_knots([(0, 0)]),
        "critic": _actor_at_knots([(-1, math.tanh(-1)), (1, math.tanh(1))]),
    }
    reply = h.rpc(response)
    assert reply["status"] == "warning", reply
    # Monotone critic and ell=1 make the least admissible successor uniquely
    # best unless a candidate hits the target. With 5 nodes, the post-contact
    # command -0.05 reaches 0; with 3 nodes no command keeps the state inside.
    for run in reply["result"]["diagnostic"]["runs"]:
        commands = [row[0] for row in run["actions"]]
        assert commands == pytest.approx([-0.2, -0.2, -0.2 if levels == 3 else -0.05])
        assert run["arrival_time"] == run["arrival_cost"] == 2
        assert run["window_completed"]
        assert run["uninterrupted"] is (levels == 5)


def test_enumeration_reports_empty_admissible_set(browser_harness):
    p = meshless_problem(6, False, "desktop")
    p.update(dynamics=["1.5+u", "0", "0", "0", "0", "0"], dt=1)
    p["actions"] = [{"name": "u", "lower": -0.2, "upper": 0.4}]
    p["test_battery"].update(
        initial_states=[[0.6, marker, 0, 0, 0, 0] for marker in [0, 0.02]],
        action_selection="enumeration",
        action_points=3,
    )
    h = browser_harness
    prepared = h.rpc(meshless_request("prepare", p))
    assert prepared["status"] == "success", prepared
    response = meshless_request("diagnose", p)
    response["payload"]["weights"] = {
        "synthesis_hash": prepared["result"]["config_hash"],
        "actor": _actor_at_knots([(0, 0)]),
        "critic": _actor_at_knots([(0, 0)]),
    }
    reply = h.rpc(response)
    assert reply["status"] == "warning", reply
    diagnostic = reply["result"]["diagnostic"]
    assert diagnostic["status"] == "completed_with_issues"
    for run in diagnostic["runs"]:
        assert run["reason"] == "no_admissible_action"
        assert not run["reached"]
        assert run["actions"] == []


def test_enumeration_real_worker_joint_action_cap(browser_harness):
    p = meshless_problem(6, False, "desktop")
    p["actions"] += [{"name": f"u{i}", "lower": -1, "upper": 1} for i in range(2, 5)]
    p["test_battery"].update(action_selection="enumeration", action_points=3)
    response = browser_harness.rpc(meshless_request("prepare", p))
    assert response["status"] == "success", response
    plan = response["result"]["budget"]
    assert plan["diagnostic_joint_actions"] == 81
    assert plan["estimated_diagnostic_candidate_evaluations"] >= 2 * 81
    p["test_battery"]["action_points"] = 5
    response = browser_harness.rpc(meshless_request("prepare", p))
    assert response["error"]["code"] == "RESOURCE_LIMIT", response
    assert response["error"]["parameters"]["max_joint_actions"] == 81
    assert response["error"]["parameters"]["joint_actions"] == 625
