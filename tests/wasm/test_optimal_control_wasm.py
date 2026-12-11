"""Real Worker scientific parity against frozen independent optimal-control oracles."""

import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

ORACLES = json.loads(
    (
        Path(__file__).resolve().parents[2] / "contracts/fixtures/optimal_control/oracles_v1.json"
    ).read_text()
)


def request(operation, payload):
    return {
        "api_version": "1.0",
        "request_id": str(uuid4()),
        "project_id": "f9-optimal-wasm",
        "project_revision": 1,
        "operation": operation,
        "payload": payload,
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 60_000},
    }


def problem(bounds, target, dynamics, dt, points, action_range=(-1, 1), action_points=2):
    return {
        "states": [
            {"name": "x" + str(i), "lower": lo, "upper": hi} for i, (lo, hi) in enumerate(bounds, 1)
        ],
        "actions": [{"name": "u", "lower": action_range[0], "upper": action_range[1]}],
        "target": {"lower": [lo for lo, _ in target], "upper": [hi for _, hi in target]},
        "dynamics": dynamics,
        "dt": dt,
        "grid": {"kind": "uniform", "points": points, "action_points": [action_points]},
    }


def run(harness, method, payload):
    return harness.rpc(request("optimal_control." + method, payload))


def solve(harness, p):
    reply = run(harness, "solve", {"problem": p})
    assert reply["result"] and reply["result"]["policy_status"] == "converged", reply
    return reply["result"]


def rollout(harness, sol, x, end, **opts):
    reply = run(
        harness,
        "rollout",
        {
            "problem": sol["problem"],
            "solution_token": sol["solution_token"],
            "initial_state": x,
            "horizon": end,
            **opts,
        },
    )
    assert reply["result"], reply
    return reply["result"]


def integrator():
    c = ORACLES["integrator_1d"]
    return problem(c["state_bounds"], c["target_bounds"], ["u"], c["dt"], [c["nodes"]])


def test_real_worker_oracle_reuses_integrator_policy(browser_harness):
    c = ORACLES["integrator_1d"]
    p = integrator()
    prep = run(browser_harness, "prepare", {"problem": p})
    assert prep["result"]["budget"]["nodes"] == c["nodes"]
    assert browser_harness.page.evaluate(
        "app.client.getCapabilities().lib_versions.pyodide"
    ).startswith("0.")
    sol = solve(browser_harness, p)
    actual = []
    for ref in c["rollouts"]:
        r = rollout(browser_harness, sol, c["x0"], ref["horizon"])
        assert r["stop_reason"] == ref["stop"]
        assert r["times"][-1] == ref["time"]
        assert r["states"][-1] == ref["state"]
        assert r["initial_value"] == pytest.approx(c["harmonic_value"], abs=1e-8, rel=0)
        assert r["actions"] == [c["feedback_action"]] * (len(r["times"]) - 1)
        actual.append(r)
    assert actual[1]["states"][: len(actual[0]["states"])] == actual[0]["states"]
    browser_harness.record(
        "optimal-control-wasm-1d",
        {
            "stop_times": [r["times"][-1] for r in actual],
            "initial_value": actual[0]["initial_value"],
        },
    )


def test_worker_2d_adaptive_off_node_improves_independent_exact_value(browser_harness):
    c = ORACLES["refinement_2d"]
    p = problem(
        c["state_bounds"],
        c["target_bounds"],
        c["f"],
        c["dt"],
        c["coarse_points_per_axis"],
        (-1, 1),
        1,
    )
    p["grid"]["kind"] = "adaptive"
    errors, counts = [], []
    for levels in (0, 3):
        p["options"] = {"max_refinements": levels}
        sol = solve(browser_harness, p)
        assert sol["adaptive_status"] == "refinement_limit"
        assert sol["plot"]["mesh"]["triangles"]
        assert all(0 <= v <= 1 for row in sol["plot"]["values"] for v in row)
        counts.append(sol["nodes"])
        # All are between original nodes; use public rollout interpolation, no nodal arrays in RPC.
        values = [rollout(browser_harness, sol, x, 0.03125)["initial_value"] for x in c["probes"]]
        errors.append(
            sum(abs(v - x[0] / (1 + x[0])) for x, v in zip(c["probes"], values, strict=True))
            / len(values)
        )
    assert counts[0] < counts[1] < 81
    assert errors[1] < 0.5 * errors[0]
    browser_harness.record(
        "optimal-control-wasm-2d", {"mean_absolute_errors": errors, "nodes": counts}
    )


