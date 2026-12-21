"""R/B explicit refit must not silently become terminal-only with missing Wasm."""

from tests.unit.f7.rust_cov_route_browser import result, send
from tests.unit.f7.rust_point_rb_browser import frozen_critic, point_refit, same_critic
from tests.unit.f7.rust_point_vi_absent_browser import impaired_wasm  # noqa: F401


def test_point_refit_failed_backend_is_not_successful_terminal_only(impaired_wasm):  # noqa: F811
    h, _mode, hits = impaired_wasm
    p = point_refit("RB")
    frozen = frozen_critic(h, p)
    failed = send(h, "meshless_train", p, phase="actor", weights=frozen)
    assert hits and failed["error"]["code"] == "UNSUPPORTED_MODEL", failed
    assert failed["error"]["parameters"]["reason"] == "wasm_unavailable"
    assert failed["result"] is None
    retry = result(send(h, "meshless_train", p, "auto", phase="actor", weights=frozen))
    assert not retry["engine_provenance"]["executed_in_rust"]
    same_critic(retry, frozen)
