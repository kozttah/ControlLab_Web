"""Depth-batched detached score estimator with the scalar stream semantics."""

import math

import numpy as np

from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

from .ellipsoid_gpi import EllipsoidGPI
from .gpi_batch import GPI_BATCH_ROWS, GPIBatch
from .harmonic_score import ScoreResult, harmonic_return, reinforce_rollout, score_configuration

_SCORE_TAPE_BYTES = 2 * 1024**2


class ScoreTransitions(GPIBatch):
    """Reuse box RK4 transport and scalar rejection/cost checks for stochastic holds."""

    _training_method = "harmonic_vi"

    def record(self, key, delta):
        namespace, _, stage = key.partition("_")
        super().record(f"{namespace}_score_{stage}", delta)


class EllipsoidScoreTransitions(EllipsoidGPI):
    """Point score holds use the accepted domain/ellipse adapter, not GPI training."""

    _training_method = "harmonic_vi"

    def accepted_hold(self):
        self.record("rust_admitted_rk4_rows", 1)

    def record(self, key, delta):
        namespace, _, stage = key.partition("_")
        super().record(f"{namespace}_score_{stage}", delta)


def reinforce_point_rollout(states, actor, model, transitions, critic, **kwargs):
    """One complete E term or its full same-stream scalar reference replay."""
    from .meshless_model import MeshlessModel
    from .terminal_meshless import resolve_meshless_terminal

    counters = transitions.counters
    report = transitions.terminal.report
    before = dict(counters)
    terminal_before = report.get("rust_terminal_rows", 0) if report is not None else 0
    kernels = actor.kernels
    completed = False
    try:
        kernels["point_e_active"] = True
        result = reinforce_rollout_batched(states, actor, model, transitions, critic, **kwargs)
        completed = True
    except CancelledError:
        raise
    except (ValidationError, ArithmeticError, ValueError):
        # No partial gradients escape: reconstruct the same RNG children for
        # the entire original minibatch, never restart the stream at a subset.
        plain = resolve_meshless_terminal(
            model.problem.source._source, controller=transitions.terminal.reference
        )
        reference = MeshlessModel.from_problem(plain)
        actor.kernels = None

        def mean_and_pullback(xi):
            y, saved, raw = actor.forward(reference.normalize_state(xi)[None])
            return raw[0], lambda v: actor.parameter_gradients(y, saved, v[None], raw=True)

        def step(xi, u):
            t = reference.transition(xi, u, cancel_check=kwargs.get("cancel_check"))
            return t.x_next, t.cost, t.status == "ok", t.terminal

        result = reinforce_rollout(
            states,
            mean_and_pullback,
            step,
            critic,
            lower=reference.action_lower,
            upper=reference.action_upper,
            **{
                **kwargs,
                "is_terminal": reference.contains_target,
                "terminal_value": plain.terminal_value,
            },
        )
        key = "python_e_fallback_origins"
        counters[key] = counters.get(key, 0) + len(states)
    finally:
        kernels.pop("point_e_active", None)
        actor.kernels = kernels
    check = kwargs.get("cancel_check")
    if check is not None and check():
        raise CancelledError("Perda E point cancelada.")
    if (
        not np.isfinite(result.surrogate)
        or not np.isfinite(result.returns).all()
        or any(not np.isfinite(g).all() for g in result.gradients)
    ):
        raise ValidationError("Perda ou gradiente E point não finito.")
    for key, count in (
        ("python_e_rng_rows", result.transition_calls),
        ("python_e_return_rows", len(result.returns)),
    ):
        if count:
            counters[key] = counters.get(key, 0) + count
    if completed:
        for key, count in (
            (
                "rust_e_score_rk4_rows",
                counters.get("rust_score_admitted_rk4_rows", 0)
                - before.get("rust_score_admitted_rk4_rows", 0),
            ),
            (
                "rust_e_actor_raw_vjp_rows",
                counters.get("rust_actor_mlp_raw_param_vjp_rows", 0)
                - before.get("rust_actor_mlp_raw_param_vjp_rows", 0),
            ),
            (
                "rust_e_terminal_rows",
                report.get("rust_terminal_rows", 0) - terminal_before if report is not None else 0,
            ),
        ):
            if count:
                counters[key] = counters.get(key, 0) + count
    return result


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
    point_e = isinstance(transitions, EllipsoidScoreTransitions)
    # 32B per sampled row/hold for the activation integrity witness, inside
    # the original 2MiB tape cap. Host hashing is not a speed claim.
    bytes_per_start = horizon * (8 * (x.shape[1] + len(lo) + 3) + (32 if point_e else 0))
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
            if point_e:
                from .actor_network import checked_point_forward

                _, _, mean, signature = checked_point_forward(
                    actor, model.normalize_state(physical), transitions.counters, term="E"
                )
            else:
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
            tape.append(
                (ids, physical, noise, logp, baselines, signature)
                if point_e
                else (ids, physical, noise, logp, baselines)
            )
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

        for entry in tape:
            ids, physical, noise, logp, baselines = entry[:5]
            check()
            advantage = local_return[ids] - baselines
            surrogate_by_start[start + ids] += advantage * logp
            cotangent = advantage[:, None] * noise / sigma
            if point_e:
                y, saved, _, signature = checked_point_forward(
                    actor, model.normalize_state(physical), transitions.counters, term="E"
                )
                if signature.tobytes() != entry[5].tobytes():
                    raise ValidationError("Ativações do VJP E divergem da amostragem.")
                counters = transitions.counters
                before = counters.get("rust_actor_mlp_raw_param_vjp_rows", 0)
                fallback = counters.get("python_actor_mlp_vjp_fallback_rows", 0)
            else:
                y, saved, _ = actor.forward(model.normalize_state(physical))
            local = actor.parameter_gradients(y, saved, cotangent, raw=True)
            if point_e and (
                counters.get("rust_actor_mlp_raw_param_vjp_rows", 0) - before != len(ids)
                or counters.get("python_actor_mlp_vjp_fallback_rows", 0) != fallback
            ):
                raise ValidationError("VJP bruto E sem execução nativa.")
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
