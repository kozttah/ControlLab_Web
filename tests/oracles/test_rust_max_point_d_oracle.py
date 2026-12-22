"""Independent integrator/terminal trajectory oracle for the point-D refit."""

from functools import partial
import numpy as np
import pytest
from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.io.meshless import build_critic_snapshot, validate_refit_critic
from control_lab.optimization.optimal_control.actor_loss_bptt import pathwise_term
from control_lab.optimization.optimal_control.actor_loss_train import _build_training_rust_contexts
from control_lab.optimization.optimal_control.actor_network import (
    AcceleratedActor,
    actor_forward_native,
    actor_vjp_native,
    trajectory_adjoint_native,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.rust_bridge import (
    eval_actor_rk4_vjp_batch_native,
    eval_vi_rk4_batch_native,
    terminal_lqr_native,
)
from control_lab.optimization.optimal_control.terminal_lqr import TerminalLQR, build_terminal_lqr
from control_lab.optimization.optimal_control.terminal_meshless import resolve_meshless_terminal
from control_lab.optimization.optimal_control.terminal_trim import TerminalTrim

LOW, HIGH = -1.1, 1.5
ULO, UHI = -1.0, 0.6
DT, HORIZON = 0.2, 4
ORIGINS = np.array([[v, 0, 0, 0, 0, 0] for v in (0.29, 0.55, 1.3, 0.1, -0.9)])


def problem(cost, mode):
    return MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "states": [
                {"name": f"x{i}", "lower": LOW if i == 0 else -1, "upper": HIGH if i == 0 else 1}
                for i in range(6)
            ],
            "actions": [{"name": "u", "lower": ULO, "upper": UHI}],
            "dynamics": ["u", "0", "0", "0", "0", "0"],
            "target": {
                "kind": "point_lqr",
                "point": [0] * 6,
                "constant_references": [f"x{i}" for i in range(1, 6)],
                "terminal_value": mode,
                "use_local_lqr": True,
            },
            "dt": DT,
            "substeps": 2,
            "cost": None
            if cost == "unit"
            else {
                "constant": 0.7,
                "q": np.diag([2.0, 1.0, 1.0, 1.0, 1.0, 1.0]).tolist(),
                "r": [[0.3]],
                "state_reference": [0] * 6,
                "action_reference": [0.0],
            },
            "training_method": "harmonic_vi",
            "actor_hidden_layers": [2],
            "critic_hidden_layers": [2],
            "training": {
                "points": 80,
                "validation_points": 12,
                "updates": 2,
                "batch_size": 32,
                "seed": 7,
            },
            "actor_loss": {
                "horizon": HORIZON,
                "pretrain": {"epochs": 0, "weights": {"e": 1}},
                "refinement": {"epochs": 1, "weights": {"d": 1.3}},
            },
            "test_battery": {
                "initial_states": ORIGINS[:2].tolist(),
                "arrival_timeout": 1.0,
                "post_contact_window": 0.25,
            },
        }
    )


def forward(params, x, actor):
    # Independent forward evaluation, no production Network or VJP.
    z = x.copy()
    z[0] = (z[0] - (LOW + HIGH) / 2) / ((HIGH - LOW) / 2)
    hidden = np.maximum(z @ params[0] + params[1], 0.0)
    raw = hidden @ params[2] + params[3]
    return float(np.tanh(raw[0]) if actor else 1 / (1 + np.exp(-raw[0])))


def scalar_oracle(params, critic, cost, mode, origins=ORIGINS):
    # For a held integrator input RK4 is exact: x_next=x+DT*u.
    # Endpoint trapezoid (not continuous quadratic integral) is the specified cost.
    returns, paths = [], []
    for start in origins:
        x = float(start[0])
        s = 0.0
        path = []
        for _ in range(HORIZON):
            if x * x <= 0.04:
                break
            state = np.array([x, 0.0, 0.0, 0.0, 0.0, 0.0])
            u = (ULO + UHI) / 2 + (UHI - ULO) / 2 * forward(params, state, True)
            y = x + DT * u
            if not LOW <= y <= HIGH:
                path.append("invalid")
                break
            s += DT if cost == "unit" else DT * (0.7 + x * x + y * y + 0.3 * u * u)
            x = y
            path.append("contact" if x * x <= 0.04 else "hold")
        if path and path[-1] == "invalid":
            result = 1.0
        else:
            if x * x <= 0.04:
                q = 2 * x * x
                w = q / (1 + q) if mode == "quadratic" else 0.0
            else:
                w = forward(critic, np.array([x, 0.0, 0.0, 0.0, 0.0, 0.0]), False)
            result = 1 - (1 - w) / (1 + s * (1 - w))
        returns.append(result)
        paths.append(tuple(path))
    return np.asarray(returns), tuple(paths)


