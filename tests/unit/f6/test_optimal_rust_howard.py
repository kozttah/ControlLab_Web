"""Parity tests for WP-V2-P13-06-F6-HOWARD (Rust Howard policy iteration from Python transport)."""

from __future__ import annotations

import numpy as np

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.rust_bridge import solve_howard_native
from control_lab.optimization.optimal_control.transport import build_transport
from tests.oracles.test_optimal_rust_reference import RUST_PARITY_TOLERANCES


def test_rust_howard_matches_python_on_1d_and_2d_transport():
    # 1D integrator: x' = u, target [-0.1, 0.1]
    p1 = OptimalControlProblem.from_dict(
        {
            "states": [{"name": "x", "lower": -1.0, "upper": 1.0}],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["u"],
            "target": {"lower": [-0.1], "upper": [0.1]},
            "dt": 0.1,
            "cost": "",
            "grid": {"kind": "uniform", "points": [21], "action_points": [3]},
        }
    )
    tr1 = build_transport(p1)
    py1 = solve_policy(p1, tr1)
    rs1 = solve_howard_native(tr1, tol=1e-10, max_pi=40, max_vi=800)
    assert rs1["status"] == py1.status == "converged"
    np.testing.assert_allclose(
        rs1["values"], py1.values, atol=RUST_PARITY_TOLERANCES["howard_value_abs"], rtol=0
    )
    np.testing.assert_array_equal(rs1["policy"], py1.policy)

    # 2D double integrator: x0' = x1, x1' = u (includes unreachable corners near boundary)
    p2 = OptimalControlProblem.from_dict(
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
            "grid": {"kind": "uniform", "points": [11, 11], "action_points": [3]},
        }
    )
    tr2 = build_transport(p2)
    py2 = solve_policy(p2, tr2)
    rs2 = solve_howard_native(tr2, tol=1e-9, max_pi=50, max_vi=1200)
    assert rs2["status"] == py2.status == "converged"
    np.testing.assert_allclose(rs2["values"], py2.values, atol=1e-8, rtol=0)
    # Check unreachable states match exactly at 1.0
    np.testing.assert_array_equal(rs2["values"] >= 1.0 - 1e-12, py2.values >= 1.0 - 1e-12)

    # Iteration limit check
    limited = solve_howard_native(tr2, tol=1e-12, max_pi=1, max_vi=1)
    assert limited["status"] == "value_iteration_limit"
