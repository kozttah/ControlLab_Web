"""Private B / R+B actor contract after a live, frozen Q01 u40 source.

Structural authority only. The dedicated Worker must consume the native source
and teacher once, on its own device. This contract never computes the teacher,
score, derivative or optimizer update; F9 independently verifies the actual
native witnesses against the accepted F6 oracle.
"""

from __future__ import annotations

import copy
import math
import secrets
import struct
from dataclasses import asdict, dataclass
from typing import Any, cast

import numpy as np

from control_lab.core import optimal_webgpu_rva_compose_session as compose
from control_lab.core import optimal_webgpu_rva_r80_session as r80
from control_lab.core import optimal_webgpu_rva_session as actor
from control_lab.core import optimal_webgpu_rvi_selective_train_session as source
from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control import webgpu_rva_r80_reference as ref
from control_lab.optimization.optimal_control import webgpu_rva_rb_reference as rb

VERSION = "optimal-webgpu-rva-actor-terms-session/1"
SCOPE = "private_rvb_q01_u40_b_rb_compose_structural_unverified"
PROFILE_CAP = compose.PROFILE_CAP
P, B, BATCHES, EPOCHS = actor.P, actor.B, actor.BATCHES, rb.EPOCHS
MODE_TAGS = {"B": 1, "RB": 2}
PROGRESS_WORDS = 40
PROGRESS_BYTES = PROGRESS_WORDS * 4
PACK_WORDS = 6 * P + PROGRESS_WORDS
PACK_BYTES = PACK_WORDS * 4
ROW_AUDIT_WORDS = 168
BATCH_AUDIT_WORDS = 24 + 9 * P
# Prospective conservative allowance, separate from modeled actor/device and
# handoff inventory: descriptor/checkpoints, two order vectors, bounded metadata.
HISTORY_RESERVE = 2 * 1024**2
_SECTIONS = ("params", "moments", "variances", "combined_gradient", "r_gradient", "b_gradient")
_PROGRESS_LAYOUT = (
    "rows",
    "consumed",
    "clock",
    "start_clock",
    "error",
    "batches",
    "updates",
    "skipped",
    "value",
    "gradient_norm",
    "min_margin",
    "near_kinks",
    "nonzero",
    "last_batch_loss",
    "last_batch_norm",
    "r_value",
    "r_gradient_norm",
    "b_value",
    "b_gradient_norm",
    "last_r_value",
    "last_r_norm",
    "last_b_value",
    "last_b_norm",
    "b_valid",
    "b_invalid",
    "terminal_origin",
    "terminal_endpoint",
    "gap_positive",
    "gap_equal",
    "gap_negative",
    "guard_resolved",
    "guard_unresolved",
    "near_hinge",
    "last_valid",
    "last_invalid",
    "last_positive",
    "last_equal",
    "last_negative",
    "mode",
    "reserved",
)
_FLOAT_WORDS = frozenset((8, 9, 10, 13, 14, *range(15, 23)))
_sessions: dict[str, _Terms] = {}
_require = compose._require
_resource = compose._resource


@dataclass(frozen=True)
class TermsReservation(compose.ComposeReservation):
    seed: int
    mode: str
    rows: int
    epochs: int
    history_reserve: int


def _mode(mode):
    _require(type(mode) is str and mode in MODE_TAGS, "unfrozen RB mode")
    return mode


def _weights(mode):
    return dict(R=float(mode == "RB"), B=1.0, C=0.0, D=0.0, E=0.0)


