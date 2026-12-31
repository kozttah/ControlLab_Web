"""Private C / R+B+C actor contract after a live, frozen Q01 u40 source.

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
from dataclasses import asdict, dataclass, replace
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
from control_lab.optimization.optimal_control import webgpu_rva_c_reference as cref
from control_lab.core import optimal_webgpu_rva_actor_terms_session as terms

VERSION = "optimal-webgpu-rva-c-session/1"
SCOPE = "private_rvc_q01_u40_c_rbc_compose_structural_unverified"
PROFILE_CAP = compose.PROFILE_CAP
P, B, BATCHES, EPOCHS = actor.P, actor.B, actor.BATCHES, rb.EPOCHS
MODE_TAGS = {"C": 3, "RBC": 4}
PROGRESS_WORDS = 56
PROGRESS_BYTES = PROGRESS_WORDS * 4
PACK_WORDS = 7 * P + PROGRESS_WORDS
PACK_BYTES = PACK_WORDS * 4
ROW_AUDIT_WORDS = 168
BATCH_AUDIT_WORDS = 48 + 10 * P
# Origin-major fixed slots, 4-byte words: x[6], successor[6], physical
# action[2], origin id, step, stop, flags, domain/target/kink margins.
# Padding/unused slots carry explicit zero and are not part of C's denominator.
VISIT_WORDS = 21
VISIT_AUDIT_WORDS = ROW_AUDIT_WORDS + VISIT_WORDS
AUDIT_BATCHES = 2
AUDIT_BLOCKS = BATCHES // AUDIT_BATCHES
MAX_VISITS = B * cref.HORIZON
# Prospective conservative allowance, separate from modeled actor/device and
# handoff inventory: descriptor/checkpoints, two order vectors, bounded metadata.
HISTORY_RESERVE = 2 * 1024**2
# Eighty full epochs reuse lean native buffers, but retain more permutation
# vectors and scalar summaries. Maintain a separate conservative host envelope
# (including staged/checkpoint/digest copies) without admitting 80-epoch audit
# spools under the historical private cap.
FULL_EPOCHS = r80.EPOCHS
FULL_HISTORY_RESERVE = 4 * 1024**2
_SECTIONS = (
    "params",
    "moments",
    "variances",
    "combined_gradient",
    "r_gradient",
    "b_gradient",
    "c_gradient",
)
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
    "c_value",
    "c_gradient_norm",
    "last_c_value",
    "last_c_norm",
    "visits",
    "min_visits",
    "max_visits",
    "last_visits",
    "c_invalid",
    "c_terminal_endpoint",
    "c_guard_resolved",
    "c_guard_unresolved",
    "stop_origin_target",
    "stop_invalid",
    "stop_terminal",
    "stop_horizon",
)
_FLOAT_WORDS = frozenset((8, 9, 10, 13, 14, *range(15, 23), *range(40, 44)))
_sessions: dict[str, _CSession] = {}
_require = compose._require
_resource = compose._resource


@dataclass(frozen=True)
class CReservation(compose.ComposeReservation):
    seed: int
    mode: str
    rows: int
    epochs: int
    history_reserve: int


def _mode(mode):
    _require(type(mode) is str and mode in MODE_TAGS, "unfrozen RVC mode")
    return mode


def _weights(mode):
    return dict(R=float(mode == "RBC"), B=float(mode == "RBC"), C=1.0, D=0.0, E=0.0)


def reserve_rva_c(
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
    epochs: int = EPOCHS,
) -> CReservation:
    """Exact prospective named inventory, never an allocation or RSS estimate."""

    _require(type(seed) is int and seed in rb.SEEDS, "unfrozen RVC seed")
    _mode(mode)
    _require(type(audit) is bool, "RVC audit mode")
    _require(type(epochs) is int and epochs in (EPOCHS, FULL_EPOCHS), "RVC epochs")
    _require(epochs == EPOCHS or not audit, "RVC full training is lean only")
    history_reserve = HISTORY_RESERVE if epochs == EPOCHS else FULL_HISTORY_RESERVE
    _require(base._integer(max_bytes, 0, compose._ACTOR_MAX_SAFE), "RVC requested cap")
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
        "RVC invalid device limits",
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

    # Source remains live throughout. No source buffers are repurposed.
    # RB and C reuse the score input/output, guard metadata, row gradients
    # and row statistics sequentially only AFTER independent RB reduction.
    # C's running reduced sum is distinct; chunks must not overwrite it.
    # The double audit allocation is one native + one map for TWO batches;
    # the host allowance admits four equivalent transient copies, all
    # released before the next block. Spool storage is disk-only, not RAM.
    # Original model and physical buffers are borrowed read-only from source.
    # The teacher transfer is counted exactly once, in the actor inventory.
    inventory: tuple[tuple[str, int], ...] = (
        ("teacher", teacher),
        ("permutation", 4 * rows),
        ("network", 12 * P),
        ("rowGR", 4 * B * P),
        ("rowGB", 4 * B * P),
        ("rowStats", 4 * B * 12),
        ("reduced", 16 * P),
        ("cAccumulator", 4 * P),
        ("rollout", 4 * VISIT_WORDS * MAX_VISITS),
        ("rolloutControl", 4 * (B + 4)),
        ("progress", PROGRESS_BYTES),
        ("corrections", 8 * BATCHES),
        ("pack", PACK_BYTES),
        ("packMap", PACK_BYTES),
        ("scoreInput", 4 * (1 + 8 * B)),
        ("scoreOut", 4 * 24 * B),
        ("guardMeta", 4 * 100 * B),
    )
    # Combined mode uses one score pipeline with two immutable phase buffers
    # selected by distinct bindgroups. Each stores a single u32, initialized
    # once by the Worker; no per-epoch or per-dispatch host upload is needed.
    # C-only retains the stage-1 allocation inventory.
    if mode == "RBC":
        inventory += (("scorePhaseRB", 4), ("scorePhaseC", 4))
    audit_bytes = (
        4
        * AUDIT_BATCHES
        * (ROW_AUDIT_WORDS * B + VISIT_AUDIT_WORDS * MAX_VISITS + BATCH_AUDIT_WORDS)
        if audit
        else 0
    )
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
        "RVC actor and handoff device limits",
        largest_buffer=largest,
    )
    total = src.total_bytes + actor_total + handoff_total + history_reserve
    _resource(
        total <= max_bytes,
        "RVC combined reservation exceeds cap",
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
        epochs * AUDIT_BLOCKS * audit_bytes,
        epochs,
        rows,
        epochs * BATCHES,
        epochs * BATCHES,
        0,
        "rvc_composed_actor_modeled_bytes_not_physical_heap",
    )
    return CReservation(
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
        "rvc_composed_q01_modeled_bytes_not_physical_heap",
        seed,
        mode,
        rows,
        epochs,
        history_reserve,
    )


def rva_c_reservation(**kwargs: Any) -> dict[str, Any]:
    return asdict(reserve_rva_c(**kwargs))


def _visit_extrema_feasible(s):
    """Pin the tail and attain both extrema in the remaining full batches.

    Each remaining count is an integer in the same closed interval. With
    mandatory extrema removed, every integer sum between the two bounds is
    attainable for these counts (independent of per-origin stop labels).
    """
    low, high, last = s["min_visits"], s["max_visits"], s["last_visits"]
    mandatory = {low, high} - {last}
    free = BATCHES - 1 - len(mandatory)
    fixed = last + sum(mandatory)
    return free >= 0 and fixed + free * low <= s["visits"] <= fixed + free * high


def _stats(packed, prior_clock, plan, numeric):
    words = struct.unpack_from("<56I", packed, 28 * P)
    floats = struct.unpack_from("<56f", packed, 28 * P)
    s = {k: floats[i] if i in _FLOAT_WORDS else words[i] for i, k in enumerate(_PROGRESS_LAYOUT)}
    rows, tail = plan.rows, plan.rows % B
    _require(
        s["rows"] == s["consumed"] == rows
        and s["start_clock"] == prior_clock
        and s["batches"] == BATCHES
        and s["updates"] + s["skipped"] == BATCHES
        and s["clock"] == prior_clock + s["updates"] <= plan.epochs * BATCHES
        and s["error"] == s["nonzero"] == s["reserved"] == 0
        and s["guard_unresolved"] == s["c_guard_unresolved"] == 0
        and s["mode"] == MODE_TAGS[plan.mode],
        "RVC native status/counters",
    )
    _require(
        all(math.isfinite(floats[i]) and floats[i] >= 0 for i in _FLOAT_WORDS)
        and 0 < s["min_visits"] <= s["last_visits"] <= s["max_visits"] <= MAX_VISITS
        and s["last_visits"] <= tail * cref.HORIZON
        and _visit_extrema_feasible(s)
        and s["visits"] <= (rows - s["stop_origin_target"]) * cref.HORIZON
        and s["c_invalid"] + s["c_terminal_endpoint"] + s["c_guard_resolved"] <= s["visits"]
        and sum(
            s[k] for k in ("stop_origin_target", "stop_invalid", "stop_terminal", "stop_horizon")
        )
        == rows
        and s["stop_invalid"] == s["c_invalid"]
        and s["stop_terminal"] == s["c_terminal_endpoint"]
        and s["visits"] >= rows - s["stop_origin_target"] + (cref.HORIZON - 1) * s["stop_horizon"],
        "RVC zero/malformed visits or stop partition",
    )
    _require(
        s["c_value"] <= 1.00001
        and s["last_c_value"] <= 1.00001
        and s["b_value"] <= 1.00001
        and s["last_b_value"] <= 1.00001
        and s["r_value"] <= 4.00001
        and s["last_r_value"] <= 4.00001,
        "RVC loss range",
    )
    if plan.mode == "C":
        _require(
            numeric[4 * P : 6 * P].tobytes() == bytes(8 * P)
            and all(words[i] == 0 for i in range(15, 38)),
            "RVC absent R/B metrics and gradients must be canonical zero",
        )
    else:
        _require(
            s["b_valid"] + s["b_invalid"] == rows
            and s["terminal_origin"] + s["terminal_endpoint"] <= s["b_valid"]
            and s["guard_resolved"] <= s["b_valid"] - s["terminal_origin"] - s["terminal_endpoint"]
            and s["gap_positive"] + s["gap_equal"] + s["gap_negative"] == rows
            and s["gap_negative"] <= s["b_valid"]
            and s["last_valid"] + s["last_invalid"] == tail
            and s["last_positive"] + s["last_equal"] + s["last_negative"] == tail
            and s["last_negative"] <= s["last_valid"]
            and s["gap_positive"] <= rows - s["terminal_origin"]
            and s["gap_equal"] <= s["near_hinge"] <= rows
            and all(
                s[last] <= s[whole]
                for last, whole in (
                    ("last_valid", "b_valid"),
                    ("last_invalid", "b_invalid"),
                    ("last_positive", "gap_positive"),
                    ("last_equal", "gap_equal"),
                    ("last_negative", "gap_negative"),
                )
            )
            and (
                s["b_value"] <= s["gap_positive"] / rows
                or terms._near(s["b_value"], s["gap_positive"] / rows)
            )
            and (
                s["last_b_value"] <= s["last_positive"] / tail
                or terms._near(s["last_b_value"], s["last_positive"] / tail)
            ),
            "RVC RB branch counts",
        )
    # Epoch loss/norm means use the original origin minibatch size, not the
    # number of C visits across the epoch; C itself divides by actual visits.
    for k, last in (
        ("value", "last_batch_loss"),
        ("gradient_norm", "last_batch_norm"),
        ("r_value", "last_r_value"),
        ("r_gradient_norm", "last_r_norm"),
        ("b_value", "last_b_value"),
        ("b_gradient_norm", "last_b_norm"),
        ("c_value", "last_c_value"),
        ("c_gradient_norm", "last_c_norm"),
    ):
        lower = s[last] * tail / rows
        _require(s[k] >= lower or terms._near(s[k], lower), "RVC epoch mean contradicts tail")
    _require(
        s["near_kinks"] <= 28 * (s["visits"] + (rows if plan.mode == "RBC" else 0))
        and (s["min_margin"] <= float(np.float32(1e-4))) == (s["near_kinks"] > 0),
        "RVC kink margin/count",
    )
    combined, gr, gb, gc = (numeric[i * P : (i + 1) * P] for i in range(3, 7))
    with np.errstate(over="ignore", invalid="ignore"):
        expected = (gr + gb) + gc
    _require(
        np.isfinite(expected).all() and combined.tobytes() == expected.tobytes(),
        "RVC gradient sum order",
    )
    for g, k in (
        (combined, "last_batch_norm"),
        (gr, "last_r_norm"),
        (gb, "last_b_norm"),
        (gc, "last_c_norm"),
    ):
        norm = float(np.linalg.norm(g.astype("<f8")))
        _require((norm == 0) == (s[k] == 0) and terms._near(norm, s[k]), "RVC last gradient norm")
    _require(
        s["c_invalid"] + s["c_terminal_endpoint"] != s["visits"]
        or s["c_gradient_norm"] == s["last_c_norm"] == 0,
        "RVC all sentinel gradients must vanish",
    )
    _require(
        terms._near(s["value"], s["r_value"] + s["b_value"] + s["c_value"])
        and s["last_batch_loss"]
        == float(
            (np.float32(s["last_r_value"]) + np.float32(s["last_b_value"]))
            + np.float32(s["last_c_value"])
        )
        and (bool(np.any(combined)) or s["skipped"] > 0)
        and (not bool(np.any(combined)) or s["updates"] > 0)
        and (s["updates"] == 0) == (s["gradient_norm"] == 0),
        "RVC combined objective/clock",
    )
    return dict(s, weighted=s["value"])


def _profile(owner, token, plan):
    # The accepted R80 source helper authenticates the same raw Q01 roster
    # and per-seed source pins. The derived loss DTO is independently F6.
    with source._LOCK:
        profile = r80._profile(owner, token, plan)
        raw = cast(dict[str, Any], source._get(owner, token)._data)["raw"]
        derived = cref.c_diagnostic_problem(MeshlessProblem.from_dict(raw), plan.mode)
    # The two-epoch DTO remains byte-identical for the historical diagnostic.
    # Only the configured epoch count changes in the full-training DTO.
    if plan.epochs != EPOCHS:
        settings = derived.actor_loss
        derived = replace(
            derived,
            actor_loss=replace(settings, pretrain=replace(settings.pretrain, epochs=plan.epochs)),
        )
    profile["c_actor_dto_hash"] = base._digest(derived.to_dict())
    return profile


class _CSession(compose._Compose):
    _epochs = EPOCHS

    def __init__(self, owner, source_token, plan, profile, proof, progress, witness_le):
        self._owner, self._source_token = owner, source_token
        self.token = secrets.token_hex(32)
        self._reservation = plan
        self._epochs = plan.epochs
        self._rows = plan.rows
        self._pins = r80._pins(profile)
        seals = self._seal_witness(witness_le, proof)
        initial = ref.r80_actor_initial(plan.seed)
        flat = b"".join(a.tobytes() for a in initial["params32"])
        _require(len(flat) == 4 * P, "RVC frozen actor topology")
        self._payload = dict(params=flat, moments=bytes(4 * P), variances=bytes(4 * P))
        self._network = b"".join(self._payload.values())
        order_stream = ref.R80OrderStream(plan.seed)
        order_arrays = tuple(order_stream.next(i) for i in range(plan.epochs))
        _require(
            tuple(base._digest(order) for order in order_arrays)
            == profile["order_hashes"][: plan.epochs],
            "RVC frozen order identity",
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
            "epochs": plan.epochs,
            "horizon": cref.HORIZON,
            "audit_batches": AUDIT_BATCHES,
            "rows": self._rows,
            "batch_size": B,
            "terms": tuple(plan.mode),
            "weights": _weights(plan.mode),
            "diagnostic_dto_hash": profile["c_actor_dto_hash"],
            "initial64_hash": profile["actor_initial64_hash"],
            "initial32_hash": profile["actor_initial32_hash"],
            "order_stream_hash": base._sha(b"".join(self._orders)),
            "precision": "fp32_actor_c_detached_selective_score",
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
                (name, 7 * P + i, "<f4" if i in _FLOAT_WORDS else "<u4")
                for i, name in enumerate(_PROGRESS_LAYOUT)
            ],
            audit_row_words=ROW_AUDIT_WORDS,
            audit_batch_words=BATCH_AUDIT_WORDS,
            visit_words=VISIT_WORDS,
            visit_audit_words=VISIT_AUDIT_WORDS,
            audit_batches=AUDIT_BATCHES,
            audit_blocks=AUDIT_BLOCKS,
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
                "RVC incomplete or wrong permutation",
            )
            _require(
                (
                    type(audit_sha256) is tuple
                    and len(audit_sha256) == AUDIT_BLOCKS
                    and all(actor._hex(v) for v in audit_sha256)
                )
                if self._reservation.audited
                else audit_sha256 is None,
                "RVC missing or unexpected audit digest",
            )
            actor._bytes(packed_le, PACK_BYTES, "RVC invalid packed length/dtype")
            numeric = np.frombuffer(packed_le, dtype="<f4", count=7 * P)
            _require(
                np.isfinite(numeric).all() and np.all(numeric[2 * P : 3 * P] >= 0),
                "RVC nonfinite parameters/gradients or negative variance",
            )
            # A valid native unresolved status is never accepted, even with
            # other coherent counters. Preserve the previous own checkpoint.
            unresolved = (
                struct.unpack_from("<I", packed_le, 4 * (7 * P + 31))[0]
                + struct.unpack_from("<I", packed_le, 4 * (7 * P + 51))[0]
            )
            _require(unresolved <= self._rows * (1 + cref.HORIZON), "RVC malformed guard count")
            if unresolved != 0:
                self.invalidate("numerically_uncertain")
                raise ValidationError("RVA RB: unresolved score guard")
            stats = _stats(packed_le, self._checkpoint["clock"], self._reservation, numeric)
            network = packed_le[: 12 * P]
            if stats["updates"] == 0:
                _require(network == self._network, "RVC all-zero epoch changed p/m/v")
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
                c_gradient_sha256=base._sha(packed_le[24 * P : 28 * P]),
                **stats,
            )
            _require(len(base._canonical(entry)) <= 4096, "RVC unbounded checkpoint summary")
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
        if epoch == self._epochs:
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


def begin_rva_c(owner, source_token, witness_le, final_progress, *, seed, mode, **caps):
    with compose._LOCK:
        _require(
            not compose._opening
            and not compose._sessions
            and not r80._sessions
            and not terms._sessions
            and not _sessions
            and compose._consumed_source_hash is None,
            "source lease already consumed or concurrent",
        )
        compose._opening = True
        try:
            plan = reserve_rva_c(seed=seed, mode=mode, **caps)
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
            session = _CSession(owner, source_token, plan, profile, proof, progress, witness_le)
            _sessions[session.token] = session
            return session.token
        finally:
            compose._opening = False


def _get(owner, token, *, cleanup=False):
    _require(type(token) is str and token in _sessions, "absent RVC session")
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


def rva_c_descriptor(owner, token):
    with compose._LOCK:
        return _get(owner, token).descriptor()


def rva_c_input_bytes(owner, token):
    with compose._LOCK:
        return _get(owner, token).input_bytes()


def rva_c_begin_epoch(owner, token):
    with compose._LOCK:
        return _get(owner, token).begin()


def rva_c_order_bytes(owner, token, ticket):
    with compose._LOCK:
        return _get(owner, token).order_bytes(ticket)


def rva_c_commit(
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


def rva_c_finish(owner, token, post_witness_le):
    with compose._LOCK:
        return _get(owner, token).finish(post_witness_le)


def rva_c_status(owner, token):
    with compose._LOCK:
        return _observe(owner, token).observed_status()


def rva_c_export(owner, token):
    with compose._LOCK:
        return _observe(owner, token).export()


def rva_c_abort(owner, token, ticket, reason):
    with compose._LOCK:
        _get(owner, token, cleanup=True).abort(ticket, reason)


def rva_c_fail(owner, token, reason):
    with compose._LOCK:
        _get(owner, token, cleanup=True).fail(reason)


def rva_c_close(owner, token):
    with compose._LOCK:
        _get(owner, token, cleanup=True).close()
        del _sessions[token]
