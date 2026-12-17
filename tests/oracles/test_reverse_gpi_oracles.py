"""Independent F9 references: no imports from the numerical kernel."""

import numpy as np
import pytest


def rollout_rk4(x, u, f, dt, substeps):
    h = dt / substeps
    for _ in range(substeps):
        k1 = f(x, u)
        k2 = f(x + h * k1 / 2, u)
        k3 = f(x + h * k2 / 2, u)
        k4 = f(x + h * k3, u)
        x = x + h * (k1 + 2 * k2 + 2 * k3 + k4) / 6
    return x


def affine_closed(x, u, a, b, dt, substeps):
    """Closed RK4 polynomial on diagonal affine dynamics."""
    h = dt / substeps
    z = h * a
    r = 1 + z + z**2 / 2 + z**3 / 6 + z**4 / 24
    e = h * (1 + z / 2 + z**2 / 6 + z**3 / 24)
    dx = r**substeps
    du = (e * sum(r**k for k in range(substeps)))[:, None] * b
    return dx * x + du @ u, dx, du


def expected_action_vjp(x, u, a, b, dt, steps, branch):
    y, _, jac = affine_closed(x, u, a, b, dt, steps)
    sx, sy = x @ x, y @ y
    cost = dt * (0.25 + (sx + sy) / 2 + 0.7 * (u @ u))
    dcost = dt * (jac.T @ y + 1.4 * u)
    if branch == "invalid":
        return 1.0, np.zeros_like(u)
    if branch == "zero":
        w, dw = 0.0, np.zeros_like(y)
    elif branch == "quadratic":
        w, dw = sy / (1 + sy), 2 * y / (1 + sy) ** 2
    else:
        w = 1 / (1 + np.exp(-0.4 * y.sum()))
        dw = np.full_like(y, 0.4 * w * (1 - w))
    d = 1 + cost * (1 - w)
    return 1 - (1 - w) / d, (jac.T @ dw + (1 - w) ** 2 * dcost) / d**2


@pytest.mark.parametrize("n,m,steps", [(6, 2, 1), (12, 4, 3), (20, 8, 5)])
@pytest.mark.parametrize("branch", ["exterior", "zero", "quadratic", "invalid"])
def test_reverse_rk4_closed_affine_oracle(n, m, steps, branch):
    rng = np.random.default_rng(529)
    x, u = rng.normal(size=n), rng.normal(size=m)
    a = np.linspace(-0.7, 0.45, n)
    a[n // 2] = 0
    b = rng.normal(size=(n, m)) / n
    dt = 0.3

    def score(action):
        y = rollout_rk4(x, action, lambda q, v: a * q + b @ v, dt, steps)
        g = dt * (0.25 + (x @ x + y @ y) / 2 + 0.7 * (action @ action))
        if branch == "invalid":
            return 1.0
        if branch == "zero":
            w = 0.0
        elif branch == "quadratic":
            w = (y @ y) / (1 + y @ y)
        else:
            w = 1 / (1 + np.exp(-0.4 * y.sum()))
        return 1 - (1 - w) / (1 + g * (1 - w))

    val, gradient = expected_action_vjp(x, u, a, b, dt, steps, branch)
    np.testing.assert_allclose(val, score(u), rtol=0, atol=2e-14)
    v = rng.normal(size=m)
    h = 2e-5
    np.testing.assert_allclose(
        gradient @ v,
        (score(u + h * v) - score(u - h * v)) / (2 * h),
        rtol=5e-7,
        atol=5e-10,
    )
