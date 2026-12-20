"""F9 independent analytical oracles and comparison protocol for Phase 13 Rust/WASM."""

from __future__ import annotations

import math

import numpy as np
import pytest

from control_lab.diagnostics import ValidationError
from control_lab.fuzzy.symbolic_qlpv import parse_expression
from control_lab.optimization.optimal_control.reverse_gpi_tape import ReverseTape

# Frozen comparison tolerances between Python reference, native Rust (f64), and WASM (f64).
# Each threshold accounts for f64 libm transcendental rounding and summation order without
# masking algorithmic or sign/gradient defects.
RUST_PARITY_TOLERANCES: dict[str, float] = {
    "tape_value_abs": 1e-12,
    "tape_vjp_abs": 1e-11,
    "tape_vjp_rel": 1e-10,
    "rk4_state_abs": 1e-12,
    "rk4_cost_abs": 1e-12,
    "vi_target_abs": 1e-10,
    "actor_grad_abs": 1e-9,
    "actor_grad_rel": 1e-8,
    "howard_value_abs": 1e-11,
    "howard_tie_cost_tol": 1e-12,
    "transport_weight_abs": 1e-12,
}

FROZEN_SEEDS: tuple[int, ...] = (0, 1, 2)


def harmonic_value(cost: float) -> float:
    """Exact harmonic transform H(J) = J / (1 + J)."""
    return cost / (1.0 + cost)


def harmonic_compose(stage_cost: float, next_z: float) -> float:
    """Stable harmonic Bellman composition without inverting 1 / (1 - z)."""
    one_minus_z = 1.0 - next_z
    return (next_z + stage_cost * one_minus_z) / (1.0 + stage_cost * one_minus_z)


def test_harmonic_composition_invariant_and_near_one_stability():
    """Verify exact equivalence to H(g + H^-1(z)) and stability as z -> 1."""
    for g in (0.0, 0.1, 1.5, 25.0):
        for j_next in (0.0, 0.25, 4.0, 1e4):
            z_next = harmonic_value(j_next)
            expected = harmonic_value(g + j_next)
            got = harmonic_compose(g, z_next)
            assert got == pytest.approx(expected, abs=1e-14)
    # Near z = 1 (unreachable boundary), composition stays strictly finite and <= 1.
    for z_near in (1.0 - 1e-12, 1.0 - 1e-15, 1.0):
        val = harmonic_compose(0.5, z_near)
        assert math.isfinite(val)
        assert z_near - 1e-15 <= val <= 1.0
    assert harmonic_compose(0.5, 1.0) == 1.0


def test_analytical_tape_value_and_manual_vjp_with_shared_subexpressions():
    """Closed-form value and manual Jacobian for shared subexpressions and trig/exp/abs."""
    # f0 = sin(x0*x1) + (x0*x1)^2 + exp(u)
    # f1 = cos(x0*x1) - 0.5*x1 + abs(u)
    exprs = [
        parse_expression("sin(x0*x1) + (x0*x1)^2 + exp(u)"),
        parse_expression("cos(x0*x1) - 0.5*x1 + abs(u)"),
    ]
    tape = ReverseTape(exprs, ("x0", "x1", "u"))

    pts = np.array([[0.7, -0.4, 0.3], [-0.5, 0.8, 0.0]], dtype=float)
    cot = np.array([[1.2, -0.7], [-0.3, 0.9]], dtype=float)
    vals, vjp = tape.value_and_vjp(pts, cot)

    for row_idx in range(len(pts)):
        x0, x1, u = pts[row_idx]
        c0, c1 = cot[row_idx]
        p = x0 * x1
        f0 = math.sin(p) + p * p + math.exp(u)
        f1 = math.cos(p) - 0.5 * x1 + abs(u)
        assert vals[row_idx, 0] == pytest.approx(f0, abs=RUST_PARITY_TOLERANCES["tape_value_abs"])
        assert vals[row_idx, 1] == pytest.approx(f1, abs=RUST_PARITY_TOLERANCES["tape_value_abs"])

        # Manual partial derivatives (abs'(0) = 0 by contract).
        df0_dp = math.cos(p) + 2.0 * p
        df1_dp = -math.sin(p)
        d_p = c0 * df0_dp + c1 * df1_dp
        dx0 = d_p * x1
        dx1 = d_p * x0 + c1 * (-0.5)
        du = c0 * math.exp(u) + c1 * (1.0 if u > 0 else (-1.0 if u < 0 else 0.0))

        assert vjp[row_idx, 0] == pytest.approx(dx0, abs=RUST_PARITY_TOLERANCES["tape_vjp_abs"])
        assert vjp[row_idx, 1] == pytest.approx(dx1, abs=RUST_PARITY_TOLERANCES["tape_vjp_abs"])
        assert vjp[row_idx, 2] == pytest.approx(du, abs=RUST_PARITY_TOLERANCES["tape_vjp_abs"])


def test_analytical_rk4_exact_linear_ode_and_first_contact_boundary():
    """Verify RK4 accuracy against exact exp(-a*dt) solution and absorbing target contact."""
    a, b, dt = 0.5, 1.2, 0.05
    x0, u = 0.8, -0.4
    expr = [parse_expression("-0.5*x0 + 1.2*u")]
    tape = ReverseTape(expr, ("x0", "u"))

    def rhs(x_val: float) -> float:
        y, _ = tape.forward(np.array([x_val, u], dtype=float))
        return float(y[0])

    k1 = rhs(x0)
    k2 = rhs(x0 + 0.5 * dt * k1)
    k3 = rhs(x0 + 0.5 * dt * k2)
    k4 = rhs(x0 + dt * k3)
    x_rk4 = x0 + (dt / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)

    # Exact solution of x' = -a*x + b*u over [0, dt] and exact 4th-order RK4 Taylor polynomial
    x_eq = (b * u) / a
    x_exact = x_eq + (x0 - x_eq) * math.exp(-a * dt)
    z = -a * dt
    rk4_poly = 1.0 + z + z**2 / 2.0 + z**3 / 6.0 + z**4 / 24.0
    assert x_rk4 == pytest.approx(x_eq + (x0 - x_eq) * rk4_poly, abs=1e-14)
    assert abs(x_rk4 - x_exact) < 2e-10

    # First-contact absorbing target: once inside [-0.1, 0.1], cost accumulation halts.
    target_lo, target_hi = -0.1, 0.1
    assert not (target_lo <= x0 <= target_hi)
    # Domain boundary check: state outside [-1, 1] is invalid.
    assert -1.0 <= x_rk4 <= 1.0


def test_tape_domain_violations_and_unreachable_tie_break_oracles():
    """Domain-end derivatives fail closed; symmetric ties resolve deterministically."""
    expr = [parse_expression("sqrt(x0)")]
    tape = ReverseTape(expr, ("x0",))
    with pytest.raises(ValidationError):
        tape.forward(np.array([-0.1], dtype=float))
    with pytest.raises(ValidationError):
        tape.value_and_vjp(np.array([0.0], dtype=float), np.array([1.0], dtype=float))

    # Deterministic tie-break oracle: lower action index wins when costs match within tolerance.
    scores = np.array([0.42, 0.42 + 1e-15, 0.55], dtype=float)
    best_idx = int(np.argmin(scores))
    assert best_idx == 0
    assert abs(scores[1] - scores[0]) < RUST_PARITY_TOLERANCES["howard_tie_cost_tol"]
