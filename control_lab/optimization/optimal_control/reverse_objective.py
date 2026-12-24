"""Physical-coordinate shift and harmonic score for direct actor optimization."""

import numpy as np

from .reverse_gpi_rk4 import harmonic_hold_composition, harmonic_hold_vjp
from .reverse_gpi_tape import ReverseTape


def reverse_tapes(problem):
    """Compile the reference dynamics and (when symbolic) cost tapes once."""
    symbols = [v.name for v in (*problem.states, *problem.actions)]
    cost = problem.cost
    return (
        ReverseTape(problem.dynamics, symbols),
        ReverseTape([cost], symbols)
        if cost is not None and not hasattr(cost, "state_reference")
        else None,
    )


def adjoint_problem_score(
    problem, model, network, *, cancel=None, batched=False, rust_context=None, tapes=None
):
    tape, cost_tape = reverse_tapes(problem) if tapes is None else tapes
    n = len(problem.states)
    sx = (model.state_upper - model.state_lower) / 2
    cost = problem.cost
    qt = hasattr(cost, "state_reference")

    def cost_gradient(x, u):
        if qt:
            dx, du = x - cost.state_reference, u - cost.action_reference
            q, r = np.asarray(cost.q) @ dx, np.asarray(cost.r) @ du
            return float(cost.constant + dx @ q + du @ r), 2 * q, 2 * r
        if cost_tape is not None:
            values, saved = cost_tape.forward(np.r_[x, u])
            grad = cost_tape.backward(saved, np.ones(1))
            return float(values[0]), grad[:n], grad[n:]
        return 1.0, np.zeros_like(x), np.zeros_like(u)

    def critic(x):
        value, gradient = network.input_gradient(model.normalize_state(x))
        return value, gradient / sx

    local = getattr(problem, "terminal_controller", None)
    boundary = None
    if local is not None and problem.terminal_lqr.terminal_value == "quadratic":
        ac = list(local.trim.active)

        def boundary(x):
            evaluate = getattr(local, "harmonic_value_and_gradient", None)
            if evaluate is not None:
                return evaluate(x, "quadratic")
            e = x[ac] - local.trim.x[ac]
            w = e @ local.P @ e
            gradient = np.zeros_like(x)
            gradient[ac] = 2 * (local.P @ e) / (1 + w) ** 2
            return float(w / (1 + w)), gradient

    def evaluate(fn, x, u, tail=None):
        return fn(
            tape,
            x,
            u,
            duration=model.dt,
            substeps=model.substeps,
            inside=model._inside,
            action_valid=lambda v: bool(
                np.all(v >= model.action_lower) and np.all(v <= model.action_upper)
            ),
            terminal=model.contains_target,
            cost=cost_gradient,
            critic=critic if tail is None else tail,
            boundary=boundary,
            cancel_check=cancel,
        )

    def score(x, u, *, tail=None):
        return evaluate(harmonic_hold_vjp, x, u, tail)

    if not batched and local is None and rust_context is None:
        score.composition = lambda x, u: evaluate(harmonic_hold_composition, x, u)

    if batched and local is not None and rust_context is not None and rust_context.get("ellipsoid"):
        from .ellipsoid_vi import EllipsoidVI

        width = min(128, 262144 // (4 * model.substeps * len(problem.states)))
        score.batch = EllipsoidVI(
            model,
            network,
            tape,
            cost,
            cost_tape,
            cancel,
            width,
            rust_context=rust_context,
            terminal=local,
            mode=problem.terminal_lqr.terminal_value,
        )

    if batched and local is None:
        from control_lab.core.meshless import harmonic_batch_size

        from .harmonic_batch import BatchObjective

        width = harmonic_batch_size(problem)
        if width > 1:
            score.batch = BatchObjective(
                model, network, tape, cost, cost_tape, cancel, width, rust_context=rust_context
            )

    return score
