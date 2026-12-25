"""Private retained hold experiment; no GPU/speed claim."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control.actor_loss_train import harmonic_vi_mp_training
from control_lab.optimization.optimal_control.webgpu_initial_hold_cache import InitialHoldCache
from control_lab.optimization.optimal_control.webgpu_mp_stage import MPCounts


def _problem():
    n, m = 6, 2
    return MeshlessProblem.from_dict(
        {
            "version": "1.0",
            "mode": "meshless",
            "training_method": "harmonic_vi",
            "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(n)],
            "actions": [{"name": f"u{i}", "lower": -1, "upper": 1} for i in range(m)],
            "dynamics": [f"-0.4*x{i}+0.1*x{(i + 1) % n}+0.1*u{i % m}" for i in range(n)],
            "target": {"lower": [-0.1] * n, "upper": [0.1] * n},
            "cost": None,
            "dt": 0.18,
            "substeps": 1,
            "profile": "desktop",
            "nominal_action": [0] * m,
            "actor_hidden_layers": [14, 14],
            "critic_hidden_layers": [14, 14],
            "training": {
                "points": 384,
                "validation_points": 24,
                "batch_size": 64,
                "block_size": 5,
                "updates": 2,
                "seed": 0,
            },
            "test_battery": {
                "arrival_timeout": 28,
                "post_contact_window": 3,
                "substeps": 3,
                "seed": 1,
                "initial_states": [[0.6] * n, [-0.6] * n],
            },
            "use_gauss_newton": False,
        }
    )


def _same(a, b):
    assert all(x.tobytes() == y.tobytes() for x, y in zip(a, b, strict=True))


def _run(cap):
    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts, initial_hold_cache_bytes=cap)
    group = next(it)
    cache = counts._initial_hold_cache
    try:
        while True:
            # Force existing full-group reference path without editing guards.
            group.resume(None)
            group = it.send(group)
    except StopIteration as done:
        result = done.value
    finally:
        it.close()
    result.pop("training_seconds")
    assert counts._initial_hold_cache is None
    return result, counts.replay_telemetry(), cache


def test_full_training_equal_and_releases_bounded_cache():
    expected, old, absent = _run(0)
    actual, new, cache = _run(4 * 1024**2)
    assert absent is None
    assert actual == expected and new == old
    assert cache.hits > 0 and cache.skipped_rows > 0
    assert cache.peak_bytes <= cache.cap and cache.retained_bytes == 0
    assert cache._closed and not cache._entries


def test_initial_slot_local_position_and_mask_exactness():
    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts)
    g = next(it)
    try:
        c = InitialHoldCache(4 * 1024**2)
        slot = g.slots[0]
        b = g._batch
        r = b.evaluate(g._score, slot.states, slot.commands)
        req = c.request(b, slot, 0)
        _same(r, b.evaluate(g._score, slot.states, slot.commands, _hold_request=req))
        assert c.hits == 0 and c.misses == 1 and c.retained_bytes > 0
        # Same static slot but later global ordinal is not mathematical input.
        shifted = replace(slot, ordinal=slot.ordinal + 100)
        _same(
            r,
            b.evaluate(
                g._score, slot.states, slot.commands, _hold_request=c.request(b, shifted, 0)
            ),
        )
        assert c.hits == 1
        _same(
            r,
            b.evaluate(
                g._score, slot.states, slot.commands, _hold_request=c.request(b, shifted, 1)
            ),
        )
        assert c.misses == 2
        mask = next(iter(c._entries.values()))[0][2].copy()
        _same(
            r,
            b.evaluate(
                g._score, slot.states, slot.commands, _hold_request=c.request(b, shifted, 0)
            ),
        )
        np.testing.assert_array_equal(mask, next(iter(c._entries.values()))[0][2])
        c.close()
        assert c.retained_bytes == 0
    finally:
        it.close()


def test_failed_score_aborts_admission_and_hit_falls_back(monkeypatch):
    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts)
    g = next(it)
    try:
        b, slot = g._batch, g.slots[0]
        x, u = slot.states, slot.commands
        c = InitialHoldCache(4 * 1024**2)
        original_tail = b.tail

        def bad_tail(*_args):
            raise ValidationError("fixture tail")

        monkeypatch.setattr(b, "tail", bad_tail)
        expected = b.evaluate(g._score, x, u)
        _same(expected, b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0)))
        assert c.retained_bytes == 0 and c.misses == 1
        monkeypatch.setattr(b, "tail", original_tail)
        b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0))
        assert c.retained_bytes > 0
        monkeypatch.setattr(b, "tail", bad_tail)
        _same(expected, b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0)))
        assert c.hits == 1 and c.retained_bytes == 0
        c.close()
    finally:
        it.close()


def test_budget_refusal_and_cancel_clear():
    counts = MPCounts()
    cancelled = False
    it = harmonic_vi_mp_training(
        _problem(), counts, cancelled=lambda: cancelled, initial_hold_cache_bytes=1
    )
    g = next(it)
    cache = counts._initial_hold_cache
    try:
        g.resume(None)
        g = it.send(g)
        assert cache.refusals > 0 and cache.retained_bytes == 0
        cancelled = True
        with pytest.raises(CancelledError):
            it.send(g)
        assert cache._closed and counts._initial_hold_cache is None
    finally:
        it.close()


def test_request_mismatch_and_optional_memory_failure(monkeypatch):
    from control_lab.optimization.optimal_control import webgpu_initial_hold_cache as module

    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts)
    g = next(it)
    try:
        b, slot = g._batch, g.slots[0]
        x, u = slot.states, slot.commands
        c = InitialHoldCache(4 * 1024**2)
        b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0))
        assert c.retained_bytes > 0
        # Request cannot authorize different actual bytes.
        changed = u.copy()
        changed[0, 0] += 0.01
        expected = b.evaluate(g._score, x, changed)
        _same(expected, b.evaluate(g._score, x, changed, _hold_request=c.request(b, slot, 0)))
        assert c.hits == 0 and c.refusals == 1

        def oom(*_args):
            raise MemoryError("optional bookkeeping")

        request = c.request(b, slot, 1)
        monkeypatch.setattr(module, "_bytes_graph", oom)
        expected = b.evaluate(g._score, x, u)
        _same(expected, b.evaluate(g._score, x, u, _hold_request=request))
        assert c.misses == 2 and c.refusals == 2
        monkeypatch.setattr(module, "_array_key", oom)
        assert c.request(b, slot, 0) is None
        _same(expected, b.evaluate(g._score, x, u, _hold_request=None))
        assert c.refusals == 3
        c.close()
    finally:
        it.close()


def test_cancellation_releases_live_entries():
    counts = MPCounts()
    cancelled = False
    it = harmonic_vi_mp_training(
        _problem(), counts, cancelled=lambda: cancelled, initial_hold_cache_bytes=4 * 1024**2
    )
    g = next(it)
    cache = counts._initial_hold_cache
    try:
        g.resume(None)
        g = it.send(g)
        assert cache.retained_bytes > 0
        cancelled = True
        with pytest.raises(CancelledError):
            it.send(g)
        assert cache._closed and cache.retained_bytes == 0 and not cache._entries
        assert counts._initial_hold_cache is None
    finally:
        it.close()


def test_static_model_key_changed_and_wrong_batch_request():
    import copy
    from control_lab.optimization.optimal_control.harmonic_batch import BatchObjective

    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts)
    g = next(it)
    try:
        b, slot = g._batch, g.slots[0]
        x, u = slot.states, slot.commands
        c = InitialHoldCache(4 * 1024**2)
        b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0))
        assert c.misses == 1
        request = c.request(b, slot, 0)
        dt = b.model.dt
        try:
            b.model.dt = dt / 2
            expected = b.evaluate(g._score, x, u)
            _same(expected, b.evaluate(g._score, x, u, _hold_request=request))
            assert c.hits == 0 and c.refusals == 1 and not c._entries
        finally:
            b.model.dt = dt
        # A request cannot authorize a separate BatchObjective even with the
        # same static model. A new request must be obtained for that batch.
        network = copy.deepcopy(b.network)
        network.params[-1][0] += 0.03125
        other = BatchObjective(
            b.model,
            network,
            b.tape,
            b.cost,
            b.cost_tape,
            b.cancel,
            b.width,
            rust_context=b.rust_context,
        )
        expected = other.evaluate(g._score, x, u)
        _same(expected, other.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0)))
        assert c.hits == 0
        _same(expected, other.evaluate(g._score, x, u, _hold_request=c.request(other, slot, 0)))
        assert c.hits == 0  # restored model starts a new cache generation
        _same(expected, other.evaluate(g._score, x, u, _hold_request=c.request(other, slot, 0)))
        assert c.hits == 1
        c.close()
    finally:
        it.close()


def test_cost_and_tape_mutation_after_request_invalidates_generation():
    import copy
    from types import SimpleNamespace

    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts)
    g = next(it)
    try:
        b, slot = g._batch, g.slots[0]
        x, u = slot.states, slot.commands
        c = InitialHoldCache(4 * 1024**2)
        original = b.evaluate(g._score, x, u)
        b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0))
        token = c.request(b, slot, 0)
        b.cost = SimpleNamespace(
            constant=2.0,
            state_reference=np.zeros(x.shape[1]),
            action_reference=np.zeros(u.shape[1]),
            q=np.zeros((x.shape[1], x.shape[1])),
            r=np.zeros((u.shape[1], u.shape[1])),
        )
        try:
            expected = b.evaluate(g._score, x, u)
            assert np.any(expected.value != original.value)
            _same(expected, b.evaluate(g._score, x, u, _hold_request=token))
            assert c.hits == 0 and not c._entries
        finally:
            b.cost = None
        _same(original, b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0)))
        assert c.hits == 0  # restore cannot resurrect the old generation
        token = c.request(b, slot, 0)
        tape = b.tape
        b.tape = copy.deepcopy(tape)
        for i, (op, a, d, constant, active) in enumerate(b.tape.ops):
            if op == "const":
                b.tape.ops[i] = (op, a, d, constant + 0.125, active)
                break
        try:
            expected = b.evaluate(g._score, x, u)
            _same(expected, b.evaluate(g._score, x, u, _hold_request=token))
            assert c.hits == 0 and not c._entries
        finally:
            b.tape = tape
        _same(original, b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0)))
        assert c.hits == 0
        c.close()
    finally:
        it.close()


def test_immutable_retention_and_refuse_finish_after_close():
    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts)
    g = next(it)
    try:
        b, slot = g._batch, g.slots[0]
        x, u = slot.states, slot.commands
        c = InitialHoldCache(4 * 1024**2)
        baseline = b.evaluate(g._score, x, u)
        _same(baseline, b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0)))
        request = c.request(b, slot, 0)
        y, stage, mask, data = request.hold(x, u)
        assert mask.flags.writeable
        assert isinstance(data[0], tuple) and isinstance(data[0][0], tuple)
        assert isinstance(data[0][0][0], tuple)
        for a in (y, stage, data[0][0][0][0]):
            assert not a.flags.writeable
            with pytest.raises(ValueError):
                a.flat[0] = 0
            with pytest.raises(ValueError):
                a.flags.writeable = True
        mask[:] = False
        request.finish(True)
        _same(baseline, b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0)))
        # Miss stages a hold, but a subsequent close denies late admission.
        pending = c.request(b, slot, 1)
        pending.hold(x, u)
        c.close()
        pending.finish(True)
        assert c.retained_bytes == 0 and not c._entries
    finally:
        it.close()


def test_transient_preflight_bypasses_before_key(monkeypatch):
    from control_lab.optimization.optimal_control import webgpu_initial_hold_cache as module

    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts)
    g = next(it)
    try:
        c = InitialHoldCache(4 * 1024**2)
        assert module.initial_hold_cache_transient_bytes(_problem(), g._batch.width) == (
            module.INITIAL_HOLD_TRANSIENT_BUDGET
        )
        assert module.initial_hold_cache_transient_bytes(_problem(), 513) == 0
        monkeypatch.setattr(module, "_scratch_fits", lambda *_args: False)

        def unexpected(*_args):
            raise AssertionError("key allocated before preflight")

        monkeypatch.setattr(module, "_array_key", unexpected)
        assert c.request(g._batch, g.slots[0], 0) is None
        assert c.refusals == 1 and not c._entries
        c.close()
    finally:
        it.close()


def test_finish_refuses_generation_changed_during_score():
    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts)
    g = next(it)
    try:
        b, slot = g._batch, g.slots[0]
        x, u = slot.states, slot.commands
        c = InitialHoldCache(4 * 1024**2)
        b.evaluate(g._score, x, u, _hold_request=c.request(b, slot, 0))
        pending = c.request(b, slot, 1)
        pending.hold(x, u)
        dt = b.model.dt
        try:
            b.model.dt = dt / 2
            c.request(b, slot, 0)  # clears old generation
        finally:
            b.model.dt = dt
        pending.finish(True)
        assert c.retained_bytes == 0 and not c._entries
        c.close()
    finally:
        it.close()


@pytest.mark.parametrize("kind", ["shape", "dtype", "strides"])
def test_malformed_physical_array_refused_before_serialization(monkeypatch, kind):
    from control_lab.optimization.optimal_control import webgpu_initial_hold_cache as module

    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts)
    g = next(it)
    try:
        b, slot = g._batch, g.slots[0]
        x, u = slot.states, slot.commands
        c = InitialHoldCache(4 * 1024**2)
        request = c.request(b, slot, 0)
        if kind == "shape":
            bad = np.broadcast_to(np.zeros((len(x), 1)), (len(x), 100000))
            assert bad.nbytes > module.INITIAL_HOLD_TRANSIENT_BUDGET
        elif kind == "dtype":
            bad = x.astype(np.float32)
        else:
            bad = x[:, ::-1]
        original_key = module._array_key

        def key(a):
            assert a is not bad, "malformed physical array serialized"
            return original_key(a)

        monkeypatch.setattr(module, "_array_key", key)

        def original_hold(*_args, **_kwargs):
            raise RuntimeError("original hold reached")

        monkeypatch.setattr(b, "hold", original_hold)
        with pytest.raises(RuntimeError, match="original hold reached"):
            request.hold(bad, u)
        assert c.refusals == 1 and not c._entries
        c.close()
    finally:
        it.close()


@pytest.mark.parametrize("native_width", [32, 64])
def test_native_index_width_preserves_exact_hold_and_rejects_wrong_storage(
    monkeypatch, native_width
):
    """Simulate both np.intp widths without mutating global NumPy or slot construction."""
    from control_lab.optimization.optimal_control import webgpu_initial_hold_cache as module

    class NativeWidth:
        intp = np.dtype(f"int{native_width}")

        def __getattr__(self, name):
            return getattr(np, name)

    counts = MPCounts()
    it = harmonic_vi_mp_training(_problem(), counts)
    group = next(it)
    try:
        b, slot = group._batch, group.slots[0]
        indices = slot.indices.astype(f"int{native_width}")
        storage = type(slot._indices).capture(indices)
        slot = replace(slot, _indices=storage)
        assert len(storage.data) == len(indices) * indices.dtype.itemsize
        monkeypatch.setattr(module, "np", NativeWidth())
        c = InitialHoldCache(4 * 1024**2)
        baseline = b.evaluate(group._score, slot.states, slot.commands)
        for _ in range(2):
            req = c.request(b, slot, 0)
            assert req is not None
            _same(baseline, b.evaluate(group._score, slot.states, slot.commands, _hold_request=req))
        assert (c.hits, c.misses, c.refusals, c.skipped_rows) == (1, 1, 0, len(indices))
        assert 0 < c.retained_bytes <= c.peak_bytes <= c.cap
        # Exact native dtype and its physical length remain mandatory.
        wrong_width = indices.astype(f"int{96 - native_width}")
        for bad in (
            type(storage).capture(wrong_width),
            replace(storage, data=storage.data[:-1]),
            replace(storage, data=storage.data + b"\0"),
            replace(storage, shape=(len(indices), 1)),
        ):
            assert c.request(b, replace(slot, _indices=bad), 0) is None
            assert c.retained_bytes == 0
        assert c.refusals == 4
        c.close()
        assert c._closed and not c._entries
    finally:
        it.close()
