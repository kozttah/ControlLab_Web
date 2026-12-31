"""Private, one-shot structural lease from RVT u40 to RVA R2.

The caller is the trusted dedicated F7 Worker. It must witness the actual
native fresh final teacher and use the same-device buffer directly. This F1
contract compares passive bytes with the live source checkpoint/split, binds
ownership and identity, and manages R2 epoch commits. It never supplies a
teacher to the GPU, computes a teacher, attests a device, or accepts policy
quality. The independent F9 gate supplies native and scientific evidence.
"""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass
import math
import secrets
import struct
from threading import RLock
from typing import Any, cast

import numpy as np

from control_lab.core import optimal_webgpu_rva_session as actor
from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core import optimal_webgpu_rvi_selective_train_session as source
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

VERSION = "optimal-webgpu-rva-r-compose-session/1"
SCOPE = "private_rva_q01_u40_r2_compose_structural_unverified"
PROFILE_CAP = source.Q01_CAP
N, B, P, EPOCHS = actor.N, actor.B, actor.P, actor.EPOCHS
TEACHER_BYTES = 4 * N * 9
ACTIVE_BYTES = 4 * N
SOURCE_NETWORK_BYTES = 4 * 3 * source.P
FROZEN_MODEL_BYTES = 4 * source.P
STATUS_BYTES = 32
WITNESS_BYTES = (
    TEACHER_BYTES + ACTIVE_BYTES + SOURCE_NETWORK_BYTES + FROZEN_MODEL_BYTES + STATUS_BYTES
)
HANDOFF_BUFFERS = (
    ("handoff_status", STATUS_BYTES),
    ("handoff_modelWitness", FROZEN_MODEL_BYTES),
    ("handoff_sealMap", WITNESS_BYTES),
)
SOURCE_RESERVE = 71_437_752
_ACTOR_MAX_SAFE = (1 << 53) - 1
_F32, _F64, _U32 = np.dtype("<f4"), np.dtype("<f8"), np.dtype("<u4")
_STATUS = (1536, 1534, 1534, 323, 969, 0, 2, 0)
_SOURCE_PIN = {
    "version": source.VERSION,
    "scope": source.SCOPE,
    "mode": source.MODE,
    "precision": "fp32_mask_ds",
    "guard_threshold": 0.0001,
    "profile": "q01",
    "seed": 0,
    "updates": 40,
    "raw_hash": actor._RAW_SHA,
    "typed_hash": actor._TYPED_SHA,
    "split_hash": "4764b4afeffb5e3cd4427f04e96e6d380c1f00c8c4919c4e8d411d6eb44a2be3",
    "snapshot_hash": "93c12c22cd15d0f3d795cce40aa9e96cc6be08e307c54b537d7cef24d35589aa",
    "legacy_model_hash": "afd5b5dcc68bd1617eda9062fd48bb2bf80f1de4c471d0530d2ba8fcaee9e912",
    "physical_hash": "9ad9316efc4d05873906be2379a7cae565f2095cb63070ce1ed742cfbfd6e619",
    "represented_hash": "89ee3f05b427b4446a503c88ae1af25ec4226a1677469d72e1ecf3cc8b9289de",
    "hi_lo_hash": "9cb3203629f44e268e5d986d143622c6224a023789e49eed56e3f2fa2e5aa903",
    "physics_layout_hash": "de248116e2cadf2416fe5d370f696d8edc6162e9fbee3a183858143797008179",
    "residual_hash": "706656f35502e34d97cfc989f50ace97cbe91c42e3528ef7f71d881303d34430",
    "abi_hash": "92999f7b28d1ea2e7fc0a70b884dbc21e05d0415a4e60501d2ea8ee97ab1210f",
    "admission_hash": "925d28440bea2a68a7fe3688bd10e9e49e45a23f46e1694556ef2f8735755908",
}
_LOCK = RLock()
_sessions: dict[str, _Compose] = {}
# One allowed authenticated source in the lifetime of a dedicated Worker.
# Retain only a digest (not a usable capability/handle) after exit. A new
# lean/audit arm gets a fresh Worker/runtime and its own native source.
_consumed_source_hash: str | None = None
_opening = False


