"""Point C refuses partial Wasm or HTTP unavailable and retains the signed critic."""

import copy

from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_c_browser import point_c
from tests.unit.f7.rust_point_rb_browser import frozen_critic, same_critic
from tests.unit.f7.rust_point_vi_absent_browser import impaired_wasm  # noqa: F401


def test_rust_max_point_c_backend_missing(impaired_wasm):  # noqa: F811
    h, _mode, hits = impaired_wasm
    p = point_c("quadratic", "RBC")
    frozen = frozen_critic(h, p)
    original = copy.deepcopy(frozen)
    failed = send(h, "meshless_train", p, phase="actor", weights=frozen)
    assert hits and failed["error"]["code"] == "UNSUPPORTED_MODEL", failed
    assert failed["error"]["parameters"]["reason"] == "wasm_unavailable"
    assert failed["result"] is None
    retry = result(send(h, "meshless_train", p, "auto", phase="actor", weights=frozen))
    assert not retry["engine_provenance"]["executed_in_rust"]
    same_critic(retry, frozen)
    assert frozen == original
