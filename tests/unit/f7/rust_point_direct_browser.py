"""Production Worker point-LQR direct GPI with separately measured learner stages."""

from uuid import uuid4

import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_ellipsoid_direct_native import direct_problem
from tests.unit.f6.test_rust_cov_gpi import compare
from tests.unit.f7.rust_cov_route_browser import result, send


def point_direct(block):
    p, _ = direct_problem(
        "zero" if block == 1 else "quadratic",
        block,
        "actor" if block == 1 else "enumeration",
        7 if block == 1 else 13,
    )
    return p.to_dict()


def composed(out, block):
    prov = out["engine_provenance"]
    assert prov["engine_effective"] == "hybrid", prov
    crit, actor = (prov["stages"][n] for n in ("critic_fixed", "actor_direct"))
    assert crit["fallback_reason"] is None and actor["fallback_reason"] is None, prov
    assert not prov["stages"]["diagnose"]["executed_in_rust"]
    c, a = crit["operation_counts"], actor["operation_counts"]
    for key in ("rust_domain_rk4_rows", "rust_terminal_rows"):
        assert c[key] > 0 and a[key] > 0
    # Fixed-policy evaluation runs the actor forward, not its adjoint or VJP.
    assert c["rust_actor_mlp_forward_rows"] > 0 and a["rust_actor_mlp_forward_rows"] > 0
    for key in ("rust_saved_rk4_rows", "rust_actor_mlp_vjp_rows"):
        assert not c.get(key) and a[key] > 0
    assert c["python_critic_completed_fits"] == block
    assert a["python_actor_completed_epochs"] == 2 * block
    assert not a.get("python_gn_rk4_rows") and out["target_lqr"]["active"] == [0, 1]


@pytest.mark.parametrize("block", [1, 5])
def test_point_direct_worker_stages_and_python_parity(browser_harness, block):  # noqa: F811
    h = browser_harness
    p = point_direct(block)
    py = result(send(h, "meshless_train", p, "python"))
    rs = result(send(h, "meshless_train", p))
    composed(rs, block)
    for net in ("actor", "critic"):
        compare(py["weights"][net], rs["weights"][net])
    py_runs, rs_runs = (out["diagnostic"]["runs"] for out in (py, rs))
    for a, b in zip(py_runs, rs_runs, strict=True):
        compare(
            {k: v for k, v in a.items() if "latency" not in k},
            {k: v for k, v in b.items() if "latency" not in k},
        )
    auto = result(send(h, "meshless_train", p, "auto"))
    assert not auto["engine_provenance"]["executed_in_rust"]


def test_point_direct_rejects_gn_and_warmup(browser_harness):  # noqa: F811
    p = point_direct(1)
    p["use_gauss_newton"] = True
    assert send(browser_harness, "meshless_train", p)["error"]["code"] == "VALIDATION_ERROR"
    p["use_gauss_newton"] = False
    p["training"]["warmup"] = 1
    assert send(browser_harness, "meshless_train", p)["error"]["code"] == "VALIDATION_ERROR"


def test_point_direct_gpi_cancel_and_restart(browser_harness):  # noqa: F811
    h = browser_harness
    p = point_direct(5)
    req = {
        "api_version": "1.0",
        "request_id": str(uuid4()),
        "project_id": "cov13-route",
        "project_revision": 0,
        "operation": "optimal_control.meshless_train",
        "payload": {"problem": p, "engine": "rust_wasm"},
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
    composed(result(send(h, "meshless_train", p)), 5)