def _require(ok: Any, detail: str) -> None:
    if not ok:
        raise ValidationError("RVA compose: " + detail)


def _resource(ok: Any, detail: str, **parameters: Any) -> None:
    if not ok:
        raise ResourceLimitError("RVA compose: " + detail, parameters=parameters)


@dataclass(frozen=True)
class ComposeReservation:
    profile_cap: int
    requested_cap: int
    audited: bool
    source_reservation: source.TrainingReservation
    actor_reservation: actor.ActorReservation
    handoff_buffers: tuple[tuple[str, int], ...]
    handoff_device_bytes: int
    handoff_host_bytes: int
    handoff_total_bytes: int
    total_bytes: int
    device_limits: tuple[tuple[str, int], ...]
    witness_bytes: int
    teacher_bytes: int
    actor_input_bytes: int
    order_bytes: int
    pack_bytes: int
    scope: str


def reserve_rva_compose(
    *,
    max_bytes: int,
    max_buffer_size: int,
    max_storage_binding: int,
    max_workgroups: int,
    max_invocations: int,
    max_workgroup_size_x: int,
    max_storage_buffers: int,
    audit: bool = False,
) -> ComposeReservation:
    """Pure combined model; teacher allocation is already in actor inventory."""

    _require(type(audit) is bool, "audit mode")
    _require(base._integer(max_bytes, 0, _ACTOR_MAX_SAFE), "requested cap")
    _resource(0 < max_bytes <= PROFILE_CAP, "fixed Q01 private cap", requested_cap=max_bytes)
    limits = dict(
        max_buffer_size=max_buffer_size,
        max_storage_binding=max_storage_binding,
        max_workgroups=max_workgroups,
        max_invocations=max_invocations,
        max_workgroup_size_x=max_workgroup_size_x,
        max_storage_buffers=max_storage_buffers,
    )
    # The original source algebraic reservation is unchanged. The caller
    # may open its source with a wider requested cap up to the same 96MiB,
    # but combined admission is stricter and independently modeled.
    src = source.reserve_train(
        graph_nodes=90,
        q01=True,
        reference_bytes=source.Q01_REFERENCE,
        capacity=source.C,
        max_bytes=PROFILE_CAP,
        **limits,
    )
    _resource(src.total_bytes == SOURCE_RESERVE, "source inventory differs from frozen model")
    act = actor.reserve_rva(max_bytes=actor.PROFILE_CAP, audit=audit, **limits)
    hdevice = sum(size for _, size in HANDOFF_BUFFERS)
    hhost = 4 * hdevice + 2 * 1024**2
    htotal = 2 * hdevice + hhost
    total = src.total_bytes + act.total_bytes + htotal
    _resource(
        all(size <= max_buffer_size for _, size in HANDOFF_BUFFERS)
        and max(STATUS_BYTES, FROZEN_MODEL_BYTES, TEACHER_BYTES) <= max_storage_binding
        and max_workgroups >= math.ceil(1536 / 64),
        "combined handoff device limits",
    )
    _resource(
        total <= min(max_bytes, PROFILE_CAP),
        "combined reservation exceeds cap",
        total_bytes=total,
        requested_cap=max_bytes,
        profile_cap=PROFILE_CAP,
    )
    return ComposeReservation(
        PROFILE_CAP,
        max_bytes,
        audit,
        src,
        act,
        HANDOFF_BUFFERS,
        hdevice,
        hhost,
        htotal,
        total,
        tuple(limits.items()),
        WITNESS_BYTES,
        TEACHER_BYTES,
        12 * P,
        ACTIVE_BYTES,
        actor.PACK_BYTES,
        "composed_resident_q01_u40_r2_modeled_bytes_not_physical_heap",
    )


def rva_compose_reservation(**kwargs: Any) -> dict[str, Any]:
    """Passive JSON-compatible wrapper for the F7 pre-allocation check."""
    return asdict(reserve_rva_compose(**kwargs))


@dataclass(frozen=True)
class _SourceProof:
    checkpoint_digest: str
    identity_hash: str
    network: bytes
    split: bytes
    generation: int


