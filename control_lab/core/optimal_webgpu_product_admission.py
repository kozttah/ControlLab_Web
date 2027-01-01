"""Experimental product preflight for the initial fixed-layout VI+C/RBC plan.

Mathematical and prospective resource eligibility only. It neither opens a
session nor attests a device, and does not authorize the historical private
fixture routes. Native execution and publication require separate gates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.core.rpc_meshless import budget
from control_lab.diagnostics import ResourceLimitError, UnsupportedModelError, ValidationError

VERSION = "optimal-webgpu-product-admission/1"
N, V, B, CAPACITY, CRITIC_P, ACTOR_P = 1536, 96, 64, 256, 323, 338
HORIZON = 16
MAX_UPDATES = 40
MAX_EPOCHS = 80
_LIMITS = (
    "max_buffer_size",
    "max_storage_binding",
    "max_workgroups",
    "max_invocations",
    "max_workgroup_size_x",
    "max_storage_buffers",
)
_SAFE_INTEGER = (1 << 53) - 1


@dataclass(frozen=True)
class ProductVIAdmission:
    problem: MeshlessProblem
    ir: dict[str, Any]
    mode: str
    public_budget: dict[str, Any]
    resource_plan: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """Never advertise mathematical eligibility as runtime support."""
        return {
            "version": VERSION,
            "eligibility": "eligible",
            "runtime_available": False,
            "runtime_reason": "gate_closed",
            "mode": self.mode,
            "profile": self.problem.profile,
            "points": N,
            "validation_points": V,
            "batch_size": B,
            "critic_updates": self.problem.training.updates,
            "actor_epochs": self.problem.actor_loss.pretrain.epochs
            if self.problem.actor_loss is not None
            else 0,
            "horizon": HORIZON,
            "graph_nodes": len(self.ir["nodes"]),
            "public_budget": dict(self.public_budget),
            "resource_plan": dict(self.resource_plan),
        }


def _profile(ok: Any, field: str) -> None:
    if not ok:
        raise UnsupportedModelError(
            "Configuração fora do perfil inicial WebGPU experimental.",
            parameters={"engine": "webgpu", "reason": "unsupported_profile", "field": field},
        )


def _resource(ok: Any, message: str, **parameters: Any) -> None:
    if not ok:
        raise ResourceLimitError(
            message, parameters={"engine": "webgpu", "reason": "resource_limit", **parameters}
        )


def _mode(problem: MeshlessProblem) -> str:
    t, loss = problem.training, problem.actor_loss
    _profile((len(problem.states), len(problem.actions)) == (6, 2), "dimensions")
    _profile(problem.actor_hidden_layers == problem.critic_hidden_layers == (14, 14), "network")
    _profile(problem.training_method == "harmonic_vi", "training_method")
    _profile(not problem.use_gauss_newton, "use_gauss_newton")
    _profile(problem.terminal_lqr is None, "target")
    _profile(problem.cost is None, "cost")
    _profile(problem.substeps == 1, "substeps")
    _profile(
        (t.points, t.validation_points, t.batch_size, t.warmup, t.block_size) == (N, V, B, 0, 5),
        "training.layout",
    )
    _profile(1 <= t.updates <= MAX_UPDATES, "training.updates")
    _profile(problem.test_battery.action_selection == "actor", "test_battery.action_selection")
    _profile(loss is not None, "actor_loss")
    assert loss is not None
    _profile(loss.horizon == HORIZON, "actor_loss.horizon")
    _profile(
        loss.refinement.epochs == 0 and 1 <= loss.pretrain.epochs <= MAX_EPOCHS, "actor_loss.epochs"
    )
    w = loss.pretrain.weights
    weights = (w.r, w.b, w.c, w.d, w.e)
    _profile(
        weights in ((0.0, 0.0, 1.0, 0.0, 0.0), (1.0, 1.0, 1.0, 0.0, 0.0)),
        "actor_loss.pretrain.weights",
    )
    return "C" if w.r == 0 else "RBC"


def _geometry(problem: MeshlessProblem) -> None:
    """Profile constraints mirrored by F6's typed model packing."""
    _profile(0 < problem.dt <= 1 and np.float32(problem.dt) > 0, "dt")
    for state in problem.states:
        _profile(
            -1 <= state.lower < state.upper <= 1 and state.upper - state.lower >= 1e-3, "states"
        )
    for action in problem.actions:
        _profile(
            -1 <= action.lower < action.upper <= 1
            and np.float32(action.lower) < np.float32(action.upper),
            "actions",
        )


