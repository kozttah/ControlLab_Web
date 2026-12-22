"""Point E score estimator: scalar independent fixed-latent oracle and native holds."""

import math

import numpy as np
import pytest

from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.actor_network import AcceleratedActor
from control_lab.optimization.optimal_control.harmonic_score_batch import (
    EllipsoidScoreTransitions,
    reinforce_point_rollout,
)
from tests.unit.f6.test_ellipsoid_vi_d_native import D, matrix_problem, setup
from tests.unit.f6.test_rust_cov_gpi import compare

E = {**D, "ellipsoid_refit_d": False, "ellipsoid_refit_e": True}
KEYS = ("rust_e_score_rk4_rows", "rust_e_actor_raw_vjp_rows", "rust_e_terminal_rows")


@pytest.mark.parametrize(
    "cost,mode",
    [("unit", "zero"), ("quadratic", "zero"), ("quadratic", "quadratic"), ("unit", "quadratic")],
)
@pytest.mark.parametrize("terms", ["E", "RBCDE"])
def test_rust_max_point_e_matrix(cost, mode, terms, monkeypatch):
    # Matrix helper in the accepted D suite only has RBCD weights.
    from control_lab.core.meshless import MeshlessProblem

    def problem(cost, mode):
        p = matrix_problem(cost, "zero", "D")
        dto = p.to_dict()
        dto["target"]["terminal_value"] = mode
        dto["actor_loss"]["refinement"]["weights"] = {
            k.lower(): {"R": 0.3, "B": 0.7, "C": 1.1, "D": 1.3, "E": 0.4}[k] for k in terms
        }
        return MeshlessProblem.from_dict(dto)

    if cost == "unit" and mode == "quadratic":
        for options in ({}, {"engine": "rust_wasm", "rust_kernels": E}):
            with pytest.raises(ValidationError, match="quadrático"):
                train_harmonic_vi(problem(cost, mode), **options)
        return
    p = problem(cost, mode)
    frozen = train_harmonic_vi(p, critic_only=True)["critic"]
    updates = []
    from control_lab.optimization.optimal_control.meshless_gpi import Network

    original = Network.apply_gradients

    def record(network, gradients):
        old = [a.copy() for a in network.params]
        original(network, gradients)
        if network.actor:
            updates.append(
                (
                    [g.copy() for g in gradients],
                    old,
                    [a.copy() for a in network.params],
                    [a.copy() for a in network.m + network.v],
                    network.t,
                )
            )

    monkeypatch.setattr(Network, "apply_gradients", record)
    expected = train_harmonic_vi(p, critic_weights=frozen)
    cpu_updates, updates = updates, []
    got = train_harmonic_vi(p, critic_weights=frozen, engine="rust_wasm", rust_kernels=E)
    omit = {"engine_report", "target_lqr"}
    compare(
        {k: v for k, v in expected.items() if k not in omit},
        {k: v for k, v in got.items() if k not in omit},
    )
    assert got["critic"] == frozen
    assert len(updates) == len(cpu_updates) > 0
    for (g, old, new, mom, t), (g0, old0, new0, mom0, t0) in zip(updates, cpu_updates, strict=True):
        assert t == t0
        for a, b in zip(g + old + new + mom, g0 + old0 + new0 + mom0, strict=True):
            np.testing.assert_allclose(a, b, atol=1e-9, rtol=1e-7)
    stages = got["engine_report"]["stages"]
    counts = stages["actor_refine"]
    assert all(counts[k] > 0 and k not in stages["teacher_refit"] for k in KEYS)
    assert (
        counts["rust_e_score_rk4_rows"]
        <= counts["rust_score_admitted_rk4_rows"]
        <= counts["rust_score_rk4_rows"]
        <= counts["rust_domain_rk4_rows"]
    )
    assert (
        counts["rust_e_actor_raw_vjp_rows"]
        <= counts["rust_actor_mlp_raw_param_vjp_rows"]
        <= counts["rust_actor_mlp_vjp_rows"]
    )
    assert counts["rust_e_terminal_rows"] <= counts["rust_terminal_rows"]
    assert bool(counts.get("rust_c_objective_saved_rk4_rows")) == ("C" in terms)
    assert bool(counts.get("rust_d_retained_vjp_rows")) == ("D" in terms)
    for key, row in got["history"][0]["terms"].items():
        assert row["weighted"] == pytest.approx(
            {"R": 0.3, "B": 0.7, "C": 1.1, "D": 1.3, "E": 0.4}[key] * row["value"]
        )


