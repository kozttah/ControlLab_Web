"""Held-action implicit trapezoid and positive simplex transport.

Target nodes are absorbing. A converged endpoint outside the closed state
box is inadmissible, not projected back to the mesh. This endpoint-based
discrete model does not certify the continuous path between two nodes.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Protocol, Self

import numpy as np
from scipy.optimize import root

from control_lab.core.optimal_control import GRID_LIMITS, OptimalControlProblem, Vector
from control_lab.diagnostics import (
    CancelledError,
    NumericalInconclusiveError,
    ResourceLimitError,
    ValidationError,
)
from control_lab.fuzzy.symbolic_qlpv import evaluate_vectorized

_BATCH_SIZE = 4096
_STEP_TOL = 32 * np.finfo(float).eps


class TransportMesh(Protocol):
    """An in-domain mesh with a positive stencil of at most dimension + 1."""

    @property
    def nodes(self) -> np.ndarray: ...
    @property
    def target_mask(self) -> np.ndarray: ...
    @property
    def lower(self) -> np.ndarray: ...
    @property
    def upper(self) -> np.ndarray: ...

    def stencils(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]: ...


def _cartesian(axes: tuple[np.ndarray, ...]) -> np.ndarray:
    shape = tuple(map(len, axes))
    nodes = np.empty((math.prod(shape), len(axes)))
    for j, axis in enumerate(axes):
        outer, inner = math.prod(shape[:j]), math.prod(shape[j + 1 :])
        nodes[:, j].reshape(outer, len(axis), inner)[:] = axis[None, :, None]
    return nodes


class GridTerminal(Protocol):
    def contains(self, x: np.ndarray) -> bool: ...
    def action(self, x: np.ndarray) -> np.ndarray: ...
    def harmonic_value(self, x: np.ndarray, mode: str) -> float: ...


def _target(
    problem: OptimalControlProblem, x: np.ndarray, terminal: GridTerminal | None = None
) -> np.ndarray:
    if terminal is not None:
        batch = getattr(terminal, "contains_many", None)
        if batch is not None:
            return batch(x)
        return np.asarray([terminal.contains(row) for row in x], dtype=bool)
    return np.all((x >= problem.target_lower) & (x <= problem.target_upper), axis=1)


def _readonly(a: np.ndarray) -> np.ndarray:
    a.flags.writeable = False
    return a


@dataclass(frozen=True)
class CartesianMesh:
    """C-order tensor layout, split into Freudenthal simplices per cell.

    Sort normalized coordinates stably in descending order. The d+1 vertices
    start at the lower corner and increment those axes in that order. Weights
    are successive coordinate differences, hence nonnegative and sum to one.
    """

    axes: tuple[np.ndarray, ...]
    nodes: np.ndarray
    target_mask: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    terminal: GridTerminal | None = None

    @classmethod
    def from_problem(
        cls, problem: OptimalControlProblem, *, terminal: GridTerminal | None = None
    ) -> Self:
        problem.grid_budget()
        axes = tuple(_readonly(a) for a in problem.state_axes())
        nodes = _cartesian(axes)
        target = _target(problem, nodes, terminal)
        if not np.any(target):
            raise ValidationError(
                "A malha não contém nenhum nó no alvo.", parameters={"field": "target"}
            )
        return cls(
            axes,
            _readonly(nodes),
            _readonly(target),
            _readonly(nodes[0].copy()),
            _readonly(nodes[-1].copy()),
            terminal,
        )

    def stencils(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return flat indices, weights, and validity. Invalid rows are all zero."""
        xy = np.asarray(points, dtype=float)
        d = len(self.axes)
        if xy.ndim != 2 or xy.shape[1] != d:
            raise ValidationError(
                "Dimensões incompatíveis na consulta de malha.", parameters={"field": "x"}
            )
        valid = np.all(np.isfinite(xy) & (xy >= self.lower) & (xy <= self.upper), axis=1)
        indices = np.zeros((len(xy), d + 1), dtype=np.int32)
        weights = np.zeros((len(xy), d + 1))
        p = xy[valid]
        if not len(p):
            return indices, weights, valid
        low = np.empty(p.shape, dtype=np.int32)
        frac = np.empty(p.shape)
        shape = tuple(map(len, self.axes))
        strides = np.asarray([math.prod(shape[j + 1 :]) for j in range(d)], dtype=np.int32)
        for j, axis in enumerate(self.axes):
            # Valid upper endpoints use the final cell with fraction exactly 1.
            k = np.minimum(np.searchsorted(axis, p[:, j], side="right") - 1, len(axis) - 2)
            low[:, j] = k
            frac[:, j] = (p[:, j] - axis[k]) / (axis[k + 1] - axis[k])
        order = np.argsort(-frac, axis=1, kind="stable")
        t = np.take_along_axis(frac, order, axis=1)
        corner = low @ strides
        indices[valid, 0] = corner
        indices[valid, 1:] = corner[:, None] + np.cumsum(strides[order], axis=1)
        weights[valid, 0] = 1 - t[:, 0]
        weights[valid, 1:d] = t[:, :-1] - t[:, 1:]
        weights[valid, d] = t[:, -1]
        return indices, weights, valid


