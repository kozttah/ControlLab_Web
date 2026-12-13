"""Physical frequency-response oracles independent of the LFT realization."""

from __future__ import annotations

import numpy as np
import pytest

from control_lab.core.models import StateSpace, TransferFunction
from control_lab.diagnostics import ControlLabError
from control_lab.frequency.mimo.robustness import (
    TOPOLOGIES,
    FirstOrderWeight,
    analyze_uncertainty,
    synthesize_uncertainty,
    uncertainty_plant,
)
from control_lab.frequency.mimo.synthesis import _build_closed_loop_tzw

G = StateSpace(
    A=[[-1, 0.2], [-0.3, -2]],
    B=[[1, 0.3], [0.5, 2]],
    C=[[1, 0.4], [0.1, 1]],
    D=[[0.12, 0.03], [0.02, 0.05]],
)
K0 = np.array([[0.9, -0.25], [0.15, 1.4]])
W = FirstOrderWeight(dc_gain=0.25, hf_gain=0.4, corner=2.0)
I2 = np.eye(2)


def response(s: StateSpace, omega: float) -> np.ndarray:
    return (
        s.C @ np.linalg.solve(1j * omega * np.eye(s.n_states) - s.A, s.B) + s.D
        if s.n_states
        else s.D
    )


def as_ss(mats) -> StateSpace:
    return StateSpace(A=mats[0], B=mats[1], C=mats[2], D=mats[3])


@pytest.mark.parametrize("topology", TOPOLOGIES)
def test_return_equals_independent_perturbation_injection(topology):
    # Transfer identities via the physical summing equations, including feedthrough.
    k = StateSpace(A=np.empty((0, 0)), B=np.empty((0, 2)), C=np.empty((2, 0)), D=-K0)
    realized = as_ss(_build_closed_loop_tzw(uncertainty_plant(G, topology, W), k))
    for omega in [0.0, 0.12, 1.9, 150.0]:
        g = response(G, omega)
        w = (0.4j * omega + 0.5) / (1j * omega + 2.0)
        drive = g * w if topology == "input_multiplicative" else I2 * w
        y = np.linalg.solve(I2 + g @ K0, drive)
        u = -K0 @ y
        q = g @ u if topology == "output_multiplicative" else u
        np.testing.assert_allclose(response(realized, omega), q, atol=1e-12)


def test_structured_vs_full_has_an_exact_radius_gap():
    # M=[0, -2; -.2, 0]. For diagonal Δ, det(I2-MΔ)=1-.4*δ1δ2.
    M = [[0.0, 2.0], [0.2, 0.0]]
    full = analyze_uncertainty(np.zeros((2, 2)), M, "additive", 1.0, "full")
    diag = analyze_uncertainty(np.zeros((2, 2)), M, "additive", 1.0, "diagonal")
    assert full["status"] == "not_certified"
    assert full["radius_lower_bound"] == pytest.approx(0.5)
    assert diag["status"] == "certified"
    assert diag["upper_bound"] == pytest.approx(np.sqrt(0.4), abs=1e-6)
    assert diag["sampled_return_peak"] is None
    assert np.linalg.det(np.eye(2) + np.asarray(M) / np.sqrt(0.4)) == pytest.approx(0.0)


def test_hidden_unstable_pole_and_ill_posed_loop_are_not_certified():
    hidden = StateSpace(A=[[1.0]], B=[[0.0]], C=[[0.0]], D=[[0.0]])
    data = analyze_uncertainty(hidden, [[1.0]], "additive", 0.2)
    assert data["status"] == "nominal_not_certified"
    with pytest.raises(ControlLabError):
        analyze_uncertainty([[-1.0]], [[1.0]], "additive", 0.2)


@pytest.mark.parametrize("topology", TOPOLOGIES)
@pytest.mark.parametrize("structure", ["full", "diagonal"])
def test_synthesis_target_checked_in_physical_uncertain_plants(topology, structure):
    error, effort, gamma = 1.0, 0.13, 1.5
    k, data = synthesize_uncertainty(G, topology, W, structure, error, effort, gamma)
    assert k is not None and k.n_states >= G.n_states
    assert data["robust_performance_bound"] == gamma
    assert data["joint_upper_bound"] < 1.0
    rng = np.random.default_rng(1721)
    for omega in np.r_[0.0, np.geomspace(0.01, 1000.0, 18)]:
        g, kc = response(G, omega), response(k, omega)
        w = (0.4j * omega + 0.5) / (1j * omega + 2.0)
        for _ in range(4):
            delta = rng.normal(size=(2, 2)) + 1j * rng.normal(size=(2, 2))
            if structure == "diagonal":
                delta = np.diag(np.diag(delta))
            e = w * delta / np.linalg.norm(delta, 2)
            if topology == "additive":
                gp = g + e
            elif topology == "input_multiplicative":
                gp = g @ (I2 + e)
            else:
                gp = (I2 + e) @ g
            sensitivity = np.linalg.solve(I2 + gp @ kc, I2)
            value = np.linalg.norm(np.vstack([error * sensitivity, effort * kc @ sensitivity]), 2)
            assert value < gamma