def tape_fixture(mode, count=137):
    plain, hybrid, pm, hm, critic, scalar, batch, actor, native, ctx = setup(mode)
    adapter = EllipsoidScoreTransitions(hybrid, hm, E, lambda: False, counters=ctx["counters"])
    base = np.array(
        [
            [0.22, 0.06, 0, 0, 0, 0],
            [0.46, 0.06, 0, 0, 0, 0],
            [0.8, 0.4, 0, 0, 0, 0],
            [0.05, 0, 0, 0, 0, 0],
            [-0.93, 0, 0, 0, 0, 0],
        ]
    )
    origins = np.asarray([base[i % 5] for i in range(count)])
    opts = dict(
        horizon=4,
        sigma=0.27,
        seed=172,
        stream=(7, 8, 9),
        evaluation_budget=count * 4,
        is_terminal=hm.contains_target,
        terminal_value=hybrid.terminal_value,
        cancel_check=lambda: False,
    )
    return plain, pm, hm, critic, actor, native, adapter, origins, opts


def scalar_tape(plain, pm, critic, actor, origins, opts):
    # Independent manual scalar estimator. Freeze latent sample z, state,
    # return, baseline in tape for fixed-sample log-density FD.
    h, sigma, seed, stream = (opts[k] for k in ("horizon", "sigma", "seed", "stream"))
    children = np.random.SeedSequence(seed, spawn_key=(0x4553434F, *stream)).spawn(len(origins))
    lo, hi = pm.action_lower, pm.action_upper
    mid, half = hi / 2 + lo / 2, hi / 2 - lo / 2
    tape, returns = [], []
    contacts = violations = truncations = 0

    def H(s, w):
        return 1 - (1 - w) / (1 + s * (1 - w))

    def value(x):
        return critic.input_gradient(pm.normalize_state(x))[0]

    for x, child in zip(origins, children, strict=True):
        rng = np.random.default_rng(child)
        x = x.copy()
        prefix = 0.0
        records = []
        if pm.contains_target(x):
            contacts += 1
            returns.append(plain.terminal_value(x))
            continue
        for _ in range(h):
            mean = actor.forward(pm.normalize_state(x)[None])[2][0]
            z = mean + sigma * rng.standard_normal(lo.shape)
            u = np.clip(mid + half * np.tanh(z), lo, hi)
            t = pm.transition(x, u)
            base = H(prefix, value(x))
            records.append((x.copy(), z.copy(), u.copy(), t, base, prefix))
            if t.status != "ok":
                final = 1.0
                violations += 1
                break
            prefix += t.cost
            x = t.x_next
            if t.terminal:
                final = H(prefix, plain.terminal_value(x))
                contacts += 1
                break
        else:
            final = H(prefix, value(x))
            truncations += 1
        returns.append(final)
        tape.append((records, final))
    return tape, np.asarray(returns), (contacts, violations, truncations)


def fixed_objective(tape, actor, pm, sigma, count):
    total = 0.0
    for rows, ret in tape:
        for x, z, _, _, base, _ in rows:
            mean = actor.forward(pm.normalize_state(x)[None])[2][0]
            noise = (z - mean) / sigma
            logp = -float(noise @ noise) / 2 - len(mean) * (
                math.log(sigma) + math.log(2 * math.pi) / 2
            )
            total += (ret - base) * logp
    return total / count


