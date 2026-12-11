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
from typing import Literal

import numpy as np

from control_lab.core.optimal_control import OptimalControlProblem, Vector
from control_lab.diagnostics import CancelledError, NumericalInconclusiveError, ValidationError

from .policy import PolicySolution, harmonic_update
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
) -> int | None:
    best = math.inf
    selected = None
    for i, u in enumerate(transport.actions):
        _check_cancel(cancel_check)
        transition = held_transition(problem, x, u)
        if transition is None:
            continue
        endpoint, g = transition
        score = float(harmonic_update(_value_at(endpoint, transport, values), g))
        if score < best:  # First action in catalogue on an exact tie.
            selected, best = i, score
    return selected


def _rk4(
    problem: OptimalControlProblem, transport: Transport, x: np.ndarray, u: np.ndarray, h: float
) -> tuple[np.ndarray, float]:
    def domain_checked(z: np.ndarray) -> None:
        if not np.all(np.isfinite(z)):
            raise NumericalInconclusiveError("Estado não finito em passo RK4.")
        if not _inside(z, transport):
            raise _OutsideDomain("Estágio ou extremo RK4 fora do domínio; passo não registrado.")

    def rates(z: np.ndarray) -> tuple[np.ndarray, float]:
        domain_checked(z)  # Never evaluate a user expression outside its declared box.
        return problem.dynamics_at(z, u), problem.cost_at(z, u)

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
    times = [0.0]
    states = [x]
    indices: list[int] = []
    cost = 0.0
    initial_value: float | None = None
    warnings = ["sampled_target_detection"]
    if not solution.converged:
        warnings.append("partial_policy")

    def finish(reason: StopReason, detail: str | None = None) -> RolloutResult:
        ua = np.asarray(indices, dtype=np.int32)
        arrays = (np.asarray(times), np.stack(states), transport.actions[ua], ua)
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
        )

    try:
        _check_cancel(cancel_check)
        if not _inside(x, transport):
            return finish("initial_state_outside_domain")
        if problem.contains_target(x):
            initial_value = 0.0
            return finish("target_reached")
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

        # Anchor both clocks to avoid unnecessary reselection at RK4 substeps.
        t = 0.0
        for k in range(1, n_holds + 1):
            chosen = _choose(problem, transport, values, x, cancel_check)
            if chosen is None:
                return finish("no_admissible_action")
            u = transport.actions[chosen]
            hold_end = end if k == n_holds else min(end, k * problem.dt)
            hold_start = t
            for j in range(1, limit + 1):
                _check_cancel(cancel_check)
                if len(indices) >= limit:
                    return finish("step_limit")
                next_t = min(hold_end, hold_start + j * maximum)
                if next_t <= t:
                    return finish("numerical_failure", "O relógio não avança no passo solicitado.")
                candidate, step_cost = _rk4(problem, transport, x, u, next_t - t)
                if not math.isfinite(cost + step_cost):
                    return finish("numerical_failure", "Custo acumulado não finito.")
                x, t, cost = candidate, next_t, cost + step_cost
                times.append(t)
                states.append(x)
                indices.append(chosen)
                if problem.contains_target(x):
                    return finish("target_reached")
                if next_t == hold_end:
                    break
            if t == end:
                return finish("simulation_horizon")
        return finish("step_limit")
    except CancelledError:
        return finish("cancelled")
    except _OutsideDomain as exc:
        return finish("domain_exit", str(exc))
    except (NumericalInconclusiveError, ValidationError, ArithmeticError) as exc:
        return finish("numerical_failure", str(exc))
