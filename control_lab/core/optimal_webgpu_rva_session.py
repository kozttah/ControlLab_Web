"""Private RVA02 R-only session and conservative isolated actor reservation.

No public RPC and no native execution attribution. F6 prepares the frozen
stock teacher once; F9 separately verifies stock critic provenance and GPU
execution. This module owns admission, immutable inputs and atomic checkpoints,
not the optimizer.
"""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass
import json
import math
import secrets
import struct
import sys
from threading import RLock
from typing import Any, cast

import numpy as np

from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core import optimal_webgpu_rvi_selective_train_session as train
from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

VERSION = "optimal-webgpu-rva-r-session/1"
SCOPE = "private_rva_q01_r_only_structural_unverified"
PROFILE_CAP = 16 * 1024**2
N, B, P, EPOCHS, BATCHES = 1534, 64, 338, 2, 24
ORIGINS = 1536
SHAPES = ((6, 14), (14,), (14, 14), (14,), (14, 2), (2,))
CRITIC_SHAPES = ((6, 14), (14,), (14, 14), (14,), (14, 1), (1,))
CRITIC_LE_BYTES = 323 * 8
PACK_WORDS = 4 * P + 16
PACK_BYTES = 4 * PACK_WORDS
PROGRESS_BYTES = 64
AUDIT_BYTES = 448_800
_MAX_SAFE = (1 << 53) - 1
_RAW_SHA = "e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e"
_TYPED_SHA = "a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e"
_SPLIT_SHA = "4aa90f0b70f302183326a379617e39ab4dc2141fc1c20d036c5f6246990760c0"
_DIAG_SHA = "26c31ce4964435b2a9b344c7fedd057daebbc15e48ec3bb092ed715780a04bba"
_CRITIC_SHA = {
    "cpython": "860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6",
    "pyodide": "b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210",
}
# Frozen actual independent F6 stock references, same represented32 teacher
# across these two runtimes, not a bitwise cross-runtime learned-network claim.
_COMMON_HASHES = {
    "active_hash": "ee08f07c3063e0970bc88927dc6f967279ab5cac0a5a15ab5ba8a6c5a213668c",
    "orders_hash": "c8944dcb72ce5558b7f1c32c749f24000d9ead0adcd0bd2951714b5a6e0588ff",
    "teacher32_hash": "353efcf17c447a5b2f95f902e83e2065b6a4f195848fccd025b3c4fd03196344",
    "initial64_hash": "991d253d6b084d28e14b0f2e3f17572d5f56d22ce15af1b20dc07d11b34ee5f4",
    "initial32_hash": "f730369b47092aa89976dac744c4055f65e7bff281f3071796e16b916ae7c681",
}
_TEACHER64_SHA = {
    "cpython": "bfa0817c69da107c7d16e4377b33bd0fcc9e8f9cd72ee20a27eabed26d153184",
    "pyodide": "850a5e925c99eab8ee151adec63d6d2e076162264a627c2c29801e2b0d07290a",
}
_ABORT = (
    "cancelled",
    "device_lost",
    "timeout",
    "invalid_readback",
    "resource_limit",
    "numerically_uncertain",
)
_F32, _F64, _U32 = np.dtype("<f4"), np.dtype("<f8"), np.dtype("<u4")
_LOCK = RLock()
_sessions: dict[str, _Session] = {}
_opening = False


def _require(ok: Any, detail: str) -> None:
    if not ok:
        raise ValidationError("RVA: " + detail)


def _resource(ok: Any, detail: str, **parameters: Any) -> None:
    if not ok:
        raise ResourceLimitError("RVA: " + detail, parameters=parameters)


