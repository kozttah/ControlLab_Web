"""Point direct GPI separates fixed-policy work from the retained actor adjoint."""

import pytest

from control_lab.core.optimal_kernel_dispatch import resolve_kernel_route
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import UnsupportedModelError
from tests.unit.f1.test_rust_cov_rpc import forbidden, meshless, req


def bridge():
    return {
        "point_direct_gpi_attempted": True,
        "terminal_kernel": forbidden,
        "rust_direct_gpi_kernels": {
            "domain_vi_fn": forbidden,
            "vjp_fn": forbidden,
            "network_forward": forbidden,
            "network_vjp": forbidden,
            "retained_rk4": True,
        },
    }


def route(private, engine="rust_wasm"):
    return resolve_kernel_route(
        "optimal_control.meshless_train",
        engine,
        training_method="direct_gpi",
        point_terminal=True,
        adapters=private,
    )


@pytest.mark.parametrize("missing", ["domain_vi_fn", "vjp_fn", "terminal_kernel", "retained_rk4"])
def test_direct_requires_adjoint_capability_not_present_in_conventional(missing):
    private = bridge()
    (private if missing == "terminal_kernel" else private["rust_direct_gpi_kernels"]).pop(missing)
    r = route(private)
    assert r.force_unavailable and r.fallback_reason == "wasm_unavailable"
    assert r.stage_adapter("rust_direct_gpi_kernels") is None


def test_critic_proof_cannot_be_satisfied_by_actor_or_diagnosis():
    r = route(bridge())
    assert r.required_execution_stage == "critic_fixed"
    assert not route(bridge(), "auto").stage_adapter("rust_direct_gpi_kernels")
    evidence = {
        "stage": "actor_direct",
        "executed_in_rust": True,
        "operation_counts": {"rust_domain_rk4_rows": 7, "rust_terminal_rows": 3},
    }
    with pytest.raises(UnsupportedModelError):
        r.require_execution([evidence])
    r.require_execution([{**evidence, "stage": "critic_fixed"}])


@pytest.mark.parametrize("bad", ["gauss_newton", "warmup"])
def test_incompatible_direct_never_calls_any_kernel(bad):
    p = {
        **meshless(),
        "training_method": "direct_gpi",
        "training": {
            "updates": 1,
            "warmup": int(bad == "warmup"),
            "batch_size": 16,
            "points": 96,
            "validation_points": 8,
        },
        "use_gauss_newton": bad == "gauss_newton",
        "target": {"kind": "point_lqr", "point": [0] * 6},
    }
    response = dispatch(
        req("meshless_train", problem=p, engine="rust_wasm"), meshless_rust_kernels=bridge()
    )
    assert response["error"]["code"] == "VALIDATION_ERROR"
    assert response["result"] is None


def test_cancelled_direct_science_never_yields_weights_or_holds_lock(monkeypatch):
    from control_lab.optimization.optimal_control import meshless_gpi

    p = {
        **meshless(),
        "training_method": "direct_gpi",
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
        assert kwargs["rust_direct_gpi_kernels"]["ellipsoid_direct_gpi"] is True
        called.append(problem.training_method)
        return {"status": "cancelled", "actor": {"partial": True}, "critic": {"partial": True}}

    monkeypatch.setattr(meshless_gpi, "train_meshless_gpi", stop)
    for _ in range(2):
        result = dispatch(
            req("meshless_train", problem=p, engine="rust_wasm"), meshless_rust_kernels=bridge()
        )
        assert result["error"]["code"] == "CANCELLED"
        assert result["result"] is None
    assert called == ["direct_gpi", "direct_gpi"]
