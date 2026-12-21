"""Critic-only VI requires same-stage terminal and physical RK4 evidence."""

import pytest

from control_lab.core.optimal_kernel_dispatch import resolve_kernel_route
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import UnsupportedModelError
from tests.unit.f1.test_rust_cov_rpc import forbidden, meshless, req


def bridge():
    return {
        "stages_attempted": True,
        "terminal_kernel": forbidden,
        "rust_kernels": {
            "domain_vi_fn": forbidden,
            "vjp_fn": forbidden,
            "retained_rk4": True,
        },
    }


def route(adapters, *, requested="rust_wasm", critic_only=True):
    return resolve_kernel_route(
        "optimal_control.meshless_train",
        requested,
        training_method="harmonic_vi",
        point_terminal=True,
        critic_only=critic_only,
        adapters=adapters,
    )


def test_admits_only_point_critic_with_domain_and_terminal_kernels():
    private = bridge()
    r = route(private)
    assert r.supported_stages == ("vi", "terminal_evaluation")
    assert r.adapter["terminal_fn"] is private["terminal_kernel"]
    assert r.adapter["domain_vi_fn"] is private["rust_kernels"]["domain_vi_fn"]
    assert r.stage_adapter("terminal_kernel") is None  # wrap once in the scientific branch
    assert route(private, requested="auto").adapter is None
    partial = route(private, critic_only=False)
    assert partial.adapter is None
    assert partial.fallback_reason == "main_method_uses_python_for_point_target"


@pytest.mark.parametrize("missing", ["domain_vi_fn", "terminal_kernel", "vjp_fn", "retained_rk4"])
def test_point_critic_without_every_capability_refuses_before_running(missing):
    private = bridge()
    (private if missing == "terminal_kernel" else private["rust_kernels"]).pop(missing)
    p = {
        **meshless(),
        "training_method": "harmonic_vi",
        "training": {
            "updates": 1,
            "warmup": 0,
            "points": 96,
            "validation_points": 8,
            "batch_size": 16,
        },
        "actor_hidden_layers": [4],
        "critic_hidden_layers": [4],
        "target": {"kind": "point_lqr", "point": [0] * 6},
    }
    response = dispatch(
        req("meshless_train", problem=p, engine="rust_wasm", phase="critic"),
        meshless_rust_kernels=private,
    )
    assert response["error"]["code"] == "UNSUPPORTED_MODEL"
    assert response["error"]["parameters"]["reason"] == "wasm_unavailable"


def test_terminal_evidence_outside_critic_does_not_satisfy_composition():
    r = route(bridge())
    critic = {
        "stage": "critic_vi",
        "executed_in_rust": True,
        "operation_counts": {"rust_saved_rk4_rows": 2, "rust_domain_rk4_rows": 2},
    }
    other = {
        "stage": "terminal_evaluation",
        "executed_in_rust": True,
        "operation_counts": {"rust_terminal_rows": 1},
    }
    with pytest.raises(UnsupportedModelError) as exc:
        r.require_execution([critic, other])
    assert exc.value.parameters["missing_execution_counts"] == ["rust_terminal_rows"]
    critic["operation_counts"]["rust_terminal_rows"] = 1
    r.require_execution([critic])
