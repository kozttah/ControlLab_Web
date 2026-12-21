"""The conventional GPI profile must demonstrate method work, not just testing."""

import pytest

from control_lab.core.optimal_kernel_dispatch import resolve_kernel_route
from control_lab.diagnostics import UnsupportedModelError
from tests.unit.f1.test_rust_cov_rpc import forbidden


def bridge():
    return {
        "point_gpi_attempted": True,
        "terminal_kernel": forbidden,
        "rust_gpi_kernels": {
            "domain_vi_fn": forbidden,
            "network_forward": forbidden,
            "network_vjp": forbidden,
            "retained_rk4": True,
        },
    }


def route(private, *, requested="rust_wasm", method="gpi"):
    return resolve_kernel_route(
        "optimal_control.meshless_train",
        requested,
        training_method=method,
        point_terminal=True,
        adapters=private,
    )


@pytest.mark.parametrize(
    "missing", ["domain_vi_fn", "network_vjp", "terminal_kernel", "retained_rk4"]
)
def test_gpi_refuses_missing_capabilities(missing):
    kernels = bridge()
    (kernels if missing == "terminal_kernel" else kernels["rust_gpi_kernels"]).pop(missing)
    r = route(kernels)
    assert r.force_unavailable
    assert r.fallback_reason == "wasm_unavailable"
    assert r.stage_adapter("rust_gpi_kernels") is None


def test_direct_and_auto_never_use_new_conventional_group():
    kernels = bridge()
    direct = route(kernels, method="direct_gpi")
    assert direct.stage_adapter("rust_gpi_kernels") is None
    assert direct.fallback_reason == "main_method_uses_python_for_point_target"
    assert route(kernels, requested="auto").stage_adapter("rust_gpi_kernels") is None


def test_diagnostic_rk4_cannot_satisfy_main_gpi():
    r = route(bridge())
    counts = {
        "rust_domain_rk4_rows": 60,
        "rust_terminal_rows": 10,
        "rust_actor_mlp_forward_rows": 8,
        "rust_actor_mlp_vjp_rows": 8,
    }
    row = {"stage": "diagnose", "operation_counts": counts, "executed_in_rust": True}
    with pytest.raises(UnsupportedModelError):
        r.require_execution([row])
    r.require_execution([{**row, "stage": "gpi"}])


def test_cancelled_conventional_science_never_yields_weights_or_holds_lock(monkeypatch):
    from control_lab.core.rpc import dispatch
    from control_lab.optimization.optimal_control import meshless_gpi
    from tests.unit.f1.test_rust_cov_rpc import meshless, req

    p = {
        **meshless(),
        "target": {"kind": "point_lqr", "point": [0] * 6},
        "training": {
            "updates": 1,
            "warmup": 0,
            "points": 96,
            "validation_points": 8,
            "batch_size": 16,
        },
        "actor_hidden_layers": [4],
        "critic_hidden_layers": [4],
    }
    called = []

    def stop(problem, **kwargs):
        assert kwargs["rust_gpi_kernels"]["ellipsoid_gpi"] is True
        called.append(problem.training_method)
        return {"status": "cancelled", "actor": {"partial": True}, "critic": {"partial": True}}

    monkeypatch.setattr(meshless_gpi, "train_meshless_gpi", stop)
    for _ in range(2):
        result = dispatch(
            req("meshless_train", problem=p, engine="rust_wasm"), meshless_rust_kernels=bridge()
        )
        assert result["error"]["code"] == "CANCELLED"
        assert result["result"] is None
    assert called == ["gpi", "gpi"]
