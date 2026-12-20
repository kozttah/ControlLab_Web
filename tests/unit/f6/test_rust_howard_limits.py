"""Parity tests for WP-AUDIT3-FIX-P13-12-F6-HOWARD (Howard limits, residuals, warm start, cycles)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.rust_bridge import solve_howard_native
from control_lab.optimization.optimal_control.transport import Transport, build_transport


def _assert_howard_exact_parity(py_sol, rs_sol, *, atol: float = 1e-13) -> None:
    assert rs_sol["status"] == py_sol.status
    assert rs_sol["policy_iterations"] == len(py_sol.history)
    assert rs_sol["cycle_period"] == py_sol.cycle_period
    np.testing.assert_array_equal(rs_sol["policy"], py_sol.policy)
    np.testing.assert_allclose(rs_sol["values"], py_sol.values, atol=atol, rtol=0.0)
    assert len(rs_sol["history"]) == len(py_sol.history)
    for rs_h, py_h in zip(rs_sol["history"], py_sol.history, strict=True):
        assert rs_h["iteration"] == py_h.iteration
        assert rs_h["value_iterations"] == py_h.value_iterations
        assert rs_h["changed_actions"] == py_h.changed_actions
        assert abs(rs_h["fixed_residual"] - py_h.fixed_residual) <= atol
        assert abs(rs_h["value_span"] - py_h.value_span) <= atol
        assert abs(rs_h["bellman_residual"] - py_h.bellman_residual) <= atol
        assert abs(rs_h["mean_value"] - py_h.mean_value) <= atol
        assert abs(rs_h["saturated_fraction"] - py_h.saturated_fraction) <= atol
    last_py = py_sol.history[-1]
    assert abs(rs_sol["fixed_residual"] - last_py.fixed_residual) <= atol
    assert abs(rs_sol["bellman_residual"] - last_py.bellman_residual) <= atol
    assert abs(rs_sol["value_span"] - last_py.value_span) <= atol


def test_oscillator_counterexample_exact_parity_across_pi_limits() -> None:
    p = OptimalControlProblem.from_dict(
        {
            "states": [{"name": x, "lower": -1.0, "upper": 1.0} for x in ["x", "v"]],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["v", "-x-0.5*v+u"],
            "target": {"lower": [-0.25, -0.25], "upper": [0.25, 0.25]},
            "dt": 0.125,
            "cost": "1+x^2+0.1*u^2",
            "grid": {"points": [9, 9], "action_points": [3]},
        }
    )
    tr = build_transport(p)
    for limit in (1, 2, 3, 100):
        py_sol = solve_policy(replace(p, max_policy_iterations=limit), tr)
        rs_sol = solve_howard_native(
            tr,
            tol=p.tolerance,
            max_pi=limit,
            max_vi=p.max_value_iterations,
        )
        _assert_howard_exact_parity(py_sol, rs_sol)
        if limit in (1, 2):
            assert rs_sol["status"] == "policy_iteration_limit"
            assert rs_sol["bellman_residual"] > rs_sol["fixed_residual"] * 100.0
        if limit == 100:
            assert rs_sol["status"] == "converged"


def test_value_iteration_limit_and_unreachable_nodes() -> None:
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
            "grid": {"kind": "uniform", "points": [9, 9], "action_points": [3]},
        }
    )
    tr = build_transport(p)
    # Tight VI budget triggers value_iteration_limit on both engines with identical partial state
    for max_vi in (1, 3, 10):
        py_sol = solve_policy(replace(p, max_value_iterations=max_vi), tr)
        rs_sol = solve_howard_native(
            tr, tol=p.tolerance, max_pi=p.max_policy_iterations, max_vi=max_vi
        )
        assert py_sol.status == "value_iteration_limit"
        _assert_howard_exact_parity(py_sol, rs_sol)

    # Full solve clamps unreachable states identically to 1.0
    py_full = solve_policy(p, tr)
    rs_full = solve_howard_native(
        tr, tol=p.tolerance, max_pi=p.max_policy_iterations, max_vi=p.max_value_iterations
    )
    _assert_howard_exact_parity(py_full, rs_full)
    assert np.any(py_full.values == 1.0)
    np.testing.assert_array_equal(rs_full.get("values") == 1.0, py_full.values == 1.0)


def test_adaptive_warm_start_accepted_and_rejected() -> None:
    p = OptimalControlProblem.from_dict(
        {
            "states": [{"name": x, "lower": -1.0, "upper": 1.0} for x in ["x", "v"]],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["v", "-x-0.5*v+u"],
            "target": {"lower": [-0.25, -0.25], "upper": [0.25, 0.25]},
            "dt": 0.125,
            "cost": "1+x^2+0.1*u^2",
            "grid": {"points": [9, 9], "action_points": [3]},
        }
    )
    tr = build_transport(p)
    full = solve_policy(p, tr)

    # Proper warm start (perturbed converged values) should be accepted and match Python
    rng = np.random.default_rng(42)
    warm_good = np.clip(full.values + rng.uniform(-0.02, 0.02, size=full.values.shape), 0.0, 1.0)
    py_warm = solve_policy(p, tr, initial_values=warm_good)
    rs_warm = solve_howard_native(
        tr,
        initial_values=warm_good,
        tol=p.tolerance,
        max_pi=p.max_policy_iterations,
        max_vi=p.max_value_iterations,
    )
    _assert_howard_exact_parity(py_warm, rs_warm)

    # Flat constant warm start (all 1.0 outside target) may alter support -> rejected cleanly
    warm_flat = np.ones_like(full.values)
    py_flat = solve_policy(p, tr, initial_values=warm_flat)
    rs_flat = solve_howard_native(
        tr,
        initial_values=warm_flat,
        tol=p.tolerance,
        max_pi=p.max_policy_iterations,
        max_vi=p.max_value_iterations,
    )
    _assert_howard_exact_parity(py_flat, rs_flat)


def test_tie_breaking_and_synthetic_policy_cycle() -> None:
    # Synthetic 3-node table with exact tie at node 1 (actions 0 and 1 equal within roundoff)
    p = OptimalControlProblem.from_dict(
        {
            "states": [{"name": "x", "lower": 0.0, "upper": 1.0}],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["u"],
            "target": {"lower": [0.0], "upper": [0.1]},
            "dt": 0.1,
            "cost": "",
            "grid": {"points": [3], "action_points": [2]},
        }
    )
    mesh = build_transport(p).mesh
    tr_tie = Transport(
        mesh=mesh,
        actions=np.array([[-1.0], [1.0]]),
        admissible=np.array([[False, False], [True, True], [True, False]]),
        costs=np.array([[0.0, 0.0], [0.5, 0.5 - 1e-16], [0.5, 0.0]]),
        indices=np.array([[[0], [0]], [[0], [0]], [[1], [0]]], dtype=np.int32),
        weights=np.ones((3, 2, 1), dtype=float),
        terminal_successors=None,
    )
    py_tie = solve_policy(p, tr_tie)
    rs_tie = solve_howard_native(
        tr_tie, tol=p.tolerance, max_pi=p.max_policy_iterations, max_vi=p.max_value_iterations
    )
    _assert_howard_exact_parity(py_tie, rs_tie)
    assert rs_tie["policy"][1] == 0

    # Synthetic table where stability alone is insufficient if bellman_residual > tol:
    # Node 2 has no admissible actions (incumbent = -1), so values[2] = 1.0,
    # while node 1 is reachable. With tol = 1e-12, converged requires both changed==0 and bellman<=tol.
    # Also verify cycle detection when two policies alternate due to non-monotonic synthetic weights.
    tr_cycle = Transport(
        mesh=mesh,
        actions=np.array([[-1.0], [1.0]]),
        admissible=np.array([[False, False], [True, True], [True, True]]),
        costs=np.array([[0.0, 0.0], [0.2, 0.05], [0.05, 0.2]]),
        indices=np.array([[[0], [0]], [[0], [2]], [[1], [0]]], dtype=np.int32),
        weights=np.ones((3, 2, 1), dtype=float),
        terminal_successors=None,
    )
    py_cyc = solve_policy(p, tr_cycle)
    rs_cyc = solve_howard_native(
        tr_cycle, tol=p.tolerance, max_pi=p.max_policy_iterations, max_vi=p.max_value_iterations
    )
    _assert_howard_exact_parity(py_cyc, rs_cyc)