def test_scientific_diagnostics_distinguish_missed_target_and_early_exit(browser_harness):
    p = integrator()
    p["dynamics"] = ["-1"]
    sol = solve(browser_harness, p)
    sat = rollout(browser_harness, sol, [-1], 0.125)
    assert sat["stop_reason"] == "saturated" and sat["actions"] == []
    outside = rollout(browser_harness, sol, [1.01], 0.125)
    assert outside["stop_reason"] == "initial_state_outside_domain"
    missed = rollout(browser_harness, sol, [0.02], 0.125, step=0.125)
    assert missed["stop_reason"] == "simulation_horizon"
    assert missed["states"][-1][0] < 0 and "sampled_target_detection" in missed["warnings"]

    stiff = integrator()
    stiff.update(dynamics=["-20*x1"], dt=0.25)
    exited = rollout(browser_harness, solve(browser_harness, stiff), [0.8], 0.5, step=0.25)
    assert exited["stop_reason"] == "domain_exit" and exited["times"] == [0]
    assert exited["actions"] == [] and exited["accumulated_cost"] == 0

    missed_grid = deepcopy(p)
    missed_grid["target"] = {"lower": [0.05], "upper": [0.05]}
    ref = run(browser_harness, "solve", {"problem": missed_grid})
    assert ref["status"] == "failure" and ref["error"]["code"] == "VALIDATION_ERROR"
    assert ref["error"]["parameters"]["field"] == "target[0]"
    assert "nenhum nó no alvo" in ref["error"]["message"]
    p["dynamics"] = ["variable_inexistente"]
    ref = run(browser_harness, "prepare", {"problem": p})
    assert ref["error"]["code"] == "VALIDATION_ERROR"
    assert ref["error"]["parameters"]["field"] == "dynamics[0]"


@pytest.mark.parametrize("dimension", [1, 3])
def test_worker_adaptive_tensor_refines_and_observes_exact_one_step(browser_harness, dimension):
    p = problem(
        [(0, 1)] * dimension,
        [(0, 0.125)] + [(0, 1)] * (dimension - 1),
        ["u"] + ["0"] * (dimension - 1),
        0.125,
        [5] + [3] * (dimension - 1),
    )
    p["grid"].update(kind="adaptive", profile="mobile")
    p["options"] = {"max_refinements": 2, "adaptive_tolerance": 1e-6}
    sol = solve(browser_harness, p)
    history = sol["adaptive_history"]
    assert len(history) == 3 and history[0]["nodes"] < history[-1]["nodes"]
    assert sol["adaptive_status"] == "refinement_limit" and sol["plot"] is None
    r = rollout(browser_harness, sol, [0.25] + [0.5] * (dimension - 1), 0.5)
    assert r["stop_reason"] == "target_reached"
    assert r["states"][-1] == [0.125] + [0.5] * (dimension - 1)
    assert r["times"][-1] == pytest.approx(0.125, abs=1e-12)
    assert r["initial_value"] == pytest.approx(1 / 9, abs=1e-7)
    browser_harness.record(
        f"optimal-control-wasm-adaptive-{dimension}d",
        {"history": history, "target_time": r["times"][-1]},
    )


def test_worker_adaptive_3d_unicycle_reaches_target_at_analytic_time(browser_harness):
    p = problem(
        [(-1, 1)] * 3,
        [(0.5, 1), (-0.25, 0.25), (-0.5, 0.5)],
        ["u*cos(x3)", "u*sin(x3)", "w"],
        0.25,
        [7] * 3,
        (0, 1),
    )
    p["actions"].append({"name": "w", "lower": -1, "upper": 1})
    p["grid"].update(kind="adaptive", profile="mobile", action_points=[2, 3])
    p["options"] = {"max_refinements": 2, "adaptive_tolerance": 0.02}
    sol = solve(browser_harness, p)
    history = sol["adaptive_history"]
    assert len(history) == 3 and history[0]["nodes"] < history[-1]["nodes"]
    assert history[-1]["sampled_defect"] < history[0]["sampled_defect"]
    assert sol["adaptive_status"] == "refinement_limit"
    r = rollout(browser_harness, sol, [-0.5, 0.25, 0], 2)
    assert r["stop_reason"] == "target_reached"
    # x must increase by 1 and |dx/dt| <= 1. A straight line attains the bound.
    assert r["times"][-1] == 1.0
    assert r["states"][-1] == pytest.approx([0.5, 0.25, 0], abs=1e-12)
    browser_harness.record(
        "optimal-control-wasm-unicycle-adaptive",
        {"history": history, "target_time": r["times"][-1]},
    )
