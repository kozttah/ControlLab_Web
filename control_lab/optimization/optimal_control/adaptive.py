"""Conforming adaptive refinement driven by sampled optimal Bellman defect."""

from __future__ import annotations

from collections.abc import Callable
from math import prod
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Literal

import numpy as np
from scipy.spatial import Delaunay, QhullError

from control_lab.core.optimal_control import GRID_LIMITS, OptimalControlProblem
from control_lab.diagnostics import (
    CancelledError,
    NumericalInconclusiveError,
    ResourceLimitError,
    ValidationError,
)

from .adaptive_tensor import AdaptiveTensorMesh
from .policy import PolicyProgress, PolicySolution, _scores, solve_policy
from .transport import (
    CartesianMesh,
    Transport,
    _advance,
    _check_cancel,
    _costs,
    _positive_rates,
    _readonly,
    _target,
    make_adaptive_advance,
    GridTerminal,
    build_transport,
    check_transport_budget,
)

_SAMPLE_WEIGHTS = np.array(
    [[1 / 3, 1 / 3, 1 / 3], [0.6, 0.2, 0.2], [0.2, 0.6, 0.2], [0.2, 0.2, 0.6]]
)
_BATCH = 1024
# Practical Delaunay/temporary-array estimate, not a measured browser total.
_GEOMETRY_BYTES_PER_NODE = 768
_STENCIL_TOL = 128 * np.finfo(float).eps


def _budget(problem: OptimalControlProblem, n: int) -> None:
    usage = check_transport_budget(problem, n)
    if usage["estimated_bytes"] + n * _GEOMETRY_BYTES_PER_NODE > GRID_LIMITS[problem.profile][3]:
        raise ResourceLimitError(
            "Reduza a malha ou a grade de ações antes de refinar.",
            parameters={"field": "grid", **usage, "geometry_bytes": n * _GEOMETRY_BYTES_PER_NODE},
        )


def _adaptive_peak_budget(problem, nodes, retained_bytes, engine, history_count):
    """Conservative numerical working-set estimate, not browser RSS."""
    usage = check_transport_budget(problem, nodes)
    dim = len(problem.states)
    geometry = nodes * (_GEOMETRY_BYTES_PER_NODE if dim == 2 else 64 * dim + 80)
    # Keep the last accepted state for rollback until the candidate policy converges.
    # Reserve new interpolation, prolongation and survey scratch; Rust may
    # coexist with the bridge's serialized and native/WASM result buffers.
    wasm = usage["pairs"] * (80 + 24 * dim) if engine != "python" else 0
    scratch = nodes * 96 + 2 * 1024**2 + min(history_count, 512) * 4096
    peak = usage["estimated_bytes"] + geometry + wasm + scratch + retained_bytes
    limit = GRID_LIMITS[problem.profile][3]
    if peak > limit:
        raise ResourceLimitError(
            "Pico estimado não comporta o próximo refinamento adaptativo.",
            parameters={
                "field": "grid",
                **usage,
                "resource_reason": "adaptive_peak_memory",
                "estimated_peak_bytes": peak,
                "retained_bytes": retained_bytes,
                "memory_budget_bytes": limit,
            },
        )


def _retained_bytes(transport):
    arrays = (
        transport.actions,
        transport.indices,
        transport.weights,
        transport.costs,
        transport.admissible,
        transport.terminal_successors,
        transport.terminal_nodes,
        transport.mesh.target_mask,
    )
    dim = transport.mesh.nodes.shape[1]
    return sum(a.nbytes for a in arrays if a is not None) + len(transport.mesh.nodes) * (
        _GEOMETRY_BYTES_PER_NODE if dim == 2 else 64 * dim + 80
    )


def _resource_details(problem, error):
    p = getattr(error, "parameters", {})
    if not isinstance(p, dict):
        p = {}
    if "resource_reason" in p:
        reason = str(p["resource_reason"])
    elif "geometry_bytes" in p:
        reason = "geometry_memory"
    else:
        keys = ("nodes", "actions", "pairs", "estimated_bytes")
        kinds = ("node_limit", "action_limit", "pair_limit", "transport_memory")
        reason = next(
            (
                kinds[i]
                for i, key in enumerate(keys)
                if p.get(key, 0) > GRID_LIMITS[problem.profile][i]
            ),
            "resource_limit",
        )
    return reason, {k: v for k, v in p.items() if type(v) is int}


def _append_bounded(history, row):
    # Preserve the first 32 summaries and the latest 480; true levels are in rows.
    if len(history) == 512:
        del history[32]
    history.append(row)


