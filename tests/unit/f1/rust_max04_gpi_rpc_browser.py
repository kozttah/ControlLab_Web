"""Production RPC/Worker witness: no private harness kernel injection or timing claims."""

from uuid import uuid4

import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f6.test_rust_cov_gpi import compare, large_box
from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_gpi_browser import point_gpi


def payload(point):
    if point:
        return point_gpi(quadratic=True)
    # Keep the omitted conventional-method spelling in one production fixture.
    return large_box(6, 2, None).to_dict()


def gn_observed(response, point):
    r = result(response)
    report = r["engine_provenance"]
    stage = report["stages"]["gpi"]
    counts = stage["operation_counts"]
    assert stage["executed_in_rust"] and stage["mixed_path"], stage
    assert stage["fallback_reason"] is None
    assert 0 < counts["gn_batched_rk4_rows"] <= counts["rust_rk4_rows"]
    assert 0 < counts["gn_batched_rk4_batches"] < counts["gn_batched_rk4_rows"]
    for key in ("gn_stencil_requests", "gn_trial_requests", "gn_accepted_rows"):
        assert counts[key] > 0, counts
    assert counts.get("gn_scalar_recheck_rows", 0) <= counts.get(
        "python_rk4_classification_rows", 0
    )
    assert not counts.get("rust_gn_proposal_calls")
    assert not counts.get("python_gn_rk4_rows")
    assert (counts.get("rust_terminal_rows", 0) > 0) == point
    for other, entry in report["stages"].items():
        if other != "gpi":
            assert not entry["operation_counts"].get("gn_batched_rk4_rows")
    return r


def no_gn_batch(r):
    counts = r["engine_provenance"]["operation_counts"]
    assert not counts.get("gn_batched_rk4_rows")
    assert not counts.get("gn_stencil_requests")


@pytest.mark.parametrize("point", [False, True])
def test_production_gpi_batch_box_and_point_matches_python_not_auto(browser_harness, point):  # noqa: F811
    h = browser_harness
    p = payload(point)
    assert p["use_gauss_newton"]
    rs = gn_observed(send(h, "meshless_train", p), point)
    py = result(send(h, "meshless_train", p, "python"))
    auto = result(send(h, "meshless_train", p, "auto"))
    off = result(send(h, "meshless_train", {**p, "use_gauss_newton": False}))
    for ref in (py, auto):
        no_gn_batch(ref)
        assert not ref["engine_provenance"]["executed_in_rust"]
        assert rs["config_hash"] == ref["config_hash"]
        for net in ("actor", "critic"):
            compare(rs["weights"][net], ref["weights"][net])
        for a, b in zip(rs["diagnostic"]["runs"], ref["diagnostic"]["runs"], strict=True):
            compare(
                {k: v for k, v in a.items() if "latency" not in k},
                {k: v for k, v in b.items() if "latency" not in k},
            )
    no_gn_batch(off)
    assert off["engine_provenance"]["executed_in_rust"], off["engine_provenance"]


def test_production_gpi_cancel_restarts_without_partial_snapshot(browser_harness):  # noqa: F811
    h = browser_harness
    p = payload(False)
    baseline = gn_observed(send(h, "meshless_train", p), False)
    req = {
        "api_version": "1.0",
        "request_id": str(uuid4()),
        "project_id": "max04-gn-rpc",
        "project_revision": 0,
        "operation": "optimal_control.meshless_train",
        "payload": {"problem": p, "engine": "rust_wasm"},
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 120000},
    }
    cancelled = h.page.evaluate(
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
    assert cancelled["accepted"] and cancelled["completed"] >= 1, cancelled
    assert cancelled["response"]["error"]["code"] == "CANCELLED", cancelled
    assert cancelled["response"]["result"] is None
    replay = gn_observed(send(h, "meshless_train", p), False)
    assert replay["weights_hash"] == baseline["weights_hash"]
