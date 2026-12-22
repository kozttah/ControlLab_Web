"""Immutable actor generation private capability; old ABI and reference unchanged."""

import numpy as np
import pytest

from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control.actor_network import (
    AcceleratedActor,
    ActorGenerationMismatch,
    actor_forward_native,
    actor_vjp_native,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network


def make(*, resident=True, seed=34, check=lambda: False):
    seen = []
    legacy = []

    def forward(widths, params, inputs):
        legacy.append(("forward", len(inputs)))
        return actor_forward_native(widths, params, inputs)

    def vjp(widths, params, saved, delta, flags):
        legacy.append(("vjp", len(saved), flags))
        return actor_vjp_native(widths, params, saved, delta, flags)

    def rf(identity, generation, widths, params, inputs):
        assert not widths.flags.writeable and not params.flags.writeable
        seen.append(("forward", identity, generation, widths, params))
        return actor_forward_native(widths, params, inputs)

    def rv(identity, generation, widths, params, saved, delta, flags):
        assert not widths.flags.writeable and not params.flags.writeable
        seen.append(("vjp", identity, generation, widths, params))
        return actor_vjp_native(widths, params, saved, delta, flags)

    kernels = {"network_forward": forward, "network_vjp": vjp, "counters": {}}
    if resident:
        kernels.update(network_forward_resident=rf, network_vjp_resident=rv)
    actor = AcceleratedActor(6, 2, np.random.default_rng(seed), (5, 4), kernels, check)
    return actor, seen, legacy


def identical_arrays(a, b):
    for x, y in zip(a, b, strict=True):
        assert x.shape == y.shape and x.dtype == y.dtype
        assert x.tobytes() == y.tobytes()


@pytest.mark.parametrize("raw", [False, True])
def test_rust_max_actor_generation_blocks_and_adam(raw):
    a, seen, legacy = make()
    old, _, old_legacy = make(resident=False)
    pure = Network(6, 2, np.random.default_rng(34), True, hidden_layers=(5, 4))
    x = np.random.default_rng(3).normal(size=(529, 6))
    delta = np.random.default_rng(4).normal(size=(529, 2)) / 529
    for iteration in range(2):
        y, s, r = a.forward(x)
        yo, so, ro = old.forward(x)
        yp, sp, rp = pure.forward(x)
        identical_arrays([y, *s, r], [yo, *so, ro])
        np.testing.assert_allclose(y, yp, atol=1e-12)
        g = a.parameter_gradients(y, s, delta, raw=raw)
        go = old.parameter_gradients(yo, so, delta, raw=raw)
        gp = pure.parameter_gradients(yp, sp, delta, raw=raw)
        identical_arrays(g, go)
        for v, w in zip(g, gp, strict=True):
            np.testing.assert_allclose(v, w, atol=1e-12)
        dx = a.input_pullback(y, s, delta)
        dx0 = old.input_pullback(yo, so, delta)
        identical_arrays([dx], [dx0])
        gen = seen[-1][2]
        group = [row for row in seen if row[2] == gen]
        assert len(group) == 6
        assert len({row[1] for row in seen}) == 1
        assert all(row[3] is group[0][3] and row[4] is group[0][4] for row in group)
        for protected in (group[0][3], group[0][4]):
            with pytest.raises(ValueError):
                protected.setflags(write=True)
        if iteration:
            assert gen == seen[0][2] + 1
        a.apply_gradients(g)
        old.apply_gradients(go)
        pure.apply_gradients(gp)
        identical_arrays(a.params + a.m + a.v, old.params + old.m + old.v)
        for v, w in zip(a.params + a.m + a.v, pure.params + pure.m + pure.v, strict=True):
            np.testing.assert_allclose(v, w, atol=1e-12)
        assert a.t == old.t == pure.t == iteration + 1
    assert not legacy and len(old_legacy) == 12
    assert a._resident_stats["generations"] == 2
    assert a._resident_stats["validation_ns"] >= 0


def test_rust_max_actor_generation_mutation_signed_zero_and_replacement():
    a, seen, _ = make()
    x = np.ones((2, 6))
    a.params[1][0] = 0.0
    a.forward(x)
    first = seen[-1]
    a.params[1][0] = -0.0
    a.forward(x)
    second = seen[-1]
    assert second[2] == first[2] + 1
    j = a.params[0].size
    assert not np.signbit(first[4][j]) and np.signbit(second[4][j])
    # Source replacement with identical contents must still mint a generation.
    a.params = [p.copy() for p in a.params]
    a.forward(x)
    assert seen[-1][2] == second[2] + 1
    a.params[0] = a.params[0].copy()
    a.forward(x)
    assert seen[-1][2] == second[2] + 2
    old = make(resident=False)[0]
    old.params = [p.copy() for p in a.params]
    identical_arrays([a.forward(x)[0]], [old.forward(x)[0]])


def test_rust_max_actor_generation_distinct_identity_reactivate():
    a, sa, _ = make()
    b, sb, _ = make()
    x = np.ones((1, 6))
    a.forward(x)
    b.forward(x)
    assert sa[0][1] != sb[0][1]
    identical_arrays([sa[0][4]], [sb[0][4]])
    kernels = a.kernels
    a.kernels = None
    a.forward(x)
    a.kernels = kernels
    a.forward(x)
    assert sa[-1][1] == sa[0][1] and sa[-1][2] > sa[0][2]


@pytest.mark.parametrize("bad", ["shape", "dtype", "nan"])
def test_rust_max_actor_generation_unidentified_no_resident(bad):
    a, seen, legacy = make()
    x = np.ones((1, 6))
    a.forward(x)
    previous = seen[-1]
    if bad == "shape":
        a.params[0] = a.params[0].reshape(-1)
    elif bad == "dtype":
        a.params[0] = a.params[0].astype(np.float32)
    else:
        a.params[0][0, 0] = np.nan
    # The detector never hands an unqualified descriptor to the resident API,
    # irrespective of permissive/invalid legacy behavior for private mutations.
    assert a._resident_generation() is None
    assert len(seen) == 1
    a.params = [p.copy() for p in make()[0].params]
    a.forward(x)
    assert seen[-1][2] > previous[2]


def test_rust_max_actor_generation_failed_partial_adam_invalidates():
    a, seen, _ = make()
    old, _, _ = make(resident=False)
    x = np.ones((2, 6))
    a.forward(x)
    old.forward(x)
    first = seen[-1]
    # First layer commits, second layer fails on incompatible shape.
    grads = [np.ones_like(a.params[0]), np.ones((2, 3))]
    for obj in (a, old):
        with pytest.raises(ValueError):
            obj.apply_gradients(grads)
    identical_arrays(a.params + a.m + a.v, old.params + old.m + old.v)
    assert a.t == old.t == 1 and not np.array_equal(a.params[0], make()[0].params[0])
    a.forward(x)
    assert seen[-1][2] > first[2]
    identical_arrays([a.forward(x)[0]], [old.forward(x)[0]])


def test_rust_max_actor_generation_cancel_after_callback():
    stopped = False
    a, seen, _ = make(check=lambda: stopped)
    real = a.kernels["network_forward_resident"]

    def cancel(*args):
        nonlocal stopped
        result = real(*args)
        stopped = True
        return result

    a.kernels["network_forward_resident"] = cancel
    x = np.ones((2, 6))
    with pytest.raises(CancelledError):
        a.forward(x)
    first = seen[-1]
    stopped = False
    a.kernels["network_forward_resident"] = real
    a.forward(x)
    assert seen[-1][2] > first[2]


def test_rust_max_actor_generation_reentrant_mutation_fails_whole_forward():
    a, seen, _ = make()
    x = np.ones((529, 6))
    real = a.kernels["network_forward_resident"]

    def mutate(*args):
        r = real(*args)
        a.params[1][0] += 0.25
        return r

    a.kernels["network_forward_resident"] = mutate
    got = a.forward(x)[0]
    # No mixture of old/new parameter blocks. Existing scalar fallback
    # recomputes the whole forward using the current source parameters.
    plain = Network(6, 2, np.random.default_rng(34), True, hidden_layers=(5, 4))
    plain.params = [p.copy() for p in a.params]
    identical_arrays([got], [plain.forward(x)[0]])
    assert len(seen) == 1
    assert a.kernels["counters"]["python_actor_mlp_forward_fallback_rows"] == len(x)
    a.kernels["network_forward_resident"] = real
    a.forward(x)
    assert seen[-1][2] > seen[0][2]


def test_rust_max_actor_generation_partial_capability_keeps_legacy_signature():
    a, seen, legacy = make()
    del a.kernels["network_vjp_resident"]
    x = np.ones((3, 6))
    y, s, _ = a.forward(x)
    a.parameter_gradients(y, s, np.ones_like(y))
    assert not seen and legacy == [("forward", 3), ("vjp", 3, 2)]


def test_rust_max_actor_generation_nonfinite_partial_adam_never_reuses():
    a, seen, _ = make()
    a.forward(np.ones((2, 6)))
    first = seen[-1]
    grads = [np.ones_like(p) for p in a.params]
    grads[1][0] = np.nan
    with pytest.raises(FloatingPointError):
        a.apply_gradients(grads)
    assert a._resident_generation() is None
    assert len(seen) == 1
    assert not np.isfinite(a.params[1]).all()
    a.params = [p.copy() for p in make()[0].params]
    a.forward(np.ones((2, 6)))
    assert seen[-1][2] > first[2]


@pytest.mark.parametrize("method", ["gpi", "direct_gpi", "vi_refit"])
def test_rust_max_actor_generation_pipeline_same_backend(method):
    from control_lab.optimization.optimal_control.meshless_gpi import train_meshless_gpi
    from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
    from tests.unit.f6.test_rust_cov_gpi import KERNELS, fixture
    from tests.unit.f6.test_rust_cov_direct import DIRECT, problem
    from tests.unit.f6.test_rust_cov_loss import SCORE, e_problem

    proxy, seen, legacy = make()
    # Pass capability on original callback objects: VI's restricted map
    # preserves these objects and no additional key/DTO is required.
    forward = proxy.kernels["network_forward"]
    vjp = proxy.kernels["network_vjp"]
    forward._cl_resident = proxy.kernels["network_forward_resident"]
    vjp._cl_resident = proxy.kernels["network_vjp_resident"]
    callbacks = {"network_forward": forward, "network_vjp": vjp}
    if method == "gpi":
        p = fixture(gn=True)
        old = train_meshless_gpi(p, rust_gpi_kernels=KERNELS)
        got = train_meshless_gpi(p, rust_gpi_kernels={**KERNELS, **callbacks})
    elif method == "direct_gpi":
        p = problem()
        old = train_meshless_gpi(p, rust_direct_gpi_kernels=DIRECT)
        got = train_meshless_gpi(p, rust_direct_gpi_kernels={**DIRECT, **callbacks})
    else:
        p = e_problem()
        frozen = train_harmonic_vi(p, critic_only=True)["critic"]
        old = train_harmonic_vi(p, critic_weights=frozen, engine="rust_wasm", rust_kernels=SCORE)
        got = train_harmonic_vi(
            p, critic_weights=frozen, engine="rust_wasm", rust_kernels={**SCORE, **callbacks}
        )
        assert got["critic"] == frozen

    def exact(a, b):
        assert type(a) is type(b)
        if isinstance(a, dict):
            assert a.keys() == b.keys()
            for k in a.keys() - {
                "training_seconds",
                "mean_decision_latency_seconds",
                "mean_actor_latency_seconds",
            }:
                exact(a[k], b[k])
        elif isinstance(a, (list, tuple)):
            assert len(a) == len(b)
            for x, y in zip(a, b, strict=True):
                exact(x, y)
        elif isinstance(a, np.ndarray):
            identical_arrays([a], [b])
        elif isinstance(a, (float, np.floating)):
            identical_arrays([np.array(a)], [np.array(b)])
        else:
            assert a == b

    exact(old, got)
    assert seen and not legacy
    assert len({row[1] for row in seen}) == 1
    assert len({row[2] for row in seen}) > 1
    for generation in {row[2] for row in seen}:
        group = [row for row in seen if row[2] == generation]
        assert all(row[4] is group[0][4] for row in group)


@pytest.mark.parametrize("capability", ["absent", "partial", "malformed"])
def test_rust_max_actor_generation_callback_attribute_fail_safe(capability):
    a, seen, legacy = make()
    forward = a.kernels.pop("network_forward_resident")
    vjp = a.kernels.pop("network_vjp_resident")
    if capability != "absent":
        a.kernels["network_forward"]._cl_resident = forward
    if capability == "malformed":
        a.kernels["network_vjp"]._cl_resident = {"not": vjp}
    y, s, _ = a.forward(np.ones((2, 6)))
    a.parameter_gradients(y, s, np.ones_like(y))
    assert not seen and legacy == [("forward", 2), ("vjp", 2, 2)]


def test_rust_max_actor_generation_callback_replacement_reloads_equal_parameters():
    a, seen, _ = make()
    x = np.ones((1, 6))
    a.forward(x)
    first = seen[-1]
    real = a.kernels["network_forward_resident"]

    def replacement(*args):
        return real(*args)

    a.kernels["network_forward_resident"] = replacement
    a.forward(x)
    assert seen[-1][2] > first[2]
    identical_arrays([seen[-1][4]], [first[4]])


@pytest.mark.parametrize("operation", ["forward", "vjp"])
def test_rust_max_actor_generation_bad_result_invalidates(operation):
    a, seen, _ = make()
    plain = Network(6, 2, np.random.default_rng(34), True, hidden_layers=(5, 4))
    x = np.ones((2, 6))
    y, s, _ = a.forward(x)
    previous = seen[-1]
    key = "network_" + operation + "_resident"
    real = a.kernels[key]

    def wrong(*args):
        first, second = real(*args)
        first.flat[0] = np.nan
        return first, second

    a.kernels[key] = wrong
    if operation == "vjp":
        y, s, _ = a.forward(x)
    if operation == "forward":
        identical_arrays([a.forward(x)[0]], [plain.forward(x)[0]])
    else:
        delta = np.ones_like(y)
        identical_arrays(a.parameter_gradients(y, s, delta), plain.parameter_gradients(y, s, delta))
    assert a._resident is None
    a.kernels[key] = real
    a.forward(x)
    assert seen[-1][2] > previous[2]


def test_rust_max_actor_generation_cancel_after_vjp_callback():
    stopped = False
    a, seen, _ = make(check=lambda: stopped)
    x = np.ones((2, 6))
    y, s, _ = a.forward(x)
    real = a.kernels["network_vjp_resident"]

    def cancel(*args):
        nonlocal stopped
        r = real(*args)
        stopped = True
        return r

    a.kernels["network_vjp_resident"] = cancel
    y, s, _ = a.forward(x)
    with pytest.raises(CancelledError):
        a.parameter_gradients(y, s, np.ones_like(y))
    old = seen[-1][2]
    assert a._resident is None and a.t == 0
    stopped = False
    a.kernels["network_vjp_resident"] = real
    a.forward(x)
    assert seen[-1][2] > old


@pytest.mark.parametrize("operation", ["forward", "vjp"])
@pytest.mark.parametrize(
    "bad", ["none", "pair_none", "nonarray", "wrong_dtype", "wrong_shape", "arity", "unexpected"]
)
def test_rust_max_actor_generation_malformed_callback_fenced(operation, bad):
    a, seen, _ = make()
    plain = Network(6, 2, np.random.default_rng(34), True, hidden_layers=(5, 4))
    x = np.ones((2, 6))
    y, s, _ = a.forward(x)
    key = "network_" + operation + "_resident"
    real = a.kernels[key]

    def wrong(*args):
        first, second = real(*args)
        if bad == "none":
            return None
        if bad == "pair_none":
            return None, None
        if bad == "nonarray":
            return first.tolist(), second
        if bad == "wrong_dtype":
            return first.astype(np.float32), second
        if bad == "wrong_shape":
            return first.reshape(-1)[:-1], second
        if bad == "arity":
            return (first,)
        raise RuntimeError("unexpected callback error")

    a.kernels[key] = wrong
    if operation == "vjp":
        y, s, _ = a.forward(x)

    def invoke():
        if operation == "forward":
            return [a.forward(x)[0]]
        return a.parameter_gradients(y, s, np.ones_like(y))

    if bad == "unexpected":
        with pytest.raises(RuntimeError, match="unexpected callback error"):
            invoke()
    else:
        expected = (
            [plain.forward(x)[0]]
            if operation == "forward"
            else plain.parameter_gradients(y, s, np.ones_like(y))
        )
        identical_arrays(invoke(), expected)
    broken = seen[-1][2]
    assert a._resident is None
    a.kernels[key] = real
    a.forward(x)
    assert seen[-1][2] > broken


@pytest.mark.parametrize("operation", ["param", "input"])
@pytest.mark.parametrize("also_raise", [False, True])
def test_rust_max_actor_generation_vjp_mutation_never_mixes(operation, also_raise):
    a, seen, _ = make()
    real = a.kernels["network_vjp_resident"]

    def mutate(*args):
        result = real(*args)
        a.params[-2] += 0.5
        if also_raise:
            raise ValidationError("mutation plus native error")
        return result

    a.kernels["network_vjp_resident"] = mutate
    x = np.ones((2, 6))
    y, s, _ = a.forward(x)
    prior = a.params[-2].copy()
    before_counts = dict(a.kernels["counters"])
    with pytest.raises(ActorGenerationMismatch):
        if operation == "param":
            a.parameter_gradients(y, s, np.ones_like(y))
        else:
            a.input_pullback(y, s, np.ones_like(y))
    assert a._resident is None and a.t == 0
    np.testing.assert_array_equal(a.params[-2], prior + 0.5)
    assert a.kernels["counters"].get("python_actor_mlp_vjp_fallback_rows", 0) == before_counts.get(
        "python_actor_mlp_vjp_fallback_rows", 0
    )
    assert a.kernels["counters"].get("rust_actor_mlp_vjp_rows", 0) == before_counts.get(
        "rust_actor_mlp_vjp_rows", 0
    )


@pytest.mark.parametrize("mutation", ["adam", "inplace", "reload"])
@pytest.mark.parametrize("operation", ["param", "input"])
def test_rust_max_actor_generation_stale_forward_rejected(mutation, operation):
    a, seen, _ = make()
    x = np.ones((2, 6))
    y, s, _ = a.forward(x)
    first = seen[-1][2]
    if mutation == "adam":
        a.apply_gradients([np.ones_like(p) for p in a.params])
    elif mutation == "inplace":
        a.params[1][0] += 0.2
    elif mutation == "reload":
        a.params = [p.copy() for p in a.params]
    calls = len(seen)
    with pytest.raises(ActorGenerationMismatch):
        if operation == "param":
            a.parameter_gradients(y, s, np.ones_like(y))
        else:
            a.input_pullback(y, s, np.ones_like(y))
    assert len(seen) == calls and a._resident is None
    new_y, new_s, _ = a.forward(x)
    a.parameter_gradients(new_y, new_s, np.ones_like(new_y))
    assert seen[-1][2] > first


def test_rust_max_actor_generation_copy_refused_and_writable_backing_rejected():
    import copy

    a, seen, _ = make()
    x = np.ones((2, 6))
    a.forward(x)
    with pytest.raises(TypeError, match="clonado"):
        copy.copy(a)
    with pytest.raises(TypeError, match="clonado"):
        copy.deepcopy(a)
    old = seen[-1][2]
    widths, flat = a._resident
    a._resident = (widths.copy(), flat.copy())
    a.forward(x)
    assert seen[-1][2] > old
    assert all(not a.flags.writeable and isinstance(a.base, bytes) for a in a._resident)


def test_rust_max_actor_generation_unproven_copied_activations_use_legacy():
    a, seen, legacy = make()
    y, s, _ = a.forward(np.ones((2, 6)))
    expected = a.parameter_gradients(y, s, np.ones_like(y))
    count = len(seen)
    copied = a.parameter_gradients(y.copy(), [x.copy() for x in s], np.ones_like(y))
    identical_arrays(expected, copied)
    assert len(seen) == count and legacy == [("vjp", 2, 2)]


@pytest.mark.parametrize("operation", ["param", "input"])
def test_rust_max_actor_generation_transport_failure_preserves_parameter_epoch(operation):
    a, seen, _ = make()
    plain = Network(6, 2, np.random.default_rng(34), True, hidden_layers=(5, 4))
    x = np.ones((2, 6))
    real = a.kernels["network_vjp_resident"]
    failed = False

    def once(*args):
        nonlocal failed
        out = real(*args)
        if not failed:
            failed = True
            return None
        return out

    a.kernels["network_vjp_resident"] = once
    y, s, _ = a.forward(x)
    epoch = a._parameter_epoch
    generation = seen[-1][2]
    delta = np.ones_like(y)
    if operation == "param":
        first = a.parameter_gradients(y, s, delta)
        identical_arrays(first, plain.parameter_gradients(y, s, delta))
    else:
        assert a.input_pullback(y, s, delta) is None
    assert a._parameter_epoch == epoch and a._resident is None
    # A second VJP of the same activations is valid because weights have
    # not changed; transport must mint a fresh generation.
    reference, _, _ = make(resident=False)
    yr, sr, _ = reference.forward(x)
    if operation == "param":
        identical_arrays(
            a.parameter_gradients(y, s, delta), reference.parameter_gradients(yr, sr, delta)
        )
    else:
        identical_arrays([a.input_pullback(y, s, delta)], [reference.input_pullback(yr, sr, delta)])
    assert seen[-1][2] > generation and a._parameter_epoch == epoch


def test_rust_max_actor_generation_reactivated_transport_preserves_parameter_epoch():
    a, seen, _ = make()
    x = np.ones((2, 6))
    y, s, _ = a.forward(x)
    old = seen[-1][2]
    epoch = a._parameter_epoch
    kernels = a.kernels
    a.kernels = None
    a.kernels = kernels
    reference, _, _ = make(resident=False)
    expected = reference.parameter_gradients(y, s, np.ones_like(y))
    identical_arrays(a.parameter_gradients(y, s, np.ones_like(y)), expected)
    assert seen[-1][2] > old and a._parameter_epoch == epoch


@pytest.mark.parametrize("operation", ["forward", "param", "input"])
@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt])
def test_rust_max_actor_generation_cleanup_finally_propagates(operation, fault):
    a, seen, _ = make()
    x = np.ones((2, 6))
    key = "network_forward_resident" if operation == "forward" else "network_vjp_resident"
    real = a.kernels[key]

    def broken(*args):
        real(*args)
        raise fault("unexpected interruption")

    a.kernels[key] = broken
    if operation != "forward":
        y, saved, _ = a.forward(x)
        delta = np.ones_like(y)

    def invoke():
        if operation == "forward":
            return a.forward(x)
        if operation == "param":
            return a.parameter_gradients(y, saved, delta)
        return a.input_pullback(y, saved, delta)

    before = dict(a.kernels["counters"])
    epoch = a._parameter_epoch
    with pytest.raises(fault, match="unexpected interruption"):
        invoke()
    old_generation = seen[-1][2]
    assert a._resident is None and a._parameter_epoch == epoch and a.t == 0
    assert a.kernels["counters"] == before
    a.kernels[key] = real
    a.forward(x)
    assert seen[-1][2] > old_generation
