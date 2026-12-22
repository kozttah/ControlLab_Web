"""Point C refit via the actual Worker on an immutable signed critic."""

import copy
from uuid import uuid4

import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_ellipsoid_vi_rb_native import refit_problem
from tests.unit.f6.test_rust_cov_gpi import compare
from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_rb_browser import PHYSICAL, frozen_critic, same_critic

C_COUNTS = (
    "rust_c_visited_domain_rk4_rows",
    "rust_c_objective_saved_rk4_rows",
    "rust_c_actor_mlp_vjp_rows",
    "rust_c_terminal_rows",
    "rust_c_objective_terminal_rows",
)


def point_c(mode, names):
    p = refit_problem(mode, names).to_dict()
    p["actor_loss"]["refinement"]["weights"] = {
        k.lower(): {"R": 0.3, "B": 0.7, "C": 1.1}[k] for k in names
    }
    return p


def composed_c(out):
    prov = out["engine_provenance"]
    stages = prov["stages"]
    assert prov["engine_effective"] == "hybrid" and prov["executed_in_rust"]
    assert "critic_vi" not in stages
    for name in ("critic_teacher", "actor_refine"):
        assert stages[name]["executed_in_rust"] is True
        assert stages[name]["fallback_reason"] is None
        assert all(stages[name]["operation_counts"].get(k, 0) > 0 for k in PHYSICAL)
    actor = stages["actor_refine"]["operation_counts"]
    assert all(actor.get(k, 0) > 0 for k in C_COUNTS), actor
    assert actor["rust_actor_mlp_forward_rows"] > 0 and actor["rust_actor_mlp_vjp_rows"] > 0
    for name in ("critic_teacher", "diagnose"):
        assert not any(stages[name]["operation_counts"].get(k, 0) for k in C_COUNTS)
    assert not stages["diagnose"]["executed_in_rust"]


@pytest.mark.parametrize("mode", ["zero", "quadratic"])
@pytest.mark.parametrize("names", ["C", "RBC"])
def test_rust_max_point_c_refit(browser_harness, mode, names):  # noqa: F811
    h = browser_harness
    p = point_c(mode, names)
    frozen = frozen_critic(h, p)
    original = copy.deepcopy(frozen)
    py = result(send(h, "meshless_train", p, "python", phase="actor", weights=frozen))
    rs = result(send(h, "meshless_train", p, phase="actor", weights=frozen))
    composed_c(rs)
    same_critic(rs, frozen)
    assert frozen == original
    assert py["weights"]["critic"] == rs["weights"]["critic"]
    compare(py["weights"]["actor"], rs["weights"]["actor"])
    compare(py["history"], rs["history"])
    compare(py["vi_history"], rs["vi_history"])
    compare(
        [{k: v for k, v in r.items() if "latency" not in k} for r in py["diagnostic"]["runs"]],
        [{k: v for k, v in r.items() if "latency" not in k} for r in rs["diagnostic"]["runs"]],
    )
    auto = result(send(h, "meshless_train", p, "auto", phase="actor", weights=frozen))
    assert not auto["engine_provenance"]["executed_in_rust"]
    same_critic(auto, frozen)


def test_rust_max_point_c_cancel_and_retry(browser_harness):  # noqa: F811
    h = browser_harness
    p = point_c("quadratic", "C")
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
    composed_c(rs)
    same_critic(rs, frozen)
    assert frozen == original
