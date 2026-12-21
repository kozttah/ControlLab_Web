"""Exact small examples for the generalized Nyquist test."""

import numpy as np
import pytest

from control_lab.core.controllers import DynamicController
from control_lab.core.models import StateSpace, TransferFunction
from control_lab.core.tensors import tensor_to_array
from control_lab.frequency.mimo import nyquist_generalized

W = np.logspace(-3, 3, 401)


def _diag(a, gains, *, d=None, dt=None):
    return StateSpace(
        A=np.diag(a),
        B=np.eye(len(a)),
        C=np.diag(gains),
        D=np.diag(d or [0.0] * len(a)),
        dt=dt,
    )


@pytest.mark.parametrize(
    ("ap", "gain", "expected"),
    [(1, 2, (1, -1, 0)), (-1, -2, (0, 1, 1)), (1, 0, (1, 0, 1))],
)
def test_counts_match_analytic_poles_including_hidden_mode(ap, gain, expected):
    # First determinant factor (s-ap+gain)/(s-ap), second factor (s+3)/(s+2).
    result = nyquist_generalized(_diag([ap, -2], [gain, 1]), omega=W, raise_on_error=True)
    p, n, z = expected
    data = result.data
    assert result.status == "success"
    assert data["n_open_loop_unstable_poles"] == p
    assert data["cw_encirclements_of_origin"] == n
    assert data["estimated_closed_loop_unstable_poles"] == z
    np.testing.assert_allclose(data["det_I_plus_L_positive"]["real"][0], (1 + gain / -ap) * 1.5)


def test_coarse_plot_does_not_misclassify_two_missed_turns():
    result = nyquist_generalized(_diag([1, 1], [2, 2]), omega=[100, 1_000])
    assert result.status == "inconclusive"
    assert result.data["stability_verdict"] == "inconclusive_grid"
    assert result.data["cw_encirclements_of_origin"] is None
    assert result.data["estimated_closed_loop_unstable_poles"] is None


@pytest.mark.parametrize("positive", [True, False])
def test_rectangular_with_dynamic_controller_and_feedback_sign(positive):
    # G=[1;2]/(s+2), K=[12,0]/(s+3); det(I±GK)=(s²+5s+6±12)/(s²+5s+6).
    plant = StateSpace(A=[[-2.0]], B=[[1.0]], C=[[1.0], [2.0]], D=[[0.0], [0.0]])
    ctrl = DynamicController(
        Ac=[[-3.0]], Bc=[[1.0, 0.0]], Cc=[[12.0]], Dc=[[0.0, 0.0]], feedback_sign="negative"
    )
    result = nyquist_generalized(
        plant, ctrl, omega=W, feedback_sign="positive" if positive else "negative"
    )
    assert result.status == "success"
    data = result.data
    assert data["estimated_closed_loop_unstable_poles"] == int(positive)
    assert data["cw_encirclements_of_origin"] == int(positive)
    assert data["limit_infinity"] == {"omega": None, "real": 1, "imag": 0}
    actual = np.asarray(data["det_I_plus_L_positive"]["real"]) + 1j * np.asarray(
        data["det_I_plus_L_positive"]["imag"]
    )
    np.testing.assert_allclose(
        actual,
        1 + (-1 if positive else 1) * 12 / ((1j * np.r_[0, W] + 2) * (1j * np.r_[0, W] + 3)),
        atol=1e-12,
    )


def test_boundary_gaps_and_algebraic_singularity_are_not_certificates():
    plant = StateSpace(A=[[0.0, -4.0], [4.0, 0.0]], B=np.eye(2), C=np.eye(2), D=np.zeros((2, 2)))
    axes = nyquist_generalized(plant, omega=np.array([1.0, 2.3, 5.1, 13.0]))
    # A - I has eigenvalues -1 ± 4j. Both open-loop poles are bypassed.
    assert axes.status == "warning"
    assert axes.data["stability_verdict"] == "stable_under_nyquist_criterion"
    assert sum(s["kind"] == "indentation" for s in axes.data["contour_segments"]) == 2
    for segment in axes.data["segments"]:
        w = [point["omega"] for point in segment]
        assert not min(w) < 4 < max(w)
        assert not min(w) < -4 < max(w)
    malformed = nyquist_generalized(_diag([-1, -2], [1, 1], d=[-1, 0]), omega=W)
    assert malformed.status == "inconclusive"
    assert malformed.data["stability_verdict"] == "inconclusive_feedthrough"
    # G(s)=-1/(s+1): accepted algebraic closure, but closed-loop pole at 0.
    marginal = nyquist_generalized(_diag([-1, -2], [-1, 1]), omega=W)
    assert marginal.status == "inconclusive"
    assert marginal.data["stability_verdict"] == "inconclusive_boundary_poles"


def test_tf_is_illustrative_without_an_explicit_realization():
    tf = nyquist_generalized(TransferFunction([1], [1, 2]), omega=W)
    assert tf.status == "inconclusive"
    assert tf.data["segments"]
    assert tf.data["stability_verdict"] == "inconclusive_realization"


@pytest.mark.parametrize(
    ("a", "gain", "expected"), [(1.3, 0.7, (1, -1, 0)), (0.4, -0.9, (0, 1, 1))]
)
def test_discrete_orientation_includes_pi_over_dt(a, gain, expected):
    # det(I+GK)=(z-a+gain)/(z-a). Other mode is stable with K=I.
    result = nyquist_generalized(
        _diag([a, 0.2], [gain, 0.05], dt=0.2), omega=np.linspace(0.001, 100, 800)
    )
    assert result.status == "warning"
    p, n, z = expected
    assert result.data["n_open_loop_unstable_poles"] == p
    assert result.data["cw_encirclements_of_origin"] == n
    assert result.data["estimated_closed_loop_unstable_poles"] == z
    assert result.data["limit_infinity"] is None
    assert tensor_to_array(result.data["omega"], expected_ndim=1)[-1] == pytest.approx(np.pi / 0.2)
    assert max(point["omega"] for seg in result.data["segments"] for point in seg) <= np.pi / 0.2


def test_discrete_circle_boundary_and_incompatible_dt():
    marginal = nyquist_generalized(
        _diag([-1], [1], dt=0.2), omega=np.linspace(0.001, np.pi / 0.2, 400)
    )
    # The open pole at -1 is bypassed and the closed pole is -2.
    assert marginal.status == "warning"
    assert marginal.data["stability_verdict"] == "unstable_under_nyquist_criterion"
    assert marginal.data["cw_encirclements_of_origin"] == 1
    assert any(w.code == "NYQUIST_POLES_ON_UNIT_CIRCLE" for w in marginal.warnings)
    incompatible = nyquist_generalized(
        _diag([0.4], [0.1], dt=0.2), _diag([0.4], [0.1], dt=0.3), omega=W
    )
    assert incompatible.status == "failure"
    assert incompatible.error.code == "DIMENSION_MISMATCH"


def test_near_axis_unstable_pole_is_not_an_integrator():
    data = nyquist_generalized(_diag([1e-10, -1], [1, 1])).data
    assert data["n_open_loop_boundary_poles"] == 0
    assert data["n_open_loop_unstable_poles"] == 1
    assert data["cw_encirclements_of_origin"] == -1
    assert all(s["kind"] != "indentation" for s in data["contour_segments"])
