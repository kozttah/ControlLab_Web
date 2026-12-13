"""Physical frequency-response oracles independent of the LFT realization."""

from __future__ import annotations

import numpy as np
import pytest

from control_lab.core.models import StateSpace, TransferFunction
from control_lab.diagnostics import ControlLabError
from control_lab.frequency.mimo.robustness import (
    TOPOLOGIES,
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
W = TransferFunction(num=[0.4, 0.5], den=[1.0, 2.0])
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
    assert diag["full_block_lower_bound"] is None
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
    k = TransferFunction(num=[4 * zeta * omega**2], den=[1.0, 2 * zeta * omega, omega**2])
    out = analyze_uncertainty([[0.0]], k, "additive", 1.0)
    assert out["full_block_lower_bound"] < 1.0  # Samples alone miss the resonance.
    assert out["upper_bound"] == pytest.approx(2.0, abs=1e-3)
    assert out["status"] == "not_certified"


def test_rectangular_additive_support_and_diagonal_rejection():
    g = np.zeros((2, 3))
    k = np.array([[1.0, 0.0], [0.0, 0.3], [0.0, 0.0]])
    out = analyze_uncertainty(g, k, "additive", 0.4)
    assert out["upper_bound"] == pytest.approx(0.4)
    with pytest.raises(ControlLabError):
        analyze_uncertainty(g, k, "additive", 0.4, "diagonal")
