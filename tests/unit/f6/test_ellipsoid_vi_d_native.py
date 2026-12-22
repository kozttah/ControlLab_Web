"""D point pathwise trajectory, LQR terminal and independent scalar/FD oracles."""

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.actor_loss_bptt import pathwise_term
from control_lab.optimization.optimal_control.actor_loss_train import (
    _build_training_rust_contexts,
    train_harmonic_vi,
)
from control_lab.optimization.optimal_control.actor_network import (
    AcceleratedActor,
    trajectory_adjoint_native,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.rust_bridge import terminal_lqr_native
from tests.unit.f6.test_ellipsoid_vi_native import fixture, resolve_meshless_terminal
from tests.unit.f6.test_ellipsoid_vi_rb_native import RB, refit_problem
from tests.unit.f6.test_rust_cov_gpi import compare

D = {
    **RB,
    "ellipsoid_refit_rb": False,
    "ellipsoid_refit_d": True,
    "trajectory_adjoint": trajectory_adjoint_native,
}
KEYS = (
    "rust_d_rollout_rows",
    "rust_d_retained_vjp_rows",
    "rust_d_actor_input_vjp_rows",
    "rust_d_actor_param_vjp_rows",
    "rust_d_terminal_rows",
    "rust_d_trajectory_adjoint_rows",
)


def matrix_problem(cost, mode, terms):
    p = refit_problem("quadratic" if cost == "quadratic" else "zero", terms)
    dto = p.to_dict()
    dto["target"]["terminal_value"] = mode
    dto["actor_loss"]["refinement"]["weights"] = {
        k.lower(): {"R": 0.3, "B": 0.7, "C": 1.1, "D": 1.3}[k] for k in terms
    }
    return MeshlessProblem.from_dict(dto)


@pytest.mark.parametrize(
    "cost,mode",
    [("unit", "zero"), ("quadratic", "zero"), ("quadratic", "quadratic"), ("unit", "quadratic")],
)
@pytest.mark.parametrize("terms", ["D", "RBCD"])
def test_rust_max_point_d_matrix(cost, mode, terms, monkeypatch):
    if cost == "unit" and mode == "quadratic":
        # Existing DTO contract rejects before dispatch in either engine.
        for kwargs in ({}, {"engine": "rust_wasm", "rust_kernels": D}):
            with pytest.raises(ValidationError, match="quadrático"):
                train_harmonic_vi(matrix_problem(cost, mode, terms), **kwargs)
        return
    p = matrix_problem(cost, mode, terms)
    frozen = train_harmonic_vi(p, critic_only=True)["critic"]
    updates = []
    original = Network.apply_gradients

    def record(network, gradients):
        old = [a.copy() for a in network.params]
        original(network, gradients)
        if network.actor:
            updates.append(
                ([g.copy() for g in gradients], old, [a.copy() for a in network.params], network.t)
            )

    monkeypatch.setattr(Network, "apply_gradients", record)
    pure = train_harmonic_vi(p, critic_weights=frozen)
    cpu_updates, updates = updates, []
    native = train_harmonic_vi(p, critic_weights=frozen, engine="rust_wasm", rust_kernels=D)
    omit = {"engine_report", "target_lqr"}
    compare(
        {k: v for k, v in pure.items() if k not in omit},
        {k: v for k, v in native.items() if k not in omit},
    )
    assert native["critic"] == frozen
    assert len(updates) == len(cpu_updates) > 0
    for (g, old, new, t), (g0, old0, new0, t0) in zip(updates, cpu_updates, strict=True):
        assert t == t0
        for a, b in zip(g + old + new, g0 + old0 + new0, strict=True):
            np.testing.assert_allclose(a, b, atol=1e-9, rtol=1e-7)
    for key, row in native["history"][0]["terms"].items():
        assert row["weighted"] == pytest.approx(
            {"R": 0.3, "B": 0.7, "C": 1.1, "D": 1.3}[key] * row["value"]
        )
    stages = native["engine_report"]["stages"]
    actor = stages["actor_refine"]
    for key in KEYS:
        assert actor[key] > 0 and key not in stages["teacher_refit"]
    assert bool(actor.get("rust_c_objective_saved_rk4_rows")) == ("C" in terms)


def setup(mode):
    p, ref = fixture(mode)
    dto = p.to_dict()
    dto["actions"] = [
        {"name": "u0", "lower": -1.4, "upper": 0.7},
        {"name": "u1", "lower": -0.6, "upper": 1.1},
    ]
    p = MeshlessProblem.from_dict(dto)
    plain = resolve_meshless_terminal(p, controller=ref)
    report = {}
    hybrid = resolve_meshless_terminal(
        p, controller=ref, terminal_kernel=terminal_lqr_native, rust_report=report
    )
    pm, hm = MeshlessModel.from_problem(plain), MeshlessModel.from_problem(hybrid)
    ctx = _build_training_rust_contexts(hybrid, "rust_wasm", D)[2]
    critic = Network(6, 1, np.random.default_rng(8), hidden_layers=(4,))
    scalar = adjoint_problem_score(plain, pm, critic)
    batch = adjoint_problem_score(hybrid, hm, critic, batched=True, rust_context=ctx)
    actor = Network(6, 2, np.random.default_rng(9), True, hidden_layers=(4,))
    native = AcceleratedActor(6, 2, np.random.default_rng(9), (4,), ctx, lambda: False)
    for a, b in zip(actor.params, native.params, strict=True):
        a[:] = b[:] = 0.15
    actor.params[-1][:] = native.params[-1][:] = [-1.4, -0.25]
    return plain, hybrid, pm, hm, critic, scalar, batch, actor, native, ctx


@pytest.mark.parametrize("mode", ["zero", "quadratic"])
def test_rust_max_point_d_analytic_trajectory_and_fd(mode, monkeypatch):
    plain, hybrid, pm, hm, critic, scalar, batch, actor, native, ctx = setup(mode)
    origins = np.array(
        [
            [0.22, 0.06, 0, 0, 0, 0],
            [0.46, 0.06, 0, 0, 0, 0],
            [0.8, 0.4, 0, 0, 0, 0],
            [0.05, 0, 0, 0, 0, 0],
            [-0.8, 0.0, 0, 0, 0, 0],
        ]
    )
    horizon = 4

    def direct():
        returns, traces = [], []
        for start in origins:
            x, s, events = start.copy(), 0.0, []
            for _ in range(horizon):
                if pm.contains_target(x):
                    break
                u = pm.denormalize_action(actor.forward(pm.normalize_state(x)[None])[0][0])
                step = pm.transition(x, u)
                events.append((step.status, step.terminal))
                if step.status != "ok":
                    break
                s += step.cost
                x = step.x_next
            if events and events[-1][0] != "ok":
                w, s = 1.0, 0.0
            elif pm.contains_target(x):
                w = plain.terminal_value(x)
            else:
                w = critic.input_gradient(pm.normalize_state(x))[0]
            returns.append(1 - (1 - w) / (1 + s * (1 - w)))
            traces.append(events)
        return np.mean(returns), traces

    observed = []
    rollout = batch.batch.rollout

    def traced(*args):
        endpoint, valid, path = rollout(*args)
        observed.extend(path.copy())
        return endpoint, valid, path

    monkeypatch.setattr(batch.batch, "rollout", traced)
    expected = pathwise_term(plain, pm, actor, critic, scalar, origins, horizon)
    got = pathwise_term(hybrid, hm, native, critic, batch, origins, horizon)
    val, traces = direct()
    assert expected.value == pytest.approx(val)
    assert not traces[3]
    assert traces[0][-1] == ("ok", True) and len(traces[1]) > 1 and traces[1][-1] == ("ok", True)
    assert len(traces[2]) == horizon and not traces[2][-1][1]
    assert traces[4][0][0] == "ok" and traces[4][-1][0] != "ok"
    assert got.invalid == expected.invalid == 1
    # Compare the actual depth-batched path with scalar physical holds.
    positions = origins.copy()
    for ids, states, commands, costs, endpoints, hits, _signature in observed:
        np.testing.assert_allclose(states, positions[ids], atol=1e-12)
        for i, state, command, cost, endpoint, hit in zip(
            ids, states, commands, costs, endpoints, hits, strict=True
        ):
            u = pm.denormalize_action(actor.forward(pm.normalize_state(positions[i])[None])[0][0])
            np.testing.assert_allclose(command, u, atol=1e-12)
            step = pm.transition(positions[i], u)
            if step.status == "ok":
                assert bool(hit) == step.terminal
                np.testing.assert_allclose(endpoint, step.x_next, atol=1e-12)
                assert cost == pytest.approx(step.cost)
                positions[i] = step.x_next
            else:
                assert cost == 0 and not hit
    np.testing.assert_allclose(got.value, val, atol=1e-11)
    for p, g, a in zip(actor.params, expected.gradients, got.gradients, strict=True):
        np.testing.assert_allclose(g, a, atol=1e-9, rtol=1e-7)
        for i in np.ndindex(p.shape):
            old = p[i]
            p[i] = old + 1e-6
            vp, tp = direct()
            p[i] = old - 1e-6
            vm, tm = direct()
            p[i] = old
            assert tp == traces == tm
            assert g[i] == pytest.approx((vp - vm) / 2e-6, abs=1e-7)
    assert any(np.any(g) for g in got.gradients)
    for old, g in zip(actor.params, got.gradients, strict=True):
        assert np.isfinite(old).all() and np.isfinite(g).all()
    before = [a.copy() for a in actor.params]
    native.apply_gradients([1.3 * g for g in got.gradients])
    for a, b, g in zip(native.params, before, expected.gradients, strict=True):
        np.testing.assert_allclose(a, b - 0.001 * (1.3 * g) / (abs(1.3 * g) + 1e-8), atol=1e-10)
    assert native.t == 1
    assert all(ctx["counters"].get(k, 0) > 0 for k in KEYS)


def test_rust_max_point_d_all_terminal_no_false_adjoint():
    plain, hybrid, pm, hm, critic, scalar, batch, actor, native, ctx = setup("quadratic")
    origins = np.zeros((2, 6))
    term = pathwise_term(hybrid, hm, native, critic, batch, origins, 4)
    assert term.value == 0 and all(not np.any(g) for g in term.gradients)
    assert not any(ctx["counters"].get(k, 0) for k in KEYS[:-2])


def test_rust_max_point_d_endpoint_mismatch_replays_block():
    plain, hybrid, pm, hm, critic, scalar, batch, actor, native, ctx = setup("zero")
    origin = np.array([[0.22, 0.06, 0, 0, 0, 0]])
    expected = pathwise_term(plain, pm, actor, critic, scalar, origin, 4)
    real = ctx["vjp_fn"]

    def wrong(*args, **kwargs):
        y, g, dx, du, ok = real(*args, **kwargs)
        return np.nextafter(y, np.inf), g, dx, du, ok

    ctx["vjp_fn"] = wrong
    got = pathwise_term(hybrid, hm, native, critic, batch, origin, 4)
    assert got.value == pytest.approx(expected.value)
    for a, b in zip(got.gradients, expected.gradients, strict=True):
        np.testing.assert_allclose(a, b, atol=1e-10)
    assert ctx["counters"]["python_d_fallback_origins"] == 1
    assert not any(ctx["counters"].get(k, 0) for k in KEYS)


def test_rust_max_point_d_cancel_during_adjoint_before_adam(monkeypatch):
    p = matrix_problem("quadratic", "quadratic", "D")
    frozen = train_harmonic_vi(p, critic_only=True)["critic"]
    stopped = False
    calls = []
    real = D["network_vjp"]

    def cancel(*args, **kw):
        nonlocal stopped
        result = real(*args, **kw)
        stopped = True
        return result

    def forbidden(*args):
        calls.append(args)
        pytest.fail("Adam after D cancellation")

    monkeypatch.setattr(AcceleratedActor, "apply_gradients", forbidden)
    result = train_harmonic_vi(
        p,
        critic_weights=frozen,
        engine="rust_wasm",
        rust_kernels={**D, "network_vjp": cancel},
        cancelled=lambda: stopped,
    )
    assert stopped and result["status"] == "cancelled" and not calls
    assert result["critic"] == frozen and not result["history"]
    assert not any(result["engine_report"]["stages"]["actor_refine"].get(key, 0) for key in KEYS)


def test_rust_max_point_d_grazing_replays_scalar_active_branch():
    plain, hybrid, pm, hm, critic, scalar, batch, actor, native, ctx = setup("quadratic")
    target_action = np.array([-0.5, 0.0])
    y = pm.normalize_action(target_action)
    for a, b in zip(actor.params, native.params, strict=True):
        a[:] = b[:] = 0
    actor.params[-1][:] = native.params[-1][:] = np.arctanh(y)
    ref = plain.terminal_controller
    radius = np.sqrt(
        ref.rho / ref.P[list(ref.trim.active).index(0), list(ref.trim.active).index(0)]
    )
    origin = np.array([[radius + 0.5 * pm.dt, 0, 0, 0, 0, 0]])
    expected = pathwise_term(plain, pm, actor, critic, scalar, origin, 1)
    got = pathwise_term(hybrid, hm, native, critic, batch, origin, 1)
    assert got.value == pytest.approx(expected.value)
    for a, b in zip(got.gradients, expected.gradients, strict=True):
        np.testing.assert_allclose(a, b, atol=1e-10)
    assert ctx["counters"]["python_d_fallback_origins"] == 1
    assert not any(ctx["counters"].get(key, 0) for key in KEYS)


@pytest.mark.parametrize("mutation", ["third_output", "third_hidden", "third_fallback"])
def test_rust_max_point_d_parameter_sweep_replay_mismatch(mutation):
    plain, hybrid, pm, hm, critic, scalar, batch, actor, native, ctx = setup("quadratic")
    origin = np.array([[0.22, 0.06, 0, 0, 0, 0]])
    expected = pathwise_term(plain, pm, actor, critic, scalar, origin, 1)
    calls = 0
    real = ctx["network_forward"]

    def wrong(*args):
        nonlocal calls
        calls += 1
        saved, raw = real(*args)
        if calls == 3:
            if mutation == "third_output":
                saved[:, -2:] = 0.5
            elif mutation == "third_hidden":
                saved[:, 6:10] += 0.1  # same command, different hidden tape
            else:
                raise ValidationError("simulated forward fallback")
        return saved, raw

    ctx["network_forward"] = wrong
    got = pathwise_term(hybrid, hm, native, critic, batch, origin, 1)
    assert calls == 3
    assert got.value == pytest.approx(expected.value)
    for a, b in zip(got.gradients, expected.gradients, strict=True):
        np.testing.assert_allclose(a, b, atol=1e-10, rtol=1e-8)
    assert ctx["counters"]["python_d_fallback_origins"] == 1
    assert not any(ctx["counters"].get(k, 0) for k in KEYS)
    assert native.t == 0


@pytest.mark.parametrize("mode", ["zero", "quadratic"])
def test_rust_max_point_d_without_fused_trajectory_adjoint(mode):
    plain, hybrid, pm, hm, critic, scalar, batch, actor, native, ctx = setup(mode)
    ctx["trajectory_adjoint"] = None
    origins = np.array(
        [
            [0.22, 0.06, 0, 0, 0, 0],
            [0.46, 0.06, 0, 0, 0, 0],
            [0.8, 0.4, 0, 0, 0, 0],
            [0.05, 0, 0, 0, 0, 0],
            [-0.8, 0, 0, 0, 0, 0],
        ]
    )
    expected = pathwise_term(plain, pm, actor, critic, scalar, origins, 4)
    got = pathwise_term(hybrid, hm, native, critic, batch, origins, 4)
    assert got.invalid == expected.invalid == 1 and got.value == pytest.approx(expected.value)
    for a, b in zip(got.gradients, expected.gradients, strict=True):
        np.testing.assert_allclose(a, b, atol=1e-10)
    assert all(ctx["counters"].get(k, 0) > 0 for k in KEYS[:-1])
    assert not ctx["counters"].get("rust_d_trajectory_adjoint_rows")
