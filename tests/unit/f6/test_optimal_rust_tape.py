"""Parity and analytical derivative tests for WP-V2-P13-03-F6-TAPE (Rust generic tape)."""

from __future__ import annotations

import numpy as np
import pytest

from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.diagnostics import ValidationError
from control_lab.fuzzy.symbolic_qlpv import parse_expression
from control_lab.optimization.optimal_control.reverse_gpi_tape import ReverseTape
from control_lab.optimization.optimal_control.rust_bridge import (
    eval_tape_vjp_native,
    load_native_lib,
)
from tests.oracles.test_optimal_rust_reference import RUST_PARITY_TOLERANCES


def test_rust_tape_matches_python_across_all_supported_opcodes_and_models():
    assert load_native_lib().cl_abi_version() == 1

    # Model 1: shared subexpressions, trig, hyperbolic, exp, log, sqrt, power, abs, sign
    symbols1 = ("x0", "x1", "u")
    exprs1 = [
        parse_expression("sin(x0*x1) + cos(x0*x1) + tan(0.3*u) + asin(0.4*x0) + acos(0.4*x1)"),
        parse_expression("atan(x0 - u) + sinh(0.5*x1) + cosh(0.5*x0) + tanh(u) + exp(0.2*u)"),
        parse_expression(
            "log(1.5 + x0^2) + sqrt(2.0 + x1^2) + (1.5 + u^2)^1.5 + abs(u) + sign(x0)"
        ),
        parse_expression("sinc_rad(x0) + cos1m_div_u(x1) + sinc_rad(1e-6*u) + cos1m_div_u(1e-6*u)"),
    ]
    ir1 = compile_expression_graph(exprs1, symbols1)
    py_tape1 = ReverseTape(exprs1, symbols1)

    pts1 = np.array(
        [
            [0.45, -0.35, 0.25],
            [-0.2, 0.5, 0.0],
            [0.0, 0.0, -0.4],
        ],
        dtype=float,
    )
    cot1 = np.array(
        [
            [1.1, -0.7, 0.4, 0.9],
            [-0.5, 0.8, -0.3, 1.2],
            [0.6, 0.2, 0.5, -0.8],
        ],
        dtype=float,
    )
    py_val, py_vjp = py_tape1.value_and_vjp(pts1, cot1)
    rs_val, rs_vjp = eval_tape_vjp_native(ir1, pts1, cot1)

    np.testing.assert_allclose(
        rs_val, py_val, atol=RUST_PARITY_TOLERANCES["tape_value_abs"], rtol=0
    )
    np.testing.assert_allclose(
        rs_vjp,
        py_vjp,
        atol=RUST_PARITY_TOLERANCES["tape_vjp_abs"],
        rtol=RUST_PARITY_TOLERANCES["tape_vjp_rel"],
    )

    # Model 2 (distinct model on the exact same compiled binary)
    symbols2 = ("a", "b")
    exprs2 = [parse_expression("-2.5*a + 0.7*b/(1.5 + a^2)")]
    ir2 = compile_expression_graph(exprs2, symbols2)
    py_tape2 = ReverseTape(exprs2, symbols2)
    pts2 = np.array([[0.8, -0.3], [-0.4, 0.9]], dtype=float)
    cot2 = np.array([[1.0], [-2.0]], dtype=float)
    py_v2, py_d2 = py_tape2.value_and_vjp(pts2, cot2)
    rs_v2, rs_d2 = eval_tape_vjp_native(ir2, pts2, cot2)
    np.testing.assert_allclose(rs_v2, py_v2, atol=RUST_PARITY_TOLERANCES["tape_value_abs"], rtol=0)
    np.testing.assert_allclose(rs_d2, py_d2, atol=RUST_PARITY_TOLERANCES["tape_vjp_abs"], rtol=0)


def test_rust_tape_rejects_domain_and_non_finite_derivative_errors():
    exprs = [parse_expression("sqrt(x0)")]
    ir = compile_expression_graph(exprs, ("x0",))
    with pytest.raises(ValidationError):
        eval_tape_vjp_native(ir, np.array([-0.5]), np.array([1.0]))
    with pytest.raises(ValidationError):
        eval_tape_vjp_native(ir, np.array([0.0]), np.array([1.0]))