def check_transport_budget(problem: OptimalControlProblem, nodes: int) -> dict[str, int]:
    """Reserve a bounded d+1 stencil for arbitrary meshes before table allocation."""
    if isinstance(nodes, bool) or not isinstance(nodes, int) or nodes < 1:
        raise ValidationError("Número de nós inválido.", parameters={"field": "grid"})
    d, m = len(problem.states), len(problem.actions)
    actions = math.prod(problem.action_points)
    pairs, stencil = nodes * actions, d + 1
    estimate = 2 * (pairs * (stencil * 16 + 40) + nodes * (d * 8 + 64) + actions * m * 8)
    usage = {
        "nodes": nodes,
        "actions": actions,
        "pairs": pairs,
        "stencil_width": stencil,
        "estimated_bytes": estimate,
    }
    limits = GRID_LIMITS[problem.profile]
    if any(a > b for a, b in zip((nodes, actions, pairs, estimate), limits, strict=True)):
        raise ResourceLimitError(
            "Reduza a malha ou a grade de ações antes de calcular.",
            parameters={"field": "grid", **usage},
        )
    return usage


def _dynamics(problem: OptimalControlProblem, x: np.ndarray, u: np.ndarray) -> np.ndarray:
    # Include a state column first so a constant expression broadcasts to the batch.
    env = {var.name: x[:, j] for j, var in enumerate(problem.states)}
    env.update((var.name, np.full(len(x), u[j])) for j, var in enumerate(problem.actions))
    parts = [evaluate_vectorized(e, env) for e in problem.dynamics]
    return np.column_stack(parts)


def _displacement(dt: float, f0: np.ndarray, f1: np.ndarray) -> np.ndarray:
    # Average before multiplying by dt to keep the step numerically finite.
    # The equal-rate branch avoids discarding identical subnormal rates.
    return np.asarray(dt * np.where(f0 == f1, f0, 0.5 * f0 + 0.5 * f1))


def _converged(
    y: np.ndarray, x: np.ndarray, dt: float, f0: np.ndarray, f1: np.ndarray
) -> np.ndarray:
    # Evaluate the actual trapezoidal residual, not a solver status or iterate change.
    with np.errstate(over="ignore", invalid="ignore"):
        displacement = _displacement(dt, f0, f1)
        residual = (y - x) - displacement
        magnitude = np.maximum(np.abs(y), np.abs(x))
        roundoff = magnitude - np.nextafter(magnitude, 0)
        tolerance = _STEP_TOL * np.abs(displacement) + 2 * roundoff
        return np.all(np.isfinite(residual) & (np.abs(residual) <= tolerance), axis=-1)


def _step_error(x: np.ndarray, u: np.ndarray, dt: float) -> NumericalInconclusiveError:
    return NumericalInconclusiveError(
        "Não foi possível resolver o passo trapezoidal implícito. Reduza Δt.",
        parameters={"field": "dt", "state": x.tolist(), "action": u.tolist(), "dt": dt},
    )