def reserve_rva_terms(
    *,
    seed: int,
    mode: str,
    max_bytes: int,
    max_buffer_size: int,
    max_storage_binding: int,
    max_workgroups: int,
    max_invocations: int,
    max_workgroup_size_x: int,
    max_storage_buffers: int,
    audit: bool = False,
) -> TermsReservation:
    """Exact prospective named inventory, never an allocation or RSS estimate."""

    _require(type(seed) is int and seed in rb.SEEDS, "unfrozen RB seed")
    _mode(mode)
    _require(type(audit) is bool, "RB audit mode")
    _require(base._integer(max_bytes, 0, compose._ACTOR_MAX_SAFE), "RB requested cap")
    _resource(0 < max_bytes <= PROFILE_CAP, "fixed Q01 private cap")
    rows = ref._ROWS[seed]
    limits = dict(
        max_buffer_size=max_buffer_size,
        max_storage_binding=max_storage_binding,
        max_workgroups=max_workgroups,
        max_invocations=max_invocations,
        max_workgroup_size_x=max_workgroup_size_x,
        max_storage_buffers=max_storage_buffers,
    )
    _resource(
        all(base._integer(value, 1, compose._ACTOR_MAX_SAFE) for value in limits.values()),
        "RB invalid device limits",
    )
    src = source.reserve_train(
        graph_nodes=90,
        q01=True,
        reference_bytes=source.Q01_REFERENCE,
        capacity=source.C,
        max_bytes=PROFILE_CAP,
        **limits,
    )
    _resource(src.total_bytes == compose.SOURCE_RESERVE, "source inventory differs")
    teacher = rows * 36
    witness = (
        rows * 40 + compose.SOURCE_NETWORK_BYTES + compose.FROZEN_MODEL_BYTES + compose.STATUS_BYTES
    )
    handoff = (
        ("handoff_status", compose.STATUS_BYTES),
        ("handoff_modelWitness", compose.FROZEN_MODEL_BYTES),
        ("handoff_sealMap", witness),
    )
    handoff_device = sum(size for _, size in handoff)
    handoff_host = 4 * handoff_device + 2 * 1024**2
    handoff_total = 2 * handoff_device + handoff_host

    # Original model and physical buffers are borrowed read-only from source.
    # The teacher transfer is counted exactly once, in the actor inventory.
    inventory: tuple[tuple[str, int], ...] = (
        ("teacher", teacher),
        ("permutation", 4 * rows),
        ("network", 12 * P),
        ("rowGR", 4 * B * P),
        ("rowGB", 4 * B * P),
        ("rowStats", 4 * B * 12),
        ("reduced", 12 * P),
        ("progress", PROGRESS_BYTES),
        ("corrections", 8 * BATCHES),
        ("pack", PACK_BYTES),
        ("packMap", PACK_BYTES),
        ("scoreInput", 4 * (1 + 8 * B)),
        ("scoreOut", 4 * 24 * B),
        ("guardMeta", 4 * 100 * B),
    )
    audit_bytes = 4 * (ROW_AUDIT_WORDS * rows + BATCH_AUDIT_WORDS * BATCHES) if audit else 0
    if audit:
        inventory += (("audit", audit_bytes), ("auditMap", audit_bytes))
    device = sum(size for _, size in inventory)
    host = 4 * device + 2 * 1024**2
    actor_total = 2 * device + host
    largest = max(size for _, size in (*inventory, *handoff))
    _resource(
        largest <= min(max_buffer_size, max_storage_binding)
        and max_workgroups >= math.ceil(PACK_WORDS / 64)
        and max_invocations >= 64
        and max_workgroup_size_x >= 64
        and max_storage_buffers >= 8,
        "RB actor and handoff device limits",
        largest_buffer=largest,
    )
    total = src.total_bytes + actor_total + handoff_total + HISTORY_RESERVE
    _resource(
        total <= max_bytes,
        "RB combined reservation exceeds cap",
        total_bytes=total,
        requested_cap=max_bytes,
    )
    # The R-only isolated actor cap is not reused. This actor exists only
    # within this separately admitted composed cap on the same source device.
    act = actor.ActorReservation(
        PROFILE_CAP,
        PROFILE_CAP,
        audit,
        inventory,
        device,
        host,
        actor_total,
        tuple(limits.items()),
        12 * P,
        4 * rows,
        PACK_BYTES,
        PROGRESS_BYTES,
        audit_bytes,
        EPOCHS * audit_bytes,
        EPOCHS,
        rows,
        EPOCHS * BATCHES,
        EPOCHS * BATCHES,
        0,
        "rb_composed_actor_modeled_bytes_not_physical_heap",
    )
    return TermsReservation(
        PROFILE_CAP,
        max_bytes,
        audit,
        src,
        act,
        handoff,
        handoff_device,
        handoff_host,
        handoff_total,
        total,
        tuple(limits.items()),
        witness,
        teacher,
        12 * P,
        4 * rows,
        PACK_BYTES,
        "rb_composed_q01_modeled_bytes_not_physical_heap",
        seed,
        mode,
        rows,
        EPOCHS,
        HISTORY_RESERVE,
    )