@dataclass(frozen=True)
class ActorReservation:
    profile_cap: int
    requested_cap: int
    audited: bool
    gpu_buffers: tuple[tuple[str, int], ...]
    device_bytes: int
    host_bytes: int
    total_bytes: int
    device_limits: tuple[tuple[str, int], ...]
    input_bytes: int
    order_bytes: int
    pack_bytes: int
    progress_bytes: int
    audit_bytes: int
    audit_disk_cap: int
    epochs: int
    rows: int
    minibatch_attempts: int
    max_adam_updates: int
    # Stock CPU teacher preparation is prior to native entry, not a claim
    # that the resident actor reservation measures that separate CPU heap.
    stock_critic_reference_bytes: int
    scope: str


def reserve_rva(
    *,
    max_bytes: int,
    max_buffer_size: int,
    max_storage_binding: int,
    max_workgroups: int,
    max_invocations: int,
    max_workgroup_size_x: int,
    max_storage_buffers: int,
    audit: bool = False,
) -> ActorReservation:
    """Exact fixed R2 modeled inventory matched to F7; no allocation here."""
    return _reserve_profile(
        rows=N,
        epochs=EPOCHS,
        max_bytes=max_bytes,
        max_buffer_size=max_buffer_size,
        max_storage_binding=max_storage_binding,
        max_workgroups=max_workgroups,
        max_invocations=max_invocations,
        max_workgroup_size_x=max_workgroup_size_x,
        max_storage_buffers=max_storage_buffers,
        audit=audit,
    )


def _reserve_profile(
    *,
    rows: int,
    epochs: int,
    max_bytes: int,
    max_buffer_size: int,
    max_storage_binding: int,
    max_workgroups: int,
    max_invocations: int,
    max_workgroup_size_x: int,
    max_storage_buffers: int,
    audit: bool = False,
) -> ActorReservation:
    _require((rows, epochs) in ((N, EPOCHS), (1534, 80), (1535, 80)), "private actor profile")
    audit_bytes = AUDIT_BYTES + (rows - N) * 144
    _require(type(audit) is bool, "audit mode must be explicit boolean")
    _require(base._integer(max_bytes, 0, _MAX_SAFE), "requested cap")
    _resource(
        0 < max_bytes <= PROFILE_CAP,
        "fixed private actor cap",
        requested_cap=max_bytes,
        profile_cap=PROFILE_CAP,
    )
    limits = (
        ("max_buffer_size", max_buffer_size),
        ("max_storage_binding", max_storage_binding),
        ("max_workgroups", max_workgroups),
        ("max_invocations", max_invocations),
        ("max_workgroup_size_x", max_workgroup_size_x),
        ("max_storage_buffers", max_storage_buffers),
    )
    _resource(
        all(base._integer(v, 1, _MAX_SAFE) for _, v in limits),
        "invalid device limits",
    )
    inventory: tuple[tuple[str, int], ...] = (
        ("teacher", 4 * rows * 9),
        ("permutation", 4 * rows),
        ("network", 4 * 3 * P),
        ("rowGradient", 4 * B * P),
        ("rowStats", 4 * B * 3),
        ("reduced", 4 * P),
        ("progress", PROGRESS_BYTES),
        ("corrections", 8 * BATCHES),
        ("pack", PACK_BYTES),
        ("packMap", PACK_BYTES),
    )
    if audit:
        inventory += (("audit", audit_bytes), ("auditMap", audit_bytes))
    device = sum(size for _, size in inventory)
    host = 4 * device + 2 * 1024**2
    total = 2 * device + host
    largest = max(size for _, size in inventory)
    _resource(
        largest <= min(max_buffer_size, max_storage_binding)
        and max_workgroups >= math.ceil(PACK_WORDS / 64)
        and max_invocations >= 64
        and max_workgroup_size_x >= 64
        and max_storage_buffers >= (7 if audit else 6),
        "device actor limits",
        largest_buffer=largest,
    )
    _resource(
        total <= max_bytes,
        "isolated actor reservation exceeds cap",
        total_bytes=total,
        requested_cap=max_bytes,
        profile_cap=PROFILE_CAP,
    )
    return ActorReservation(
        PROFILE_CAP,
        max_bytes,
        audit,
        inventory,
        device,
        host,
        total,
        limits,
        4 * (rows * 9 + 3 * P),
        4 * rows,
        PACK_BYTES,
        PROGRESS_BYTES,
        audit_bytes if audit else 0,
        EPOCHS * audit_bytes if audit else 0,
        epochs,
        rows,
        epochs * BATCHES,
        epochs * BATCHES,
        train.Q01_REFERENCE,
        "isolated_resident_r2_modeled_bytes_not_physical_heap"
        if epochs == EPOCHS
        else "private_resident_r80_modeled_bytes_not_physical_heap",
    )


