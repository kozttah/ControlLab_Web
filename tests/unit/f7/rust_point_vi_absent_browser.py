"""Fail closed when all Wasm or just the new critic-domain export is missing."""

import importlib

import pytest

from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_vi_browser import point_vi


@pytest.fixture(params=["missing_domain", "missing_terminal", "404"])
def impaired_wasm(request):
    module = importlib.import_module("scripts.browser_harness")
    original = module.ReleaseHandler
    hits = []

    class Impaired(original):
        def do_GET(self):
            if not self.path.split("?")[0].endswith("/wasm/optimal_control_rust.wasm"):
                return super().do_GET()
            hits.append(self.path)
            if request.param == "404":
                return self.send_error(404)
            native = (module.DIST / "wasm/optimal_control_rust.wasm").read_bytes()
            name = {
                "missing_domain": b"cl_vi_rk4_domain_retain_batch",
                "missing_terminal": b"cl_terminal_lqr_batch",
                "missing_retained_vjp": b"cl_vi_rk4_retained_vjp_batch",
            }[request.param]
            assert name in native
            reduced = native.replace(name, b"x" + name[1:])
            self.send_response(200)
            self.send_header("Content-Type", "application/wasm")
            self.send_header("Content-Length", str(len(reduced)))
            self.end_headers()
            self.wfile.write(reduced)

    module.ReleaseHandler = Impaired
    try:
        for harness in module.browser_harness.__wrapped__():
            yield harness, request.param, hits
    finally:
        module.ReleaseHandler = original


def test_point_vi_critic_missing_capability_fails_closed(impaired_wasm):
    h, mode, hits = impaired_wasm
    p = point_vi()
    failed = send(h, "meshless_train", p, phase="critic")
    assert hits and failed["error"]["code"] == "UNSUPPORTED_MODEL", failed
    assert failed["error"]["parameters"]["reason"] == "wasm_unavailable"
    assert failed["result"] is None
    if mode != "404":
        # Another forced route still uses the original VI export from the same binary.
        p["target"] = {"lower": [-0.3] * 6, "upper": [0.3] * 6}
        healthy = result(send(h, "meshless_train", p, phase="critic"))
        assert healthy["engine_provenance"]["executed_in_rust"]