@pytest.mark.parametrize("mode", ["zero", "quadratic"])
def test_rust_max_point_e_scalar_tape_rng_fd_adam(mode, monkeypatch):
    plain, pm, hm, critic, actor, native, adapter, origins, opts = tape_fixture(mode)
    tape, returns, counts = scalar_tape(plain, pm, critic, actor, origins, opts)
    assert all(c > 0 for c in counts)
    compare_calls = sum(len(rows) for rows, _ in tape)

    def value(x):
        return critic.input_gradient(hm.normalize_state(x))[0]

    observed = []
    real = adapter.transitions

    def trace(x, u):
        rows = real(x, u)
        observed.extend(zip(x.copy(), u.copy(), rows, strict=True))
        return rows

    monkeypatch.setattr(adapter, "transitions", trace)
    raw_trace = []
    real_vjp = native.kernels["network_vjp"]

    def vjp(widths, params, data, delta, flags):
        assert flags == 3
        raw_trace.extend(zip(data[:, :6].copy(), delta.copy(), strict=True))
        return real_vjp(widths, params, data, delta, flags)

    monkeypatch.setitem(native.kernels, "network_vjp", vjp)
    got = reinforce_point_rollout(origins, native, hm, adapter, value, **opts)
    assert got.transition_calls == compare_calls
    assert (got.contacts, got.violations, got.truncations) == counts
    np.testing.assert_allclose(got.returns, returns, atol=1e-12)
    assert got.surrogate == pytest.approx(
        fixed_objective(tape, actor, pm, opts["sigma"], len(origins)), abs=1e-12
    )
    # Native holds are in block/depth order; independently sort by depth within
    # each original block, excluding already-absorbed origins.
    expected = []
    ordered = []
    offset = 0
    for x in origins:
        if pm.contains_target(x):
            ordered.append([])
        else:
            ordered.append(tape[offset][0])
            offset += 1
    for start in range(0, len(origins), 128):
        for depth in range(opts["horizon"]):
            expected.extend(
                rows[depth] for rows in ordered[start : start + 128] if depth < len(rows)
            )
    assert len(observed) == len(expected) == len(raw_trace)
    # Source identity / exact raw score coefficients in the same depth order.
    ordered_with_returns = []
    offset = 0
    for x in origins:
        if pm.contains_target(x):
            ordered_with_returns.append(([], 0.0))
        else:
            ordered_with_returns.append(tape[offset])
            offset += 1
    coefficient_rows = []
    for start in range(0, len(origins), 128):
        for depth in range(opts["horizon"]):
            for rows, ret in ordered_with_returns[start : start + 128]:
                if depth >= len(rows):
                    continue
                x, z, _, _, base, _ = rows[depth]
                mean = actor.forward(pm.normalize_state(x)[None])[2][0]
                coefficient_rows.append(
                    (pm.normalize_state(x), (ret - base) * (z - mean) / opts["sigma"] ** 2)
                )
    for (xn, dn), (xp, dp) in zip(raw_trace, coefficient_rows, strict=True):
        np.testing.assert_allclose(xn, xp, atol=1e-12)
        np.testing.assert_allclose(dn, dp, atol=1e-12)
    for (x, u, tr), (x0, z, u0, t, base, prefix) in zip(observed, expected, strict=True):
        np.testing.assert_allclose(x, x0, atol=1e-12)
        np.testing.assert_allclose(u, u0, atol=1e-12)
        assert (tr.status, tr.terminal) == (t.status, t.terminal)
        np.testing.assert_allclose(tr.x_next, t.x_next, atol=1e-12)
        assert tr.cost == pytest.approx(t.cost) if t.cost is not None else tr.cost is None
    # Change block width without changing origin RNG sequence or thinning.
    monkeypatch.setattr(
        "control_lab.optimization.optimal_control.harmonic_score_batch.GPI_BATCH_ROWS", 7
    )
    small = reinforce_point_rollout(origins, native, hm, adapter, value, **opts)
    np.testing.assert_allclose(small.returns, got.returns, atol=1e-12)
    assert small.surrogate == pytest.approx(got.surrogate, abs=1e-12)
    for theta, g, gsmall in zip(actor.params, got.gradients, small.gradients, strict=True):
        np.testing.assert_allclose(g, gsmall, atol=1e-10)
        for idx in np.ndindex(theta.shape):
            old = theta[idx]
            theta[idx] = old + 1e-6
            plus = fixed_objective(tape, actor, pm, opts["sigma"], len(origins))
            theta[idx] = old - 1e-6
            minus = fixed_objective(tape, actor, pm, opts["sigma"], len(origins))
            theta[idx] = old
            assert g[idx] == pytest.approx((plus - minus) / 2e-6, abs=1e-7)
    before = [p.copy() for p in native.params]
    native.apply_gradients([0.4 * g for g in got.gradients])
    for p, p0, g in zip(native.params, before, got.gradients, strict=True):
        np.testing.assert_allclose(p, p0 - 0.001 * 0.4 * g / (abs(0.4 * g) + 1e-8), atol=1e-10)
    assert native.t == 1 and all(adapter.counters[k] > 0 for k in KEYS)


