"""Private MP-01 experimental teacher stage. No numerical certificate or GPU claim."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from control_lab.core.optimal_rust_contract import OPCODE_TO_ID, compile_expression_graph
from control_lab.diagnostics import ValidationError

from .harmonic_batch import Scores
from .webgpu_mp_descent_replay import DescentReplay, DescentReplayMetrics
from .webgpu_batch_continuation import Group, _FrozenArray

# ADR-WG-P13-MP: frozen prospective heuristic, not an enclosure.
BOUNDARY = 1e-4
GAP = 5e-4
G_ERROR = 1e-6
W_ERROR = 2e-5
SCORE_ERROR = 1e-4
ENDPOINT_ERROR = 1e-4


# Private diagnostic roster. Fixed cardinality: no row, action, or sample keys.
_MP_STAGES = ("initial", "descent")
_MP_COUNT_FIELDS = (
    "proposed",
    "observed",
    "winner_replays",
    "row_replays",
    "group_replays",
    "groups",
    "row_fallbacks",
    "group_fallbacks",
)
_MP_ROW_REASONS = ("nonfinite", "no_proposal", "boundary", "near_tie", "discrepancy")
_MP_GROUP_REASONS = (
    "unsupported",
    "unavailable",
    "invalid_observation",
    "invalid_composition",
    "invalid_scores",
    "unresolved_row",
)


def _empty_stage_counts():
    return {
        stage: {
            "counts": dict.fromkeys(_MP_COUNT_FIELDS, 0),
            "row_reasons": dict.fromkeys(_MP_ROW_REASONS, 0),
            "group_reasons": dict.fromkeys(_MP_GROUP_REASONS, 0),
            "group_reason_rows": dict.fromkeys(_MP_GROUP_REASONS, 0),
        }
        for stage in _MP_STAGES
    }


@dataclass
class MPCounts:
    proposed: int = 0
    observed: int = 0
    winner_replays: int = 0
    row_replays: int = 0
    group_replays: int = 0
    groups: int = 0
    row_fallbacks: int = 0
    group_fallbacks: int = 0
    reasons: dict[str, int] = field(default_factory=dict)

    # Private observer only, not included in the RPC/provenance schema.
    _stage_counts: dict = field(default_factory=_empty_stage_counts, repr=False)
    _initial_hold_cache: object = field(default=None, init=False, repr=False, compare=False)
    _descent_replay_scratch_bytes: int = field(default=0, init=False, repr=False, compare=False)
    _descent_replay_oracle: object = field(default=None, init=False, repr=False, compare=False)
    _descent_metrics: DescentReplayMetrics = field(default_factory=DescentReplayMetrics, repr=False)

    def descent_replay_telemetry(self):
        """Separate logical MP replay from actual private block work."""
        return self._descent_metrics.snapshot()

    def stage_add(self, stage, field, amount):
        self._stage_counts[stage]["counts"][field] += int(amount)

    def stage_reason(self, stage, scope, reason, group_rows=0):
        self._stage_counts[stage][scope + "_reasons"][reason] += 1
        if scope == "group":
            self._stage_counts[stage]["group_reason_rows"][reason] += int(group_rows)

    def replay_telemetry(self):
        """Detached bounded snapshot; teacher is cumulative across both stages.

        Counts denote requests (as legacy MPCounts), not completed numerical
        evaluations when a group is interrupted. Compare snapshots around a
        completed teacher to get that invocation's totals without new hooks.
        """
        stages = {
            stage: {k: dict(v) for k, v in metrics.items()}
            for stage, metrics in self._stage_counts.items()
        }
        teacher = {
            k: {reason: sum(stages[stage][k][reason] for stage in _MP_STAGES) for reason in v}
            for k, v in stages["initial"].items()
        }
        if any(teacher["counts"][k] != getattr(self, k) for k in _MP_COUNT_FIELDS):
            raise ValidationError("Telemetria MP: totais inconsistentes.")
        reasons = {
            k: teacher[scope + "_reasons"][k]
            for scope, roster in (("row", _MP_ROW_REASONS), ("group", _MP_GROUP_REASONS))
            for k in roster
        }
        if {k: v for k, v in reasons.items() if v} != self.reasons:
            raise ValidationError("Telemetria MP: motivos inconsistentes.")
        for metrics in (*stages.values(), teacher):
            c = metrics["counts"]
            if (
                sum(metrics["row_reasons"].values()) != c["row_fallbacks"]
                or sum(metrics["group_reasons"].values()) != c["group_fallbacks"]
                or sum(metrics["group_reason_rows"].values()) != c["group_replays"]
            ):
                raise ValidationError("Telemetria MP: replay inconsistente.")
        return {**stages, "teacher": teacher}

    def reason(self, reason):
        self.reasons[reason] = self.reasons.get(reason, 0) + 1

    @property
    def avoided(self):
        return self.proposed - self.winner_replays - self.row_replays - self.group_replays


def flatten_slots(slots):
    return (
        np.concatenate([s.states for s in slots]),
        np.concatenate([s.commands for s in slots]),
        np.concatenate([s.indices for s in slots]),
        np.concatenate([np.full(len(s.indices), s.ordinal, dtype=np.int64) for s in slots]),
    )


def _owned(a):
    return _FrozenArray.capture(a).view()


class MixedGroup(Group):
    """One experimental stage; only original slots retained for exact fallback.

    The F1 session must bind observations to this group identity. The F6
    receiver still checks structure and uses f64 for all selected decisions.
    """

    def __init__(self, slots, stage, digest, score, batch, cancel, counts, incumbent):
        super().__init__(slots, stage, digest, score, batch, cancel)
        self._x, self._u, self._rows, self._ordinals = flatten_slots(slots)
        self._incumbent = _owned(incumbent)
        self._counts = counts
        self._counts.proposed += len(self._rows)
        self._counts.groups += 1
        self._counts.stage_add(self.stage, "proposed", len(self._rows))
        self._counts.stage_add(self.stage, "groups", 1)
        self._observation = None
        self._resumed = False
        self._reason = "unavailable"
        # Immutable evidence of accepted winner rows, no claim of GPU execution.
        self.choices = ()
        self._replay_indices: list[int] = []
        self.group_replayed = False
        self._descent_replay = None
        self._supported = self._support()
        self._initial_hold_cache = counts._initial_hold_cache if self._supported else None
        self._reason = "unsupported" if not self._supported else self._reason

    def _support(self):
        b = self._batch
        m = b.model
        n, nu = self._x.shape[1], self._u.shape[1]
        p = b.network.params
        if (
            (n, nu) not in {(6, 2), (12, 4), (20, 8)}
            or m.substeps != 1
            or [v.shape for v in p] != [(n, 14), (14,), (14, 14), (14,), (14, 1), (1,)]
            or not 0 < m.dt <= 1
            or b.cost is not None
            or b.rust_context is not None
            or np.any(m.state_lower < -1)
            or np.any(m.state_upper > 1)
            or np.any(m.state_upper - m.state_lower < 1e-3)
            or np.any(m.action_lower < -1)
            or np.any(m.action_upper > 1)
        ):
            return False
        for op, _, v, c, _ in b.tape.ops:
            if OPCODE_TO_ID[op] not in {0, 1, 2, 3, 4, 5, 6, 7, 9}:
                return False
            if op == "/" and (b.tape.ops[v][0] != "const" or b.tape.ops[v][3] == 0):
                return False
            if not np.isfinite(c):
                return False
        arrays = [self._x, self._u, *p]
        with np.errstate(over="ignore", invalid="ignore"):
            return all(np.isfinite(np.asarray(a, dtype=np.float32)).all() for a in arrays)

    def export_descriptor(self):
        self.check()
        if not self._supported:
            return None
        b = self._batch
        m = b.model
        source = getattr(m.problem, "source", m.problem)
        ir = compile_expression_graph(source.dynamics, b.tape.symbols)
        return dict(
            stage=self.stage,
            critic_hash=self.snapshot,
            block=int(self.slots[0].block_start),
            row_ids=_owned(self._rows.astype(np.uint32)),
            slot_ordinals=_owned(self._ordinals.astype(np.uint32)),
            states=_owned(self._x.astype(np.float32)),
            commands=_owned(self._u.astype(np.float32)),
            model=dict(
                ir=ir,
                dt=m.dt,
                substeps=m.substeps,
                state_lower=_owned(m.state_lower.astype(np.float32)),
                state_upper=_owned(m.state_upper.astype(np.float32)),
                action_lower=_owned(m.action_lower.astype(np.float32)),
                action_upper=_owned(m.action_upper.astype(np.float32)),
                target_lower=_owned(m.target_lower.astype(np.float32)),
                target_upper=_owned(m.target_upper.astype(np.float32)),
                center=_owned((m.state_lower * 0.5 + m.state_upper * 0.5).astype(np.float32)),
                scale=_owned((m.state_upper * 0.5 - m.state_lower * 0.5).astype(np.float32)),
                params=tuple(_owned(p.astype(np.float32)) for p in b.network.params),
            ),
        )

    def resume(self, observation):
        """Copy observation exactly once; no application until generator resumes."""
        self.check()
        if self._resumed:
            self.close()
            raise ValidationError("Observação MP duplicada.")
        self._resumed = True
        if observation is None or not self._supported:
            self._reason = "unsupported" if not self._supported else "unavailable"
            return
        try:
            r = np.asarray(observation)
            n, nx = self._x.shape
            if (
                r.shape != (n, 8 + nx)
                or r.dtype != np.float32
                or not np.array_equal(r[:, 5], np.arange(n))
                or not np.isin(r[:, 3:5], [0, 1]).all()
            ):
                self._reason = "invalid_observation"
                return
            self._observation = _owned(r)
            self._counts.observed += n
            self._counts.stage_add(self.stage, "observed", n)
        except (ValueError, TypeError, OverflowError):
            self._reason = "invalid_observation"

    @staticmethod
    def _valid(result):
        return (
            result.valid
            and np.isfinite(result.value)
            and 0 <= result.value <= 1
            and np.isfinite(result.dx).all()
            and np.isfinite(result.du).all()
        )

    @property
    def replay_indices(self):
        """Actual requested scalar f64 candidate rows (duplicates retained)."""
        return tuple(self._replay_indices)

    def _score_at(self, i, row_replay):
        self.check()
        self._replay_indices.append(int(i))
        if row_replay:
            self._counts.row_replays += 1
            self._counts.stage_add(self.stage, "row_replays", 1)
        else:
            self._counts.winner_replays += 1
            self._counts.stage_add(self.stage, "winner_replays", 1)
        result = None
        if self._descent_replay is not None:
            result = self._descent_replay.get(i)
        if result is None:
            result = self._score(self._x[i], self._u[i])
        self.check()
        return result

    def _recheck(self, i, result):
        m = self._batch.model
        r = self._observation[i]
        if not self._valid(result) or bool(result.terminal) != m.contains_target(result.successor):
            return False
        if m.contains_target(self._x[i]):
            return False
        g = m.dt
        w = (
            0.0
            if result.terminal
            else self._batch.network.input_gradient(m.normalize_state(result.successor))[0]
        )
        return bool(
            np.isfinite(w)
            and abs(float(r[6]) - g) <= G_ERROR * max(1, abs(g))
            and abs(float(r[7]) - w) <= W_ERROR
            and abs(float(r[0]) - result.value) <= SCORE_ERROR
            and np.max(np.abs(m.normalize_state(r[8:]) - m.normalize_state(result.successor)))
            <= ENDPOINT_ERROR
            and bool(np.all((r[8:] >= m.target_lower) & (r[8:] <= m.target_upper)))
            == result.terminal
        )

    def decisions(self):
        """Keep the optional block lifetime inside the original decision barrier."""
        self.check()
        try:
            return self._decisions()
        finally:
            if self._descent_replay is not None:
                self._descent_replay.close()
                self._descent_replay = None

    def _decisions(self):
        """Return selected rows, or None to demand original full-group replay.

        All selections are staged prior to committing any outputs. No
        approximate GPU value is ever a Bellman regression target.
        """
        self.check()
        if self._observation is None:
            return self._fallback_group(self._reason)
        r = self._observation
        selected = []
        valid_obs = (r[:, 3] == 1) & (r[:, 4] == 1) & np.isfinite(r).all(1)
        if np.any(valid_obs & ((r[:, 6] <= 0) | (r[:, 7] < 0) | (r[:, 7] > 1))):
            return self._fallback_group("invalid_composition")
        if self.stage == "descent" and self._counts._descent_replay_scratch_bytes:
            # No working storage is created unless the MP observation and
            # model/shape/memory witnesses all qualify. The original numerical
            # guard path below remains authoritative.
            if self._observation is not None:
                try:
                    self._descent_replay = DescentReplay(
                        self,
                        self._counts._descent_replay_scratch_bytes,
                        self._counts._descent_metrics,
                    )
                    if self._descent_replay.closed:
                        self._counts._descent_metrics.refusals += 1
                except MemoryError:
                    self._descent_replay = None
                    self._counts._descent_metrics.refusals += 1
                    self._counts._descent_metrics.active_modeled_bytes = 0
        rows = self._rows
        m = self._batch.model
        for row in np.unique(rows):
            self.check()
            at = np.flatnonzero(rows == row)
            obs = r[at]
            good = at[obs[:, 3] == 1]
            reason = None
            if not np.isfinite(obs).all() or not (obs[:, 4] == 1).all():
                reason = "nonfinite"
            elif np.any((obs[:, 0] < 0) | (obs[:, 0] > 1)):
                return self._fallback_group("invalid_scores")
            elif not len(good):
                reason = "no_proposal"
            elif m.contains_target(self._x[at[0]]) or np.any(np.abs(obs[:, 1:3]) <= BOUNDARY):
                reason = "boundary"
            else:
                winner = int(good[np.argmin(r[good, 0])])
                other = good[good != winner]
                # Compare the exact incumbent too, since descent starts from it.
                if (
                    np.any(r[other, 0] - r[winner, 0] <= GAP)
                    or np.isfinite(self._incumbent[row])
                    and abs(float(r[winner, 0]) - self._incumbent[row]) <= GAP
                ):
                    reason = "near_tie"
                else:
                    result = self._score_at(winner, False)
                    if not self._recheck(winner, result):
                        reason = "discrepancy"
            if reason is not None:
                self._counts.row_fallbacks += 1
                self._counts.reason(reason)
                self._counts.stage_add(self.stage, "row_fallbacks", 1)
                self._counts.stage_reason(self.stage, "row", reason)
                winner = -1
                result = None
                for i in at:  # original slot ordinal, including invalid hints
                    v = self._score_at(int(i), True)
                    if self._valid(v) and (result is None or v.value < result.value):
                        result = v
                        winner = int(i)
                if result is None:
                    if np.isfinite(self._incumbent[row]):
                        # No new valid proposal: the original admissible incumbent remains.
                        continue
                    return self._fallback_group("unresolved_row")
            if result is None:  # defensive bound on staged results
                return self._fallback_group("unresolved_row")
            selected.append((int(row), winner, result))
        self.check()
        self.choices = tuple(
            (row, int(self._ordinals[i]), float(v.value)) for row, i, v in selected
        )
        return [
            (
                np.asarray([row]),
                self._u[i : i + 1],
                Scores(np.asarray([v.value]), v.dx[None, :], v.du[None, :], np.asarray([True])),
            )
            for row, i, v in selected
        ]

    def _fallback_group(self, reason):
        self.group_replayed = True
        self._counts.group_fallbacks += 1
        self._counts.group_replays += len(self._rows)
        self._counts.reason(reason)
        self._counts.stage_add(self.stage, "group_fallbacks", 1)
        self._counts.stage_add(self.stage, "group_replays", len(self._rows))
        self._counts.stage_reason(self.stage, "group", reason, len(self._rows))
        return None

    def close(self):
        if self._descent_replay is not None:
            self._descent_replay.close()
            self._descent_replay = None
        super().close()
        self._observation = None


def simulate_fp32(descriptor):
    """CPU vector FP32 simulator of the useful fused GPU operation. Not GPU evidence."""
    if descriptor is None:
        return None
    m = descriptor["model"]
    x = descriptor["states"]
    u = descriptor["commands"]
    n, nx = x.shape
    lo, hi = m["state_lower"], m["state_upper"]
    tlo, thi = m["target_lower"], m["target_upper"]
    scale = m["scale"]
    dt = np.float32(m["dt"])
    finite = np.ones(n, dtype=bool)
    valid = np.ones(n, dtype=bool)
    dm = np.full(n, np.float32(1e6))

    def distance(y, a, b):
        return np.min(np.minimum(np.abs((y - a) / scale), np.abs((y - b) / scale)), axis=1)

    def inside(y):
        nonlocal dm, valid, finite
        finite &= np.isfinite(y).all(1)
        dm = np.minimum(dm, distance(y, lo, hi))
        valid &= finite & ((y >= lo) & (y <= hi)).all(1)

    def f(y):
        inside(y)
        z = np.column_stack((np.where(valid[:, None], y, x), u))
        vals = []
        for node in m["ir"]["nodes"]:
            op, a, b = node["opcode"], node["a"], node["b"]
            if op == 0:
                v = np.full(n, node["c"], dtype=np.float32)
            elif op == 1:
                v = z[:, a]
            elif op == 2:
                v = vals[a]
            elif op == 3:
                v = -vals[a]
            elif op == 4:
                v = vals[a] + vals[b]
            elif op == 5:
                v = vals[a] - vals[b]
            elif op == 6:
                v = vals[a] * vals[b]
            elif op == 7:
                v = vals[a] / vals[b]
            elif op == 9:
                v = np.sin(vals[a])
            else:
                raise ValidationError("Operação MP indisponível.")
            finite[:] &= np.isfinite(v)
            vals.append(v)
        return np.column_stack([vals[i] for i in m["ir"]["outputs"]])

    with np.errstate(all="ignore"):
        k1 = f(x)
        k2 = f(x + dt / np.float32(2) * k1)
        k3 = f(x + dt / np.float32(2) * k2)
        k4 = f(x + dt * k3)
        y = x + dt * (
            k1 / np.float32(6) + k2 / np.float32(3) + k3 / np.float32(3) + k4 / np.float32(6)
        )
        inside(y)
        valid &= finite
        q = (np.where(valid[:, None], y, x) - m["center"]) / scale
        p = m["params"]
        for weights, bias in zip(p[:-2:2], p[1:-2:2], strict=True):
            q = np.maximum(np.float32(0), q @ weights + bias)
            finite &= np.isfinite(q).all(1)
        logits = (q @ p[-2] + p[-1])[:, 0]
        finite &= np.isfinite(logits)
        # Stable sigmoid, avoids overflow from large negative logits.
        e = np.exp(-np.abs(logits))
        w = np.where(logits >= 0, 1 / (1 + e), e / (1 + e))
        hit = ((y >= tlo) & (y <= thi)).all(1)
        w = np.where(hit, np.float32(0), w)
        value = (w + dt * (1 - w)) / (1 + dt * (1 - w))
        tm = distance(y, tlo, thi)
        finite &= np.isfinite(value) & np.isfinite(dm) & np.isfinite(tm)
        valid &= finite
        return np.column_stack(
            (
                np.where(valid, value, 1),
                np.where(finite, dm, 0),
                np.where(finite, tm, 0),
                valid,
                finite,
                np.arange(n),
                np.where(valid, dt, 0),
                np.where(valid, w, 0),
                np.where(valid[:, None], y, x),
            )
        ).astype(np.float32)
