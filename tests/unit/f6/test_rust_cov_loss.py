"""Independent detached E oracle and matched all-term VI actor-refit tests."""

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import CancelledError, ResourceLimitError
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.actor_network import AcceleratedActor
from control_lab.optimization.optimal_control.harmonic_score import reinforce_rollout
from control_lab.optimization.optimal_control.harmonic_score_batch import (
    ScoreTransitions,
    reinforce_rollout_batched,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.rust_bridge import eval_actor_rk4_vjp_batch_native

from tests.unit.f6.test_rust_cov_gpi import KERNELS, compare
from tests.unit.f6.test_rust_training_pipeline import _make_problem

SCORE = {
    **KERNELS,
    "vjp_fn": eval_actor_rk4_vjp_batch_native,
    "retained_rk4": True,
    "score_rollout_batches": True,
}


def e_problem():
    dto = _make_problem(cost="1+0.2*u0^2+0.12*u1^2").to_dict()
    dto["actions"] = [
        {"name": "u0", "lower": -0.3, "upper": 1.5},
        {"name": "u1", "lower": -2.0, "upper": 0.8},
    ]
    dto["nominal_action"] = [0.0, 0.0]
    dto["dynamics"] = ["u0", "u1", *[f"-0.3*x{i}" for i in range(2, 6)]]
    return MeshlessProblem.from_dict(dto)


def test_detached_oracle_mixed_returns_exact_seed_and_zero_terminal():
    p = e_problem()
    model = MeshlessModel.from_problem(p)
    x = np.array([[0] * 6, [-0.34, 0, 0, 0, 0, 0], [0.98, 0, 0, 0, 0, 0], [-0.65, 0.7, 0, 0, 0, 0]])
    params = dict(
        horizon=3,
        sigma=0.19,
        seed=29,
        stream=(0, 1, 7),
        evaluation_budget=12,
        is_terminal=model.contains_target,
    )
    critic = lambda _: 0.25  # noqa: E731
    rng = np.random.default_rng(3)
    base = Network(6, 2, rng, True, hidden_layers=(4,))
    rust = AcceleratedActor(6, 2, rng, (4,), {**SCORE, "counters": {}}, lambda: False)
    for net in (base, rust):
        for array in net.params:
            array.fill(0.0)
        net.params[-1][:] = [0.22, -0.06]
    observations = []

    def mean(state):
        y, history, raw = base.forward(model.normalize_state(state[None, :]))
        return raw[0], lambda delta: base.parameter_gradients(y, history, delta[None, :], raw=True)

    def transition(state, u):
        tr = model.transition(state, u)
        observations.append((state.copy(), u.copy(), tr.cost, tr.status == "ok", tr.terminal))
        return tr.x_next, tr.cost, tr.status == "ok", tr.terminal

    python = reinforce_rollout(
        x, mean, transition, critic, lower=model.action_lower, upper=model.action_upper, **params
    )
    adapter = ScoreTransitions(p, model, SCORE, lambda: False)
    native = reinforce_rollout_batched(x, rust, model, adapter, critic, **params)
    for field in vars(python):
        compare(getattr(python, field), getattr(native, field))
    assert (native.contacts, native.violations, native.truncations) == (2, 1, 1)
    assert adapter.counters["rust_score_rk4_rows"] == native.transition_calls

    # Independent detached likelihood objective: materialize latent z using
    # exactly one stream per origin, with no draws for the absorbing origin.
    mu, sigma = base.params[-1].copy(), params["sigma"]
    children = np.random.SeedSequence(29, spawn_key=(0x4553434F, 0, 1, 7)).spawn(len(x))
    half = (model.action_upper - model.action_lower) / 2
    mid = (model.action_upper + model.action_lower) / 2
    z_frozen, adv_frozen = [], []
    k = 0
    for i, child in enumerate(children):
        if i == 0:
            continue
        prefix = 0.0
        gen = np.random.default_rng(child)
        for _ in range(params["horizon"]):
            _state, u, cost, ok, terminal = observations[k]
            k += 1
            z = mu + sigma * gen.standard_normal(2)
            np.testing.assert_array_equal(u, mid + half * np.tanh(z))
            z_frozen.append(z)
            adv_frozen.append(python.returns[i] - (0.25 + prefix * 0.75) / (1 + prefix * 0.75))
            if not ok or terminal:
                break
            prefix += cost

    def detached_objective(m):
        exponent = -(((np.asarray(z_frozen) - m) / sigma) ** 2).sum(1) / 2
        return np.dot(adv_frozen, exponent - 2 * np.log(sigma * np.sqrt(2 * np.pi))) / len(x)

    assert native.surrogate == pytest.approx(detached_objective(mu), abs=1e-12)
    eye = np.eye(2) * 2e-6
    fd = np.array([(detached_objective(mu + d) - detached_objective(mu - d)) / 4e-6 for d in eye])
    np.testing.assert_allclose(native.gradients[-1], fd, atol=1e-9, rtol=1e-7)
    assert rust.kernels["counters"]["rust_actor_mlp_vjp_rows"] == native.transition_calls

    counts = dict(adapter.counters)
    zero = reinforce_rollout_batched(x[:1], rust, model, adapter, critic, **params)
    assert zero.contacts == 1 and zero.transition_calls == 0 and zero.surrogate == 0
    assert adapter.counters == counts
    assert not any(g.any() for g in zero.gradients)
    with pytest.raises(ResourceLimitError):
        reinforce_rollout_batched(
            x, rust, model, adapter, critic, **{**params, "evaluation_budget": 11}
        )
    with pytest.raises(CancelledError):
        reinforce_rollout_batched(
            x, rust, model, adapter, critic, **params, cancel_check=lambda: True
        )


def profile_dto(names):
    dto = _make_problem(cost=None).to_dict()
    dto["actor_loss"] = {
        "horizon": 3,
        "sigma": 0.15,
        "pretrain": {"epochs": 0, "weights": {}},
        "refinement": {"epochs": 1, "weights": {k.lower(): 0.7 for k in names}},
    }
    return dto


@pytest.mark.parametrize("terms", ["R", "B", "C", "D", "E", "RBCDE"])
def test_isolated_and_combined_loss_with_frozen_critic_refit(terms):
    p = MeshlessProblem.from_dict(profile_dto(terms))
    snapshot = train_harmonic_vi(p, critic_only=True)["critic"]
    base = train_harmonic_vi(
        p,
        critic_weights=snapshot,
        engine="rust_wasm",
        rust_kernels={**SCORE, "score_rollout_batches": False},
    )
    got = train_harmonic_vi(p, critic_weights=snapshot, engine="rust_wasm", rust_kernels=SCORE)
    # Refit does not learn a new teacher. Compare all scientific outputs
    # including terms and trajectories, excluding engine telemetry and clocks.
    filtered = {"engine_report", "training_seconds"}
    assert base["critic"] == got["critic"]
    compare(
        {k: v for k, v in base.items() if k not in filtered},
        {k: v for k, v in got.items() if k not in filtered},
    )
    counts = got["engine_report"]["stages"]["actor_refine"]
    assert bool(counts.get("rust_score_rk4_rows")) == ("E" in terms)


def test_score_streams_survive_more_than_one_block_and_cancel_inside_kernel():
    p = e_problem()
    m = MeshlessModel.from_problem(p)
    actor = Network(6, 2, np.random.default_rng(44), True, hidden_layers=(4,))
    x = np.zeros((131, 6))
    x[:, 0] = np.linspace(-0.9, -0.31, len(x))
    x[:, 1] = 0.7

    def mean(q):
        y, saved, raw = actor.forward(m.normalize_state(q[None, :]))
        return raw[0], lambda delta: actor.parameter_gradients(y, saved, delta[None, :], raw=True)

    def scalar(q, u):
        tr = m.transition(q, u)
        return tr.x_next, tr.cost, tr.status == "ok", tr.terminal

    def critic(_):
        return 0.2

    kw = dict(horizon=2, sigma=0.15, seed=42, stream=(0, 1, 0), evaluation_budget=2 * len(x))
    baseline = reinforce_rollout(
        x, mean, scalar, critic, lower=m.action_lower, upper=m.action_upper, **kw
    )
    real = ScoreTransitions(p, m, SCORE, lambda: False)
    got = reinforce_rollout_batched(x, actor, m, real, critic, **kw)
    for k in vars(baseline):
        compare(getattr(baseline, k), getattr(got, k))
    assert real.counters["rust_score_rk4_batches"] >= 4

    stopped = False

    def cancel_after_rk4(*a, **k):
        nonlocal stopped
        result = SCORE["vi_fn"](*a, **k)
        stopped = True
        return result

    interrupted = ScoreTransitions(p, m, {**SCORE, "vi_fn": cancel_after_rk4}, lambda: stopped)
    with pytest.raises(CancelledError):
        reinforce_rollout_batched(
            x, actor, m, interrupted, critic, cancel_check=lambda: stopped, **kw
        )


def test_last_score_vjp_cancellation_never_commits_actor_weights(monkeypatch):
    p = e_problem()
    m = MeshlessModel.from_problem(p)
    stopped = False

    def stop_on_vjp(*a, **kw):
        nonlocal stopped
        result = SCORE["network_vjp"](*a, **kw)
        stopped = True
        return result

    kernels = {**SCORE, "network_vjp": stop_on_vjp}
    net = AcceleratedActor(
        6, 2, np.random.default_rng(1), (4,), {**kernels, "counters": {}}, lambda: stopped
    )
    initial = net.export()
    transitions = ScoreTransitions(p, m, kernels, lambda: stopped)

    with pytest.raises(CancelledError):
        reinforce_rollout_batched(
            np.array([[0.4, 0.4, 0, 0, 0, 0]]),
            net,
            m,
            transitions,
            lambda _: 0.2,
            horizon=1,
            sigma=0.15,
            seed=42,
            evaluation_budget=1,
            cancel_check=lambda: stopped,
        )
    assert stopped and net.t == 0 and net.export() == initial
    assert net.kernels["counters"]["rust_actor_mlp_vjp_rows"] == 1

    def forbidden_adam(*_a, **_kw):
        pytest.fail("Cancelled actor minibatch must not update Adam or actor weights")

    monkeypatch.setattr(AcceleratedActor, "apply_gradients", forbidden_adam)
    stopped = False
    dto = profile_dto("E")
    dto["actor_loss"]["horizon"] = 1
    p = MeshlessProblem.from_dict(dto)
    snap = train_harmonic_vi(p, critic_only=True)["critic"]
    out = train_harmonic_vi(
        p,
        critic_weights=snap,
        engine="rust_wasm",
        rust_kernels=kernels,
        cancelled=lambda: stopped,
    )
    assert stopped and out["status"] == "cancelled" and out["history"] == []
    actor_rng = np.random.default_rng(np.random.SeedSequence(p.training.seed).spawn(2)[1])
    pristine = Network(
        len(p.states), len(p.actions), actor_rng, True, hidden_layers=p.actor_hidden_layers
    )
    assert out["actor"] == pristine.export() and out["critic"] == snap
