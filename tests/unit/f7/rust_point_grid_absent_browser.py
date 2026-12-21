"""Forced grid-point missing-Wasm regression with a fresh 404 origin."""

import pytest

from tests.unit.f7.rust_cov_route_absent_browser import missing_wasm  # noqa: F401
from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_grid_browser import point_case


@pytest.mark.parametrize("profile", ["uniform-1d", "adaptive-local-2d"])
def test_grid_point_missing_wasm(missing_wasm, profile):  # noqa: F811
    h, hits = missing_wasm
    p = point_case(profile)
    forced = send(h, "solve", p)
    assert hits and forced["error"]["code"] == "UNSUPPORTED_MODEL", forced
    assert forced["error"]["parameters"]["reason"] == "wasm_unavailable"
    auto = result(send(h, "solve", p, "auto"))
    assert not auto["engine_provenance"]["executed_in_rust"]
