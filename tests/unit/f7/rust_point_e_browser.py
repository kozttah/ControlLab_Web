"""E/RBCDE on the real Worker with an immutable signed critic."""

import copy
from uuid import uuid4

import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_ellipsoid_vi_d_native import matrix_problem
from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_c_browser import C_COUNTS
from tests.unit.f7.rust_point_d_browser import D_BOUNDS, D_FUSED, compare_refit, composed_d
from tests.unit.f7.rust_point_rb_browser import PHYSICAL, frozen_critic, same_critic

E_COUNTS = (
    "rust_e_score_rk4_rows",
    "rust_e_actor_raw_vjp_rows",
    "rust_e_terminal_rows",
)
E_TOTALS = (
    "rust_score_admitted_rk4_rows",
    "rust_score_rk4_rows",
    "rust_actor_mlp_raw_param_vjp_rows",
)
REFIT_COUNTS = (*E_COUNTS, *E_TOTALS, *C_COUNTS, *D_BOUNDS, D_FUSED)


def point_e(cost, mode, names):
    # Construct the valid stage cost first and retain invalid terminal
    # choices on the actual RPC wire, for the contract-negative cases.
    p = matrix_problem(cost, "zero", "D").to_dict()
    p["target"]["terminal_value"] = mode
    p["actor_loss"]["refinement"]["weights"] = {
        k.lower(): {"R": 0.3, "B": 0.7, "C": 1.1, "D": 1.3, "E": 0.4}[k] for k in names
    }
    return p


def composed_e(out, names, *, fused=True):
    prov = out["engine_provenance"]
    stages = prov["stages"]
    assert prov["engine_effective"] == "hybrid" and prov["executed_in_rust"]
    assert prov["execution_verified"] is True
    assert "critic_vi" not in stages
    for stage in ("critic_teacher", "actor_refine"):
        assert stages[stage]["executed_in_rust"] is True
        assert stages[stage]["fallback_reason"] is None
    teacher = stages["critic_teacher"]["operation_counts"]
    assert all(teacher.get(k, 0) > 0 for k in PHYSICAL)
    actor = stages["actor_refine"]["operation_counts"]
    for k in (*E_COUNTS, *E_TOTALS, "rust_actor_mlp_forward_rows", "rust_actor_mlp_vjp_rows"):
        assert type(actor[k]) is int and actor[k] > 0, (k, actor)
    score, raw, terminal = (actor[k] for k in E_COUNTS)
    admitted, attempted, raw_total = (actor[k] for k in E_TOTALS)
    assert score <= admitted <= attempted <= actor["rust_domain_rk4_rows"]
    assert score <= raw <= min(raw_total, actor["python_e_rng_rows"])
    assert terminal <= actor["rust_terminal_rows"]

    # E counts completed physical rows, raw parameter VJPs and terminal
    # evaluations in the actor stage. These cannot be borrowed from C/D.
    assert (
        attempted
        + actor.get("rust_c_visited_domain_rk4_rows", 0)
        + actor.get("rust_d_rollout_rows", 0)
        <= actor["rust_domain_rk4_rows"]
    )
    assert (
        terminal + actor.get("rust_c_terminal_rows", 0) + actor.get("rust_d_terminal_rows", 0)
        <= actor["rust_terminal_rows"]
    )
    assert (
        raw_total
        + actor.get("rust_actor_mlp_input_vjp_rows", 0)
        + actor.get("rust_actor_mlp_param_vjp_rows", 0)
        + actor.get("rust_c_actor_mlp_vjp_rows", 0)
        <= actor["rust_actor_mlp_vjp_rows"]
    )
    if names == "RBCDE":
        # Reuse the accepted strict C/D assertions, including bounds and
        # precise fused-versus-split D credit.
        composed_d(out, names, fused=fused)
    else:
        assert not any(actor.get(k, 0) for k in (*C_COUNTS, *D_BOUNDS, D_FUSED))
        # E-only needs no saved adjoint in the principal actor stage.
        assert not actor.get("rust_saved_rk4_rows", 0)
        assert not actor.get("rust_actor_trajectory_rows", 0)
    for stage in ("critic_teacher", "diagnose"):
        assert not any(stages[stage]["operation_counts"].get(k, 0) for k in REFIT_COUNTS)
    assert not stages["diagnose"]["executed_in_rust"]
    for k, count in prov["operation_counts"].items():
        assert count == sum(stage["operation_counts"].get(k, 0) for stage in stages.values()), k
    return actor


@pytest.mark.parametrize("terms", ["E", "RBCDE"])
@pytest.mark.parametrize(
    "cost,mode",
    [("unit", "zero"), ("quadratic", "zero"), ("quadratic", "quadratic"), ("unit", "quadratic")],
)
def test_rust_max_point_e_refit(browser_harness, terms, cost, mode):  # noqa: F811
    h = browser_harness
    p = point_e(cost, mode, terms)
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
    composed_e(rs, terms)
    compare_refit(py, rs, frozen)
    for engine in ("auto", None):
        unchanged = result(send(h, "meshless_train", p, engine, phase="actor", weights=frozen))
        same_critic(unchanged, frozen)
        prov = unchanged.get("engine_provenance", {})
        assert not any(prov.get("operation_counts", {}).get(k, 0) for k in REFIT_COUNTS)
        compare_refit(py, unchanged, frozen)
    assert frozen == original


def test_rust_max_point_e_cancel_and_retry(browser_harness):  # noqa: F811
    h = browser_harness
    p = point_e("quadratic", "quadratic", "E")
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
    composed_e(rs, "E")
    compare_refit(py, rs, frozen)
    assert frozen == original
