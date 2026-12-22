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
        batch = getattr(objective, "batch", None)
        commands = model.denormalize_action(y)
        if batch is None:
            outcomes = [objective(x, u) for x, u in zip(states, commands, strict=True)]
            q = np.asarray([row.value for row in outcomes])
            invalid = sum(not row.valid for row in outcomes)
            du = np.asarray([row.du for row in outcomes])
        else:
            rows = batch.evaluate(objective, states, commands)
            q, du = rows.value, rows.du
            invalid = int((~rows.valid).sum())
        scale = (model.action_upper - model.action_lower) / 2
        dq = du * scale / len(states)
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


def visited_states(problem, model, actor, initial, horizon, cancel=None, *, batch=None):
    """Actor-induced states with the sampling distribution detached."""
    from control_lab.diagnostics import CancelledError, ValidationError

    if batch is not None:
        blocks = []
        context = getattr(batch, "rust_context", None)
        counters = context["counters"] if context and context.get("ellipsoid_refit_c") else None
        for start in range(0, len(initial), batch.width):
            if cancel is not None and cancel():
                raise CancelledError("Amostragem do ator cancelada.")
            rows = initial[start : start + batch.width]
            before = counters.get("rust_domain_rk4_rows", 0) if counters is not None else 0
            try:
                with np.errstate(over="raise", invalid="raise", divide="raise"):
                    _, _, path = batch.rollout(actor, rows, horizon)
                if path:
                    ids = np.concatenate([step[0] for step in path])
                    ordered = np.concatenate([step[1] for step in path])
                    blocks.append(ordered[np.argsort(ids, kind="stable")])
                if counters is not None:
                    count = counters.get("rust_domain_rk4_rows", 0) - before
                    # A failed block is replayed by the scalar path, and does
                    # not establish native sampling of the returned states.
                    key = "c_visited_completed_rk4_rows"
                    counters[key] = counters.get(key, 0) + count
            except CancelledError:
                raise
            except (ValidationError, ArithmeticError, ValueError):
                blocks.append(visited_states(problem, model, actor, rows, horizon, cancel))
                if counters is not None:
                    key = "python_c_visited_fallback_origins"
                    counters[key] = counters.get(key, 0) + len(rows)
        return np.concatenate(blocks) if blocks else np.empty((0, len(problem.states)))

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
