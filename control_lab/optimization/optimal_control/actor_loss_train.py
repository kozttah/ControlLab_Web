"""Harmonic VI followed by optional frozen-critic actor training stages."""

from time import perf_counter

import numpy as np

from control_lab.diagnostics import CancelledError, ValidationError

from .actor_loss_bptt import pathwise_term
from .actor_loss_terms import ActorTerm, combine, one_step_terms, visited_states
from .harmonic_score import reinforce_rollout
from .harmonic_vi import (
    frozen_critic,
    train_vi_batch_steps,
    train_vi_critic,
    vi_batch_steps,
    vi_targets,
)
from .meshless_greedy import greedy_action
from .meshless_model import MeshlessModel
from .reverse_objective import adjoint_problem_score
from .terminal_meshless import resolve_meshless_terminal


def _build_training_rust_contexts(problem, engine: str, rust_kernels=None):
    """Build per-stage Rust contexts (critic_vi and actor_refine) when accelerated mode is active."""
    from control_lab.core.optimal_rust_contract import (
        compile_expression_graph,
        validate_engine_selection,
    )

    requested = validate_engine_selection(engine, default="python")
    vi_counters: dict[str, int] = {}
    actor_counters: dict[str, int] = {}
    if requested == "python":
        return requested, None, None, vi_counters, actor_counters, None
    ellipsoid = (
        requested == "rust_wasm"
        and getattr(problem, "terminal_controller", None) is not None
        and rust_kernels is not None
        and callable(rust_kernels.get("domain_vi_fn"))
        and hasattr(problem.terminal_controller, "boundary_many")
        and rust_kernels.get("retained_rk4") is True
    )
    if getattr(problem, "terminal_controller", None) is not None and not ellipsoid:
        return (
            requested,
            None,
            None,
            vi_counters,
            actor_counters,
            "terminal_lqr_uses_python_reference",
        )

    retains = False
    compose_fn = None
    greedy_fn = None
    gn_fn = None
    network_forward = None
    network_vjp = None
    trajectory_adjoint = None
    if rust_kernels is not None:
        retains = bool(rust_kernels.get("retained_rk4"))
        compose_fn = rust_kernels.get("compose_fn")
        greedy_fn = rust_kernels.get("greedy_fn")
        gn_fn = rust_kernels.get("gn_fn")
        network_forward = rust_kernels.get("network_forward")
        network_vjp = rust_kernels.get("network_vjp")
        trajectory_adjoint = rust_kernels.get("trajectory_adjoint")
        if ellipsoid:
            from .ellipsoid_vi import checked_domain_hold

            vi_fn = checked_domain_hold(rust_kernels["domain_vi_fn"], vi_counters)
        else:
            vi_fn = rust_kernels["vi_fn"]
        vjp_fn = rust_kernels["vjp_fn"]
    else:
        from .rust_bridge import (
            compose_vi_adjoint_native,
            eval_actor_rk4_vjp_batch_native,
            eval_vi_rk4_batch_native,
            native_lib_available,
            greedy_gn_native,
            greedy_search_native,
            load_native_lib,
        )

        if not native_lib_available():
            return requested, None, None, vi_counters, actor_counters, "rust_native_unavailable"
        vi_fn = eval_vi_rk4_batch_native
        vjp_fn = eval_actor_rk4_vjp_batch_native
        lib = load_native_lib()
        if hasattr(lib, "cl_actor_mlp_forward_batch") and hasattr(lib, "cl_actor_mlp_vjp_batch"):
            from .actor_network import (
                actor_forward_native,
                actor_vjp_native,
                trajectory_adjoint_native,
            )

            network_forward, network_vjp = actor_forward_native, actor_vjp_native
            if hasattr(lib, "cl_actor_trajectory_adjoint_batch"):
                trajectory_adjoint = trajectory_adjoint_native
        if hasattr(lib, "cl_vi_gn_propose_batch"):
            gn_fn = greedy_gn_native
        if hasattr(lib, "cl_vi_greedy_search_batch"):
            greedy_fn = greedy_search_native
        if hasattr(lib, "cl_vi_compose_adjoint_batch"):
            compose_fn = compose_vi_adjoint_native
        retains = hasattr(lib, "cl_vi_rk4_retain_batch") and hasattr(
            lib, "cl_vi_rk4_retained_vjp_batch"
        )

    symbols = [v.name for v in (*problem.states, *problem.actions)]
    dyn_ir = compile_expression_graph(problem.dynamics, symbols)
    cost = problem.cost
    is_quad = hasattr(cost, "state_reference")
    cost_ir = (
        compile_expression_graph([cost], symbols) if (cost is not None and not is_quad) else None
    )
    base = {
        "dyn_ir": dyn_ir,
        "cost_ir": cost_ir,
        "is_quadratic_cost": is_quad,
        "vi_fn": vi_fn,
        "ellipsoid": ellipsoid,
        "vjp_fn": vjp_fn,
        "retained_rk4": retains,
        "compose_fn": compose_fn,
        "greedy_fn": None if ellipsoid else greedy_fn,
        "gn_fn": None if ellipsoid else gn_fn,
    }
    refit_e = ellipsoid and rust_kernels.get("ellipsoid_refit_e") is True
    refit_d = ellipsoid and (
        rust_kernels.get("ellipsoid_refit_d") is True
        or (refit_e and "d" in _ellipsoid_active_losses(problem.actor_loss))
    )
    refit_c = ellipsoid and (
        rust_kernels.get("ellipsoid_refit_c") is True
        or (refit_d and "c" in _ellipsoid_active_losses(problem.actor_loss))
    )
    refit = ellipsoid and (
        rust_kernels.get("ellipsoid_refit_rb") is True or refit_c or refit_d or refit_e
    )
    if refit and not all(callable(k) for k in (network_forward, network_vjp)):
        raise ValidationError("Refit LQR Rust requer forward/VJP do ator.")
    return (
        requested,
        {**base, "counters": vi_counters},
        None
        if ellipsoid and not refit
        else {
            **base,
            **(
                {"vi_fn": checked_domain_hold(rust_kernels["domain_vi_fn"], actor_counters)}
                if refit
                else {}
            ),
            "counters": actor_counters,
            "ellipsoid_refit_c": refit_c,
            "ellipsoid_refit_d": refit_d,
            "ellipsoid_refit_e": refit_e,
            "network_forward": network_forward,
            "network_vjp": network_vjp,
            "trajectory_adjoint": trajectory_adjoint,
        },
        vi_counters,
        actor_counters,
        None,
    )


