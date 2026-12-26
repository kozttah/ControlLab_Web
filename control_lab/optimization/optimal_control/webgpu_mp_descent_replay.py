"""Private, bounded FP64 scalar-equivalent descent replay (MP17 only)."""

from __future__ import annotations

import hashlib
import struct
from weakref import ReferenceType
from dataclasses import dataclass, asdict

import numpy as np

from control_lab.core.meshless import (
    MeshlessProblem,
    harmonic_batch_size,
    harmonic_tape_bytes_per_row,
)
from control_lab.diagnostics import ValidationError

from .harmonic_batch import BatchObjective
from .meshless_gpi import Network
from .meshless_model import MeshlessModel
from .reverse_gpi_rk4 import AdjointResult
from .reverse_gpi_tape import ReverseTape

_DYNAMICS = (
    "-0.09*ev+0.65*a-0.039*q-0.981*pitch+0.00975*de+0.5656*dp",
    "-0.64*ev-11*a+5.915*q-1.3325*de+0.2352*dp",
    "-0.24615385*ev-16.769231*a-4.1*q-9.05*de+1.5593846*dp",
    "6.5*q",
    "(18+0.5*rv+ev)*sin(0.1*(pitch-a))/8",
    "0",
)
_SYMBOLS = ("ev", "a", "q", "pitch", "eh", "rv", "de", "dp")
_TAPE_HASH = "8acf40eba04067bc3d248f94a777f83672790c416cd60f9b0ba22d7d14863451"
_WIDTH = 131
_BYTES_PER_ROW = 64_000
_TAPE_BUDGET = _WIDTH * _BYTES_PER_ROW
# Two complete flat-array identities (2*393*(8*8+2*8) <= 64k);
# masks/indices/row roster <=32k; bounded identity/container bookkeeping <=32k.
# No overlap with original full-slot tape. Extra per-lane reserve below includes
# input gathers, result arrays, object headers, copies and temporary masks.
_FIXED = 128_000
_MAX_LANES = 64
_PARAM_SHAPES = ((6, 14), (14,), (14, 14), (14,), (14, 1), (1,))
_DTYPE = np.dtype(np.float64)
_BOUNDARY = 1e-4


@dataclass
class DescentReplayMetrics:
    chunks: int = 0
    attempted: int = 0
    tape_rows: int = 0
    precomputed: int = 0
    consumed: int = 0
    consumed_unique: int = 0
    discarded: int = 0
    invalid_or_refused: int = 0
    invalid_lanes: int = 0
    refused_lanes: int = 0
    scalar_requests: int = 0
    refusals: int = 0
    peak_modeled_bytes: int = 0
    active_modeled_bytes: int = 0
    max_raw_lanes: int = 0

    def snapshot(self):
        return asdict(self)


