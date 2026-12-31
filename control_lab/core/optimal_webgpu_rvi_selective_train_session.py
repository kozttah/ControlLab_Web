"""Private RVT01 fixed-roster training contract; structural, not GPU attestation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
import math
import secrets
from threading import RLock
from typing import Any, cast

import numpy as np

from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core import optimal_webgpu_rvi_selective_session as selective
from control_lab.core.meshless import (
    MeshlessProblem,
    harmonic_batch_size,
    harmonic_tape_bytes_per_row,
    parameter_count,
)
from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

VERSION = "optimal-webgpu-rvi-selective-train-session/1"
SCOPE = "private_selective_training_structural_unverified"
MODE = selective.MODE
GUARD_THRESHOLD = selective.GUARD_THRESHOLD
C = selective.CAPACITY
N, V, B, P = base.N, base.V, base.B, base.P
S = N + V
PACK_WORDS = 3 * P + 2 * S + 1
PACK_BYTES = 4 * PACK_WORDS
U2_CAP = 64 * 1024**2
Q01_CAP = 96 * 1024**2
Q01_WORK = 4_817_664
Q01_REFERENCE = 12_430_976
_Q01 = {
    "a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e": 0,
    "d7e00d15bb9e849efd78477045f9d2740cacb930e3b3acbff0bf2dfd54d63932": 9,
    "f3966e973ef6d8f148ddfd812a9296fe4f63699c6faa3432a86d2753a1c8453f": 17,
    "c0cf68eff7fc7d9c2e412317065d9c2ec5c6af32fa9c1ffbd34f65d34af87714": 7,
    "ec1fd15d396ed5e45dcd954dfed2dbeb480566e703a7651a205f93821722099d": 23,
    "3c18549e156af8407e57cd8db3ae80915b066a97a45de82b9eccee2152496974": 41,
}
_LANE_LAYOUT = (("score_f32_bits", 0, 8), ("presence_valid_initial_final", 8, 1))
_F32, _U32, _F64 = np.dtype("<f4"), np.dtype("<u4"), np.dtype("<f8")
_ABORT = (
    "cancelled",
    "device_lost",
    "timeout",
    "invalid_readback",
    "resource_limit",
    "numerically_uncertain",
)
# Synchronous operations only; independent historical registries still require
# F7's dedicated Worker isolation, not a claim of a process-global mutex.
_LOCK = RLock()
_sessions: dict[str, _TrainingSession] = {}
_opening = False


def _require(ok: Any, message: str) -> None:
    if not ok:
        raise ValidationError("RVT: " + message)


def _resource(ok: Any, message: str, **parameters: Any) -> None:
    if not ok:
        raise ResourceLimitError("RVT: " + message, parameters=parameters)


def _legacy_free() -> bool:
    return (
        not base._sessions
        and not base._opening
        and not selective._sessions
        and not selective._opening
    )


def _estimates(problem: MeshlessProblem) -> dict[str, int]:
    """Independently reproduce the public critic-only bound, fixed roster only."""
    t, d, m = problem.training, len(problem.states), len(problem.actions)
    _require(
        problem.profile == "mobile"
        and problem.actor_loss is not None
        and not problem.use_gauss_newton
        and problem.training_method == "harmonic_vi"
        and problem.substeps == 1,
        "budget formula domain",
    )
    critic = parameter_count(d, 1, problem.critic_hidden_layers)
    actor = parameter_count(d, m, problem.actor_hidden_layers)
    hidden = max(sum(problem.actor_hidden_layers), sum(problem.critic_hidden_layers))
    teacher_transitions = (t.updates + 1) * (t.points + t.validation_points) * (5 + 2 * m)
    forward = teacher_transitions * problem.substeps * 4
    tape_rows = min(harmonic_batch_size(problem), max(t.points, t.validation_points))
    auxiliary = tape_rows * harmonic_tape_bytes_per_row(problem) + (d + m + 4 * hidden + 24) * 8 * 8
    memory = (
        (critic + actor) * 8 * 16
        + (t.points + t.validation_points) * (6 * d + 4 * m + 24) * 8 * 4
        + t.batch_size * (d + m + 4 * hidden) * 8 * 8
        + auxiliary
    )
    return dict(
        estimated_bytes=memory,
        estimated_dynamics_evaluations=forward,
        estimated_reverse_stage_evaluations=forward,
        estimated_work_units=2 * forward,
        trace_points=0,
    )


def _audit_public_budget(problem: MeshlessProblem, *, q01: bool) -> dict[str, Any]:
    from control_lab.core.rpc_meshless import budget

    estimate = _estimates(problem)
    try:
        public = budget(problem, critic_only=True)
    except ResourceLimitError as exc:
        _require(q01 and type(exc.parameters) is dict, "unexpected public refusal")
        public = cast(dict[str, Any], exc.parameters)
        _require(
            all(public.get(k) == v for k, v in estimate.items())
            and public.get("max_bytes") == U2_CAP
            and public.get("max_dynamics_evaluations") == 4_000_000
            and public.get("max_trace_points") == 12_000
            and estimate["estimated_bytes"] == Q01_REFERENCE
            and estimate["estimated_work_units"] == Q01_WORK
            and Q01_WORK > 4_000_000
            and Q01_REFERENCE <= U2_CAP,
            "Q01 envelope differs from exact public refusal",
        )
        return dict(
            **estimate,
            public_status="resource_limit",
            public_profile=problem.profile,
            public_work_cap=4_000_000,
            work_cap=Q01_WORK,
            private_research=True,
        )
    _require(
        not q01 and all(public.get(k) == v for k, v in estimate.items()),
        "unexpected public admission/estimate",
    )
    return dict(
        **estimate,
        public_status="accepted",
        public_profile=problem.profile,
        public_work_cap=4_000_000,
        work_cap=4_000_000,
        private_research=False,
    )


@dataclass(frozen=True)
class TrainingReservation:
    capacity: int
    graph_nodes: int
    profile_cap: int
    requested_cap: int
    base_reservation: base.Reservation
    policy: str
    extra_explicit: tuple[tuple[str, int], ...]
    extra_explicit_bytes: int
    ds_local_modeled: int
    extra_device_bytes: int
    extra_host_bytes: int
    total_bytes: int
    staging_bytes: int
    progress_bytes: int
    pack_bytes: int
    boundary_bytes: int
    audit_boundary_cap: int
    audit_disk_cap: int


def reserve_train(
    *,
    graph_nodes: int,
    q01: bool,
    reference_bytes: int,
    capacity: int,
    max_bytes: int,
    max_buffer_size: int,
    max_storage_binding: int,
    max_workgroups: int,
    max_invocations: int,
    max_workgroup_size_x: int,
    max_storage_buffers: int,
) -> TrainingReservation:
    """Pure model of the new private inventory; never a measured heap."""
    _require(type(q01) is bool and type(graph_nodes) is int, "reservation roster")
    _require(graph_nodes in ((90,) if q01 else (79, 70)), "reservation graph")
    expected_ref = {79: 12_502_976, 70: 12_520_576, 90: Q01_REFERENCE}[graph_nodes]
    _require(type(reference_bytes) is int and reference_bytes == expected_ref, "reference bytes")
    _require(type(capacity) is int and capacity == C, "fixed capacity")
    cap = Q01_CAP if q01 else U2_CAP
    _require(base._integer(max_bytes, 0, base._MAX), "requested bytes")
    _resource(0 < max_bytes <= cap, "private cap", requested_cap=max_bytes, profile_cap=cap)
    _resource(
        base._integer(max_storage_buffers, 8, (1 << 53) - 1)
        and base._integer(max_workgroups, math.ceil(PACK_WORDS / 64), (1 << 53) - 1),
        "device training bindings/workgroups",
    )
    # Base reserve is a pure arithmetic helper with only two cap labels.
    # Use its larger algebraic branch for Q01 and substitute the explicitly
    # approved private cap in our returned plan. The parsed/public profile is unchanged.
    stock = base.reserve(
        capacity=capacity,
        graph_nodes=graph_nodes,
        profile="desktop" if q01 else "mobile",
        requested_cap=max_bytes,
        reference_bytes=reference_bytes,
        max_buffer_size=max_buffer_size,
        max_storage_binding=max_storage_binding,
        max_workgroups=max_workgroups,
        max_invocations=max_invocations,
        max_workgroup_size_x=max_workgroup_size_x,
        max_storage_buffers=max_storage_buffers,
    )
    stock = replace(stock, profile_cap=cap)
    physical, guard, staging = 8 * (graph_nodes + 46), 400 * C, 512 * C
    staging_delta = staging - 112 * C
    current_meta, lane_witness = 400 * S, 36 * S
    explicit = (
        ("physics_hi_lo", physical),
        ("guard_metadata", guard),
        ("terminal_staging_delta", staging_delta),
        ("metadata_current", current_meta),
        ("lane_witness", lane_witness),
    )
    e, extra = physical + guard + staging_delta, current_meta + lane_witness
    local = 4 * (graph_nodes + 128) * 8 * C
    device = 2 * (e + local + extra)
    host = 4 * (e + extra) + 2 * physical + 2 * 1024**2
    total = stock.total_bytes + device + host
    _resource(
        all(
            n <= min(max_buffer_size, max_storage_binding)
            for n in (physical, guard, current_meta, lane_witness)
        )
        and staging <= max_buffer_size
        and total <= min(cap, max_bytes),
        "integral reservation",
        estimated_bytes=total,
        requested_cap=max_bytes,
        profile_cap=cap,
    )
    # Bound one detached external audit record including all actual native
    # teacher/metadata/witness words, packed checkpoint, permutation and metadata.
    boundary = 4 * S * (28 + 100 + 9) + PACK_BYTES + 4 * N + 16 * 1024
    _resource(boundary <= 2 * 1024**2 and 41 * boundary <= 64 * 1024**2, "audit packet envelope")
    return TrainingReservation(
        C,
        graph_nodes,
        cap,
        max_bytes,
        stock,
        "q01_private_research_96mib" if q01 else "u2_fixed_64mib",
        explicit,
        e + extra,
        local,
        device,
        host,
        total,
        staging,
        128,
        PACK_BYTES,
        boundary,
        2 * 1024**2,
        64 * 1024**2,
    )


def _bytes(raw: Any, length: int, message: str) -> bytes:
    _require(type(raw) is bytes and len(raw) == length, message)
    return raw


def _split_pack(raw_le: bytes) -> dict[str, Any]:
    raw = _bytes(raw_le, PACK_BYTES, "checkpoint packed bytes")
    words = np.frombuffer(raw, dtype=_U32)
    values = words.view(_F32)
    params = tuple(selective.unpack_rvsp_params(raw[i * P * 4 : (i + 1) * P * 4]) for i in range(3))
    score, mask = values[3 * P : 3 * P + S], words[3 * P + S : 3 * P + 2 * S]
    return dict(
        params=params[0],
        moments=params[1],
        variances=params[2],
        train={"scores": score[:N], "mask": mask[:N]},
        validation={"scores": score[N:], "mask": mask[N:]},
        clock=int(words[-1]),
    )


def _validation_pack(raw_le: bytes) -> dict[str, np.ndarray]:
    raw = _bytes(raw_le, 8 * V, "validation packed bytes")
    words = np.frombuffer(raw, dtype=_U32)
    return {"scores": words[:V].view(_F32), "mask": words[V:]}


def _network_bytes(checkpoint: dict[str, Any]) -> bytes:
    return b"".join(
        a.tobytes(order="C") for key in ("params", "moments", "variances") for a in checkpoint[key]
    )


class _TrainingSession:
    def __init__(
        self,
        owner: str,
        raw: dict[str, Any],
        *,
        mode: str,
        capacity: int,
        max_bytes: int,
        **device: int,
    ):
        from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
        from control_lab.optimization.optimal_control.webgpu_rvi_reference import (
            initial_parameters,
            reference_model,
        )

        _require(type(owner) is str and 0 < len(owner) <= 128, "owner")
        _require(type(mode) is str and mode == MODE, "explicit mask-only")
        _require(base._integer(max_bytes, 0, base._MAX), "resource cap")
        _resource(max_bytes != 0, "cap zero")
        encoded = base._raw_bytes(raw)
        parsed = MeshlessProblem.from_dict(json.loads(encoded))
        typed = parsed.to_dict()
        typed_hash = base._sha(base._canonical(typed))
        q01 = typed_hash in _Q01
        _require(q01 or typed_hash in selective._ROSTER, "exact typed roster")
        if q01:
            profile, seed, k, updates = "q01", _Q01[typed_hash], 90, 40
        else:
            profile, seed, k = selective._ROSTER[typed_hash]
            updates = 2
        spec = parsed.training
        _require(
            (len(parsed.states), len(parsed.actions)) == (6, 2)
            and parsed.training_method == "harmonic_vi"
            and not parsed.use_gauss_newton
            and parsed.terminal_lqr is None
            and parsed.cost is None
            and parsed.substeps == 1
            and parsed.dt == 0.18
            and parsed.critic_hidden_layers == (14, 14)
            and parsed.profile == "mobile"
            and (
                spec.points,
                spec.validation_points,
                spec.batch_size,
                spec.updates,
                spec.warmup,
                spec.block_size,
                spec.seed,
            )
            == (N, V, B, updates, 0, 5, seed)
            and getattr(spec, "vi_tolerance", 0.0) == 0
            and tuple(parsed.nominal_action) == (0, 0),
            "fixed profile/seed/updates",
        )
        ir = compile_expression_graph(
            parsed.dynamics, [v.name for v in (*parsed.states, *parsed.actions)]
        )
        _require(len(ir["nodes"]) == k, "fixed graph")
        admission = _audit_public_budget(parsed, q01=q01)
        self.reservation = reserve_train(
            graph_nodes=k,
            q01=q01,
            reference_bytes=admission["estimated_bytes"],
            capacity=capacity,
            max_bytes=max_bytes,
            **device,
        )
        rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(2)[0])
        params = initial_parameters(rng, np.float32)
        legacy = reference_model(parsed, params, np.float32)
        physical = reference_model(parsed, tuple(a.astype(_F64) for a in params), np.float64)
        _require(legacy["ir"] == ir and physical["ir"] == ir, "raw/rounded graph")
        raw_physics, layout = selective._physical_vector(physical, parsed.nominal_action)
        hi_lo, residual, _ = selective._split_physics(raw_physics)
        secondary = dict(legacy)
        for key, _ in selective._GEOMETRY:
            secondary[key] = legacy[key].astype(_F64)
        rounded_raw, secondary_layout = selective._physical_vector(secondary, parsed.nominal_action)
        represented = selective._readonly64(rounded_raw.astype(_F32).astype(_F64))
        _require(
            secondary_layout == layout and represented.tobytes() == hi_lo[0].astype(_F64).tobytes(),
            "represented physics mismatch",
        )
        model = MeshlessModel.from_problem(parsed)
        model_points = model.sample_splits(N, V, 1, seed)
        _require(set(model_points) == {"train", "validation", "test"}, "split fields")
        split = {
            key: base._array(model_points[key].astype(_F32), (count, 6), "f32")
            for key, count in (("train", N), ("validation", V), ("test", 1))
        }
        _require(
            len({tuple(row) for part in split.values() for row in part}) == N + V + 1,
            "rounded split collision",
        )
        legacy = {**legacy, "substeps": 1}
        nominal = base._array(np.asarray(parsed.nominal_action, dtype=_F32), (2,), "f32")
        self._data: dict[str, Any] | None = dict(
            raw=json.loads(encoded),
            typed=typed,
            model=base._freeze_tree(legacy),
            split=split,
            nominal=nominal,
            physical_raw=raw_physics,
            physics_layout=layout,
            physics_hi_lo=hi_lo,
            physics_residual=residual,
            represented=represented,
            representation_residual_max=float(np.max(np.abs(residual), initial=0)),
            metadata_layout=selective._METADATA_LAYOUT,
            status_codes=selective._STATUS,
            metadata_words=selective.METADATA_WORDS,
            terminal_words=selective.TERMINAL_WORDS,
            physics_binding=selective.PHYSICS_BINDING,
            metadata_binding=selective.METADATA_BINDING,
            lane_words=9,
            lane_layout=_LANE_LAYOUT,
            admission=admission,
        )
        self._identity = dict(
            version=VERSION,
            scope=SCOPE,
            mode=MODE,
            precision="fp32_mask_ds",
            guard_threshold=GUARD_THRESHOLD,
            owner=owner,
            token=secrets.token_hex(32),
            profile=profile,
            seed=seed,
            updates=updates,
            raw_hash=base._sha(encoded),
            typed_hash=typed_hash,
            split_hash=base._digest(split),
            snapshot_hash=base._digest(params),
            legacy_model_hash=base._digest(legacy),
            physical_hash=base._sha(raw_physics.tobytes()),
            represented_hash=base._sha(represented.tobytes()),
            hi_lo_hash=base._digest(hi_lo),
            physics_layout_hash=base._digest(layout),
            residual_hash=base._sha(residual.tobytes()),
            abi_hash=base._digest(
                (
                    selective._METADATA_LAYOUT,
                    selective._STATUS,
                    selective.METADATA_WORDS,
                    selective.TERMINAL_WORDS,
                    selective.PHYSICS_BINDING,
                    selective.METADATA_BINDING,
                    _LANE_LAYOUT,
                    PACK_WORDS,
                )
            ),
            reservation_hash=base._digest(asdict(self.reservation)),
            admission_hash=base._digest(admission),
        )
        self._checkpoint: dict[str, Any] | None = base._empty_checkpoint(self._identity, params)
        self._rng: np.random.Generator | None = rng
        self._generation = 0
        self._state = "ready"
        self._pending: dict[str, Any] | None = None
        self._descriptor_issued = False

    @property
    def token(self) -> str:
        return cast(str, self._identity["token"])

    def auth(self, owner: str, token: str, *, cleanup: bool = False) -> None:
        _require(
            type(owner) is str
            and owner == self._identity["owner"]
            and type(token) is str
            and token == self.token
            and self._state != "closed",
            "foreign/closed",
        )
        _require(cleanup or _legacy_free(), "legacy registry overlap")

    def descriptor(self) -> dict[str, Any]:
        _require(
            self._state == "ready"
            and cast(dict[str, Any], self._checkpoint)["update"] == 0
            and not self._descriptor_issued,
            "descriptor only once",
        )
        out = selective._detach_tree(
            dict(
                identity=self._identity,
                reservation=asdict(self.reservation),
                checkpoint=self._checkpoint,
                **cast(dict[str, Any], self._data),
            )
        )
        self._descriptor_issued = True
        return out

    def begin(self) -> dict[str, Any]:
        _require(
            self._descriptor_issued
            and self._state == "ready"
            and cast(dict[str, Any], self._checkpoint)["update"] < self._identity["updates"],
            "update unavailable",
        )
        generation = self._generation + 1
        ticket = dict(
            identity=self._identity.copy(),
            generation=generation,
            update=cast(dict[str, Any], self._checkpoint)["update"] + 1,
            prior=cast(dict[str, Any], self._checkpoint)["digest"],
        )
        out = selective._detach_tree(ticket)
        self._pending = dict(ticket=ticket, permutation=None)
        self._generation = generation
        self._state = "active"
        return out

    def active(self, ticket: Any) -> dict[str, Any]:
        _require(
            self._state == "active" and self._pending is not None and type(ticket) is dict,
            "no active update",
        )
        pending = cast(dict[str, Any], self._pending)
        _require(
            base._raw_bytes(ticket) == base._canonical(pending["ticket"]), "stale/forged ticket"
        )
        return pending

    def plateau(self, score: np.ndarray, mask: np.ndarray) -> bool:
        if cast(dict[str, Any], self._checkpoint)["update"] == 0:
            return False
        prior = cast(dict[str, Any], self._checkpoint)["targets"]["validation"]
        active = mask == 1
        return bool(
            np.array_equal(mask, prior["mask"])
            and np.array_equal(score[active], prior["scores"][active])
        )

    def permutation(
        self, ticket: Any, active: int, validation: int, *, validation_unchanged: bool
    ) -> dict[str, Any]:
        pending = self.active(ticket)
        _require(
            pending["permutation"] is None
            and "validation_stop" not in pending
            and base._integer(active, 1, N)
            and base._integer(validation, 1, V)
            and type(validation_unchanged) is bool,
            "invalid reduced counts or repeated decision",
        )
        if validation_unchanged:
            _require(
                cast(dict[str, Any], self._checkpoint)["update"] > 0
                and validation
                == cast(dict[str, Any], self._checkpoint)["history"][-1]["validation_active"],
                "invalid plateau observation",
            )
            receipt = {"status": "validation_stop_pending", "indices": None, "digest": None}
            pending["validation_stop"] = validation
            return receipt
        _require(active > P, "insufficient admissible coverage")
        rng = np.random.default_rng()
        rng.bit_generator.state = cast(np.random.Generator, self._rng).bit_generator.state
        indices = base._array(rng.permutation(active).astype(_U32), (active,), "u32")
        receipt = selective._detach_tree(
            dict(status="train", indices=indices, digest=base._digest(indices))
        )
        pending.update(
            permutation=indices,
            active=active,
            validation=validation,
            next_rng=rng,
            clock=cast(dict[str, Any], self._checkpoint)["clock"] + math.ceil(active / B),
        )
        return receipt

    def stop(self, ticket: Any, validation_le: bytes) -> dict[str, Any]:
        pending = self.active(ticket)
        _require(
            "validation_stop" in pending and pending["permutation"] is None,
            "no pending plateau stop",
        )
        score, mask, nv = base._targets(_validation_pack(validation_le), V)
        _require(nv == pending["validation_stop"] and self.plateau(score, mask), "plateau mismatch")
        out = dict(
            status="validation_target_tolerance",
            checkpoint=selective._detach_tree(self._checkpoint),
        )
        self._pending = None
        self._state = "stopped"
        return out

    def commit(
        self, ticket: Any, packed_le: bytes, permutation_hash: str, *, completed: bool
    ) -> dict[str, Any]:
        pending = self.active(ticket)
        _require(
            pending["permutation"] is not None
            and completed is True
            and type(permutation_hash) is str
            and permutation_hash == base._digest(pending["permutation"]),
            "incomplete or wrong permutation",
        )
        result = _split_pack(packed_le)
        _require(
            base._integer(
                result["clock"], 1, cast(int, self._identity["updates"]) * math.ceil(N / B)
            )
            and result["clock"] == pending["clock"],
            "clock mismatch",
        )
        tscore, tmask, nt = base._targets(result["train"], N)
        vscore, vmask, nv = base._targets(result["validation"], V)
        _require((nt, nv) == (pending["active"], pending["validation"]), "mask count mismatch")
        _require(not self.plateau(vscore, vmask), "refusing post-plateau update")
        params, moments, variances = (result[k] for k in ("params", "moments", "variances"))
        _require(all(np.all(a >= 0) for a in variances), "negative variance")
        target = dict(
            train=dict(scores=tscore, mask=tmask), validation=dict(scores=vscore, mask=vmask)
        )
        update = pending["ticket"]["update"]
        entry = dict(
            update=update,
            clock=result["clock"],
            active=nt,
            validation_active=nv,
            permutation_hash=permutation_hash,
            targets_hash=base._digest(target),
            prior=pending["ticket"]["prior"],
            snapshot_hash=base._digest(params),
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
        candidate = {**body, "digest": base._digest(body)}
        # Independent detached output prepared before committing RNG/checkpoint.
        detached = selective._detach_tree(candidate)
        self._rng = pending["next_rng"]
        self._checkpoint = candidate
        self._pending = None
        self._state = "complete" if update == self._identity["updates"] else "ready"
        return detached

    def abort(self, ticket: Any, reason: str) -> None:
        self.active(ticket)
        _require(type(reason) is str and reason in _ABORT, "abort reason")
        self._pending = None
        self._state = "aborted"
        if reason == "cancelled":
            raise CancelledError("RVT: update cancelled; prior checkpoint retained")

    def status(self) -> dict[str, Any]:
        return dict(
            scope=SCOPE,
            state=self._state,
            generation=self._generation,
            committed=cast(dict[str, Any], self._checkpoint)["update"],
            clock=cast(dict[str, Any], self._checkpoint)["clock"],
            planned=self._identity["updates"],
            checkpoint_digest=cast(dict[str, Any], self._checkpoint)["digest"],
        )

    def close(self) -> None:
        self._pending = None
        self._checkpoint = None
        self._data = None
        self._rng = None
        self._state = "closed"


def begin_rvt_session(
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
    mode: str = MODE,
) -> str:
    global _opening
    with _LOCK:
        _require(not _opening and not _sessions and _legacy_free(), "one isolated session")
        _opening = True
        try:
            s = _TrainingSession(
                owner,
                raw,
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
            _sessions[s.token] = s
            return s.token
        finally:
            _opening = False


def _get(owner: str, token: str, *, cleanup: bool = False) -> _TrainingSession:
    _require(type(token) is str and token in _sessions, "absent private session")
    s = _sessions[token]
    s.auth(owner, token, cleanup=cleanup)
    return s


def rvt_descriptor(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).descriptor()


def rvt_begin_update(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).begin()


def rvt_permutation(
    owner: str, token: str, ticket: Any, active: int, validation: int, *, validation_unchanged: bool
) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).permutation(
            ticket, active, validation, validation_unchanged=validation_unchanged
        )


def rvt_commit(
    owner: str,
    token: str,
    ticket: Any,
    packed_le: bytes,
    permutation_hash: str,
    *,
    completed: bool = True,
) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).commit(ticket, packed_le, permutation_hash, completed=completed)


def rvt_stop(owner: str, token: str, ticket: Any, validation_le: bytes) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).stop(ticket, validation_le)


def rvt_export(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return selective._detach_tree(_get(owner, token)._checkpoint)


def rvt_network_bytes(owner: str, token: str) -> bytes:
    # Passive binary copy, not permission for repeated host training round-trips.
    with _LOCK:
        return _network_bytes(cast(dict[str, Any], _get(owner, token)._checkpoint))


def rvt_split_bytes(owner: str, token: str) -> bytes:
    with _LOCK:
        s = _get(owner, token)
        return b"".join(
            cast(dict[str, Any], s._data)["split"][key].tobytes() for key in ("train", "validation")
        )


def rvt_physics_bytes(owner: str, token: str) -> bytes:
    with _LOCK:
        return cast(dict[str, Any], _get(owner, token)._data)["physics_hi_lo"].tobytes()


def rvt_status(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).status()


def rvt_abort(owner: str, token: str, ticket: Any, reason: str) -> None:
    with _LOCK:
        _get(owner, token, cleanup=True).abort(ticket, reason)


def rvt_close(owner: str, token: str) -> None:
    with _LOCK:
        _get(owner, token, cleanup=True).close()
        del _sessions[token]