def _coverage_error() -> NumericalInconclusiveError:
    return NumericalInconclusiveError(
        "Não foi possível cobrir o domínio com triângulos positivos da malha.",
        parameters={"field": "grid"},
    )


@dataclass(frozen=True, slots=True)
class AdaptiveMesh:
    """Delaunay simplices of normalized coordinates, with bounded geometry."""

    nodes: np.ndarray
    target_mask: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    triangles: np.ndarray
    _triangulation: Delaunay
    terminal: GridTerminal | None = None

    @property
    def cell_count(self) -> int:
        return len(self.triangles)

    @classmethod
    def from_problem(
        cls, problem: OptimalControlProblem, *, terminal: GridTerminal | None = None
    ) -> AdaptiveMesh:
        if len(problem.states) != 2:
            raise ValidationError(
                "Refinamento adaptativo disponível apenas em 2D.", parameters={"field": "grid"}
            )
        _budget(problem, int(np.prod(problem.points)))
        initial_mesh = CartesianMesh.from_problem(problem, terminal=terminal)
        return cls._from_nodes(
            problem, initial_mesh.nodes, initial_mesh.lower, initial_mesh.upper, terminal
        )

    @classmethod
    def _from_nodes(
        cls,
        problem: OptimalControlProblem,
        nodes: np.ndarray,
        lo: np.ndarray,
        hi: np.ndarray,
        terminal: GridTerminal | None = None,
    ) -> AdaptiveMesh:
        _budget(problem, len(nodes))
        with np.errstate(over="ignore", invalid="ignore"):
            span = hi - lo
            coordinates = (nodes - lo) / span
        if not np.all(np.isfinite(span)) or not np.all(np.isfinite(coordinates)):
            raise _coverage_error()
        if len(np.unique(coordinates, axis=0)) != len(nodes):
            raise _coverage_error()
        try:
            triangulation = Delaunay(coordinates)
        except QhullError as exc:
            raise _coverage_error() from exc
        triangles = triangulation.simplices
        # Qhull can omit a node under extreme scaling/conditioning. Never keep
        # an unused node as a purported point of the solved mesh.
        if len(np.unique(triangles)) != len(nodes) or not np.all(
            np.isfinite(triangulation.transform)
        ):
            raise _coverage_error()
        return cls(
            _readonly(nodes),
            _readonly(_target(problem, nodes, terminal)),
            lo,
            hi,
            _readonly(triangles.copy()),
            triangulation,
            terminal,
        )

    def stencils(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        xy = np.asarray(points, dtype=float)
        if xy.ndim != 2 or xy.shape[1] != 2:
            raise ValidationError(
                "Dimensões incompatíveis na consulta de malha.", parameters={"field": "x"}
            )
        valid = np.all(np.isfinite(xy) & (xy >= self.lower) & (xy <= self.upper), axis=1)
        indices = np.zeros((len(xy), 3), dtype=np.int32)
        weights = np.zeros((len(xy), 3))
        p = (xy[valid] - self.lower) / (self.upper - self.lower)
        if len(p):
            s = self._triangulation.find_simplex(p, tol=_STENCIL_TOL)
            if np.any(s < 0):
                raise _coverage_error()
            tr = self._triangulation.transform[s]
            b = np.einsum("nij,nj->ni", tr[:, :2], p - tr[:, 2])
            w = np.column_stack((b, 1 - b.sum(axis=1)))
            if np.any(w < -_STENCIL_TOL) or not np.all(np.isfinite(w)):
                raise _coverage_error()
            # Remove only roundoff from barycentric face coordinates, never clip
            # physical inputs or successors to the domain.
            np.maximum(w, 0.0, out=w)
            weights[valid] = w / w.sum(axis=1, keepdims=True)
            indices[valid] = self.triangles[s]
        return indices, weights, valid

    def interpolate(self, points: np.ndarray, values: np.ndarray) -> np.ndarray:
        ids, weights, valid = self.stencils(points)
        if not np.all(valid):
            raise ValidationError("Ponto fora do domínio.", parameters={"field": "x"})
        return _scores(values, ids, weights, np.zeros(len(ids)))

    def refine(
        self,
        problem: OptimalControlProblem,
        marks: np.ndarray,
        *,
        refinement_budget: Callable[[int], None] | None = None,
    ) -> AdaptiveMesh:
        """Split selected edges: retriangulate all unchanged and new nodes."""
        marks = np.asarray(marks)
        if (
            marks.ndim != 1
            or marks.dtype.kind not in "iu"
            or np.any((marks < 0) | (marks >= len(self.triangles)))
        ):
            raise ValidationError("Marcas inválidas de células.", parameters={"field": "grid"})
        if not len(marks):
            return self
        marks = np.unique(marks)
        upper_nodes = len(self.nodes) + 3 * len(marks)
        _budget(problem, upper_nodes)
        if refinement_budget is not None:
            refinement_budget(upper_nodes)
        marked = self.triangles[marks]
        edges = np.concatenate((marked[:, [0, 1]], marked[:, [1, 2]], marked[:, [2, 0]]))
        edges.sort(axis=1)
        edges = np.unique(edges, axis=0)
        midpoint = self.nodes[edges[:, 0]] / 2 + self.nodes[edges[:, 1]] / 2
        nodes = np.unique(np.concatenate((self.nodes, midpoint)), axis=0)
        if len(nodes) == len(self.nodes):
            return self
        return self._from_nodes(problem, nodes, self.lower, self.upper, self.terminal)


def _sampled_residuals(
    problem: OptimalControlProblem,
    transport: Transport,
    values: np.ndarray,
    sample: np.ndarray,
    cell_count: int,
    cancel_check: Callable[[], bool] | None,
    advance=None,
    stats=None,
) -> np.ndarray:
    mesh = transport.mesh
    if not isinstance(mesh, AdaptiveMesh | AdaptiveTensorMesh):
        raise ValidationError("A malha deve ser adaptativa.", parameters={"field": "grid"})

    def measure(name, since):
        if stats is not None:
            stats[name] = stats.get(name, 0.0) + perf_counter() - since

    _check_cancel(cancel_check)
    tick = perf_counter()
    interpolated = mesh.interpolate(sample, values)
    measure("python_initial_interpolation_seconds", tick)
    tick = perf_counter()
    target = _target(problem, sample, transport.terminal)
    optimal = np.where(target, 0.0, 1.0)
    if transport.terminal is not None:
        boundary = [
            transport.terminal.harmonic_value(x, transport.terminal_mode) for x in sample[target]
        ]
        optimal[target] = boundary
        interpolated[target] = boundary
    active = np.flatnonzero(~target)
    x = sample[active]
    measure("python_target_mask_seconds", tick)
    if len(active):
        # Batch actions without changing their ordering or Python scoring.
        # Bound extra output to at most 8192 pairs (or one action, if larger).
        width = max(1, 8192 // len(x)) if advance is not None else 1
        for begin in range(0, len(transport.actions), width):
            commands = transport.actions[begin : begin + width]
            _check_cancel(cancel_check)
            tick = perf_counter()
            accelerated = advance(x, commands) if advance is not None else None
            if advance is not None:
                measure("advance_bridge_and_validation_seconds", tick)
            for j, u in enumerate(commands):
                _check_cancel(cancel_check)
                if accelerated is None:
                    rates = _positive_rates(problem, x, u)
                    y = _advance(problem, x, u, cancel_check)
                    inside = np.all((y >= mesh.lower) & (y <= mesh.upper), axis=1)
                    if not np.any(inside):
                        continue
                    g = _costs(problem, x[inside], y[inside], u, rates[inside])
                else:
                    inside = accelerated["admissible"][:, j]
                    if not np.any(inside):
                        continue
                    y = accelerated["next_states"][:, j, :]
                    g = accelerated["costs"][inside, j]
                tick = perf_counter()
                ids, weights, valid = mesh.stencils(y[inside])
                measure("python_successor_stencil_seconds", tick)
                tick = perf_counter()
                if not np.all(valid):
                    raise _coverage_error()
                rows = active[inside]
                direct = None
                if transport.terminal is not None:
                    yy = y[inside]
                    hit = _target(problem, yy, transport.terminal)
                    direct = np.full(len(yy), np.nan)
                    direct[hit] = [
                        transport.terminal.harmonic_value(x, transport.terminal_mode)
                        for x in yy[hit]
                    ]
                optimal[rows] = np.minimum(optimal[rows], _scores(values, ids, weights, g, direct))
                measure("python_bellman_score_and_min_seconds", tick)
    return (interpolated - optimal).reshape(cell_count, -1)


def _tensor_indicators(
    problem: OptimalControlProblem,
    transport: Transport,
    mesh: AdaptiveTensorMesh,
    values: np.ndarray,
    cancel_check: Callable[[], bool] | None,
    advance=None,
    stats=None,
) -> tuple[np.ndarray, np.ndarray]:
    defects = np.empty(mesh.cell_count)
    preferred = np.empty(mesh.cell_count, dtype=np.intp)
    for rows, points in mesh.samples():
        length = rows.stop - rows.start
        residuals = _sampled_residuals(
            problem, transport, values, points, length, cancel_check, advance, stats
        )
        defects[rows] = np.max(np.abs(residuals), axis=1)
        centre, left, right = residuals[:, :1], residuals[:, 1::2], residuals[:, 2::2]
        contrast = np.maximum(np.abs(left - centre), np.abs(right - centre))
        # Flat probes still carry error. In a numerical tie prefer the widest
        # normalized axis (then axis order), without refining every direction.
        samples = points.reshape(length, residuals.shape[1], len(mesh.axes))
        indices = np.arange(len(mesh.axes))
        spans = np.abs(samples[:, 2 + 2 * indices, indices] - samples[:, 1 + 2 * indices, indices])
        tied = contrast >= contrast.max(axis=1, keepdims=True) - _STENCIL_TOL
        preferred[rows] = np.argmax(np.where(tied, spans / (mesh.upper - mesh.lower), -1.0), axis=1)
    return _readonly(defects), preferred


def sampled_bellman_defects(
    problem: OptimalControlProblem,
    transport: Transport,
    values: np.ndarray,
    *,
    cancel_check: Callable[[], bool] | None = None,
    adaptive_advance=None,
    stats=None,
) -> np.ndarray:
    """Max empirical defect at deterministic interior samples in each cell."""
    mesh = transport.mesh
    if isinstance(mesh, AdaptiveTensorMesh):
        return _tensor_indicators(
            problem, transport, mesh, values, cancel_check, adaptive_advance, stats
        )[0]
    if not isinstance(mesh, AdaptiveMesh):
        raise ValidationError("A malha deve ser adaptativa.", parameters={"field": "grid"})
    out = np.empty(mesh.cell_count)
    for start in range(0, len(out), _BATCH):
        tri = mesh.triangles[start : start + _BATCH]
        # Keep the 2D probes and arithmetic unchanged.
        pts = mesh.nodes[tri]
        sample = (
            pts[:, None, 0]
            + np.einsum("ij,njk->nik", _SAMPLE_WEIGHTS[:, 1:], pts[:, 1:] - pts[:, :1])
        ).reshape(-1, 2)
        residuals = _sampled_residuals(
            problem, transport, values, sample, len(tri), cancel_check, adaptive_advance, stats
        )
        out[start : start + len(tri)] = np.max(np.abs(residuals), axis=1)
    return _readonly(out)


@dataclass(frozen=True, slots=True)
class AdaptiveStage:
    level: int
    nodes: int
    cells: int
    sampled_defect: float | None
    mean_value: float
    elapsed_seconds: float
    policy_stop_reason: str | None = None


@dataclass(frozen=True, slots=True)
class AdaptiveSolution:
    transport: Transport
    solution: PolicySolution
    history: tuple[AdaptiveStage, ...]
    status: Literal[
        "indicator_tolerance",
        "refinement_limit",
        "resource_limit",
        "mesh_resolution",
        "policy_partial",
        "numerical_inconclusive",
    ]
    resource_reason: str | None = None
    resource_usage: dict[str, int] | None = None
    failed_stage: str | None = None
    failed_level: int | None = None
    numerical_reason: str | None = None


def _mark(mesh: AdaptiveMesh, defects: np.ndarray, tolerance: float) -> np.ndarray:
    """Mark cells carrying most area-weighted defect, optionally on a subset.

    Area weighting prevents a persistent boundary-strip defect from starving
    sizable interior cells. The reported stop indicator remains the raw max.
    """
    bad = np.flatnonzero(defects > tolerance)
    x = mesh._triangulation.points[mesh.triangles[bad]]
    a, b = x[:, 1] - x[:, 0], x[:, 2] - x[:, 0]
    area = abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / 2
    mass = area * defects[bad]
    order = np.argsort(-mass, kind="stable")
    k = int(np.searchsorted(np.cumsum(mass[order]), mass.sum() * 0.6)) + 1
    return bad[order[:k]]


def solve_adaptive(
    problem: OptimalControlProblem,
    *,
    progress: Callable[[AdaptiveStage], None] | None = None,
    policy_progress: Callable[[PolicyProgress], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    terminal: GridTerminal | None = None,
    deadline_check: Callable[[], bool] | None = None,
    engine: str = "python",
    rust_report: dict[str, Any] | None = None,
    advance_kernel: Callable[..., dict[str, Any]] | None = None,
    howard_kernel: Callable[..., dict[str, Any]] | None = None,
) -> AdaptiveSolution:
    """Solve successive local grids; the sampled defect is not an error bound."""
    # Deadline and explicit cancellation are distinct. A deadline can return a
    # fully completed prior level; cancellation must never return a token.
    user_cancel = cancel_check

    def checkpoint() -> bool:
        if user_cancel is not None and user_cancel():
            raise CancelledError("Síntese cancelada.")
        if deadline_check is not None and deadline_check():
            raise ResourceLimitError(
                "Prazo disponível para refinamento adaptativo atingido.",
                parameters={"field": "grid", "resource_reason": "adaptive_deadline"},
            )
        return False

    if deadline_check is not None:
        cancel_check = checkpoint
    _check_cancel(cancel_check)
    start = perf_counter()
    dimension = len(problem.states)
    mesh: AdaptiveMesh | AdaptiveTensorMesh
    if dimension in (1, 2, 3):
        _adaptive_peak_budget(problem, prod(problem.points), 0, engine, 0)
    if dimension == 2:
        mesh = AdaptiveMesh.from_problem(problem, terminal=terminal)
    elif dimension in (1, 3):
        mesh = AdaptiveTensorMesh.from_problem(problem, terminal=terminal)
    else:
        raise ValidationError(
            "A malha adaptativa está disponível para 1 a 3 estados.",
            parameters={"field": "grid.kind"},
        )
    reporter: dict[str, Any] = rust_report if rust_report is not None else {}
    advance = None
    if engine in ("auto", "rust_wasm") and advance_kernel is not None:
        advance = make_adaptive_advance(
            problem,
            mesh.lower,
            mesh.upper,
            terminal,
            advance_kernel,
            cancel_check,
            reporter,
        )

    def sample_advance(x, u):
        assert advance is not None
        result = advance(x, u)
        if result["picard_failures"]:
            if engine == "rust_wasm":
                raise NumericalInconclusiveError("Picard Rust falhou nos indicadores adaptativos.")
            reporter["python_indicator_fallback_attempts"] = (
                reporter.get("python_indicator_fallback_attempts", 0) + 1
            )
            return None
        reporter["rust_indicator_advance_batches"] = (
            reporter.get("rust_indicator_advance_batches", 0) + 1
        )
        return result

    def profile_stage(record, name, began, prefix_calls, prefix_time):
        record[name] = {
            "seconds": perf_counter() - began,
            "rust_advance_calls": reporter.get("rust_advance_calls", 0) - prefix_calls,
            "rust_advance_seconds": reporter.get("rust_advance_seconds", 0.0) - prefix_time,
        }

    history: list[AdaptiveStage] = []
    warm = None
    level = 0
    previous: AdaptiveSolution | None = None

    def failed(
        accepted: AdaptiveSolution | None,
        exc: ResourceLimitError | NumericalInconclusiveError,
        phase: str,
        attempted_level: int,
    ) -> AdaptiveSolution:
        if accepted is None:
            raise exc
        # Never prefer a failed candidate over a fully evaluated prior level.
        _check_cancel(user_cancel)
        if isinstance(exc, ResourceLimitError):
            cause, usage = _resource_details(problem, exc)
            return AdaptiveSolution(
                accepted.transport,
                accepted.solution,
                accepted.history,
                "resource_limit",
                cause,
                usage,
                failed_stage=phase,
                failed_level=attempted_level,
            )
        return AdaptiveSolution(
            accepted.transport,
            accepted.solution,
            accepted.history,
            "numerical_inconclusive",
            failed_stage=phase,
            failed_level=attempted_level,
            numerical_reason=str(exc),
        )

    while True:
        stages: dict[str, Any] = {}
        prefix_calls = reporter.get("rust_advance_calls", 0)
        prefix_time = reporter.get("rust_advance_seconds", 0.0)
        began = perf_counter()
        try:
            _check_cancel(cancel_check)
            transport = build_transport(
                problem,
                mesh,
                cancel_check=cancel_check,
                terminal=terminal,
                engine=engine,
                rust_report=reporter,
                adaptive_advance=advance,
            )
        except (ResourceLimitError, NumericalInconclusiveError) as exc:
            return failed(previous, exc, "transport", level)
        profile_stage(stages, "transport", began, prefix_calls, prefix_time)
        t_howard = perf_counter()
        howard_before = reporter.get("rust_howard_solves", 0)
        try:
            solution = solve_policy(
                problem,
                transport,
                initial_values=warm,
                progress=policy_progress,
                cancel_check=cancel_check,
                engine=engine,
                rust_report=reporter,
                howard_kernel=howard_kernel,
            )
        except (ResourceLimitError, NumericalInconclusiveError) as exc:
            return failed(previous, exc, "policy", level)
        stages["howard"] = {
            "seconds": perf_counter() - t_howard,
            "rust_solves": reporter.get("rust_howard_solves", 0) - howard_before,
        }
        prefix_calls = reporter.get("rust_advance_calls", 0)
        prefix_time = reporter.get("rust_advance_seconds", 0.0)
        began = perf_counter()
        sampler = sample_advance if advance is not None else None
        defects = preferred = None
        indicator_details: dict[str, float] = {}
        try:
            if solution.converged:
                # Keep the completed prior level until the next indicators finish.
                if isinstance(mesh, AdaptiveTensorMesh):
                    defects, preferred = _tensor_indicators(
                        problem,
                        transport,
                        mesh,
                        solution.values,
                        cancel_check,
                        sampler,
                        indicator_details,
                    )
                else:
                    defects = sampled_bellman_defects(
                        problem,
                        transport,
                        solution.values,
                        cancel_check=cancel_check,
                        adaptive_advance=sampler,
                        stats=indicator_details,
                    )
        except (ResourceLimitError, NumericalInconclusiveError) as exc:
            return failed(previous, exc, "indicators", level)
        profile_stage(stages, "indicators", began, prefix_calls, prefix_time)
        stages["indicators"]["details"] = indicator_details
        if rust_report is not None:
            _append_bounded(
                rust_report.setdefault("adaptive_levels", []),
                {"level": level, "stages": stages},
            )
        stage = AdaptiveStage(
            level,
            len(mesh.nodes),
            mesh.cell_count,
            None if defects is None else float(defects.max()),
            float(solution.values.mean()),
            perf_counter() - start,
            None if solution.converged else solution.status,
        )
        _append_bounded(history, stage)
        if progress is not None:
            progress(stage)
        _check_cancel(user_cancel)
        if defects is None:
            if previous is not None:
                return AdaptiveSolution(
                    previous.transport,
                    previous.solution,
                    tuple(history),
                    "policy_partial",
                )
            return AdaptiveSolution(transport, solution, tuple(history), "policy_partial")
        if stage.sampled_defect is not None and stage.sampled_defect <= problem.adaptive_tolerance:
            return AdaptiveSolution(transport, solution, tuple(history), "indicator_tolerance")
        if problem.max_refinements is not None and level >= problem.max_refinements:
            return AdaptiveSolution(transport, solution, tuple(history), "refinement_limit")
        previous = AdaptiveSolution(transport, solution, tuple(history), "resource_limit")
        refined: AdaptiveMesh | AdaptiveTensorMesh
        began = perf_counter()
        retained = _retained_bytes(transport) + solution.values.nbytes + solution.policy.nbytes

        def preflight(nodes):
            _check_cancel(cancel_check)
            _adaptive_peak_budget(problem, nodes, retained, engine, level + 1)

        try:
            _check_cancel(cancel_check)
            if isinstance(mesh, AdaptiveTensorMesh):
                refined = mesh.refine(
                    problem,
                    defects,
                    problem.adaptive_tolerance,
                    preferred,
                    refinement_budget=preflight,
                )
            else:
                marks = _mark(mesh, defects, problem.adaptive_tolerance)
                refined = mesh.refine(problem, marks, refinement_budget=preflight)
        except (ResourceLimitError, NumericalInconclusiveError) as exc:
            return failed(previous, exc, "refinement", level + 1)
        stages["python_mark_refine_seconds"] = perf_counter() - began
        if len(refined.nodes) <= len(mesh.nodes):
            return AdaptiveSolution(transport, solution, tuple(history), "mesh_resolution")
        began = perf_counter()
        try:
            _check_cancel(cancel_check)
            warm = mesh.interpolate(refined.nodes, solution.values)
            warm[refined.target_mask] = 0
            _check_cancel(cancel_check)
        except (ResourceLimitError, NumericalInconclusiveError) as exc:
            return failed(previous, exc, "prolongation", level + 1)
        stages["python_prolongation_seconds"] = perf_counter() - began
        mesh = refined
        del transport, solution, defects, preferred
        level += 1