def _scalar_root(
    problem: OptimalControlProblem, x: np.ndarray, u: np.ndarray, f0: np.ndarray
) -> np.ndarray:
    def residual(y: np.ndarray) -> np.ndarray:
        f1 = problem.dynamics_at(y, u)
        with np.errstate(over="ignore", invalid="ignore"):
            return (y - x) - _displacement(problem.dt, f0, f1)

    with np.errstate(all="ignore"):
        seed = x + problem.dt * f0
    # Both attempts solve the same nonlinear trapezoidal equation.
    for guess in (seed, x):
        if not np.all(np.isfinite(guess)):
            continue
        try:
            y = np.asarray(root(residual, guess, options={"maxfev": 100, "xtol": 1e-11}).x)
            if np.all(np.isfinite(y)) and _converged(
                y, x, problem.dt, f0, problem.dynamics_at(y, u)
            ):
                return y
        except (ValidationError, ArithmeticError, ValueError):
            continue
    raise _step_error(x, u, problem.dt)


def _check_cancel(cancel_check: Callable[[], bool] | None) -> None:
    if cancel_check is not None and cancel_check():
        raise CancelledError("Transporte cancelado.")


def _advance(
    problem: OptimalControlProblem,
    x: np.ndarray,
    u: np.ndarray,
    cancel_check: Callable[[], bool] | None = None,
) -> np.ndarray:
    try:
        f0 = _dynamics(problem, x, u)
    except (ValidationError, ArithmeticError, ValueError) as exc:
        # Scalar reevaluation preserves the contract's field and point diagnostics.
        for row in x:
            problem.dynamics_at(row, u)
        raise ValidationError(
            "Dinâmica não avaliável durante o transporte.", parameters={"field": "dynamics"}
        ) from exc
    out = np.empty_like(x)
    active = np.arange(len(x))
    with np.errstate(over="ignore", invalid="ignore"):
        predictor = x + problem.dt * f0
    # A finite predictor is only a starting iterate. It can be returned only
    # when checked against the full implicit trapezoidal equation below.
    guess = np.where(np.isfinite(predictor), predictor, x)
    # Vectorized Picard solves the implicit equation cheaply on ordinary meshes.
    # Rows that are stiff or outside the expression domain during iteration use
    # a checked nonlinear root solve, never an explicit time integrator.
    for iteration in range(48):
        if iteration % 8 == 0:
            _check_cancel(cancel_check)
        if not len(active):
            break
        try:
            f1 = _dynamics(problem, guess, u)
        except (ValidationError, ArithmeticError, ValueError):
            break
        done = _converged(guess, x[active], problem.dt, f0[active], f1)
        out[active[done]] = guess[done]
        active = active[~done]
        with np.errstate(over="ignore", invalid="ignore"):
            guess = x[active] + _displacement(problem.dt, f0[active], f1[~done])
        if not np.all(np.isfinite(guess)):
            break
    for at, i in enumerate(active):
        if at % 32 == 0:
            _check_cancel(cancel_check)
        out[i] = _scalar_root(problem, x[i], u, f0[i])
    return out


def _inputs(problem: OptimalControlProblem, x: Vector, u: Vector) -> tuple[np.ndarray, np.ndarray]:
    vectors = []
    for raw, bounds, field in ((x, problem.states, "x"), (u, problem.actions, "u")):
        try:
            value = np.asarray(raw, dtype=float)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValidationError("Vetor inválido.", parameters={"field": field}) from exc
        if (
            value.shape != (len(bounds),)
            or not np.all(np.isfinite(value))
            or not all(b.lower <= v <= b.upper for v, b in zip(value, bounds, strict=True))
        ):
            raise ValidationError("Vetor incompatível com o domínio.", parameters={"field": field})
        vectors.append(value)
    return vectors[0], vectors[1]


def implicit_trapezoidal_step(problem: OptimalControlProblem, x: Vector, u: Vector) -> np.ndarray:
    """Compute the held-action endpoint, without clipping an outside endpoint."""
    sx, su = _inputs(problem, x, u)
    return _advance(problem, sx[None, :], su)[0]


def _rates(problem: OptimalControlProblem, x: np.ndarray, u: np.ndarray) -> np.ndarray:
    if problem.cost is None:
        return np.ones(len(x))
    if isinstance(problem.cost, tuple):
        c, q, r = problem.cost
        with np.errstate(over="ignore", invalid="ignore"):
            return np.asarray(c + np.square(x) @ np.asarray(q) + u @ np.asarray(r) @ u)
    env = {var.name: x[:, j] for j, var in enumerate(problem.states)}
    env.update((var.name, np.full(len(x), u[j])) for j, var in enumerate(problem.actions))
    try:
        return evaluate_vectorized(problem.cost, env)
    except (ValidationError, ArithmeticError, ValueError) as exc:
        for row in x:
            problem.cost_at(row, u)
        raise ValidationError(
            "Custo não avaliável durante o transporte.", parameters={"field": "cost"}
        ) from exc