def _source_layout(data: dict[str, Any], identity: dict[str, Any]) -> None:
    """Authenticate every live physical and selective ABI field, not only pins."""
    layout = data["physics_layout"]
    _require(
        type(layout) is tuple
        and all(type(row) is tuple and len(row) == 3 for row in layout)
        and base._digest(layout) == identity["physics_layout_hash"],
        "source physical layout differs from pinned identity",
    )
    # The historical RVT ABI hash includes the layout/status tuples, word
    # widths/bindings, lane layout and immutable pack size; lane_words was
    # separately checked by its F7 opener, so bind that field explicitly.
    fields = (
        "metadata_layout",
        "status_codes",
        "metadata_words",
        "terminal_words",
        "physics_binding",
        "metadata_binding",
        "lane_layout",
    )
    _require(
        all(type(data[k]) is tuple for k in ("metadata_layout", "status_codes", "lane_layout"))
        and all(
            type(data[k]) is int
            for k in (
                "metadata_words",
                "terminal_words",
                "physics_binding",
                "metadata_binding",
                "lane_words",
            )
        )
        and data["lane_words"] == 9
        and base._digest((*[data[k] for k in fields], source.PACK_WORDS)) == identity["abi_hash"],
        "source selective ABI layout differs from pinned identity",
    )

    # A raw bytes hash alone does not certify the dtype/shape. The physical
    # layout at graph K90 has 136 words and a nominal two-input slot.
    raw = data["physical_raw"]
    represented = data["represented"]
    residual = data["physics_residual"]
    hi_lo = data["physics_hi_lo"]
    for a in (raw, represented, residual):
        _require(
            type(a) is np.ndarray
            and a.shape == (136,)
            and a.dtype == _F64
            and a.flags.c_contiguous
            and np.isfinite(a).all(),
            "invalid live binary64 physics shape/dtype",
        )
    base._array(hi_lo, (2, 136), "f32")
    nominal = base._array(data["nominal"], (2,), "f32")
    physical_slots = {name: (off, count) for name, off, count in layout}
    off, count = physical_slots["nominal"]
    expected_nominal = np.asarray(data["typed"]["nominal_action"], dtype=_F32)
    _require(
        count == 2
        and expected_nominal.shape == (2,)
        and nominal.tobytes() == expected_nominal.tobytes()
        and nominal.tobytes() == raw[off : off + count].astype(_F32).tobytes()
        and nominal.tobytes() == represented[off : off + count].astype(_F32).tobytes()
        and nominal.tobytes() == hi_lo[0, off : off + count].tobytes()
        and type(data["representation_residual_max"]) is float
        and data["representation_residual_max"] == float(np.max(np.abs(residual), initial=0)),
        "source nominal or physical layout metadata differs",
    )


def _source_checkpoint_fields(cp: dict[str, Any], *, rows=N) -> None:
    # Accepted source F1 validators check exact array shape, dtype,
    # contiguity and finite values. Do not merely reinterpret opaque bytes.
    packed = {k: base._pack(cp[k]) for k in ("params", "moments", "variances")}
    _require(
        all(np.all(a >= 0) for a in packed["variances"]),
        "negative live source variance",
    )
    targets = cp["targets"]
    _require(
        type(targets) is dict and set(targets) == {"train", "validation"},
        "source latest target fields",
    )
    _, _, train_active = base._targets(targets["train"], source.N)
    _, _, val_active = base._targets(targets["validation"], source.V)
    _require(
        train_active == rows
        and val_active == source.V
        and cp["history"][-1]["targets_hash"] == base._digest(targets),
        "source latest targets differ from transaction history",
    )


