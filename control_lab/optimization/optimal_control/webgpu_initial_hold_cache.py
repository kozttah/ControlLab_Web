"""Private, opt-in initial-slot hold reuse. No public engine or memory claim."""

import sys
from dataclasses import dataclass

import numpy as np

from .harmonic_batch import BatchObjective
from .meshless_model import MeshlessModel
from .reverse_gpi_tape import ReverseTape


def _bytes_graph(root):
    """Modeled retained Python/ndarray graph; not RSS or allocator peak."""
    seen = set()

    def visit(value):
        if id(value) in seen:
            return 0
        seen.add(id(value))
        size = sys.getsizeof(value)
        if isinstance(value, np.ndarray) and value.base is not None:
            size += visit(value.base)
        elif isinstance(value, (tuple, list)):
            size += sum(visit(v) for v in value)
        return size

    return visit(root)


def _array_key(a):
    return (a.dtype.str, a.shape, a.strides, a.tobytes())


def _static_key(batch):
    m = batch.model
    return (
        float(m.dt).hex(),
        m.substeps,
        tuple(
            _array_key(a)
            for a in (
                m.state_lower,
                m.state_upper,
                m.action_lower,
                m.action_upper,
                m.target_lower,
                m.target_upper,
            )
        ),
        tuple(batch.tape.symbols),
        tuple((op, a, b, float(c).hex(), active) for op, a, b, c, active in batch.tape.ops),
        tuple(batch.tape.outputs),
    )


INITIAL_HOLD_TRANSIENT_BUDGET = 2 * 1024**2


def _scratch_bound(n, nu, rows, ops, text_chars):
    # Modeled scratch: two physical key serializations, tuple/str/header
    # construction, mask copies and graph-accounting traversal. Reserve
    # 4096 bytes/op (four tapes, views/owners, tuple and set bookkeeping),
    # plus generous fixed and per-row/header allowances. Not an RSS bound.
    return (
        65536
        + 4096 * ops
        + 256 * rows
        + 4 * (8 * rows * (n + nu + 1) + 8 * (4 * n + 2 * nu))
        + 16 * text_chars
    )


def initial_hold_cache_transient_bytes(problem, width):
    """F1 reserves this separate modeled scratch plus retained/admission cap.

    Runtime also checks actual tape and rows before allocating keys. A source
    estimate cannot authorize reuse if the realized structure exceeds it.
    """
    if type(width) is not int or not 0 < width <= 512:
        return 0
    try:
        n, nu = len(problem.states), len(problem.actions)
        chars = sum(len(v.source) for v in problem.dynamics)
        names = sum(len(v.name) for v in (*problem.states, *problem.actions))
        bound = _scratch_bound(n, nu, width, chars, chars + names)
    except (AttributeError, TypeError, MemoryError):
        return 0
    return INITIAL_HOLD_TRANSIENT_BUDGET if bound <= INITIAL_HOLD_TRANSIENT_BUDGET else 0


def _eligible(batch):
    return (
        type(batch) is BatchObjective
        and type(batch.model) is MeshlessModel
        and type(batch.tape) is ReverseTape
        and batch.rust_context is None
        and batch.cost is None
        and batch.cost_tape is None
        and batch.model.substeps == 1
    )


def _scratch_fits(batch, rows):
    m = batch.model
    n, nu = len(m.state_lower), len(m.action_lower)
    if not 0 < rows <= 512 or (n, nu) not in {(6, 2), (12, 4), (20, 8)}:
        return False
    for a, size in (
        (m.state_lower, n),
        (m.state_upper, n),
        (m.target_lower, n),
        (m.target_upper, n),
        (m.action_lower, nu),
        (m.action_upper, nu),
    ):
        if not isinstance(a, np.ndarray) or a.dtype != np.float64 or a.shape != (size,):
            return False
    chars = sum(len(s) for s in batch.tape.symbols)
    return _scratch_bound(n, nu, rows, len(batch.tape.ops), chars) <= INITIAL_HOLD_TRANSIENT_BUDGET


def _slot_fits(batch, slot):
    rows = slot._indices.shape[0]
    n, nu = len(batch.model.state_lower), len(batch.model.action_lower)
    # _slot_rows uses np.flatnonzero, whose indices have native np.intp
    # width (32 bits in wasm32). Preserve their original bytes; the scratch
    # bound still conservatively reserves eight bytes per index.
    return _scratch_fits(batch, rows) and all(
        a.shape == shape
        and a.dtype == dtype
        and len(a.data) == dtype.itemsize * int(np.prod(shape))
        for a, shape, dtype in (
            (slot._indices, (rows,), np.dtype(np.intp)),
            (slot._states, (rows, n), np.dtype("float64")),
            (slot._commands, (rows, nu), np.dtype("float64")),
        )
    )


def _key_matches(array, key):
    return (
        array.dtype.str == key[0]
        and array.shape == key[1]
        and array.strides == key[2]
        and array.nbytes == len(key[3])
        and _array_key(array) == key
    )


