"""End-to-end Rust grid pipeline parity tests for WP-AUDIT3-FIX-P13-16-F6-GRID."""

from __future__ import annotations

import numpy as np

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.optimization.optimal_control.adaptive import solve_adaptive
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.terminal_lqr import build_terminal_lqr
from control_lab.optimization.optimal_control.transport import Transport, build_transport


def _assert_transport_parity(rs_tr: Transport, py_tr: Transport, *, atol: float = 1e-10) -> None:
    np.testing.assert_array_equal(rs_tr.admissible, py_tr.admissible)
    adm = py_tr.admissible
    np.testing.assert_allclose(rs_tr.costs[adm], py_tr.costs[adm], atol=atol, rtol=1e-9)
    # Active interpolation weights and weighted value reconstruction must agree
    probe = np.linspace(0.05, 0.95, len(py_tr.mesh.nodes))
    rs_interp = np.sum(probe[rs_tr.indices[adm]] * rs_tr.weights[adm], axis=-1)
    py_interp = np.sum(probe[py_tr.indices[adm]] * py_tr.weights[adm], axis=-1)
    np.testing.assert_allclose(rs_interp, py_interp, atol=1e-9, rtol=0.0)
    if py_tr.terminal_successors is not None:
        assert rs_tr.terminal_successors is not None
        py_fin = np.isfinite(py_tr.terminal_successors)
        rs_fin = np.isfinite(rs_tr.terminal_successors)
        np.testing.assert_array_equal(rs_fin, py_fin)
        np.testing.assert_allclose(
            rs_tr.terminal_successors[py_fin],
            py_tr.terminal_successors[py_fin],
            atol=1e-10,
            rtol=0.0,
        )


def test_uniform_chain_multi_actuator_and_perturbation_sensitivity() -> None:
    # 2D plant with 2 actuators (multi-control) and symbolic cost
    p = OptimalControlProblem.from_dict(
        {
            "states": [
                {"name": "x0", "lower": -1.0, "upper": 1.0},
                {"name": "x1", "lower": -1.0, "upper": 1.0},
            ],
            "actions": [
                {"name": "u0", "lower": -1.0, "upper": 1.0},
                {"name": "u1", "lower": -1.0, "upper": 1.0},
            ],
            "dynamics": ["-0.3*x0 + u0", "-0.4*x1 + 0.2*x0 + u1"],
            "target": {"lower": [-0.25, -0.25], "upper": [0.25, 0.25]},
            "dt": 0.125,
            "cost": "1 + 0.5*x0^2 + 0.5*x1^2 + 0.1*u0^2 + 0.1*u1^2",
            "grid": {"kind": "uniform", "points": [7, 7], "action_points": [3, 3]},
        }
    )
    py_tr = build_transport(p, engine="python")
    py_sol = solve_policy(p, py_tr, engine="python")

    report: dict[str, object] = {}
    rs_tr = build_transport(p, engine="rust_wasm", rust_report=report)
    # Chain Rust transport table DIRECTLY into Rust Howard solver
    rs_sol = solve_policy(p, rs_tr, engine="rust_wasm", rust_report=report)

    assert report["rust_transport_tables"] == 1
    assert report["rust_howard_solves"] == 1
    assert "fallback_reason" not in report

    _assert_transport_parity(rs_tr, py_tr)
    assert rs_sol.status == py_sol.status == "converged"
    np.testing.assert_allclose(rs_sol.values, py_sol.values, atol=1e-9, rtol=0.0)
    np.testing.assert_array_equal(rs_sol.policy, py_sol.policy)

    # Perturbing the Rust transport table MUST change the Rust Howard output
    perturbed = Transport(
        rs_tr.mesh,
        rs_tr.actions,
        rs_tr.indices,
        rs_tr.weights,
        rs_tr.costs * 2.5,
        rs_tr.admissible,
        rs_tr.terminal,
        rs_tr.terminal_mode,
        rs_tr.terminal_nodes,
        rs_tr.terminal_successors,
    )
    rs_pert = solve_policy(p, perturbed, engine="rust_wasm")
    assert float(np.max(np.abs(rs_pert.values - rs_sol.values))) > 0.05