def _other_registries_idle() -> bool:
    # Dedicated Worker isolation is mandatory in F7. This guards misuse
    # between existing local private protocols, not a global cross-lock mutex.
    return train._legacy_free() and not train._sessions and not train._opening


def _hex(value: Any) -> bool:
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _bytes(value: Any, size: int, detail: str) -> bytes:
    _require(type(value) is bytes and len(value) == size, detail)
    return value


def _array(value: Any, shape: tuple[int, ...], dtype: np.dtype, detail: str) -> np.ndarray:
    _require(
        type(value) is np.ndarray
        and value.dtype == dtype
        and value.shape == shape
        and value.flags.c_contiguous
        and np.isfinite(value).all(),
        detail,
    )
    return value


def _tensors(value: Any, dtype: np.dtype, detail: str) -> tuple[np.ndarray, ...]:
    _require(type(value) in (tuple, list) and len(value) == len(SHAPES), detail)
    return tuple(_array(a, sh, dtype, detail) for a, sh in zip(value, SHAPES, strict=True))


def _runtime() -> str:
    _require(sys.byteorder == "little", "little endian host required")
    return "pyodide" if sys.platform == "emscripten" else "cpython"


def _critic(value: bytes, runtime: str) -> tuple[tuple[np.ndarray, ...], str]:
    from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic

    _bytes(value, CRITIC_LE_BYTES, "critic binary64 shape/length")
    flat = np.frombuffer(value, dtype=_F64)
    _require(np.isfinite(flat).all(), "nonfinite critic snapshot")
    off = 0
    params = []
    for shape in CRITIC_SHAPES:
        size = math.prod(shape)
        params.append(flat[off : off + size].reshape(shape))
        off += size
    actual, digest = frozen_critic(tuple(params))
    _require(off == 323 and digest == _CRITIC_SHA[runtime], "wrong same-runtime stock critic")
    return tuple(actual), digest


