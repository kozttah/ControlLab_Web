"""Bounded, interpreter-local RPC session for the harmonic control bench."""

from __future__ import annotations

import hashlib
import math
import secrets
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from threading import Lock
from typing import Any

import numpy as np

from control_lab.diagnostics import (
    CancelledError,
    NumericalInconclusiveError,
    ResourceLimitError,
    UnsupportedModelError,
    ValidationError,
    build_provenance,
    strict_json_dumps,
)
from control_lab.io.optimal_control import validate_optimal_control_record
from control_lab.optimization.optimal_control.adaptive import (
    AdaptiveMesh,
    AdaptiveStage,
    solve_adaptive,
)
from control_lab.optimization.optimal_control.policy import (
    PolicyProgress,
    PolicySolution,
    solve_policy,
)
from control_lab.optimization.optimal_control.rollout import rollout_policy
from control_lab.optimization.optimal_control.transport import (
    Transport,
    build_transport,
    make_adaptive_advance,
)

from .optimal_control import (
    CONTRACT_VERSION,
    GRID_LIMITS,
    OptimalControlProblem,
    _count,
    _invalid,
    _list,
    _number,
    _object,
)
from .optimal_kernel_dispatch import KernelRoute, resolve_kernel_route
from .rpc_support import _build_rpc_response

_MAX_TRACE_STEPS = 4096
_MAX_HISTORY_ROWS = 512
_MAX_PLOT_AXIS = 65
_MAX_MESH_NODES = 4_096
_MAX_MESH_TRIANGLES = 8_000
_LOCK = Lock()


@dataclass(frozen=True)
class _Session:
    token: str
    project_id: str
    project_revision: int
    config_hash: str
    transport: Transport
    solution: PolicySolution
    adaptive_status: str | None


# A new solve purges this before allocation. The Worker never serializes it.
_SESSION: _Session | None = None


def _identity(problem: OptimalControlProblem) -> tuple[dict[str, Any], str]:
    normalized = problem.to_dict()
    identity = normalized
    if problem.terminal_lqr is not None:
        identity = {
            **normalized,
            "target": {k: v for k, v in normalized["target"].items() if k != "use_local_lqr"},
        }
    canonical = strict_json_dumps(identity, sort_keys=True)
    return normalized, hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _response(
    req: dict[str, Any],
    problem: OptimalControlProblem,
    result: dict[str, Any],
    *,
    status: str = "success",
    diagnostics: Mapping[str, Any] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status=status,
        result=result,
        assumptions={
            "stationary": True,
            "continuous_time": True,
            "infinite_horizon": True,
            "cost_assurance": problem.cost_assurance,
        },
        diagnostics=diagnostics,
        provenance=build_provenance(req["operation"], model_revision=problem.model_revision),
        warnings=warnings,
        error=None,
        fallback_algorithm=req["operation"],
    )


def _value_view_args(
    problem: Any, payload: Mapping[str, Any]
) -> tuple[tuple[int, int], str, list[float]]:
    """Validate the axes and state vector before evaluating a stored solution."""
    n = len(problem.states)
    if n < 2:
        raise _invalid("axes", "A visualização requer pelo menos dois estados.")
    raw_axes = _list(payload.get("axes"), "axes", 2)
    axes = (
        _count(raw_axes[0], "axes[0]", 0, n - 1),
        _count(raw_axes[1], "axes[1]", 0, n - 1),
    )
    if axes[0] == axes[1]:
        raise _invalid("axes", "Escolha dois estados distintos.")
    mode = payload.get("mode")
    if mode not in ("section", "projection"):
        raise _invalid("mode", "Escolha seção ou projeção.")
    fixed = [
        _number(v, f"fixed_state[{i}]")
        for i, v in enumerate(_list(payload.get("fixed_state"), "fixed_state", n))
    ]
    if any(not var.lower <= v <= var.upper for var, v in zip(problem.states, fixed, strict=True)):
        raise _invalid("fixed_state", "Os estados fixos devem pertencer ao domínio.")
    return axes, str(mode), fixed


def _value_view_result(view: dict[str, Any]) -> dict[str, Any]:
    """Keep metadata separate from the existing plot DTO."""
    return {
        "plot": {k: view[k] for k in ("x", "y", "values", "mesh", "interpolation")},
        **{k: view[k] for k in ("axes", "mode", "approximate", "hidden_samples")},
    }