def test_uniform_chain_with_terminal_lqr() -> None:
    p = OptimalControlProblem.from_dict(
        {
            "states": [
                {"name": "x", "lower": -1.0, "upper": 1.0},
                {"name": "v", "lower": -1.0, "upper": 1.0},
            ],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["v", "-x - 0.5*v + u"],
            "target": {
                "kind": "point_lqr",
                "point": [0.0, 0.0],
                "use_local_lqr": True,
                "terminal_value": "quadratic",
            },
            "dt": 0.125,
            "cost": {
                "constant": 1.0,
                "state_weights": [1.0, 1.0],
                "action_matrix": [[0.5]],
            },
            "grid": {"kind": "uniform", "points": [9, 9], "action_points": [3]},
        }
    )
    term = build_terminal_lqr(p)
    py_tr = build_transport(p, terminal=term, engine="python")
    py_sol = solve_policy(p, py_tr, engine="python")

    report: dict[str, object] = {}
    rs_tr = build_transport(p, terminal=term, engine="rust_wasm", rust_report=report)
    rs_sol = solve_policy(p, rs_tr, engine="rust_wasm", rust_report=report)

    assert report["rust_transport_tables"] == 1
    assert report["rust_howard_solves"] == 1
    _assert_transport_parity(rs_tr, py_tr)
    assert rs_sol.status == py_sol.status == "converged"
    np.testing.assert_allclose(rs_sol.values, py_sol.values, atol=1e-9, rtol=0.0)
    np.testing.assert_array_equal(rs_sol.policy, py_sol.policy)


def test_adaptive_refinement_chains_rust_transport_and_howard_at_every_level() -> None:
    p = OptimalControlProblem.from_dict(
        {
            "states": [
                {"name": "x", "lower": -1.0, "upper": 1.0},
                {"name": "v", "lower": -1.0, "upper": 1.0},
            ],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["v", "-x - 0.5*v + u"],
            "target": {"lower": [-0.25, -0.25], "upper": [0.25, 0.25]},
            "dt": 0.125,
            "cost": "1 + x^2 + 0.1*u^2",
            "options": {"max_refinements": 2, "adaptive_tolerance": 0.01},
            "grid": {
                "kind": "adaptive",
                "points": [7, 7],
                "action_points": [3],
            },
        }
    )
    py_ad = solve_adaptive(p, engine="python")
    report: dict[str, object] = {}
    rs_ad = solve_adaptive(p, engine="rust_wasm", rust_report=report)

    levels = len(rs_ad.history)
    assert levels >= 2
    assert report["rust_transport_tables"] == levels
    assert report["rust_howard_solves"] == levels
    assert "fallback_reason" not in report
    assert rs_ad.status == py_ad.status
    assert len(rs_ad.history) == len(py_ad.history)
    for rs_st, py_st in zip(rs_ad.history, py_ad.history, strict=True):
        assert rs_st.level == py_st.level
        assert rs_st.nodes == py_st.nodes
        assert rs_st.cells == py_st.cells
        assert abs(rs_st.mean_value - py_st.mean_value) <= 1e-8
        if py_st.sampled_defect is not None and rs_st.sampled_defect is not None:
            assert abs(rs_st.sampled_defect - py_st.sampled_defect) <= 1e-8
    np.testing.assert_allclose(rs_ad.solution.values, py_ad.solution.values, atol=1e-8, rtol=0.0)
    np.testing.assert_array_equal(rs_ad.solution.policy, py_ad.solution.policy)


def test_stiff_picard_failure_triggers_explicit_python_recovery() -> None:
    # Stiff 1D plant: x' = -30*x + u, dt = 0.2 -> |dt/2 * df/dx| = 3.0 > 1 (Picard diverges)
    p = OptimalControlProblem.from_dict(
        {
            "states": [{"name": "x", "lower": -1.0, "upper": 1.0}],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["-30*x + u"],
            "target": {"lower": [-0.2], "upper": [0.2]},
            "dt": 0.2,
            "cost": "",
            "grid": {"kind": "uniform", "points": [11], "action_points": [3]},
        }
    )
    py_tr = build_transport(p, engine="python")
    py_sol = solve_policy(p, py_tr, engine="python")

    report: dict[str, object] = {}
    rs_tr = build_transport(p, engine="rust_wasm", rust_report=report)
    rs_sol = solve_policy(p, rs_tr, engine="rust_wasm", rust_report=report)

    # Transport must explicitly report Picard failure and recover via Python; Howard still runs in Rust
    assert str(report.get("fallback_reason", "")).startswith("picard_failures_")
    assert report.get("python_transport_tables") == 1
    assert report.get("rust_transport_tables", 0) == 0
    assert report.get("rust_howard_solves") == 1
    _assert_transport_parity(rs_tr, py_tr)
    assert rs_sol.status == py_sol.status == "converged"
    np.testing.assert_allclose(rs_sol.values, py_sol.values, atol=1e-12, rtol=0.0)
    np.testing.assert_array_equal(rs_sol.policy, py_sol.policy)
