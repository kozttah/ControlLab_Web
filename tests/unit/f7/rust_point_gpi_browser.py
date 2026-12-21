"""Point-LQR conventional GPI must compose native method and terminal in the real Worker."""

from uuid import uuid4

import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_ellipsoid_gpi_native import problem
from tests.unit.f6.test_rust_cov_gpi import compare
from tests.unit.f7.rust_cov_route_browser import result, send


def point_gpi(quadratic=False):
    p, _ = problem(
        "quadratic" if quadratic else "zero",
        quadratic,
        "enumeration" if quadratic else "actor",
    )
    dto = p.to_dict()
    if quadratic:
        dto["training_method"] = "gpi"
    return dto


def composed(out, gn):
    p = out["engine_provenance"]
    assert p["engine_effective"] == "hybrid", p
    assert p["stages"]["gpi"]["fallback_reason"] is None, p
    assert not p["stages"]["diagnose"]["executed_in_rust"]
    counts = p["stages"]["gpi"]["operation_counts"]
    assert counts["rust_domain_rk4_rows"] == counts["rust_rk4_rows"] > 0
    for key in (
        "rust_terminal_rows",
        "rust_actor_mlp_forward_rows",
        "rust_actor_mlp_vjp_rows",
        "python_critic_completed_fits",
        "python_validation_completed_passes",
    ):
        assert counts[key] > 0, counts
    assert not counts.get("python_gn_rk4_rows"), counts
    assert not counts.get("rust_gn_proposal_calls"), counts
    if gn:
        rk4 = counts["gn_batched_rk4_rows"]
        stencil = counts["gn_stencil_requests"]
        trial = counts["gn_trial_requests"]
        assert 0 < rk4 <= counts["rust_rk4_rows"], counts
        assert 0 < counts["gn_batched_rk4_batches"] < rk4, counts
        assert stencil > 0 and trial > 0 and rk4 <= stencil + trial, counts
        assert 0 < counts["gn_accepted_rows"] <= trial, counts
        assert 0 < counts["gn_scalar_recheck_rows"] <= counts["python_rk4_classification_rows"], (
            counts
        )
    else:
        assert not any(key.startswith("gn_") and value for key, value in counts.items()), counts
    assert out["target_lqr"]["active"] == [0, 1]


@pytest.mark.parametrize("quadratic", [False, True])
def test_conventional_gpi_point_worker_parity(browser_harness, quadratic):  # noqa: F811
    h = browser_harness
    p = point_gpi(quadratic)
    py = result(send(h, "meshless_train", p, "python"))
    rs = result(send(h, "meshless_train", p))
    composed(rs, quadratic)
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


def test_conventional_gpi_point_cancel_and_restart(browser_harness):  # noqa: F811
    h = browser_harness
    p = point_gpi()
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
    composed(result(send(h, "meshless_train", p)), False)
