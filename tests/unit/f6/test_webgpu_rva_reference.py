"""RVA01 local independent actor R oracle checks; no GPU/quality evidence."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control import actor_loss_train
from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.webgpu_rva_reference import (
    ACTOR_SHAPES,
    ACTIVE_ROWS,
    EPOCHS,
    CRITIC_SHAPES,
    CRITIC_CHECKPOINTS,
    actor_r_adam,
    actor_r_batch,
    actor_r_snapshot_oracles,
    actor_reference_inputs,
    diagnostic_problem,
    run_actor_r_reference,
)


@pytest.fixture(scope="module")
def historical():
    # The single shared fixture is pinned to the independently accepted
    # historical checkpoint, not a newly observed BLAS-dependent hash.
    # F1's test-only loader validates its binary hashes and identities.
    path = Path(__file__).resolve().parents[1] / "f1" / "rva_historical_fixture.py"
    spec = importlib.util.spec_from_file_location("rva_hist_q01", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.historical()


def _critic_tensors(data):
    flat = np.frombuffer(data, dtype="<f8")
    assert flat.size == 323 and np.isfinite(flat).all()
    params = []
    offset = 0
    for shape in CRITIC_SHAPES:
        count = int(np.prod(shape))
        params.append(flat[offset : offset + count].reshape(shape))
        offset += count
    assert offset == len(flat)
    return tuple(params)


@pytest.fixture(scope="module")
def actual(historical):
    # Actual stock actor refit operates on the exact historical frozen
    # critic. The stock teacher is regenerated in this SAME runtime for
    # both oracles, never substituted by another BLAS's action labels.
    raw, critic_le, _prepared = historical
    problem = MeshlessProblem.from_dict(raw)
    params = _critic_tensors(critic_le)
    assert frozen_critic(params)[1] == (
        "860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6"
    )
    # Preserve the original Q01 fixture identity as an independent input
    # check. No actor setting, dynamics or sample plan changes here.
    spec = importlib.util.spec_from_file_location(
        "rva_q01_base", Path(__file__).with_name("test_webgpu_rvi_quality_reference.py")
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    original, _ = mod.quality_fixture(0, final=False)
    assert original.to_dict() == problem.to_dict()
    critic = dict(
        weights=[a.tolist() for a in params[::2]], biases=[a.tolist() for a in params[1::2]]
    )
    return problem, critic, params


@pytest.fixture(scope="module")
def prepared(actual, historical):
    p, _critic, params = actual
    fresh = actor_reference_inputs(p, params)
    _, _, pinned = historical
    # Keep the teacher generated anew on this runtime. Cross-BLAS tests
    # compare numerical data and exact identity/mask/order, never demand
    # a particular raw64 teacher hash from a different backend.
    assert np.array_equal(fresh["active"], pinned["active"])
    assert np.array_equal(fresh["orders"], pinned["orders"])
    for k in (
        "teacher_evaluations",
        "split_hash",
        "active_hash",
        "orders_hash",
        "initial64_hash",
        "initial32_hash",
        "critic_hash",
        "original_typed_hash",
        "diagnostic_dto_hash",
    ):
        assert fresh["identity"][k] == pinned["identity"][k]
    for dtype in ("raw", "represented"):
        np.testing.assert_array_equal(fresh[dtype]["states"], pinned[dtype]["states"])
        for key in ("params", "moments", "variances"):
            for observed, expected in zip(fresh[dtype][key], pinned[dtype][key], strict=True):
                np.testing.assert_array_equal(observed, expected)
        assert fresh[dtype]["clock"] == pinned[dtype]["clock"] == 0
    for k in ("actions", "scores"):
        np.testing.assert_allclose(fresh["raw"][k], pinned["raw"][k], atol=1e-10, rtol=1e-8)
        np.testing.assert_allclose(
            fresh["represented"][k], pinned["represented"][k], atol=1e-5, rtol=1e-4
        )
    return fresh


def test_detached_identity_and_exact_work(actual, prepared):
    p, _critic, params = actual
    derived = diagnostic_problem(p)
    assert p.actor_loss.pretrain.epochs == 80 and p.actor_loss.refinement.epochs == 100
    assert p.test_battery.action_selection == "enumeration"
    assert derived.actor_loss.pretrain.epochs == EPOCHS
    assert derived.actor_loss.refinement.epochs == 0
    assert derived.test_battery.action_selection == "actor"
    assert derived.actor_loss.pretrain.weights.r == 1
    assert not any(getattr(derived.actor_loss.pretrain.weights, name) for name in "bcde")
    i = prepared["identity"]
    assert i["rows"] == 1534 and i["teacher_evaluations"] == 10782
    assert i["critic_hash"] == frozen_critic(params)[1]
    assert (
        i["original_typed_hash"]
        == "a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e"
    )
    assert not prepared["active"].flags.writeable and not prepared["orders"].flags.writeable
    assert np.all(np.diff(prepared["active"]) > 0)
    assert np.array_equal(
        np.sort(prepared["orders"], axis=1), np.tile(np.arange(ACTIVE_ROWS), (2, 1))
    )
    for key in ("states", "actions", "scores"):
        a, b = (prepared[name][key] for name in ("raw", "represented"))
        assert a.dtype == np.float64 and b.dtype == np.float32
        assert np.array_equal(a.astype(np.float32), b)
        with pytest.raises(ValueError):
            a.flags.writeable = True
    for k in ("params", "moments", "variances"):
        assert all(
            np.array_equal(a.astype(np.float32), b)
            for a, b in zip(prepared["raw"][k], prepared["represented"][k], strict=True)
        )


def test_unfrozen_or_cancelled_refused(actual):
    p, _, params = actual
    with pytest.raises(ValidationError, match="unfrozen"):
        actor_reference_inputs(p, params, epochs=3)
    malformed = list(params)
    malformed[0] = malformed[0].copy()
    malformed[0][0, 0] += 0.01
    with pytest.raises(ValidationError, match="critic checkpoint"):
        actor_reference_inputs(p, malformed)
    with pytest.raises(ValidationError, match="unfrozen"):
        actor_reference_inputs(diagnostic_problem(p), params)
    with pytest.raises(CancelledError):
        actor_reference_inputs(p, params, cancelled=lambda: True)


@pytest.mark.parametrize("n", [1, 62, 64])
def test_independent_vjp_finite_difference_and_stock(n):
    rng = np.random.default_rng(9)
    actor = Network(6, 2, rng, True, hidden_layers=(14, 14))
    x = rng.uniform(-0.7, 0.7, (n, 6))
    u = rng.uniform(-0.7, 0.7, (n, 2))
    # Nonzero margins avoid evaluating central differences across a kink.
    actor.params[1][:] += 0.11
    actor.params[3][:] += 0.19
    result = actor_r_batch(x, u, actor.params)
    y, saved, _ = actor.forward(x)
    stock = actor.parameter_gradients(y, saved, 2 * (y - u) / y.size)
    np.testing.assert_allclose(result["y"], y, atol=2e-15, rtol=2e-14)
    assert result["loss"] == pytest.approx(np.mean((y - u) ** 2), abs=2e-15, rel=2e-14)
    for g, w in zip(result["grads"], stock, strict=True):
        np.testing.assert_allclose(g, w, atol=2e-14, rtol=2e-12)
    # Directional FD over all layers at fixed represented binary64 data.
    directions = [rng.normal(size=a.shape) for a in actor.params]
    expected = sum(float(np.sum(a * b)) for a, b in zip(result["grads"], directions, strict=True))
    h = 1e-7
    vals = []
    for sign in (-1, 1):
        perturbed = [a + sign * h * b for a, b in zip(actor.params, directions, strict=True)]
        vals.append(actor_r_batch(x, u, perturbed)["loss"])
    assert expected == pytest.approx((vals[1] - vals[0]) / (2 * h), abs=2e-7, rel=2e-6)


def test_relu_zero_and_adam_zero_guard_nonzero_old_state():
    p = tuple(np.zeros(shape, dtype="<f4") for shape in ACTOR_SHAPES)
    x = np.zeros((2, 6), dtype="<f4")
    u = np.ones((2, 2), dtype="<f4")
    r = actor_r_batch(x, u, p)
    assert r["loss"] == 1
    # Exact ReLU at zero gives zero hidden gradients even though bias output
    # gradient is nonzero, confirming the independent VJP convention.
    assert all(not np.any(a) for a in r["grads"][:-1])
    np.testing.assert_array_equal(r["grads"][-1], [-1, -1])
    z = tuple(np.zeros_like(a) for a in p)
    m = tuple(np.full_like(a, 0.3) for a in p)
    v = tuple(np.full_like(a, 0.7) for a in p)
    after = actor_r_adam(p, m, v, z, 3)
    assert after[3] == 3
    for got, want in zip(after[:3], (p, m, v), strict=True):
        for a, b in zip(got, want, strict=True):
            assert np.array_equal(a, b) and a is not b
    bad = list(z)
    bad[-1] = np.full_like(z[-1], np.nan)
    with pytest.raises(ValidationError, match="gradient"):
        actor_r_adam(p, m, v, bad, 3)


def test_full_same_snapshot_reference_against_actual_stock(actual, prepared):
    p, critic, _ = actual
    raw, represented, order = prepared["raw"], prepared["represented"], prepared["orders"]
    oracle = run_actor_r_reference(raw, order)
    f32 = run_actor_r_reference(represented, order)
    assert oracle["clock"] == f32["clock"] == 48
    assert len(oracle["packets"]) == len(f32["packets"]) == 48
    assert [a["count"] for a in oracle["packets"]] == ([64] * 23 + [62]) * 2
    assert [a["clock"] for a in oracle["packets"]] == list(range(1, 49))
    clocks, network = [], None
    original = Network.apply_gradients

    def observe(net, grad):
        nonlocal network
        assert net.actor
        network = net
        epoch, batch = divmod(len(clocks), 24)
        ids = order[epoch, batch * 64 : (batch + 1) * 64]
        want = actor_r_batch(raw["states"][ids], raw["actions"][ids], net.params)
        for got, expected in zip(grad, want["grads"], strict=True):
            np.testing.assert_allclose(got, expected, atol=2e-14, rtol=2e-11)
        pp, mm, vv, tick = actor_r_adam(net.params, net.m, net.v, want["grads"], net.t)
        original(net, grad)
        assert net.t == tick
        for groups in zip((net.params, net.m, net.v), (pp, mm, vv), strict=True):
            for got, expected in zip(*groups, strict=True):
                np.testing.assert_allclose(got, expected, atol=5e-13, rtol=1e-9)
        clocks.append(net.t)

    # Actual production train_harmonic_vi (refit; no critic retraining).
    # Diagnostic selector is actor; neither enumeration nor diagnostic
    # outcomes are scored as RVA02 quality acceptance.
    with patch.object(Network, "apply_gradients", observe):
        result = actor_loss_train.train_harmonic_vi(
            diagnostic_problem(p), critic_weights=critic, engine="python"
        )
    assert result["status"] == "completed"
    assert network is not None and clocks == list(range(1, 49))
    assert result["vi_history"][0]["critic_hash"] == prepared["identity"]["critic_hash"]
    assert len(result["history"]) == 2
    for original_arrays, independent in zip(
        (network.params, network.m, network.v),
        (oracle["params"], oracle["moments"], oracle["variances"]),
        strict=True,
    ):
        for got, want in zip(original_arrays, independent, strict=True):
            np.testing.assert_allclose(got, want, atol=5e-13, rtol=1e-9)
    for row, expected in zip(result["history"], oracle["history"], strict=True):
        for field in ("value", "weighted", "gradient_norm"):
            assert row["terms"]["R"][field] == pytest.approx(expected[field], abs=1e-12, rel=1e-10)
        assert row["terms"]["R"]["invalid"] == 0
    # Analytic ordered FP32 trajectory: comparison is qualitative numerical
    # agreement only, not bitwise or formal GPU quality acceptance.
    for got, want in zip(f32["params"], oracle["params"], strict=True):
        np.testing.assert_allclose(got, want, atol=5e-5, rtol=1e-3)
    bad = order.copy()
    bad[0, 0], bad[0, 1] = bad[0, 1], bad[0, 0]
    with pytest.raises(ValidationError, match="order"):
        run_actor_r_reference(raw, bad)
    with pytest.raises(CancelledError):
        run_actor_r_reference(raw, order, cancelled=lambda: True)


def test_same_snapshot_comparators(prepared):
    p, m, v = (prepared["represented"][k] for k in ("params", "moments", "variances"))
    # Use a genuine actual batch from the same order, not independent labels.
    i = prepared["orders"][0, :64]
    x, u = (prepared["raw"][k][i] for k in ("states", "actions"))
    obs = actor_r_snapshot_oracles(x, u, p, m, v, 0)
    assert set(obs) == {"raw64", "represented64", "ordered32"}
    # Distinct primary/secondary precision inputs, identical promoted actor.
    for name in obs:
        assert obs[name]["clock"] == 1
        assert obs[name]["y"].shape == (64, 2)
    assert np.max(np.abs(obs["raw64"]["y"] - obs["represented64"]["y"])) > 0
    for name in ("raw64", "represented64"):
        for a, b in zip(obs[name]["grads"], obs["ordered32"]["grads"], strict=True):
            np.testing.assert_allclose(a, b, atol=1e-6, rtol=1e-4)
        for a, b in zip(obs[name]["params"], obs["ordered32"]["params"], strict=True):
            np.testing.assert_allclose(a, b, atol=1e-6, rtol=1e-4)
    # The same-snapshot oracle must not mutate any actor tensor.
    assert all(not np.any(a) for a in (*m, *v))


def test_constructive_representation_kink_is_not_parity():
    # Exact raw physical values straddle a hidden ReLU at x0=.5.
    # Binary32 rounds both ±ulp/4 to the same .5; this is a nontrivial
    # difference in active branch, not an adversary to silently discard.
    p = tuple(np.zeros(shape, dtype="<f4") for shape in ACTOR_SHAPES)
    p[0][0, 0] = 1
    p[1][0] = -0.5
    p[2][0, 0] = 1
    p[4][0, 0] = 1
    z = tuple(np.zeros_like(a) for a in p)
    x = np.zeros((3, 6), dtype="<f8")
    x[:, 0] = [0.5 - 2**-26, 0.5, 0.5 + 2**-26]
    u = np.zeros((3, 2), dtype="<f8")
    u[:, 0] = 1
    assert np.all(x.astype("<f4")[:, 0] == 0.5)
    obs = actor_r_snapshot_oracles(x, u, p, z, z, 0)
    original = obs["raw64"]
    represented = obs["represented64"]
    ordered = obs["ordered32"]
    np.testing.assert_array_equal(original["activations"][0][:, 0], [0, 0, 2**-26])
    np.testing.assert_array_equal(represented["activations"][0][:, 0], [0, 0, 0])
    np.testing.assert_array_equal(ordered["activations"][0][:, 0], [0, 0, 0])
    expected_y = np.tanh(2**-26)
    assert original["y"][2, 0] == expected_y > 0
    assert represented["y"][2, 0] == ordered["y"][2, 0] == 0
    # dL/dh1-bias for the sole positive raw row, with normalization
    # 2/(3*2). The rounded branch is inactive at strict ReLU zero.
    expected_grad = 2 * (expected_y - 1) / 6 * (1 - expected_y**2)
    assert original["grads"][1][0] == pytest.approx(expected_grad, abs=1e-15)
    assert represented["grads"][1][0] == ordered["grads"][1][0] == 0
    assert original["loss"] < represented["loss"]
    # Differences are intentionally preserved in the oracle outputs.
    assert original["params"][1][0] != represented["params"][1][0]


def test_saturated_tanh_freezes_optimizer_even_with_nonzero_loss():
    p = tuple(np.zeros(shape, dtype="<f4") for shape in ACTOR_SHAPES)
    p[-1][:] = [40, -40]
    x = np.zeros((2, 6), dtype="<f8")
    u = np.array([[-1, 1], [-1, 1]], dtype="<f8")
    m = tuple(np.full_like(a, 0.3) for a in p)
    v = tuple(np.full_like(a, 0.7) for a in p)
    obs = actor_r_snapshot_oracles(x, u, p, m, v, 3)
    for result in obs.values():
        np.testing.assert_array_equal(result["y"], [[1, -1], [1, -1]])
        assert result["loss"] == 4
        assert result["clock"] == 3
        assert all(not np.any(a) for a in result["grads"])
        for key, tensors in (("params", p), ("moments", m), ("variances", v)):
            for got, want in zip(result[key], tensors, strict=True):
                np.testing.assert_array_equal(got, want)


@pytest.mark.parametrize("name", ["states", "targets", "actor parameters", "variance"])
def test_nonfinite_input_and_negative_variance_refused(name):
    p = tuple(np.zeros(shape, dtype="<f4") for shape in ACTOR_SHAPES)
    x = np.zeros((1, 6), dtype="<f4")
    u = np.zeros((1, 2), dtype="<f4")
    if name == "variance":
        v = tuple(np.full_like(a, -0.1) for a in p)
        with pytest.raises(ValidationError, match=name):
            actor_r_adam(p, p, v, p, 0)
        return
    witness = {"states": x, "targets": u, "actor parameters": p[0]}[name]
    witness.flat[0] = np.inf
    with pytest.raises(ValidationError, match=name):
        actor_r_batch(x, u, p)


def test_fresh_stock_critic_cpu_backend_diagnostic(actual, historical):
    """Full actual stock workload; a different backend hash is NOT a new pin."""
    from control_lab.optimization.optimal_control.webgpu_rvt_physical_reference import (
        RAW_HASH,
        run_cpu_benchmark,
    )

    problem, _, canonical = actual
    raw, _, _ = historical
    # This accepted helper observes actual stock teacher calls, splits and
    # Adam clock, and checks history/fresh final teacher, not just counters
    # supplied by an external test. No quality/device run here.
    got = run_cpu_benchmark(raw, RAW_HASH, engine="python")
    receipt = got["receipt"]
    assert (
        receipt["actual_updates"],
        receipt["actual_teachers"],
        receipt["clock"],
        receipt["origins"],
        receipt["candidates"],
        receipt["stop_reason"],
    ) == (40, 81, 960, 66816, 469422, "epoch_limit")
    params = tuple(np.asarray(a, dtype="<f8", order="C") for a in got["params"])
    assert tuple(a.shape for a in params) == CRITIC_SHAPES
    assert frozen_critic(params)[1] == receipt["checkpoint_sha"]
    for observed, pinned in zip(params, canonical, strict=True):
        # Previously accepted FP64 science tolerance, not bitwise equality
        # across CPU SIMD/BLAS implementations. Nontrivial drift still fails.
        np.testing.assert_allclose(observed, pinned, atol=1e-10, rtol=1e-8)
    if receipt["checkpoint_sha"] in CRITIC_CHECKPOINTS:
        # Exact already-established source hash only; the original private
        # guard is exercised unchanged for accepted stock critic.
        fresh = actor_reference_inputs(problem, params)
        assert fresh["identity"]["critic_hash"] == receipt["checkpoint_sha"]
    else:
        # Numerically close is deliberately insufficient for admission of a
        # new hash in the strict historical R2 production reference.
        with pytest.raises(ValidationError, match="unfrozen critic checkpoint"):
            actor_reference_inputs(problem, params)


def test_observed_alternate_backend_snapshot_remains_refused(actual):
    """A real close Haswell snapshot must never become an admitted input."""
    import base64
    import hashlib
    import json

    fixture = Path(__file__).resolve().parents[1] / "f1" / "rva_q01_alternate_refusal_v1.json"
    data = fixture.read_bytes()
    assert hashlib.sha256(data).hexdigest() == (
        "e3a43e585cf11b821eb05744ed4b778915908115c8a923daf92f29714c8da431"
    )
    record = json.loads(data)
    assert record.keys() == {"schema", "observed_frozen_critic_sha", "critic64"}
    assert record["schema"] == "rva-q01-alternate-refusal-only-v1"
    params = _critic_tensors(base64.b64decode(record["critic64"], validate=True))
    observed_hash = frozen_critic(params)[1]
    assert (
        observed_hash
        == record["observed_frozen_critic_sha"]
        == ("dffb424cc7faf747bc775220a06009da6ec81bb0fd7697f57404bd1e17f404b6")
    )
    assert observed_hash not in CRITIC_CHECKPOINTS
    problem, _, canonical = actual
    for observed, pinned in zip(params, canonical, strict=True):
        np.testing.assert_allclose(observed, pinned, atol=1e-10, rtol=1e-8)
    with pytest.raises(ValidationError, match="unfrozen critic checkpoint"):
        actor_reference_inputs(problem, params)
