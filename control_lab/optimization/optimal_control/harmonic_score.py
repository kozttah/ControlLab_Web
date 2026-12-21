"""Detached score-function estimator for the stochastic harmonic actor loss."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

Pullback = Callable[[np.ndarray], Sequence[np.ndarray]]
Actor = Callable[[np.ndarray], tuple[np.ndarray, Pullback]]
Step = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, float, bool, bool]]


@dataclass(frozen=True)
class ScoreResult:
    surrogate: float
    gradients: tuple[np.ndarray, ...]
    returns: np.ndarray
    transition_calls: int
    violations: int
    contacts: int
    truncations: int
    seed: int
    stream: tuple[int, ...]


def harmonic_return(cost: float, value: float) -> float:
    if not math.isfinite(cost) or cost < 0 or not 0 <= value <= 1:
        raise ValidationError("Custo acumulado ou contorno harmônico inválido.")
    # Avoid cancellation when value and cost are small.
    product = cost * (1 - value)
    return (value + product) / (1 + product)


def score_terms(
    noise: np.ndarray, log_density: float, sigma: float, final_return: float, baseline: float
) -> tuple[float, np.ndarray]:
    """Stop gradient through return, baseline, sampled action, and state."""
    advantage = final_return - baseline
    return advantage * log_density, advantage * noise / sigma


def score_configuration(states, lower, upper, horizon, sigma, seed, stream, evaluation_budget):
    x = np.asarray(states, dtype=float)
    lo, hi = np.asarray(lower, dtype=float), np.asarray(upper, dtype=float)
    if (
        x.ndim != 2
        or not x.size
        or not np.isfinite(x).all()
        or lo.ndim != 1
        or not lo.size
        or hi.shape != lo.shape
        or not np.isfinite(lo).all()
        or not np.isfinite(hi).all()
        or np.any(lo >= hi)
        or type(horizon) is not int
        or horizon < 1
        or isinstance(sigma, bool)
        or not np.isfinite(sigma)
        or sigma <= 0
        or any(type(k) is not int or not 0 <= k < 2**32 for k in (seed, *stream))
    ):
        raise ValidationError("Parâmetros inválidos para a perda estocástica do ator.")
    maximum = len(x) * horizon
    if type(evaluation_budget) is not int or evaluation_budget < maximum:
        raise ResourceLimitError(
            "Orçamento insuficiente para as trajetórias estocásticas.",
            parameters={"required": maximum, "limit": evaluation_budget},
        )
    seed_sequence = np.random.SeedSequence(seed, spawn_key=(0x4553434F, *stream))
    half = hi / 2 - lo / 2
    mid = hi / 2 + lo / 2
    if np.any(half <= 0):
        raise ValidationError("Escala física de comando estocástico não representável.")
    return x, lo, hi, seed_sequence, mid, half


def reinforce_rollout(
    states: np.ndarray,
    actor_mean_and_pullback: Actor,
    transition: Step,
    critic: Callable[[np.ndarray], float],
    *,
    lower: np.ndarray,
    upper: np.ndarray,
    horizon: int,
    sigma: float,
    seed: int,
    stream: tuple[int, ...] = (),
    evaluation_budget: int,
    is_terminal: Callable[[np.ndarray], bool] | None = None,
    terminal_value: Callable[[np.ndarray], float] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> ScoreResult:
    """Mean over trajectories of temporal score sums; no pathwise gradient.

    Actor supplies pre-tanh means and a VJP only in those means. Each VJP
    must treat its input state as fixed, and actor parameters must be frozen
    for the entire call. A separate deterministic RNG is derived per start.
    """
    x, lo, hi, seed_sequence, mid, half = score_configuration(
        states, lower, upper, horizon, sigma, seed, stream, evaluation_budget
    )
    goal = terminal_value if terminal_value is not None else lambda _: 0.0
    gradients: list[np.ndarray] | None = None
    returns = []
    surrogate = 0.0
    calls = violations = contacts = truncations = 0

    def check_cancel() -> None:
        if cancel_check is not None and cancel_check():
            raise CancelledError("Trajetórias estocásticas canceladas.")

    for start, child in zip(x, seed_sequence.spawn(len(x)), strict=True):
        check_cancel()
        state = start.copy()
        prefix = 0.0
        tape: list[tuple[np.ndarray, float, float, Pullback]] = []
        rng = np.random.default_rng(child)
        if is_terminal is not None and is_terminal(state):
            contacts += 1
            returns.append(harmonic_return(0.0, goal(state)))
            continue
        for _ in range(horizon):
            check_cancel()
            mu, pullback = actor_mean_and_pullback(state.copy())
            mu = np.asarray(mu, dtype=float)
            if mu.shape != lo.shape or not np.isfinite(mu).all():
                raise ValidationError("Média pré-tanh inválida no estimador estocástico.")
            noise = rng.standard_normal(lo.shape)
            z = mu + sigma * noise
            if not np.isfinite(z).all():
                raise ValidationError("Amostra pré-tanh não finita.")
            u = np.clip(mid + half * np.tanh(z), lo, hi)
            noise = (z - mu) / sigma
            logp = -float(noise @ noise) / 2 - len(mu) * (
                math.log(sigma) + math.log(2 * math.pi) / 2
            )
            tape.append((noise, logp, harmonic_return(prefix, critic(state)), pullback))
            nxt, cost, valid, terminal = transition(state, u)
            calls += 1
            if not valid:
                final = 1.0
                violations += 1
                break
            if not np.isfinite(cost) or cost < 0:
                raise ValidationError("Transição admissível declarou custo inválido.")
            prefix += cost
            state = np.asarray(nxt, dtype=float)
            if state.shape != start.shape or not np.isfinite(state).all():
                raise ValidationError("Transição admissível declarou sucessor inválido.")
            if terminal:
                final = harmonic_return(prefix, goal(state))
                contacts += 1
                break
        else:
            final = harmonic_return(prefix, critic(state))
            truncations += 1
        returns.append(final)
        for noise, logp, baseline, pullback in tape:
            check_cancel()
            term, cotangent = score_terms(noise, logp, sigma, final, baseline)
            surrogate += term
            g = [np.asarray(a, dtype=float) for a in pullback(cotangent)]
            if gradients is None:
                gradients = [np.zeros_like(a) for a in g]
            if len(g) != len(gradients) or any(
                a.shape != b.shape or not np.isfinite(a).all() for a, b in zip(g, gradients)
            ):
                raise ValidationError("VJP inválido do ator para a perda estocástica.")
            for a, b in zip(g, gradients, strict=True):
                b += a
    if gradients is None:
        # Preserve the parameter layout for all-terminal batches without
        # sampling, evolving the plant, or incorporating a score term.
        _, pullback = actor_mean_and_pullback(x[0].copy())
        gradients = [np.zeros_like(a, dtype=float) for a in pullback(np.zeros_like(lo))]
    return ScoreResult(
        surrogate / len(x),
        tuple(g / len(x) for g in gradients),
        np.asarray(returns),
        calls,
        violations,
        contacts,
        truncations,
        seed,
        stream,
    )