@pytest.mark.parametrize(
    "mutation", ["second_raw", "second_hidden", "forward_fallback", "raw_vjp_fallback"]
)
def test_rust_max_point_e_replay_same_stream(mutation):
    plain, pm, hm, critic, actor, native, adapter, origins, opts = tape_fixture("quadratic", 1)
    opts["horizon"] = 1
    tape, returns, _ = scalar_tape(plain, pm, critic, actor, origins, opts)
    calls = 0
    real = native.kernels["network_forward"]

    def wrong(*args):
        nonlocal calls
        calls += 1
        saved, raw = real(*args)
        if calls == 2:
            if mutation == "second_raw":
                raw[:] += 0.2
            if mutation == "second_hidden":
                saved[:, 6:10] += 0.1
            if mutation == "forward_fallback":
                raise ValidationError("forward fallback")
        return saved, raw

    native.kernels["network_forward"] = wrong
    if mutation == "raw_vjp_fallback":

        def fail(*args):
            raise ValidationError("raw fallback")

        native.kernels["network_vjp"] = fail

    def value(x):
        return critic.input_gradient(hm.normalize_state(x))[0]

    got = reinforce_point_rollout(origins, native, hm, adapter, value, **opts)
    np.testing.assert_allclose(got.returns, returns, atol=1e-12)
    assert got.surrogate == pytest.approx(
        fixed_objective(tape, actor, pm, opts["sigma"], len(origins))
    )
    for theta, g in zip(actor.params, got.gradients, strict=True):
        for idx in np.ndindex(theta.shape):
            old = theta[idx]
            theta[idx] = old + 1e-6
            plus = fixed_objective(tape, actor, pm, opts["sigma"], len(origins))
            theta[idx] = old - 1e-6
            minus = fixed_objective(tape, actor, pm, opts["sigma"], len(origins))
            theta[idx] = old
            assert g[idx] == pytest.approx((plus - minus) / 2e-6, abs=1e-7)
    assert adapter.counters["python_e_fallback_origins"] == len(origins)
    assert not any(adapter.counters.get(k, 0) for k in KEYS)
    assert native.t == 0


def test_rust_max_point_e_invalid_prefix_has_score_absorbed_has_none():
    plain, pm, hm, critic, actor, native, adapter, _, opts = tape_fixture("quadratic", 1)
    origin = np.array([[-0.8, 0, 0, 0, 0, 0]])
    tape, returns, counts = scalar_tape(plain, pm, critic, actor, origin, opts)
    assert counts[1] == 1 and len(tape[0][0]) > 1 and returns[0] == 1.0
    assert tape[0][0][0][3].status == "ok" and tape[0][0][-1][3].status != "ok"

    def value(x):
        return critic.input_gradient(hm.normalize_state(x))[0]

    got = reinforce_point_rollout(origin, native, hm, adapter, value, **opts)
    assert got.violations == 1 and got.returns[0] == 1.0
    assert any(np.any(g) for g in got.gradients)
    assert got.surrogate == pytest.approx(fixed_objective(tape, actor, pm, opts["sigma"], 1))
    before = dict(adapter.counters)
    got = reinforce_point_rollout(np.zeros((1, 6)), native, hm, adapter, value, **opts)
    assert got.contacts == 1 and got.transition_calls == 0 and got.surrogate == 0.0
    assert got.returns[0] == 0.0 and all(not np.any(g) for g in got.gradients)
    assert all(adapter.counters.get(k, 0) == before.get(k, 0) for k in KEYS[:2])