def _graph(problem: MeshlessProblem) -> dict[str, Any]:
    try:
        ir = compile_expression_graph(
            problem.dynamics, [v.name for v in (*problem.states, *problem.actions)]
        )
    except ResourceLimitError as exc:
        raise ResourceLimitError(
            str(exc),
            parameters={**(exc.parameters or {}), "engine": "webgpu", "reason": "resource_limit"},
        ) from exc
    except ValidationError as exc:
        raise UnsupportedModelError(
            "Grafo de dinâmica não disponível no perfil WebGPU inicial.",
            parameters={"engine": "webgpu", "reason": "unsupported_profile", "field": "dynamics"},
        ) from exc
    nodes = ir["nodes"]
    _profile(1 <= len(nodes) <= 256, "dynamics.graph_nodes")
    for node in nodes:
        op = node["opcode"]
        _profile(op in (0, 1, 2, 3, 4, 5, 6, 7, 9), "dynamics.operator")
        if op == 0:
            # The selective double-single branch has this magnitude guard.
            _profile(abs(node["c"]) <= 4096, "dynamics.constant")
        if op == 7:
            divisor = nodes[node["b"]]
            _profile(
                divisor["opcode"] == 0 and np.float32(divisor["c"]) != 0, "dynamics.denominator"
            )
    return ir