def _source_proof(
    owner: str, source_token: str, plan: ComposeReservation, *, pins=None, rows=N
) -> _SourceProof:
    """Validate one live source snapshot under the old source lock.

    No GPU transfer occurs here. The old F1 session retains its own passive
    committed bytes. Native freshness is a separate F7/F9 witness.
    """
    with source._LOCK:
        _require(
            type(owner) is str
            and 0 < len(owner) <= 128
            and actor._hex(source_token)
            and not source._opening
            and len(source._sessions) == 1
            and source_token in source._sessions
            and source._legacy_free()
            and not actor._sessions
            and not actor._opening,
            "single live RVT source required",
        )
        obj = source._get(owner, source_token)
        status = source.rvt_status(owner, source_token)
        cp = source.rvt_export(owner, source_token)
        _require(
            status["scope"] == source.SCOPE
            and status["state"] == "complete"
            and status["committed"] == status["planned"] == status["generation"] == 40
            and status["clock"] == 960
            and cp["update"] == 40
            and cp["clock"] == 960
            and obj._pending is None
            and len(cp["history"]) == 40
            and actor._hex(cp["digest"])
            and cp["digest"] == status["checkpoint_digest"]
            and cp["digest"] == base._digest({k: v for k, v in cp.items() if k != "digest"}),
            "source is not a coherent complete u40 checkpoint",
        )
        identity = cp["identity"]
        _require(
            type(identity) is dict
            and identity["owner"] == owner
            and identity["token"] == source_token
            and base._canonical(identity) == base._canonical(obj._identity)
            and all(
                type(identity.get(key)) is type(value) and identity[key] == value
                for key, value in (_SOURCE_PIN if pins is None else pins).items()
            ),
            "unfrozen or foreign source identity",
        )
        # A completed status is insufficient if the private source object
        # was mutated underneath its identity. Check its actual retained
        # source data and transaction roster against the accepted pins.
        data = cast(dict[str, Any], obj._data)
        _require(
            base._sha(base._canonical(data["raw"])) == identity["raw_hash"]
            and base._sha(base._canonical(data["typed"])) == identity["typed_hash"]
            and base._digest(data["split"]) == identity["split_hash"]
            and base._digest(data["model"]) == identity["legacy_model_hash"]
            and base._sha(data["physical_raw"].tobytes()) == identity["physical_hash"]
            and base._sha(data["represented"].tobytes()) == identity["represented_hash"]
            and base._digest(data["physics_hi_lo"]) == identity["hi_lo_hash"]
            and base._sha(data["physics_residual"].tobytes()) == identity["residual_hash"]
            and base._digest(data["admission"]) == identity["admission_hash"],
            "source data differs from pinned identity",
        )
        _source_layout(data, identity)
        _source_checkpoint_fields(cp, rows=rows)
        _require(
            all(
                type(row) is dict
                and all(
                    type(row.get(k)) is int
                    for k in ("update", "clock", "active", "validation_active")
                )
                and row.get("update") == i
                and row.get("clock") == 24 * i
                and row.get("active") == rows
                and row.get("validation_active") == source.V
                and all(
                    actor._hex(row.get(k))
                    for k in (
                        "prior",
                        "permutation_hash",
                        "targets_hash",
                        "snapshot_hash",
                    )
                )
                for i, row in enumerate(cp["history"], start=1)
            )
            and cp["history"][-1]["snapshot_hash"] == base._digest(cp["params"]),
            "source transaction roster differs from exact u40",
        )
        # Reuse actual source reservation; request cap can differ but device
        # limits and byte inventory must match this combined admission.
        actual = obj.reservation
        expected = plan.source_reservation

        # The outer TrainingReservation exposes the nested base cap, so
        # compare every field except the two requested-cap fields.
        def normalized(r):
            d = asdict(r)
            d.pop("requested_cap")
            d["base_reservation"].pop("requested_cap")
            return d

        _require(
            0 < actual.requested_cap <= PROFILE_CAP
            and normalized(actual) == normalized(expected)
            and identity["reservation_hash"] == base._digest(asdict(actual)),
            "source reservation or limits changed",
        )
        network = source.rvt_network_bytes(owner, source_token)
        split = source.rvt_split_bytes(owner, source_token)
        actor._bytes(network, SOURCE_NETWORK_BYTES, "source network bytes")
        actor._bytes(split, 4 * 6 * (source.N + source.V), "source split bytes")
        _require(
            network == source._network_bytes(cp)
            and np.isfinite(np.frombuffer(network, dtype=_F32)).all()
            and np.all(np.frombuffer(network, dtype=_F32)[2 * source.P :] >= 0)
            and np.isfinite(np.frombuffer(split, dtype=_F32)).all(),
            "invalid source network/split",
        )
        # All source targets/history and source identity are included in its
        # digest; retain a separate digest independent of actor capability.
        return _SourceProof(
            cp["digest"], base._digest(identity), network, split, status["generation"]
        )


