"""Observe a stationary harmonic solution with sampled, held feedback.

Feedback samples are spaced by the synthesis time step; RK4 substeps and the
observation horizon do not enter the HJB. Target entry is checked at the
initial condition and accepted integration endpoints, not localized in
continuous time. A narrow or point target crossed between samples can be
missed; neither a finite value nor a finite rollout certifies arrival.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from numbers import Real
from typing import Any, Literal

import numpy as np

from control_lab.core.optimal_control import OptimalControlProblem, Vector
from control_lab.diagnostics import CancelledError, NumericalInconclusiveError, ValidationError

from .policy import PolicySolution, harmonic_update
from .sim_batch import SimulationBatch
from .transport import Transport, held_transition

StopReason = Literal[
    "target_reached",
    "simulation_horizon",
    "initial_state_outside_domain",
    "saturated",
    "no_admissible_action",
    "domain_exit",
    "numerical_failure",
    "cancelled",
    "step_limit",
]
_MAX_SUBSTEPS = {"desktop": 100_000, "mobile": 25_000}


@dataclass(frozen=True, slots=True)
class RolloutResult:
    """States at times; actions apply to successive intervals, never the last sample."""

    times: np.ndarray
    states: np.ndarray
    actions: np.ndarray
    action_indices: np.ndarray
    accumulated_cost: float
    initial_value: float | None
    stop_reason: StopReason
    method: str
    step: float
    hold_period: float
    warnings: tuple[str, ...]
    detail: str | None
    arrival_time: float | None = None
    terminal_cost: float | None = None
    switches: tuple[tuple[float, str], ...] = ()
    target_exits: int = 0
    target_returns: int = 0


class _OutsideDomain(Exception):
    """An RK4 trial stage or endpoint lies beyond the declared state box."""


def _input_state(x: Vector, dimension: int) -> np.ndarray:
    try:
        raw = np.asarray(x)
        if raw.dtype.kind not in "fiu" or (
            raw.ndim == 1 and any(isinstance(y, (bool, np.bool_)) for y in x)
        ):
            raise ValueError("non-numeric initial state")
        state = np.array(raw, dtype=float, copy=True)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError(
            "Condição inicial inválida.", parameters={"field": "initial_state"}
        ) from exc
    if state.shape != (dimension,) or not np.all(np.isfinite(state)):
        raise ValidationError(
            "Informe uma condição inicial finita com um valor por estado.",
            parameters={"field": "initial_state"},
        )
    return state


def _time_parameter(value: float, field: str, *, strictly_positive: bool = False) -> float:
    try:
        if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
            raise ValueError("non-numeric time")
        number = float(value)
        if not math.isfinite(number) or number < 0 or (strictly_positive and number == 0):
            raise ValueError("time outside supported range")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError(
            "Informe um tempo finito e válido.", parameters={"field": field}
        ) from exc
    return number


def _inside(x: np.ndarray, transport: Transport) -> bool:
    return bool(np.all((x >= transport.mesh.lower) & (x <= transport.mesh.upper)))


def _value_at(x: np.ndarray, transport: Transport, values: np.ndarray) -> float:
    if transport.terminal is not None and transport.terminal.contains(x):
        return transport.terminal.harmonic_value(x, transport.terminal_mode)
    indices, weights, valid = transport.mesh.stencils(x[None, :])
    width = len(x) + 1
    if (
        indices.shape != (1, width)
        or weights.shape != indices.shape
        or valid.shape != (1,)
        or not valid[0]
        or indices.dtype.kind not in "iu"
        or np.any((indices < 0) | (indices >= len(values)))
        or not np.all(np.isfinite(weights) & (weights >= 0))
        or not np.isclose(weights.sum(), 1, rtol=0, atol=16 * np.finfo(float).eps)
    ):
        raise NumericalInconclusiveError("O estêncil não cobre a consulta de simulação.")
    selected = values[indices[0]]
    v = float(np.dot(weights[0], selected))
    # Preserve exact saturation despite rounding in a normalized stencil.
    return float(1 - np.dot(weights[0], 1 - selected)) if v > 0.5 else v


def _check_cancel(cancel_check: Callable[[], bool] | None) -> None:
    if cancel_check is not None and cancel_check():
        raise CancelledError("Simulação cancelada.")


def _choose(
    problem: OptimalControlProblem,
    transport: Transport,
    values: np.ndarray,
    x: np.ndarray,
    cancel_check: Callable[[], bool] | None,
    *,
    allow_terminal_start: bool = False,
) -> int | None:
    best = math.inf
    selected = None
    for i, u in enumerate(transport.actions):
        _check_cancel(cancel_check)
        transition = held_transition(
            problem, x, u, terminal=transport.terminal, allow_terminal_start=allow_terminal_start
        )
        if transition is None:
            continue
        endpoint, g = transition
        score = float(harmonic_update(_value_at(endpoint, transport, values), g))
        if score < best:  # First action in catalogue on an exact tie.
            selected, best = i, score
    return selected


def _rk4(
    problem: OptimalControlProblem,
    transport: Transport,
    x: np.ndarray,
    u: np.ndarray,
    h: float,
    *,
    accumulate_cost: bool = True,
) -> tuple[np.ndarray, float]:
    def domain_checked(z: np.ndarray) -> None:
        if not np.all(np.isfinite(z)):
            raise NumericalInconclusiveError("Estado não finito em passo RK4.")
        if not _inside(z, transport):
            raise _OutsideDomain("Estágio ou extremo RK4 fora do domínio; passo não registrado.")

    def rates(z: np.ndarray) -> tuple[np.ndarray, float]:
        domain_checked(z)  # Never evaluate a user expression outside its declared box.
        return problem.dynamics_at(z, u), problem.cost_at(z, u) if accumulate_cost else 0.0

    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        k1, c1 = rates(x)
        k2, c2 = rates(x + (0.5 * h) * k1)
        k3, c3 = rates(x + (0.5 * h) * k2)
        k4, c4 = rates(x + h * k3)
        slope = np.where(
            (k1 == k2) & (k1 == k3) & (k1 == k4),
            k1,  # Preserve a constant held derivative exactly, including on point targets.
            k1 / 6 + k2 / 3 + k3 / 3 + k4 / 6,
        )
        result = x + h * slope
        domain_checked(result)
        # Stage cost is an additional integrated state, with the same held action.
        g = h * math.fsum((c1 / 6, c2 / 3, c3 / 3, c4 / 6))
    if not math.isfinite(g) or g < 0:
        raise NumericalInconclusiveError("Custo acumulado inválido em passo RK4.")
    return result, g


def rollout_policy(
    problem: OptimalControlProblem,
    transport: Transport,
    solution: PolicySolution,
    initial_state: Vector,
    horizon: float,
    *,
    step: float | None = None,
    cancel_check: Callable[[], bool] | None = None,
    continue_after_contact: bool = False,
    use_local_lqr: bool | None = None,
    sim_kernels: dict[str, Any] | None = None,
) -> RolloutResult:
    """Run bounded RK4 using only the supplied, in-memory solution and catalogue.

    Choose among the original discrete actions by one-step harmonic greedy
    scoring at each synthesis sample. Use repeated smaller RK4 steps with the
    same action, truncating the last step to the observation horizon. Only
    accepted in-domain steps appear in the traces. A rejected RK4 stage reports
    a conservative domain stop, not a localized exit time. Never pass a
    persisted unverified snapshot as the in-memory solution.
    """
    x = _input_state(initial_state, len(problem.states))
    end = _time_parameter(horizon, "horizon")
    maximum = _time_parameter(
        max(problem.dt / 4, math.ulp(0.0)) if step is None else step,
        "step",
        strictly_positive=True,
    )
    values = solution.values
    if values.shape != (len(transport.mesh.nodes),) or not np.all(
        np.isfinite(values) & (values >= 0) & (values <= 1)
    ):
        raise ValidationError("Valores harmônicos inválidos.", parameters={"field": "solution"})
    sim = None if sim_kernels is None else SimulationBatch.bind(problem, sim_kernels, cancel_check)

    def advance(x: np.ndarray, u: np.ndarray, h: float, accumulate: bool):
        if sim is not None:
            result, stages, status = sim.advance(
                x[None, :], u[None, :], np.asarray([h]), mode=0, substeps=1
            )
            if status[0] == 0:
                # Keep the original scalar cost, exact fsum, and grid target
                # positivity rules. No post-contact cost is evaluated.
                if not accumulate:
                    return result[0], 0.0
                try:
                    g = h * math.fsum(
                        problem.cost_at(z, u) / w
                        for z, w in zip(stages[0], (6, 3, 3, 6), strict=True)
                    )
                except (ValidationError, ArithmeticError):
                    # Restore the scalar failure detail and precedence.
                    pass
                else:
                    if math.isfinite(g) and g >= 0:
                        return result[0], g
            # Failed physical lanes replay solely to obtain the original reason and
            # detail (cost may have failed before the first rejected RK stage).
            sim.counters["python_sim_replays"] = sim.counters.get("python_sim_replays", 0) + 1
        return _rk4(problem, transport, x, u, h, accumulate_cost=accumulate)

    times = [0.0]
    states = [x]
    indices: list[int] = []
    controls: list[np.ndarray] = []
    cost = 0.0
    arrival: float | None = None
    terminal_cost: float | None = None
    switches: list[tuple[float, str]] = []
    target_exits = target_returns = 0
    terminal = transport.terminal
    local_enabled = bool(
        getattr(getattr(problem, "terminal_lqr", None), "use_local_lqr", False)
        if use_local_lqr is None
        else use_local_lqr
    )

    def in_target(x: np.ndarray) -> bool:
        return terminal.contains(x) if terminal is not None else problem.contains_target(x)

    def contribution(x: np.ndarray) -> float:
        if terminal is None:
            return 0.0
        w = terminal.harmonic_value(x, transport.terminal_mode)
        return float(w / (1 - w)) if w < 1 else float("inf")

    initial_value: float | None = None
    warnings = ["sampled_target_detection"]
    if not solution.converged:
        warnings.append("partial_policy")

    def finish(reason: StopReason, detail: str | None = None) -> RolloutResult:
        ua = np.asarray(indices, dtype=np.int32)
        arrays = (
            np.asarray(times),
            np.stack(states),
            np.asarray(controls).reshape(-1, len(problem.actions)),
            ua,
        )
        for a in arrays:
            a.flags.writeable = False
        return RolloutResult(
            *arrays,
            cost,
            initial_value,
            reason,
            "rk4",
            maximum,
            problem.dt,
            tuple(warnings),
            detail,
            arrival,
            terminal_cost,
            tuple(switches),
            target_exits,
            target_returns,
        )

    try:
        _check_cancel(cancel_check)
        if not _inside(x, transport):
            return finish("initial_state_outside_domain")
        if in_target(x):
            initial_value = _value_at(x, transport, values) if terminal is not None else 0.0
            arrival, terminal_cost = 0.0, contribution(x)
            if terminal is None or not (continue_after_contact or local_enabled):
                return finish("target_reached")
        else:
            initial_value = _value_at(x, transport, values)
        if initial_value == 1:
            return finish("saturated", "O valor em malha não certifica inalcançabilidade contínua.")
        if initial_value >= 0.95:
            warnings.append("near_saturation")
        if end == 0:
            return finish("simulation_horizon")

        limit = _MAX_SUBSTEPS[problem.profile]
        holds, per_hold = end / problem.dt, min(end, problem.dt) / maximum
        if holds > limit or per_hold > limit:
            return finish("step_limit", "Diminua o horizonte ou aumente o passo de observação.")
        n_holds = max(1, math.ceil(holds))
        if n_holds * max(1, math.ceil(per_hold)) > limit:
            return finish("step_limit", "Diminua o horizonte ou aumente o passo de observação.")

        # A detected contact interrupts the exterior hold for the local law.
        t = 0.0
        previous_mode = "external"
        while t < end:
            use_local = terminal is not None and local_enabled and in_target(x)
            mode = "local" if use_local else "external"
            if previous_mode != mode:
                switches.append((t, mode))
                previous_mode = mode
            if use_local and terminal is not None:
                chosen, u = -1, np.asarray(terminal.action(x), dtype=float)
                if not np.all(np.isfinite(u)) or any(
                    not v.lower <= q <= v.upper for q, v in zip(u, problem.actions, strict=True)
                ):
                    return finish("no_admissible_action", "Comando local fora dos limites.")
            else:
                found = _choose(
                    problem,
                    transport,
                    values,
                    x,
                    cancel_check,
                    allow_terminal_start=terminal is not None and arrival is not None,
                )
                if found is None:
                    return finish("no_admissible_action")
                chosen, u = found, transport.actions[found]
            hold_start, hold_end = t, min(end, t + problem.dt)
            for j in range(1, limit + 1):
                _check_cancel(cancel_check)
                if len(indices) >= limit:
                    return finish("step_limit")
                next_t = min(hold_end, hold_start + j * maximum)
                if next_t <= t:
                    return finish("numerical_failure", "O relógio não avança no passo solicitado.")
                was_inside = in_target(x)
                candidate, step_cost = advance(x, u, next_t - t, arrival is None)
                if not math.isfinite(cost + step_cost):
                    return finish("numerical_failure", "Custo acumulado não finito.")
                x, t, cost = candidate, next_t, cost + step_cost
                states.append(x)
                times.append(t)
                indices.append(chosen)
                controls.append(u.copy())
                inside = in_target(x)
                first = arrival is None and inside
                if first:
                    arrival, terminal_cost = t, contribution(x)
                    if terminal is None or not (continue_after_contact or local_enabled):
                        return finish("target_reached")
                elif arrival is not None:
                    target_exits += int(was_inside and not inside)
                    target_returns += int(not was_inside and inside)
                if (
                    terminal is not None and local_enabled and inside != use_local
                ) or t == hold_end:
                    break
        return finish("simulation_horizon")
    except CancelledError:
        return finish("cancelled")
    except _OutsideDomain as exc:
        return finish("domain_exit", str(exc))
    except (NumericalInconclusiveError, ValidationError, ArithmeticError) as exc:
        return finish("numerical_failure", str(exc))