def _prepared(
    problem: MeshlessProblem,
    params: tuple[np.ndarray, ...],
    critic_hash: str,
    runtime: str,
):
    """Validate F6's prepared representation and independently seal exact bytes."""
    from control_lab.optimization.optimal_control import webgpu_rva_reference as ref
    from control_lab.optimization.optimal_control.meshless_gpi import Network

    prepared = ref.actor_reference_inputs(problem, params)
    _require(
        type(prepared) is dict
        and set(prepared) == {"raw", "represented", "active", "orders", "identity"},
        "malformed prepared inputs",
    )
    a = _array(prepared["active"], (N,), _U32, "active rows")
    orders = _array(prepared["orders"], (EPOCHS, N), _U32, "orders")
    _require(
        np.all(a[1:] > a[:-1]) and int(a[-1]) < ORIGINS,
        "invalid active row order",
    )
    standard = np.arange(N, dtype=_U32)
    _require(
        all(np.array_equal(np.sort(order), standard) for order in orders),
        "invalid/repeated permutation",
    )
    # Use stock initialization itself to check the exact RNG substream and
    # consumed order, never to replace a GPU optimizer/gradient.
    rng = np.random.default_rng(np.random.SeedSequence(0).spawn(2)[1])
    network = Network(6, 2, rng, True, hidden_layers=(14, 14))
    expected_order = np.stack([rng.permutation(N) for _ in range(EPOCHS)]).astype(_U32)
    _require(orders.tobytes() == expected_order.tobytes(), "stock RNG permutation mismatch")
    raw, represented = prepared["raw"], prepared["represented"]
    keys = {"states", "actions", "scores", "params", "moments", "variances", "clock"}
    _require(
        all(type(data) is dict and set(data) == keys for data in (raw, represented)),
        "prepared field set",
    )
    layouts = (("states", (N, 6)), ("actions", (N, 2)), ("scores", (N,)))
    for key, shape in layouts:
        x = _array(raw[key], shape, _F64, key)
        y = _array(represented[key], shape, _F32, key)
        _require(x.astype(_F32).tobytes() == y.tobytes(), "representation mismatch")
        _require(
            np.all((x >= (0 if key == "scores" else -1)) & (x <= 1)),
            "normalized domain",
        )
    for key in ("params", "moments", "variances"):
        tensors64 = _tensors(raw[key], _F64, key)
        tensors32 = _tensors(represented[key], _F32, key)
        _require(
            all(
                x.astype(_F32).tobytes() == y.tobytes()
                for x, y in zip(tensors64, tensors32, strict=True)
            ),
            "initial tensor representation",
        )
        expected = getattr(network, {"params": "params", "moments": "m", "variances": "v"}[key])
        _require(
            all(x.tobytes() == y.tobytes() for x, y in zip(tensors64, expected, strict=True)),
            "initial stock actor mismatch",
        )
    _require(
        all(type(data["clock"]) is int and data["clock"] == 0 for data in (raw, represented)),
        "initial clock",
    )
    identity = dict(
        profile="q01",
        seed=0,
        epochs=EPOCHS,
        rows=N,
        batch_size=B,
        terms=("R",),
        weights={"R": 1.0},
        original_typed_hash=_TYPED_SHA,
        diagnostic_dto_hash=_DIAG_SHA,
        critic_hash=critic_hash,
        split_hash=_SPLIT_SHA,
        active_hash=base._digest(a),
        orders_hash=base._digest(orders),
        teacher_evaluations=10782,
        teacher64_hash=base._digest({k: raw[k] for k, _ in layouts}),
        teacher32_hash=base._digest({k: represented[k] for k, _ in layouts}),
        initial64_hash=base._digest(raw["params"]),
        initial32_hash=base._digest(represented["params"]),
    )
    _require(
        type(prepared["identity"]) is dict
        and base._canonical(prepared["identity"]) == base._canonical(identity),
        "F6 prepared identity mismatch",
    )
    _require(
        all(identity[k] == v for k, v in _COMMON_HASHES.items())
        and identity["teacher64_hash"] == _TEACHER64_SHA[runtime],
        "prepared inputs differ from frozen stock identity",
    )
    payloads = {k: represented[k].tobytes(order="C") for k, _ in layouts}
    payloads.update(
        {
            k: b"".join(v.tobytes(order="C") for v in represented[k])
            for k in ("params", "moments", "variances")
        }
    )
    raw_orders = tuple(order.tobytes() for order in orders)
    return identity, payloads, raw_orders


def _stats(packed: bytes, prior_clock: int, *, expected_rows=N, epochs=EPOCHS) -> dict[str, Any]:
    words = struct.unpack_from("<16I", packed, 16 * P)
    floats = struct.unpack_from("<16f", packed, 16 * P)
    rows, consumed, clock, start, error, batches, updates, skipped = words[:8]
    r, norm, margin = floats[8:11]
    near, nonzero = words[11:13]
    last_loss, last_norm = floats[13:15]
    _require(
        rows == consumed == expected_rows
        and start == prior_clock
        and batches == BATCHES
        and updates + skipped == BATCHES
        and clock == start + updates
        and clock <= epochs * BATCHES
        and error == nonzero == words[15] == 0,
        "invalid native packet counters/status",
    )
    _require(
        all(math.isfinite(x) and x >= 0 for x in (r, norm, margin, last_loss, last_norm))
        and r <= 4.00001
        and last_loss <= 4.00001
        and near <= expected_rows * 28
        and (margin <= float(np.float32(1e-4))) == (near > 0),
        "invalid native packet metrics",
    )
    return dict(
        rows=rows,
        consumed=consumed,
        clock=clock,
        start_clock=start,
        error=error,
        batches=batches,
        updates=updates,
        skipped=skipped,
        value=r,
        weighted=r,
        gradient_norm=norm,
        min_margin=margin,
        near_kinks=near,
        last_batch_loss=last_loss,
        last_batch_norm=last_norm,
    )


