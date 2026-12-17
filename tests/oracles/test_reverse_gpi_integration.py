"""Bind the independently derived affine oracle to the production adjoint."""

import numpy as np
import pytest

from control_lab.fuzzy.symbolic_qlpv import parse_expression
from control_lab.optimization.optimal_control.reverse_gpi_rk4 import harmonic_hold_vjp
from control_lab.optimization.optimal_control.reverse_gpi_tape import ReverseTape
from tests.oracles.test_reverse_gpi_oracles import expected_action_vjp


@pytest.mark.parametrize(("n", "m", "substeps"), [(6, 2, 1), (12, 4, 3), (20, 8, 5)])
@pytest.mark.parametrize("branch", ["exterior", "zero", "quadratic", "invalid"])
def test_production_adjoint_matches_closed_affine_oracle(n, m, substeps, branch):
    rng = np.random.default_rng(529)
    x, u = rng.normal(size=n), rng.normal(size=m)
    a = np.linspace(-0.7, 0.45, n)
    a[n // 2] = 0
    b = rng.normal(size=(n, m)) / n
    names = [f"x{i}" for i in range(n)] + [f"u{i}" for i in range(m)]
    tape = ReverseTape(
        [
            parse_expression(
                f"({a[i]:.17g})*{names[i]}"
                + "+"
                + "+".join(
                    f"({coef:.17g})*{name}" for coef, name in zip(b[i], names[n:], strict=True)
                )
            )
            for i in range(n)
        ],
        names,
    )

    def critic(y):
        w = 1 / (1 + np.exp(-0.4 * y.sum()))
        return float(w), np.full_like(y, 0.4 * w * (1 - w))

    def boundary(y):
        sy = y @ y
        return float(sy / (1 + sy)), 2 * y / (1 + sy) ** 2

    actual = harmonic_hold_vjp(
        tape,
        x,
        u,
        duration=0.3,
        substeps=substeps,
        inside=lambda _: True,
        action_valid=lambda _: branch != "invalid",
        terminal=lambda y: branch in ("zero", "quadratic") and not np.array_equal(y, x),
        cost=lambda y, v: (float(0.25 + y @ y + 0.7 * (v @ v)), 2 * y, 1.4 * v),
        critic=critic,
        boundary=boundary if branch == "quadratic" else None,
    )
    value, gradient = expected_action_vjp(x, u, a, b, 0.3, substeps, branch)
    assert actual.valid is (branch != "invalid")
    np.testing.assert_allclose(actual.value, value, rtol=0, atol=2e-13)
    np.testing.assert_allclose(actual.du, gradient, rtol=2e-11, atol=2e-13)