def _checked_session(
    req: Mapping[str, Any], payload: Mapping[str, Any], config_hash: str
) -> _Session:
    session, token = _SESSION, payload.get("solution_token")
    if (
        not isinstance(token, str)
        or len(token) != 48
        or session is None
        or token != session.token
        or session.project_id != req["project_id"]
        or session.project_revision != req["project_revision"]
        or session.config_hash != config_hash
    ):
        raise ValidationError(
            "Resultado ausente, alterado ou não verificado para esta configuração. Recalcule.",
            parameters={"field": "solution_token", "requires_recalculation": True},
        )
    return session


def _plot(problem: OptimalControlProblem, tr: Transport, solution: PolicySolution) -> dict | None:
    if len(problem.states) != 2:
        return None
    mesh = tr.mesh
    # Bounded axes keep both the numerical samples and the vector chart small.
    # A larger mesh is sampled at new, evenly spaced points, not at a subset of
    # its old nodes. The UI marks this representation as sampled explicitly.
    native_axes = problem.state_axes()
    adaptive_geometry = (
        isinstance(mesh, AdaptiveMesh)
        and len(mesh.nodes) <= _MAX_MESH_NODES
        and len(mesh.triangles) <= _MAX_MESH_TRIANGLES
    )
    sampled_axes = any(len(axis) > _MAX_PLOT_AXIS for axis in native_axes)
    sampled = not adaptive_geometry and (isinstance(mesh, AdaptiveMesh) or sampled_axes)
    if sampled_axes or sampled:
        x, y = (
            np.linspace(lo, hi, _MAX_PLOT_AXIS)
            for lo, hi in zip(mesh.lower, mesh.upper, strict=True)
        )
    else:
        x, y = native_axes
    xx, yy = np.meshgrid(x, y)
    query = np.column_stack((xx.ravel(), yy.ravel()))
    idx, weights, valid = mesh.stencils(query)
    if not np.all(valid):
        raise NumericalInconclusiveError("A malha não cobre os pontos do gráfico 2D.")
    selected = solution.values[idx]
    v = np.sum(selected * weights, axis=1)
    v = np.where(v > 0.5, 1 - np.sum((1 - selected) * weights, axis=1), v)
    geometry = None
    if isinstance(mesh, AdaptiveMesh) and adaptive_geometry:
        geometry = {
            "nodes": mesh.nodes.tolist(),
            "triangles": mesh.triangles.tolist(),
            "values": solution.values.tolist(),
        }
    return {
        "x": x.tolist(),
        "y": y.tolist(),
        "values": v.reshape(xx.shape).tolist(),
        "mesh": geometry,
        "interpolation": "sampled" if sampled else "mesh_linear",
    }


class _BoundedHistory:
    """Bounded streaming sampler; preserves chronology and exact total count."""

    def __init__(self, *, boundaries: bool = False) -> None:
        self.total = 0
        self.last: dict[str, Any] = {}
        self._first: dict[str, Any] | None = None
        self._tail: deque[tuple[int, dict[str, Any]]] = deque(maxlen=_MAX_HISTORY_ROWS)
        self._boundaries: deque[tuple[int, dict[str, Any]]] | None = (
            deque(maxlen=_MAX_HISTORY_ROWS) if boundaries else None
        )

    def append(self, row: dict[str, Any]) -> None:
        if self._first is None:
            self._first = row
        idx = self.total
        if self._boundaries is not None and idx and row["level"] != self.last["level"]:
            self._boundaries.extend(((idx - 1, self.last), (idx, row)))
        self._tail.append((idx, row))
        self.last = row
        self.total += 1

    def rows(self) -> list[dict[str, Any]]:
        if self.total <= _MAX_HISTORY_ROWS:
            return [row for _, row in self._tail]
        assert self._first is not None
        chosen = {0: self._first, self.total - 1: self.last}
        if self._boundaries is not None:
            for i, row in reversed(self._boundaries):
                if len(chosen) == _MAX_HISTORY_ROWS:
                    break
                chosen.setdefault(i, row)
        for i, row in reversed(self._tail):
            if len(chosen) == _MAX_HISTORY_ROWS:
                break
            chosen.setdefault(i, row)
        return [chosen[i] for i in sorted(chosen)]