def _checkpoint(
    identity_hash: str,
    epoch: int,
    clock: int,
    network: bytes,
    history: tuple[dict[str, Any], ...],
) -> dict[str, Any]:
    body = dict(
        identity_hash=identity_hash,
        epoch=epoch,
        clock=clock,
        params_sha256=base._sha(network[: 4 * P]),
        moments_sha256=base._sha(network[4 * P : 8 * P]),
        variances_sha256=base._sha(network[8 * P : 12 * P]),
        network_sha256=base._sha(network),
        history=history,
    )
    return {**body, "digest": base._digest(body)}


class _Session:
    _rows = N
    _epochs = EPOCHS

    def _next_order(self, epoch):
        return self._orders[epoch - 1]

    def __init__(
        self,
        owner: str,
        raw: dict[str, Any],
        critic_le: bytes,
        reservation: ActorReservation,
    ):
        _require(type(owner) is str and 0 < len(owner) <= 128, "owner")
        encoded = base._raw_bytes(raw)
        _require(base._sha(encoded) == _RAW_SHA, "unfrozen bridge raw roster")
        parsed = MeshlessProblem.from_dict(json.loads(encoded))
        _require(
            base._sha(base._canonical(parsed.to_dict())) == _TYPED_SHA,
            "unfrozen typed roster",
        )
        runtime = _runtime()
        critic, critic_hash = _critic(critic_le, runtime)
        provenance, payload, orders = _prepared(parsed, critic, critic_hash, runtime)
        self._reservation = reservation
        self._payload = payload
        self._orders = orders
        self._owner = owner
        self.token = secrets.token_hex(32)
        network = b"".join(payload[k] for k in ("params", "moments", "variances"))
        _require(
            sum(map(len, payload.values())) == reservation.input_bytes
            and all(len(order) == reservation.order_bytes for order in orders),
            "reservation/input mismatch",
        )
        self._network = network
        # Runtime/hash is structural provenance; the independent gate checks
        # that actual stock training supplied these bytes, not merely a claim.
        self._identity = {
            **provenance,
            "version": VERSION,
            "scope": SCOPE,
            "runtime": runtime,
            "raw_hash": _RAW_SHA,
            "owner": owner,
            "token": self.token,
            "reservation_hash": base._digest(asdict(reservation)),
            "input_hashes": {k: base._sha(v) for k, v in payload.items()},
            "order_sha256": [base._sha(order) for order in orders],
            "precision": "fp32_actor_r",
        }
        # Semantic identity excludes capability secrets. Tickets separately
        # authenticate owner/token/generation and previous checkpoint.
        self._identity_hash = base._digest(
            {k: v for k, v in self._identity.items() if k not in ("owner", "token")}
        )
        self._checkpoint = _checkpoint(self._identity_hash, 0, 0, network, ())
        self._pending: dict[str, Any] | None = None
        self._state = "ready"
        self._descriptor_issued = False
        self._inputs_issued = False
        self._generation = 0
        self._reason: str | None = None

    def authorize(self, owner: str, token: str, *, cleanup: bool = False) -> None:
        _require(
            type(owner) is str
            and owner == self._owner
            and token == self.token
            and self._state != "closed",
            "foreign or closed session",
        )
        _require(cleanup or _other_registries_idle(), "private registry overlap")

    def descriptor(self) -> dict[str, Any]:
        _require(
            not self._descriptor_issued and self._state == "ready",
            "descriptor only once",
        )
        result = copy.deepcopy(
            dict(
                identity=self._identity,
                identity_hash=self._identity_hash,
                reservation=asdict(self._reservation),
                checkpoint=self._checkpoint,
                input_layout=[
                    ["states", [self._rows, 6], "<f4"],
                    ["actions", [self._rows, 2], "<f4"],
                    ["scores", [self._rows], "<f4"],
                    ["params", [P], "<f4"],
                    ["moments", [P], "<f4"],
                    ["variances", [P], "<f4"],
                ],
                order_layout=[self._rows, "<u4"],
                network_shapes=SHAPES,
                pack_words=PACK_WORDS,
                pack_bytes=PACK_BYTES,
            )
        )
        self._descriptor_issued = True
        return result

    def input_bytes(self) -> dict[str, bytes]:
        _require(
            self._descriptor_issued and not self._inputs_issued and self._state == "ready",
            "initial input bytes only once",
        )
        result = self._payload.copy()
        self._inputs_issued = True
        self._payload = {}
        return result

    def begin(self) -> dict[str, Any]:
        _require(
            self._descriptor_issued
            and self._inputs_issued
            and self._state == "ready"
            and self._checkpoint["epoch"] < self._epochs,
            "epoch unavailable",
        )
        epoch = self._checkpoint["epoch"] + 1
        generation = self._generation + 1
        ticket = dict(
            owner=self._owner,
            token=self.token,
            identity_hash=self._identity_hash,
            generation=generation,
            epoch=epoch,
            prior=self._checkpoint["digest"],
            order_sha256=self._identity["order_sha256"][epoch - 1],
        )
        self._pending = {"ticket": ticket, "issued": False}
        self._generation = generation
        self._state = "active"
        return copy.deepcopy(ticket)

    def active(self, ticket: Any) -> dict[str, Any]:
        pending = self._pending
        _require(
            self._state == "active" and pending is not None and type(ticket) is dict,
            "no active epoch",
        )
        pending = cast(dict[str, Any], pending)
        _require(
            base._raw_bytes(ticket) == base._canonical(pending["ticket"]),
            "stale or forged epoch ticket",
        )
        return pending

    def order_bytes(self, ticket: Any) -> bytes:
        pending = self.active(ticket)
        _require(not pending["issued"], "epoch permutation already issued")
        result = self._next_order(pending["ticket"]["epoch"])
        pending["issued"] = True
        return result

    def commit(
        self,
        ticket: Any,
        packed_le: bytes,
        order_sha256: str,
        *,
        completed: bool,
        audit_sha256: str | None,
    ) -> dict[str, Any]:
        pending = self.active(ticket)
        # Invalid/partial current packets are terminal failures for this
        # session. Foreign/stale tickets above cannot abort its active owner.
        try:
            _require(
                pending["issued"]
                and completed is True
                and _hex(order_sha256)
                and order_sha256 == pending["ticket"]["order_sha256"],
                "incomplete or wrong permutation",
            )
            # F9 inspects the actual audit bytes after GPU validation but
            # before publication; retain their digest, not an array or a claim
            # that this structural contract itself attests the GPU witness.
            _require(
                _hex(audit_sha256) if self._reservation.audited else audit_sha256 is None,
                "missing or unexpected audit digest",
            )
            _bytes(packed_le, PACK_BYTES, "invalid packed length/dtype")
            numeric = np.frombuffer(packed_le, dtype=_F32, count=4 * P)
            _require(
                np.isfinite(numeric).all() and np.all(numeric[2 * P : 3 * P] >= 0),
                "nonfinite network/gradient or negative variance",
            )
            s = _stats(
                packed_le,
                self._checkpoint["clock"],
                expected_rows=self._rows,
                epochs=self._epochs,
            )
            network = packed_le[: 12 * P]
            gradient = numeric[3 * P : 4 * P]
            zero = not bool(np.any(gradient != 0))
            _require(
                (not zero or s["skipped"] > 0)
                and (zero or s["updates"] > 0)
                and (not zero or s["last_batch_norm"] == 0),
                "contradictory last gradient and skip counters",
            )
            if s["updates"] == 0:
                _require(
                    network == self._network and zero and s["gradient_norm"] == 0,
                    "all-zero gradient epoch changed network/moments/clock",
                )
            epoch = pending["ticket"]["epoch"]
            entry = dict(
                epoch=epoch,
                prior=self._checkpoint["digest"],
                order_sha256=order_sha256,
                pack_sha256=base._sha(packed_le),
                audit_sha256=audit_sha256,
                gradient_sha256=base._sha(packed_le[12 * P : 16 * P]),
                **s,
            )
            history = (*self._checkpoint["history"], entry)
            candidate = _checkpoint(self._identity_hash, epoch, s["clock"], network, history)
            detached = copy.deepcopy(candidate)
        except ValidationError:
            self._pending = None
            self._state = "aborted"
            self._reason = "invalid_readback"
            raise
        self._checkpoint = candidate
        self._network = network
        self._pending = None
        self._state = "complete" if epoch == self._epochs else "ready"
        return detached

    def export(self) -> dict[str, Any]:
        # The previous complete checkpoint remains authoritative during
        # active or aborted epochs. At epoch0 it is initialization, not policy.
        return {
            "checkpoint": copy.deepcopy(self._checkpoint),
            "network": self._network,
        }

    def status(self) -> dict[str, Any]:
        return dict(
            scope=SCOPE,
            state=self._state,
            reason=self._reason,
            generation=self._generation,
            committed=self._checkpoint["epoch"],
            clock=self._checkpoint["clock"],
            planned=self._epochs,
            checkpoint_digest=self._checkpoint["digest"],
        )

    def abort(self, ticket: Any, reason: str) -> None:
        self.active(ticket)
        _require(type(reason) is str and reason in _ABORT, "abort reason")
        self._pending = None
        self._state = "aborted"
        self._reason = reason
        if reason == "cancelled":
            raise CancelledError("RVA: epoch cancelled; previous checkpoint retained")

    def close(self) -> None:
        self._payload = {}
        self._orders = ()
        self._network = b""
        self._checkpoint = {}
        self._pending = None
        self._identity = {}
        self._state = "closed"


