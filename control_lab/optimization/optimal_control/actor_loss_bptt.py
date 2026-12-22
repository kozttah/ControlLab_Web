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
        ctx = getattr(batch, "rust_context", None)
        point_d = ctx is not None and ctx.get("ellipsoid_refit_d") is True
        for start in range(0, len(origins), batch.width):
            if cancel is not None and cancel():
                raise CancelledError("Retropropagação temporal cancelada.")
            rows = origins[start : start + batch.width]
            try:
                if point_d:
                    ctx["point_d_active"] = True
                with np.errstate(over="raise", invalid="raise", divide="raise"):
                    term = _block(batch, actor, rows, horizon)

            except CancelledError:
                raise
            except (ValidationError, ArithmeticError, ValueError):
                if point_d:
                    key = "python_d_fallback_origins"
                    ctx["counters"][key] = ctx["counters"].get(key, 0) + len(rows)
                    ctx.pop("point_d_active", None)
                    from .meshless_model import MeshlessModel
                    from .reverse_objective import adjoint_problem_score
                    from .terminal_meshless import resolve_meshless_terminal

                    plain = resolve_meshless_terminal(
                        problem._source, controller=batch.terminal.reference
                    )
                    plain_model = MeshlessModel.from_problem(plain)
                    plain_objective = adjoint_problem_score(
                        plain,
                        plain_model,
                        critic,
                        cancel=cancel,
                        tapes=(batch.tape, batch.cost_tape),
                    )
                    kernels = getattr(actor, "kernels", None)
                    try:
                        if kernels is not None:
                            actor.kernels = None
                        term = pathwise_term(
                            plain,
                            plain_model,
                            actor,
                            critic,
                            plain_objective,
                            rows,
                            horizon,
                            cancel,
                        )
                    finally:
                        if kernels is not None:
                            actor.kernels = kernels
                else:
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
            finally:
                if point_d:
                    ctx.pop("point_d_active", None)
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
    ctx = getattr(batch, "rust_context", None)
    point_d = ctx is not None and ctx.get("point_d_active") is True
    counters = ctx["counters"] if point_d else {}
    before = dict(counters)
    report = batch.terminal.report if point_d else None
    terminal_before = report.get("rust_terminal_rows", 0) if report is not None else 0
    x, valid, path = batch.rollout(actor, origins, horizon)
    rollout_rows = counters.get("rust_domain_rk4_rows", 0) - before.get("rust_domain_rk4_rows", 0)
    value, lam = batch.tail(x)
    endpoint = x.copy() if point_d else None
    contributions = []
    while path:
        step = path.pop()
        ids, state, cmd, stage = step[:4]
        if point_d:
            saved_endpoint, hit, forward_signature = step[4:]
            live = valid[ids]
            ids, state, cmd, stage = ids[live], state[live], cmd[live], stage[live]
            if not len(ids):
                continue
            if endpoint[ids].tobytes() != saved_endpoint[live].tobytes():
                raise ValidationError("Identidade de trajetória D inconsistente.")
            adj = batch._score_rust(
                state, cmd, tail=(value[ids], lam[ids]), expected=(endpoint[ids], stage, hit[live])
            )
            if not adj.valid.all():
                raise ValidationError("Adjunto D inválido em trajetória admissível.")
            endpoint[ids] = state
        else:
            adj = batch.score(state, cmd, tail=(value[ids], lam[ids]))
        valid[ids] &= adj.valid
        if point_d:
            from .actor_network import checked_point_d_forward

            y, layers, signature = checked_point_d_forward(
                actor, model.normalize_state(state), counters
            )
            if (
                model.denormalize_action(y).tobytes() != cmd.tobytes()
                or signature.tobytes() != forward_signature[live].tobytes()
            ):
                raise ValidationError("Ativações repropagadas D divergem da trajetória.")
        else:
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
        contributions.append(
            (ids, state, delta, factor, signature) if point_d else (ids, state, delta, factor)
        )

    # A failed path contributes 1 and no derivative, even for its valid prefix.
    prefix = valid.astype(float) / len(origins)
    gradients = zeros(actor)
    for step in reversed(contributions):
        ids, state, delta, factor = step[:4]
        batch.check()
        if point_d:
            y, layers, signature = checked_point_d_forward(
                actor, model.normalize_state(state), counters
            )
            if signature.tobytes() != step[4].tobytes():
                raise ValidationError("Ativações do VJP de parâmetros D divergem da trajetória.")
        else:
            y, layers, _ = actor.forward(model.normalize_state(state))
        local = actor.parameter_gradients(y, layers, delta * prefix[ids, None])
        for summed, part in zip(gradients, local, strict=True):
            summed += part
        prefix[ids] *= factor
    batch.check()
    if point_d:
        if not np.isfinite(value[valid]).all() or any(not np.isfinite(g).all() for g in gradients):
            raise ValidationError("Perda D não finita.")
        for label, count in (
            ("rust_d_rollout_rows", rollout_rows),
            (
                "rust_d_retained_vjp_rows",
                counters.get("rust_saved_rk4_rows", 0) - before.get("rust_saved_rk4_rows", 0),
            ),
            (
                "rust_d_actor_input_vjp_rows",
                counters.get("rust_actor_mlp_input_vjp_rows", 0)
                - before.get("rust_actor_mlp_input_vjp_rows", 0),
            ),
            (
                "rust_d_actor_param_vjp_rows",
                counters.get("rust_actor_mlp_param_vjp_rows", 0)
                - before.get("rust_actor_mlp_param_vjp_rows", 0),
            ),
            (
                "rust_d_trajectory_adjoint_rows",
                counters.get("rust_actor_trajectory_rows", 0)
                - before.get("rust_actor_trajectory_rows", 0),
            ),
            (
                "rust_d_terminal_rows",
                report.get("rust_terminal_rows", 0) - terminal_before if report is not None else 0,
            ),
        ):
            if count > 0:
                counters[label] = counters.get(label, 0) + count
    return ActorTerm(float(np.where(valid, value, 1).mean()), gradients, int((~valid).sum()))
