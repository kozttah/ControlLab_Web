"""Production Worker witnesses for the explicit point-LQR VI critic route."""

from uuid import uuid4

import numpy as np
import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_ellipsoid_vi_native import fixture
from tests.unit.f7.rust_cov_route_browser import result, send


def point_vi(gn=False):
    normalized, _ = fixture("quadratic", gn=gn)
    return normalized.to_dict()


def composed(s):
    p = s["engine_provenance"]
    assert p["engine_effective"] == "hybrid" and p["fallback_reason"] is None, p
    c = p["stages"]["critic_vi"]["operation_counts"]
    for k in ("rust_domain_rk4_rows", "rust_saved_rk4_rows", "rust_terminal_rows"):
        assert c[k] > 0, c
    assert s["target_lqr"]["rho"] > 0
    assert s["critic_snapshot"] and not s.get("weights")
    return c


@pytest.mark.parametrize("gn", [False, True])
def test_point_vi_critic_composes_same_stage(browser_harness, gn):  # noqa: F811
    h = browser_harness
    p = point_vi(gn)
    py = result(send(h, "meshless_train", p, "python", phase="critic"))
    rs = result(send(h, "meshless_train", p, phase="critic"))
    composed(rs)
    a, b = py["critic_snapshot"], rs["critic_snapshot"]
    assert a["critic_config_hash"] == b["critic_config_hash"]
    for key in ("weights", "biases"):
        for x, y in zip(a["critic"][key], b["critic"][key], strict=True):
            np.testing.assert_allclose(x, y, atol=1e-10, rtol=1e-8)
    for key in ("x", "u", "p", "rho"):
        np.testing.assert_allclose(py["target_lqr"][key], rs["target_lqr"][key])
    auto = result(send(h, "meshless_train", p, "auto", phase="critic"))
    assert not auto["engine_provenance"]["executed_in_rust"]


def test_point_vi_critic_cancel_then_fresh_worker(browser_harness):  # noqa: F811
    h = browser_harness
    p = point_vi()
    req = {
        "api_version": "1.0",
        "request_id": str(uuid4()),
        "project_id": "cov13-route",
        "project_revision": 0,
        "operation": "optimal_control.meshless_train",
        "payload": {"problem": p, "engine": "rust_wasm", "phase": "critic"},
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 120000},
    }
    out = h.page.evaluate(
        """async req => {
            let phase=null, stop;
            const done=new Promise(resolve=>stop=resolve);
            const unsubscribe=app.client.subscribeMeshlessProgress(e=>{
              if(e.request_id!==req.request_id||e.progress.kind!=='meshless_train'||e.progress.completed<1||phase!==null)return;
              phase=e.progress.kind; stop(app.client.cancel(req.request_id,{forceTerminate:true}));
            });
            const response=await app.client.execute(req,{commitOnSuccess:false});
            unsubscribe();
            return {phase,response,accepted:phase!==null&&await done};
        }""",
        req,
    )
    assert (
        out["accepted"]
        and out["phase"] == "meshless_train"
        and out["response"]["error"]["code"] == "CANCELLED"
    ), out
    composed(result(send(h, "meshless_train", p, phase="critic")))
