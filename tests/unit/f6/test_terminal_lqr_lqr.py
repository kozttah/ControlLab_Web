import numpy as np

from control_lab.optimization.optimal_control.terminal_lqr import solve_terminal_lqr
from control_lab.optimization.optimal_control.terminal_trim import TerminalTrim


def test_cross_term_riccati_and_command_margin():
    a, b, dt = 1.2, 0.2, 0.2
    trim = TerminalTrim(
        np.array([0.0]), np.array([0.0]), (0,), np.array([[a]]), np.array([[b]]), 0, 0
    )

    def transition(x, u):
        return a * x + b * u

    result = solve_terminal_lqr(
        trim,
        transition,
        dt=dt,
        state_lower=[-2],
        state_upper=[1],
        action_lower=[-0.3],
        action_upper=[0.6],
        Q=[[2]],
        R=[[3]],
    )
    q, s, r = dt * (1 + a * a), dt * a * b, dt * (3 + b * b)
    # Multiply scalar DARE by R_d + B' P B and solve quadratic independently.
    roots = np.roots([b * b, r * (1 - a * a) - q * b * b + 2 * a * b * s, s * s - q * r])
    p = max(roots)
    np.testing.assert_allclose(result.P, [[p]], rtol=1e-10)
    k = (b * p * a + s) / (r + b * b * p)
    np.testing.assert_allclose(result.K, [[k]], rtol=1e-10)
    np.testing.assert_allclose(result.rho, 0.81 * p * min(1, 0.3 / k) ** 2)
    assert result.verification["method"] == "sampled_numerical"
    assert result.verification["sampled_alpha"] > 0


def test_nonlinear_check_shrinks_region_without_saturating():
    trim = TerminalTrim(
        np.array([0.0]), np.array([0.0]), (0,), np.array([[0.7]]), np.array([[1.0]]), 0, 0
    )

    def transition(x, u):
        return 0.7 * x + u + 3 * x**3

    result = solve_terminal_lqr(
        trim,
        transition,
        dt=1,
        state_lower=[-1],
        state_upper=[1],
        action_lower=[-1],
        action_upper=[1],
        Q=[[1]],
        R=[[20]],
    )
    assert result.verification["shrink_steps"] > 0
    assert result.spectral_radius < 1
