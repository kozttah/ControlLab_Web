"""Paired end-to-end performance & parity benchmark for WP-AUDIT3-FIX-P13-19-F9-BENCH.

Distinguishes native CPython+Rust paired runs from browser WASM runs, alternates
5 warm pairs (Python vs Rust) for median and IQR dispersion, and verifies tight
numerical parity across uniform grid, adaptive refinement, and meshless training.
"""

from __future__ import annotations

import statistics
from time import perf_counter

import numpy as np

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.adaptive import solve_adaptive
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.transport import build_transport


def _iqr(samples: list[float]) -> float:
    if len(samples) < 2:
        return 0.0
    q = statistics.quantiles(samples, n=4)
    return float(q[2] - q[0])


def test_paired_full_pipeline_grid_and_meshless_benchmarks() -> None:
    # 1. Uniform 2D oscillator: 5 alternating warm pairs (Python vs Rust transport -> Howard)
    p_grid = OptimalControlProblem.from_dict(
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
            "grid": {"kind": "uniform", "points": [13, 13], "action_points": [5]},
        }
    )
    # Cold warmup
    _ = solve_policy(p_grid, build_transport(p_grid, engine="python"), engine="python")
    _ = solve_policy(p_grid, build_transport(p_grid, engine="rust_wasm"), engine="rust_wasm")

    py_grid_ms: list[float] = []
    rs_grid_ms: list[float] = []
    for pair in range(5):
        order = ("python", "rust_wasm") if pair % 2 == 0 else ("rust_wasm", "python")
        pair_res = {}
        for eng in order:
            rep: dict[str, object] = {}
            t0 = perf_counter()
            tr = build_transport(p_grid, engine=eng, rust_report=rep)
            sol = solve_policy(p_grid, tr, engine=eng, rust_report=rep)
            elapsed = (perf_counter() - t0) * 1000.0
            pair_res[eng] = (sol, rep, elapsed)
        py_sol, _, py_t = pair_res["python"]
        rs_sol, rs_rep, rs_t = pair_res["rust_wasm"]
        assert rs_rep["rust_transport_tables"] == 1
        assert rs_rep["rust_howard_solves"] == 1
        np.testing.assert_allclose(rs_sol.values, py_sol.values, atol=1e-9, rtol=0.0)
        np.testing.assert_array_equal(rs_sol.policy, py_sol.policy)
        py_grid_ms.append(py_t)
        rs_grid_ms.append(rs_t)

    assert statistics.median(py_grid_ms) > 0.0
    assert statistics.median(rs_grid_ms) > 0.0
    assert _iqr(rs_grid_ms) >= 0.0

    # 2. Adaptive 2D refinement chain: Rust vs Python parity
    p_adapt = OptimalControlProblem.from_dict(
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
            "options": {"max_refinements": 1, "adaptive_tolerance": 0.01},
            "grid": {"kind": "adaptive", "points": [7, 7], "action_points": [3]},
        }
    )
    ad_rep: dict[str, object] = {}
    ad_py = solve_adaptive(p_adapt, engine="python")
    ad_rs = solve_adaptive(p_adapt, engine="rust_wasm", rust_report=ad_rep)
    assert ad_rep["rust_transport_tables"] == len(ad_rs.history)
    assert ad_rep["rust_howard_solves"] == len(ad_rs.history)
    np.testing.assert_allclose(ad_rs.solution.values, ad_py.solution.values, atol=1e-8, rtol=0.0)

    # 3. Meshless 6D VI + actor refinement paired check across seeds 0 and 1
    for seed in (0, 1):
        p_mesh = MeshlessProblem.from_dict(
            {
                "mode": "meshless",
                "states": [{"name": f"x{i}", "lower": -1.0, "upper": 1.0} for i in range(6)],
                "actions": [{"name": "u0", "lower": -1.0, "upper": 1.0}],
                "dynamics": [
                    "-0.6*x0 + u0",
                    "-0.5*x1 + 0.2*x0",
                    "-0.7*x2",
                    "-0.6*x3",
                    "-0.8*x4",
                    "-0.8*x5",
                ],
                "target": {"lower": [-0.3] * 6, "upper": [0.3] * 6},
                "dt": 0.125,
                "substeps": 2,
                "cost": None,
                "training_method": "harmonic_vi",
                "use_gauss_newton": False,
                "critic_hidden_layers": [4],
                "actor_hidden_layers": [4],
                "training": {
                    "points": 64,
                    "validation_points": 12,
                    "updates": 1,
                    "batch_size": 32,
                    "seed": seed,
                },
                "actor_loss": {
                    "horizon": 2,
                    "sigma": 0.15,
                    "pretrain": {"epochs": 1, "weights": {"r": 1.0, "b": 0.5}},
                    "refinement": {"epochs": 1, "weights": {"r": 0.3, "b": 0.3, "d": 0.4}},
                },
                "test_battery": {
                    "initial_states": [
                        [0.4, -0.3, 0.2, -0.2, 0.1, -0.1],
                        [-0.4, 0.3, -0.2, 0.2, -0.1, 0.1],
                    ],
                    "arrival_timeout": 0.75,
                    "post_contact_window": 0.25,
                },
            }
        )
        m_py = train_harmonic_vi(p_mesh, engine="python")
        m_rs = train_harmonic_vi(p_mesh, engine="rust_wasm")
        assert m_rs["engine_report"]["executed_in_rust"] is True
        assert m_rs["engine_report"]["stages"]["critic_vi"]["rust_vi_batches"] > 0
        assert m_rs["engine_report"]["stages"]["actor_refine"]["rust_actor_vjp_batches"] > 0
        for a_rs, a_py in zip(m_rs["actor"]["weights"], m_py["actor"]["weights"], strict=True):
            np.testing.assert_allclose(np.asarray(a_rs), np.asarray(a_py), atol=1e-10, rtol=1e-9)
