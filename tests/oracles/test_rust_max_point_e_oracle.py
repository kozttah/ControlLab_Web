"""Independent analytic integrator score oracle with fixed latent finite differences."""

import math
from functools import partial

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.io.meshless import build_critic_snapshot, validate_refit_critic
from control_lab.optimization.optimal_control.actor_loss_train import _build_training_rust_contexts
from control_lab.optimization.optimal_control.actor_network import (
    AcceleratedActor,
    actor_forward_native,
    actor_vjp_native,
)
from control_lab.optimization.optimal_control.harmonic_score_batch import (
    EllipsoidScoreTransitions,
    reinforce_point_rollout,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.rust_bridge import (
    eval_actor_rk4_vjp_batch_native,
    eval_vi_rk4_batch_native,
    terminal_lqr_native,
)
from control_lab.optimization.optimal_control.terminal_lqr import TerminalLQR, build_terminal_lqr
from control_lab.optimization.optimal_control.terminal_meshless import resolve_meshless_terminal
from control_lab.optimization.optimal_control.terminal_trim import TerminalTrim
from tests.oracles.test_rust_max_point_d_oracle import (
    LOW,
    HIGH,
    ULO,
    UHI,
    DT,
    HORIZON,
    ORIGINS,
    problem,
    forward,
)

SIGMA = 0.12


def raw(params, x):
    z = x.copy()
    z[0] = (z[0] - (LOW + HIGH) / 2) / ((HIGH - LOW) / 2)
    return float((np.maximum(z @ params[0] + params[1], 0) @ params[2] + params[3])[0])


def harmonic(s, w):
    return 1 - (1 - w) / (1 + s * (1 - w))


def manual(params, critic, cost, mode, seed, stream):
    # Each origin has its own RNG; no production transition/score implementation used.
    children = np.random.SeedSequence(seed, spawn_key=(0x4553434F, *stream)).spawn(len(ORIGINS))
    paths = []
    returns = []
    contacts = violations = truncations = 0
    for start, child in zip(ORIGINS, children, strict=True):
        rng = np.random.default_rng(child)
        x = float(start[0])
        s = 0.0
        path = []
        for _ in range(HORIZON):
            if x * x <= 0.04:
                break
            state = np.array([x, 0.0, 0.0, 0.0, 0.0, 0.0])
            z = raw(params, state) + SIGMA * float(rng.standard_normal(1)[0])
            u = (ULO + UHI) / 2 + (UHI - ULO) / 2 * np.tanh(z)
            y = x + DT * u
            base = harmonic(s, forward(critic, state, False))
            if not LOW <= y <= HIGH:
                path.append((state, z, base, "invalid"))
                break
            s += DT if cost == "unit" else DT * (0.7 + x * x + y * y + 0.3 * u * u)
            x = y
            path.append((state, z, base, "contact" if x * x <= 0.04 else "hold"))
        if path and path[-1][3] == "invalid":
            J = 1.0
            violations += 1
        elif x * x <= 0.04:
            q = 2 * x * x
            J = harmonic(s, q / (1 + q) if mode == "quadratic" else 0.0)
            contacts += 1
        else:
            J = harmonic(s, forward(critic, np.array([x, 0.0, 0.0, 0.0, 0.0, 0.0]), False))
            truncations += 1
        paths.append(path)
        returns.append(J)
    return paths, np.asarray(returns), (contacts, violations, truncations)


def objective(params, paths, returns):
    total = 0.0
    for path, J in zip(paths, returns, strict=True):
        for x, z, base, _ in path:
            logp = (
                -0.5 * ((z - raw(params, x)) / SIGMA) ** 2
                - math.log(SIGMA)
                - 0.5 * math.log(2 * math.pi)
            )
            total += (J - base) * logp
    return total / len(paths)


@pytest.mark.parametrize(
    "cost,mode", [("unit", "zero"), ("quadratic", "zero"), ("quadratic", "quadratic")]
)
@pytest.mark.parametrize("seed,stream", [(7, (0, 1, 2)), (17, (7, 8, 9))])
def test_point_e_independent_integrator_oracle(cost, mode, seed, stream):
    dto = problem(cost, mode).to_dict()
    dto["actor_loss"]["refinement"]["weights"] = {"e": 0.7}
    p = MeshlessProblem.from_dict(dto)
    trim = TerminalTrim(np.zeros(6), np.zeros(1), (0,), np.zeros((1, 1)), np.ones((1, 1)), 0.0, 0.0)
    terminal = TerminalLQR(trim, np.array([[2.0]]), np.array([[0.5]]), 0.08, 0.9, 0.0, {})
    hybrid = resolve_meshless_terminal(
        p, controller=terminal, terminal_kernel=terminal_lqr_native, rust_report={}
    )
    hm = MeshlessModel.from_problem(hybrid)
    kernels = {
        "vi_fn": eval_vi_rk4_batch_native,
        "domain_vi_fn": partial(eval_vi_rk4_batch_native, domain_only=True),
        "vjp_fn": eval_actor_rk4_vjp_batch_native,
        "retained_rk4": True,
        "terminal_fn": terminal_lqr_native,
        "network_forward": actor_forward_native,
        "network_vjp": actor_vjp_native,
        "ellipsoid_refit_e": True,
    }
    ctx = _build_training_rust_contexts(hybrid, "rust_wasm", kernels)[2]
    native = AcceleratedActor(6, 1, np.random.default_rng(5), (2,), ctx, lambda: False)
    critic = Network(6, 1, np.random.default_rng(4), hidden_layers=(2,))
    for net in (native, critic):
        net.params[0][:] = 0.1
        net.params[0][0] = [0.12, -0.18]
        net.params[1][:] = [0.8, 0.9]
        net.params[2][:] = [[0.32], [-0.2]]
        net.params[3][:] = [-1.0] if net.actor else [0.2]
    snapshot = build_critic_snapshot(p, critic.export())
    assert validate_refit_critic(p, snapshot) == snapshot["critic"]
    params = [a.copy() for a in native.params]
    cp = [a.copy() for a in critic.params]
    paths, returns, counts = manual(params, cp, cost, mode, seed, stream)
    assert all(x > 0 for x in counts)
    assert paths[3] == [] and returns[4] == 1 and len(paths[4]) > 1
    adapter = EllipsoidScoreTransitions(
        hybrid, hm, kernels, lambda: False, counters=ctx["counters"]
    )
    got = reinforce_point_rollout(
        ORIGINS,
        native,
        hm,
        adapter,
        lambda x: critic.input_gradient(hm.normalize_state(x))[0],
        horizon=HORIZON,
        sigma=SIGMA,
        seed=seed,
        stream=stream,
        evaluation_budget=len(ORIGINS) * HORIZON,
        is_terminal=hm.contains_target,
        terminal_value=hybrid.terminal_value,
    )
    np.testing.assert_allclose(got.returns, returns, atol=2e-12)
    assert (got.contacts, got.violations, got.truncations) == counts
    assert got.transition_calls == sum(map(len, paths))
    assert got.surrogate == pytest.approx(objective(params, paths, returns), abs=2e-12)
    fd = []
    for a, g in zip(params, got.gradients, strict=True):
        grad = np.zeros_like(a)
        for i in np.ndindex(a.shape):
            old = a[i]
            a[i] = old + 1e-6
            plus = objective(params, paths, returns)
            a[i] = old - 1e-6
            minus = objective(params, paths, returns)
            a[i] = old
            grad[i] = (plus - minus) / 2e-6
        np.testing.assert_allclose(g, grad, atol=1e-7, rtol=1e-6)
        fd.append(grad)
    assert any(np.linalg.norm(g) > 1e-4 for g in fd)
    native.apply_gradients([0.7 * g for g in got.gradients])
    for a, old, m, v, g in zip(native.params, params, native.m, native.v, fd, strict=True):
        weighted = 0.7 * g
        np.testing.assert_allclose(m, 0.1 * weighted, atol=1e-8)
        np.testing.assert_allclose(v, 0.001 * weighted**2, atol=1e-9)
        np.testing.assert_allclose(a, old - 0.001 * weighted / (np.abs(weighted) + 1e-8), atol=1e-6)
    assert native.t == 1 and build_critic_snapshot(p, critic.export()) == snapshot
    c = ctx["counters"]
    assert (
        0
        < c["rust_e_score_rk4_rows"]
        <= c["rust_score_admitted_rk4_rows"]
        <= c["rust_score_rk4_rows"]
    )
    assert c["rust_e_actor_raw_vjp_rows"] == got.transition_calls and c["rust_e_terminal_rows"] > 0


def test_point_e_unit_stage_quadratic_terminal_rejected():
    with pytest.raises(ValidationError, match="quadrático"):
        build_terminal_lqr(problem("unit", "quadratic"))
