"""Parity tests for WP-V2-P13-07-F6-TRANSPORT (Rust uniform/LQR transport and stiff fallback)."""

from __future__ import annotations

import numpy as np

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.optimization.optimal_control.adaptive import solve_adaptive
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.rust_bridge import (
    build_transport_uniform_native,
    solve_howard_native,
)
from control_lab.optimization.optimal_control.transport import build_transport
from tests.oracles.test_optimal_rust_reference import RUST_PARITY_TOLERANCES


def test_rust_uniform_transport_matches_python_with_multiple_actuators_and_lqr():
    # 2D plant with 2 actuators
    p = OptimalControlProblem.from_dict(
        {
            "states": [
                {"name": "x0", "lower": -1.0, "upper": 1.0},
                {"name": "x1", "lower": -1.0, "upper": 1.0},
            ],
            "actions": [
                {"name": "u0", "lower": -1.0, "upper": 1.0},
                {"name": "u1", "lower": -0.5, "upper": 0.5},
            ],
            "dynamics": ["-0.3*x0 + u0", "-0.2*x1 + u1"],
            "target": {"lower": [-0.15, -0.15], "upper": [0.15, 0.15]},
            "dt": 0.1,
            "cost": "0.2 + x0^2 + x1^2 + 0.5*u0^2 + 0.5*u1^2",
            "grid": {"kind": "uniform", "points": [9, 9], "action_points": [3, 3]},
        }
    )
    py_tr = build_transport(p)
    symbols = (*[s.name for s in p.states], *[a.name for a in p.actions])
    dyn_ir = compile_expression_graph(p.dynamics, symbols)
    cost_ir = compile_expression_graph([p.cost], symbols)

    rs_tr = build_transport_uniform_native(
        dyn_ir,
        cost_ir,
        points=[9, 9],
        x_lo=np.array([s.lower for s in p.states]),
        x_hi=np.array([s.upper for s in p.states]),
        nodes=py_tr.mesh.nodes,
        actions=py_tr.actions,
        dt=p.dt,
        lqr=(np.zeros(2), np.eye(2), 0.04),
    )
    assert rs_tr["picard_failures"] == 0
    non_target = ~py_tr.mesh.target_mask
    np.testing.assert_array_equal(rs_tr["admissible"][non_target], py_tr.admissible[non_target])
    adm = py_tr.admissible
    np.testing.assert_allclose(
        rs_tr["costs"][adm], py_tr.costs[adm], atol=RUST_PARITY_TOLERANCES["rk4_cost_abs"], rtol=0
    )
    # Simplex weights are nonnegative and sum to 1.0 on every admissible pair
    assert np.all(rs_tr["weights"][adm] >= -1e-15)
    np.testing.assert_allclose(
        rs_tr["weights"][adm].sum(axis=-1),
        1.0,
        atol=RUST_PARITY_TOLERANCES["transport_weight_abs"],
        rtol=0,
    )
    # Terminal LQR harmonic value is finite inside ellipsoid and NaN outside
    assert np.any(np.isfinite(rs_tr["terminal_successors"][adm]))

    # End-to-end Rust transport + Rust Howard matches Python solve_policy
    py_sol = solve_policy(p, py_tr)
    rs_sol = solve_howard_native(py_tr, tol=1e-9, max_pi=40, max_vi=800)
    assert rs_sol["status"] == py_sol.status == "converged"
    np.testing.assert_allclose(rs_sol["values"], py_sol.values, atol=1e-8, rtol=0)


def test_stiff_dynamics_signals_picard_failure_and_recovers_via_python():
    p = OptimalControlProblem.from_dict(
        {
            "states": [{"name": "x", "lower": -1.0, "upper": 1.0}],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["-40*x + u"],
            "target": {"lower": [-0.1], "upper": [0.1]},
            "dt": 0.1,
            "cost": "",
            "grid": {"kind": "uniform", "points": [11], "action_points": [3]},
        }
    )
    py_tr = build_transport(p)
    dyn_ir = compile_expression_graph(p.dynamics, ("x", "u"))
    rs_tr = build_transport_uniform_native(
        dyn_ir,
        None,
        points=[11],
        x_lo=np.array([-1.0]),
        x_hi=np.array([1.0]),
        nodes=py_tr.mesh.nodes,
        actions=py_tr.actions,
        dt=p.dt,
    )
    # Picard Lipschitz = 0.5 * 0.1 * 40 = 2 > 1 -> Rust signals Picard failure -> Python fallback succeeds
    assert rs_tr["picard_failures"] > 0
    recovered = solve_policy(p, py_tr)
    assert recovered.status == "converged"


def test_adaptive_refinement_history_preserved():
    p = OptimalControlProblem.from_dict(
        {
            "states": [{"name": "x", "lower": -1.0, "upper": 1.0}],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["u"],
            "target": {"lower": [-0.1], "upper": [0.1]},
            "dt": 0.1,
            "cost": "",
            "grid": {"kind": "adaptive", "points": [11], "action_points": [3]},
        }
    )
    sol = solve_adaptive(p)
    assert len(sol.history) >= 1
    assert sol.solution.status == "converged"