def scratch_plan(cap, slots):
    """Reuse only the already admitted, otherwise idle, reference tape allowance.

    K*B tape, K*B extra per-lane allowance, one B scalar fallback and fixed
    group accounting. Refusal is OFF, not a transport or cache reservation.
    """
    if type(cap) is not int or cap <= 0 or type(slots) is not int or not 1 <= slots <= 3:
        return None
    # Reject conflicting/unproven grants, do not silently reinterpret them.
    if cap > _TAPE_BUDGET:
        return None
    k = min(_MAX_LANES, (cap - _FIXED - _BYTES_PER_ROW) // (2 * _BYTES_PER_ROW))
    if k < slots:
        return None
    return k, k // slots, _FIXED + (2 * k + 1) * _BYTES_PER_ROW


def _f64(a, shape):
    return (
        type(a) is np.ndarray
        and a.shape == shape
        and a.dtype == _DTYPE
        and a.flags.c_contiguous
        and np.isfinite(a).all()
    )


def _identity(batch):
    """Exact bounded model/tape/critic identity; never infer eligibility from shape."""
    if type(batch) is not BatchObjective:
        return None
    m, t, net = batch.model, batch.tape, batch.network
    if type(m) is not MeshlessModel or type(t) is not ReverseTape or type(net) is not Network:
        return None
    source = getattr(m.problem, "source", m.problem)
    if (
        type(source) is not MeshlessProblem
        or not np.little_endian
        or source.actor_loss is None
        or source.nominal_action != (0.0, 0.0)
        or len(source.dynamics) != 6
        or len(source.states) != 6
        or len(source.actions) != 2
        or getattr(source, "training_method", None) != "harmonic_vi"
        or getattr(source, "use_gauss_newton", None) is not False
        or getattr(source, "terminal_lqr", None) is not None
        or getattr(source, "cost", None) is not None
        or batch.cost is not None
        or batch.cost_tape is not None
        or batch.rust_context is not None
        or m.dt != 0.18
        or m.substeps != 1
        or batch.n != 6
        or batch.width != _WIDTH
        or len(t.ops) != 70
        or t.symbols != _SYMBOLS
        or tuple(e.source for e in source.dynamics) != _DYNAMICS
        or tuple(v.name for v in (*source.states, *source.actions)) != _SYMBOLS
        or harmonic_tape_bytes_per_row(source) != _BYTES_PER_ROW
        or harmonic_batch_size(source) != _WIDTH
        or max(source.training.points, source.training.validation_points) < _WIDTH
        or net.actor
        or len(net.params) != len(_PARAM_SHAPES)
        or any(
            not _f64(p, shape) or p.flags.writeable
            for p, shape in zip(net.params, _PARAM_SHAPES, strict=True)
        )
        # Instance overrides would invalidate the equivalence witness.
        or any(k in vars(t) for k in ("forward", "backward"))
        or any(k in vars(net) for k in ("forward", "input_gradient"))
        or any(k in vars(m) for k in ("normalize_state", "contains_target", "_inside"))
    ):
        return None
    box = (
        (m.state_lower, (-1.0,) * 6),
        (m.state_upper, (1.0,) * 6),
        (m.action_lower, (-1.0,) * 2),
        (m.action_upper, (1.0,) * 2),
        (m.target_lower, (-0.18, -0.27, -0.36, -0.34, -0.14, -1.0)),
        (m.target_upper, (0.18, 0.27, 0.36, 0.34, 0.14, 1.0)),
        (m._xc, (0.0,) * 6),
        (m._xs, (1.0,) * 6),
        (batch.scale, (1.0,) * 6),
    )
    if any(
        not _f64(a, (len(v),)) or a.tobytes() != np.asarray(v, dtype=_DTYPE).tobytes()
        for a, v in box
    ):
        return None
    if (
        hashlib.sha256(repr((tuple(t.ops), t.outputs, t.symbols)).encode()).hexdigest()
        != _TAPE_HASH
    ):
        return None
    # Hash the same frozen critic bytes without allocating an independent network.
    h = hashlib.sha256(b"ControlLab frozen harmonic critic v1\0")
    h.update(struct.pack("<Q", len(net.params)))
    for p in net.params:
        h.update(struct.pack("<Q", p.ndim))
        for d in p.shape:
            h.update(struct.pack("<Q", d))
        h.update(p.tobytes())
    return h.hexdigest()


def _score_block(batch, x, u, metrics):
    """Return detached results for strictly interior, valid lanes only.

    Invalid or ambiguous physical lanes are absent, hence scalar replay.
    Operation order follows scalar harmonic_hold_vjp. In particular all
    transcendental calls, critic GEMV and Python-float composition stay scalar.
    """
    m, tape = batch.model, batch.tape
    if (
        type(x) is not np.ndarray
        or type(u) is not np.ndarray
        or x.ndim != 2
        or not 0 < len(x) <= _MAX_LANES
        or x.shape != (len(x), 6)
        or u.shape != (len(x), 2)
        or x.dtype != _DTYPE
        or u.dtype != _DTYPE
        or not x.flags.c_contiguous
        or not u.flags.c_contiguous
    ):
        return {}
    inside = ((m.state_lower <= x) & (x <= m.state_upper)).all(1)
    legal = ((m.action_lower <= u) & (u <= m.action_upper)).all(1)
    term = ((m.target_lower <= x) & (x <= m.target_upper)).all(1)
    eligible = inside & legal & ~term & np.isfinite(x).all(1) & np.isfinite(u).all(1)
    ids = np.flatnonzero(eligible)
    if not len(ids):
        return {}
    x, u = x[ids], u[ids]
    ok = np.ones(len(x), dtype=bool)
    # Do not authorize a batched value on any RK4 stage near a physical
    # decision boundary. Target contact is sampled only at endpoints.
    margin = np.ones(len(x), dtype=bool)

    def f(z):
        ok[:] &= ((m.state_lower <= z) & (z <= m.state_upper)).all(1)
        margin[:] &= (
            (np.abs(z - m.state_lower) > _BOUNDARY) & (np.abs(z - m.state_upper) > _BOUNDARY)
        ).all(1)
        batch.check()
        return tape.forward(np.column_stack((np.where(ok[:, None], z, x), u)), _scalar_sin=True)

    h = m.dt
    metrics.tape_rows += len(x)
    k1, s1 = f(x)
    k2, s2 = f(x + h / 2 * k1)
    k3, s3 = f(x + h / 2 * k2)
    k4, s4 = f(x + h * k3)
    y = x + h * (k1 / 6 + k2 / 3 + k3 / 3 + k4 / 6)
    ok &= ((m.state_lower <= y) & (y <= m.state_upper)).all(1)
    margin &= (
        (np.abs(y - m.state_lower) > _BOUNDARY) & (np.abs(y - m.state_upper) > _BOUNDARY)
    ).all(1)
    # Include both sampled target predicates; all target hits use the scalar oracle.
    for z in (x, y):
        margin &= (
            (np.abs(z - m.target_lower) > _BOUNDARY) & (np.abs(z - m.target_upper) > _BOUNDARY)
        ).all(1)
    hit = ((m.target_lower <= y) & (y <= m.target_upper)).all(1)
    ok &= ~hit & margin & np.isfinite(y).all(1)
    y = np.where(ok[:, None], y, x)

    # Shape is deliberately one GEMV per row, not one GEMM for the block.
    comps = []
    grads = []
    for i, z in enumerate(y):
        batch.check()
        if not ok[i]:
            comps.append((0.0, 0.0, 1.0))
            grads.append(np.zeros(6))
            continue
        w, dw = batch.network.input_gradient(m.normalize_state(z))
        dw = dw / batch.scale
        if not 0 <= w <= 1 or dw.shape != (6,) or not np.isfinite(dw).all():
            ok[i] = False
            comps.append((0.0, 0.0, 1.0))
            grads.append(np.zeros(6))
            continue
        # Exactly the original Python float operation order for unit cost.
        g = h * (1.0 / 2 + 1.0 / 2)
        inv = 1 / (1 + g * (1 - w))
        weight = ((1 - w) * inv) ** 2 * (h / 2)
        comps.append((inv**2, weight, (w + g * (1 - w)) * inv))
        grads.append(dw)
    c = np.asarray(comps)
    # The explicit zero terms preserve scalar operation order/sign of zero.
    x0 = x1 = np.zeros_like(x)
    u0 = u1 = np.zeros_like(u)
    lam = np.asarray(grads) * c[:, 0, None] + c[:, 1, None] * x1
    du = c[:, 1, None] * (u0 + u1)
    batch.check()
    q4 = tape.backward(s4, h / 6 * lam, _scalar_sin=True)
    q3 = tape.backward(s3, h / 3 * lam + h * q4[:, :6], _scalar_sin=True)
    q2 = tape.backward(s2, h / 3 * lam + h / 2 * q3[:, :6], _scalar_sin=True)
    q1 = tape.backward(s1, h / 6 * lam + h / 2 * q2[:, :6], _scalar_sin=True)
    total = q1 + q2 + q3 + q4
    lam = lam + total[:, :6]
    du += total[:, 6:]
    dx = lam + c[:, 1, None] * x0
    ok &= np.isfinite(dx).all(1) & np.isfinite(du).all(1)
    return {
        int(i): AdjointResult(y[j].copy(), float(c[j, 2]), dx[j].copy(), du[j].copy(), True, False)
        for j, i in enumerate(ids)
        if ok[j]
    }


class DescentReplay:
    """Lazy consecutive-row block; never retain tape or storage across blocks."""

    def __init__(self, group, cap, metrics):
        self.group = group
        self.metrics = metrics
        self.plan = scratch_plan(cap, len(group.slots))
        self.cache = {}
        self.used = set()
        self.block = None
        self.identity = None
        self.arrays = None
        self.closed = False
        self.rows = None
        self.array_shapes = None
        self.objects = None
        self._reserved = False
        if metrics.active_modeled_bytes:
            self.closed = True
            return
        if self.plan is None or group.stage != "descent" or not group._supported:
            self.close()
            return
        b = group._batch
        if (
            type(group._rows) is not np.ndarray
            or group._rows.ndim != 1
            or type(group._ordinals) is not np.ndarray
            or not self._trusted_score()
        ):
            self.close()
            return
        n = len(group._rows)
        if (
            n > 3 * _WIDTH
            or not _f64(group._x, (n, 6))
            or not _f64(group._u, (n, 2))
            or group._rows.dtype != np.dtype(np.intp)
            or group._ordinals.dtype != np.dtype(np.int64)
            or group._rows.shape != (n,)
            or group._ordinals.shape != (n,)
            or not group._rows.flags.c_contiguous
            or not group._ordinals.flags.c_contiguous
            or not 0 < n
            or np.any(group._rows < 0)
            or np.any(group._rows >= _WIDTH)
            or getattr(group._score, "batch", None) is not b
        ):
            self.close()
            return
        self.identity = _identity(b)
        if self.identity is None or self.identity != group.snapshot:
            self.close()
            return
        # Immutable snapshots of only the bounded flat arrays. Use bytes-backed
        # views, and check unchanged actual arrays before authorizing a value.
        self.objects = (b, b.model, b.tape, b.network, b.model.problem, group._score)
        physical = (group._x, group._u, group._rows, group._ordinals)
        self.arrays = tuple(a.tobytes() for a in physical)
        self.array_shapes = tuple((a.shape, a.dtype) for a in physical)
        rows, counts = np.unique(group._rows, return_counts=True)
        if np.any(counts > len(group.slots)):
            self.close()
            return
        self.rows = rows
        self._reserved = True
        self.metrics.active_modeled_bytes = _FIXED
        self.metrics.peak_modeled_bytes = max(self.metrics.peak_modeled_bytes, _FIXED)

    def _trusted_score(self):
        witness = self.group._counts._descent_replay_oracle
        return isinstance(witness, ReferenceType) and witness() is self.group._score

    def _matches(self):
        g = self.group
        return (
            not self.closed
            and self.identity is not None
            and self.arrays is not None
            and self.identity == g.snapshot
            and self._trusted_score()
            and self.objects is not None
            and g._batch is self.objects[0]
            and g._batch.model is self.objects[1]
            and g._batch.tape is self.objects[2]
            and g._batch.network is self.objects[3]
            and g._batch.model.problem is self.objects[4]
            and g._score is self.objects[5]
            and self.identity == _identity(g._batch)
            and getattr(g._score, "batch", None) is g._batch
            and self.array_shapes is not None
            and all(
                type(a) is np.ndarray
                and a.shape == shape
                and a.dtype == dtype
                and a.flags.c_contiguous
                for (shape, dtype), a in zip(
                    self.array_shapes, (g._x, g._u, g._rows, g._ordinals), strict=True
                )
            )
            and all(
                old == a.tobytes()
                for old, a in zip(self.arrays, (g._x, g._u, g._rows, g._ordinals), strict=True)
            )
        )

    def _clear(self):
        self.metrics.discarded += len(self.cache) - len(self.used)
        self.cache.clear()
        self.used.clear()
        self.block = None
        if self._reserved:
            self.metrics.active_modeled_bytes = _FIXED if self.arrays is not None else 0

    def close(self):
        self._clear()
        self.arrays = None
        self.array_shapes = None
        self.objects = None
        self.rows = None
        self.identity = None
        if self._reserved:
            self.metrics.active_modeled_bytes = 0
        self._reserved = False
        self.closed = True

    def get(self, i):
        try:
            return self._get(i)
        except MemoryError:
            self.close()
            self.metrics.refusals += 1
            self.metrics.scalar_requests += 1
            return None

    def _get(self, i):
        """An absent value is never an approximation; execute the original scalar."""
        g = self.group
        g.check()
        if not self._matches():
            self.close()
            self.metrics.scalar_requests += 1
            return None
        assert self.plan is not None and self.rows is not None
        k, per_block, estimate = self.plan
        position = int(np.searchsorted(self.rows, g._rows[i]))
        block = position // per_block
        if block != self.block:
            self._clear()
            lanes = np.flatnonzero(
                np.isin(g._rows, self.rows[block * per_block : (block + 1) * per_block])
            )
            if not 0 < len(lanes) <= k:
                self.close()
                self.metrics.refusals += 1
                self.metrics.scalar_requests += 1
                return None
            self.block = block
            stats = self.metrics
            stats.chunks += 1
            stats.attempted += len(lanes)
            stats.max_raw_lanes = max(stats.max_raw_lanes, len(lanes))
            stats.active_modeled_bytes = estimate
            stats.peak_modeled_bytes = max(stats.peak_modeled_bytes, estimate)
            success = False
            try:
                local = _score_block(g._batch, g._x[lanes], g._u[lanes], stats)
                self.cache = {int(lanes[j]): result for j, result in local.items()}
                success = True
            except (ValidationError, ArithmeticError, ValueError, MemoryError):
                # Only numerical/optional allocation failures force scalar.
                # ResourceLimitError and CancelledError propagate unchanged.
                self.cache = {}
                stats.refusals += 1
            finally:
                stats.precomputed += len(self.cache)
                lost = len(lanes) - len(self.cache)
                stats.invalid_or_refused += lost
                if success:
                    stats.invalid_lanes += lost
                else:
                    stats.refused_lanes += lost
            g.check()
        result = self.cache.get(int(i))
        if result is None:
            self.metrics.scalar_requests += 1
            return None
        g.check()
        if not self._matches():
            self.close()
            self.metrics.scalar_requests += 1
            return None
        # No slice of a multirow batch is retained by a selected decision.
        out = AdjointResult(
            result.successor.copy(),
            result.value,
            result.dx.copy(),
            result.du.copy(),
            result.valid,
            result.terminal,
        )
        self.metrics.consumed += 1
        if i not in self.used:
            self.used.add(i)
            self.metrics.consumed_unique += 1
        return out