def _checked_source_proof(
    owner: str, source_token: str, plan: ComposeReservation, *, pins=None, rows=N
) -> _SourceProof:
    try:
        return _source_proof(owner, source_token, plan, pins=pins, rows=rows)
    except (ValidationError, ResourceLimitError):
        raise
    except (
        KeyError,
        TypeError,
        ValueError,
        ArithmeticError,
        AttributeError,
        IndexError,
    ) as exc:
        raise ValidationError("RVA compose: malformed live source checkpoint") from exc


_PROGRESS_FIELDS = {
    "processed",
    "active",
    "validation",
    "unchanged",
    "error",
    "initial",
    "descent",
    "initialVjp",
    "finalVjp",
    "batches",
    "updates",
    "clock",
    "loss",
    "noProposal",
    "terminal",
    "unguarded",
    "resolved",
    "unresolved",
    "disagreement",
}
_FIXED_PROGRESS = {
    "processed": 1536,
    "active": N,
    "validation": 0,
    "error": 0,
    "initial": 7680,
    "descent": 3102,
    "initialVjp": N,
    "finalVjp": N,
    "batches": 0,
    "updates": 40,
    "clock": 960,
    "noProposal": 2,
    "unresolved": 0,
}


def _final_progress(value: Any, *, fixed=None, rows=N) -> dict[str, Any]:
    # Accept complete passive F7 native Progress, never a fabricated partial
    # "done" boolean. Independent F9 observes the actual readback.
    _require(type(value) is dict and set(value) == _PROGRESS_FIELDS, "final progress fields")
    _require(
        all(
            type(value[k]) is int and value[k] == v
            for k, v in (_FIXED_PROGRESS if fixed is None else fixed).items()
        )
        and value["unchanged"] is False
        # beginTeacher resets the loss word, and this final fresh scan
        # has no regression minibatch. No positive loss is possible here.
        and type(value["loss"]) in (float, int)
        and value["loss"] == 0
        and all(
            base._integer(value[k], 0, rows)
            for k in ("terminal", "unguarded", "resolved", "disagreement")
        )
        and value["terminal"] + value["unguarded"] + value["resolved"] == rows
        and value["disagreement"] <= value["resolved"],
        "invalid fresh final progress",
    )
    return copy.deepcopy(value)


def _witness(
    witness_le: bytes,
    actual: _SourceProof,
    *,
    count=N,
    active_hash=actor._COMMON_HASHES["active_hash"],
) -> dict[str, str]:
    """Seal actual observed bytes; no CPU target generation or GPU input."""
    actor._bytes(
        witness_le,
        40 * count + SOURCE_NETWORK_BYTES + FROZEN_MODEL_BYTES + STATUS_BYTES,
        "compact source witness length",
    )
    off = 36 * count
    teacher = witness_le[:off]
    active_le = witness_le[off : off + 4 * count]
    off += 4 * count
    network = witness_le[off : off + SOURCE_NETWORK_BYTES]
    off += SOURCE_NETWORK_BYTES
    model = witness_le[off : off + FROZEN_MODEL_BYTES]
    off += FROZEN_MODEL_BYTES
    status = struct.unpack_from("<8I", witness_le, off)
    _require(
        status == (1536, count, count, 323, 969, 0, 1536 - count, 0),
        "invalid native handoff status",
    )
    _require(
        network == actual.network and model == actual.network[:FROZEN_MODEL_BYTES],
        "native network/frozen model differs from own committed source",
    )
    rows = np.frombuffer(teacher, dtype=_F32).reshape((count, 9))
    active = np.frombuffer(active_le, dtype=_U32)
    split = np.frombuffer(actual.split, dtype=_F32).reshape((source.N + source.V, 6))
    _require(
        np.all(active[1:] > active[:-1])
        and int(active[-1]) < source.N
        and (active_hash is None or base._digest(active) == active_hash),
        "active rows not the exact original ordered Q01 mask",
    )
    _require(
        np.isfinite(rows).all()
        and np.all(np.abs(rows[:, :8]) <= 1)
        and np.all((rows[:, 8] >= 0) & (rows[:, 8] <= 1))
        and rows[:, :6].tobytes(order="C") == split[active].tobytes(order="C"),
        "native teacher states/domain differ from ordered source split",
    )
    return dict(
        witness_sha256=base._sha(witness_le),
        teacher_hash=base._sha(teacher),
        critic_hash=base._sha(model),
        active_hash=base._digest(active),
        active_sha256=base._sha(active_le),
        source_network_sha256=base._sha(network),
        frozen_model_sha256=base._sha(model),
        split_sha256=base._sha(actual.split),
        status_sha256=base._sha(witness_le[off:]),
    )


