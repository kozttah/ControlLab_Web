"""Private R80 composed lease; structural authority only, no native attestation."""

from __future__ import annotations

import math
import secrets
from dataclasses import asdict, dataclass
from typing import Any, cast

from control_lab.core import optimal_webgpu_rva_session as actor
from control_lab.core import optimal_webgpu_rva_compose_session as compose
from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core import optimal_webgpu_rvi_selective_train_session as source
from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError, ResourceLimitError
from control_lab.optimization.optimal_control import webgpu_rva_r80_reference as ref

VERSION = "optimal-webgpu-rva-r80-compose-session/1"
SCOPE = "private_rva_q01_u40_r80_compose_structural_unverified"
EPOCHS = 80
P = actor.P
PROFILE_CAP = compose.PROFILE_CAP
# Explicit extra host envelope: 80 scalar summaries <=4096 bytes each,
# up to six copies during staging/hash/export; two 80-entry digest vectors
# and bounded order/RNG metadata. No raw checkpoint/order/audit accumulation.
HISTORY_RESERVE = 2 * 1024**2
_sessions: dict[str, _R80] = {}
_require = compose._require
_resource = compose._resource


@dataclass(frozen=True)
class R80Reservation(compose.ComposeReservation):
    seed: int
    rows: int
    epochs: int
    history_reserve: int


def reserve_rva_r80(
    *,
    seed: int,
    max_bytes: int,
    max_buffer_size: int,
    max_storage_binding: int,
    max_workgroups: int,
    max_invocations: int,
    max_workgroup_size_x: int,
    max_storage_buffers: int,
    audit: bool = False,
) -> R80Reservation:
    _require(type(seed) is int and seed in ref._ROWS, "unfrozen R80 seed")
    rows = ref._ROWS[seed]
    _require(
        type(audit) is bool and base._integer(max_bytes, 0, compose._ACTOR_MAX_SAFE),
        "R80 reservation inputs",
    )
    _resource(0 < max_bytes <= PROFILE_CAP, "fixed Q01 private cap")
    limits = dict(
        max_buffer_size=max_buffer_size,
        max_storage_binding=max_storage_binding,
        max_workgroups=max_workgroups,
        max_invocations=max_invocations,
        max_workgroup_size_x=max_workgroup_size_x,
        max_storage_buffers=max_storage_buffers,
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
    act = actor._reserve_profile(
        rows=rows, epochs=EPOCHS, max_bytes=actor.PROFILE_CAP, audit=audit, **limits
    )
    teacher = rows * 36
    witness = (
        rows * 40 + compose.SOURCE_NETWORK_BYTES + compose.FROZEN_MODEL_BYTES + compose.STATUS_BYTES
    )
    inventory = (
        ("handoff_status", compose.STATUS_BYTES),
        ("handoff_modelWitness", compose.FROZEN_MODEL_BYTES),
        ("handoff_sealMap", witness),
    )
    hdevice = sum(size for _, size in inventory)
    hhost = 4 * hdevice + 2 * 1024**2
    htotal = 2 * hdevice + hhost
    total = src.total_bytes + act.total_bytes + htotal + HISTORY_RESERVE
    _resource(
        all(size <= max_buffer_size for _, size in inventory)
        and max(compose.STATUS_BYTES, compose.FROZEN_MODEL_BYTES, teacher) <= max_storage_binding
        and max_workgroups >= math.ceil(1536 / 64),
        "R80 handoff device limits",
    )
    _resource(
        total <= max_bytes,
        "R80 combined reservation exceeds cap",
        total_bytes=total,
        requested_cap=max_bytes,
    )
    return R80Reservation(
        PROFILE_CAP,
        max_bytes,
        audit,
        src,
        act,
        inventory,
        hdevice,
        hhost,
        htotal,
        total,
        tuple(limits.items()),
        witness,
        teacher,
        12 * P,
        4 * rows,
        actor.PACK_BYTES,
        "composed_resident_q01_u40_r80_modeled_bytes_not_physical_heap",
        seed,
        rows,
        EPOCHS,
        HISTORY_RESERVE,
    )


def rva_r80_reservation(**kwargs: Any) -> dict[str, Any]:
    return asdict(reserve_rva_r80(**kwargs))


def _profile(owner, token, plan):
    with source._LOCK:
        obj = source._get(owner, token)
        raw = cast(dict[str, Any], obj._data)["raw"]
        p = ref.r80_profile(MeshlessProblem.from_dict(raw), raw=raw)
    _require(p["seed"] == plan.seed and p["rows"] == plan.rows, "R80 source profile mismatch")
    return p


def _pins(profile):
    return {**compose._SOURCE_PIN, **profile["source_identity"]}


def _progress(value, profile):
    expected = profile["historical_final_progress"]
    result = compose._final_progress(
        value,
        fixed={k: expected[k] for k in compose._FIXED_PROGRESS},
        rows=profile["rows"],
    )
    _require(
        all(result[k] == v for k, v in expected.items()),
        "R80 historical final progress differs",
    )
    return result


class _R80(compose._Compose):
    _epochs = EPOCHS

    def __init__(self, owner, source_token, plan, profile, proof, progress, witness_le):
        self._owner = owner
        self._source_token = source_token
        self.token = secrets.token_hex(32)
        self._reservation = plan
        self._rows = plan.rows
        self._profile = profile
        self._pins = _pins(profile)
        seals = self._seal_witness(witness_le, proof)
        initial = ref.r80_actor_initial(plan.seed)
        flat = b"".join(a.tobytes() for a in initial["params32"])
        _require(len(flat) == 4 * P, "R80 actor topology")
        self._payload = dict(params=flat, moments=bytes(4 * P), variances=bytes(4 * P))
        self._network = b"".join(self._payload.values())
        self._orders = ()  # no retained permutations
        self._order_stream = ref.R80OrderStream(plan.seed)
        shadow = ref.R80OrderStream(plan.seed)
        raw_hashes = tuple(base._sha(shadow.next(i).tobytes()) for i in range(EPOCHS))
        _require(
            self._order_stream.order_hashes == profile["order_hashes"]
            and self._order_stream.stream_hash == profile["order_stream_hash"],
            "R80 frozen order identity",
        )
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
            "batch_size": actor.B,
            "terms": ("R",),
            "weights": {"R": 1.0},
            "diagnostic_dto_hash": profile["actor_dto_hash"],
            "initial64_hash": profile["actor_initial64_hash"],
            "initial32_hash": profile["actor_initial32_hash"],
            "order_stream_hash": profile["order_stream_hash"],
            "precision": "fp32_actor_r",
            "reservation_hash": base._digest(asdict(plan)),
            "input_hashes": {k: base._sha(v) for k, v in self._payload.items()},
            "order_sha256": raw_hashes,
        }
        self._identity_hash = base._digest(
            {k: v for k, v in self._identity.items() if k not in ("owner", "token")}
        )
        self._checkpoint = actor._checkpoint(self._identity_hash, 0, 0, self._network, ())
        self._pending = None
        self._state = "ready"
        self._descriptor_issued = False
        self._inputs_issued = False
        self._generation = 0
        self._reason = None
        self._staged = None
        self._post_witness_sha = None
        self._trained_epochs = 0

    def _next_order(self, epoch):
        try:
            order = self._order_stream.next(epoch - 1).tobytes()
            _require(
                base._sha(order) == self._identity["order_sha256"][epoch - 1],
                "R80 order hash mismatch",
            )
            return order
        except ValidationError:
            self.invalidate("invalid_readback")
            raise

    def _prove_source(self):
        return compose._checked_source_proof(
            self._owner,
            self._source_token,
            self._reservation,
            pins=self._pins,
            rows=self._rows,
        )

    def _seal_witness(self, witness_le, proof):
        # Only seed0 historical exact membership digest is independently pinned;
        # other cells seal actual split32 ordered membership, never CPU labels.
        active_hash = actor._COMMON_HASHES["active_hash"] if self._reservation.seed == 0 else None
        return compose._witness(witness_le, proof, count=self._rows, active_hash=active_hash)

    def observed_status(self):
        result = super().observed_status()
        result["scope"] = SCOPE
        return result

    def close(self):
        self._order_stream = None
        self._profile = {}
        self._pins = {}
        super().close()


