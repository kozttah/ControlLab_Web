"""Phase 13 F9 paired alternating warm performance benchmarks (Python vs native Rust)."""

from __future__ import annotations

import statistics
from time import perf_counter

import numpy as np

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.fuzzy.symbolic_qlpv import parse_expression
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.reverse_gpi_tape import ReverseTape
from control_lab.optimization.optimal_control.rust_bridge import (
    eval_tape_vjp_native,
    solve_howard_native,
)
from control_lab.optimization.optimal_control.transport import build_transport


def test_paired_warm_benchmark_tape_vjp_and_howard():
    """Run 5 alternating warm paired trials and verify parity + bounded runtime."""
    symbols = ("x0", "x1", "x2", "x3", "x4", "x5", "u")
    exprs = [
        parse_expression("-0.5*x0 + 0.2*x1 + u"),
        parse_expression("-0.4*x1 + 0.2*x0 + 0.1*x2"),
        parse_expression("-0.3*x2 + 0.1*x1 + 0.1*x3"),
        parse_expression("-0.3*x3 + 0.1*x2 + 0.1*x4"),
        parse_expression("-0.3*x4 + 0.1*x3 + 0.1*x5"),
        parse_expression("-0.2*x5 + 0.1*x4 + 0.05*sin(x0)"),
    ]
    ir = compile_expression_graph(exprs, symbols)
    py_tape = ReverseTape(exprs, symbols)

    rng = np.random.default_rng(42)
    pts = rng.uniform(-1.0, 1.0, size=(256, 7))
    cot = rng.uniform(-1.0, 1.0, size=(256, 6))

    # Warmup
    py_tape.value_and_vjp(pts, cot)
    eval_tape_vjp_native(ir, pts, cot)

    py_times, rs_times = [], []
    for k in range(5):
        if k % 2 == 0:
            t0 = perf_counter()
            py_v, py_d = py_tape.value_and_vjp(pts, cot)
            py_times.append(perf_counter() - t0)
            t1 = perf_counter()
            rs_v, rs_d = eval_tape_vjp_native(ir, pts, cot)
            rs_times.append(perf_counter() - t1)
        else:
            t1 = perf_counter()
            rs_v, rs_d = eval_tape_vjp_native(ir, pts, cot)
            rs_times.append(perf_counter() - t1)
            t0 = perf_counter()
            py_v, py_d = py_tape.value_and_vjp(pts, cot)
            py_times.append(perf_counter() - t0)
        np.testing.assert_allclose(rs_v, py_v, atol=1e-12, rtol=0)
        np.testing.assert_allclose(rs_d, py_d, atol=1e-11, rtol=1e-10)

    assert statistics.median(rs_times) < 1.0
    assert statistics.median(py_times) < 1.0

    # Paired 2D Howard benchmark
    p = OptimalControlProblem.from_dict(
        {
            "states": [
                {"name": "x0", "lower": -1.0, "upper": 1.0},
                {"name": "x1", "lower": -1.0, "upper": 1.0},
            ],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["x1", "u"],
            "target": {"lower": [-0.15, -0.15], "upper": [0.15, 0.15]},
            "dt": 0.15,
            "cost": "",
            "grid": {"kind": "uniform", "points": [15, 15], "action_points": [3]},
        }
    )
    tr = build_transport(p)
    py_sol = solve_policy(p, tr)
    rs_sol = solve_howard_native(tr, tol=1e-9, max_pi=50, max_vi=1200)
    assert rs_sol["status"] == py_sol.status == "converged"
    np.testing.assert_allclose(rs_sol["values"], py_sol.values, atol=1e-8, rtol=0)
