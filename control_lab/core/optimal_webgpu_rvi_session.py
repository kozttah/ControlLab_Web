"""Private RVI02 session and modeled buffer reservation; no public RPC or GPU attestation."""

from __future__ import annotations

import hashlib
import json
import math
import secrets
from dataclasses import asdict, dataclass
from typing import Any, cast

import numpy as np

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

VERSION = "optimal-webgpu-rvi-session/1"
N, V, B, P = 1536, 96, 64, 323
SHAPES = ((6, 14), (14,), (14, 14), (14,), (14, 1), (1,))
SEEDS = (0, 9, 17)
_MAX = 256 * 1024**2
_RAW_LIMIT = 128 * 1024
_DTYPES = {"f32": np.dtype("<f4"), "u32": np.dtype("<u4")}


def _require(ok: Any, message: str) -> None:
    if not ok:
        raise ValidationError("RVI: " + message)


def _integer(x: Any, lo: int, hi: int) -> bool:
    return type(x) is int and lo <= x <= hi


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _raw_bytes(value: Any) -> bytes:
    # Bound the JSON graph before serialization, including hostile deeply nested or cyclic input.
    remaining = _RAW_LIMIT

    def check(x: Any, depth: int) -> None:
        nonlocal remaining
        _require(depth <= 16 and remaining > 0, "raw descriptor too large")
        remaining -= 8
        t = type(x)
        if t is dict:
            for k, v in x.items():
                _require(type(k) is str, "invalid raw key")
                check(k, depth + 1)
                check(v, depth + 1)
        elif t is list:
            for v in x:
                check(v, depth + 1)
        elif t is str:
            _require(len(x) <= remaining // 6, "raw string too large")
            remaining -= 6 * len(x)
        elif t is int:
            _require(abs(x) <= (1 << 53) - 1, "raw integer out of range")
        elif t is float:
            _require(math.isfinite(x), "nonfinite raw value")
        else:
            _require(t is bool or x is None, "raw must be JSON")

    check(value, 0)
    try:
        out = _canonical(value)
    except (UnicodeError, ValueError, TypeError) as exc:
        raise ValidationError("RVI: invalid JSON encoding") from exc
    _require(len(out) <= _RAW_LIMIT, "raw descriptor too large")
    return out


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _digest(value: Any) -> str:
    """Canonical metadata + exact little-endian array bytes; no coercion."""
    h = hashlib.sha256()

    def put(x: Any) -> None:
        if type(x) is np.ndarray:
            h.update(_canonical({"array": x.dtype.str, "shape": x.shape}))
            h.update(x.tobytes(order="C"))
        elif type(x) is dict:
            h.update(b"{")
            for k in sorted(x):
                h.update(_canonical(k))
                put(x[k])
            h.update(b"}")
        elif type(x) in (tuple, list):
            h.update(b"[")
            for v in x:
                put(v)
            h.update(b"]")
        else:
            h.update(_canonical(x))
            h.update(b";")

    put(value)
    return h.hexdigest()


def _array(a: Any, shape: tuple[int, ...], dtype: str) -> np.ndarray:
    _require(
        type(a) is np.ndarray
        and a.shape == shape
        and a.dtype == _DTYPES[dtype]
        and a.flags.c_contiguous
        and np.isfinite(a).all(),
        "array shape/dtype/finitude",
    )
    # Immutable underlying bytes; neither returned objects nor inputs alias session state.
    return np.frombuffer(a.tobytes(order="C"), dtype=a.dtype).reshape(shape)


def _pack(arrays: Any) -> tuple[np.ndarray, ...]:
    _require(type(arrays) in (tuple, list) and len(arrays) == len(SHAPES), "parameter pack")
    return tuple(_array(a, sh, "f32") for a, sh in zip(arrays, SHAPES, strict=True))


def _copy_tree(x: Any) -> Any:
    if type(x) is dict:
        return {k: _copy_tree(v) for k, v in x.items()}
    if type(x) in (tuple, list):
        return tuple(_copy_tree(v) for v in x)
    # Arrays are immutable bytes-backed; expose a fresh view to protect shape metadata.
    if type(x) is np.ndarray:
        return x.view()
    return x


def _freeze_tree(x: Any) -> Any:
    if type(x) is dict:
        return {k: _freeze_tree(v) for k, v in x.items()}
    if type(x) in (tuple, list):
        return tuple(_freeze_tree(v) for v in x)
    if type(x) is np.ndarray:
        return _array(x, x.shape, "f32")
    return x


@dataclass(frozen=True)
class Reservation:
    capacity: int
    graph_nodes: int
    profile_cap: int
    requested_cap: int
    reference_bytes: int
    gpu_buffers: tuple[tuple[str, int], ...]
    device_bytes: int
    host_bytes: int
    total_bytes: int
    device_limits: tuple[tuple[str, int], ...]


def reserve(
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
) -> Reservation:
    """Prospective byte model. No allocations and no assertion about physical heap size."""
    _require(_integer(capacity, 1, 512) and _integer(graph_nodes, 1, 256), "capacity/IR")
    _require(type(profile) is str and profile in ("mobile", "desktop"), "profile")
    _require(
        _integer(requested_cap, 0, _MAX) and _integer(reference_bytes, 0, _MAX), "resource cap"
    )
    _require(
        all(
            _integer(v, 1, (1 << 53) - 1)
            for v in (
                max_buffer_size,
                max_storage_binding,
                max_workgroups,
                max_invocations,
                max_workgroup_size_x,
                max_storage_buffers,
            )
        ),
        "device limits",
    )
    c, k, s = capacity, graph_nodes, N + V
    profile_cap = (64 if profile == "mobile" else 256) * 1024**2
    # Every entry is an upper bound for one logical GPU allocation or aggregate
    # that F7 must subdivide without increasing this inventory.
    buffers = (
        ("greedy_input", 4 + 32 * c),
        ("model", 4 * (k + 43 + P)),
        ("greedy_output", 112 * c),
        ("greedy_staging", 112 * c),
        ("greedy_scratch", 180 * c),
        ("splits", 4 * s * 6),
        ("teacher_current", 4 * s * 28),
        ("teacher_previous", 4 * s * 28),
        ("permutation", 4 * N),
        ("active_indices", 4 * N),
        ("network_state", 8 * 4 * P),
        ("regression_examples", 4 * B * (6 + 2 * 14 + 1)),
        ("regression_deltas", 4 * B * (2 * 14 + 1)),
        ("regression_gradients", 4 * B * P),
        ("regression_reduction", 4 * P),
        ("rk4_tape_upper", 4 * c * 8 * 4 * k * 2),
        ("progress", 256),
        ("checkpoint_staging", 4 * (3 * P + 4 * s) + 4096),
    )
    # Cap all at STORAGE binding limit, even staging (conservatively).
    if (
        max_workgroups < max(5, math.ceil(c / 64), math.ceil((N + V) / 64), math.ceil(P / 64))
        or max_invocations < 64
        or max_workgroup_size_x < 64
        or max_storage_buffers < 4
        or any(n > min(max_buffer_size, max_storage_binding) for _, n in buffers)
    ):
        raise ResourceLimitError("RVI: dispositivo insuficiente para o inventário")
    # Two complete GPU inventories cover old/new coexistence (no dynamic resize
    # in RVI02). Four full host mirror inventories cover source/destination,
    # JS/Python bridge and overlapping readbacks, including old/new.
    # Fixed host margin covers bounded raw JSON/IR/model source, generated
    # shader staging/compiler input, NumPy temporary split/RNG/validation masks,
    # serialization/checkpoint metadata. Compiler allocation is NOT measured.
    one = sum(n for _, n in buffers)
    device = 2 * one
    host = 4 * one + 8 * 1024**2
    total = device + host + reference_bytes
    if requested_cap == 0 or total > min(profile_cap, requested_cap):
        raise ResourceLimitError(
            "RVI: reserva integral excede o limite",
            parameters={
                "estimated_bytes": total,
                "requested_cap": requested_cap,
                "profile_cap": profile_cap,
            },
        )
    # Four storage bindings suffice for the six RVS00 passes. RVI03/04 must
    # prospectively gate any larger training bind group against the same device.
    limits = tuple(
        zip(
            (
                "max_buffer_size",
                "max_storage_binding",
                "max_workgroups",
                "max_invocations",
                "max_workgroup_size_x",
                "max_storage_buffers",
            ),
            (
                max_buffer_size,
                max_storage_binding,
                max_workgroups,
                max_invocations,
                max_workgroup_size_x,
                max_storage_buffers,
            ),
            strict=True,
        )
    )
    return Reservation(
        c, k, profile_cap, requested_cap, reference_bytes, buffers, device, host, total, limits
    )


def _check_model(problem: MeshlessProblem) -> dict[str, Any]:
    t = problem.training
    _require(
        (len(problem.states), len(problem.actions)) == (6, 2)
        and problem.training_method == "harmonic_vi"
        and type(problem.use_gauss_newton) is bool
        and not problem.use_gauss_newton
        and problem.terminal_lqr is None
        and problem.cost is None
        and problem.substeps == 1
        and problem.critic_hidden_layers == (14, 14)
        and (t.points, t.validation_points, t.batch_size, t.updates, t.warmup, t.block_size)
        == (N, V, B, 2, 0, 5)
        and t.seed in SEEDS
        and getattr(t, "vi_tolerance", 0.0) == 0,
        "unsupported roster",
    )
    ir = compile_expression_graph(
        problem.dynamics, [v.name for v in (*problem.states, *problem.actions)]
    )
    _require(1 <= len(ir["nodes"]) <= 256, "unsupported graph size")
    return ir


def _targets(raw: Any, n: int) -> tuple[np.ndarray, np.ndarray, int]:
    _require(type(raw) is dict and set(raw) == {"scores", "mask"}, "target fields")
    score = _array(raw["scores"], (n,), "f32")
    mask = _array(raw["mask"], (n,), "u32")
    _require(
        np.all(mask <= 1) and np.all((score >= 0) & (score <= 1)) and np.all(score[mask == 0] == 1),
        "target mask/score",
    )
    return score, mask, int(mask.sum())


def _empty_checkpoint(identity: dict[str, Any], params: Any) -> dict[str, Any]:
    p = _pack(params)
    zeros = _pack(tuple(np.zeros_like(a) for a in p))
    body = dict(
        identity=identity.copy(),
        update=0,
        clock=0,
        params=p,
        moments=zeros,
        variances=zeros,
        history=(),
        targets=None,
    )
    return {**body, "digest": _digest(body)}


class _RVISession:
    """One private owner-held capability; stale tickets never mutate state.

    No callback or live PyProxy crosses GPU awaits. Worker owns the object or
    a private registry wrapper; F7 keeps only passive descriptor/ticket data
    outside Python. No public route, runtime-memory estimate or device proof.
    """

    def __init__(
        self,
        owner: str,
        raw: dict[str, Any],
        *,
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
        from control_lab.optimization.optimal_control.webgpu_rvi_reference import (
            initial_parameters,
            reference_model,
        )

        _require(type(owner) is str and 0 < len(owner) <= 128, "owner")
        # Cap 0 refusal precedes any raw parsing, sampling or model allocation.
        _require(_integer(max_bytes, 0, _MAX), "resource cap")
        if not max_bytes:
            raise ResourceLimitError("RVI: reserva zero")
        encoded = _raw_bytes(raw)
        parsed = MeshlessProblem.from_dict(json.loads(encoded))
        ir = _check_model(parsed)
        original = budget(parsed, critic_only=True)
        self.reservation = reserve(
            capacity=capacity,
            graph_nodes=len(ir["nodes"]),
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
        rng = np.random.default_rng(np.random.SeedSequence(parsed.training.seed).spawn(2)[0])
        params = initial_parameters(rng, np.float32)
        typed_model = reference_model(parsed, params, np.float32)
        typed_model = {**typed_model, "substeps": 1}
        # reference_model owns domain, FP32 finitude, bounds and constant-divisor checks.
        _require(typed_model["ir"] == ir, "graph identity mismatch")
        model = MeshlessModel.from_problem(parsed)
        splits = model.sample_splits(N, V, 1, parsed.training.seed)
        split = {
            k: _array(splits[k].astype("<f4"), (n, 6), "f32")
            for k, n in (("train", N), ("validation", V), ("test", 1))
        }
        _require(
            len({tuple(row) for part in split.values() for row in part}) == N + V + 1,
            "rounded split collision",
        )
        self._identity = dict(
            version=VERSION,
            precision="fp32",
            scope="private_structural_unverified",
            owner=owner,
            token=secrets.token_hex(32),
            raw_hash=_sha(encoded),
            typed_hash=_sha(_canonical(parsed.to_dict())),
            split_hash=_digest(split),
            model_hash=_digest(typed_model),
            seed=parsed.training.seed,
        )
        self._raw: bytes | None = encoded
        self._typed: dict[str, Any] | None = parsed.to_dict()
        self._model = _freeze_tree(typed_model)
        self._split: dict[str, np.ndarray] | None = split
        self._nominal: np.ndarray | None = _array(
            np.asarray(parsed.nominal_action, dtype="<f4"), (2,), "f32"
        )
        self._rng: np.random.Generator | None = rng
        self._checkpoint: dict[str, Any] | None = _empty_checkpoint(self._identity, params)
        self._generation = 0
        self._state = "ready"
        self._pending: dict[str, Any] | None = None

    @property
    def token(self) -> str:
        return cast(str, self._identity["token"])

    def _auth(self, owner: str, token: str) -> None:
        _require(
            type(owner) is str
            and owner == self._identity["owner"]
            and type(token) is str
            and token == self.token,
            "foreign session",
        )
        _require(self._state != "closed", "closed session")

    def descriptor(self, owner: str, token: str) -> dict[str, Any]:
        self._auth(owner, token)
        _require(
            self._state == "ready" and cast(dict[str, Any], self._checkpoint)["update"] == 0,
            "descriptor only before training",
        )
        return dict(
            identity=self._identity.copy(),
            reservation=asdict(self.reservation),
            raw=json.loads(cast(bytes, self._raw)),
            typed=_copy_tree(self._typed),
            model=_copy_tree(self._model),
            split=_copy_tree(self._split),
            nominal=cast(np.ndarray, self._nominal).view(),
            checkpoint=self.export(owner, token),
        )

    def begin(self, owner: str, token: str) -> dict[str, Any]:
        self._auth(owner, token)
        _require(
            self._state == "ready" and cast(dict[str, Any], self._checkpoint)["update"] < 2,
            "update unavailable",
        )
        generation = self._generation + 1
        ticket = dict(
            identity=self._identity.copy(),
            generation=generation,
            update=cast(dict[str, Any], self._checkpoint)["update"] + 1,
            prior=cast(dict[str, Any], self._checkpoint)["digest"],
        )
        pending = dict(ticket=ticket, permutation=None)
        detached = _copy_tree(ticket)
        self._generation = generation
        self._pending = pending
        self._state = "active"
        return detached

    def _active(self, owner: str, token: str, ticket: Any) -> dict[str, Any]:
        self._auth(owner, token)
        _require(
            self._state == "active" and self._pending is not None and type(ticket) is dict,
            "no active update",
        )
        pending = cast(dict[str, Any], self._pending)
        _require(_raw_bytes(ticket) == _canonical(pending["ticket"]), "stale/forged ticket")
        return pending

    def _plateau(self, score: np.ndarray, mask: np.ndarray) -> bool:
        if cast(dict[str, Any], self._checkpoint)["update"] == 0:
            return False
        prior = cast(dict[str, Any], self._checkpoint)["targets"]["validation"]
        active = mask == 1
        return bool(
            np.array_equal(mask, prior["mask"])
            and np.array_equal(score[active], prior["scores"][active])
        )

    def permutation(
        self,
        owner: str,
        token: str,
        ticket: Any,
        active: int,
        validation: int,
        *,
        validation_unchanged: bool,
    ) -> dict[str, Any]:
        pending = self._active(owner, token, ticket)
        _require(
            pending["permutation"] is None
            and "validation_stop" not in pending
            and _integer(active, 1, N)
            and _integer(validation, 1, V)
            and type(validation_unchanged) is bool,
            "invalid reduced counts or repeated decision",
        )
        # This reduced flag is supplied by the Worker; it is NOT a scientific
        # attestation. Verify it against full validation arrays at the terminal
        # stop/commit boundary. RVI01 tests plateau before admissible count.
        if validation_unchanged:
            _require(
                cast(dict[str, Any], self._checkpoint)["update"] > 0
                and validation
                == cast(dict[str, Any], self._checkpoint)["history"][-1]["validation_active"],
                "invalid plateau observation",
            )
            receipt: dict[str, Any] = {
                "status": "validation_stop_pending",
                "indices": None,
                "digest": None,
            }
            pending["validation_stop"] = validation
            return receipt
        _require(active > P, "insufficient admissible coverage")
        # Keep the independent RNG as an object, never mutate the current RNG
        # until commit. Prepare all returned data before staging.
        rng = np.random.default_rng()
        rng.bit_generator.state = cast(np.random.Generator, self._rng).bit_generator.state
        permutation = _array(rng.permutation(active).astype("<u4"), (active,), "u32")
        receipt = {"status": "train", "indices": permutation.view(), "digest": _digest(permutation)}
        pending.update(
            permutation=permutation,
            active=active,
            validation=validation,
            next_rng=rng,
            clock=cast(dict[str, Any], self._checkpoint)["clock"] + math.ceil(active / B),
        )
        return receipt

    def stop(self, owner: str, token: str, ticket: Any, validation: Any) -> dict[str, Any]:
        pending = self._active(owner, token, ticket)
        _require(
            "validation_stop" in pending and pending["permutation"] is None,
            "no pending plateau stop",
        )
        score, mask, nv = _targets(validation, V)
        _require(
            nv == pending["validation_stop"] and self._plateau(score, mask),
            "claimed plateau does not match prior validation",
        )
        # Only the unchanged, already published checkpoint is returned. Its prior
        # targets are checkpoint metadata, NOT the final teacher. RVI04 retains
        # freshly computed teacher outputs for the current frozen critic; it
        # must not substitute these previous targets when the plateau stops.
        receipt = {
            "status": "validation_target_tolerance",
            "checkpoint": _copy_tree(self._checkpoint),
        }
        self._pending = None
        self._state = "stopped"
        return receipt

    def commit(self, owner: str, token: str, ticket: Any, result: Any) -> dict[str, Any]:
        pending = self._active(owner, token, ticket)
        _require(
            pending["permutation"] is not None
            and type(result) is dict
            and set(result)
            == {
                "params",
                "moments",
                "variances",
                "clock",
                "train",
                "validation",
                "permutation_hash",
                "completed",
            },
            "complete checkpoint fields",
        )
        _require(
            result["completed"] is True
            and _integer(result["clock"], 1, 48)
            and result["clock"] == pending["clock"]
            and type(result["permutation_hash"]) is str
            and result["permutation_hash"] == _digest(pending["permutation"]),
            "incomplete clock/permutation",
        )
        tscore, tmask, nt = _targets(result["train"], N)
        vscore, vmask, nv = _targets(result["validation"], V)
        _require((nt, nv) == (pending["active"], pending["validation"]), "mask count mismatch")
        _require(
            not self._plateau(vscore, vmask),
            "validation_target_tolerance: refusing post-plateau update",
        )
        params, moments, variances = (_pack(result[k]) for k in ("params", "moments", "variances"))
        _require(all(np.all(a >= 0) for a in variances), "negative variance")
        update = pending["ticket"]["update"]
        target = dict(
            train=dict(scores=tscore, mask=tmask), validation=dict(scores=vscore, mask=vmask)
        )
        entry = dict(
            update=update,
            clock=result["clock"],
            active=nt,
            validation_active=nv,
            permutation_hash=result["permutation_hash"],
            targets_hash=_digest(target),
        )
        body = dict(
            identity=self._identity.copy(),
            update=update,
            clock=result["clock"],
            params=params,
            moments=moments,
            variances=variances,
            history=(*cast(dict[str, Any], self._checkpoint)["history"], entry),
            targets=target,
        )
        candidate = {**body, "digest": _digest(body)}
        # Copy output before publication; even export allocation failure preserves prior.
        detached = _copy_tree(candidate)
        self._rng = pending["next_rng"]
        self._checkpoint = candidate
        self._pending = None
        self._state = "ready"
        return detached

    def export(self, owner: str, token: str) -> dict[str, Any]:
        self._auth(owner, token)
        return _copy_tree(self._checkpoint)

    def validate_import(self, owner: str, token: str, checkpoint: Any) -> dict[str, Any]:
        """Passive equality check of the last checkpoint only, never resume or GPU proof."""
        self._auth(owner, token)
        expected = cast(dict[str, Any], self._checkpoint)
        _require(type(checkpoint) is dict and set(checkpoint) == set(expected), "checkpoint fields")

        # Validate against an explicitly typed, bounded structural template before hashing.
        def check(a: Any, b: Any) -> None:
            if type(b) is dict:
                _require(type(a) is dict and set(a) == set(b), "checkpoint keys")
                for k in b:
                    check(a[k], b[k])
            elif type(b) is tuple:
                _require(type(a) in (tuple, list) and len(a) == len(b), "checkpoint length")
                for x, y in zip(a, b, strict=True):
                    check(x, y)
            elif type(b) is np.ndarray:
                _require(
                    type(a) is np.ndarray
                    and a.dtype == b.dtype
                    and a.shape == b.shape
                    and a.flags.c_contiguous
                    and np.isfinite(a).all()
                    and a.tobytes() == b.tobytes(),
                    "checkpoint array",
                )
            else:
                _require(type(a) is type(b) and a == b, "checkpoint identity/metadata")

        check(checkpoint, expected)
        return _copy_tree(expected)

    def abort(self, owner: str, token: str, ticket: Any, reason: str) -> None:
        self._active(owner, token, ticket)
        _require(
            type(reason) is str
            and reason
            in ("cancelled", "device_lost", "timeout", "invalid_readback", "resource_limit"),
            "abort reason",
        )
        self._pending = None
        self._state = "aborted"
        if reason == "cancelled":
            raise CancelledError("RVI: update cancelled; prior checkpoint retained")

    def close(self, owner: str, token: str) -> None:
        self._auth(owner, token)
        self._pending = None
        self._checkpoint = None
        self._model = None
        self._split = None
        self._raw = None
        self._typed = None
        self._nominal = None
        self._rng = None
        self._state = "closed"


# A single active private registry is intentional: independently admitting
# two complete inventories would violate the profile model. No public RPC
# declares these entry points. The Worker retains only the token and data,
# never the Python object across await.
_sessions: dict[str, _RVISession] = {}
_opening = False


def begin_rvi_session(
    owner: str,
    raw: dict[str, Any],
    *,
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
    _require(not _sessions and not _opening, "one active private session")
    _opening = True
    try:
        s = _RVISession(
            owner,
            raw,
            capacity=capacity,
            max_bytes=max_bytes,
            max_buffer_size=max_buffer_size,
            max_storage_binding=max_storage_binding,
            max_workgroups=max_workgroups,
            max_invocations=max_invocations,
            max_workgroup_size_x=max_workgroup_size_x,
            max_storage_buffers=max_storage_buffers,
        )
        _sessions[s.token] = s
        return s.token
    finally:
        _opening = False


def _get(owner: str, token: str) -> _RVISession:
    _require(type(token) is str and token in _sessions, "absent private session")
    s = _sessions[token]
    s._auth(owner, token)
    return s


def rvi_descriptor(owner: str, token: str) -> dict[str, Any]:
    return _get(owner, token).descriptor(owner, token)


def rvi_begin_update(owner: str, token: str) -> dict[str, Any]:
    return _get(owner, token).begin(owner, token)


def rvi_permutation(
    owner: str, token: str, ticket: Any, active: int, validation: int, *, validation_unchanged: bool
) -> dict[str, Any]:
    return _get(owner, token).permutation(
        owner, token, ticket, active, validation, validation_unchanged=validation_unchanged
    )


def rvi_stop(owner: str, token: str, ticket: Any, validation: Any) -> dict[str, Any]:
    return _get(owner, token).stop(owner, token, ticket, validation)


def rvi_commit(owner: str, token: str, ticket: Any, result: Any) -> dict[str, Any]:
    return _get(owner, token).commit(owner, token, ticket, result)


def rvi_export(owner: str, token: str) -> dict[str, Any]:
    return _get(owner, token).export(owner, token)


def rvi_validate_import(owner: str, token: str, checkpoint: Any) -> dict[str, Any]:
    return _get(owner, token).validate_import(owner, token, checkpoint)


def rvi_abort(owner: str, token: str, ticket: Any, reason: str) -> None:
    _get(owner, token).abort(owner, token, ticket, reason)


def rvi_close(owner: str, token: str) -> None:
    _get(owner, token).close(owner, token)
    del _sessions[token]
