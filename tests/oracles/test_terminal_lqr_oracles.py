"""Executable independent fixtures for terminal LQR (no production solver imports)."""

import math
from fractions import Fraction

import pytest

F = Fraction


def riccati_reference():
    """Scalar held integrator: h=1, A=B=1, Q=2, R=1."""
    p = math.sqrt(3)
    k = (p + 1) / (2 + p)
    return p, k


def test_riccati_with_trapezoidal_cross_term():
    p, k = riccati_reference()
    # Direct expansion: g=e²+(e+v)²+v², so (Qd,S,Rd)=(2,1,2).
    # Completing the square in g+P(e+v)² gives the stated P and K.
    assert 2 - (p + 1) ** 2 / (2 + p) == pytest.approx(0, abs=1e-14)
    assert abs(1 - k) < 1
    for e in (-1.0, 0.25, 1.0):
        v = -k * e
        next_e = e + v
        stage = e**2 + next_e**2 + v**2
        assert p * (next_e**2 - e**2) == pytest.approx(-stage, abs=1e-14)


def test_asymmetric_constraints_and_between_sample_counterexample():
    p, k = riccati_reference()
    # x* = 0 and u* = 1/4; x in [-1,2], u in [0,1].
    r = min(1.0, 2.0, 0.25 / k, 0.75 / k)
    rho = p * r**2
    assert rho == pytest.approx(p * (0.25 / k) ** 2, abs=1e-14)
    assert 0.25 - k * r == pytest.approx(0, abs=1e-14)
    assert 0.25 + k * r < 1
    assert p * ((1 - k) * r) ** 2 < rho
    # Independent held trajectory with identical endpoints and unsafe interior.
    # x''=-8, x(0)=0, x'(0)=4, so x(t)=4t(1-t). A sampled x≤1/2
    # check is insufficient even though both endpoints are strictly feasible.
    path = lambda t: 4 * t * (1 - t)  # noqa: E731
    assert path(F(0)) == path(F(1)) == 0
    assert path(F(1, 2)) == 1 > F(1, 2)


def test_first_contact_and_internal_start_reference():
    # x+=x+u, effective target |x|<=1/8, local u=-x; outside u=-1/4.
    starts = (F(5, 8), F(1, 8))
    for initial, expected_contact, expected_external_cost in (
        (starts[0], 2, F(2)),
        (starts[1], 0, F(0)),
    ):
        x = initial
        contact = 0 if abs(x) <= F(1, 8) else None
        branch, cost = [], F(0)
        for k in range(3):
            local = abs(x) <= F(1, 8)
            branch.append(local)
            x += -x if local else -F(1, 4)
            if contact is None:
                cost += 1
                if abs(x) <= F(1, 8):
                    contact = k + 1
        assert contact == expected_contact and cost == expected_external_cost
        assert branch == [i >= expected_contact for i in range(3)]
        assert x == 0
    # With terminal cost P e², first contact e=1/8 contributes separately.
    p, _ = riccati_reference()
    terminal = p / 64
    assert terminal / (1 + terminal) == pytest.approx(math.sqrt(3) / (64 + math.sqrt(3)))
