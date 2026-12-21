"""Conventional GPI on a point must reject absent terminal or domain capabilities."""

from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_gpi_browser import point_gpi
from tests.unit.f7.rust_point_vi_absent_browser import impaired_wasm  # noqa: F401


def test_conventional_gpi_point_missing_capability(impaired_wasm):  # noqa: F811
    h, _mode, hits = impaired_wasm
    p = point_gpi()
    forced = send(h, "meshless_train", p)
    assert hits and forced["error"]["code"] == "UNSUPPORTED_MODEL", forced
    assert forced["error"]["parameters"]["reason"] == "wasm_unavailable"
    assert forced["result"] is None
    auto = result(send(h, "meshless_train", p, "auto"))
    assert not auto["engine_provenance"]["executed_in_rust"]