def _reserve(
    problem: MeshlessProblem,
    mode: str,
    graph_nodes: int,
    reference_bytes: int,
    requested_cap: int | None,
    device_limits: Mapping[str, int] | None,
) -> dict[str, Any]:
    """Bound the sequential source and actor device lifetimes.

    The Product Worker must await all source readbacks and destroy its source
    GPU buffers before allocating the separate actor model. Retain *all* source
    host/reference budget in both phases; do not rely on JS garbage collection.
    Bound active rows by N, not a fixture-specific count. Compiler/driver heaps
    are unmeasured; audited diagnostic spools are excluded from this lean plan.
    """
    from control_lab.core.optimal_webgpu_rvi_session import reserve

    cap = (64 if problem.profile == "mobile" else 256) * 1024**2
    req = cap if requested_cap is None else requested_cap
    _resource(
        type(req) is int and 0 < req <= cap,
        "Limite de memória WebGPU inválido.",
        requested_cap=req,
        profile_cap=cap,
    )
    limits = dict.fromkeys(_LIMITS, _SAFE_INTEGER) if device_limits is None else dict(device_limits)
    _resource(
        set(limits) == set(_LIMITS)
        and all(type(v) is int and 1 <= v <= _SAFE_INTEGER for v in limits.values()),
        "Limites de dispositivo WebGPU inválidos.",
    )
    try:
        stock = reserve(
            capacity=CAPACITY,
            graph_nodes=graph_nodes,
            profile=problem.profile,
            requested_cap=req,
            reference_bytes=reference_bytes,
            **limits,
        )
    except ResourceLimitError as exc:
        raise ResourceLimitError(
            str(exc),
            parameters={**(exc.parameters or {}), "engine": "webgpu", "reason": "resource_limit"},
        ) from exc
    c, k, s, p = CAPACITY, graph_nodes, N + V, ACTOR_P
    # Selective source additions (RVT lean): physical hi/lo, metadata, staging,
    # lane witnesses, local DS tape, complete host copies and staging reserve.
    physical, guard, staging = 8 * (k + 46), 400 * c, 512 * c
    current, witness = 400 * s, 36 * s
    staging_delta = staging - 112 * c
    extras = physical + guard + staging_delta
    extra_meta = current + witness
    local = 4 * (k + 128) * 8 * c
    source_device = stock.device_bytes + 2 * (extras + local + extra_meta)
    source_host = (
        stock.host_bytes
        + stock.reference_bytes
        + 4 * (extras + extra_meta)
        + 2 * physical
        + 2 * 1024**2
    )
    source = source_device + source_host
    rows, batches, visits = N, math.ceil(N / B), B * HORIZON
    # C/RBC actor lean inventory; upper-bound all N active training rows.
    pack_bytes = 4 * (7 * p + 56)
    actor_buffers = (
        rows * 36,
        4 * rows,
        12 * p,
        4 * B * p,
        4 * B * p,
        4 * B * 12,
        16 * p,
        4 * p,
        4 * 21 * visits,
        4 * (B + 4),
        224,
        8 * batches,
        pack_bytes,
        pack_bytes,
        4 * (1 + 8 * B),
        4 * 24 * B,
        4 * 100 * B,
    ) + ((4, 4) if mode == "RBC" else ())
    # One-shot source/actor handoff, with same-source and actor coexistence.
    frozen, status = 4 * CRITIC_P, 32
    handoff_buffers = (status, frozen, 40 * rows + 12 * CRITIC_P + frozen + status)
    # The actor no longer borrows the live source buffers. Budget its own
    # physical/model copies, twice the DS-local tape and twice the stock RK4
    # tape at actor batch B (conservatively retains the source's 8 candidate
    # lanes per row even though the actor score only tests one candidate).
    actor_model_buffers = (4 * (k + 43 + CRITIC_P), physical)
    actor_rk4_local = 4 * B * 8 * 4 * k * 2
    actor_ds_local = 4 * (k + 128) * 8 * B
    actor_model_and_tape = 6 * sum(actor_model_buffers) + 2 * (actor_rk4_local + actor_ds_local)
    actor = 6 * sum(actor_buffers) + 2 * 1024**2 + actor_model_and_tape
    handoff = 6 * sum(handoff_buffers) + 2 * 1024**2
    history = 4 * 1024**2
    # Final/plateau boundary readback all S rows, raw teacher + metadata +
    # witness, with four copies (device map, JS, bridge, Python).
    boundary = 4 * s * (24 + 4 + 100 + 9) * 4
    largest = max(
        physical,
        guard,
        staging,
        current,
        witness,
        *actor_buffers,
        *handoff_buffers,
        *actor_model_buffers,
    )
    _resource(
        largest <= min(limits["max_buffer_size"], limits["max_storage_binding"])
        and limits["max_storage_buffers"] >= 8
        and limits["max_workgroups"] >= math.ceil((7 * p + 56) / 64)
        and limits["max_invocations"] >= 64
        and limits["max_workgroup_size_x"] >= 64,
        "Dispositivo WebGPU insuficiente para a reserva.",
        largest_buffer=largest,
    )
    # Source checkpoint history is bounded by MAX_UPDATES and already
    # covered by stock.host_bytes' 8 MiB metadata/serialization reserve.
    # The separate 4 MiB actor-history increment only becomes live after the
    # source closes; retain the complete raw boundary allowance even then.
    source_peak = source + boundary
    actor_peak = source_host + actor + handoff + history + boundary
    total = max(source_peak, actor_peak)
    _resource(
        total <= req,
        "Reserva WebGPU composta excede o limite público.",
        total_bytes=total,
        requested_cap=req,
        profile_cap=cap,
    )
    return dict(
        methodology="prospective_sequential_residency_not_measured",
        sequential_source_release_required=True,
        capacity=c,
        graph_nodes=k,
        base_reservation={"gpu_buffers": [list(row) for row in stock.gpu_buffers]},
        extra_explicit=[
            ["physics_hi_lo", physical],
            ["guard_metadata", guard],
            ["terminal_staging_delta", staging_delta],
            ["metadata_current", current],
            ["lane_witness", witness],
        ],
        profile_cap=cap,
        requested_cap=req,
        reference_bytes=reference_bytes,
        source_bytes=source,
        source_device_bytes=source_device,
        retained_source_host_bytes=source_host,
        source_peak_bytes=source_peak,
        actor_bytes=actor,
        actor_model_and_tape_bytes=actor_model_and_tape,
        actor_peak_bytes=actor_peak,
        handoff_bytes=handoff,
        history_bytes=history,
        boundary_readback_bytes=boundary,
        total_bytes=total,
        device_limits_checked=device_limits is not None,
        max_active_rows=rows,
        max_batches=batches,
        largest_extra_buffer=largest,
    )


def admit_vi_product_problem(
    value: Any,
    *,
    requested_cap: int | None = None,
    device_limits: Mapping[str, int] | None = None,
) -> ProductVIAdmission:
    """Check configurability without hashes, private exceptions or GPU execution.

    This is an internal planning boundary. The production Worker must repeat
    the device-limit check on the actual adapter and enforce the returned
    resource plan, and a separate generalized runtime must consume the model.
    """
    problem = MeshlessProblem.from_dict(
        value.to_dict() if isinstance(value, MeshlessProblem) else value
    )
    mode = _mode(problem)
    _geometry(problem)
    ir = _graph(problem)
    try:
        public = budget(problem)  # Always *joint*, not critic-only.
    except ResourceLimitError as exc:
        raise ResourceLimitError(
            str(exc),
            parameters={
                **(exc.parameters or {}),
                "engine": "webgpu",
                "reason": "resource_limit",
                "stage": "public_joint_budget",
            },
        ) from exc
    plan = _reserve(
        problem, mode, len(ir["nodes"]), public["estimated_bytes"], requested_cap, device_limits
    )
    return ProductVIAdmission(problem, ir, mode, public, plan)
