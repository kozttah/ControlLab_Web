"""Forced point direct-GPI must fail closed on selectively absent capabilities."""

import pytest

from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_direct_browser import point_direct
from tests.unit.f7.rust_point_vi_absent_browser import impaired_wasm  # noqa: F401


@pytest.mark.parametrize(
    "impaired_wasm",
    ["missing_domain", "missing_terminal", "missing_retained_vjp", "404"],
    indirect=True,
)
def test_point_direct_missing_capability(impaired_wasm):  # noqa: F811
    h, _mode, hits = impaired_wasm
    p = point_direct(1)
    forced = send(h, "meshless_train", p)
    assert hits and forced["error"]["code"] == "UNSUPPORTED_MODEL", forced
    assert forced["error"]["parameters"]["reason"] == "wasm_unavailable"
    assert forced["result"] is None
    auto = result(send(h, "meshless_train", p, "auto"))
    assert not auto["engine_provenance"]["executed_in_rust"]
