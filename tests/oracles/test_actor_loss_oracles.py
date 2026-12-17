"""Offline F9 oracles for harmonic D and the detached score in E."""

from itertools import product

import numpy as np
import pytest
from numpy.polynomial.hermite import hermgauss


def transport(s, w):
    return 1 - (1 - w) / (1 + s * (1 - w))


def closed_trajectory(theta, count):
    """Held affine closed loop: x+ = (0.91+0.32 theta)x+0.13."""
    a = 0.91 + 0.32 * theta
    t = np.arange(count + 1)
    x = np.array([a**n * 0.65 + 0.13 * sum(a**j for j in range(n)) for n in t])
    dx = np.array(
        [
            0.0
            if n == 0
            else 0.32
            * (n * a ** (n - 1) * 0.65 + 0.13 * sum(j * a ** (j - 1) for j in range(1, n)))
            for n in t
        ]
    )
    u, du = theta * x[:-1], x[:-1] + theta * dx[:-1]
    cost = 0.2 * (0.1 + (x[:-1] ** 2 + x[1:] ** 2) / 2 + 0.7 * u**2)
    dcost = 0.2 * (x[:-1] * dx[:-1] + x[1:] * dx[1:] + 1.4 * u * du)
    return x, dx, cost, dcost


def d16_reference(theta, branch, count):
    x, dx, g, dg = closed_trajectory(theta, count)
    if branch == "violation":
        return 1.0, 0.0
    if branch == "zero_contact":
        w, dw = 0.0, 0.0
    else:
        v = x[-1] ** 2
        w, dw = v / (1 + v), 2 * x[-1] * dx[-1] / (1 + v) ** 2
    return transport(sum(g), w), ((1 - w) ** 2 * sum(dg) + dw) / (1 + sum(g) * (1 - w)) ** 2


@pytest.mark.parametrize(
    "branch,count",
    [("truncate", 16), ("zero_contact", 5), ("quadratic_contact", 5), ("violation", 4)],
)
def test_d16_history_and_active_branches_oracle(branch, count):
    def independently_unrolled(theta):
        x, s = 0.65, 0.0
        for _ in range(count):
            u = theta * x
            y = 0.91 * x + 0.32 * u + 0.13
            s += 0.2 * (0.1 + (x * x + y * y) / 2 + 0.7 * u * u)
            x = y
        if branch == "violation":
            return 1.0
        w = 0.0 if branch == "zero_contact" else x * x / (1 + x * x)
        return transport(s, w)

    theta, eps = 0.21, 2e-6
    val, grad = d16_reference(theta, branch, count)
    assert val == pytest.approx(independently_unrolled(theta), abs=2e-14)
    fd = (independently_unrolled(theta + eps) - independently_unrolled(theta - eps)) / (2 * eps)
    assert grad == pytest.approx(fd, rel=1e-8, abs=1e-9)


def reinforce_expectations(theta, baseline=True):
    """Gauss-Hermite integrates independent two-step standard-normal noise."""
    z, wt = hermgauss(24)
    sigma = 0.17
    expected = score = baseline_score = 0.0
    for i, j in product(range(24), repeat=2):
        x, s, grad_log, control_variate = 0.35, 0.0, 0.0, 0.0
        for k in (i, j):
            mean = theta * (1 + x)
            pre = mean + sigma * np.sqrt(2) * z[k]
            # This is ∂theta log N(pre; mean, sigma²) at detached x and pre.
            ell = (pre - mean) * (1 + x) / sigma**2
            b = transport(s, x * x / (1 + x * x))
            control_variate += ell * b
            grad_log += ell
            u = np.tanh(pre)
            y = 0.81 * x + 0.29 * u
            s += 0.2 * (0.05 + (x * x + y * y) / 2 + 0.3 * u * u)
            x = y
        ret = transport(s, x * x / (1 + x * x))
        weight = wt[i] * wt[j] / np.pi
        expected += weight * ret
        baseline_score += weight * control_variate
        score += weight * (ret * grad_log - (control_variate if baseline else 0.0))
    return expected, score, baseline_score


def test_reinforce_joint_score_equals_gradient_in_expectation():
    theta, eps = 0.24, 3e-6
    _, estimate, cv = reinforce_expectations(theta)
    _, no_baseline, _ = reinforce_expectations(theta, False)
    fd = (reinforce_expectations(theta + eps)[0] - reinforce_expectations(theta - eps)[0]) / (
        2 * eps
    )
    assert abs(cv) < 2e-13
    assert abs(estimate - no_baseline) < 2e-13
    assert abs(estimate - fd) < 2e-9


@pytest.mark.parametrize(("x", "expected"), [(0.05, -0.5), (0.2, -1.0), (-0.2, 1.0)])
def test_projected_teacher_closed_constrained_minimum(x, expected):
    # x+ = x + .1u, unit held stage cost, critic V(y)=y². H is
    # strictly increasing in V, so projection gives the analytic minimizer.
    optimum = float(np.clip(-x / 0.1, -1.0, 1.0))

    def score(u):
        v = (x + 0.1 * u) ** 2
        return transport(0.1, v / (1 + v))

    assert optimum == pytest.approx(expected)
    assert score(optimum) <= min(score(u) for u in np.linspace(-1, 1, 41))
