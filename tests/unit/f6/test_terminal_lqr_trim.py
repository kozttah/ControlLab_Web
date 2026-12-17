import numpy as np
import pytest

from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control.terminal_trim import solve_terminal_trim


def solve(f, phi, **kwargs):
    return solve_terminal_trim(
        f,
        phi,
        target=[0.4, 0.75],
        state_lower=[-2, -1],
        state_upper=[2, 1],
        action_lower=[-1],
        action_upper=[2],
        frozen_indices=(1,),
        dt=0.25,
        **kwargs,
    )


def test_trim_and_discrete_linearization_with_frozen_reference():
    # Explicit analytical held solution; x'=2x+u does not track via Euler.
    e = np.exp(0.5)

    def f(x, u):
        return np.array([2 * x[0] + u[0], 0])

    def integrate(x, u):
        return np.array([e * x[0] + ((e - 1) / 2) * u[0], x[1]])

    r = solve(f, integrate)
    np.testing.assert_allclose(r.x, [0.4, 0.75])
    np.testing.assert_allclose(r.u, [-0.8], atol=1e-9)
    np.testing.assert_allclose(r.A, [[e]], atol=1e-9)
    np.testing.assert_allclose(r.B, [[(e - 1) / 2]], atol=1e-9)
    assert r.active == (0,) and r.map_residual < 1e-9


def test_refuse_infeasible_point_and_cancel():
    def f(x, u):
        return [3 + u[0], 0]

    with pytest.raises(ValidationError, match="Nenhum equilíbrio"):
        solve(f, lambda x, u: x)
    with pytest.raises(CancelledError):
        solve(f, lambda x, u: x, cancelled=lambda: True)


def test_refuse_motion_in_declared_frozen_reference():
    with pytest.raises(ValidationError, match="referência não constante"):
        solve(lambda x, u: [0, 0], lambda x, u: x + [0, 0.01])


def test_refuse_unstabilizable_discrete_mode():
    def f(x, u):
        return [x[0] - 0.4, 0]

    with pytest.raises(ValidationError, match="não estabilizável"):
        solve(f, lambda x, u: [0.4 + np.exp(0.25) * (x[0] - 0.4), x[1]])
