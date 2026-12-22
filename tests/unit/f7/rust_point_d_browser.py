"""D/RBCD point refit: real Worker paths with an immutable signed critic."""

import copy
from uuid import uuid4

import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_ellipsoid_vi_d_native import matrix_problem
from tests.unit.f6.test_rust_cov_gpi import compare
from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_c_browser import C_COUNTS
from tests.unit.f7.rust_point_rb_browser import PHYSICAL, frozen_critic, same_critic

D_BOUNDS = {
    "rust_d_rollout_rows": "rust_domain_rk4_rows",
    "rust_d_retained_vjp_rows": "rust_saved_rk4_rows",
    "rust_d_actor_input_vjp_rows": "rust_actor_mlp_input_vjp_rows",
    "rust_d_actor_param_vjp_rows": "rust_actor_mlp_param_vjp_rows",
    "rust_d_terminal_rows": "rust_terminal_rows",
}
D_FUSED = "rust_d_trajectory_adjoint_rows"


def point_d(cost, mode, names):
    # Preserve invalid combinations on the wire, not in fixture construction.
    p = matrix_problem(cost, "zero" if cost == "unit" else mode, names).to_dict()
    p["target"]["terminal_value"] = mode
    return p


def composed_d(out, names, fused=True):
    prov = out["engine_provenance"]
    stages = prov["stages"]
    assert prov["engine_effective"] == "hybrid" and prov["executed_in_rust"]
    assert "critic_vi" not in stages
    for stage in ("critic_teacher", "actor_refine"):
        assert stages[stage]["executed_in_rust"] is True
        assert stages[stage]["fallback_reason"] is None
        assert all(stages[stage]["operation_counts"].get(k, 0) > 0 for k in PHYSICAL)
    actor = stages["actor_refine"]["operation_counts"]
    for k, aggregate in D_BOUNDS.items():
        assert type(actor[k]) is int and 0 < actor[k] <= actor[aggregate], (k, actor)
    assert bool(actor.get(D_FUSED, 0)) == fused, actor
    assert actor.get(D_FUSED, 0) <= min(
        actor.get("rust_actor_trajectory_rows", 0),
        actor["rust_d_actor_input_vjp_rows"],
        actor["rust_d_retained_vjp_rows"],
    )
    assert actor["rust_actor_mlp_forward_rows"] > 0 and actor["rust_actor_mlp_vjp_rows"] > 0
    assert all(bool(actor.get(k, 0)) == ("C" in names) for k in C_COUNTS)
    for stage in ("critic_teacher", "diagnose"):
        assert not any(
            stages[stage]["operation_counts"].get(k, 0) for k in (*D_BOUNDS, D_FUSED, *C_COUNTS)
        )
    assert not stages["diagnose"]["executed_in_rust"]
    for k, count in prov["operation_counts"].items():
        assert count == sum(stage["operation_counts"].get(k, 0) for stage in stages.values()), k
    return actor


def compare_refit(py, rs, frozen):
    same_critic(py, frozen)
    same_critic(rs, frozen)
    compare(py["weights"]["actor"], rs["weights"]["actor"])
    compare(py["history"], rs["history"])
    compare(py["vi_history"], rs["vi_history"])
    compare(
        [{k: v for k, v in r.items() if "latency" not in k} for r in py["diagnostic"]["runs"]],
        [{k: v for k, v in r.items() if "latency" not in k} for r in rs["diagnostic"]["runs"]],
    )


@pytest.mark.parametrize("terms", ["D", "RBCD"])
@pytest.mark.parametrize(
    "cost,mode",
    [("unit", "zero"), ("quadratic", "zero"), ("quadratic", "quadratic"), ("unit", "quadratic")],
)
def test_rust_max_point_d_refit(browser_harness, terms, cost, mode):  # noqa: F811
    h = browser_harness
    p = point_d(cost, mode, terms)
    if cost == "unit" and mode == "quadratic":
        for engine in ("python", "rust_wasm"):
            refused = send(h, "meshless_train", p, engine, phase="critic")
            assert refused["error"]["code"] == "VALIDATION_ERROR", refused
            assert "quadrático" in refused["error"]["message"]
            assert refused["result"] is None
        return
    frozen = frozen_critic(h, p)
    original = copy.deepcopy(frozen)
    py = result(send(h, "meshless_train", p, "python", phase="actor", weights=frozen))
    rs = result(send(h, "meshless_train", p, phase="actor", weights=frozen))
    composed_d(rs, terms)
    compare_refit(py, rs, frozen)
    for engine in ("auto", None):
        unchanged = result(send(h, "meshless_train", p, engine, phase="actor", weights=frozen))
        same_critic(unchanged, frozen)
        prov = unchanged.get("engine_provenance", {})
        assert not any(
            prov.get("operation_counts", {}).get(k, 0) for k in (*D_BOUNDS, D_FUSED, *C_COUNTS)
        )
        compare_refit(py, unchanged, frozen)
    assert frozen == original


def test_rust_max_point_d_cancel_and_retry(browser_harness):  # noqa: F811
    h = browser_harness
    p = point_d("quadratic", "quadratic", "D")
    p["actor_loss"]["refinement"]["epochs"] = 3
    frozen = frozen_critic(h, p)
    original = copy.deepcopy(frozen)
    req = {
        "api_version": "1.0",
        "request_id": str(uuid4()),
        "project_id": "cov13-route",
        "project_revision": 0,
        "operation": "optimal_control.meshless_train",
        "payload": {"problem": p, "engine": "rust_wasm", "phase": "actor", "weights": frozen},
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 120000},
    }
    out = h.page.evaluate(
        """async req => {
            let completed=null, stop;
            const done=new Promise(resolve=>stop=resolve);
            const unsubscribe=app.client.subscribeMeshlessProgress(e=>{
              if(e.request_id!==req.request_id||e.progress.kind!=='meshless_train'||e.progress.completed<1||completed!==null)return;
              completed=e.progress.completed; stop(app.client.cancel(req.request_id,{forceTerminate:true}));
            });
            const response=await app.client.execute(req,{commitOnSuccess:false});
            unsubscribe();
            return {completed,response,accepted:completed!==null&&await done};
        }""",
        req,
    )
    assert out["accepted"] and out["completed"] >= 1, out
    assert out["response"]["error"]["code"] == "CANCELLED" and out["response"]["result"] is None
    rs = result(send(h, "meshless_train", p, phase="actor", weights=frozen))
    py = result(send(h, "meshless_train", p, "python", phase="actor", weights=frozen))
    composed_d(rs, "D")
    compare_refit(py, rs, frozen)
    assert frozen == original
