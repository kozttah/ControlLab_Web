"""Parity tests for WP-V2-P13-04-F6-VI (Rust batch RK4, trapezoidal cost, and greedy VI)."""

from __future__ import annotations

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.rust_bridge import eval_vi_rk4_batch_native
from tests.oracles.test_optimal_rust_reference import RUST_PARITY_TOLERANCES, harmonic_compose


@pytest.mark.parametrize("cost_expr", [None, "0.2 + x0^2 + 0.5*u^2"])
def test_rust_vi_rk4_batch_matches_python_meshless_model(cost_expr):
    raw = {
        "mode": "meshless",
        "training_method": "harmonic_vi",
        "states": [{"name": f"x{i}", "lower": -1.5, "upper": 1.5} for i in range(6)],
        "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
        "dynamics": ["-0.5*x0 + u", "-0.4*x1 + 0.2*x0", *([f"-0.3*x{i}" for i in range(2, 6)])],
        "target": {"lower": [-0.15] * 6, "upper": [0.15] * 6},
        "dt": 0.1,
        "substeps": 4,
        "test_battery": {
            "initial_states": [[0.6, 0, 0, 0, 0, 0], [-0.6, 0, 0, 0, 0, 0]],
            "arrival_timeout": 1.0,
            "post_contact_window": 0.2,
        },
    }
    if cost_expr is not None:
        raw["cost"] = cost_expr
    p = MeshlessProblem.from_dict(raw)
    model = MeshlessModel.from_problem(p)

    symbols = (*[s.name for s in p.states], *[a.name for a in p.actions])
    dyn_ir = compile_expression_graph(p.dynamics, symbols)
    cost_ir = compile_expression_graph([p.cost], symbols) if cost_expr is not None else None

    rng = np.random.default_rng(7)
    x_batch = rng.uniform(-1.0, 1.0, size=(12, 6))
    x_batch[0] = np.zeros(6)  # inside target
    x_batch[1] = np.array([1.49, 0.0, 0.0, 0.0, 0.0, 0.0])  # near domain boundary
    u_batch = rng.uniform(-1.0, 1.0, size=(12, 1))
    u_batch[1] = np.array([1.0])  # pushes outside domain

    rs_x, rs_cost, rs_adm, rs_term = eval_vi_rk4_batch_native(
        dyn_ir,
        cost_ir,
        x_batch,
        u_batch,
        dt=p.dt,
        substeps=p.substeps,
        x_lo=model.state_lower,
        x_hi=model.state_upper,
        t_lo=model.target_lower,
        t_hi=model.target_upper,
    )

    for i in range(len(x_batch)):
        tr = model.transition(x_batch[i], u_batch[i])
        assert rs_adm[i] == (tr.status == "ok")
        if tr.status == "ok":
            assert rs_term[i] == tr.terminal
            np.testing.assert_allclose(
                rs_x[i], tr.x_next, atol=RUST_PARITY_TOLERANCES["rk4_state_abs"], rtol=0
            )
            assert rs_cost[i] == pytest.approx(tr.cost, abs=RUST_PARITY_TOLERANCES["rk4_cost_abs"])
            z_next = 0.0 if tr.terminal else 0.35
            assert harmonic_compose(rs_cost[i], z_next) == pytest.approx(
                harmonic_compose(tr.cost, z_next), abs=RUST_PARITY_TOLERANCES["vi_target_abs"]
            )


@pytest.mark.parametrize("use_gn", [False, True])
def test_vi_critic_only_gn_on_and_off_preserves_frozen_critic_invariants(use_gn):
    p = MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "training_method": "harmonic_vi",
            "use_gauss_newton": use_gn,
            "states": [{"name": f"x{i}", "lower": -1.0, "upper": 1.0} for i in range(6)],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["-x0+u", *[f"-x{i}" for i in range(1, 6)]],
            "target": {"lower": [-0.2] * 6, "upper": [0.2] * 6},
            "dt": 0.1,
            "cost": "0.1 + x0^2 + 0.5*u^2",
            "actor_hidden_layers": [3],
            "critic_hidden_layers": [3],
            "training": {
                "points": 64,
                "validation_points": 8,
                "updates": 1,
                "batch_size": 32,
                "seed": 0,
            },
            "test_battery": {
                "initial_states": [[0.3] * 6, [-0.3] * 6],
                "arrival_timeout": 0.3,
                "post_contact_window": 0.1,
            },
        }
    )
    res = train_harmonic_vi(p, critic_only=True)
    assert "actor" not in res and "diagnostic" not in res
    assert res["validation"]["vi_evaluations"] > 0