@pytest.mark.parametrize(
    "cost,mode", [("unit", "zero"), ("quadratic", "zero"), ("quadratic", "quadratic")]
)
@pytest.mark.parametrize("fusion", ["absent", "native", "refused"])
def test_point_d_independent_integrator_oracle(cost, mode, fusion):
    p = problem(cost, mode)
    # Known positive terminal quadratic and exact contact radius .2; not a synthesis claim.
    trim = TerminalTrim(np.zeros(6), np.zeros(1), (0,), np.zeros((1, 1)), np.ones((1, 1)), 0.0, 0.0)
    terminal = TerminalLQR(trim, np.array([[2.0]]), np.array([[0.5]]), 0.08, 0.9, 0.0, {})
    plain = resolve_meshless_terminal(p, controller=terminal)
    hybrid = resolve_meshless_terminal(
        p, controller=terminal, terminal_kernel=terminal_lqr_native, rust_report={}
    )
    pm, hm = MeshlessModel.from_problem(plain), MeshlessModel.from_problem(hybrid)
    kernels = {
        "vi_fn": eval_vi_rk4_batch_native,
        "domain_vi_fn": partial(eval_vi_rk4_batch_native, domain_only=True),
        "vjp_fn": eval_actor_rk4_vjp_batch_native,
        "retained_rk4": True,
        "terminal_fn": terminal_lqr_native,
        "network_forward": actor_forward_native,
        "network_vjp": actor_vjp_native,
        "ellipsoid_refit_d": True,
    }
    if fusion == "native":
        kernels["trajectory_adjoint"] = trajectory_adjoint_native
    elif fusion == "refused":

        def refused(*args):
            raise ValidationError("Independent test: optional fused callback refused.")

        kernels["trajectory_adjoint"] = refused
    ctx = _build_training_rust_contexts(hybrid, "rust_wasm", kernels)[2]
    critic = Network(6, 1, np.random.default_rng(4), hidden_layers=(2,))
    actor = Network(6, 1, np.random.default_rng(5), True, hidden_layers=(2,))
    native = AcceleratedActor(6, 1, np.random.default_rng(5), (2,), ctx, lambda: False)
    for net in (actor, native, critic):
        net.params[0][:] = 0.1
        net.params[0][0] = [0.12, -0.18]
        net.params[1][:] = [0.8, 0.9]
        net.params[2][:] = [[0.32], [-0.2]]
        net.params[3][:] = [-1.0] if net.actor else [0.2]
    snapshot = build_critic_snapshot(p, critic.export())
    assert validate_refit_critic(p, snapshot) == snapshot["critic"]
    params = [a.copy() for a in actor.params]
    cp = [a.copy() for a in critic.params]
    vals, branches = scalar_oracle(params, cp, cost, mode)
    assert branches[0] == ("contact",) and len(branches[1]) > 1 and branches[1][-1] == "contact"
    assert branches[2] == ("hold",) * HORIZON and branches[3] == ()
    assert branches[4][0] == "hold" and branches[4][-1] == "invalid"
    scalar = adjoint_problem_score(plain, pm, critic)
    batch = adjoint_problem_score(hybrid, hm, critic, batched=True, rust_context=ctx)
    expect = pathwise_term(plain, pm, actor, critic, scalar, ORIGINS, HORIZON)
    got = pathwise_term(hybrid, hm, native, critic, batch, ORIGINS, HORIZON)
    assert got.invalid == expect.invalid == 1
    assert got.value == pytest.approx(vals.mean(), abs=2e-12)
    assert expect.value == pytest.approx(vals.mean(), abs=2e-12)
    # Every parameter: centered FD of independent full trajectories, fixed branches.
    fd = []
    for a in params:
        g = np.zeros_like(a)
        for i in np.ndindex(a.shape):
            old = a[i]
            a[i] = old + 1.0e-6
            plus, bp = scalar_oracle(params, cp, cost, mode)
            a[i] = old - 1.0e-6
            minus, bm = scalar_oracle(params, cp, cost, mode)
            a[i] = old
            assert bp == bm == branches
            assert plus[4] == minus[4] == 1
            g[i] = (plus.mean() - minus.mean()) / 2.0e-6
        fd.append(g)
    for gg, gp, gf in zip(got.gradients, expect.gradients, fd, strict=True):
        np.testing.assert_allclose(gg, gf, atol=1e-7, rtol=1e-6)
        np.testing.assert_allclose(gp, gf, atol=1e-7, rtol=1e-6)
    assert any(np.linalg.norm(g) > 1e-4 for g in fd)
    invalid = pathwise_term(hybrid, hm, native, critic, batch, ORIGINS[4:], HORIZON)
    assert (
        invalid.invalid == 1
        and invalid.value == 1
        and all(not np.any(g) for g in invalid.gradients)
    )
    native.apply_gradients([1.3 * g for g in got.gradients])
    for a, old, m, v, g in zip(native.params, params, native.m, native.v, fd, strict=True):
        weighted = 1.3 * g
        np.testing.assert_allclose(m, 0.1 * weighted, atol=1e-8)
        np.testing.assert_allclose(v, 0.001 * weighted**2, atol=1e-9)
        np.testing.assert_allclose(a, old - 0.001 * weighted / (np.abs(weighted) + 1e-8), atol=1e-6)
    assert native.t == 1 and build_critic_snapshot(p, critic.export()) == snapshot
    counts = ctx["counters"]
    for key in (
        "rust_d_rollout_rows",
        "rust_d_retained_vjp_rows",
        "rust_d_actor_input_vjp_rows",
        "rust_d_actor_param_vjp_rows",
        "rust_d_terminal_rows",
    ):
        assert counts[key] > 0
    assert bool(counts.get("rust_d_trajectory_adjoint_rows")) == (fusion == "native")
    if fusion == "refused":
        assert counts["rust_d_actor_input_vjp_rows"] > counts["rust_d_retained_vjp_rows"]


def test_point_d_unit_stage_quadratic_terminal_rejected():
    with pytest.raises(ValidationError, match="quadrático"):
        build_terminal_lqr(problem("unit", "quadratic"))