def begin_rva_session(
    owner: str,
    raw: dict[str, Any],
    critic_le: bytes,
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
    """Private admission before native allocation; one session per Worker."""

    global _opening
    with _LOCK:
        _require(
            not _opening and not _sessions and _other_registries_idle(),
            "one isolated session",
        )
        _opening = True
        try:
            reservation = reserve_rva(
                max_bytes=max_bytes,
                max_buffer_size=max_buffer_size,
                max_storage_binding=max_storage_binding,
                max_workgroups=max_workgroups,
                max_invocations=max_invocations,
                max_workgroup_size_x=max_workgroup_size_x,
                max_storage_buffers=max_storage_buffers,
                audit=audit,
            )
            s = _Session(owner, raw, critic_le, reservation)
            _sessions[s.token] = s
            return s.token
        finally:
            _opening = False


def _get(owner: str, token: str, *, cleanup: bool = False) -> _Session:
    _require(type(token) is str and token in _sessions, "absent session")
    s = _sessions[token]
    s.authorize(owner, token, cleanup=cleanup)
    return s


def rva_descriptor(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).descriptor()


def rva_input_bytes(owner: str, token: str) -> dict[str, bytes]:
    with _LOCK:
        return _get(owner, token).input_bytes()


def rva_begin_epoch(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).begin()


def rva_order_bytes(owner: str, token: str, ticket: Any) -> bytes:
    with _LOCK:
        return _get(owner, token).order_bytes(ticket)


def rva_commit(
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


def rva_status(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).status()


def rva_export(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).export()


def rva_abort(owner: str, token: str, ticket: Any, reason: str) -> None:
    with _LOCK:
        _get(owner, token, cleanup=True).abort(ticket, reason)


def rva_close(owner: str, token: str) -> None:
    with _LOCK:
        _get(owner, token, cleanup=True).close()
        del _sessions[token]