def rva_terms_reservation(**kwargs: Any) -> dict[str, Any]:
    return asdict(reserve_rva_terms(**kwargs))


def _near(a: float, b: float) -> bool:
    # Structural rounding envelope for separately reduced/accumulated FP32
    # metrics. Independent F9 compares same-snapshot actual numerical vectors.
    return math.isclose(a, b, abs_tol=1e-5, rel_tol=1e-4)


def _stats(packed: bytes, prior_clock: int, plan: TermsReservation, numeric: np.ndarray):
    words = struct.unpack_from("<40I", packed, 24 * P)
    floats = struct.unpack_from("<40f", packed, 24 * P)
    values = {
        key: (floats[i] if i in _FLOAT_WORDS else words[i])
        for i, key in enumerate(_PROGRESS_LAYOUT)
    }
    s = values
    rows = plan.rows
    tail = rows % B
    _require(
        s["rows"] == s["consumed"] == rows
        and s["start_clock"] == prior_clock
        and s["batches"] == BATCHES
        and s["updates"] + s["skipped"] == BATCHES
        and s["clock"] == prior_clock + s["updates"] <= EPOCHS * BATCHES
        and s["error"] == s["nonzero"] == s["guard_unresolved"] == s["reserved"] == 0
        and s["mode"] == MODE_TAGS[plan.mode],
        "RB native counters/status or mode",
    )
    _require(
        all(math.isfinite(floats[i]) and floats[i] >= 0 for i in _FLOAT_WORDS)
        and all(s[k] <= 4.00001 for k in ("r_value", "last_r_value"))
        and all(s[k] <= 1.00001 for k in ("b_value", "last_b_value"))
        and all(s[k] <= 5.00002 for k in ("value", "last_batch_loss"))
        and s["near_kinks"] <= 28 * rows
        and (s["min_margin"] <= float(np.float32(1e-4))) == (s["near_kinks"] > 0),
        "RB native metric finite/range",
    )
    _require(
        s["b_valid"] + s["b_invalid"] == rows
        and s["terminal_origin"] + s["terminal_endpoint"] <= s["b_valid"]
        and s["guard_resolved"] <= s["b_valid"] - s["terminal_origin"] - s["terminal_endpoint"]
        and s["gap_positive"] + s["gap_equal"] + s["gap_negative"] == rows
        and s["gap_negative"] <= s["b_valid"]
        and s["gap_positive"] <= rows - s["terminal_origin"]
        and s["gap_equal"] <= s["near_hinge"] <= rows
        and s["last_valid"] + s["last_invalid"] == tail
        and s["last_positive"] + s["last_equal"] + s["last_negative"] == tail
        and s["last_negative"] <= s["last_valid"]
        and all(
            s[last] <= s[whole]
            for last, whole in (
                ("last_valid", "b_valid"),
                ("last_invalid", "b_invalid"),
                ("last_positive", "gap_positive"),
                ("last_equal", "gap_equal"),
                ("last_negative", "gap_negative"),
            )
        ),
        "RB valid/terminal/gap/guard or tail counts",
    )
    _require(
        s["last_batch_loss"] == float(np.float32(s["last_r_value"]) + np.float32(s["last_b_value"]))
        and _near(s["value"], s["r_value"] + s["b_value"]),
        "RB weighted term loss sum",
    )
    _require(
        all(
            s[k] <= count / size or _near(s[k], count / size)
            for k, count, size in (
                ("b_value", s["gap_positive"], rows),
                ("last_b_value", s["last_positive"], tail),
            )
        ),
        "RB hinge mean exceeds positive gap bound",
    )
    # All epoch means are weighted by each actual n/A, including the short
    # tail. They must not contradict the nonnegative contribution of that tail.
    pairs = (
        ("value", "last_batch_loss"),
        ("gradient_norm", "last_batch_norm"),
        ("r_value", "last_r_value"),
        ("r_gradient_norm", "last_r_norm"),
        ("b_value", "last_b_value"),
        ("b_gradient_norm", "last_b_norm"),
    )
    _require(
        all(
            s[k] >= s[last] * tail / rows or _near(s[k], s[last] * tail / rows) for k, last in pairs
        ),
        "RB epoch mean contradicts tail",
    )
    combined, gr, gb = (numeric[i * P : (i + 1) * P] for i in range(3, 6))
    with np.errstate(over="ignore", invalid="ignore"):
        expected = gr + gb
    _require(
        np.isfinite(expected).all() and combined.tobytes() == expected.tobytes(),
        "RB combined gradient not exact float32 sum",
    )
    # Absent R is canonical positive zero in bytes and packet float words.
    if plan.mode == "B":
        _require(
            gr.tobytes() == bytes(4 * P) and all(words[i] == 0 for i in (15, 16, 19, 20)),
            "RB absent R is not canonical zero",
        )
    for gradient, key in ((combined, "last_batch_norm"), (gr, "last_r_norm"), (gb, "last_b_norm")):
        norm = float(np.linalg.norm(gradient.astype("<f8")))
        _require(
            (norm == 0) == (s[key] == 0) and _near(s[key], norm),
            "RB last gradient/norm contradiction",
        )
    _require(
        (s["gap_positive"] != 0 or s["b_value"] == s["b_gradient_norm"] == 0)
        and (s["last_positive"] != 0 or s["last_b_value"] == 0)
        and (
            s["last_positive"] != 0
            and s["last_valid"] != 0
            or not np.any(gb)
            and s["last_b_norm"] == 0
        )
        and (
            s["b_valid"] != s["terminal_origin"] + s["terminal_endpoint"]
            or s["b_gradient_norm"] == s["last_b_norm"] == 0
        ),
        "RB hinge/invalid gradient contradiction",
    )
    # Combined gradients may cancel even when both individual terms are
    # nonzero. Only the combined optimizer clock and state control the skip.
    zero = not bool(np.any(combined != 0))
    _require(
        (not zero or s["skipped"] > 0)
        and (zero or s["updates"] > 0)
        and (s["updates"] == 0) == (s["gradient_norm"] == 0),
        "RB combined skip/clock contradiction",
    )
    return dict(s, weighted=s["value"], r_weighted=s["r_value"], b_weighted=s["b_value"])