def _positive_rates(problem: OptimalControlProblem, x: np.ndarray, u: np.ndarray) -> np.ndarray:
    rates = _rates(problem, x, u)
    bad = ~np.isfinite(rates) | ((rates <= 0) & ~_target(problem, x))
    if np.any(bad):
        row = x[int(np.argmax(bad))]
        raise ValidationError(
            "Custo deve ser finito e positivo fora do alvo.",
            parameters={"field": "cost", "state": row.tolist(), "action": u.tolist()},
        )
    return rates


def _costs(
    problem: OptimalControlProblem, x: np.ndarray, y: np.ndarray, u: np.ndarray, rates: np.ndarray
) -> np.ndarray:
    # halving rates first also works when dt/2 would underflow for a subnormal dt.
    with np.errstate(over="ignore", invalid="ignore"):
        g = _displacement(problem.dt, rates, _positive_rates(problem, y, u))
    bad = ~np.isfinite(g) | (g <= 0)
    if np.any(bad):
        i = int(np.argmax(bad))
        raise ValidationError(
            "O custo trapezoidal integrado deve ser finito e positivo.",
            parameters={
                "field": "cost",
                "state": x[i].tolist(),
                "successor": y[i].tolist(),
                "action": u.tolist(),
            },
        )
    return np.asarray(g)


def held_transition(
    problem: OptimalControlProblem,
    x: Vector,
    u: Vector,
    *,
    terminal: GridTerminal | None = None,
    allow_terminal_start: bool = False,
) -> tuple[np.ndarray, float] | None:
    """Admissible endpoint and cost; None for an absorbing start or exit."""
    sx, su = _inputs(problem, x, u)
    if not allow_terminal_start and (
        terminal.contains(sx) if terminal is not None else problem.contains_target(sx)
    ):
        return None
    row = sx[None, :]
    rates = _positive_rates(problem, row, su)
    y = _advance(problem, row, su)
    if any(not b.lower <= v <= b.upper for v, b in zip(y[0], problem.states, strict=True)):
        return None
    return y[0], float(_costs(problem, row, y, su, rates)[0])


@dataclass(frozen=True)
class Transport:
    """Compact immutable node/action table. Invalid rows have zero placeholders."""

    mesh: TransportMesh
    actions: np.ndarray
    indices: np.ndarray
    weights: np.ndarray
    costs: np.ndarray
    admissible: np.ndarray
    terminal: GridTerminal | None = None
    terminal_mode: str = "zero"
    terminal_nodes: np.ndarray | None = None
    terminal_successors: np.ndarray | None = None

    def boundary_values(self) -> np.ndarray:
        return (
            np.zeros(len(self.mesh.nodes)) if self.terminal_nodes is None else self.terminal_nodes
        )


