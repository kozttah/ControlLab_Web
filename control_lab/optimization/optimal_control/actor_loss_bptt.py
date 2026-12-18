"""Pathwise harmonic return with reverse propagation of shared actor weights."""

import numpy as np

from control_lab.diagnostics import CancelledError

from .actor_loss_terms import ActorTerm, zeros


def actor_input_vjp(actor, y, layers, du, scale_state):
    """Pull back an output cotangent to the actor's physical state input."""
    delta = du * (1 - y * y)
    for level in range(len(layers) - 1, 0, -1):
        delta = (delta @ actor.params[2 * level].T) * (layers[level] > 0)
    return (delta @ actor.params[0].T)[0] / scale_state


def pathwise_term(problem, model, actor, critic, objective, origins, horizon, cancel=None):
    """Average J_N and its gradient; invalid paths have return 1 and zero VJP.

    Use harmonic semigroup H(g,H(S,w))=H(g+S,w), and repropagate
    each saved hold in reverse to avoid keeping all RK4 activations resident.
    The fixed terminal branch is applied at the first sampled contact.
    """
    gradients = zeros(actor)
    total, invalid = 0.0, 0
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
                adj = objective(x, u, tail=lambda _y: (value, lam))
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