def _summarize_training_engine(
    requested: str,
    vi_counters: dict[str, int],
    actor_counters: dict[str, int],
    fallback_reason: str | None,
    *,
    critic_only: bool,
    ellipsoid_refit: bool = False,
) -> dict[str, object]:
    total_rust = sum(
        value
        for counters in (vi_counters, actor_counters)
        for key, value in counters.items()
        if key.startswith(("rust_", "wasm_"))
    )
    effective = "hybrid" if total_rust > 0 else "python"
    teacher_stage = "teacher_refit" if ellipsoid_refit else "critic_vi"
    stages: dict[str, dict[str, int]] = {teacher_stage: dict(vi_counters)}
    if not critic_only:
        stages["actor_refine"] = dict(actor_counters)
    return {
        "engine_requested": requested,
        "engine_effective": effective,
        "executed_in_rust": total_rust > 0,
        "fallback_reason": fallback_reason,
        "stages": stages,
        "python_retained_operations": [
            "mlp_forward_backward",
            "adam_update",
            "sampling",
            *(
                []
                if vi_counters.get("rust_gn_proposal_calls")
                and not vi_counters.get("python_scalar_gn_rows")
                else ["gauss_newton_proposal"]
            ),
            *(
                ["reinforce_sampling_return_and_weights"]
                if actor_counters.get("rust_score_rk4_rows")
                else ["reinforce_rollout"]
            ),
            "diagnostic_battery",
        ],
    }


def _ellipsoid_active_losses(settings):
    """Positive-weight terms in stages which actually run."""
    active = set()
    for stage in (settings.pretrain, settings.refinement):
        if stage.epochs:
            for name in ("r", "b", "c", "d", "e"):
                weights = stage.weights
                if (
                    float(
                        weights.get(name, 0)
                        if isinstance(weights, dict)
                        else getattr(weights, name)
                    )
                    > 0
                ):
                    active.add(name)
    return active