def _bounded_history(history: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    sampled = _BoundedHistory(boundaries=True)
    for row in history:
        sampled.append(row)
    return sampled.rows()


def _solve(
    req: dict[str, Any],
    problem: OptimalControlProblem,
    normalized: dict[str, Any],
    config_hash: str,
    progress: Callable[[dict[str, Any]], None] | None,
    cancel_check: Callable[[], bool] | None,
    *,
    route: KernelRoute,
    explicit_engine: bool = False,
    deadline_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    global _SESSION
    engine_requested = route.requested
    if route.force_unavailable:
        raise UnsupportedModelError(
            "Rust/WASM forçado indisponível para esta malha.",
            parameters={"engine": engine_requested, "reason": route.fallback_reason},
        )
    if problem.grid_kind == "uniform" and route.required_execution_counts:
        # Reserve the mixed route's host, bridge and Wasm advance buffers.
        budget = problem.grid_budget()
        peak = budget["estimated_bytes"] + budget["pairs"] * (80 + 24 * len(problem.states))
        limit = GRID_LIMITS[problem.profile][3]
        if peak > limit:
            raise ResourceLimitError(
                "Pico estimado não comporta o transporte LQR em Rust/WASM.",
                parameters={
                    "field": "grid",
                    "estimated_peak_bytes": peak,
                    "memory_budget_bytes": limit,
                    "resource_reason": "point_grid_peak_memory",
                },
            )
    _SESSION = None
    history = _BoundedHistory(boundaries=True)
    adaptive_history = _BoundedHistory()
    adaptive_status = None
    adaptive_stop: dict[str, Any] = {}
    last_level_iterations = last_level_end = rejected_iterations = 0
    adaptive_report: dict[str, Any] = {}
    completed_counts: dict[str, int] = {}
    copied: dict[str, int] = {}
    copies_callback = (
        route.adapter.get("copy_counts")
        if problem.grid_kind == "adaptive" and route.adapter is not None
        else None
    )
    adaptive_count_names = {
        "rust_advance_calls": "rust_advance_calls",
        "rust_howard_solves": "rust_howard_solves",
        "python_transport_tables": "python_transport_tables",
        "hybrid_advance_transport_tables": "python_stencil_transport_tables",
        "python_howard_solves": "python_howard_solves",
    }

    def adaptive_counts() -> dict[str, int]:
        return {
            target: int(adaptive_report.get(source, 0))
            for source, target in adaptive_count_names.items()
        }

    def publish_policy(row: PolicyProgress) -> None:
        report = {**asdict(row), "level": adaptive_history.total}
        history.append(report)
        if progress is not None:
            progress({"kind": "policy", **report})

    def publish_stage(row: AdaptiveStage) -> None:
        nonlocal last_level_iterations, last_level_end
        last_level_iterations = history.total - last_level_end
        last_level_end = history.total
        report = asdict(row)
        if report.get("policy_stop_reason") is None:
            report.pop("policy_stop_reason", None)
        if route.adapter is not None:
            now = adaptive_counts()
            if route.stage_adapter("terminal_kernel") is not None:
                now.update({k: v for k, v in terminal_counts.items() if k.startswith("rust_")})
            report["operation_counts"] = {
                name: count - completed_counts.get(name, 0)
                for name, count in now.items()
                if count > completed_counts.get(name, 0)
            }
            completed_counts.update(now)
            if callable(copies_callback):
                current = copies_callback()
                keys = (
                    "advance_input_bytes",
                    "advance_output_bytes",
                    "howard_input_bytes",
                    "howard_output_bytes",
                    "howard_warm_starts",
                )
                if not isinstance(current, Mapping) or any(
                    type(current.get(key)) is not int or current[key] < copied.get(key, 0)
                    for key in keys
                ):
                    raise ValidationError("Contadores de cópia adaptativos inválidos.")
                report["wasm_copies"] = {key: current[key] - copied.get(key, 0) for key in keys}
                copied.update({key: current[key] for key in keys})
        adaptive_history.append(report)
        if progress is not None:
            progress({"kind": "adaptive", **report})

    if problem.grid_kind == "adaptive" and deadline_check is not None:
        if cancel_check is not None and cancel_check():
            raise CancelledError("Síntese cancelada.")
        if deadline_check():
            raise ResourceLimitError(
                "Prazo cooperativo atingido antes de uma política válida.",
                parameters={"resource_reason": "adaptive_deadline"},
            )
    terminal = _build_terminal(problem, cancel_check)
    terminal_counts: dict[str, int] = {}
    terminal_args: dict[str, Any] = (
        {"terminal": _terminal_adapter(problem, terminal, route, terminal_counts)}
        if terminal is not None
        else {}
    )
    evidence = _terminal_evidence(terminal)
    from .optimal_rust_contract import (
        build_execution_provenance,
        build_stage_execution_provenance,
    )

    stage_provenance: list[dict[str, Any]] = []
    if problem.grid_kind == "adaptive":
        adaptive_args: dict[str, Any] = {}
        if route.adapter is not None:
            adaptive_args = {
                "engine": engine_requested,
                "advance_kernel": route.adapter["advance"],
                "howard_kernel": route.adapter["howard"],
                "rust_report": adaptive_report,
            }
        if deadline_check is not None:
            adaptive_args["deadline_check"] = deadline_check
        refined = solve_adaptive(
            problem,
            progress=publish_stage,
            policy_progress=publish_policy,
            cancel_check=cancel_check,
            **terminal_args,
            **adaptive_args,
        )
        tr, solution, adaptive_status = refined.transport, refined.solution, refined.status
        if refined.status == "policy_partial" and solution.converged and len(refined.history) >= 2:
            attempted = refined.history[-1]
            adaptive_stop["adaptive_policy_level"] = refined.history[-2].level
            adaptive_stop["adaptive_rejected_level"] = {
                "level": attempted.level,
                "nodes": attempted.nodes,
                "policy_stop_reason": getattr(attempted, "policy_stop_reason", None),
            }
            rejected_iterations = last_level_iterations
        failed_level = getattr(refined, "failed_level", None)
        failed_stage = getattr(refined, "failed_stage", None)
        if refined.status in ("resource_limit", "numerical_inconclusive") and solution.converged:
            retained_level = refined.history[-1].level
            adaptive_stop["adaptive_policy_level"] = retained_level
            # A failed incoming level can accumulate policy progress without
            # publishing an accepted adaptive stage. Exclude that work from
            # the retained policy's archived iteration count.
            rejected_iterations = history.total - last_level_end
            if failed_level is not None:
                adaptive_stop["adaptive_failed_level"] = failed_level
            if failed_stage is not None:
                adaptive_stop["adaptive_failed_stage"] = failed_stage
            numerical_reason = getattr(refined, "numerical_reason", None)
            if numerical_reason is not None:
                adaptive_stop["adaptive_numerical_reason"] = numerical_reason
        if refined.status == "resource_limit":
            reason = getattr(refined, "resource_reason", None)
            usage = getattr(refined, "resource_usage", None)
            if reason is not None:
                adaptive_stop["adaptive_resource_reason"] = reason
            if usage is not None:
                adaptive_stop["adaptive_resource_usage"] = usage
        stage_provenance.append(
            build_stage_execution_provenance(
                stage="adaptive_refinement",
                capability="transport",
                task_id=req["request_id"],
                engine_requested=engine_requested,
                wasm_available=route.available,
                fallback_reason=adaptive_report.get("fallback_reason")
                or (
                    "picard_indicator_recovered_python"
                    if adaptive_report.get("python_indicator_fallback_attempts")
                    else route.fallback_reason
                ),
                operation_counts={k: v for k, v in adaptive_counts().items() if v}
                if route.adapter is not None
                else {
                    "python_transport_tables": adaptive_history.total,
                    "python_howard_solves": adaptive_history.total,
                },
            )
        )
    else:
        transport_report: dict[str, Any] = {}
        howard_report: dict[str, Any] = {}
        transport_args: dict[str, Any] = {}
        howard_args: dict[str, Any] = {}
        if route.adapter is not None:
            transport_args = {
                "engine": engine_requested,
                "rust_report": transport_report,
            }
            if route.stage_adapter("terminal_kernel") is None:
                transport_args["transport_kernel"] = route.adapter["transport"]
            else:
                transport_args["adaptive_advance"] = make_adaptive_advance(
                    problem,
                    np.asarray([x.lower for x in problem.states]),
                    np.asarray([x.upper for x in problem.states]),
                    terminal_args["terminal"],
                    route.adapter["advance"],
                    cancel_check,
                    transport_report,
                )
            howard_args = {
                "engine": engine_requested,
                "howard_kernel": route.adapter["howard"],
                "rust_report": howard_report,
            }
        tr = build_transport(problem, cancel_check=cancel_check, **terminal_args, **transport_args)
        stage_provenance.append(
            build_stage_execution_provenance(
                stage="transport",
                capability="transport",
                task_id=req["request_id"],
                engine_requested=engine_requested,
                wasm_available=route.available,
                fallback_reason=transport_report.get("transport_fallback_reason")
                or route.fallback_reason,
                operation_counts={
                    (
                        "python_stencil_transport_tables"
                        if key == "hybrid_advance_transport_tables"
                        else key
                    ): val
                    for key, val in transport_report.items()
                    if key
                    in (
                        "rust_transport_tables",
                        "python_transport_tables",
                        "rust_advance_calls",
                        "hybrid_advance_transport_tables",
                    )
                }
                if route.adapter is not None
                else {"python_transport_tables": 1},
            )
        )
        solution = solve_policy(
            problem, tr, progress=publish_policy, cancel_check=cancel_check, **howard_args
        )
        stage_provenance.append(
            build_stage_execution_provenance(
                stage="howard",
                capability="howard",
                task_id=req["request_id"],
                engine_requested=engine_requested,
                wasm_available=route.available,
                fallback_reason=howard_report.get("fallback_reason") or route.fallback_reason,
                operation_counts={
                    key: val
                    for key, val in howard_report.items()
                    if key in ("rust_howard_solves", "python_howard_solves")
                }
                if route.adapter is not None
                else {"python_howard_solves": 1},
            )
        )

    if route.stage_adapter("terminal_kernel") is not None:
        stage_provenance.append(_terminal_stage(route, req["request_id"], terminal_counts))
    if cancel_check is not None and cancel_check():
        raise CancelledError("Síntese cancelada.")
    route.require_execution(stage_provenance)
    engine_provenance = build_execution_provenance(
        task_id=req["request_id"],
        engine_requested=engine_requested,
        wasm_available=route.available,
        stages=stage_provenance,
    )

    converged = solution.converged and adaptive_status in (None, "indicator_tolerance")
    status = "converged" if converged else "partial"
    token = secrets.token_hex(24) if solution.converged else None
    snapshot = {
        "status": status,
        "stop_reason": adaptive_status or solution.status,
        "nodes": len(tr.mesh.nodes),
        "actions": len(tr.actions),
        "iterations": history.total - rejected_iterations,
        "residual": solution.history[-1].bellman_residual,
    }
    warnings = []
    if not solution.converged:
        warnings.append("partial_policy")
    if adaptive_status is not None and adaptive_status != "indicator_tolerance":
        warnings.append("adaptive_indicator_not_met")
    if adaptive_stop.get("adaptive_resource_reason") == "adaptive_deadline":
        warnings.append("adaptive_deadline")
    if solution.history[-1].saturated_fraction > 0:
        warnings.append("saturated_nodes")
    history_view = history.rows()
    workspace_payload: dict[str, Any] = {
        "version": CONTRACT_VERSION,
        "problem": normalized,
        "result": snapshot,
        **evidence,
    }
    if explicit_engine:
        workspace_payload["engine_selection"] = engine_requested
        workspace_payload["engine_provenance"] = engine_provenance
    result = {
        **snapshot,
        "problem": normalized,
        "config_hash": config_hash,
        "solution_token": token,
        "policy_status": solution.status,
        "adaptive_status": adaptive_status,
        "history": history_view,
        "history_total": history.total,
        "history_decimated": len(history_view) < history.total,
        "adaptive_history": adaptive_history.rows(),
        **(
            {"adaptive_history_total": adaptive_history.total, "adaptive_history_decimated": True}
            if adaptive_history.total > _MAX_HISTORY_ROWS
            else {}
        ),
        **adaptive_stop,
        **(
            {"adaptive_engine_levels": adaptive_report["adaptive_levels"]}
            if "adaptive_levels" in adaptive_report
            else {}
        ),
        "plot": _plot(problem, tr, solution),
        "engine_provenance": engine_provenance,
        **evidence,
        "workspace_snapshot": validate_optimal_control_record(workspace_payload),
    }
    response = _response(
        req,
        problem,
        result,
        status="warning" if warnings and converged else "success" if converged else "inconclusive",
        diagnostics={
            "cycle_period": solution.cycle_period,
            "policy_stable": solution.policy_stable,
        },
        warnings=warnings,
    )
    if cancel_check is not None and cancel_check():
        raise CancelledError("Síntese cancelada.")
    if token is not None:
        # Rollout reads just the mesh and action catalog, not nodal transport tables.
        empty = np.empty(0)
        compact = Transport(
            tr.mesh,
            tr.actions,
            empty,
            empty,
            empty,
            empty,
            terminal=terminal,
            terminal_mode=tr.terminal_mode,
        )
        _SESSION = _Session(
            token,
            req["project_id"],
            req["project_revision"],
            config_hash,
            compact,
            solution,
            adaptive_status,
        )
    return response


class _RolloutBridgeError(RuntimeError):
    """Keep hard bridge errors distinct from legacy rollout stop reasons."""

    def __init__(self, cause: ValidationError | CancelledError) -> None:
        super().__init__(str(cause))
        self.cause = cause


def _rollout(
    req: dict[str, Any],
    problem: OptimalControlProblem,
    payload: Mapping[str, Any],
    config_hash: str,
    cancel_check: Callable[[], bool] | None,
    *,
    route: KernelRoute,
    explicit_engine: bool,
) -> dict[str, Any]:
    session = _checked_session(req, payload, config_hash)
    x0 = [
        _number(v, f"initial_state[{i}]")
        for i, v in enumerate(
            _list(payload.get("initial_state"), "initial_state", len(problem.states))
        )
    ]
    point_target = problem.terminal_lqr
    if point_target and any(x0[i] != point_target.point[i] for i in point_target.constant_indices):
        raise _invalid("initial_state", "As referências devem coincidir com o ponto de equilíbrio.")
    horizon = _number(payload.get("horizon"), "horizon")
    if horizon < 0:
        raise _invalid("horizon", "Informe horizonte de observação não negativo.")
    step = (
        _number(payload["step"], "step")
        if "step" in payload
        else max(problem.dt / 4, math.ulp(0.0))
    )
    if step <= 0:
        raise _invalid("step", "Informe passo de observação positivo.")
    holds, substeps = horizon / problem.dt, min(horizon, problem.dt) / step
    if (
        (problem.terminal_lqr is not None or not problem.contains_target(x0))
        and all(
            var.lower <= value <= var.upper for var, value in zip(problem.states, x0, strict=True)
        )
        and (
            holds > _MAX_TRACE_STEPS
            or substeps > _MAX_TRACE_STEPS
            or math.ceil(holds) * math.ceil(substeps) > _MAX_TRACE_STEPS
        )
    ):
        raise ResourceLimitError(
            "Reduza o horizonte ou use um passo maior para produzir um traçado limitado.",
            parameters={"field": "horizon", "max_trace_steps": _MAX_TRACE_STEPS},
        )
    opts: dict[str, Any] = {}
    if problem.terminal_lqr is not None:
        opts["continue_after_contact"] = True
        opts["use_local_lqr"] = problem.terminal_lqr.use_local_lqr
    if route.force_unavailable and cancel_check is not None and cancel_check():
        raise CancelledError("Simulação cancelada.")
    if route.force_unavailable:
        raise UnsupportedModelError(
            "Rust/WASM forçado indisponível para esta simulação.",
            parameters={"engine": route.requested, "reason": route.fallback_reason},
        )
    sim = route.new_simulation()
    # The legacy F6 rollout reports numeric and cancellation stops as traces.
    # Preserve errors raised by the explicitly requested bridge, without re-running.
    if sim is not None:
        callback = sim["sim_fn"]

        def checked_sim(*args: Any, **kwargs: Any) -> Any:
            try:
                return callback(*args, **kwargs)
            except (ValidationError, CancelledError) as exc:
                raise _RolloutBridgeError(exc) from exc

        sim["sim_fn"] = checked_sim
    terminal_counts: dict[str, int] = {}
    transport = session.transport
    if point_target is not None and route.stage_adapter("terminal_kernel") is not None:
        transport = replace(
            transport,
            terminal=_terminal_adapter(
                problem, transport.terminal, route, terminal_counts, rollout=True
            ),
        )
    if sim is not None:
        opts["sim_kernels"] = sim
    try:
        r = rollout_policy(
            problem,
            transport,
            session.solution,
            x0,
            horizon,
            step=step,
            cancel_check=cancel_check,
            **opts,
        )
    except _RolloutBridgeError as exc:
        raise exc.cause from exc
    if route.stage_adapters is not None and r.stop_reason == "cancelled":
        raise CancelledError("Simulação cancelada.")
    if len(r.actions) > _MAX_TRACE_STEPS:
        raise ResourceLimitError(
            "O traçado excede o limite de amostras.",
            parameters={"field": "horizon", "max_trace_steps": _MAX_TRACE_STEPS},
        )
    warnings = list(r.warnings)
    if session.adaptive_status not in (None, "indicator_tolerance"):
        warnings.append("adaptive_indicator_not_met")
    result = {
        "times": r.times.tolist(),
        "states": r.states.tolist(),
        "actions": r.actions.tolist(),
        "action_indices": r.action_indices.tolist(),
        "accumulated_cost": r.accumulated_cost,
        "initial_value": r.initial_value,
        "stop_reason": r.stop_reason,
        "method": r.method,
        "step": r.step,
        "hold_period": r.hold_period,
        "warnings": warnings,
        "detail": r.detail,
    }
    if explicit_engine:
        from .optimal_rust_contract import (
            build_execution_provenance,
            build_stage_execution_provenance,
        )

        stage = build_stage_execution_provenance(
            stage="rollout",
            capability="rollout",
            task_id=req["request_id"],
            engine_requested=route.requested,
            wasm_available=route.available,
            fallback_reason=route.fallback_reason,
            operation_counts={
                "python_rollout_actions": len(r.actions),
                **(
                    {"python_rollout_trajectories": 1, **sim["counters"]} if sim is not None else {}
                ),
            },
        )
        stages = [stage]
        if route.stage_adapter("terminal_kernel") is not None:
            stages.append(_terminal_stage(route, req["request_id"], terminal_counts, setup=False))
        if route.stage_adapters is not None and cancel_check is not None and cancel_check():
            raise CancelledError("Simulação cancelada.")
        route.require_execution(stages)
        result["engine_provenance"] = build_execution_provenance(
            task_id=req["request_id"],
            engine_requested=route.requested,
            wasm_available=route.available,
            stages=stages,
        )
    if point_target is not None:
        result.update(
            arrival_time=r.arrival_time,
            terminal_cost=r.terminal_cost,
            switches=r.switches,
            target_exits=r.target_exits,
            target_returns=r.target_returns,
            **_terminal_evidence(session.transport.terminal),
        )
    return _response(
        req,
        problem,
        result,
        status="success"
        if r.stop_reason in ("target_reached", "simulation_horizon")
        else "inconclusive",
        diagnostics={"config_hash": config_hash, "adaptive_status": session.adaptive_status},
        warnings=warnings,
    )


def _terminal_adapter(
    problem: OptimalControlProblem,
    terminal: Any,
    route: KernelRoute,
    counts: dict[str, int],
    *,
    rollout: bool = False,
) -> Any:
    kernel = route.stage_adapter("terminal_kernel")
    if terminal is None or kernel is None:
        return terminal
    from control_lab.optimization.optimal_control.terminal_runtime import RuntimeTerminalLQR

    class _RolloutTerminal(RuntimeTerminalLQR):
        def _batch(self, x: np.ndarray) -> Any:
            try:
                return super()._batch(x)
            except (ValidationError, CancelledError) as exc:
                raise _RolloutBridgeError(exc) from exc

    wrapper = _RolloutTerminal if rollout else RuntimeTerminalLQR
    return wrapper(
        terminal,
        kernel,
        [a.lower for a in problem.actions],
        [a.upper for a in problem.actions],
        counts,
    )


def _terminal_stage(
    route: KernelRoute, task_id: str, counts: dict[str, int], *, setup: bool = True
) -> dict[str, Any]:
    from .optimal_rust_contract import build_stage_execution_provenance

    return build_stage_execution_provenance(
        stage="terminal_evaluation",
        capability="terminal_evaluation",
        task_id=task_id,
        engine_requested=route.requested,
        wasm_available=route.available,
        operation_counts={
            **{k: v for k, v in counts.items() if k.startswith("rust_")},
            "python_terminal_setup": int(setup),
            "python_terminal_reference_rechecks": counts.get("terminal_reference_rechecks", 0),
        },
    )


def _build_terminal(problem: OptimalControlProblem, cancel_check: Callable[[], bool] | None) -> Any:
    if problem.terminal_lqr is None:
        return None
    from control_lab.optimization.optimal_control.terminal_lqr import build_terminal_lqr

    return build_terminal_lqr(problem, cancelled=cancel_check)


def _terminal_evidence(terminal: Any) -> dict[str, Any]:
    if terminal is None:
        return {}
    from control_lab.optimization.optimal_control.terminal_lqr import terminal_lqr_evidence

    return {"target_lqr": terminal_lqr_evidence(terminal)}


def handle(
    req: dict[str, Any],
    *,
    progress: Callable[[dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    rust_kernels: Mapping[str, Any] | None = None,
    deadline_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    from .optimal_rust_contract import validate_engine_selection

    operation = req["operation"]
    is_rollout = operation == "optimal_control.rollout"
    is_value_view = operation == "optimal_control.value_view"
    fields = (
        {"problem", "solution_token", "initial_state", "horizon", "step", "engine"}
        if is_rollout
        else {"problem", "engine"}
    )
    if is_value_view:
        fields = {"problem", "solution_token", "axes", "mode", "fixed_state"}
    payload = _object(req["payload"], "payload", fields)
    explicit_engine = "engine" in payload and payload["engine"] is not None
    engine_requested = validate_engine_selection(payload.get("engine"), default="python")
    problem = OptimalControlProblem.from_dict(payload.get("problem"))
    normalized, config_hash = _identity(problem)
    if is_value_view:
        from control_lab.optimization.optimal_control.value_view import mesh_value_view

        if not _LOCK.acquire(blocking=False):
            raise ResourceLimitError("Já há um ensaio de controle ótimo neste motor.")
        try:
            session = _checked_session(req, payload, config_hash)
            axes, mode, fixed_state = _value_view_args(problem, payload)
            result = mesh_value_view(
                problem,
                session.transport,
                session.solution,
                axes,
                mode,
                fixed_state,
                cancelled=cancel_check,
            )
            return _response(req, problem, _value_view_result(result))
        finally:
            _LOCK.release()
    route = resolve_kernel_route(
        operation,
        engine_requested,
        adapters=rust_kernels,
        grid_kind=problem.grid_kind,
        point_terminal=problem.terminal_lqr is not None,
    )
    if operation == "optimal_control.prepare":
        return _response(
            req,
            problem,
            {
                "problem": normalized,
                "config_hash": config_hash,
                "budget": problem.grid_budget(),
                "cost_assurance": problem.cost_assurance,
                "dynamics_is_affine_in_actions": problem.dynamics_is_affine_in_actions,
                "engine_capabilities": route.capabilities(),
                **_terminal_evidence(_build_terminal(problem, cancel_check)),
            },
        )
    if not _LOCK.acquire(blocking=False):
        raise ResourceLimitError("Já há um ensaio de controle ótimo neste motor.")
    try:
        if is_rollout:
            return _rollout(
                req,
                problem,
                payload,
                config_hash,
                cancel_check,
                route=route,
                explicit_engine=explicit_engine,
            )
        return _solve(
            req,
            problem,
            normalized,
            config_hash,
            progress,
            cancel_check,
            route=route,
            explicit_engine=explicit_engine,
            deadline_check=deadline_check if problem.grid_kind == "adaptive" else None,
        )
    except KeyboardInterrupt as exc:
        raise CancelledError("Ensaio de controle ótimo interrompido.") from exc
    finally:
        _LOCK.release()
