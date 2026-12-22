"""E refuses missing live required kernels; combined E retains split D support."""

import copy

import pytest

from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_d_browser import compare_refit
from tests.unit.f7.rust_point_d_absent_browser import without_fusion  # noqa: F401
from tests.unit.f7.rust_point_e_browser import REFIT_COUNTS, composed_e, point_e
from tests.unit.f7.rust_point_rb_browser import frozen_critic, same_critic
from tests.unit.f7.rust_point_vi_absent_browser import impaired_wasm  # noqa: F401


@pytest.mark.parametrize(
    "impaired_wasm",
    ["missing_domain", "missing_terminal", "missing_retained_vjp", "404"],
    indirect=True,
)
def test_rust_max_point_e_backend_missing(impaired_wasm):  # noqa: F811
    h, _mode, hits = impaired_wasm
    p = point_e("quadratic", "quadratic", "RBCDE")
    frozen = frozen_critic(h, p)
    original = copy.deepcopy(frozen)
    failed = send(h, "meshless_train", p, phase="actor", weights=frozen)
    assert hits and failed["error"]["code"] == "UNSUPPORTED_MODEL", failed
    assert failed["error"]["parameters"]["reason"] == "wasm_unavailable"
    assert failed["result"] is None
    # A wire claim cannot manufacture a private live capability.
    forged = send(
        h,
        "meshless_train",
        p,
        phase="actor",
        weights=frozen,
        point_refit_e_attempted=True,
        point_refit_e_version=1,
    )
    assert forged["error"] is not None and forged["result"] is None
    retry = result(send(h, "meshless_train", p, "auto", phase="actor", weights=frozen))
    py = result(send(h, "meshless_train", p, "python", phase="actor", weights=frozen))
    same_critic(retry, frozen)
    assert not any(retry["engine_provenance"]["operation_counts"].get(k, 0) for k in REFIT_COUNTS)
    compare_refit(py, retry, frozen)
    assert frozen == original


def test_rust_max_point_e_optional_fusion_absent(without_fusion):  # noqa: F811
    h, hits = without_fusion
    p = point_e("quadratic", "quadratic", "RBCDE")
    frozen = frozen_critic(h, p)
    original = copy.deepcopy(frozen)
    py = result(send(h, "meshless_train", p, "python", phase="actor", weights=frozen))
    rs = result(send(h, "meshless_train", p, phase="actor", weights=frozen))
    assert hits
    counts = composed_e(rs, "RBCDE", fused=False)
    assert not counts.get("rust_actor_trajectory_rows", 0)
    compare_refit(py, rs, frozen)
    assert frozen == original
