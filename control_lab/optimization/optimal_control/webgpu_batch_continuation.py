"""Private two-barrier reference continuation for Python harmonic VI.

No GPU observations authorize numerical results here. Every slot is replayed
in its original shape by BatchObjective.evaluate, including whole-slot scalar
fallback. The group is an in-process capability, not a public RPC contract.
"""

from dataclasses import dataclass

import numpy as np

from control_lab.diagnostics import CancelledError, ValidationError

from .harmonic_batch import Scores, _apply_slot, _slot_rows


@dataclass(frozen=True)
class _FrozenArray:
    data: bytes
    dtype: np.dtype
    shape: tuple

    @classmethod
    def capture(cls, array):
        a = np.ascontiguousarray(array)
        return cls(a.tobytes(), a.dtype, a.shape)

    def view(self):
        # A fresh ndarray header prevents shape changes from corrupting either
        # the canonical metadata or subsequent views of the same immutable data.
        return np.frombuffer(self.data, dtype=self.dtype).reshape(self.shape)


@dataclass(frozen=True, eq=False)
class Slot:
    ordinal: int
    block_start: int
    _indices: _FrozenArray
    _states: _FrozenArray
    _commands: _FrozenArray

    @property
    def indices(self):
        return self._indices.view()

    @property
    def states(self):
        return self._states.view()

    @property
    def commands(self):
        return self._commands.view()


class Group:
    def __init__(self, slots, stage, digest, score, batch, cancel):
        self._slots = tuple(slots)
        self._stage = stage
        self._digest = digest
        self._score = score
        self._batch = batch
        self._cancel = cancel
        self._cache = {}
        self._initial_hold_cache = None
        self._closed = False

    @property
    def slots(self):
        return self._slots

    @property
    def snapshot(self):
        return self._digest

    @property
    def stage(self):
        return self._stage

    def check(self):
        if self._closed:
            raise ValidationError("Grupo VI encerrado.")
        if self._cancel is not None and self._cancel():
            self.close()
            raise CancelledError("Busca VI cancelada.")

    def replay(self, slot):
        """Memoized host evaluation, bound to the original slot object."""
        self.check()
        if not any(slot is s for s in self.slots):
            self.close()
            raise ValidationError("Slot VI obsoleto.")
        success = False
        try:
            # Preserve original call order even when replay is requested out of order.
            for position, s in enumerate(self.slots):
                if s not in self._cache:
                    self.check()
                    if self.stage == "descent":
                        with np.errstate(over="ignore", invalid="ignore"):
                            result = self._batch.evaluate(self._score, s.states, s.commands)
                    elif self._initial_hold_cache is not None and self.stage == "initial":
                        request = self._initial_hold_cache.request(self._batch, s, position)
                        result = self._batch.evaluate(
                            self._score, s.states, s.commands, _hold_request=request
                        )
                    else:
                        result = self._batch.evaluate(self._score, s.states, s.commands)
                    self.check()
                    self._cache[s] = tuple(_FrozenArray.capture(a) for a in result)
                if s is slot:
                    scores = Scores(*(a.view() for a in self._cache[s]))
                    success = True
                    return scores
            raise AssertionError("unreachable")
        finally:
            if not success:
                self.close()

    def close(self):
        self._closed = True
        self._cache.clear()
        self._score = self._batch = None


def greedy_batch_steps(
    score, batch, x, lo, hi, nominal, steps, cancel, outputs, digest, *, mixed=None
):
    """Yield at most two immutable groups per block; consume original slots.

    The caller returns the same group identity to resume. Arbitrary hints are
    deliberately not a result channel. A later scientific gate may certify
    omitted slots; this implementation always replays the integral reference.
    """
    actions, values, gradients, admissible = outputs
    midpoint, half = hi / 2 + lo / 2, hi / 2 - lo / 2
    count = 0
    ordinal = 0
    for start in range(0, len(x), batch.width):
        states = x[start : start + batch.width]
        ids = np.arange(start, start + len(states))
        best_du = np.zeros((len(ids), len(lo)))
        seen = []

        def plan(candidates):
            nonlocal ordinal
            slots = []
            for u, enabled in candidates:
                if cancel is not None and cancel():
                    raise CancelledError("Busca VI cancelada.")
                rows = _slot_rows(u, enabled, seen)
                if rows.size:
                    slots.append(
                        Slot(
                            ordinal,
                            start,
                            _FrozenArray.capture(rows),
                            _FrozenArray.capture(states[rows]),
                            _FrozenArray.capture(u[rows]),
                        )
                    )
                    ordinal += 1
            return slots

        def stage(name, candidates):
            nonlocal count
            slots = plan(candidates)
            if not slots:
                return
            if mixed is None:
                group = Group(slots, name, digest, score, batch, cancel)
            else:
                from .webgpu_mp_stage import MixedGroup

                group = MixedGroup(
                    slots,
                    name,
                    digest,
                    score,
                    batch,
                    cancel,
                    mixed,
                    np.where(admissible[ids], values[ids], np.inf),
                )
            try:
                if (yield group) is not group:
                    raise ValidationError("Grupo VI obsoleto ou ausente.")
                group.check()
                if mixed is not None:
                    from .webgpu_mp_stage import MixedGroup

                    assert isinstance(group, MixedGroup)
                    decisions = group.decisions()
                    if decisions is not None:
                        group.check()
                        for rows, u, r in decisions:
                            _apply_slot(r, u, rows, ids, best_du, outputs)
                        count += sum(len(s.indices) for s in slots)
                        return
                for slot in slots:
                    rows = slot.indices
                    r = group.replay(slot)
                    group.check()
                    count += len(rows)
                    _apply_slot(r, slot.commands, rows, ids, best_du, outputs)
            finally:
                group.close()

        all_rows = np.ones(len(ids), dtype=bool)
        initial = np.broadcast_to(nominal, best_du.shape)
        candidates = [(initial, all_rows)]
        for j in range(len(lo)):
            for edge in (lo[j], hi[j]):
                candidate = initial.copy()
                candidate[:, j] = edge
                candidates.append((candidate, all_rows))
        yield from stage("initial", candidates)
        with np.errstate(over="ignore", invalid="ignore"):
            base = np.clip((actions[ids] - midpoint) / half, -1.0, 1.0)
            direction = -best_du * half
            scale = np.max(np.abs(direction), axis=1)
            active = admissible[ids] & np.isfinite(scale) & (scale > 0)
            candidates = []
            for step in steps:
                if step:
                    z = np.clip(
                        base + step * direction / np.where(active, scale, 1)[:, None], -1, 1
                    )
                    candidates.append((np.clip(midpoint + z * half, lo, hi), active))
        # Never keep a NumPy errstate context alive across suspension.
        yield from stage("descent", candidates)
    return count


def drive_steps(iterator):
    """Synchronous reference driver of the private continuation."""
    try:
        group = next(iterator)
        while True:
            group = iterator.send(group)
    except StopIteration as done:
        return done.value
    finally:
        iterator.close()