def test_a_resonance_between_grid_points_prevents_certificate():
    omega, zeta = 2.468, 1e-5
    k = StateSpace(
        A=[[0.0, 1.0], [-(omega**2), -2 * zeta * omega]],
        B=[[0.0], [1.0]],
        C=[[4 * zeta * omega**2, 0.0]],
        D=[[0.0]],
    )
    out = analyze_uncertainty([[0.0]], k, "additive", 1.0)
    assert out["sampled_return_peak"] < 1.0  # Samples alone miss the resonance.
    assert out["upper_bound"] == pytest.approx(2.0, abs=1e-3)
    assert out["status"] == "not_certified"


def test_rectangular_additive_support_and_diagonal_rejection():
    g = np.zeros((2, 3))
    k = np.array([[1.0, 0.0], [0.0, 0.3], [0.0, 0.0]])
    out = analyze_uncertainty(g, k, "additive", 0.4)
    assert out["upper_bound"] == pytest.approx(0.4)
    with pytest.raises(ControlLabError):
        analyze_uncertainty(g, k, "additive", 0.4, "diagonal")


@pytest.mark.parametrize("t", [0, 64, 128, 1024])
def test_exact_dyadic_similarity_of_narrow_peak_cannot_certify(t):
    # Independent F9 witness: similarity S=[[1, t], [0, 1]] of
    # K(s)=4*z*r/(s^2+2*z*s+r^2). Integers and powers of two are exact.
    r, z = 5, 2.0**-20
    plant = np.zeros((1, 1))
    k = StateSpace(
        A=[[-t * r**2, 1 + t**2 * r**2 - 2 * t * z], [-(r**2), t * r**2 - 2 * z]],
        B=[[t], [1]],
        C=[[4 * z * r, -4 * z * r * t]],
        D=[[0]],
    )
    k_at_resonance = 4 * z * r / ((1j * r) ** 2 + 2 * z * (1j * r) + r**2)
    # Real stable all-pass Δ(s)=-.5*(s-r)/(s+r), ||Delta||∞=.5.
    delta_at_resonance = -0.5 * (1j * r - r) / (1j * r + r)
    assert 1 + k_at_resonance * delta_at_resonance == pytest.approx(0.0)
    result = analyze_uncertainty(plant, k, "additive", 1.0)
    assert result["status"] in ("not_certified", "inconclusive")
    if result["upper_bound"] is not None:
        assert result["upper_bound"] >= 2.0
        assert result["radius_lower_bound"] <= 0.5


@pytest.mark.parametrize("t", [64, 1024])
def test_diagonal_dyadic_similarity_of_narrow_peak_cannot_certify(t):
    r, z = 5, 2.0**-20
    k = StateSpace(
        A=[[-t * r**2, 1 + t**2 * r**2 - 2 * t * z], [-(r**2), t * r**2 - 2 * z]],
        B=[[t, 0], [1, 0]],
        C=[[4 * z * r, -4 * z * r * t], [0, 0]],
        D=np.zeros((2, 2)),
    )
    # A diagonal Δ only needs its first block to witness the same pole.
    out = analyze_uncertainty(np.zeros((2, 2)), k, "additive", 1.0, "diagonal")
    assert out["status"] in ("inconclusive", "not_certified")
    if out["upper_bound"] is not None:
        assert out["upper_bound"] >= 2.0


def test_roundoff_in_static_feedthrough_does_not_certify_near_singularity():
    from fractions import Fraction

    g, k, w = 1.7, -0.588235294, 3.400001825207266e-10
    gg, kk, ww = map(Fraction, (g, k, w))
    delta = (1 + gg * kk) / (-kk * ww)
    assert 0 < delta < 1 and 1 + (gg + ww * delta) * kk == 0
    result = analyze_uncertainty([[g]], [[k]], "additive", w)
    assert result["status"] != "certified"
    if result["upper_bound"] is not None:
        assert Fraction(result["upper_bound"]) >= 1 / delta


def test_nominal_cancellation_cannot_hide_strictly_unstable_pole():
    from fractions import Fraction

    f = 2.0**53
    g = StateSpace([[-0.1]], [[1.7 * f, -f]], [[1]], [[0, 0]])
    gains = [1e16 / f, 1.7e16 / f]
    exact_pole = Fraction(-0.1) - sum(
        Fraction(x) * Fraction(y) for x, y in zip(g.B[0], gains, strict=True)
    )
    assert exact_pole > Fraction(2, 10)
    result = analyze_uncertainty(g, [[gains[0]], [gains[1]]], "additive", 0.1)
    assert result["status"] in ("inconclusive", "nominal_not_certified")


def test_rational_conversion_cannot_silently_trim_the_uncertain_return():
    # For this proper polynomial M=-2s/(s+1), delta=-3/4 gives +2.
    k = TransferFunction(num=[2.0**-50, 0.0], den=[1.0, 1.0])
    with pytest.raises(ControlLabError, match="realização explícita"):
        analyze_uncertainty([[0.0]], k, "additive", 2.0**51)
    # Same exactly realized physical control law. It must not certify.
    exact = StateSpace([[-1.0]], [[1.0]], [[-(2.0**-50)]], [[2.0**-50]])
    out = analyze_uncertainty([[0.0]], exact, "additive", 2.0**51)
    assert out["status"] != "certified"
