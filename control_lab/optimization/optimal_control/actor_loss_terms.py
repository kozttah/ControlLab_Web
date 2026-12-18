"""Independent supervised and one-step harmonic actor losses."""

from dataclasses import dataclass

import numpy as np


@dataclass
class ActorTerm:
    value: float
    gradients: list
    invalid: int = 0


def zeros(actor):
    return [np.zeros_like(w) for w in actor.params]


def combine(terms, weights, actor):
    """Absolute independent weights; no normalization by the sum of weights."""
    gradients = zeros(actor)
    report = {}
    for name, result in terms.items():
        weight = weights[name]
        for total, grad in zip(gradients, result.gradients, strict=True):
            total += weight * grad
        report[name] = {
            "value": float(result.value),
            "weighted": float(weight * result.value),
            "gradient_norm": float(np.sqrt(sum(np.sum(g * g) for g in result.gradients))),
            "invalid": int(result.invalid),
        }
    return gradients, report


def one_step_terms(actor, model, objective, states, u_g, q_g, names):
    """R/B/C on the supplied fixed states; B uses the positive hinge."""
    states = np.asarray(states)
    y, saved, _ = actor.forward(model.normalize_state(states))
    results = {}
    if "R" in names:
        error = y - u_g
        results["R"] = ActorTerm(
            float(np.mean(error**2)), actor.parameter_gradients(y, saved, 2 * error / error.size)
        )
    if "B" in names or "C" in names:
        outcomes = [
            objective(x, u) for x, u in zip(states, model.denormalize_action(y), strict=True)
        ]
        q = np.asarray([row.value for row in outcomes])
        invalid = sum(not row.valid for row in outcomes)
        scale = (model.action_upper - model.action_lower) / 2
        dq = np.asarray([row.du for row in outcomes]) * scale / len(states)
        if "B" in names:
            gap = q - q_g
            results["B"] = ActorTerm(
                float(np.mean(np.maximum(gap, 0))),
                actor.parameter_gradients(y, saved, dq * (gap > 0)[:, None]),
                invalid,
            )
        if "C" in names:
            results["C"] = ActorTerm(
                float(np.mean(q)), actor.parameter_gradients(y, saved, dq), invalid
            )
    return results


def visited_states(problem, model, actor, initial, horizon, cancel=None):
    """Actor-induced states with the sampling distribution detached."""
    from control_lab.diagnostics import CancelledError

    states = []
    for state in initial:
        x = np.asarray(state)
        for _ in range(horizon):
            if cancel is not None and cancel():
                raise CancelledError("Amostragem do ator cancelada.")
            if model.contains_target(x):
                break
            states.append(x)
            y = actor.forward(model.normalize_state(x)[None, :])[0][0]
            tr = model.transition(x, model.denormalize_action(y), cancel_check=cancel)
            if tr.status != "ok":
                break
            x = tr.x_next
    return np.asarray(states).reshape((-1, len(problem.states)))