def test_rust_max_point_e_cancel_before_adam(monkeypatch):
    from control_lab.core.meshless import MeshlessProblem

    dto = matrix_problem("quadratic", "quadratic", "D").to_dict()
    dto["actor_loss"]["refinement"]["weights"] = {"e": 0.4}
    p = MeshlessProblem.from_dict(dto)
    frozen = train_harmonic_vi(p, critic_only=True)["critic"]
    stopped = False
    real = E["network_vjp"]

    def cancel(*args):
        nonlocal stopped
        result = real(*args)
        stopped = True
        return result

    def forbidden(*args):
        pytest.fail("Adam after E cancellation")

    monkeypatch.setattr(AcceleratedActor, "apply_gradients", forbidden)
    got = train_harmonic_vi(
        p,
        critic_weights=frozen,
        engine="rust_wasm",
        rust_kernels={**E, "network_vjp": cancel},
        cancelled=lambda: stopped,
    )
    assert stopped and got["status"] == "cancelled" and not got["history"]
    assert got["critic"] == frozen
    assert not any(got["engine_report"]["stages"]["actor_refine"].get(k, 0) for k in KEYS)


def test_rust_max_point_e_late_block_replays_original_stream(monkeypatch):
    plain, pm, hm, critic, actor, native, adapter, origins, opts = tape_fixture("quadratic", 12)
    tape, returns, _ = scalar_tape(plain, pm, critic, actor, origins, opts)
    monkeypatch.setattr(
        "control_lab.optimization.optimal_control.harmonic_score_batch.GPI_BATCH_ROWS", 7
    )
    calls = 0
    real = native.kernels["network_vjp"]

    def fail_late(*args):
        nonlocal calls
        calls += 1
        if calls == 5:
            raise ValidationError("failure after completed first block")
        return real(*args)

    native.kernels["network_vjp"] = fail_late

    def value(x):
        return critic.input_gradient(hm.normalize_state(x))[0]

    # Prior per-term work belongs to C and D and cannot be reverted by E.
    prior = {"rust_c_objective_saved_rk4_rows": 17, "rust_d_retained_vjp_rows": 23}
    adapter.counters.update(prior)
    got = reinforce_point_rollout(origins, native, hm, adapter, value, **opts)
    assert calls == 5
    np.testing.assert_allclose(got.returns, returns, atol=1e-12)
    assert got.surrogate == pytest.approx(
        fixed_objective(tape, actor, pm, opts["sigma"], len(origins))
    )
    for theta, g in zip(actor.params, got.gradients, strict=True):
        for idx in np.ndindex(theta.shape):
            old = theta[idx]
            theta[idx] = old + 1e-6
            plus = fixed_objective(tape, actor, pm, opts["sigma"], len(origins))
            theta[idx] = old - 1e-6
            minus = fixed_objective(tape, actor, pm, opts["sigma"], len(origins))
            theta[idx] = old
            assert g[idx] == pytest.approx((plus - minus) / 2e-6, abs=1e-7)
    assert adapter.counters["python_e_fallback_origins"] == len(origins)
    assert not any(adapter.counters.get(k, 0) for k in KEYS)
    assert {k: adapter.counters[k] for k in prior} == prior


def test_rust_max_point_e_grazing_native_attempt_not_admitted():
    plain, pm, hm, critic, actor, native, adapter, _, opts = tape_fixture("quadratic", 1)
    ref = plain.terminal_controller
    index = list(ref.trim.active).index(0)
    radius = np.sqrt(ref.rho / ref.P[index, index])
    x = np.array([[radius + 0.5 * pm.dt, 0, 0, 0, 0, 0]])
    u = np.array([[-0.5, 0.0]])
    expected = pm.transition(x[0], u[0])
    got = adapter.transitions(x, u)[0]
    assert (got.status, got.terminal) == (expected.status, expected.terminal)
    np.testing.assert_allclose(got.x_next, expected.x_next, atol=1e-12)
    assert got.cost == pytest.approx(expected.cost)
    assert adapter.counters["rust_domain_rk4_rows"] == adapter.counters["rust_score_rk4_rows"] == 1
    assert adapter.counters["python_score_rk4_classification_rows"] == 1
    assert not adapter.counters.get("rust_score_admitted_rk4_rows")
