import numpy as np
import pytest

from control_lab.diagnostics import CancelledError
from control_lab.fuzzy.symbolic_qlpv import parse_expression
from control_lab.optimization.optimal_control.reverse_gpi_rk4 import harmonic_hold_vjp
from control_lab.optimization.optimal_control.reverse_gpi_tape import ReverseTape

TAPE = ReverseTape([parse_expression("sin(x)+u*x"), parse_expression("x*y+u")], ["x", "y", "u"])


@pytest.mark.parametrize("terminal,boundary", [(False, False), (True, False), (True, True)])
def test_rk4_adjoint(terminal, boundary):
    dt, n = 0.15, 3
    x0, u0 = np.array([0.3, 0.2]), np.array([0.4])

    def stage_cost(x, u):
        return 1 + x @ x + u @ u, 2 * x, 2 * u

    def v(x):
        s = x @ x
        return s / (1 + s), 2 * x / (1 + s) ** 2

    def hit(x):
        return terminal and x[1] > 0.23

    def reference(x, u):
        z = x.copy()
        h = dt / n

        def f(a):
            return np.array([np.sin(a[0]) + u[0] * a[0], a[0] * a[1] + u[0]])

        for _ in range(n):
            a = f(z)
            b = f(z + h * a / 2)
            c = f(z + h * b / 2)
            d = f(z + h * c)
            z = z + h * (a + 2 * b + 2 * c + d) / 6
        s = dt * (stage_cost(x, u)[0] + stage_cost(z, u)[0]) / 2
        w = (v(z)[0] if boundary else 0) if hit(z) else v(z)[0]
        return (w + s * (1 - w)) / (1 + s * (1 - w))

    r = harmonic_hold_vjp(
        TAPE,
        x0,
        u0,
        duration=dt,
        substeps=n,
        inside=lambda x: np.max(abs(x)) < 1,
        action_valid=lambda u: np.max(abs(u)) < 1,
        terminal=hit,
        cost=stage_cost,
        critic=v,
        boundary=v if boundary else None,
    )
    assert r.valid and r.terminal == terminal
    assert r.value == pytest.approx(reference(x0, u0))
    h = 1e-6
    np.testing.assert_allclose(
        r.dx,
        [(reference(x0 + d, u0) - reference(x0 - d, u0)) / (2 * h) for d in h * np.eye(2)],
        atol=1e-9,
    )
    np.testing.assert_allclose(
        r.du, [(reference(x0, u0 + h) - reference(x0, u0 - h)) / (2 * h)], atol=1e-9
    )


def test_invalid_and_cancellation():
    kw = dict(
        duration=0.1,
        substeps=1,
        inside=lambda _: True,
        action_valid=lambda _: False,
        terminal=lambda _: False,
        cost=None,
        critic=None,
    )
    r = harmonic_hold_vjp(TAPE, np.array([0.3, 0.2]), np.array([0.4]), **kw)
    assert not r.valid and r.value == 1 and not r.du.any()
    with pytest.raises(CancelledError):
        harmonic_hold_vjp(
            TAPE, np.array([0.3, 0.2]), np.array([0.4]), cancel_check=lambda: True, **kw
        )