def _actor_init() -> tuple[dict[str, bytes], tuple[bytes, ...], dict[str, Any]]:
    """Reproduce stock actor initialization and order only, not training."""
    from control_lab.optimization.optimal_control.meshless_gpi import Network

    rng = np.random.default_rng(np.random.SeedSequence(0).spawn(2)[1])
    net = Network(6, 2, rng, True, hidden_layers=(14, 14))
    _require(tuple(a.shape for a in net.params) == actor.SHAPES, "actor architecture")
    p64 = tuple(np.ascontiguousarray(a, dtype=_F64) for a in net.params)
    p32 = tuple(np.ascontiguousarray(a, dtype=_F32) for a in p64)
    order = np.stack([rng.permutation(N) for _ in range(EPOCHS)]).astype(_U32)
    identity = dict(
        initial64_hash=base._digest(p64),
        initial32_hash=base._digest(p32),
        orders_hash=base._digest(order),
    )
    _require(
        all(identity[k] == actor._COMMON_HASHES[k] for k in identity),
        "actor initialization/order differs from stock RNG",
    )
    payload = dict(
        params=b"".join(a.tobytes() for a in p32),
        moments=bytes(4 * P),
        variances=bytes(4 * P),
    )
    orders = tuple(row.tobytes() for row in order)
    return payload, orders, identity


