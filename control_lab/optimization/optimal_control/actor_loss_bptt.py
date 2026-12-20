"""Pathwise harmonic return with reverse propagation of shared actor weights."""

import numpy as np

from control_lab.diagnostics import CancelledError, ValidationError

from .actor_loss_terms import ActorTerm, zeros


def actor_input_vjp(actor, y, layers, du, scale_state):
    """Pull back an output cotangent to the actor's physical state input."""
    return _input_batch(actor, y, layers, du, scale_state)[0]


def _input_batch(actor, y, layers, du, scale_state):
    pullback = getattr(actor, "input_pullback", None)
    if pullback is not None:
        accelerated = pullback(y, layers, du)
        if accelerated is not None:
            return accelerated / scale_state
    delta = du * (1 - y * y)
    for level in range(len(layers) - 1, 0, -1):
        delta = (delta @ actor.params[2 * level].T) * (layers[level] > 0)
    return (delta @ actor.params[0].T) / scale_state


def pathwise_term(problem, model, actor, critic, objective, origins, horizon, cancel=None):
    """Average J_N and its gradient; invalid paths have return 1 and zero VJP.

    Use harmonic semigroup H(g,H(S,w))=H(g+S,w), and repropagate
    each saved hold in reverse to avoid keeping all RK4 activations resident.
    The fixed terminal branch is applied at the first sampled contact.
    """
    gradients = zeros(actor)
    total, invalid = 0.0, 0
    batch = getattr(objective, "batch", None)
    if batch is not None:
        for start in range(0, len(origins), batch.width):
            if cancel is not None and cancel():
                raise CancelledError("Retropropagação temporal cancelada.")
            rows = origins[start : start + batch.width]
            try:
                with np.errstate(over="raise", invalid="raise", divide="raise"):
                    term = _block(batch, actor, rows, horizon)
            except CancelledError:
                raise
            except (ValidationError, ArithmeticError, ValueError):
                term = pathwise_term(
                    problem,
                    model,
                    actor,
                    critic,
                    lambda *a, **kw: objective(*a, **kw),
                    rows,
                    horizon,
                    cancel,
                )
            weight = len(rows) / len(origins)
            total += weight * term.value
            invalid += term.invalid
            for summed, part in zip(gradients, term.gradients, strict=True):
                summed += weight * part
        return ActorTerm(total, gradients, invalid)

    sx = (model.state_upper - model.state_lower) / 2
    su = (model.action_upper - model.action_lower) / 2

    def stop_value(x):
        value = problem.terminal_value(x) if hasattr(problem, "terminal_controller") else 0.0
        return value, np.zeros_like(x)

    def cutoff_value(x):
        value, grad = critic.input_gradient(model.normalize_state(x))
        return value, grad / sx

    def check():
        if cancel is not None and cancel():
            raise CancelledError("Retropropagação temporal cancelada.")

    for origin in origins:
        check()
        x = np.asarray(origin)
        trajectory = []
        valid = True
        for _ in range(horizon):
            check()
            if model.contains_target(x):
                break
            y, _, _ = actor.forward(model.normalize_state(x)[None, :])
            u = model.denormalize_action(y[0])
            tr = model.transition(x, u, cancel_check=cancel)
            if tr.status != "ok":
                valid = False
                break
            trajectory.append((x, u, tr.cost))
            x = tr.x_next
        value, lam = stop_value(x) if model.contains_target(x) else cutoff_value(x)
        sample_grad = zeros(actor)
        if valid:
            for x, u, stage in reversed(trajectory):
                check()
                adj = objective(x, u, tail=lambda _y, v=value, g=lam: (v, g))
                if not adj.valid:
                    valid = False
                    break
                y, layers, _ = actor.forward(model.normalize_state(x)[None, :])
                delta = (adj.du * su)[None, :]
                p = actor.parameter_gradients(y, layers, delta)
                for summed, contribution in zip(sample_grad, p, strict=True):
                    summed *= (1 / (1 + stage * (1 - value))) ** 2
                    summed += contribution
                value = adj.value
                lam = adj.dx + actor_input_vjp(actor, y, layers, delta, sx)
        if not valid:
            total += 1.0
            invalid += 1
        else:
            total += value
            for summed, contribution in zip(gradients, sample_grad, strict=True):
                summed += contribution / len(origins)
    return ActorTerm(total / len(origins), gradients, invalid)


def _block(batch, actor, origins, horizon):
    """Propagate adjoints backwards, then weight local gradients by earlier holds."""
    model = batch.model
    su = (model.action_upper - model.action_lower) / 2
    x, valid, path = batch.rollout(actor, origins, horizon)
    value, lam = batch.tail(x)
    contributions = []
    while path:
        ids, state, cmd, stage = path.pop()
        adj = batch.score(state, cmd, tail=(value[ids], lam[ids]))
        valid[ids] &= adj.valid
        y, layers, _ = actor.forward(model.normalize_state(state))
        delta = adj.du * su
        pullback = getattr(actor, "trajectory_pullback", None)
        fused = (
            pullback(y, layers, delta, stage, value[ids], adj.dx, batch.scale)
            if pullback is not None
            else None
        )
        if fused is None:
            factor = (1 / (1 + stage * (1 - value[ids]))) ** 2
            lam[ids] = adj.dx + _input_batch(actor, y, layers, delta, batch.scale)
        else:
            lam[ids], factor = fused
        value[ids] = adj.value
        contributions.append((ids, state, delta, factor))

    # A failed path contributes 1 and no derivative, even for its valid prefix.
    prefix = valid.astype(float) / len(origins)
    gradients = zeros(actor)
    for ids, state, delta, factor in reversed(contributions):
        batch.check()
        y, layers, _ = actor.forward(model.normalize_state(state))
        local = actor.parameter_gradients(y, layers, delta * prefix[ids, None])
        for summed, part in zip(gradients, local, strict=True):
            summed += part
        prefix[ids] *= factor
    return ActorTerm(float(np.where(valid, value, 1).mean()), gradients, int((~valid).sum()))
