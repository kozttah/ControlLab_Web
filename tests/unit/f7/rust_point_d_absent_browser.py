"""D refusal on required exports; optional fusion has its own split proof."""

import copy
import importlib

import pytest

from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_d_browser import (
    D_BOUNDS,
    D_FUSED,
    compare_refit,
    composed_d,
    point_d,
)
from tests.unit.f7.rust_point_rb_browser import frozen_critic, same_critic
from tests.unit.f7.rust_point_vi_absent_browser import impaired_wasm  # noqa: F401


@pytest.mark.parametrize(
    "impaired_wasm",
    ["missing_domain", "missing_terminal", "missing_retained_vjp", "404"],
    indirect=True,
)
def test_rust_max_point_d_backend_missing(impaired_wasm):  # noqa: F811
    h, _mode, hits = impaired_wasm
    p = point_d("quadratic", "quadratic", "RBCD")
    frozen = frozen_critic(h, p)
    original = copy.deepcopy(frozen)
    failed = send(h, "meshless_train", p, phase="actor", weights=frozen)
    assert hits and failed["error"]["code"] == "UNSUPPORTED_MODEL", failed
    assert failed["error"]["parameters"]["reason"] == "wasm_unavailable"
    assert failed["result"] is None
    retry = result(send(h, "meshless_train", p, "auto", phase="actor", weights=frozen))
    same_critic(retry, frozen)
    assert not any(
        retry["engine_provenance"]["operation_counts"].get(k, 0) for k in (*D_BOUNDS, D_FUSED)
    )
    assert frozen == original


@pytest.fixture
def without_fusion():
    # One isolated browser harness; no nested sync_playwright sessions.
    module = importlib.import_module("scripts.browser_harness")
    original = module.ReleaseHandler
    hits = []

    class Impaired(original):
        def do_GET(self):
            if not self.path.split("?")[0].endswith("/wasm/optimal_control_rust.wasm"):
                return super().do_GET()
            hits.append(True)
            native = (module.DIST / "wasm/optimal_control_rust.wasm").read_bytes()
            name = b"cl_actor_trajectory_adjoint_batch"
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
            yield harness, hits
    finally:
        module.ReleaseHandler = original


def test_rust_max_point_d_optional_fusion_absent(without_fusion):
    h, hits = without_fusion
    p = point_d("unit", "zero", "D")
    frozen = frozen_critic(h, p)
    original = copy.deepcopy(frozen)
    py = result(send(h, "meshless_train", p, "python", phase="actor", weights=frozen))
    rs = result(send(h, "meshless_train", p, phase="actor", weights=frozen))
    assert hits
    counts = composed_d(rs, "D", fused=False)
    assert not counts.get("rust_actor_trajectory_rows", 0)
    compare_refit(py, rs, frozen)
    assert frozen == original
