"""Depth-batched detached score estimator with the scalar stream semantics."""

import math

import numpy as np

from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

from .gpi_batch import GPI_BATCH_ROWS, GPIBatch
from .harmonic_score import ScoreResult, harmonic_return, score_configuration

_SCORE_TAPE_BYTES = 2 * 1024**2


class ScoreTransitions(GPIBatch):
    """Reuse box RK4 transport and scalar rejection/cost checks for stochastic holds."""

    _training_method = "harmonic_vi"

    def record(self, key, delta):
        namespace, _, stage = key.partition("_")
        super().record(f"{namespace}_score_{stage}", delta)


def reinforce_rollout_batched(
    states,
    actor,
    model,
    transitions,
    critic,
    *,
    horizon,
    sigma,
    seed,
    stream=(),
    evaluation_budget,
    is_terminal=None,
    terminal_value=None,
    cancel_check=None,
):
    """Keep RNG/returns detached; only pre-tanh means receive a batched VJP.

    Rows within a block preserve start order. Each start has its own RNG;
    thinning the set of active rows cannot change any other start's draws.
    """
    x, lo, hi, seeds, mid, half = score_configuration(
        states,
        model.action_lower,
        model.action_upper,
        horizon,
        sigma,
        seed,
        stream,
        evaluation_budget,
    )
    # Store state, effective noise, identity, baseline and Gaussian density.
    # Re-evaluate the same frozen actor in backward, rather than retain the
    # hidden-layer activations of every trajectory and time step.
    bytes_per_start = 8 * horizon * (x.shape[1] + len(lo) + 3)
    if bytes_per_start > _SCORE_TAPE_BYTES:
        raise ResourceLimitError("Fita estocástica excede o orçamento do lote.")
    width = min(GPI_BATCH_ROWS, _SCORE_TAPE_BYTES // bytes_per_start)
    children = seeds.spawn(len(x))
    normalizer = len(lo) * (math.log(sigma) + math.log(2 * math.pi) / 2)
    goal = terminal_value if terminal_value is not None else lambda _: 0.0
    gradients = [np.zeros_like(p, dtype=float) for p in actor.params]
    returns, surrogate_by_start = np.empty(len(x)), np.zeros(len(x))
    calls = violations = contacts = truncations = 0

    def check():
        if cancel_check is not None and cancel_check():
            raise CancelledError("Trajetórias estocásticas em lote canceladas.")

    for start in range(0, len(x), width):
        check()
        block = x[start : start + width]
        count = len(block)
        prefix = np.zeros(count)
        local_return = returns[start : start + count]
        state = block.copy()
        alive = np.ones(count, dtype=bool)
        samplers = [np.random.default_rng(child) for child in children[start : start + count]]
        tape = []

        if is_terminal is not None:
            for i, xi in enumerate(state):
                if is_terminal(xi):
                    alive[i] = False
                    contacts += 1
                    local_return[i] = harmonic_return(0.0, goal(xi))

        for _ in range(horizon):
            check()
            ids = np.flatnonzero(alive)
            if not len(ids):
                break
            physical = state[ids]
            _, _, mean = actor.forward(model.normalize_state(physical))
            if mean.shape != (len(ids), len(lo)) or not np.isfinite(mean).all():
                raise ValidationError("Médias pré-tanh inválidas no estimador estocástico em lote.")
            noise = np.asarray([samplers[i].standard_normal(lo.shape) for i in ids])
            z = mean + sigma * noise
            if not np.isfinite(z).all():
                raise ValidationError("Amostra pré-tanh não finita.")
            commands = np.clip(mid + half * np.tanh(z), lo, hi)
            noise = (z - mean) / sigma
            # Use the same binary64 dot/logp and harmonic_return as the oracle.
            logp = np.asarray([-float(e @ e) / 2 - normalizer for e in noise])
            baselines = np.asarray(
                [harmonic_return(prefix[i], critic(q)) for i, q in zip(ids, physical, strict=True)]
            )
            tape.append((ids, physical, noise, logp, baselines))
            rows = transitions.transitions(physical, commands)
            calls += len(ids)
            for i, tr in zip(ids, rows, strict=True):
                if tr.status != "ok":
                    local_return[i] = 1.0
                    violations += 1
                    alive[i] = False
                    continue
                if tr.cost is None or not np.isfinite(tr.cost) or tr.cost < 0:
                    raise ValidationError("Transição admissível declarou custo inválido.")
                if tr.x_next.shape != state[i].shape or not np.isfinite(tr.x_next).all():
                    raise ValidationError("Transição admissível declarou sucessor inválido.")
                prefix[i] += tr.cost
                state[i] = tr.x_next
                if tr.terminal:
                    local_return[i] = harmonic_return(prefix[i], goal(state[i]))
                    contacts += 1
                    alive[i] = False
        for i in np.flatnonzero(alive):
            local_return[i] = harmonic_return(prefix[i], critic(state[i]))
            truncations += 1

        for ids, physical, noise, logp, baselines in tape:
            check()
            advantage = local_return[ids] - baselines
            surrogate_by_start[start + ids] += advantage * logp
            cotangent = advantage[:, None] * noise / sigma
            y, saved, _ = actor.forward(model.normalize_state(physical))
            local = actor.parameter_gradients(y, saved, cotangent, raw=True)
            check()
            if len(local) != len(gradients) or any(
                g.shape != total.shape or not np.isfinite(g).all()
                for g, total in zip(local, gradients, strict=True)
            ):
                raise ValidationError("VJP inválido do ator na perda estocástica em lote.")
            for total, g in zip(gradients, local, strict=True):
                total += g

    check()  # Includes terminal-only and final critic evaluations.
    return ScoreResult(
        float(surrogate_by_start.sum() / len(x)),
        tuple(g / len(x) for g in gradients),
        returns,
        calls,
        violations,
        contacts,
        truncations,
        seed,
        stream,
    )
