"""Point VI R/B admission cannot use diagnostic or teacher counts as actor evidence."""

import pytest

from control_lab.core.optimal_kernel_dispatch import resolve_kernel_route
from control_lab.diagnostics import UnsupportedModelError
from tests.unit.f1.test_rust_cov_point_vi import bridge, forbidden


def routing(private, *, enabled=True, actor_uses_b=False, engine="rust_wasm"):
    return resolve_kernel_route(
        "optimal_control.meshless_train",
        engine,
        training_method="harmonic_vi",
        point_terminal=True,
        refit=True,
        refit_rb=enabled,
        refit_has_b=actor_uses_b,
        adapters=private,
    )


def capable():
    private = bridge()
    private["point_refit_rb_attempted"] = True
    private["rust_kernels"].update(
        network_forward=forbidden,
        network_vjp=forbidden,
    )
    return private


@pytest.mark.parametrize("actor_uses_b", [False, True])
def test_actor_and_teacher_each_need_actual_evidence(actor_uses_b):
    r = routing(capable(), actor_uses_b=actor_uses_b)
    assert r.required_execution_stage == "critic_teacher"
    actor = {
        "stage": "actor_refine",
        "executed_in_rust": True,
        "operation_counts": {"rust_actor_mlp_forward_rows": 1, "rust_actor_mlp_vjp_rows": 1},
    }
    scientific = dict(rust_domain_rk4_rows=3, rust_saved_rk4_rows=2, rust_terminal_rows=4)
    teacher = {
        "stage": "critic_teacher",
        "executed_in_rust": True,
        "operation_counts": scientific,
    }
    with pytest.raises(UnsupportedModelError):
        r.require_execution([teacher])
    if actor_uses_b:
        with pytest.raises(UnsupportedModelError) as incomplete:
            r.require_execution([teacher, actor])
        assert incomplete.value.parameters["missing_execution_counts"] == list(scientific)
        actor["operation_counts"].update(scientific)
    r.require_execution([teacher, actor])


def test_worker_unavailable_has_no_silent_refit_fallback_for_opted_in_profile():
    private = capable()
    private.pop("rust_kernels")  # even a 404 with no available kernels keeps the intent
    r = routing(private)
    assert r.force_unavailable
    assert r.fallback_reason == "wasm_unavailable"
    assert r.adapter is None


def test_unsupported_terms_and_auto_do_not_admit_composition():
    partial = routing(capable(), enabled=False)
    assert partial.supported_stages == ("terminal_evaluation",)
    assert partial.fallback_reason == "main_method_uses_python_for_point_target"
    assert routing(capable(), engine="auto").adapter is None
