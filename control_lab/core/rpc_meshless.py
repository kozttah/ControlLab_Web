"""Serialization boundary for the opt-in meshless optimal-control workflow."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from threading import Lock
from typing import Any

from control_lab.diagnostics import (
    CancelledError,
    InternalError,
    ResourceLimitError,
    UnsupportedModelError,
    build_provenance,
)

from .meshless import (
    MeshlessProblem,
    harmonic_batch_size,
    harmonic_tape_bytes_per_row,
    parameter_count,
)
from .optimal_control import _invalid, _list, _number, _object
from .rpc_optimal_control import _value_view_args, _value_view_result
from .optimal_kernel_dispatch import (
    KernelRoute,
    bind_conventional_gn_batches,
    resolve_kernel_route,
)
from .rpc_support import _build_rpc_response

_LOCK = Lock()
PREPARE = "optimal_control.meshless_prepare"
TRAIN = "optimal_control.meshless_train"
DIAGNOSE = "optimal_control.meshless_diagnose"
VALUE_VIEW = "optimal_control.meshless_value_view"
ROLLOUT = "optimal_control.meshless_rollout"


def _batch_credit(rows: int, width: int) -> int:
    """Desktop VI admission heuristic, not a wall-time or memory estimate.

    Each vector block pays at least 16 scalar rows (or all its rows if
    smaller), and at least ceil(n/4). Charge short tails independently.
    """

    def credit(n: int) -> int:
        return max(0, n - max(16, (n + 3) // 4))

    full, tail = divmod(rows, width)
    return full * credit(width) + credit(tail)


def budget(
    problem: MeshlessProblem, *, refit: bool = False, critic_only: bool = False
) -> dict[str, Any]:
    """Reject oversized work before allocating model transitions or networks."""
    t, d, m = problem.training, len(problem.states), len(problem.actions)
    critic_parameters = parameter_count(d, 1, problem.critic_hidden_layers)
    actor_parameters = parameter_count(d, m, problem.actor_hidden_layers)
    hidden_activations = max(sum(problem.actor_hidden_layers), sum(problem.critic_hidden_layers))
    fixed_blocks = math.ceil((t.updates - t.warmup) / t.block_size)
    improvements = t.warmup + fixed_blocks
    # Include propagation for the reflected proposal itself, as well as scoring it.
    attempts_per_improvement = 4 + (2 * m + 12 if problem.use_gauss_newton else 0)
    training_transitions = t.points * (improvements * attempts_per_improvement + fixed_blocks)
    direct = problem.training_method == "direct_gpi"
    actor_epochs = 2 * t.updates if direct else improvements
    reverse_evaluations = t.points * actor_epochs if direct else 0
    auxiliary_bytes = 0
    if direct:
        # One transition cache per block; two actor sweeps per critic epoch.
        training_transitions = t.points * fixed_blocks + reverse_evaluations
        # For preorder DSL trees the tokenized source length bounds the number
        # of tape entries. Actor samples are differentiated serially inside a batch.
        tape_bound = sum(len(e.source) for e in problem.dynamics)
        tape_bound += len(getattr(problem.cost, "source", ""))
        auxiliary_bytes = (tape_bound + d + m + 1) * 8 * (32 * problem.substeps + 8)
    loss = problem.actor_loss
    vi = problem.training_method == "harmonic_vi" and loss is not None
    vi_transitions = 0
    actor_transitions = 0
    credit = 0
    if vi and loss is not None:
        teacher_attempts = 5 + 2 * m + (2 * m + 12 if problem.use_gauss_newton else 0)
        critic_epochs = 0 if refit else t.updates
        vi_transitions = (critic_epochs + 1) * (t.points + t.validation_points) * teacher_attempts
        actor_epochs = 0
        reverse_evaluations = vi_transitions
        horizon = 1
        width = harmonic_batch_size(problem)
        tape_rows = min(width, max(t.points, t.validation_points))
        rollout_bytes = 0
        actor_credit = 0
        if problem.profile == "desktop" and width > 1:
            # The RPC uses the native batched teacher, including native GN.
            # Forward and reverse each pay for separate training/validation blocks.
            teacher_credit = _batch_credit(t.points, width) + _batch_credit(
                t.validation_points, width
            )
            credit = 2 * (critic_epochs + 1) * teacher_attempts * teacher_credit
            batches, tail = divmod(t.points, t.batch_size)
            actor_credit = batches * _batch_credit(t.batch_size, width) + _batch_credit(tail, width)
        for stage in () if critic_only else (loss.pretrain, loss.refinement):
            if stage.epochs == 0:
                continue
            w = stage.weights
            h = loss.horizon
            actor_epochs += stage.epochs
            origins = stage.epochs * t.points
            forwards = int(w.b > 0) + 2 * h * int(w.c > 0) + 2 * h * int(w.d > 0) + h * int(w.e > 0)
            reverses = int(w.b > 0) + h * int(w.c > 0 or w.d > 0) + h * int(w.c > 0 and w.d > 0)
            actor_transitions += origins * forwards
            reverse_evaluations += origins * reverses
            # E still rolls out serially, with no block credit.
            credit += actor_credit * stage.epochs * (forwards + reverses - h * int(w.e > 0))
            if w.c > 0 or w.d > 0 or w.e > 0:
                horizon = h
            if width > 1:
                # C stacks visited states for a single actor pass. D retains
                # x, u, cost, factor, mask and du, recomputing the RK4 tape.
                visited = t.batch_size * h if w.c > 0 else 0
                tape_rows = max(tape_rows, min(width, visited))
                c_bytes = visited * (2 * d + 4 * m + 4 * hidden_activations + 4) * 8
                d_bytes = t.batch_size * h * (d + 2 * m + 3) * 8 if w.d > 0 else 0
                rollout_bytes = max(rollout_bytes, c_bytes + d_bytes)
        training_transitions = vi_transitions + actor_transitions
        auxiliary_bytes = (
            tape_rows * harmonic_tape_bytes_per_row(problem)
            + horizon * (d + m + 4 * hidden_activations + 24) * 8 * 8
            + rollout_bytes
        )
    verification = problem.test_battery
    steps_ratio = (verification.arrival_timeout + verification.post_contact_window) / problem.dt
    if not critic_only and (not math.isfinite(steps_ratio) or steps_ratio > 4096):
        raise ResourceLimitError(
            "Reduza os horizontes da bateria ou aumente o passo de comando.",
            parameters={"max_steps_per_start": 4096},
        )
    starts = 0 if critic_only else len(verification.initial_states)
    steps = (
        0
        if critic_only
        else (
            math.ceil(verification.arrival_timeout / problem.dt)
            + math.ceil(verification.post_contact_window / problem.dt)
        )
    )
    joint_actions = (
        verification.action_points**m
        if not critic_only and verification.action_selection == "enumeration"
        else 0
    )
    trace_points = starts * (steps + 1)
    # Include all candidate propagations and a separately verified selected command.
    candidate_evaluations = starts * steps * joint_actions
    verify_calls = (trace_points + candidate_evaluations) * verification.substeps * 4
    validation_transitions = t.validation_points * (
        t.updates + 1 + (0 if direct else attempts_per_improvement)
    )
    if vi:
        validation_transitions = 0  # Included in VI teacher bound.
    train_calls = (training_transitions + validation_transitions) * problem.substeps * 4
    reverse_work = reverse_evaluations * problem.substeps * 4
    # A conservative working estimate includes Python/JS serialization copies,
    # Adam buffers, layer activations, a fixed-actor cache, and all test traces.
    estimate = (
        (critic_parameters + actor_parameters) * 8 * 16
        + (t.points + t.validation_points) * (6 * d + 4 * m + 24) * 8 * 4
        + t.batch_size * (d + m + 4 * hidden_activations) * 8 * 8
        + trace_points * (d + m + 8) * 8 * 16
        + joint_actions * (d + m + 8) * 8 * 8
        + auxiliary_bytes
    )
    ceilings = {
        "mobile": (64 * 1024**2, 4_000_000, 12_000),
        "desktop": (256 * 1024**2, 32_000_000, 32_000),
    }
    max_bytes, max_calls, max_trace = ceilings[problem.profile]
    # Keep raw evaluation counts for reproducibility. Verification is always scalar.
    work_units = train_calls + verify_calls + reverse_work - credit * problem.substeps * 4
    if estimate > max_bytes or work_units > max_calls or trace_points > max_trace:
        raise ResourceLimitError(
            "O ensaio sem malha excede o orçamento. Reduza a arquitetura, pontos, atualizações ou a bateria.",
            parameters={
                "estimated_bytes": estimate,
                "max_bytes": max_bytes,
                "estimated_dynamics_evaluations": train_calls + verify_calls,
                "max_dynamics_evaluations": max_calls,
                **({"estimated_work_units": work_units} if vi else {}),
                "trace_points": trace_points,
                "estimated_reverse_stage_evaluations": reverse_work,
                "max_trace_points": max_trace,
            },
        )
    return {
        "profile": problem.profile,
        "train_points": t.points,
        "validation_points": t.validation_points,
        "test_starts": starts,
        "critic_parameters": critic_parameters,
        "actor_parameters": actor_parameters,
        "estimated_dynamics_evaluations": train_calls + verify_calls,
        "estimated_bytes": estimate,
        "trace_points": trace_points,
        "diagnostic_joint_actions": joint_actions,
        "estimated_diagnostic_candidate_evaluations": candidate_evaluations,
        "use_gauss_newton": problem.use_gauss_newton,
        **(
            {
                "training_method": "direct_gpi",
                "critic_epochs": t.updates,
                "actor_epochs": actor_epochs,
                "estimated_reverse_stage_evaluations": reverse_work,
                "estimated_reverse_tape_bytes": auxiliary_bytes,
            }
            if direct
            else {}
        ),
        **(
            {
                "training_method": "harmonic_vi",
                "estimated_work_units": work_units,
                "critic_epochs": 0 if refit else t.updates,
                "actor_epochs": actor_epochs,
                "estimated_reverse_stage_evaluations": reverse_work,
                "estimated_reverse_tape_bytes": auxiliary_bytes,
                "estimated_vi_teacher_transitions": vi_transitions,
                "estimated_actor_transitions": actor_transitions,
                "refit": refit,
            }
            if vi
            else {}
        ),
    }


def _response(
    req: dict[str, Any],
    problem: MeshlessProblem,
    result: dict[str, Any],
    warnings: list[str],
) -> dict[str, Any]:
    status = result.get("diagnostic", {}).get("status")
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="inconclusive" if status == "incomplete" else "warning" if warnings else "success",
        result=result,
        assumptions={
            "model_based": True,
            "approximation": True,
            "continuous_time": True,
            "stability_certified": False,
        },
        diagnostics={},
        provenance=build_provenance(req["operation"], model_revision=problem.model_revision),
        warnings=warnings,
        error=None,
        fallback_algorithm=req["operation"],
    )


def _prepare_terminal_evidence(
    problem: MeshlessProblem,
    cancel_check: Callable[[], bool] | None,
) -> dict[str, Any]:
    if problem.terminal_lqr is None:
        return {}
    from control_lab.optimization.optimal_control.terminal_lqr import (
        build_terminal_lqr,
        terminal_lqr_evidence,
    )

    return {
        "target_lqr": terminal_lqr_evidence(build_terminal_lqr(problem, cancelled=cancel_check))
    }


def _post_training(
    req: dict[str, Any],
    cancel_check: Callable[[], bool] | None,
) -> dict[str, Any]:
    """Inspect a trained snapshot without performing or budgeting another training."""
    from control_lab.io.meshless import validate_meshless_record
    from control_lab.optimization.optimal_control.terminal_meshless import resolve_meshless_terminal

    viewing = req["operation"] == VALUE_VIEW
    extras = {"axes", "mode", "fixed_state"} if viewing else {"initial_state", "horizon"}
    payload = _object(req["payload"], "payload", {"problem", "weights"} | extras)
    problem = MeshlessProblem.from_dict(payload.get("problem"))
    if not _LOCK.acquire(blocking=False):
        raise ResourceLimitError("Já há um ensaio sem malha em execução neste motor.")
    try:
        if cancel_check is not None and cancel_check():
            raise CancelledError("Inspeção sem malha cancelada.")
        snapshot = validate_meshless_record(
            {"problem": problem.to_dict(), "snapshot": payload.get("weights")}
        )["snapshot"]
        if snapshot is None:
            raise _invalid("weights", "Recalcule os pesos para a configuração atual.")
        if viewing:
            from control_lab.optimization.optimal_control.value_view import meshless_value_view

            axes, mode, fixed_state = _value_view_args(problem, payload)
            resolved = resolve_meshless_terminal(problem, cancelled=cancel_check)
            view = meshless_value_view(
                resolved, snapshot["critic"], axes, mode, fixed_state, cancelled=cancel_check
            )
            result = _value_view_result(view)
        else:
            from control_lab.optimization.optimal_control.meshless_gpi import (
                meshless_actor,
                rollout_meshless_policy,
            )

            initial = [
                _number(v, f"initial_state[{i}]")
                for i, v in enumerate(
                    _list(payload.get("initial_state"), "initial_state", len(problem.states))
                )
            ]
            if any(
                not var.lower <= v <= var.upper
                for var, v in zip(problem.states, initial, strict=True)
            ):
                raise _invalid("initial_state", "A condição inicial deve pertencer ao domínio.")
            point = problem.terminal_lqr
            if point is not None and any(
                initial[i] != point.point[i] for i in point.constant_indices
            ):
                raise _invalid("initial_state", "As referências devem coincidir com o equilíbrio.")
            spec = problem.test_battery
            horizon = None
            if "horizon" in payload:
                horizon = _number(payload["horizon"], "horizon")
                if horizon <= 0:
                    raise _invalid("horizon", "Informe um tempo de simulação positivo.")
                ratio = horizon / problem.dt
                if not math.isfinite(ratio) or ratio > 4096:
                    raise ResourceLimitError(
                        "A simulação excede o orçamento. Reduza o tempo de simulação.",
                        parameters={"max_steps_per_start": 4096},
                    )
                holds = max(1, math.ceil(ratio))
            else:
                holds = math.ceil(spec.arrival_timeout / problem.dt) + math.ceil(
                    spec.post_contact_window / problem.dt
                )
            candidates = (
                spec.action_points ** len(problem.actions)
                if spec.action_selection == "enumeration"
                else 0
            )
            work = (holds * (1 + candidates) + 1) * spec.substeps * 4
            max_work = 4_000_000 if problem.profile == "mobile" else 32_000_000
            if holds > 4096 or work > max_work:
                raise ResourceLimitError(
                    "A simulação excede o orçamento. Reduza o tempo de simulação.",
                    parameters={"max_steps_per_start": 4096, "max_dynamics_evaluations": max_work},
                )
            resolved = resolve_meshless_terminal(problem, cancelled=cancel_check)
            actor = (
                meshless_actor(resolved, snapshot["actor"])
                if spec.action_selection == "actor"
                else None
            )
            run = rollout_meshless_policy(
                resolved,
                actor,
                snapshot["critic"],
                initial,
                horizon=horizon,
                cancelled=cancel_check,
            )
            result = {"trajectory": run, "weights_hash": snapshot["weights_hash"]}
        return _response(req, problem, result, ["meshless_approximation"])
    except KeyboardInterrupt as exc:
        raise CancelledError("Inspeção sem malha interrompida.") from exc
    finally:
        _LOCK.release()


def handle(
    req: dict[str, Any],
    *,
    progress: Callable[[dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    rust_kernels: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    from .optimal_rust_contract import validate_engine_selection

    operation = req["operation"]
    if operation in (VALUE_VIEW, ROLLOUT):
        return _post_training(req, cancel_check)
    fields = {"problem", "profile", "engine"} | (
        {"weights"} if operation in (TRAIN, DIAGNOSE) else set()
    )
    if operation in (PREPARE, TRAIN):
        fields.add("phase")
    payload = _object(req["payload"], "payload", fields)
    explicit_engine = "engine" in payload and payload["engine"] is not None
    engine_requested = validate_engine_selection(payload.get("engine"), default="python")
    raw = payload.get("problem")
    if "profile" in payload:
        if not isinstance(raw, dict):
            raise _invalid("problem", "Informe a configuração do problema.")
        raw = {**raw, "profile": payload["profile"]}
    problem = MeshlessProblem.from_dict(raw)
    phase = payload.get("phase")
    if "phase" in payload and (
        phase not in ("critic", "actor") or problem.training_method != "harmonic_vi"
    ):
        raise _invalid("phase", "A separação de treino exige harmonic_vi.")
    critic_only = phase == "critic"
    if critic_only and "weights" in payload:
        raise _invalid("weights", "O treino do crítico não recebe pesos anteriores.")
    if phase == "actor" and operation == TRAIN and "weights" not in payload:
        raise _invalid("weights", "Treine o crítico antes do ator.")
    refit = (operation == TRAIN and "weights" in payload) or phase == "actor"
    if (
        operation == TRAIN
        and refit
        and (problem.training_method != "harmonic_vi" or payload.get("weights") is None)
    ):
        raise _invalid("weights", "O reajuste requer pesos de um crítico harmonic_vi compatível.")
    joint_vi = operation == TRAIN and phase is None and not refit
    refit_enum = operation == TRAIN and problem.test_battery.action_selection == "enumeration"
    actor_route = problem.test_battery.action_selection == "actor" or refit_enum
    active_losses = (
        tuple(
            stage.weights
            for stage in (problem.actor_loss.pretrain, problem.actor_loss.refinement)
            if stage.epochs > 0
        )
        if (refit or joint_vi) and problem.actor_loss is not None
        else ()
    )
    terms = {
        name
        for weights in active_losses
        for name in ("r", "b", "c", "d", "e")
        if getattr(weights, name) > 0
    }
    route = resolve_kernel_route(
        operation,
        engine_requested,
        training_method=problem.training_method,
        point_terminal=problem.terminal_lqr is not None,
        critic_only=critic_only,
        refit=refit,
        joint_vi=joint_vi,
        refit_enum=refit_enum,
        refit_rb=bool(active_losses) and all(not (w.c or w.d or w.e) for w in active_losses),
        refit_has_b=any(w.b > 0 for w in active_losses),
        refit_c=terms in ({"c"}, {"r", "b", "c"}) and actor_route,
        refit_d=terms in ({"d"}, {"r", "b", "c", "d"}) and actor_route,
        refit_d_has_c="c" in terms,
        refit_e=terms in ({"e"}, {"r", "b", "c", "d", "e"}) and actor_route,
        refit_e_combined=terms == {"r", "b", "c", "d", "e"},
        adapters=rust_kernels,
    )
    route = bind_conventional_gn_batches(
        route,
        training_method=problem.training_method,
        use_gauss_newton=problem.use_gauss_newton,
        phase=phase,
        point_terminal=problem.terminal_lqr is not None,
        adapters=rust_kernels,
    )
    result = {
        "problem": problem.to_dict(),
        "config_hash": problem.synthesis_hash,
        "budget": budget(problem, refit=refit, critic_only=critic_only),
    }
    if operation == PREPARE:
        result["engine_capabilities"] = route.capabilities()
        result.update(_prepare_terminal_evidence(problem, cancel_check))
        return _response(req, problem, result, [])
    if not _LOCK.acquire(blocking=False):
        raise ResourceLimitError("Já há um ensaio sem malha em execução neste motor.")
    try:
        solved = _run(
            operation,
            problem,
            payload.get("weights"),
            progress,
            cancel_check,
            critic_only=critic_only,
            task_id=req["request_id"],
            explicit_engine=explicit_engine,
            route=route,
        )
        result.update(solved)
    except KeyboardInterrupt as exc:
        raise CancelledError("Ensaio sem malha interrompido.") from exc
    finally:
        _LOCK.release()
    warnings = ["meshless_approximation"]
    if critic_only:
        return _response(req, problem, result, warnings)
    diagnostic_status = solved["diagnostic"]["status"]
    if diagnostic_status != "completed_without_issues":
        warnings.append(diagnostic_status)
    return _response(req, problem, result, warnings)


def _without_traces(run: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in run.items() if k not in {"times", "states", "actions"}}


def _completed_gpi_counts(trained: dict[str, Any]) -> dict[str, int]:
    """Each published row follows a successful critic fit and validation pass.

    Do not infer actor epochs from these rows: conventional and direct GPI
    use different actor schedules, and updates may stop before publication.
    """
    completed = sum(
        row.get("phase") in ("warmup", "training") for row in trained.get("history", [])
    )
    return {
        **trained.get("gpi_kernel_counts", {}),
        "python_critic_completed_fits": completed,
        "python_validation_completed_passes": completed,
    }


def _run(
    operation: str,
    problem: MeshlessProblem,
    weights: Any,
    progress: Callable[[dict[str, Any]], None] | None,
    cancel_check: Callable[[], bool] | None,
    *,
    critic_only: bool = False,
    task_id: str = "meshless",
    explicit_engine: bool = False,
    route: KernelRoute,
) -> dict[str, Any]:
    from control_lab.io.meshless import (
        build_critic_snapshot,
        validate_meshless_record,
        validate_refit_critic,
    )
    from control_lab.optimization.optimal_control.meshless_gpi import (
        diagnose_meshless_actor,
        meshless_actor,
        train_meshless_gpi,
    )

    from .optimal_rust_contract import (
        build_execution_provenance,
        build_stage_execution_provenance,
    )

    def publish(row: dict[str, Any]) -> None:
        if progress is not None:
            kind = (
                "meshless_diagnose"
                if operation == DIAGNOSE or row.get("phase") == "test"
                else "meshless_train"
            )
            progress({**row, "kind": kind})

    normalized = problem.to_dict()
    train_metadata: dict[str, Any] = {}
    if cancel_check is not None and cancel_check():
        raise CancelledError("Ensaio sem malha cancelado antes de começar.")
    engine_requested = route.requested
    wasm_available = route.available
    forced_rust = operation == TRAIN and route.requested == "rust_wasm"
    use_rust = route.adapter is not None or route.stage_adapters is not None
    fallback_reason = route.fallback_reason
    if route.force_unavailable or (forced_rust and not use_rust):
        raise UnsupportedModelError(
            "Rust/WASM forçado indisponível para este treino sem malha.",
            parameters={"engine": route.requested, "reason": fallback_reason},
        )
    training_engine = "rust_wasm" if route.adapter is not None else "python"
    sim = route.new_simulation()
    composed_refit = route.required_execution_stage == "critic_teacher"
    composed_joint = route.adapter is not None and route.adapter.get("ellipsoid_joint_vi") is True
    composed_direct = route.required_execution_stage == "critic_fixed"
    composed_gpi = route.required_execution_stage == "gpi" or composed_direct
    terminal_counts: dict[str, int] = {}

    def checked_stages(stages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if route.stage_adapter("terminal_kernel") is not None:
            stages.append(
                build_stage_execution_provenance(
                    stage="terminal_evaluation",
                    capability="terminal_evaluation",
                    task_id=task_id,
                    engine_requested=engine_requested,
                    wasm_available=wasm_available,
                    operation_counts={
                        **{k: v for k, v in terminal_counts.items() if k.startswith("rust_")},
                        "python_terminal_setup": 1,
                        "python_terminal_reference_rechecks": terminal_counts.get(
                            "terminal_reference_rechecks", 0
                        ),
                    },
                )
            )
        if use_rust and cancel_check is not None and cancel_check():
            raise CancelledError("Ensaio sem malha cancelado.")
        route.require_execution(stages)
        return stages

    def train_vi(*, frozen: Any = None) -> dict[str, Any]:
        # GPI's dispatch path does not pass backend callbacks to the harmonic trainer.
        from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi

        trained = train_harmonic_vi(
            resolved,
            critic_weights=frozen,
            critic_only=critic_only,
            progress=publish,
            cancelled=cancel_check,
            engine=training_engine,
            rust_kernels=route.adapter,
            **({"sim_kernels": sim} if sim is not None else {}),
        )
        if use_rust and (
            (cancel_check is not None and cancel_check()) or trained.get("status") == "cancelled"
        ):
            raise CancelledError("Ensaio sem malha cancelado.")
        return trained

    def training_stages(trained: dict[str, Any], *, refit: bool) -> list[dict[str, Any]]:
        r = trained.get("engine_report", {})
        observed = r.get("stages", {})
        definitions = []
        if "vi_history" in trained:
            vi_history = trained["vi_history"]
            teacher_points = (trained.get("validation") or {}).get("points", 0)
            converged_before_update = (
                bool(vi_history)
                and vi_history[-1].get("stop_reason") == "validation_target_tolerance"
            )
            iterations = 0 if refit else len(vi_history) - int(converged_before_update)
            definitions.append(
                (
                    "critic_teacher" if refit else "critic_vi",
                    "teacher_refit" if composed_refit else "critic_vi",
                    "vi",
                    {
                        "python_vi_iterations": iterations,
                        **(
                            {"python_frozen_teacher_validation_points": teacher_points}
                            if refit and teacher_points
                            else {}
                        ),
                    },
                )
            )
        if not critic_only and not composed_gpi:
            definitions.append(
                (
                    "actor_refine",
                    "actor_refine",
                    "actor",
                    {"python_actor_reported_epochs": len(trained.get("history", []))},
                )
            )
        stages = [
            build_stage_execution_provenance(
                stage=name,
                capability=capability,
                task_id=task_id,
                engine_requested=engine_requested,
                wasm_available=wasm_available,
                operation_counts={**observed.get(source, {}), **python_counts},
                fallback_reason=r.get("fallback_reason") or fallback_reason,
            )
            for name, source, capability, python_counts in definitions
        ]
        gpi_counts = trained.get("gpi_kernel_counts")
        if composed_direct:
            scientific = trained.get("gpi_kernel_stages", {})
            critic_counts = scientific.get("critic_fixed", {})
            actor_counts = scientific.get("actor_direct", {})
            missing_actor = [
                k
                for k in (
                    "rust_domain_rk4_rows",
                    "rust_saved_rk4_rows",
                    "rust_terminal_rows",
                    "rust_actor_mlp_forward_rows",
                    "rust_actor_mlp_vjp_rows",
                )
                if actor_counts.get(k, 0) <= 0
            ]
            if missing_actor:
                raise UnsupportedModelError(
                    "Rust/WASM forçado não comprovou a etapa direta do ator.",
                    parameters={
                        "engine": engine_requested,
                        "reason": "no_wasm_execution",
                        "stage": "actor_direct",
                        "missing_execution_counts": missing_actor,
                    },
                )
            actor_epochs = max(
                (row.get("actor_updates", 0) for row in trained.get("history", [])), default=0
            )
            for name, counts in (
                (
                    "critic_fixed",
                    _completed_gpi_counts(
                        {
                            "history": trained.get("history", []),
                            "gpi_kernel_counts": critic_counts,
                        }
                    ),
                ),
                ("actor_direct", {**actor_counts, "python_actor_completed_epochs": actor_epochs}),
            ):
                stages.append(
                    build_stage_execution_provenance(
                        stage=name,
                        capability="direct_gpi",
                        task_id=task_id,
                        engine_requested=engine_requested,
                        wasm_available=wasm_available,
                        operation_counts=counts,
                    )
                )
        elif gpi_counts is not None:
            stages.append(
                build_stage_execution_provenance(
                    stage=problem.training_method,
                    capability=problem.training_method,
                    task_id=task_id,
                    engine_requested=engine_requested,
                    wasm_available=wasm_available,
                    operation_counts=_completed_gpi_counts(trained),
                )
            )
        if sim is not None or composed_refit or composed_joint or composed_gpi:
            stages.append(
                build_stage_execution_provenance(
                    stage="diagnose",
                    capability="simulate",
                    task_id=task_id,
                    engine_requested=engine_requested,
                    wasm_available=wasm_available,
                    operation_counts={
                        "python_diagnose_runs": len(trained["diagnostic"].get("runs", [])),
                        **(sim["counters"] if sim is not None else {}),
                    },
                )
            )
        stages = checked_stages(stages)
        if forced_rust and not any(row["executed_in_rust"] for row in stages):
            raise UnsupportedModelError(
                "Rust/WASM forçado não executou nenhuma operação do treino.",
                parameters={"engine": engine_requested, "reason": "no_wasm_execution"},
            )
        return stages

    resolved: Any = problem
    evidence: dict[str, Any] = {}
    if problem.terminal_lqr is not None and route.required_execution_stage is None:
        from control_lab.optimization.optimal_control.terminal_lqr import terminal_lqr_evidence
        from control_lab.optimization.optimal_control.terminal_meshless import (
            resolve_meshless_terminal,
        )

        resolved = resolve_meshless_terminal(
            problem,
            cancelled=cancel_check,
            terminal_kernel=route.stage_adapter("terminal_kernel"),
            rust_report=terminal_counts,
        )
        evidence["target_lqr"] = terminal_lqr_evidence(resolved.terminal_controller)
    if critic_only:
        trained = train_vi()
        critic_stages = training_stages(trained, refit=False)
        if route.required_execution_stage == "critic_vi":
            evidence["target_lqr"] = trained["target_lqr"]
        provenance = build_execution_provenance(
            task_id=task_id,
            engine_requested=engine_requested,
            wasm_available=wasm_available,
            stages=critic_stages,
            fallback_reason=fallback_reason,
        )
        return {
            **evidence,
            "critic_snapshot": build_critic_snapshot(problem, trained["critic"]),
            "vi_history": trained["vi_history"],
            "training_seconds": trained["training_seconds"],
            "validation": trained["validation"],
            "engine_provenance": provenance,
        }
    stages: list[dict[str, Any]] = []
    if operation == TRAIN:
        if weights is not None:
            trained = train_vi(frozen=validate_refit_critic(problem, weights))
            if composed_refit:
                snapshot = build_critic_snapshot(problem, trained["critic"])
                if snapshot["critic_weights_hash"] != weights["critic_weights_hash"]:
                    raise InternalError("O reajuste alterou o crítico congelado.")
                evidence["target_lqr"] = trained["target_lqr"]
        elif problem.training_method == "harmonic_vi":
            trained = train_vi()
            if composed_joint:
                evidence["target_lqr"] = trained["target_lqr"]
        else:
            gpi_options = {
                key: group
                for key in ("rust_gpi_kernels", "rust_direct_gpi_kernels")
                if (group := route.stage_adapter(key)) is not None
            }
            if sim is not None:
                gpi_options["sim_kernels"] = sim
            trained = train_meshless_gpi(
                resolved, progress=publish, cancelled=cancel_check, **gpi_options
            )
            if use_rust and trained.get("status") == "cancelled":
                raise CancelledError("Ensaio sem malha cancelado.")
            if composed_gpi:
                evidence["target_lqr"] = trained["target_lqr"]
        stages = training_stages(trained, refit=weights is not None)
        provenance = build_execution_provenance(
            task_id=task_id,
            engine_requested=engine_requested,
            wasm_available=wasm_available,
            stages=stages,
            fallback_reason=fallback_reason,
        )
        route.require_point_provenance(provenance, stages)
        if trained.get("actor") is None or trained.get("critic") is None:
            ws_payload: dict[str, Any] = {"problem": normalized}
            if explicit_engine:
                ws_payload["engine_selection"] = engine_requested
                ws_payload["engine_provenance"] = provenance
            return {
                "weights": None,
                "weights_hash": None,
                "diagnostic_hash": None,
                "history": trained.get("history", []),
                "diagnostic": {"status": "incomplete", "runs": []},
                "engine_provenance": provenance,
                "workspace_snapshot": validate_meshless_record(ws_payload),
            }
        weights = {
            "synthesis_hash": problem.synthesis_hash,
            "actor": trained["actor"],
            "critic": trained["critic"],
            "history": trained.get("history", []),
            **({"vi_history": trained["vi_history"]} if "vi_history" in trained else {}),
        }
        diagnostic = trained["diagnostic"]
        train_metadata = {
            k: trained[k]
            for k in ("training_seconds", "validation", "resources", "transition_failures", "seed")
            if k in trained
        }
    else:
        stored = validate_meshless_record({"problem": normalized, "snapshot": weights})
        weights = stored["snapshot"]
        if weights is None:
            raise _invalid("weights", "Recalcule os pesos para a configuração atual.")
        if problem.test_battery.action_selection == "enumeration":
            from control_lab.optimization.optimal_control.meshless_gpi import (
                diagnose_meshless_policy,
            )

            diagnostic = diagnose_meshless_policy(
                resolved,
                None,
                weights["critic"],
                progress=publish,
                cancelled=cancel_check,
                **({"sim_kernels": sim} if sim is not None else {}),
            )
        else:
            diagnostic = diagnose_meshless_actor(
                resolved,
                meshless_actor(resolved, weights["actor"]),
                progress=publish,
                cancelled=cancel_check,
                **({"sim_kernels": sim} if sim is not None else {}),
            )
        stages.append(
            build_stage_execution_provenance(
                stage="diagnose",
                capability="simulate",
                task_id=task_id,
                engine_requested=engine_requested,
                wasm_available=wasm_available,
                fallback_reason=route.fallback_reason,
                operation_counts={
                    "python_diagnose_runs": len(diagnostic.get("runs", [])),
                    **(sim["counters"] if sim is not None else {}),
                },
            )
        )
        provenance = build_execution_provenance(
            task_id=task_id,
            engine_requested=engine_requested,
            wasm_available=wasm_available,
            stages=checked_stages(stages),
        )
    stored = validate_meshless_record({"problem": normalized, "snapshot": weights})
    snapshot = stored["snapshot"]
    weights_hash = snapshot["weights_hash"]
    diagnostic_hash = problem.battery_hash(weights_hash)
    diagnostic = {
        **{k: v for k, v in diagnostic.items() if k not in {"rows", "runs"}},
        "battery_hash": diagnostic_hash,
        "runs": [
            {**run, "uninterrupted": run.get("uninterrupted", run.get("stayed", False))}
            for run in diagnostic.get("runs", [])
        ],
    }
    # Preserve trajectory samples in the immediate RPC result, not the portable record.
    compact = {
        "battery_hash": diagnostic_hash,
        "status": diagnostic["status"],
        "runs": [_without_traces(run) for run in diagnostic["runs"]],
    }
    ws_record: dict[str, Any] = {
        "problem": normalized,
        "snapshot": snapshot,
        "diagnostic": compact,
        **evidence,
    }
    if explicit_engine:
        ws_record["engine_selection"] = engine_requested
        ws_record["engine_provenance"] = provenance
    return {
        **train_metadata,
        **evidence,
        "weights": snapshot,
        "weights_hash": weights_hash,
        "diagnostic_hash": diagnostic_hash,
        "history": snapshot["history"],
        **({"vi_history": snapshot["vi_history"]} if "vi_history" in snapshot else {}),
        "diagnostic": diagnostic,
        "engine_provenance": provenance,
        "workspace_snapshot": validate_meshless_record(ws_record),
    }
