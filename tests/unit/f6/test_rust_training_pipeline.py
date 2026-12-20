"""End-to-end training pipeline parity tests for WP-AUDIT3-FIX-P13-15-F6-TRAIN."""

from __future__ import annotations

import numpy as np

from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel


def _make_problem(
    *,
    cost: object = "",
    use_gauss_newton: bool = False,
    seed: int = 0,
    include_all_terms: bool = True,
) -> MeshlessProblem:
    weights_pre = {"r": 1.0, "b": 0.5, "c": 0.0, "d": 0.0, "e": 0.0}
    weights_ref = (
        {"r": 0.2, "b": 0.3, "c": 0.3, "d": 0.5, "e": 0.1}
        if include_all_terms
        else {"r": 0.5, "b": 0.5, "c": 0.0, "d": 0.5, "e": 0.0}
    )
    return MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "states": [{"name": f"x{i}", "lower": -1.0, "upper": 1.0} for i in range(6)],
            "actions": [
                {"name": "u0", "lower": -1.0, "upper": 1.0},
                {"name": "u1", "lower": -1.0, "upper": 1.0},
            ],
            "dynamics": [
                "-0.6*x0 + u0",
                "-0.5*x1 + 0.2*x0 + u1",
                "-0.7*x2 + 0.1*u0",
                "-0.6*x3 + 0.1*u1",
                "-0.8*x4",
                "-0.8*x5",
            ],
            "target": {"lower": [-0.3] * 6, "upper": [0.3] * 6},
            "dt": 0.125,
            "substeps": 2,
            "cost": cost,
            "training_method": "harmonic_vi",
            "use_gauss_newton": use_gauss_newton,
            "critic_hidden_layers": [4],
            "actor_hidden_layers": [4],
            "training": {
                "points": 80,
                "validation_points": 12,
                "updates": 2,
                "batch_size": 32,
                "seed": seed,
            },
            "actor_loss": {
                "horizon": 3,
                "sigma": 0.15,
                "pretrain": {"epochs": 2, "weights": weights_pre},
                "refinement": {"epochs": 2, "weights": weights_ref},
            },
            "test_battery": {
                "initial_states": [
                    [0.5, -0.4, 0.3, -0.3, 0.2, -0.2],
                    [-0.5, 0.4, -0.2, 0.2, -0.1, 0.1],
                ],
                "arrival_timeout": 1.0,
                "post_contact_window": 0.25,
            },
        }
    )


def _assert_weights_close(w_a: dict, w_b: dict, *, atol: float = 1e-10) -> None:
    for key in ("weights", "biases"):
        assert len(w_a[key]) == len(w_b[key])
        for arr_a, arr_b in zip(w_a[key], w_b[key], strict=True):
            np.testing.assert_allclose(np.asarray(arr_a), np.asarray(arr_b), atol=atol, rtol=1e-9)


def test_full_harmonic_vi_training_parity_unit_cost_and_all_loss_terms() -> None:
    problem = _make_problem(cost=None, use_gauss_newton=False, seed=0, include_all_terms=True)
    py_res = train_harmonic_vi(problem, engine="python")
    rs_res = train_harmonic_vi(problem, engine="rust_wasm")

    # Real Rust calls must be observed in BOTH critic_vi and actor_refine stages
    rep = rs_res["engine_report"]
    assert rep["executed_in_rust"] is True
    assert rep["engine_effective"] == "hybrid"
    assert rep["fallback_reason"] is None
    assert rep["stages"]["critic_vi"]["rust_vi_batches"] > 0
    assert rep["stages"]["critic_vi"]["rust_actor_vjp_batches"] > 0
    assert rep["stages"]["actor_refine"]["rust_vi_batches"] > 0
    assert rep["stages"]["actor_refine"]["rust_actor_vjp_batches"] > 0
    assert "mlp_forward_backward" in rep["python_retained_operations"]
    assert "adam_update" in rep["python_retained_operations"]

    # Python baseline records 0 Rust calls
    assert py_res["engine_report"]["executed_in_rust"] is False
    assert py_res["engine_report"]["engine_effective"] == "python"

    # Weights, history, and rollout trajectories must match tightly
    _assert_weights_close(rs_res["critic"], py_res["critic"], atol=1e-10)
    _assert_weights_close(rs_res["actor"], py_res["actor"], atol=1e-10)
    assert len(rs_res["diagnostic"]["runs"]) == len(py_res["diagnostic"]["runs"])
    for r_rs, r_py in zip(rs_res["diagnostic"]["runs"], py_res["diagnostic"]["runs"], strict=True):
        assert r_rs["reason"] == r_py["reason"]
        np.testing.assert_allclose(
            np.asarray(r_rs["states"]), np.asarray(r_py["states"]), atol=1e-9, rtol=1e-9
        )


def test_symbolic_and_quadratic_costs_with_gauss_newton() -> None:
    quad_cost = {
        "constant": 1.0,
        "state_reference": [0.0] * 6,
        "action_reference": [0.0, 0.0],
        "q": np.eye(6).tolist(),
        "r": [[0.1, 0.0], [0.0, 0.1]],
    }
    for cost in ("1 + x0^2 + x1^2 + 0.1*u0^2 + 0.1*u1^2", quad_cost):
        problem = _make_problem(cost=cost, use_gauss_newton=True, seed=1, include_all_terms=False)
        py_res = train_harmonic_vi(problem, engine="python")
        rs_res = train_harmonic_vi(problem, engine="rust_wasm")

        rep = rs_res["engine_report"]
        assert rep["executed_in_rust"] is True
        assert rep["stages"]["critic_vi"]["rust_vi_batches"] > 0
        assert rep["stages"]["actor_refine"]["rust_actor_vjp_batches"] > 0
        _assert_weights_close(rs_res["critic"], py_res["critic"], atol=1e-9)
        _assert_weights_close(rs_res["actor"], py_res["actor"], atol=1e-9)


def test_critic_only_and_actor_refit_with_same_snapshot() -> None:
    problem = _make_problem(cost="1 + 0.5*x0^2 + 0.2*u0^2", use_gauss_newton=False, seed=2)
    # Stage 1: critic-only in Rust vs Python
    py_c = train_harmonic_vi(problem, critic_only=True, engine="python")
    rs_c = train_harmonic_vi(problem, critic_only=True, engine="rust_wasm")

    assert rs_c["engine_report"]["executed_in_rust"] is True
    assert rs_c["engine_report"]["stages"]["critic_vi"]["rust_vi_batches"] > 0
    assert "actor_refine" not in rs_c["engine_report"]["stages"]
    _assert_weights_close(rs_c["critic"], py_c["critic"], atol=1e-10)

    # Stage 2: actor refit reusing the SAME frozen critic snapshot
    py_a = train_harmonic_vi(problem, critic_weights=rs_c["critic"], engine="python")
    rs_a = train_harmonic_vi(problem, critic_weights=rs_c["critic"], engine="rust_wasm")

    assert rs_a["engine_report"]["executed_in_rust"] is True
    assert rs_a["engine_report"]["stages"]["actor_refine"]["rust_actor_vjp_batches"] > 0
    _assert_weights_close(rs_a["actor"], py_a["actor"], atol=1e-10)
    assert MeshlessModel.from_problem(problem) is not None
