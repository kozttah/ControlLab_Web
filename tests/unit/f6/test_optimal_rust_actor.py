"""Parity tests for WP-V2-P13-05-F6-ACTOR (Rust RK4 adjoint and two-stage actor refit)."""

from __future__ import annotations

import numpy as np

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.fuzzy.symbolic_qlpv import parse_expression
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.rust_bridge import eval_actor_rk4_vjp_native
from tests.oracles.test_optimal_rust_reference import RUST_PARITY_TOLERANCES


def test_rust_actor_rk4_vjp_matches_central_finite_differences_nonlinear():
    symbols = ("x0", "x1", "u0", "u1")
    dyn_exprs = [
        parse_expression("-0.6*x0 + sin(x1) + 0.8*u0"),
        parse_expression("-0.3*x1 + 0.4*x0*u1 + cos(u0)"),
    ]
    cost_expr = [parse_expression("0.25 + x0^2 + 0.5*x1^2 + 0.3*u0^2 + 0.2*u1^2")]
    dyn_ir = compile_expression_graph(dyn_exprs, symbols)
    cost_ir = compile_expression_graph(cost_expr, symbols)

    x0 = np.array([0.45, -0.35], dtype=float)
    u = np.array([0.25, -0.55], dtype=float)
    cot_x = np.array([1.2, -0.7], dtype=float)
    cot_cost = 0.85

    x_next, cost, dx0, du = eval_actor_rk4_vjp_native(
        dyn_ir, cost_ir, x0, u, cot_x, cot_cost, dt=0.1, substeps=4
    )
    assert np.all(np.isfinite(x_next)) and np.isfinite(cost)

    eps = 1e-6

    def scalar_obj(xv: np.ndarray, uv: np.ndarray) -> float:
        xn, c, _, _ = eval_actor_rk4_vjp_native(
            dyn_ir, cost_ir, xv, uv, np.zeros(2), 0.0, dt=0.1, substeps=4
        )
        return float(np.dot(cot_x, xn) + cot_cost * c)

    fd_x = np.zeros(2)
    for i in range(2):
        e = np.zeros(2)
        e[i] = eps
        fd_x[i] = (scalar_obj(x0 + e, u) - scalar_obj(x0 - e, u)) / (2 * eps)

    fd_u = np.zeros(2)
    for j in range(2):
        e = np.zeros(2)
        e[j] = eps
        fd_u[j] = (scalar_obj(x0, u + e) - scalar_obj(x0, u - e)) / (2 * eps)

    np.testing.assert_allclose(
        dx0,
        fd_x,
        atol=RUST_PARITY_TOLERANCES["actor_grad_abs"],
        rtol=RUST_PARITY_TOLERANCES["actor_grad_rel"],
    )
    np.testing.assert_allclose(
        du,
        fd_u,
        atol=RUST_PARITY_TOLERANCES["actor_grad_abs"],
        rtol=RUST_PARITY_TOLERANCES["actor_grad_rel"],
    )


def test_actor_refit_preserves_frozen_critic_and_zero_weight_terms():
    p = MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "training_method": "harmonic_vi",
            "states": [{"name": f"x{i}", "lower": -1.0, "upper": 1.0} for i in range(6)],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["-x0+u", *[f"-x{i}" for i in range(1, 6)]],
            "target": {"lower": [-0.2] * 6, "upper": [0.2] * 6},
            "dt": 0.1,
            "actor_hidden_layers": [3],
            "critic_hidden_layers": [3],
            "training": {
                "points": 64,
                "validation_points": 8,
                "updates": 1,
                "batch_size": 32,
                "seed": 1,
            },
            "actor_loss": {
                "pretrain": {"epochs": 1, "weights": {"r": 1.0, "b": 0.0, "c": 0.0}},
                "refinement": {"epochs": 1, "weights": {"r": 1.0, "b": 0.5, "d": 0.5}},
                "horizon": 2,
            },
            "test_battery": {
                "initial_states": [[0.3] * 6, [-0.3] * 6],
                "arrival_timeout": 0.3,
                "post_contact_window": 0.1,
            },
        }
    )
    critic_only = train_harmonic_vi(p, critic_only=True)
    assert "actor" not in critic_only and "diagnostic" not in critic_only
    staged = train_harmonic_vi(p, critic_weights=critic_only["critic"])
    assert staged["critic"] == critic_only["critic"]
    assert set(staged["history"][0]["terms"]) == {"R"}
    assert set(staged["history"][1]["terms"]) == {"R", "B", "D"}
