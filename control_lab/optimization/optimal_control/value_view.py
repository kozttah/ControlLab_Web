"""Bounded read-only visualizations of a solved harmonic value function.

A section fixes the hidden coordinates. A projection takes a minimum over a
finite, deterministic set of hidden-coordinate samples, not a certificate of
the continuum minimum. Plot interpolation is likewise only for visualization.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

from control_lab.diagnostics import CancelledError, NumericalInconclusiveError, ValidationError

from .meshless_gpi import _network_from_weights
from .meshless_model import MeshlessModel
from .terminal_meshless import resolve_meshless_terminal

_MAX_AXIS = 65
_PROJECTION_AXIS = 33
_BATCH = 256
# Public state envelope is at most 20 dimensions. No Cartesian product of
# hidden axes: fixed work across dimensions, including all sampled boundaries.
_PRIMES = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71)


def _cancel(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise CancelledError("Visualização da função valor cancelada.")


def _radical_inverse(index: int, base: int) -> float:
    fraction = 1.0 / base
    out = 0.0
    while index:
        index, digit = divmod(index, base)
        out += digit * fraction
        fraction /= base
    return out


def _hidden_design(lower, upper, hidden, fixed, target):
    lo, hi = lower[hidden], upper[hidden]
    # For one hidden coordinate use the whole 33-point regular grid. For
    # higher dimensions use low-discrepancy interior samples and corners.
    if len(hidden) == 1:
        samples = np.linspace(lo, hi, 33)
    else:
        unit = np.array(
            [[_radical_inverse(k, p) for p in _PRIMES[: len(hidden)]] for k in range(1, 25)]
        )
        samples = np.vstack((lo, hi, lo + (hi - lo) * unit))
    center = lo + (hi - lo) * 0.5
    return np.unique(np.vstack((fixed[hidden], target[hidden], center, samples)), axis=0)


def _plot(problem, evaluator, axes, mode, fixed_state, *, cancelled=None) -> dict[str, Any]:
    lower = np.array([s.lower for s in problem.states], dtype=float)
    upper = np.array([s.upper for s in problem.states], dtype=float)
    n = len(lower)
    if (
        not isinstance(axes, (tuple, list))
        or len(axes) != 2
        or any(type(axis) is not int or not 0 <= axis < n for axis in axes)
        or axes[0] == axes[1]
    ):
        raise ValidationError("Escolha dois estados distintos para visualizar a função valor.")
    if mode not in ("section", "projection"):
        raise ValidationError("Selecione seção ou projeção da função valor.")
    fixed = np.asarray(fixed_state, dtype=float)
    if fixed.shape != (n,) or np.any(~np.isfinite(fixed) | (fixed < lower) | (fixed > upper)):
        raise ValidationError("Coordenadas fixas devem pertencer ao domínio.")
    _cancel(cancelled)
    i, j = axes
    hidden = [k for k in range(n) if k not in axes]
    approximate = mode == "projection" and bool(hidden)
    count = _PROJECTION_AXIS if approximate else _MAX_AXIS
    x, y = np.linspace(lower[i], upper[i], count), np.linspace(lower[j], upper[j], count)
    xx, yy = np.meshgrid(x, y)
    query = np.tile(fixed, (xx.size, 1))
    query[:, i], query[:, j] = xx.ravel(), yy.ravel()
    if approximate:
        target = np.asarray(problem.target_lower) * 0.5 + np.asarray(problem.target_upper) * 0.5
        samples = _hidden_design(lower, upper, hidden, fixed, target)
    else:
        samples = fixed[hidden][None, :]
    best = np.full(len(query), np.inf)
    for sample in samples:
        query[:, hidden] = sample
        for start in range(0, len(query), _BATCH):
            _cancel(cancelled)
            end = start + _BATCH
            values = np.asarray(evaluator(query[start:end]))
            if values.shape != (len(query[start:end]),) or np.any(
                ~np.isfinite(values) | (values < -1e-12) | (values > 1 + 1e-12)
            ):
                raise NumericalInconclusiveError(
                    "Consulta da função valor não produziu valores harmônicos válidos."
                )
            best[start:end] = np.minimum(best[start:end], np.clip(values, 0, 1))
    _cancel(cancelled)
    return {
        "x": x.tolist(),
        "y": y.tolist(),
        "values": best.reshape(xx.shape).tolist(),
        "mesh": None,
        "interpolation": "sampled",
        "axes": list(axes),
        "mode": mode,
        "approximate": approximate,
        "hidden_samples": int(len(samples)),
    }


def mesh_value_view(problem, transport, solution, axes, mode, fixed_state, *, cancelled=None):
    """Interpolate the existing mesh solution, without rebuilding it."""

    def evaluate(query):
        ids, weights, valid = transport.mesh.stencils(query)
        if not np.all(valid):
            raise NumericalInconclusiveError("A malha não cobre os pontos do gráfico.")
        selected = solution.values[ids]
        values = np.sum(selected * weights, axis=1)
        # Retain precision near the harmonic saturation boundary, as in the
        # native 2D plot.
        return np.where(values > 0.5, 1 - np.sum((1 - selected) * weights, axis=1), values)

    return _plot(problem, evaluate, axes, mode, fixed_state, cancelled=cancelled)


def meshless_value_view(problem, critic_weights, axes, mode, fixed_state, *, cancelled=None):
    """Evaluate the frozen critic at physical states, using its normalization."""
    _cancel(cancelled)
    problem = resolve_meshless_terminal(problem, cancelled=cancelled)
    model = MeshlessModel.from_problem(problem)
    critic = _network_from_weights(problem, model, "critic", critic_weights)
    local = getattr(problem, "terminal_controller", None)

    def evaluate(query):
        values = critic.forward(model.normalize_state(query))[0][:, 0]
        if local is None:
            inside = np.all((query >= model.target_lower) & (query <= model.target_upper), axis=1)
            values[inside] = 0.0
        else:
            for k, state in enumerate(query):
                if problem.contains_target(state):
                    values[k] = problem.terminal_value(state)
        return values

    return _plot(problem, evaluate, axes, mode, fixed_state, cancelled=cancelled)