def _expand_uniform_rows(rs, rows, n, actions, d, has_terminal):
    """Validate adapter output and restore absorbing target rows."""
    pairs = (len(rows), actions)
    out = {}
    for key, shape, kind in (
        ("admissible", pairs, "biu"),
        ("costs", pairs, "f"),
        ("indices", (*pairs, d + 1), "iu"),
        ("weights", (*pairs, d + 1), "f"),
        ("terminal_successors", pairs, "f"),
    ):
        value = rs.get(key)
        if key == "terminal_successors" and not has_terminal:
            if value is not None:
                raise ValidationError("Contorno terminal inesperado no transporte Rust.")
            out[key] = None
            continue
        array = np.asarray(value)
        if array.shape != shape or array.dtype.kind not in kind:
            raise ValidationError(f"Formato inválido no transporte Rust: {key}.")
        dtype = {"indices": np.int32, "admissible": np.bool_}.get(key, np.float64)
        if key == "indices" and np.any((array < 0) | (array >= n)):
            raise ValidationError("Índice de estêncil inválido no transporte Rust.")
        if key == "admissible" and np.any((array != 0) & (array != 1)):
            raise ValidationError("Máscara inválida no transporte Rust.")
        if key == "terminal_successors":
            if np.any(~np.isnan(array) & (~np.isfinite(array) | (array < 0) | (array > 1))):
                raise ValidationError("Valor terminal inválido no transporte Rust.")
            full = np.full((n, *shape[1:]), np.nan, dtype=dtype)
        else:
            if key == "costs":
                active = np.asarray(rs["admissible"], dtype=bool)
                if np.any(np.isnan(array) | (array < 0) | (active & ~np.isfinite(array))):
                    raise ValidationError("Custos inválidos no transporte Rust.")
                array = np.where(active, array, 0.0)
            elif not np.all(np.isfinite(array)) or np.any(array < 0):
                raise ValidationError(f"Valores inválidos no transporte Rust: {key}.")
            full = np.zeros((n, *shape[1:]), dtype=dtype)
        full[rows] = array
        out[key] = full
    if np.any(out["admissible"] & (out["costs"] <= 0)):
        raise ValidationError("Custo admissível não positivo no transporte Rust.")
    interpolated = out["admissible"]
    if has_terminal:
        interpolated = interpolated & np.isnan(out["terminal_successors"])
    if np.any(np.abs(np.sum(out["weights"][interpolated], axis=-1) - 1) > 1e-12):
        raise ValidationError("Pesos do simplex inválidos no transporte Rust.")
    return out


def _transport_ir(problem):
    from control_lab.core.optimal_rust_contract import compile_expression_graph

    symbols = [v.name for v in (*problem.states, *problem.actions)]
    dyn_ir = compile_expression_graph(problem.dynamics, symbols)
    if problem.cost is None:
        cost_ir = None
    elif isinstance(problem.cost, tuple):
        from control_lab.fuzzy.symbolic_qlpv import parse_expression

        c_val, q_weights, r_mat = problem.cost
        terms = [repr(float(c_val))]
        for var, w in zip(problem.states, q_weights, strict=True):
            if w != 0:
                terms.append(f"({float(w)!r})*({var.name})^2")
        for i, vi in enumerate(problem.actions):
            for j, vj in enumerate(problem.actions):
                rij = r_mat[i][j]
                if rij != 0:
                    terms.append(f"({float(rij)!r})*({vi.name})*({vj.name})")
        cost_ir = compile_expression_graph([parse_expression(" + ".join(terms))], symbols)
    else:
        cost_ir = compile_expression_graph([problem.cost], symbols)
    return dyn_ir, cost_ir


def make_adaptive_advance(problem, lower, upper, terminal, kernel, cancel_check, report):
    """Compile once; validate each batch from the trusted advance adapter."""
    dyn_ir, cost_ir = _transport_ir(problem)

    def run(nodes, actions):
        _check_cancel(cancel_check)
        started = perf_counter()
        raw = kernel(
            dyn_ir, cost_ir, x_lo=lower, x_hi=upper, nodes=nodes, actions=actions, dt=problem.dt
        )
        elapsed = perf_counter() - started
        _check_cancel(cancel_check)
        fails = raw.get("picard_failures")
        if type(fails) is not int or not 0 <= fails <= len(nodes) * len(actions):
            raise ValidationError("Contagem Picard inválida no avanço Rust.")
        if report is not None:
            report["rust_advance_calls"] = report.get("rust_advance_calls", 0) + 1
            report["rust_advance_seconds"] = report.get("rust_advance_seconds", 0.0) + elapsed
        if fails:
            return {"picard_failures": fails}
        mask = np.asarray(raw.get("admissible"))
        y, g = np.asarray(raw.get("next_states")), np.asarray(raw.get("costs"))
        shape = (len(nodes), len(actions))
        if (
            mask.shape != shape
            or mask.dtype.kind not in "biu"
            or np.any((mask != 0) & (mask != 1))
            or y.shape != (*shape, len(lower))
            or g.shape != shape
            or y.dtype.kind != "f"
            or g.dtype.kind != "f"
        ):
            raise ValidationError("Forma inválida no retorno do avanço Rust.")
        ok = mask.astype(bool)
        endpoints = y[ok]
        if not np.all(
            np.isfinite(endpoints) & (endpoints >= lower) & (endpoints <= upper)
        ) or not np.all(np.isfinite(g[ok]) & (g[ok] > 0)):
            raise ValidationError("Sucessor ou custo inválido no avanço Rust.")
        # ABI advance does not receive the target geometry. Verify both rates
        # for nonunit costs with the host, allowing zero only on the target.
        if cost_ir is not None:
            for j, u in enumerate(actions):
                if np.any(ok[:, j]):
                    ids = np.flatnonzero(ok[:, j])
                    c0 = _positive_rates(problem, nodes[ids], u)
                    verified = _costs(problem, nodes[ids], y[ids, j], u, c0)
                    if not np.allclose(verified, g[ids, j], rtol=1e-12, atol=0):
                        raise ValidationError("Custo trapezoidal Rust não confirmado.")
        return {"picard_failures": 0, "admissible": ok, "costs": g, "next_states": y}

    return run