def _profile(owner, token, plan):
    # The accepted R80 source helper authenticates the same raw Q01 roster
    # and per-seed source pins. The derived loss DTO is independently F6.
    with source._LOCK:
        profile = r80._profile(owner, token, plan)
        raw = cast(dict[str, Any], source._get(owner, token)._data)["raw"]
        derived = rb.rb_diagnostic_problem(MeshlessProblem.from_dict(raw), plan.mode)
    profile["rb_actor_dto_hash"] = base._digest(derived.to_dict())
    return profile


class _Terms(compose._Compose):
    _epochs = EPOCHS

    def __init__(self, owner, source_token, plan, profile, proof, progress, witness_le):
        self._owner, self._source_token = owner, source_token
        self.token = secrets.token_hex(32)
        self._reservation = plan
        self._rows = plan.rows
        self._pins = r80._pins(profile)
        seals = self._seal_witness(witness_le, proof)
        initial = ref.r80_actor_initial(plan.seed)
        flat = b"".join(a.tobytes() for a in initial["params32"])
        _require(len(flat) == 4 * P, "RB frozen actor topology")
        self._payload = dict(params=flat, moments=bytes(4 * P), variances=bytes(4 * P))
        self._network = b"".join(self._payload.values())
        order_stream = ref.R80OrderStream(plan.seed)
        order_arrays = tuple(order_stream.next(i) for i in range(EPOCHS))
        _require(
            tuple(base._digest(order) for order in order_arrays)
            == profile["order_hashes"][:EPOCHS],
            "RB frozen order identity",
        )
        self._orders = tuple(order.tobytes() for order in order_arrays)
        self._source_digest = proof.checkpoint_digest
        self._source_identity_hash = proof.identity_hash
        self._witness_hash = seals["witness_sha256"]
        self._identity = {
            **seals,
            "version": VERSION,
            "scope": SCOPE,
            "runtime": actor._runtime(),
            "owner": owner,
            "token": self.token,
            "profile": "q01",
            "seed": plan.seed,
            "mode": plan.mode,
            "mode_tag": MODE_TAGS[plan.mode],
            "source_updates": 40,
            "source_generation": proof.generation,
            "source_clock": 960,
            "source_raw_hash": self._pins["raw_hash"],
            "source_typed_hash": self._pins["typed_hash"],
            "source_split_hash": self._pins["split_hash"],
            "source_checkpoint_digest": proof.checkpoint_digest,
            "source_identity_hash": proof.identity_hash,
            "final_progress_hash": base._digest(progress),
            "epochs": EPOCHS,
            "rows": self._rows,
            "batch_size": B,
            "terms": tuple(plan.mode),
            "weights": _weights(plan.mode),
            "diagnostic_dto_hash": profile["rb_actor_dto_hash"],
            "initial64_hash": profile["actor_initial64_hash"],
            "initial32_hash": profile["actor_initial32_hash"],
            "order_stream_hash": base._sha(b"".join(self._orders)),
            "precision": "fp32_actor_rb_selective_score",
            "reservation_hash": base._digest(asdict(plan)),
            "input_hashes": {k: base._sha(v) for k, v in self._payload.items()},
            "order_sha256": tuple(base._sha(order) for order in self._orders),
        }
        self._identity_hash = base._digest(
            {k: v for k, v in self._identity.items() if k not in ("owner", "token")}
        )
        self._checkpoint = actor._checkpoint(self._identity_hash, 0, 0, self._network, ())
        self._pending = None
        self._state = "ready"
        self._descriptor_issued = self._inputs_issued = False
        self._generation = 0
        self._reason = None
        self._staged = None
        self._post_witness_sha = None
        self._trained_epochs = 0

    def _prove_source(self):
        return compose._checked_source_proof(
            self._owner,
            self._source_token,
            self._reservation,
            pins=self._pins,
            rows=self._rows,
        )

    def _seal_witness(self, witness_le, proof):
        active_hash = actor._COMMON_HASHES["active_hash"] if self._reservation.seed == 0 else None
        return compose._witness(witness_le, proof, count=self._rows, active_hash=active_hash)

    def descriptor(self):
        result = super().descriptor()
        result.update(
            pack_words=PACK_WORDS,
            pack_bytes=PACK_BYTES,
            pack_sections=[(name, i * P, P, "<f4") for i, name in enumerate(_SECTIONS)],
            progress_layout=[
                (name, 6 * P + i, "<f4" if i in _FLOAT_WORDS else "<u4")
                for i, name in enumerate(_PROGRESS_LAYOUT)
            ],
            audit_row_words=ROW_AUDIT_WORDS,
            audit_batch_words=BATCH_AUDIT_WORDS,
        )
        return result

    def commit(self, ticket, packed_le, order_sha256, *, completed, audit_sha256):
        # A foreign or stale ticket is rejected before invalidating the owner.
        pending = self.active(ticket)
        try:
            _require(
                pending["issued"]
                and completed is True
                and actor._hex(order_sha256)
                and order_sha256 == pending["ticket"]["order_sha256"],
                "RB incomplete or wrong permutation",
            )
            _require(
                actor._hex(audit_sha256) if self._reservation.audited else audit_sha256 is None,
                "RB missing or unexpected audit digest",
            )
            actor._bytes(packed_le, PACK_BYTES, "RB invalid packed length/dtype")
            numeric = np.frombuffer(packed_le, dtype="<f4", count=6 * P)
            _require(
                np.isfinite(numeric).all() and np.all(numeric[2 * P : 3 * P] >= 0),
                "RB nonfinite parameters/gradients or negative variance",
            )
            # A valid native unresolved status is never accepted, even with
            # other coherent counters. Preserve the previous own checkpoint.
            unresolved = struct.unpack_from("<I", packed_le, 4 * (6 * P + 31))[0]
            _require(unresolved <= self._rows, "RB malformed guard count")
            if unresolved != 0:
                self.invalidate("numerically_uncertain")
                raise ValidationError("RVA RB: unresolved score guard")
            stats = _stats(packed_le, self._checkpoint["clock"], self._reservation, numeric)
            network = packed_le[: 12 * P]
            if stats["updates"] == 0:
                _require(network == self._network, "RB all-zero epoch changed p/m/v")
            epoch = pending["ticket"]["epoch"]
            entry = dict(
                epoch=epoch,
                prior=self._checkpoint["digest"],
                order_sha256=order_sha256,
                pack_sha256=base._sha(packed_le),
                audit_sha256=audit_sha256,
                gradient_sha256=base._sha(packed_le[12 * P : 16 * P]),
                r_gradient_sha256=base._sha(packed_le[16 * P : 20 * P]),
                b_gradient_sha256=base._sha(packed_le[20 * P : 24 * P]),
                **stats,
            )
            _require(len(base._canonical(entry)) <= 4096, "RB unbounded checkpoint summary")
            candidate = actor._checkpoint(
                self._identity_hash,
                epoch,
                stats["clock"],
                network,
                (*self._checkpoint["history"], entry),
            )
            detached = copy.deepcopy(candidate)
        except ValidationError:
            if self._state != "aborted":
                self.invalidate("invalid_readback")
            raise
        self._trained_epochs = epoch
        self._pending = None
        # Never publish the final epoch before exact post-actor source seal.
        if epoch == EPOCHS:
            self._staged = (candidate, network)
            self._state = "awaiting_post_seal"
        else:
            self._checkpoint, self._network = candidate, network
            self._state = "ready"
        return detached

    def observed_status(self):
        result = super().observed_status()
        result["scope"] = SCOPE
        return result

    def close(self):
        self._pins = {}
        super().close()


