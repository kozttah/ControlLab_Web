"""Phase 13 F9 E2E verification: Python default preserved, reversible engine fallback, legacy .ctrlab."""

from __future__ import annotations

from control_lab.core.optimal_rust_contract import engine_capabilities
from control_lab.io.meshless import export_meshless_ctrlab, load_meshless_ctrlab
from tests.unit.f1.test_actor_loss_rpc import PREFIX, request, sample


def test_python_default_reversibility_and_saved_project_roundtrip():
    # Python remains the default engine until explicit per-profile F9 activation.
    cap_default = engine_capabilities()
    assert cap_default["engine_requested"] == "python"
    assert cap_default["engine_effective"] == "python"

    # Explicit fallback to Python when WASM is unavailable is reversible without project migration.
    cap_fallback = engine_capabilities(requested="rust_wasm", wasm_available=False)
    assert cap_fallback["engine_effective"] == "python"
    assert cap_fallback["fallback_reason"] == "wasm_unavailable"

    # Full two-stage assay executes and roundtrips through .ctrlab on the Python reference path.
    p = sample()
    c_resp = request(PREFIX + "train", {"problem": p, "phase": "critic"})
    assert c_resp["error"] is None, c_resp["error"]
    snap = c_resp["result"]["critic_snapshot"]
    a_resp = request(PREFIX + "train", {"problem": p, "phase": "actor", "weights": snap})
    assert a_resp["error"] is None, a_resp["error"]
    archive = export_meshless_ctrlab(a_resp["result"]["workspace_snapshot"])
    reopened = load_meshless_ctrlab(archive)
    assert reopened["snapshot"]["critic_weights_hash"] == snap["critic_weights_hash"]
    assert reopened["snapshot"]["weights_hash"] == a_resp["result"]["weights_hash"]