def begin_rva_r80(owner, source_token, witness_le, final_progress, *, seed, **caps):
    with compose._LOCK:
        _require(
            not compose._opening
            and not compose._sessions
            and not _sessions
            and compose._consumed_source_hash is None,
            "source lease already consumed or concurrent",
        )
        compose._opening = True
        try:
            plan = reserve_rva_r80(seed=seed, **caps)
            try:
                profile = _profile(owner, source_token, plan)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
                raise ValidationError("R80 malformed source profile") from exc
            proof = compose._checked_source_proof(
                owner, source_token, plan, pins=_pins(profile), rows=plan.rows
            )
            compose._consumed_source_hash = base._sha(source_token.encode("ascii"))
            progress = _progress(final_progress, profile)
            s = _R80(owner, source_token, plan, profile, proof, progress, witness_le)
            _sessions[s.token] = s
            return s.token
        finally:
            compose._opening = False


def _get(owner, token, *, cleanup=False):
    _require(type(token) is str and token in _sessions, "absent R80 session")
    s = _sessions[token]
    s.authorize(owner, token, cleanup=cleanup)
    return s


def _observe(owner, token):
    s = _get(owner, token, cleanup=True)
    if s._state not in ("aborted", "complete"):
        try:
            s.source_check()
        except (ValidationError, ResourceLimitError):
            pass
    return s


def rva_r80_descriptor(owner, token):
    with compose._LOCK:
        return _get(owner, token).descriptor()


def rva_r80_input_bytes(owner, token):
    with compose._LOCK:
        return _get(owner, token).input_bytes()


def rva_r80_begin_epoch(owner, token):
    with compose._LOCK:
        return _get(owner, token).begin()


def rva_r80_order_bytes(owner, token, ticket):
    with compose._LOCK:
        return _get(owner, token).order_bytes(ticket)


def rva_r80_commit(
    owner, token, ticket, packed_le, order_sha256, *, completed=True, audit_sha256=None
):
    with compose._LOCK:
        return _get(owner, token).commit(
            ticket,
            packed_le,
            order_sha256,
            completed=completed,
            audit_sha256=audit_sha256,
        )


def rva_r80_finish(owner, token, post_witness_le):
    with compose._LOCK:
        return _get(owner, token).finish(post_witness_le)


def rva_r80_status(owner, token):
    with compose._LOCK:
        return _observe(owner, token).observed_status()


def rva_r80_export(owner, token):
    with compose._LOCK:
        return _observe(owner, token).export()


def rva_r80_abort(owner, token, ticket, reason):
    with compose._LOCK:
        _get(owner, token, cleanup=True).abort(ticket, reason)


def rva_r80_fail(owner, token, reason):
    with compose._LOCK:
        _get(owner, token, cleanup=True).fail(reason)


def rva_r80_close(owner, token):
    with compose._LOCK:
        _get(owner, token, cleanup=True).close()
        del _sessions[token]