def begin_rva_terms(owner, source_token, witness_le, final_progress, *, seed, mode, **caps):
    with compose._LOCK:
        _require(
            not compose._opening
            and not compose._sessions
            and not r80._sessions
            and not _sessions
            and compose._consumed_source_hash is None,
            "source lease already consumed or concurrent",
        )
        compose._opening = True
        try:
            plan = reserve_rva_terms(seed=seed, mode=mode, **caps)
            try:
                profile = _profile(owner, source_token, plan)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
                raise ValidationError("RVA RB: malformed source profile") from exc
            proof = compose._checked_source_proof(
                owner,
                source_token,
                plan,
                pins=r80._pins(profile),
                rows=plan.rows,
            )
            # Authenticated source and admission precede consuming a claim.
            # All later invalid witness/progress failures consume it forever.
            compose._consumed_source_hash = base._sha(source_token.encode("ascii"))
            progress = r80._progress(final_progress, profile)
            session = _Terms(owner, source_token, plan, profile, proof, progress, witness_le)
            _sessions[session.token] = session
            return session.token
        finally:
            compose._opening = False


def _get(owner, token, *, cleanup=False):
    _require(type(token) is str and token in _sessions, "absent RB session")
    session = _sessions[token]
    session.authorize(owner, token, cleanup=cleanup)
    return session