def _build_transport_rust(
    problem: OptimalControlProblem,
    mesh: TransportMesh,
    actions: np.ndarray,
    lower: np.ndarray,
    upper: np.ndarray,
    terminal: GridTerminal | None,
    mode: str,
    nodes_terminal: np.ndarray | None,
    rust_report: dict[str, Any] | None,
    kernel: Callable[..., dict[str, Any]] | None = None,
    advance: Callable[..., dict[str, Any]] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> Transport | None:
    def _record_fallback(reason: str) -> None:
        if rust_report is not None:
            rust_report["transport_fallback_reason"] = reason
            rust_report.setdefault("fallback_reason", reason)

    if kernel is None and advance is None:
        from .rust_bridge import (
            advance_transport_native,
            build_transport_uniform_native,
            native_lib_available,
        )

        if not native_lib_available():
            _record_fallback("rust_native_unavailable")
            return None

    dyn_ir, cost_ir = _transport_ir(problem)
    n, d = mesh.nodes.shape
    a = len(actions)

    if (
        advance is None
        and isinstance(mesh, CartesianMesh)
        and problem.grid_kind != "adaptive"
        and getattr(terminal, "contains_many", None) is None
    ):
        lqr_arg = None
        if terminal is not None:
            trim = getattr(terminal, "trim", None)
            p_mat = getattr(terminal, "P", None)
            rho = getattr(terminal, "rho", None)
            if (
                mode == "quadratic"
                and trim is not None
                and p_mat is not None
                and rho is not None
                and len(trim.active) == d
            ):
                lqr_arg = (
                    np.asarray(trim.x, dtype=np.float64),
                    np.asarray(p_mat, dtype=np.float64),
                    float(rho),
                )
            else:
                # Non-quadratic or partial-active LQR terminal: use arbitrary-mesh Rust advance + Python terminal eval
                lqr_arg = None

        if terminal is None or lqr_arg is not None:
            uniform = build_transport_uniform_native if kernel is None else kernel
            rows = np.flatnonzero(~mesh.target_mask)
            if not len(rows):
                _record_fallback("no_active_transport_rows")
                return None
            rs = uniform(
                dyn_ir,
                cost_ir,
                points=tuple(len(ax) for ax in mesh.axes),
                x_lo=lower,
                x_hi=upper,
                nodes=mesh.nodes[rows],
                actions=actions,
                dt=problem.dt,
                lqr=lqr_arg,
            )
            if kernel is not None:
                _check_cancel(cancel_check)
                if type(rs.get("picard_failures")) is not int or rs["picard_failures"] < 0:
                    raise ValidationError("Contagem Picard inválida no transporte Rust.")
            if rs["picard_failures"] > 0:
                _record_fallback(f"picard_failures_{rs['picard_failures']}")
                return None
            rs = _expand_uniform_rows(rs, rows, n, a, d, lqr_arg is not None)
            adm = rs["admissible"].copy()
            costs = np.where(adm, rs["costs"], 0.0)
            indices = rs["indices"].copy()
            weights = rs["weights"].copy()
            direct = (
                rs["terminal_successors"].copy() if rs["terminal_successors"] is not None else None
            )
            # Target nodes are absorbing (inadmissible rows with zero placeholders)
            target = mesh.target_mask
            adm[target, :] = False
            costs[target, :] = 0.0
            indices[target, :, :] = 0
            weights[target, :, :] = 0.0
            if direct is not None:
                direct[target, :] = np.nan
                hit = np.isfinite(direct) & adm
                weights[hit, :] = 0.0
            if rust_report is not None:
                rust_report["rust_transport_tables"] = (
                    int(rust_report.get("rust_transport_tables", 0)) + 1
                )
            return Transport(
                mesh,
                _readonly(actions),
                _readonly(indices),
                _readonly(weights),
                _readonly(costs),
                _readonly(adm),
                terminal,
                mode,
                None if nodes_terminal is None else _readonly(nodes_terminal),
                None if direct is None else _readonly(direct),
            )

    if kernel is not None:
        _record_fallback("unsupported_injected_uniform_profile")
        return None

    # Adaptive / arbitrary mesh (or non-quadratic terminal LQR): Rust Picard advance + mesh.stencils
    active = np.flatnonzero(~mesh.target_mask)
    shape = (n, a)
    indices = np.zeros((*shape, d + 1), dtype=np.int32)
    weights = np.zeros((*shape, d + 1))
    costs = np.zeros(shape)
    admissible = np.zeros(shape, dtype=bool)
    direct = np.full(shape, np.nan) if terminal is not None else None
    if len(active):
        rs = (
            advance(mesh.nodes[active], actions)
            if advance is not None
            else advance_transport_native(
                dyn_ir,
                cost_ir,
                x_lo=lower,
                x_hi=upper,
                nodes=mesh.nodes[active],
                actions=actions,
                dt=problem.dt,
            )
        )
        if rs["picard_failures"] > 0:
            _record_fallback(f"picard_failures_{rs['picard_failures']}")
            return None
        for j in range(a):
            inside = rs["admissible"][:, j]
            if not np.any(inside):
                continue
            y_in = rs["next_states"][inside, j, :]
            ids, wts, located = mesh.stencils(y_in)
            if not np.all(located):
                _record_fallback("stencil_uncovered")
                return None
            good = active[inside]
            indices[good, j] = ids
            weights[good, j] = wts
            if terminal is not None and direct is not None:
                hit = _target(problem, y_in, terminal)
                direct[good[hit], j] = [terminal.harmonic_value(x, mode) for x in y_in[hit]]
                weights[good[hit], j] = 0.0
            costs[good, j] = rs["costs"][inside, j]
            admissible[good, j] = True
    if rust_report is not None and len(active):
        field = (
            "hybrid_advance_transport_tables" if advance is not None else "rust_transport_tables"
        )
        rust_report[field] = int(rust_report.get(field, 0)) + 1
    return Transport(
        mesh,
        _readonly(actions),
        _readonly(indices),
        _readonly(weights),
        _readonly(costs),
        _readonly(admissible),
        terminal,
        mode,
        None if nodes_terminal is None else _readonly(nodes_terminal),
        None if direct is None else _readonly(direct),
    )


def build_transport(
    problem: OptimalControlProblem,
    mesh: TransportMesh | None = None,
    *,
    cancel_check: Callable[[], bool] | None = None,
    terminal: GridTerminal | None = None,
    engine: str = "python",
    rust_report: dict[str, Any] | None = None,
    transport_kernel: Callable[..., dict[str, Any]] | None = None,
    adaptive_advance: Callable[..., dict[str, Any]] | None = None,
) -> Transport:
    """Precompute shape (nodes, actions, d+1) and (nodes, actions) tables."""
    _check_cancel(cancel_check)
    if getattr(problem, "terminal_lqr", None) is not None and terminal is None:
        raise ValidationError(
            "Resolva o alvo LQR antes do transporte.", parameters={"field": "target"}
        )
    if mesh is None:
        mesh = CartesianMesh.from_problem(problem, terminal=terminal)
    n, d = len(mesh.nodes), len(problem.states)
    budget = check_transport_budget(problem, n)
    lower = np.asarray([x.lower for x in problem.states])
    upper = np.asarray([x.upper for x in problem.states])
    if (
        mesh.nodes.shape != (n, d)
        or mesh.target_mask.shape != (n,)
        or mesh.target_mask.dtype != np.bool_
        or not np.array_equal(mesh.lower, lower)
        or not np.array_equal(mesh.upper, upper)
        or not np.all(np.isfinite(mesh.nodes) & (mesh.nodes >= lower) & (mesh.nodes <= upper))
        or not np.array_equal(mesh.target_mask, _target(problem, mesh.nodes, terminal))
        or not np.any(mesh.target_mask)
    ):
        raise ValidationError(
            "Malha incompatível com o domínio ou alvo.", parameters={"field": "grid"}
        )
    actions = _cartesian(problem.action_axes())
    shape = (n, budget["actions"])
    terminal_config = getattr(problem, "terminal_lqr", None)
    mode = getattr(terminal_config, "terminal_value", "zero")
    nodes_terminal = np.zeros(n) if terminal is not None else None
    if terminal is not None and nodes_terminal is not None:
        nodes_terminal[mesh.target_mask] = [
            terminal.harmonic_value(x, mode) for x in mesh.nodes[mesh.target_mask]
        ]

    if engine in ("rust_wasm", "auto"):
        accelerated = _build_transport_rust(
            problem,
            mesh,
            actions,
            lower,
            upper,
            terminal,
            mode,
            nodes_terminal,
            rust_report,
            transport_kernel,
            adaptive_advance,
            cancel_check,
        )
        if accelerated is not None:
            return accelerated
        if (transport_kernel is not None or adaptive_advance is not None) and engine == "rust_wasm":
            raise NumericalInconclusiveError(
                f"Transporte {'adaptativo' if adaptive_advance is not None else 'uniforme'} Rust não concluiu sem fallback."
            )
        if rust_report is not None:
            rust_report["python_transport_fallback_attempts"] = (
                int(rust_report.get("python_transport_fallback_attempts", 0)) + 1
            )

    indices = np.zeros((*shape, d + 1), dtype=np.int32)
    weights = np.zeros((*shape, d + 1))
    costs = np.zeros(shape)
    admissible = np.zeros(shape, dtype=bool)
    direct = np.full(shape, np.nan) if terminal is not None else None
    active = np.flatnonzero(~mesh.target_mask)
    for j, u in enumerate(actions):
        for lo in range(0, len(active), _BATCH_SIZE):
            _check_cancel(cancel_check)
            rows = active[lo : lo + _BATCH_SIZE]
            x = mesh.nodes[rows]
            r0 = _positive_rates(problem, x, u)
            y = _advance(problem, x, u, cancel_check)
            inside = np.all((y >= lower) & (y <= upper), axis=1)
            if not np.any(inside):
                continue
            ids, w, located = mesh.stencils(y[inside])
            if (
                ids.shape != (int(inside.sum()), d + 1)
                or w.shape != ids.shape
                or located.shape != (len(ids),)
                or not np.all(located)
                or not np.issubdtype(ids.dtype, np.integer)
                or np.any((ids < 0) | (ids >= n))
                or not np.all(np.isfinite(w) & (w >= 0))
                or not np.allclose(w.sum(axis=1), 1, rtol=0, atol=16 * np.finfo(float).eps)
            ):
                raise NumericalInconclusiveError(
                    "Estêncil não cobre o domínio ou não é positivo.", parameters={"field": "grid"}
                )
            good = rows[inside]
            indices[good, j] = ids
            weights[good, j] = w
            if terminal is not None and direct is not None:
                yy = y[inside]
                hit = _target(problem, yy, terminal)
                direct[good[hit], j] = [terminal.harmonic_value(x, mode) for x in yy[hit]]
                weights[good[hit], j] = 0.0
            costs[good, j] = _costs(problem, x[inside], y[inside], u, r0[inside])
            admissible[good, j] = True
    result = Transport(
        mesh,
        _readonly(actions),
        _readonly(indices),
        _readonly(weights),
        _readonly(costs),
        _readonly(admissible),
        terminal,
        mode,
        None if nodes_terminal is None else _readonly(nodes_terminal),
        None if direct is None else _readonly(direct),
    )
    if rust_report is not None:
        rust_report["python_transport_tables"] = (
            int(rust_report.get("python_transport_tables", 0)) + 1
        )
        reason = rust_report.get("transport_fallback_reason") if engine != "python" else None
        if isinstance(reason, str) and reason.startswith(("picard_failures_", "stencil_uncovered")):
            recovered = f"{reason}_recovered_python"
            rust_report["transport_fallback_reason"] = recovered
            if rust_report.get("fallback_reason") == reason:
                rust_report["fallback_reason"] = recovered
    return result
