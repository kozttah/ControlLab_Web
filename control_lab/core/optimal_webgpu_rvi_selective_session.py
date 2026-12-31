"""Private P02 selective initial-VJP descriptor and modeled reservation.

Only the mask-only mode formally selected in P01. Structural snapshots/receipts
are not claims of provenance, GPU execution, numerical conformance or memory RSS.
No training, public RPC, automatic route or mutation of the RVI02 session.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
import secrets
from typing import Any, cast

import numpy as np

from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

VERSION = "optimal-webgpu-rvi-selective-session/1"
MODE = "mask_only"
SCOPE = "private_selective_structural_unverified"
GUARD_THRESHOLD = 1e-4
CAPACITY = 256
METADATA_WORDS = 100
TERMINAL_WORDS = 128
PHYSICS_BINDING = 4
METADATA_BINDING = 5
F32 = np.dtype("<f4")
F64 = np.dtype("<f8")
N, V = 1536, 96

# Exact typed DTO identities of the six frozen RVI01 cells, independently
# reconstructible from the immutable reference fixture. Snapshot parameters
# themselves are caller data; F9 checks scientific provenance separately.
_ROSTER = {
    "99130bf2297e45bcea0bd544618800f74fda8d0e51483289af1fd5eeafc9c423": ("ring", 0, 79),
    "c681b622a2c70ec56e4e0c5f5b77bfcd873fb9c453abd4545333488f6b28e2e6": ("ring", 9, 79),
    "0629aeee7a7a8408420f88b97b2d4ddc430855f906fc1afdf42a2f58675f9c73": ("ring", 17, 79),
    "d95ac2678e5359bb781858d936e68306c59a43f0da030c634adf311171769b5d": ("vant", 0, 70),
    "7d4daf25cab7b466fc1588b3606ae7b119eb33237bed30e8d72b9684266974e0": ("vant", 9, 70),
    "235c47ef78ce7836a5c1952f2280b6413dfdce12b7e460a5d56c3baa6988f542": ("vant", 17, 70),
}
# The protocol layout is fixed for this version. Values are word offsets in
# the 100-word f32 metadata per origin. Masks are exact integer-valued f32.
_METADATA_LAYOUT = (
    ("status", 0, 1),
    ("minabs", 1, 1),
    ("initial_score", 2, 1),
    ("initial_action", 3, 2),
    ("original_du", 5, 2),
    ("used_du", 7, 2),
    ("original_used_h_k_masks", 9, 4),
    ("original_h_k", 13, 28),
    ("ds_hi_h_k", 41, 28),
    ("ds_lo_h_k", 69, 28),
    ("reserved_zero", 97, 3),
)
_STATUS = (
    ("no_proposal", 0),
    ("terminal", 1),
    ("unguarded", 2),
    ("resolved", 3),
    ("unresolved", 4),
    ("invalid", 5),
)
_GEOMETRY = (
    ("state_lower", 6),
    ("state_upper", 6),
    ("target_lower", 6),
    ("target_upper", 6),
    ("center", 6),
    ("scale", 6),
    ("action_lower", 2),
    ("action_upper", 2),
)


def _require(ok: Any, text: str) -> None:
    if not ok:
        raise ValidationError("RVSP: " + text)


@dataclass(frozen=True)
class SelectiveReservation:
    capacity: int
    graph_nodes: int
    profile_cap: int
    requested_cap: int
    base_reservation: base.Reservation
    extra_explicit: tuple[tuple[str, int], ...]
    extra_explicit_bytes: int
    ds_local_modeled: int
    extra_device_bytes: int
    extra_host_bytes: int
    total_bytes: int
    staging_bytes: int


def reserve_selective(
    *,
    capacity: int,
    graph_nodes: int,
    profile: str,
    requested_cap: int,
    reference_bytes: int,
    max_buffer_size: int,
    max_storage_binding: int,
    max_workgroups: int,
    max_invocations: int,
    max_workgroup_size_x: int,
    max_storage_buffers: int,
) -> SelectiveReservation:
    """Model a fixed RVI02 inventory plus the A-mode native diagnostic extras."""
    _require(type(capacity) is int and capacity == CAPACITY, "fixed capacity")
    _require(type(graph_nodes) is int and graph_nodes in (79, 70), "frozen graph roster")
    _require(type(profile) is str and profile == "mobile", "frozen resource profile")
    original = base.reserve(
        capacity=capacity,
        graph_nodes=graph_nodes,
        profile=profile,
        requested_cap=requested_cap,
        reference_bytes=reference_bytes,
        max_buffer_size=max_buffer_size,
        max_storage_binding=max_storage_binding,
        max_workgroups=max_workgroups,
        max_invocations=max_invocations,
        max_workgroup_size_x=max_workgroup_size_x,
        max_storage_buffers=max_storage_buffers,
    )
    c, k = capacity, graph_nodes
    physical = 8 * (k + 46)
    metadata = 4 * METADATA_WORDS * c
    staging = 4 * TERMINAL_WORDS * c
    # Existing staging 112*C is still included in the base inventory.
    staging_delta = staging - 112 * c
    explicit = (
        ("physics_hi_lo", physical),
        ("guard_metadata", metadata),
        ("terminal_staging_delta", staging_delta),
    )
    e = sum(n for _, n in explicit)
    # Four RK4 stage pair tapes + 128 per-stage DS state/temporaries. This
    # models private device workspace, not an explicit WebGPU alloc or heap
    # measurement. P03 must conform; no compaction/extra scratch here.
    local = 4 * (k + 128) * 8 * c
    device = 2 * (e + local)
    host = 4 * e + 2 * physical + 2 * 1024**2
    total = original.total_bytes + device + host
    if (
        max_storage_buffers < 6
        or physical > min(max_buffer_size, max_storage_binding)
        or metadata > min(max_buffer_size, max_storage_binding)
        or staging > max_buffer_size
        or total > min(original.profile_cap, requested_cap)
    ):
        raise ResourceLimitError(
            "RVSP: reserva/dispositivo insuficiente",
            parameters={
                "estimated_bytes": total,
                "requested_cap": requested_cap,
                "profile_cap": original.profile_cap,
            },
        )
    return SelectiveReservation(
        c,
        k,
        original.profile_cap,
        requested_cap,
        original,
        explicit,
        e,
        local,
        device,
        host,
        total,
        staging,
    )


def _readonly64(a: np.ndarray) -> np.ndarray:
    _require(
        type(a) is np.ndarray and a.dtype == F64 and a.flags.c_contiguous and np.isfinite(a).all(),
        "invalid raw physics",
    )
    return np.frombuffer(a.tobytes(order="C"), dtype=F64).reshape(a.shape)


def _physical_vector(model: dict[str, Any], nominal: tuple[float, ...]) -> tuple[np.ndarray, tuple]:
    # RVI03 model-pack prefix, followed by exact raw f64 RK4 quadrature constants.
    nodes = model["ir"]["nodes"]
    values = [float(n["c"]) if n["opcode"] == 0 else 0.0 for n in nodes]
    layout = [("ir_constants", 0, len(values))]
    for key, count in _GEOMETRY:
        x = model[key]
        _require(
            type(x) is np.ndarray and x.shape == (count,) and x.dtype == F64,
            "raw geometry shape/dtype",
        )
        layout.append((key, len(values), count))
        values.extend(x.tolist())
    for key, data in (
        ("nominal", nominal),
        ("dt", (model["dt"],)),
        ("quadrature", (1 / 2, 1 / 3, 1 / 6)),
    ):
        layout.append((key, len(values), len(data)))
        values.extend(data)
    raw = _readonly64(np.asarray(values, dtype=F64))
    _require(raw.shape == (len(nodes) + 46,), "physical layout length")
    return raw, tuple(layout)


def _split_physics(raw: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    raw = _readonly64(raw)
    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        hi = raw.astype(F32)
        lo = (raw - hi.astype(F64)).astype(F32)
        represented = hi.astype(F64)
        residual = raw - (represented + lo.astype(F64))
    _require(
        np.isfinite(hi).all() and np.isfinite(lo).all() and np.isfinite(residual).all(),
        "physical split overflow/nonfinite",
    )
    pair = base._array(np.stack((hi, lo)), (2, len(raw)), "f32")
    return pair, _readonly64(residual), _readonly64(represented)


def unpack_rvsp_params(raw_le: bytes) -> tuple[np.ndarray, ...]:
    """Passive exact little-endian f32 pack for private bridge, no casts from numbers."""
    _require(type(raw_le) is bytes and len(raw_le) == 4 * base.P, "snapshot byte pack")
    x = np.frombuffer(raw_le, dtype=F32)
    _require(np.isfinite(x).all(), "snapshot nonfinite")
    out = []
    offset = 0
    for shape in base.SHAPES:
        n = math.prod(shape)
        out.append(x[offset : offset + n].reshape(shape))
        offset += n
    _require(offset == base.P, "parameter layout")
    return base._pack(out)


def _snapshot(raw: Any) -> tuple[np.ndarray, ...]:
    return unpack_rvsp_params(raw) if type(raw) is bytes else base._pack(raw)


def _legacy_free_now() -> bool:
    # This check does not mutate the accepted RVI02 registry. Isolation across
    # asynchronous awaits is the dedicated F7 Worker's responsibility; no
    # claim of global mutex across arbitrary out-of-band private callers.
    return not base._sessions and not base._opening


def _schedule(ordinal: int) -> tuple[tuple[str, int, int], ...]:
    _require(base._integer(ordinal, 0, 2), "snapshot ordinal")
    train = tuple(("train", offset, CAPACITY) for offset in range(0, N, CAPACITY))
    return train + (("validation", 0, V),) if ordinal < 2 else train


def _detach_tree(x: Any) -> Any:
    """Return detached containers and independent immutable array storage."""
    if type(x) is dict:
        return {k: _detach_tree(v) for k, v in x.items()}
    if type(x) in (tuple, list):
        return tuple(_detach_tree(v) for v in x)
    if type(x) is np.ndarray:
        # A fresh view alone still exposes the session's base ndarray metadata.
        # The separate bytes allocation is included in the modeled host reserve.
        return np.frombuffer(x.tobytes(order="C"), dtype=x.dtype).reshape(x.shape)
    return x


class _SelectiveSession:
    def __init__(
        self,
        owner: str,
        raw: dict[str, Any],
        frozen_params: Any,
        *,
        snapshot_ordinal: int,
        mode: str,
        capacity: int,
        max_bytes: int,
        max_buffer_size: int,
        max_storage_binding: int,
        max_workgroups: int,
        max_invocations: int,
        max_workgroup_size_x: int,
        max_storage_buffers: int,
    ):
        from control_lab.core.rpc_meshless import budget
        from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
        from control_lab.optimization.optimal_control.webgpu_rvi_reference import reference_model

        _require(type(owner) is str and 0 < len(owner) <= 128, "owner")
        _require(type(mode) is str and mode == MODE, "explicit P01 A mode only")
        self._schedule = _schedule(snapshot_ordinal)
        _require(base._integer(max_bytes, 0, base._MAX), "resource cap")
        if max_bytes == 0:
            raise ResourceLimitError("RVSP: reserva zero")
        _require(_legacy_free_now(), "legacy session already active")
        encoded = base._raw_bytes(raw)
        parsed = MeshlessProblem.from_dict(json.loads(encoded))
        typed = parsed.to_dict()
        typed_hash = base._sha(base._canonical(typed))
        _require(typed_hash in _ROSTER, "frozen typed roster")
        profile_name, seed, k = _ROSTER[typed_hash]
        ir = base._check_model(parsed)
        _require(parsed.training.seed == seed and len(ir["nodes"]) == k, "roster identity")
        original = budget(parsed, critic_only=True)
        self.reservation = reserve_selective(
            capacity=capacity,
            graph_nodes=k,
            profile=parsed.profile,
            requested_cap=max_bytes,
            reference_bytes=original["estimated_bytes"],
            max_buffer_size=max_buffer_size,
            max_storage_binding=max_storage_binding,
            max_workgroups=max_workgroups,
            max_invocations=max_invocations,
            max_workgroup_size_x=max_workgroup_size_x,
            max_storage_buffers=max_storage_buffers,
        )
        # Reserve before snapshot copies/model/sampling and before any GPU allocation.
        params = _snapshot(frozen_params)
        legacy = reference_model(parsed, params, np.float32)
        physical = reference_model(parsed, tuple(p.astype(F64) for p in params), np.float64)
        _require(legacy["ir"] == ir and physical["ir"] == ir, "IR identity")
        raw_physics, layout = _physical_vector(physical, parsed.nominal_action)
        hi_lo, residual, _ = _split_physics(raw_physics)
        # Secondary comparator uses the existing rounded legacy geometry and
        # constants rather than assuming rounded high bits of raw normalization
        # reproduce every future model. Both definitions coincide for frozen
        # cells; enforce their exact identity with the existing legacy buffer.
        secondary = dict(legacy)
        for key, _count in _GEOMETRY:
            secondary[key] = legacy[key].astype(F64)
        rounded_raw, _layout = _physical_vector(secondary, parsed.nominal_action)
        represented = _readonly64(rounded_raw.astype(F32).astype(F64))
        _require(
            _layout == layout
            and represented.tobytes(order="C") == hi_lo[0].astype(F64).tobytes(order="C"),
            "represented geometry mismatch",
        )
        model = MeshlessModel.from_problem(parsed)
        model_points = model.sample_splits(N, V, 1, seed)
        _require(set(model_points) == {"train", "validation", "test"}, "split fields")
        split = {
            key: base._array(model_points[key].astype(F32), (n, 6), "f32")
            for key, n in (("train", N), ("validation", V), ("test", 1))
        }
        _require(
            len({tuple(row) for part in split.values() for row in part}) == N + V + 1,
            "split identity/collision",
        )
        legacy = {**legacy, "substeps": 1}
        self._data: dict[str, Any] | None = dict(
            raw=json.loads(encoded),
            typed=typed,
            model=base._freeze_tree(legacy),
            split=split,
            nominal=base._array(np.asarray(parsed.nominal_action, dtype=F32), (2,), "f32"),
            physics_layout=layout,
            physical_raw=raw_physics,
            physics_hi_lo=hi_lo,
            physics_residual=residual,
            represented=represented,
            representation_residual_max=float(np.max(np.abs(residual), initial=0)),
            metadata_layout=_METADATA_LAYOUT,
            status_codes=_STATUS,
            metadata_words=METADATA_WORDS,
            terminal_words=TERMINAL_WORDS,
            physics_binding=PHYSICS_BINDING,
            metadata_binding=METADATA_BINDING,
        )
        self.identity = dict(
            version=VERSION,
            scope=SCOPE,
            mode=MODE,
            precision="fp32_mask_ds",
            guard_threshold=GUARD_THRESHOLD,
            owner=owner,
            token=secrets.token_hex(32),
            profile=profile_name,
            seed=seed,
            snapshot_ordinal=snapshot_ordinal,
            raw_hash=base._sha(encoded),
            typed_hash=typed_hash,
            split_hash=base._digest(split),
            snapshot_hash=base._digest(params),
            legacy_model_hash=base._digest(legacy),
            physical_hash=base._sha(raw_physics.tobytes(order="C")),
            represented_hash=base._sha(represented.tobytes(order="C")),
            hi_lo_hash=base._digest(hi_lo),
            physics_layout_hash=base._digest(layout),
            residual_hash=base._sha(residual.tobytes(order="C")),
            abi_hash=base._digest(
                (
                    _METADATA_LAYOUT,
                    _STATUS,
                    METADATA_WORDS,
                    TERMINAL_WORDS,
                    PHYSICS_BINDING,
                    METADATA_BINDING,
                )
            ),
        )
        self._index = 0
        self._generation = 0
        self._state = "ready"
        self._descriptor_issued = False
        self._pending: dict[str, Any] | None = None

    def auth(self, owner: str, token: str, *, cleanup: bool = False) -> None:
        _require(
            type(owner) is str
            and owner == self.identity["owner"]
            and type(token) is str
            and token == self.identity["token"]
            and self._state != "closed",
            "foreign/closed session",
        )
        _require(cleanup or _legacy_free_now(), "legacy session overlap")

    def descriptor(self, owner: str, token: str) -> dict[str, Any]:
        self.auth(owner, token)
        _require(
            self._state == "ready" and self._index == 0 and not self._descriptor_issued,
            "descriptor issued only once",
        )
        detached = _detach_tree(
            dict(
                identity=self.identity.copy(),
                reservation=asdict(self.reservation),
                **cast(dict[str, Any], self._data),
            )
        )
        self._descriptor_issued = True
        return detached

    def status(self, owner: str, token: str) -> dict[str, Any]:
        self.auth(owner, token)
        return dict(
            scope=SCOPE,
            state=self._state,
            completed_chunks=self._index,
            planned_chunks=len(self._schedule),
            generation=self._generation,
        )

    def begin(self, owner: str, token: str, split: str, offset: int, count: int) -> dict[str, Any]:
        self.auth(owner, token)
        _require(
            self._state == "ready"
            and self._descriptor_issued
            and self._index < len(self._schedule),
            "chunk unavailable",
        )
        _require(
            type(split) is str
            and type(offset) is int
            and type(count) is int
            and (split, offset, count) == self._schedule[self._index],
            "frozen chunk order/width",
        )
        generation = self._generation + 1
        ticket = dict(
            identity=self.identity.copy(),
            generation=generation,
            index=self._index,
            split=split,
            offset=offset,
            count=count,
        )
        detached = base._copy_tree(ticket)
        self._pending = ticket
        self._generation = generation
        self._state = "active"
        return detached

    def active(
        self, owner: str, token: str, ticket: Any, *, cleanup: bool = False
    ) -> dict[str, Any]:
        self.auth(owner, token, cleanup=cleanup)
        _require(
            self._state == "active" and self._pending is not None and type(ticket) is dict,
            "no active chunk",
        )
        _require(base._raw_bytes(ticket) == base._canonical(self._pending), "stale/forged ticket")
        return cast(dict[str, Any], self._pending)

    def finish(self, owner: str, token: str, ticket: Any, result: Any) -> dict[str, Any]:
        current = self.active(owner, token, ticket)
        _require(
            type(result) is dict
            and set(result) == {"completed", "rows"}
            and result["completed"] is True
            and type(result["rows"]) is int
            and result["rows"] == current["count"],
            "incomplete structural observation",
        )
        index = self._index + 1
        state = "complete" if index == len(self._schedule) else "ready"
        receipt = dict(
            scope=SCOPE,
            state=state,
            completed_chunks=index,
            planned_chunks=len(self._schedule),
            generation=self._generation,
        )
        self._index = index
        self._pending = None
        self._state = state
        return receipt

    def abort(self, owner: str, token: str, ticket: Any, reason: str) -> None:
        self.active(owner, token, ticket, cleanup=True)
        _require(
            type(reason) is str
            and reason
            in (
                "cancelled",
                "device_lost",
                "timeout",
                "invalid_readback",
                "resource_limit",
                "numerically_uncertain",
            ),
            "abort reason",
        )
        self._pending = None
        self._state = "aborted"
        if reason == "cancelled":
            raise CancelledError("RVSP: chunk cancelled; no partial publication")

    def close(self, owner: str, token: str) -> None:
        self.auth(owner, token, cleanup=True)
        self._data = None
        self._pending = None
        self._state = "closed"


_sessions: dict[str, _SelectiveSession] = {}
_opening = False


def begin_rvsp_session(
    owner: str,
    raw: dict[str, Any],
    frozen_params: Any,
    *,
    snapshot_ordinal: int,
    mode: str,
    capacity: int,
    max_bytes: int,
    max_buffer_size: int,
    max_storage_binding: int,
    max_workgroups: int,
    max_invocations: int,
    max_workgroup_size_x: int,
    max_storage_buffers: int,
) -> str:
    global _opening
    _require(not _sessions and not _opening and _legacy_free_now(), "one isolated session")
    _opening = True
    try:
        s = _SelectiveSession(
            owner,
            raw,
            frozen_params,
            snapshot_ordinal=snapshot_ordinal,
            mode=mode,
            capacity=capacity,
            max_bytes=max_bytes,
            max_buffer_size=max_buffer_size,
            max_storage_binding=max_storage_binding,
            max_workgroups=max_workgroups,
            max_invocations=max_invocations,
            max_workgroup_size_x=max_workgroup_size_x,
            max_storage_buffers=max_storage_buffers,
        )
        token = cast(str, s.identity["token"])
        _sessions[token] = s
        return token
    finally:
        _opening = False


def _get(owner: str, token: str, *, cleanup: bool = False) -> _SelectiveSession:
    _require(type(token) is str and token in _sessions, "absent session")
    s = _sessions[token]
    s.auth(owner, token, cleanup=cleanup)
    return s


def rvsp_descriptor(owner: str, token: str) -> dict[str, Any]:
    return _get(owner, token).descriptor(owner, token)


def rvsp_status(owner: str, token: str) -> dict[str, Any]:
    return _get(owner, token).status(owner, token)


def rvsp_begin_chunk(owner: str, token: str, split: str, offset: int, count: int) -> dict[str, Any]:
    return _get(owner, token).begin(owner, token, split, offset, count)


def rvsp_finish_chunk(owner: str, token: str, ticket: Any, completion: Any) -> dict[str, Any]:
    return _get(owner, token).finish(owner, token, ticket, completion)


def rvsp_abort(owner: str, token: str, ticket: Any, reason: str) -> None:
    _get(owner, token, cleanup=True).abort(owner, token, ticket, reason)


def rvsp_close(owner: str, token: str) -> None:
    _get(owner, token, cleanup=True).close(owner, token)
    del _sessions[token]