def _observe(owner, token):
    session = _get(owner, token, cleanup=True)
    if session._state not in ("aborted", "complete"):
        try:
            session.source_check()
        except (ValidationError, ResourceLimitError):
            pass
    return session


def rva_terms_descriptor(owner, token):
    with compose._LOCK:
        return _get(owner, token).descriptor()


def rva_terms_input_bytes(owner, token):
    with compose._LOCK:
        return _get(owner, token).input_bytes()


def rva_terms_begin_epoch(owner, token):
    with compose._LOCK:
        return _get(owner, token).begin()


def rva_terms_order_bytes(owner, token, ticket):
    with compose._LOCK:
        return _get(owner, token).order_bytes(ticket)


def rva_terms_commit(
    owner,
    token,
    ticket,
    packed_le,
    order_sha256,
    *,
    completed=True,
    audit_sha256=None,
):
    with compose._LOCK:
        return _get(owner, token).commit(
            ticket,
            packed_le,
            order_sha256,
            completed=completed,
            audit_sha256=audit_sha256,
        )


def rva_terms_finish(owner, token, post_witness_le):
    with compose._LOCK:
        return _get(owner, token).finish(post_witness_le)


def rva_terms_status(owner, token):
    with compose._LOCK:
        return _observe(owner, token).observed_status()


def rva_terms_export(owner, token):
    with compose._LOCK:
        return _observe(owner, token).export()


def rva_terms_abort(owner, token, ticket, reason):
    with compose._LOCK:
        _get(owner, token, cleanup=True).abort(ticket, reason)


def rva_terms_fail(owner, token, reason):
    with compose._LOCK:
        _get(owner, token, cleanup=True).fail(reason)


def rva_terms_close(owner, token):
    with compose._LOCK:
        _get(owner, token, cleanup=True).close()
        del _sessions[token]
