"""Actual Worker R/B-only point refit using identical pre-trained critic weights."""

from uuid import uuid4

import numpy as np
import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_ellipsoid_vi_rb_native import refit_problem
from tests.unit.f6.test_rust_cov_gpi import compare
from tests.unit.f7.rust_cov_route_browser import result, send

PHYSICAL = ("rust_domain_rk4_rows", "rust_saved_rk4_rows", "rust_terminal_rows")


def point_refit(terms, gn=False):
    return refit_problem("quadratic", terms, gn=gn).to_dict()


def frozen_critic(h, p):
    return result(send(h, "meshless_train", p, "python", phase="critic"))["critic_snapshot"]


def same_critic(out, frozen):
    assert out["weights"]["critic_weights_hash"] == frozen["critic_weights_hash"]
    assert out["weights"]["critic"] == frozen["critic"]


def composed_refit(out, terms):
    prov = out["engine_provenance"]
    assert prov["engine_effective"] == "hybrid", prov
    for stage_name in ("critic_teacher", "actor_refine"):
        assert prov["stages"][stage_name]["fallback_reason"] is None, prov
    assert "critic_vi" not in prov["stages"]
    teacher = prov["stages"]["critic_teacher"]["operation_counts"]
    actor = prov["stages"]["actor_refine"]["operation_counts"]
    for key in PHYSICAL:
        assert teacher[key] > 0, teacher
        assert bool(actor.get(key)) == ("B" in terms), actor
    assert actor["rust_actor_mlp_forward_rows"] > 0 and actor["rust_actor_mlp_vjp_rows"] > 0
    assert not prov["stages"]["diagnose"]["executed_in_rust"]
    assert not teacher.get("rust_actor_mlp_vjp_rows")
    return teacher, actor


@pytest.mark.parametrize("terms", ["R", "B", "RB"])
def test_point_refit_separates_teacher_actor_and_diagnostic(browser_harness, terms):  # noqa: F811
    h = browser_harness
    p = point_refit(terms, gn=terms == "RB")
    frozen = frozen_critic(h, p)
    py = result(send(h, "meshless_train", p, "python", phase="actor", weights=frozen))
    rs = result(send(h, "meshless_train", p, phase="actor", weights=frozen))
    teacher, _ = composed_refit(rs, terms)
    same_critic(rs, frozen)
    assert bool(teacher.get("python_scalar_gn_rows")) == (terms == "RB")
    assert not teacher.get("rust_gn_proposal_calls")
    for key in ("weights", "biases"):
        for x, y in zip(py["weights"]["actor"][key], rs["weights"]["actor"][key], strict=True):
            np.testing.assert_allclose(x, y, atol=1e-10, rtol=1e-8)

    def stable_runs(output):
        return [
            {key: v for key, v in r.items() if "latency" not in key}
            for r in output["diagnostic"]["runs"]
        ]

    compare(stable_runs(py), stable_runs(rs))


def test_point_refit_does_not_promote_auto_or_unqualified_terms(browser_harness):  # noqa: F811
    h = browser_harness
    p = point_refit("R")
    frozen = frozen_critic(h, p)
    auto = result(send(h, "meshless_train", p, "auto", phase="actor", weights=frozen))
    assert not auto["engine_provenance"]["executed_in_rust"]
    p["actor_loss"]["refinement"]["weights"]["e"] = 0.2
    forced = result(send(h, "meshless_train", p, phase="actor", weights=frozen))
    prov = forced["engine_provenance"]
    assert prov["fallback_reason"] == "main_method_uses_python_for_point_target", prov
    assert not prov["stages"]["actor_refine"]["executed_in_rust"]
    assert not prov["stages"]["critic_teacher"]["executed_in_rust"]
    same_critic(forced, frozen)


def test_point_refit_cancel_and_retry_with_frozen_critic(browser_harness):  # noqa: F811
    h = browser_harness
    p = point_refit("B")
    p["actor_loss"]["refinement"]["epochs"] = 3
    frozen = frozen_critic(h, p)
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
    assert (
        out["accepted"]
        and out["completed"] >= 1
        and out["response"]["error"]["code"] == "CANCELLED"
    ), out
    rs = result(send(h, "meshless_train", p, phase="actor", weights=frozen))
    composed_refit(rs, "B")
    same_critic(rs, frozen)
