"""Balanced truncation is accepted only if interconnection proof still holds."""

import pytest

from control_lab.core.models import StateSpace
from control_lab.diagnostics import UnsupportedModelError
from control_lab.frequency.mimo.robust_reduction import reduce_robust_controller


def test_weak_mode_reduction_leaves_original_and_meets_same_target():
    g = StateSpace(A=[[-2.0]], B=[[1.0]], C=[[2.0]], D=[[0.0]])
    k = StateSpace(A=[[-3.0, 0.0], [0.0, -12.0]], B=[[1.0], [0.03]], C=[[0.9, 0.04]], D=[[0.5]])
    reduced, report = reduce_robust_controller(g, k, "input_multiplicative", 0.10, 1)
    assert reduced is not None and report["status"] == "certified"
    assert k.n_states == report["original_order"] == 2
    assert reduced.n_states == report["reduced_order"] == 1
    assert reduced.D[0, 0] == k.D[0, 0]
    assert report["reduced"]["joint_upper_bound"] < 1.0


def test_bad_reduction_never_returns_controller_for_registration():
    g = StateSpace(A=[[1.0]], B=[[1.0]], C=[[1.0]], D=[[0.0]])
    k = StateSpace(A=[[-2.0]], B=[[1.0]], C=[[4.0]], D=[[0.0]])
    result, report = reduce_robust_controller(
        g, k, "input_multiplicative", 0.01, 0, gamma_target=8.0
    )
    assert report["original"]["performance_status"] == "certified"
    assert result is None and report["reduced"]["status"] == "nominal_not_certified"


def test_standalone_integrator_cannot_be_reduced_with_stable_truncation():
    ki = StateSpace(A=[[0.0]], B=[[1.0]], C=[[1.0]], D=[[0.0]])
    with pytest.raises(UnsupportedModelError):
        reduce_robust_controller([[1.0]], ki, "additive", 0.01, 0)
