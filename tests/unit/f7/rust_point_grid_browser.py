"""Real Worker qualification for composing native transport, Howard and terminal LQR."""

from uuid import uuid4

import numpy as np
import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_optimal_control_transport import problem
from tests.unit.f7.rust_cov_route_browser import result, send
from tests.wasm.test_rust_cov_worker import grid_cases, grid_compare


def point_case(profile):
    p = (
        problem(action_points=3).to_dict()
        if profile == "uniform-1d"
        else dict(grid_cases())[profile]
    )
    p["cost"] = {
        "constant": 1.0,
        "state_weights": [1.0] * len(p["states"]),
        "action_matrix": [[1.0]],
    }
    p["target"] = {
        "kind": "point_lqr",
        "point": [0.0] * len(p["states"]),
        "terminal_value": "quadratic",
    }
    return p


def assert_composed(s, adaptive):
    prov = s["engine_provenance"]
    assert prov["engine_effective"] == "hybrid", prov
    assert prov["fallback_reason"] is None, prov
    geo = "adaptive_refinement" if adaptive else "transport"
    counts = prov["stages"][geo]["operation_counts"]
    assert counts["rust_advance_calls"] > 0, prov
    assert counts["python_stencil_transport_tables"] > 0, prov
    pi = counts if adaptive else prov["stages"]["howard"]["operation_counts"]
    assert pi["rust_howard_solves"] > 0, prov
    assert prov["stages"]["terminal_evaluation"]["operation_counts"]["rust_terminal_rows"] > 0
    assert any(row["value_iterations"] > 0 for row in s["history"])
    if adaptive:
        assert len(s["adaptive_history"]) >= 2


@pytest.mark.parametrize("profile", ["uniform-1d", "adaptive-local-2d"])
def test_grid_point_pipeline_in_the_same_worker_solve(browser_harness, profile):  # noqa: F811
    h = browser_harness
    p = point_case(profile)
    reference = result(send(h, "solve", p, "python"))
    args = dict(
        initial_state=[0.34 + 0.02 * i for i in range(len(p["states"]))], horizon=0.75, step=0.0625
    )
    py_rollout = result(
        send(h, "rollout", p, "python", **args, solution_token=reference["solution_token"])
    )
    forced = result(send(h, "solve", p))
    adaptive = profile.startswith("adaptive")
    assert_composed(forced, adaptive)
    assert forced["target_lqr"]["rho"] > 0
    grid_compare(reference, forced, adaptive)
    rust_rollout = result(send(h, "rollout", p, **args, solution_token=forced["solution_token"]))
    assert rust_rollout["engine_provenance"]["operation_counts"]["rust_sim_ok_rows"] > 0
    for k in ("actions", "stop_reason"):
        assert rust_rollout[k] == py_rollout[k], k
    for k in ("times", "states", "initial_value", "accumulated_cost"):
        np.testing.assert_allclose(rust_rollout[k], py_rollout[k], atol=1e-8, rtol=1e-7)
    auto = result(send(h, "solve", p, "auto"))
    assert not auto["engine_provenance"]["executed_in_rust"]
    grid_compare(reference, auto, adaptive)


def test_grid_point_cancel_restart(browser_harness):  # noqa: F811
    h = browser_harness
    p = point_case("adaptive-local-2d")
    previous = result(send(h, "solve", p))
    req = {
        "api_version": "1.0",
        "request_id": str(uuid4()),
        "project_id": "cov13-route",
        "project_revision": 0,
        "operation": "optimal_control.solve",
        "payload": {"problem": p, "engine": "rust_wasm"},
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 120000},
    }
    out = h.page.evaluate(
        """async req => {
            let level=null, stop;
            const done=new Promise(resolve=>stop=resolve);
            const unsubscribe=app.client.subscribeOptimalControlProgress(e=>{
              if(e.request_id!==req.request_id||e.progress.kind!=='adaptive'||level!==null)return;
              level=e.progress.level; stop(app.client.cancel(req.request_id,{forceTerminate:true}));
            });
            const response=await app.client.execute(req,{commitOnSuccess:false});
            unsubscribe();
            return {level,response,accepted:level!==null&&await done};
        }""",
        req,
    )
    assert out["accepted"] and out["level"] == 0 and out["response"]["error"]["code"] == "CANCELLED"
    stale = send(
        h,
        "rollout",
        p,
        solution_token=previous["solution_token"],
        initial_state=[0.34, 0.36],
        horizon=0.75,
        step=0.0625,
    )
    assert stale["error"]["parameters"]["requires_recalculation"]
    assert_composed(result(send(h, "solve", p)), True)
