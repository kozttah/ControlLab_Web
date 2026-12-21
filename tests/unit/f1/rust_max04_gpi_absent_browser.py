"""MAX04 negative Worker witnesses run without the positive module-scoped browser."""

from tests.unit.f1.rust_max04_gpi_rpc_browser import no_gn_batch, payload
from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_vi_absent_browser import impaired_wasm  # noqa: F401


def test_production_point_missing_wasm_cannot_enter_gn_route(impaired_wasm):  # noqa: F811
    h, _mode, hits = impaired_wasm
    p = payload(True)
    response = send(h, "meshless_train", p)
    assert hits and response["error"]["code"] == "UNSUPPORTED_MODEL", response
    assert response["error"]["parameters"]["reason"] == "wasm_unavailable"
    assert response["result"] is None
    fallback = result(send(h, "meshless_train", p, "auto"))
    no_gn_batch(fallback)
    assert not fallback["engine_provenance"]["executed_in_rust"]