def _ellipsoid_rb_settings(settings):
    active = _ellipsoid_active_losses(settings)
    return bool(active) and active <= {"r", "b"}


def _ellipsoid_c_settings(settings):
    return _ellipsoid_active_losses(settings) in ({"c"}, {"r", "b", "c"})


def _ellipsoid_d_settings(settings):
    return _ellipsoid_active_losses(settings) in ({"d"}, {"r", "b", "c", "d"})


def _ellipsoid_e_settings(settings):
    return _ellipsoid_active_losses(settings) in ({"e"}, {"r", "b", "c", "d", "e"})


def _train_harmonic_vi_steps(
    problem,
    *,
    critic_weights=None,
    critic_only=False,
    progress=None,
    cancelled=None,
    engine="python",
    rust_kernels=None,
    sim_kernels=None,
    _continuation=False,
    _mixed_precision=None,
):
    """Train the two networks in separate stages, with no actor input to VI."""
    from .meshless_gpi import (
        Network,
        _actor,
        _hidden_layers,
        _network_from_weights,
        diagnose_meshless_policy,
        estimate_meshless_gpi_resources,
    )

    if _continuation and (
        not critic_only
        or critic_weights is not None
        or engine != "python"
        or rust_kernels is not None
        or sim_kernels is not None
        or problem.use_gauss_newton
        or problem.cost is not None
        or getattr(problem, "terminal_lqr", None) is not None
        or getattr(problem, "terminal_controller", None) is not None
    ):
        raise ValidationError(
            "Continuação privada exige crítico VI Python, caixa e custo unitário sem GN."
        )
    check = cancelled or (lambda: False)
    terminal_report = {}
    actor_terminal_report = {}
    unresolved = problem
    joint = rust_kernels is not None and "ellipsoid_joint_vi" in rust_kernels
    if joint:
        if (
            rust_kernels["ellipsoid_joint_vi"] is not True
            or critic_only
            or critic_weights is not None
            or engine != "rust_wasm"
            or getattr(problem, "terminal_lqr", None) is None
            or getattr(problem, "terminal_controller", None) is not None
            or rust_kernels.get("retained_rk4") is not True
            or not all(
                callable(rust_kernels.get(name))
                for name in (
                    "terminal_fn",
                    "domain_vi_fn",
                    "vjp_fn",
                    "network_forward",
                    "network_vjp",
                )
            )
        ):
            raise ValidationError("VI conjunta LQR Rust requer capacidade interna completa.")
        # Use exactly the same previously qualified term capabilities as the
        # external frozen refit, but retain the original joint VI critic loop.
        active = _ellipsoid_active_losses(problem.actor_loss)
        if not (
            _ellipsoid_rb_settings(problem.actor_loss)
            or _ellipsoid_c_settings(problem.actor_loss)
            or _ellipsoid_d_settings(problem.actor_loss)
            or _ellipsoid_e_settings(problem.actor_loss)
        ):
            raise ValidationError("Perdas não qualificadas para VI conjunta LQR Rust.")
        rust_kernels = {
            **rust_kernels,
            "ellipsoid_refit_rb": active <= {"r", "b"},
            "ellipsoid_refit_c": "c" in active,
            "ellipsoid_refit_d": "d" in active,
            "ellipsoid_refit_e": "e" in active,
        }
    refit = (
        not critic_only
        and critic_weights is not None
        and engine == "rust_wasm"
        and getattr(problem, "terminal_lqr", None) is not None
        and rust_kernels is not None
        and (
            rust_kernels.get("ellipsoid_refit_rb") is True
            or rust_kernels.get("ellipsoid_refit_c") is True
            or rust_kernels.get("ellipsoid_refit_d") is True
            or rust_kernels.get("ellipsoid_refit_e") is True
        )
    )
    composed = refit or joint
    refit_e = composed and rust_kernels.get("ellipsoid_refit_e") is True
    refit_d = composed and (
        rust_kernels.get("ellipsoid_refit_d") is True
        or (refit_e and "d" in _ellipsoid_active_losses(problem.actor_loss))
    )
    refit_c = composed and (
        rust_kernels.get("ellipsoid_refit_c") is True
        or (refit_d and "c" in _ellipsoid_active_losses(problem.actor_loss))
    )
    if refit_e and not _ellipsoid_e_settings(problem.actor_loss):
        raise ValidationError("Refit LQR Rust E aceita perdas E ou R+B+C+D+E.")
    if refit_d and not refit_e and not _ellipsoid_d_settings(problem.actor_loss):
        raise ValidationError("Refit LQR Rust D aceita perdas D ou R+B+C+D.")
    if refit_c and not refit_d and not _ellipsoid_c_settings(problem.actor_loss):
        raise ValidationError("Refit LQR Rust C aceita perdas C ou R+B+C.")
    if (
        composed
        and not refit_c
        and not refit_d
        and not refit_e
        and not _ellipsoid_rb_settings(problem.actor_loss)
    ):
        raise ValidationError("Refit LQR Rust desta etapa aceita apenas perdas ativas R e B.")
    terminal_kernel = (
        rust_kernels.get("terminal_fn")
        if (critic_only or composed)
        and engine == "rust_wasm"
        and rust_kernels is not None
        and callable(rust_kernels.get("domain_vi_fn"))
        else None
    )
    problem = resolve_meshless_terminal(
        problem,
        cancelled=check,
        terminal_kernel=terminal_kernel,
        rust_report=terminal_report,
    )
    if composed and (
        not callable(terminal_kernel)
        or not callable(rust_kernels.get("vjp_fn"))
        or rust_kernels.get("retained_rk4") is not True
    ):
        raise ValidationError("Refit LQR Rust requer terminal e RK4 retido disponíveis.")
    if (
        not critic_only
        and not composed
        and getattr(problem, "terminal_controller", None) is not None
    ):
        rust_kernels = None  # Legacy unqualified point joint route.
    if not composed and rust_kernels is not None:
        rust_kernels = {
            **rust_kernels,
            "ellipsoid_refit_rb": False,
            "ellipsoid_refit_c": False,
            "ellipsoid_refit_d": False,
            "ellipsoid_refit_e": False,
        }

    requested_engine, vi_rust_ctx, actor_rust_ctx, vi_counters, actor_counters, engine_fallback = (
        _build_training_rust_contexts(problem, engine, rust_kernels=rust_kernels)
    )
    if composed and (actor_rust_ctx is None or not actor_rust_ctx.get("ellipsoid")):
        raise ValidationError("Refit LQR Rust requer composição elipsoidal real.")
    start = perf_counter()
    spec = problem.training
    settings = problem.actor_loss
    model = MeshlessModel.from_problem(problem)
    points = model.sample_splits(spec.points, spec.validation_points, 1, spec.seed)
    x, val = points["train"], points["validation"]
    critic_rng, actor_rng = [
        np.random.default_rng(s) for s in np.random.SeedSequence(spec.seed).spawn(2)
    ]
    n, m = len(problem.states), len(problem.actions)
    critic = Network(n, 1, critic_rng, hidden_layers=_hidden_layers(problem, "critic"))
    actor = None
    if not critic_only:
        actor_hidden = _hidden_layers(problem, "actor")
        if (
            actor_rust_ctx is not None
            and actor_rust_ctx["network_forward"] is not None
            and actor_rust_ctx["network_vjp"] is not None
        ):
            from .actor_network import AcceleratedActor

            actor = AcceleratedActor(n, m, actor_rng, actor_hidden, actor_rust_ctx, check)
        else:
            actor = Network(n, m, actor_rng, True, hidden_layers=actor_hidden)
    nominal = np.asarray(problem.nominal_action)
    if problem.nominal_action is None:
        nominal = (model.action_lower + model.action_upper) / 2

    def snapshot(parameters):
        return _network_from_weights(
            problem, model, "critic", {"weights": parameters[::2], "biases": parameters[1::2]}
        )

    def objective(parameters):
        score = adjoint_problem_score(
            problem,
            model,
            snapshot(parameters),
            cancel=check,
            batched=True,
            rust_context=vi_rust_ctx,
        )
        if _mixed_precision is not None and _mixed_precision._descent_replay_scratch_bytes:
            from weakref import ref

            # Only this trusted local objective factory authorizes a replay.
            # A weak reference does not extend the frozen teacher lifetime.
            _mixed_precision._descent_replay_oracle = ref(score)
        return score

    evaluations = 0

    def teach_steps(states, parameters):
        nonlocal evaluations
        gn = None
        if problem.use_gauss_newton:
            frozen = snapshot(parameters)

            def gn(state, incumbent):
                def step(u):
                    tr = model.transition(state, u, cancel_check=check)
                    return (tr.x_next, tr.cost) if tr.status == "ok" else None

                def value(xi):
                    if model.contains_target(xi):
                        return (
                            problem.terminal_value(xi)
                            if hasattr(problem, "terminal_controller")
                            else 0.0
                        )
                    return frozen.input_gradient(model.normalize_state(xi))[0]

                result = greedy_action(
                    model.action_lower,
                    model.action_upper,
                    incumbent,
                    (),
                    step,
                    value,
                    use_gauss_newton=True,
                )
                physical = incumbent if result.action is None else result.action
                return model.normalize_action(physical)

            from .harmonic_gn import propose

            if vi_rust_ctx is None or not vi_rust_ctx.get("ellipsoid"):
                gn.propose_batch = propose

        teacher = vi_batch_steps if _continuation else vi_targets
        result = teacher(
            states,
            model.action_lower,
            model.action_upper,
            nominal,
            parameters,
            objective,
            evaluation_budget=len(states) * (5 + 2 * m),
            gauss_newton=gn,
            cancel_check=check,
            **({"_mixed_precision": _mixed_precision} if _mixed_precision is not None else {}),
        )
        if _continuation:
            result = yield from result
        evaluations += result.evaluations
        return result

    def teach(states, parameters):
        from .webgpu_batch_continuation import drive_steps

        return drive_steps(teach_steps(states, parameters))

    critic_epoch = 0

    def regress(states, targets, parameters):
        nonlocal critic_epoch
        if len(states) <= sum(a.size for a in parameters):
            raise ValidationError("Cobertura efetiva insuficiente para o crítico VI.")
        critic.params = [a.copy() for a in parameters]
        if not critic.epoch(
            model.normalize_state(states), targets[:, None], spec.batch_size, critic_rng, check
        ):
            raise CancelledError("Regressão do crítico VI cancelada.")
        critic_epoch += 1
        if progress:
            progress({"phase": "vi", "completed": critic_epoch, "total": spec.updates})
        return critic.params

    history = []
    vi_history = []
    finished = None
    probes = None
    try:
        if critic_weights is None:
            trainer = train_vi_batch_steps if _continuation else train_vi_critic
            trained = trainer(
                x,
                val,
                critic.params,
                teach_steps if _continuation else teach,
                regress,
                epochs=spec.updates,
                tolerance=getattr(spec, "vi_tolerance", 0.0),
                cancel_check=check,
            )
            if _continuation:
                trained = yield from trained
            parameters, vi_history, greedy = trained
            critic = snapshot(parameters)
        else:
            critic = _network_from_weights(problem, model, "critic", critic_weights)
            parameters, digest = frozen_critic(critic.params)
            greedy = teach(x, parameters)
            vi_history = [{"stop_reason": "reused_critic", "critic_hash": digest}]
        critic_weights = critic.export()
        if critic_only:
            terminal_evidence = {}
            if vi_rust_ctx is not None and vi_rust_ctx.get("ellipsoid"):
                from .terminal_lqr import terminal_lqr_evidence

                vi_counters.update(terminal_report)
                terminal_evidence["target_lqr"] = terminal_lqr_evidence(problem.terminal_controller)
            return {
                **terminal_evidence,
                "critic": critic_weights,
                "vi_history": vi_history,
                "training_seconds": perf_counter() - start,
                "validation": {"vi_evaluations": evaluations},
                "engine_report": _summarize_training_engine(
                    requested_engine,
                    vi_counters,
                    actor_counters,
                    engine_fallback,
                    critic_only=True,
                ),
            }
        assert actor is not None
        if greedy.admissible.sum() <= sum(w.size for w in actor.params):
            raise ValidationError("Cobertura efetiva insuficiente para supervisionar ator VI.")
        X = x[greedy.admissible]
        U = model.normalize_action(greedy.actions[greedy.admissible])
        Q = greedy.scores[greedy.admissible]
        if composed:
            problem.terminal_controller.report = actor_terminal_report
        frozen_objective = adjoint_problem_score(
            problem, model, critic, cancel=check, batched=True, rust_context=actor_rust_ctx
        )

        score_transitions = None
        # Capability is internal: no existing Worker request turns this on.
        use_batched_score = (
            actor_rust_ctx is not None
            and rust_kernels is not None
            and (rust_kernels.get("score_rollout_batches") is True or refit_e)
        )

        def value(xi):
            return critic.input_gradient(model.normalize_state(xi))[0]

        def terminal_value(xi):
            return problem.terminal_value(xi) if hasattr(problem, "terminal_controller") else 0.0

        def mean_and_pullback(xi):
            y, activations, raw = actor.forward(model.normalize_state(xi)[None, :])
            return raw[0], lambda v: actor.parameter_gradients(y, activations, v[None, :], raw=True)

        def transition(xi, u):
            t = model.transition(xi, u, cancel_check=check)
            return t.x_next, t.cost, t.status == "ok", t.terminal

        for stage_index, phase in enumerate(("pretrain", "refinement")):
            stage = getattr(settings, phase)

            def get_weight(key, stage=stage):
                value = stage.weights
                return float(value.get(key, 0) if isinstance(value, dict) else getattr(value, key))

            weights = {
                key: get_weight(key.lower())
                for key in ("R", "B", "C", "D", "E")
                if get_weight(key.lower()) > 0
            }
            for epoch in range(stage.epochs):
                order = actor_rng.permutation(len(X))
                sums = {}
                e_returns = []
                for batch, begin in enumerate(range(0, len(X), spec.batch_size)):
                    if check():
                        raise CancelledError("Ajuste do ator VI cancelado.")
                    idx = order[begin : begin + spec.batch_size]
                    states = X[idx]
                    active = set(weights)
                    terms = one_step_terms(
                        actor, model, frozen_objective, states, U[idx], Q[idx], active & {"R", "B"}
                    )
                    if "C" in active:
                        c_start = dict(actor_counters) if refit_c else {}
                        c_terminal_start = dict(actor_terminal_report) if refit_c else {}
                        visited = visited_states(
                            problem,
                            model,
                            actor,
                            states,
                            settings.horizon,
                            check,
                            batch=getattr(frozen_objective, "batch", None),
                        )
                        c_sample_end = dict(actor_counters) if refit_c else {}
                        c_sample_terminal_end = dict(actor_terminal_report) if refit_c else {}
                        c_term = one_step_terms(
                            actor, model, frozen_objective, visited, None, None, {"C"}
                        )["C"]
                        terms["C"] = c_term
                        if refit_c:
                            if check():
                                raise CancelledError("Refit C LQR cancelado.")
                            if not np.isfinite(c_term.value) or any(
                                not np.isfinite(g).all() for g in c_term.gradients
                            ):
                                raise ValidationError("Perda C ou gradiente não finito.")
                            # Credit only completed C work; teacher, R and B have
                            # already run outside these counter snapshots.
                            for label, source, before, after in (
                                (
                                    "rust_c_visited_domain_rk4_rows",
                                    "c_visited_completed_rk4_rows",
                                    c_start,
                                    c_sample_end,
                                ),
                                (
                                    "rust_c_objective_saved_rk4_rows",
                                    "rust_saved_rk4_rows",
                                    c_sample_end,
                                    actor_counters,
                                ),
                                (
                                    "rust_c_actor_mlp_vjp_rows",
                                    "rust_actor_mlp_vjp_rows",
                                    c_sample_end,
                                    actor_counters,
                                ),
                                (
                                    "rust_c_terminal_rows",
                                    "rust_terminal_rows",
                                    c_terminal_start,
                                    actor_terminal_report,
                                ),
                                (
                                    "rust_c_objective_terminal_rows",
                                    "rust_terminal_rows",
                                    c_sample_terminal_end,
                                    actor_terminal_report,
                                ),
                            ):
                                count = after.get(source, 0) - before.get(source, 0)
                                if count > 0:
                                    actor_counters[label] = actor_counters.get(label, 0) + count
                    if "D" in active:
                        terms["D"] = pathwise_term(
                            problem,
                            model,
                            actor,
                            critic,
                            frozen_objective,
                            states,
                            settings.horizon,
                            check,
                        )
                    if "E" in active:
                        if use_batched_score and score_transitions is None:
                            from .harmonic_score_batch import (
                                EllipsoidScoreTransitions,
                                ScoreTransitions,
                            )

                            if not all(
                                callable(actor_rust_ctx.get(name))
                                for name in ("network_forward", "network_vjp")
                            ):
                                raise ValidationError("Perda E em lote requer forward/VJP do ator.")
                            if refit_e:
                                score_transitions = EllipsoidScoreTransitions(
                                    problem, model, rust_kernels, check, counters=actor_counters
                                )
                            else:
                                score_transitions = ScoreTransitions(
                                    problem, model, actor_rust_ctx, check
                                )
                                score_transitions.counters = actor_counters
                        stochastic = dict(
                            horizon=settings.horizon,
                            sigma=settings.sigma,
                            seed=spec.seed,
                            stream=(stage_index, epoch, batch),
                            evaluation_budget=len(states) * settings.horizon,
                            is_terminal=model.contains_target,
                            terminal_value=terminal_value,
                            cancel_check=check,
                        )
                        if score_transitions is None:
                            e = reinforce_rollout(
                                states,
                                mean_and_pullback,
                                transition,
                                value,
                                lower=model.action_lower,
                                upper=model.action_upper,
                                **stochastic,
                            )
                        elif refit_e:
                            from .harmonic_score_batch import reinforce_point_rollout

                            e = reinforce_point_rollout(
                                states, actor, model, score_transitions, value, **stochastic
                            )
                        else:
                            from .harmonic_score_batch import reinforce_rollout_batched

                            e = reinforce_rollout_batched(
                                states,
                                actor,
                                model,
                                score_transitions,
                                value,
                                **stochastic,
                            )
                        terms["E"] = ActorTerm(e.surrogate, list(e.gradients), e.violations)
                        e_returns.extend(e.returns.tolist())
                    grads, stats = combine(terms, weights, actor)
                    if any(not np.isfinite(g).all() for g in grads):
                        raise ValidationError("Gradiente não finito no ajuste do ator VI.")
                    if composed and check():
                        raise CancelledError("Refit LQR cancelado antes de Adam.")
                    if np.any([np.any(g) for g in grads]):
                        if score_transitions is not None and "E" in active and check():
                            raise CancelledError("Ajuste do ator VI cancelado antes de Adam.")
                        actor.apply_gradients(grads)
                    for key, report in stats.items():
                        dst = sums.setdefault(key, dict.fromkeys(report, 0.0))
                        for stat, v in report.items():
                            dst[stat] += v if stat == "invalid" else v * len(idx) / len(X)
                row = {
                    "phase": phase,
                    "iteration": epoch + 1,
                    "terms": sums,
                    "critic_hash": greedy.critic_hash,
                    "e_return_mean": float(np.mean(e_returns)) if e_returns else None,
                }
                history.append(row)
                if progress:
                    progress(dict(row, completed=epoch + 1, total=stage.epochs))
        if composed:
            problem.terminal_controller.report = terminal_report
        probe_teacher = teach(val, parameters)
        probes = {
            "points": len(val),
            "admissible": int(probe_teacher.admissible.sum()),
            "critic_hash": greedy.critic_hash,
            "vi_evaluations": evaluations,
        }
        if hasattr(actor, "kernels"):
            actor.kernels = None  # actor inference in diagnostics remains the Python reference
        diagnostic_problem = (
            resolve_meshless_terminal(unresolved, controller=problem.terminal_controller.reference)
            if composed
            else problem
        )
        finished = diagnose_meshless_policy(
            diagnostic_problem,
            _actor(model, actor),
            critic_weights,
            progress=progress,
            cancelled=check,
            sim_kernels=None if composed else sim_kernels,
        )
    except CancelledError:
        if critic_only:
            raise
        finished = {
            "status": "incomplete",
            "rows": [],
            "runs": [],
            "requested": len(problem.test_battery.initial_states),
            "executed": 0,
        }
    refit_evidence = {}
    if composed:
        from .terminal_lqr import terminal_lqr_evidence

        vi_counters.update(terminal_report)
        actor_counters.update(actor_terminal_report)
        refit_evidence["target_lqr"] = terminal_lqr_evidence(problem.terminal_controller)
    return {
        **refit_evidence,
        "status": "cancelled" if finished["status"] == "incomplete" else "completed",
        "training_method": "harmonic_vi",
        "use_gauss_newton": problem.use_gauss_newton,
        "seed": spec.seed,
        "history": history,
        "vi_history": vi_history,
        "actor": actor.export(),
        "critic": critic.export(),
        "diagnostic": finished,
        "battery": finished,
        "training_seconds": perf_counter() - start,
        "model_revision": problem.model_revision,
        "validation": probes,
        "resources": estimate_meshless_gpi_resources(problem),
        "engine_report": _summarize_training_engine(
            requested_engine,
            vi_counters,
            actor_counters,
            engine_fallback,
            critic_only=False,
            ellipsoid_refit=refit,
        ),
    }