class _Compose(actor._Session):
    """Reuse accepted R2 epoch/ticket/pack logic; never call isolated F6 init."""

    def __init__(self, owner, source_token, plan, proof, progress, witness_le):
        self._owner = owner
        self._source_token = source_token
        self.token = secrets.token_hex(32)
        self._reservation = plan
        seals = _witness(witness_le, proof)
        payload, orders, init_identity = _actor_init()
        self._payload = payload
        self._orders = orders
        self._network = b"".join(payload[k] for k in ("params", "moments", "variances"))
        _require(len(self._network) == plan.actor_input_bytes, "actor input reserve")
        self._source_digest = proof.checkpoint_digest
        self._source_identity_hash = proof.identity_hash
        self._witness_hash = seals["witness_sha256"]
        # Source owner/token are private capabilities, excluded from the
        # semantic actor identity hash but bound to the actual live source
        # via source_digest and authorize. No native handles in Python.
        self._identity = {
            **seals,
            **init_identity,
            "version": VERSION,
            "scope": SCOPE,
            "runtime": actor._runtime(),
            "owner": owner,
            "token": self.token,
            "profile": "q01",
            "seed": 0,
            "source_updates": 40,
            "source_generation": proof.generation,
            "source_clock": 960,
            "source_raw_hash": actor._RAW_SHA,
            "source_typed_hash": actor._TYPED_SHA,
            "source_split_hash": _SOURCE_PIN["split_hash"],
            "source_checkpoint_digest": proof.checkpoint_digest,
            "source_identity_hash": proof.identity_hash,
            "final_progress_hash": base._digest(progress),
            "epochs": EPOCHS,
            "rows": N,
            "batch_size": B,
            "terms": ("R",),
            "weights": {"R": 1.0},
            "diagnostic_dto_hash": actor._DIAG_SHA,
            "precision": "fp32_actor_r",
            "reservation_hash": base._digest(asdict(plan)),
            "input_hashes": {k: base._sha(v) for k, v in payload.items()},
            "order_sha256": [base._sha(row) for row in orders],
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
        self._staged: tuple[dict[str, Any], bytes] | None = None
        self._post_witness_sha: str | None = None
        self._trained_epochs = 0

    def authorize(self, owner, token, *, cleanup=False):
        _require(
            type(owner) is str
            and owner == self._owner
            and token == self.token
            and self._state != "closed",
            "foreign or closed compose session",
        )
        if not cleanup:
            self.source_check()

    def invalidate(self, reason: str) -> None:
        if self._state not in ("closed", "complete"):
            self._staged = None
            self._pending = None
            self._state = "aborted"
            self._reason = reason

    def _prove_source(self):
        return _checked_source_proof(self._owner, self._source_token, self._reservation)

    def _seal_witness(self, witness_le, proof):
        return _witness(witness_le, proof)

    def source_check(self) -> _SourceProof:
        try:
            proof = self._prove_source()
            _require(
                proof.checkpoint_digest == self._source_digest
                and proof.identity_hash == self._source_identity_hash
                and base._sha(proof.network) == self._identity["source_network_sha256"]
                and base._sha(proof.split) == self._identity["split_sha256"],
                "live source changed",
            )
            return proof
        except (ValidationError, ResourceLimitError):
            self.invalidate("invalid_readback")
            raise

    def descriptor(self):
        # The inherited descriptor would expose states/actions/scores input
        # layouts; composition explicitly has no such actor input.
        result = super().descriptor()
        result["input_layout"] = [[k, [P], "<f4"] for k in ("params", "moments", "variances")]
        result["witness_layout"] = [
            ["teacher", self._reservation.teacher_bytes],
            ["active", self._reservation.order_bytes],
            ["source_network", SOURCE_NETWORK_BYTES],
            ["frozen_model", FROZEN_MODEL_BYTES],
            ["status", STATUS_BYTES],
        ]
        return result

    def commit(self, ticket, packed_le, order_sha256, *, completed, audit_sha256):
        # Final actor epoch is not publishable until post-actor native source
        # and teacher seal. Keep previous epoch authoritative pending seal.
        previous, previous_network = self._checkpoint, self._network
        result = super().commit(
            ticket,
            packed_le,
            order_sha256,
            completed=completed,
            audit_sha256=audit_sha256,
        )
        self._trained_epochs = result["epoch"]
        if self._state == "complete":
            self._staged = (self._checkpoint, self._network)
            self._checkpoint, self._network = previous, previous_network
            self._state = "awaiting_post_seal"
        return result

    def finish(self, witness_le: bytes) -> dict[str, Any]:
        _require(
            self._state == "awaiting_post_seal" and self._staged is not None,
            "no staged final actor checkpoint",
        )
        try:
            proof = self.source_check()
            seals = self._seal_witness(witness_le, proof)
            _require(
                seals["witness_sha256"] == self._witness_hash,
                "post-actor source/teacher changed",
            )
            # Prepare all outputs before promoting the final epoch.
            checkpoint, network = cast(tuple[dict[str, Any], bytes], self._staged)
            result = copy.deepcopy(checkpoint)
        except (ValidationError, ResourceLimitError):
            self.invalidate("invalid_readback")
            raise
        self._post_witness_sha = seals["witness_sha256"]
        self._checkpoint, self._network = checkpoint, network
        self._staged = None
        self._state = "complete"
        return result

    def observed_status(self) -> dict[str, Any]:
        result = super().status()
        result["scope"] = SCOPE
        result["trained_epochs"] = self._trained_epochs
        result["post_witness_sha256"] = self._post_witness_sha
        return result

    def fail(self, reason: str) -> None:
        _require(type(reason) is str and reason in actor._ABORT, "abort reason")
        _require(
            self._state not in ("active", "complete", "closed"),
            "fail requires non-active unsealed state",
        )
        if self._state != "aborted":
            self.invalidate(reason)
            if reason == "cancelled":
                raise CancelledError(
                    "RVA compose: cancelled before seal; previous checkpoint retained"
                )

    def close(self):
        self._staged = None
        self._source_token = ""
        self._source_identity_hash = ""
        self._source_digest = ""
        self._witness_hash = ""
        self._post_witness_sha = None
        super().close()


def begin_rva_compose(
    owner: str,
    source_token: str,
    witness_le: bytes,
    final_progress: dict[str, Any],
    *,
    max_bytes: int,
    max_buffer_size: int,
    max_storage_binding: int,
    max_workgroups: int,
    max_invocations: int,
    max_workgroup_size_x: int,
    max_storage_buffers: int,
    audit: bool = False,
) -> str:
    """Claim one live authenticated source, then seal the actual witness."""
    global _opening, _consumed_source_hash
    with _LOCK:
        _require(
            not _opening and not _sessions and _consumed_source_hash is None,
            "source lease already consumed or concurrent",
        )
        _opening = True
        try:
            plan = reserve_rva_compose(
                max_bytes=max_bytes,
                max_buffer_size=max_buffer_size,
                max_storage_binding=max_storage_binding,
                max_workgroups=max_workgroups,
                max_invocations=max_invocations,
                max_workgroup_size_x=max_workgroup_size_x,
                max_storage_buffers=max_storage_buffers,
                audit=audit,
            )
            proof = _checked_source_proof(owner, source_token, plan)
            # A valid authenticated complete source capability is consumed
            # before native witness validation, so invalid witness cannot be
            # retried against the same source. Foreign attempts, incomplete
            # source or pure reservation refusal do not consume another lease.
            _consumed_source_hash = base._sha(source_token.encode("ascii"))
            progress = _final_progress(final_progress)
            s = _Compose(owner, source_token, plan, proof, progress, witness_le)
            _sessions[s.token] = s
            return s.token
        finally:
            _opening = False


def _get(owner: str, token: str, *, cleanup: bool = False) -> _Compose:
    _require(type(token) is str and token in _sessions, "absent compose session")
    s = _sessions[token]
    s.authorize(owner, token, cleanup=cleanup)
    return s


def rva_compose_descriptor(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).descriptor()


def rva_compose_input_bytes(owner: str, token: str) -> dict[str, bytes]:
    with _LOCK:
        return _get(owner, token).input_bytes()


def rva_compose_begin_epoch(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).begin()


def rva_compose_order_bytes(owner: str, token: str, ticket: Any) -> bytes:
    with _LOCK:
        return _get(owner, token).order_bytes(ticket)


def rva_compose_commit(
    owner: str,
    token: str,
    ticket: Any,
    packed_le: bytes,
    order_sha256: str,
    *,
    completed: bool = True,
    audit_sha256: str | None = None,
) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).commit(
            ticket,
            packed_le,
            order_sha256,
            completed=completed,
            audit_sha256=audit_sha256,
        )


def rva_compose_finish(owner: str, token: str, post_witness_le: bytes) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).finish(post_witness_le)


def _observe(owner: str, token: str) -> _Compose:
    s = _get(owner, token, cleanup=True)
    # Reporting/cleanup remains available to the authorized owner if its
    # source disappears; do not expose partial checkpoints from the actor.
    if s._state not in ("aborted", "complete"):
        try:
            s.source_check()
        except (ValidationError, ResourceLimitError):
            pass
    return s


def rva_compose_status(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _observe(owner, token).observed_status()


def rva_compose_export(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _observe(owner, token).export()


def rva_compose_abort(owner: str, token: str, ticket: Any, reason: str) -> None:
    with _LOCK:
        _get(owner, token, cleanup=True).abort(ticket, reason)


def rva_compose_fail(owner: str, token: str, reason: str) -> None:
    with _LOCK:
        _get(owner, token, cleanup=True).fail(reason)


def rva_compose_close(owner: str, token: str) -> None:
    """Close only the actor contract; F7 owns source/device lifetime."""
    with _LOCK:
        _get(owner, token, cleanup=True).close()
        del _sessions[token]
