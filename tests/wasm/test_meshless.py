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