def train_harmonic_vi(
    problem,
    *,
    critic_weights=None,
    critic_only=False,
    progress=None,
    cancelled=None,
    engine="python",
    rust_kernels=None,
    sim_kernels=None,
):
    """Original synchronous production training."""
    from .webgpu_batch_continuation import drive_steps

    return drive_steps(
        _train_harmonic_vi_steps(
            problem,
            critic_weights=critic_weights,
            critic_only=critic_only,
            progress=progress,
            cancelled=cancelled,
            engine=engine,
            rust_kernels=rust_kernels,
            sim_kernels=sim_kernels,
        )
    )


def harmonic_vi_batch_training(problem, *, progress=None, cancelled=None):
    """Private production critic training with exact host-reference barriers."""
    return _train_harmonic_vi_steps(
        problem, critic_only=True, progress=progress, cancelled=cancelled, _continuation=True
    )


def harmonic_vi_mp_training(
    problem,
    counts,
    *,
    progress=None,
    cancelled=None,
    initial_hold_cache_bytes=0,
    descent_replay_scratch_bytes=0,
):
    """Private experimental MP critic continuation; not an engine selector."""
    from .webgpu_mp_stage import MPCounts

    if not isinstance(counts, MPCounts):
        raise ValidationError("Contadores MP privados inválidos.")
    driver = _train_harmonic_vi_steps(
        problem,
        critic_only=True,
        progress=progress,
        cancelled=cancelled,
        _continuation=True,
        _mixed_precision=counts,
    )
    if type(initial_hold_cache_bytes) is not int or initial_hold_cache_bytes < 0:
        raise ValidationError("Cache MP privado inválido.")
    if type(descent_replay_scratch_bytes) is not int or descent_replay_scratch_bytes < 0:
        raise ValidationError("Limite privado de replay MP inválido.")
    # The cache and descent scratch may coexist across training. The former
    # already has an independent reservation; composition is explicitly F1's
    # later WP. MP17 permits only one experiment active at a time.
    if initial_hold_cache_bytes and descent_replay_scratch_bytes:
        descent_replay_scratch_bytes = 0
    if not initial_hold_cache_bytes and not descent_replay_scratch_bytes:
        return driver
    from .webgpu_initial_hold_cache import InitialHoldCache

    cache = None
    if initial_hold_cache_bytes:
        try:
            cache = InitialHoldCache(initial_hold_cache_bytes)
        except MemoryError:
            return driver

    def retained_driver():
        if counts._initial_hold_cache is not None or counts._descent_replay_scratch_bytes:
            raise ValidationError("Recursos privados MP já em uso.")
        if cache is not None and cache._closed:
            raise ValidationError("Cache MP privado já usado.")
        counts._initial_hold_cache = cache
        counts._descent_replay_scratch_bytes = descent_replay_scratch_bytes
        try:
            return (yield from driver)
        finally:
            counts._initial_hold_cache = None
            counts._descent_replay_scratch_bytes = 0
            counts._descent_replay_oracle = None
            if cache is not None:
                cache.close()

    return retained_driver()