def _freeze(value):
    """Freeze retained containers/arrays in place, preserving dtype/layout."""
    if isinstance(value, np.ndarray):
        value.flags.writeable = False
        owner = value.base
        while isinstance(owner, np.ndarray):
            owner.flags.writeable = False
            owner = owner.base
        # Expose a non-owning read-only view. A direct attempt to toggle
        # writeability on the returned view fails while its owner is frozen.
        view = value.view()
        view.flags.writeable = False
        return view
    if isinstance(value, (tuple, list)):
        return tuple(_freeze(v) for v in value)
    return value


@dataclass
class InitialHoldCache:
    """Session-owned bounded retention; caller must reserve this modeled cap."""

    cap: int
    hits: int = 0
    misses: int = 0
    refusals: int = 0
    skipped_rows: int = 0
    retained_bytes: int = 0
    peak_bytes: int = 0

    def __post_init__(self):
        if type(self.cap) is not int or self.cap < 0:
            raise ValueError("Limite privado de cache inválido.")
        self._entries = {}
        self._model = None
        self._generation = 0
        self._closed = False

    def _invalidate(self):
        self._entries.clear()
        self.retained_bytes = 0
        self._model = None
        self._generation += 1

    def request(self, batch, slot, position):
        if self._closed or not self.cap:
            return None
        if not _eligible(batch):
            self._invalidate()
            return None
        m = batch.model
        # Exact bytes and model identity, not hash-only keys. Global ordinal
        # is intentionally not a key: previous descent can change its offset.
        # The original Slot and its logical ordinal remain untouched.
        try:
            if not _slot_fits(batch, slot):
                self._invalidate()
                self.refusals += 1
                return None
            static = _static_key(batch)
            prior = next(iter(self._entries), None)
            if m is not self._model or (prior is not None and prior[5] != static):
                self._invalidate()
            self._model = m
            key = (
                slot.block_start,
                position,
                _array_key(slot.indices),
                _array_key(slot.states),
                _array_key(slot.commands),
                static,
            )
            return _HoldRequest(self, batch, key)
        except MemoryError:
            self._invalidate()
            self.refusals += 1
            return None

    def close(self):
        self._invalidate()
        self._closed = True


class _HoldRequest:
    def __init__(self, cache, batch, key):
        self.cache, self.batch, self.key = cache, batch, key
        self._staged = None
        self._hit = False
        self._used = False
        self._generation = cache._generation
        self._refused = False

    def _refuse(self):
        if not self._refused:
            self.cache.refusals += 1
            self._refused = True

    def hold(self, x, u):
        c = self.cache
        self.batch.check()
        if self._used:
            self._hit = False
            self._refuse()
            return self.batch.hold(x, u, reverse=True)
        self._used = True
        try:
            generation_ok = not c._closed and self._generation == c._generation
            static_ok = (
                generation_ok
                and _eligible(self.batch)
                and self.batch.model is c._model
                and _scratch_fits(self.batch, len(x))
                and _static_key(self.batch) == self.key[5]
            )
            if generation_ok and not static_ok:
                c._invalidate()
            matches = static_ok and _key_matches(x, self.key[3]) and _key_matches(u, self.key[4])
            if matches and self.key in c._entries:
                y, g, ok, data = c._entries[self.key][0]
                writable = ok.copy()
                self.batch.check()
                self._hit = True
                c.hits += 1
                c.skipped_rows += len(x)
                return y, g, writable, data
        except MemoryError:
            c._invalidate()
            matches = False
        if not matches:
            self._refuse()
            return self.batch.hold(x, u, reverse=True)
        c.misses += 1
        y, g, ok, data = self.batch.hold(x, u, reverse=True)
        # Score mutates ok in place. Retain the pristine forward mask.
        # Original hold already allocated the data. Refuse retention before
        # allocating the mask copy when its modeled size cannot fit.
        try:
            estimated = _bytes_graph((self.key, (y, g, ok, data))) + 1024
            if estimated <= c.cap - c.retained_bytes:
                self._staged = (y, g, ok.copy(), data)
            else:
                self._refuse()
        except MemoryError:
            self._refuse()
        return y, g, ok, data

    def finish(self, success):
        c = self.cache
        try:
            generation_ok = not c._closed and self._generation == c._generation
            static_ok = (
                generation_ok
                and _eligible(self.batch)
                and self.batch.model is c._model
                and _scratch_fits(self.batch, self.key[3][1][0])
                and _static_key(self.batch) == self.key[5]
            )
            if generation_ok and not static_ok:
                c._invalidate()
            if not static_ok:
                self._refuse()
            elif not success:
                # Current critic can trigger original whole-slot scalar
                # fallback. Do not retain the aborted entry.
                if self._hit:
                    entry = c._entries.pop(self.key, None)
                    if entry is not None:
                        c.retained_bytes -= entry[1]
            elif self._staged is not None:
                size = _bytes_graph((self.key, self._staged)) + 1024
                if size <= c.cap - c.retained_bytes:
                    retained = _freeze(self._staged)
                    size = _bytes_graph((self.key, retained)) + 1024
                    if size <= c.cap - c.retained_bytes:
                        total = c.retained_bytes + size
                        peak = max(c.peak_bytes, total)
                        c._entries[self.key] = (retained, size)
                        c.retained_bytes = total
                        c.peak_bytes = peak
                    else:
                        self._refuse()
                else:
                    self._refuse()
        except MemoryError:
            c._invalidate()
            self._refuse()
        self._staged = None
