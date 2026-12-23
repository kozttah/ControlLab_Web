"""Rollback only to an evaluated, stationary adaptive level."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.diagnostics import (
    CancelledError,
    NumericalInconclusiveError,
    ResourceLimitError,
    ValidationError,
)
from control_lab.optimization.optimal_control import adaptive as implementation
from tests.unit.f6.test_optimal_control_adaptive import fixture_problem
from tests.unit.f6.test_optimal_control_adaptive_tensor import adaptive_problem


def _assert_retained(result, capped):
    assert result.solution.converged
    assert result.history[-1].sampled_defect == capped.history[-1].sampled_defect
    assert result.history[-1].level == capped.history[-1].level
    np.testing.assert_array_equal(result.transport.mesh.nodes, capped.transport.mesh.nodes)
    np.testing.assert_array_equal(result.solution.values, capped.solution.values)
    np.testing.assert_array_equal(result.solution.policy, capped.solution.policy)


@pytest.mark.parametrize("limit", [1, None])
@pytest.mark.parametrize("dimension", [1, 2, 3])
@pytest.mark.parametrize(
    "stage", ["transport", "policy", "indicators", "refinement", "prolongation"]
)
@pytest.mark.parametrize(
    "error,status",
    [
        (ResourceLimitError, "resource_limit"),
        (NumericalInconclusiveError, "numerical_inconclusive"),
    ],
)
def test_late_typed_failure_retains_evaluated_policy(
    monkeypatch, limit, dimension, stage, error, status
):
    p = fixture_problem() if dimension == 2 else adaptive_problem(dimension)
    p = replace(p, max_refinements=limit)
    capped = implementation.solve_adaptive(replace(p, max_refinements=0))
    assert capped.status == "refinement_limit" and capped.solution.converged
    stages = []
    mesh_cls = implementation.AdaptiveMesh if dimension == 2 else implementation.AdaptiveTensorMesh
    owner, name = {
        "transport": (implementation, "build_transport"),
        "policy": (implementation, "solve_policy"),
        "indicators": (
            implementation,
            "sampled_bellman_defects" if dimension == 2 else "_tensor_indicators",
        ),
        "refinement": (mesh_cls, "refine"),
        "prolongation": (mesh_cls, "interpolate"),
    }[stage]
    original = getattr(owner, name)

    def injected(*args, **kwargs):
        if stages:
            raise error("falha tardia injetada")
        return original(*args, **kwargs)

    monkeypatch.setattr(owner, name, injected)
    result = implementation.solve_adaptive(p, progress=stages.append)
    assert result.status == status and result.failed_stage == stage and result.failed_level == 1
    assert len(stages) == len(result.history) == 1
    _assert_retained(result, capped)
    if error is NumericalInconclusiveError:
        assert "falha tardia injetada" in result.numerical_reason
        assert result.resource_reason is None
    else:
        assert result.resource_reason == "resource_limit"
        assert result.numerical_reason is None


@pytest.mark.parametrize("error", [NumericalInconclusiveError, ResourceLimitError, ValidationError])
def test_first_level_failure_escapes(monkeypatch, error):
    def injected(*args, **kwargs):
        raise error("falha inicial")

    monkeypatch.setattr(implementation, "solve_policy", injected)
    with pytest.raises(error, match="falha inicial"):
        implementation.solve_adaptive(fixture_problem())


def test_invalid_late_candidate_escapes(monkeypatch):
    p = fixture_problem()
    stages = []
    original = implementation.solve_policy

    def injected(*args, **kwargs):
        if stages:
            raise ValidationError("erro de contrato")
        return original(*args, **kwargs)

    monkeypatch.setattr(implementation, "solve_policy", injected)
    with pytest.raises(ValidationError, match="erro de contrato"):
        implementation.solve_adaptive(p, progress=stages.append)


def test_deadline_returns_completed_policy_and_explicit_cancel_wins():
    p = replace(fixture_problem(), max_refinements=None)
    capped = implementation.solve_adaptive(replace(p, max_refinements=0))
    stages = []
    result = implementation.solve_adaptive(
        p, progress=stages.append, deadline_check=lambda: bool(stages)
    )
    assert result.status == "resource_limit" and result.resource_reason == "adaptive_deadline"
    assert result.failed_stage == "refinement" and result.failed_level == 1
    _assert_retained(result, capped)
    with pytest.raises(ResourceLimitError, match="Prazo disponível"):
        implementation.solve_adaptive(p, deadline_check=lambda: True)
    stages.clear()
    with pytest.raises(CancelledError):
        implementation.solve_adaptive(
            p,
            progress=stages.append,
            deadline_check=lambda: bool(stages),
            cancel_check=lambda: bool(stages),
        )


@pytest.mark.parametrize("dimension", [1, 2, 3])
def test_native_rust_late_indicator_inconclusive_retains_policy(monkeypatch, dimension):
    from control_lab.optimization.optimal_control.rust_bridge import (
        advance_transport_native,
        solve_howard_native,
    )

    p = fixture_problem() if dimension == 2 else adaptive_problem(dimension)
    p = replace(p, max_refinements=None)
    kwargs = dict(
        engine="rust_wasm",
        advance_kernel=advance_transport_native,
        howard_kernel=solve_howard_native,
    )
    capped = implementation.solve_adaptive(replace(p, max_refinements=0), **kwargs)
    stages = []
    name = "sampled_bellman_defects" if dimension == 2 else "_tensor_indicators"
    original = getattr(implementation, name)

    def injected(*args, **kwargs):
        if stages:
            raise NumericalInconclusiveError("falha tardia no indicador")
        return original(*args, **kwargs)

    monkeypatch.setattr(implementation, name, injected)
    result = implementation.solve_adaptive(p, progress=stages.append, **kwargs)
    assert result.status == "numerical_inconclusive" and result.failed_stage == "indicators"
    assert result.failed_level == 1
    _assert_retained(result, capped)
