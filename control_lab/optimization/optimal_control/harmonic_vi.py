"""Actor-independent harmonic VI teacher (one frozen critic per epoch)."""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass
from typing import cast

import numpy as np

from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

from .reverse_gpi_rk4 import AdjointResult

Objective = Callable[[np.ndarray, np.ndarray], AdjointResult]
_STEP_LENGTHS = (0.0, 0.25, 0.5, 1.0)


@dataclass(frozen=True)
class VITargets:
    actions: np.ndarray
    scores: np.ndarray
    state_gradients: np.ndarray
    admissible: np.ndarray
    critic_hash: str
    evaluations: int
    evaluation_bound: int


def frozen_critic(
    parameters: Sequence[np.ndarray],
) -> tuple[tuple[np.ndarray, ...], str]:
    """Copy arrays, hash portable shapes/values and make snapshots read-only."""
    result = []
    h = hashlib.sha256(b"ControlLab frozen harmonic critic v1\0")
    h.update(struct.pack("<Q", len(parameters)))
    for original in parameters:
        a = np.array(original, dtype="<f8", order="C", copy=True)
        if not np.isfinite(a).all():
            raise ValidationError("Crítico congelado contém parâmetros não finitos.")
        a.flags.writeable = False
        h.update(struct.pack("<Q", a.ndim))
        for d in a.shape:
            h.update(struct.pack("<Q", d))
        h.update(a.tobytes(order="C"))
        result.append(a)
    return tuple(result), h.hexdigest()


def _vi_targets_steps(
    states: np.ndarray,
    lower: np.ndarray,
    upper: np.ndarray,
    nominal: np.ndarray,
    critic_parameters: Sequence[np.ndarray],
    model_objective: Callable[[tuple[np.ndarray, ...]], Objective],
    *,
    evaluation_budget: int,
    gauss_newton: Callable[[np.ndarray, np.ndarray], np.ndarray] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    _mixed_proposal=None,
    _batch_continuation=False,
    _mixed_precision=None,
):
    """Minimize the active model-based score using normalized control directions.

    Nominal comes first, then each lower/upper coordinate extreme, then one
    projected step from the best discrete candidate. Exact ties keep the first
    candidate; the zero step always preserves the incumbent. GN, if supplied,
    adds one normalized proposal evaluated by the same model, never by an actor.
    """
    x = np.asarray(states, dtype=float)
    lo, hi, u0 = (np.asarray(z, dtype=float) for z in (lower, upper, nominal))
    if (
        x.ndim != 2
        or x.shape[0] == 0
        or x.shape[1] == 0
        or lo.ndim != 1
        or lo.size == 0
        or lo.shape != hi.shape
        or lo.shape != u0.shape
        or not all(np.isfinite(z).all() for z in (x, lo, hi, u0))
        or np.any(lo >= hi)
        or np.any(u0 < lo)
        or np.any(u0 > hi)
    ):
        raise ValidationError("Origens ou caixa de comandos inválidas para VI harmônica.")
    half = hi / 2 - lo / 2
    midpoint = lo / 2 + hi / 2
    if np.any(half <= 0) or not np.isfinite(half).all():
        raise ValidationError("Escala da caixa de comandos não representável.")
    total_bound = len(x) * (
        1 + 2 * len(lo) + len(_STEP_LENGTHS) - 1 + int(gauss_newton is not None)
    )
    if type(evaluation_budget) is not int or evaluation_budget < total_bound:
        raise ResourceLimitError(
            "Orçamento insuficiente para os alvos VI.",
            parameters={"required": total_bound, "limit": evaluation_budget},
        )
    frozen, digest = frozen_critic(critic_parameters)
    score = model_objective(frozen)
    actions = np.full((len(x), len(lo)), np.nan)
    values = np.ones(len(x))
    gradients = np.zeros_like(x)
    admissible = np.zeros(len(x), dtype=bool)
    batch = getattr(score, "batch", None)
    if _mixed_proposal is not None and (batch is not None or gauss_newton is not None):
        raise ValidationError("Prova mista privada exige referência escalar sem GN.")
    if _batch_continuation:
        from .harmonic_batch import BatchObjective
        from .webgpu_batch_continuation import greedy_batch_steps

        if (
            type(batch) is not BatchObjective
            or batch.rust_context is not None
            or batch.cost is not None
            or gauss_newton is not None
            or _mixed_proposal is not None
        ):
            raise ValidationError("Continuação VI exige lote Python unitário sem GN.")
        evaluations = yield from greedy_batch_steps(
            score,
            batch,
            x.copy(),
            lo.copy(),
            hi.copy(),
            u0.copy(),
            _STEP_LENGTHS,
            cancel_check,
            (actions, values, gradients, admissible),
            digest,
            mixed=_mixed_precision,
        )
        if not admissible.any():
            raise ValidationError("VI: nenhum ponto com sucessor admissível para supervisão.")
        return VITargets(actions, values, gradients, admissible, digest, evaluations, total_bound)
    if batch is not None:
        from .harmonic_batch import greedy_batch

        evaluations = greedy_batch(
            score,
            batch,
            x,
            lo,
            hi,
            u0,
            _STEP_LENGTHS,
            gauss_newton,
            cancel_check,
            (actions, values, gradients, admissible),
        )
        if not admissible.any():
            raise ValidationError("VI: nenhum ponto com sucessor admissível para supervisão.")
        return VITargets(actions, values, gradients, admissible, digest, evaluations, total_bound)
    evaluations = 0

    def check_cancel() -> None:
        if cancel_check is not None and cancel_check():
            raise CancelledError("Busca VI cancelada.")

    for i, state in enumerate(x):
        best: AdjointResult | None = None
        command = u0
        used: set[tuple[float, ...]] = set()

        def consider(u: np.ndarray, used=used, state=state) -> None:
            nonlocal best, command, evaluations
            check_cancel()
            key = tuple(float(v) for v in u)
            if key in used:
                return
            used.add(key)
            r = score(state, u)
            evaluations += 1
            if (
                not r.valid
                or not 0 <= r.value <= 1
                or r.dx.shape != state.shape
                or r.du.shape != u.shape
                or not np.isfinite(r.dx).all()
                or not np.isfinite(r.du).all()
            ):
                return
            if best is None or r.value < best.value:
                best, command = r, u.copy()

        def group(candidates):
            nonlocal best, command, evaluations
            if _mixed_proposal is not None:
                from .webgpu_mixed_decision import certify_group

                unique = []
                keys = set(used)
                for candidate in candidates:
                    key = tuple(float(v) for v in candidate)
                    if key not in keys:
                        unique.append(candidate)
                        keys.add(key)
                choice = certify_group(score, state, unique, best, _mixed_proposal, check_cancel)
                if choice is not None:
                    # Logical candidate count, not actual device operations.
                    evaluations += len(unique)
                    used.update(keys)
                    if choice.index >= 0:
                        best, command = choice.result, unique[choice.index].copy()
                    return
            for candidate in candidates:
                consider(candidate)

        initial = [u0]
        for j in range(len(lo)):
            for edge in (lo[j], hi[j]):
                q = u0.copy()
                q[j] = edge
                initial.append(q)
        group(initial)
        if best is not None:
            base = np.clip((command - midpoint) / half, -1.0, 1.0)
            with np.errstate(over="ignore", invalid="ignore"):
                direction = -best.du * half
            scale = float(np.max(np.abs(direction)))
            if np.isfinite(scale) and scale > 0:
                descent = []
                for step in _STEP_LENGTHS:
                    if step == 0:
                        continue  # exact incumbent, avoiding physical round-trip rounding
                    z = np.clip(base + step * direction / scale, -1.0, 1.0)
                    descent.append(np.clip(midpoint + z * half, lo, hi))
                group(descent)
            if gauss_newton is not None:
                check_cancel()
                z = np.asarray(gauss_newton(state, command.copy()), dtype=float)
                if z.shape != command.shape or not np.isfinite(z).all():
                    raise ValidationError("Proposta Gauss–Newton inválida para VI.")
                consider(np.clip(midpoint + np.clip(z, -1.0, 1.0) * half, lo, hi))
            assert best is not None
            actions[i], values[i], gradients[i], admissible[i] = command, best.value, best.dx, True
    if not admissible.any():
        raise ValidationError("VI: nenhum ponto com sucessor admissível para supervisão.")
    return VITargets(actions, values, gradients, admissible, digest, evaluations, total_bound)


def vi_targets(
    states: np.ndarray,
    lower: np.ndarray,
    upper: np.ndarray,
    nominal: np.ndarray,
    critic_parameters: Sequence[np.ndarray],
    model_objective: Callable[[tuple[np.ndarray, ...]], Objective],
    *,
    evaluation_budget: int,
    gauss_newton: Callable[[np.ndarray, np.ndarray], np.ndarray] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    _mixed_proposal=None,
) -> VITargets:
    """Original synchronous teacher; its candidate evaluator is unchanged."""
    from .webgpu_batch_continuation import drive_steps

    return drive_steps(
        _vi_targets_steps(
            states,
            lower,
            upper,
            nominal,
            critic_parameters,
            model_objective,
            evaluation_budget=evaluation_budget,
            gauss_newton=gauss_newton,
            cancel_check=cancel_check,
            _mixed_proposal=_mixed_proposal,
        )
    )


def vi_batch_steps(*args, **kwargs):
    """Private production teacher plan; consumes only exact group identities."""
    return _vi_targets_steps(*args, **kwargs, _batch_continuation=True)


def _train_vi_critic_steps(
    training_states: np.ndarray,
    validation_states: np.ndarray,
    initial_parameters: Sequence[np.ndarray],
    teacher: Callable[
        [np.ndarray, tuple[np.ndarray, ...]], VITargets | Generator[object, object, VITargets]
    ],
    regress: Callable[[np.ndarray, np.ndarray, tuple[np.ndarray, ...]], Sequence[np.ndarray]],
    *,
    epochs: int,
    tolerance: float,
    cancel_check: Callable[[], bool] | None = None,
    _continuation=False,
):
    """Build new targets each epoch and return final, recalculated supervision.

    Validation is disjoint from fitting; stopping monitors maximum change in
    consecutive validation targets, not a contraction or policy guarantee.
    The caller supplies regression and may preserve optimizer state separately.
    """
    x, v = (np.asarray(z, dtype=float) for z in (training_states, validation_states))
    if (
        type(epochs) is not int
        or epochs < 1
        or not np.isfinite(tolerance)
        or tolerance < 0
        or x.ndim != 2
        or v.ndim != 2
        or not len(x)
        or not len(v)
        or x.shape[1] != v.shape[1]
        or not np.isfinite(x).all()
        or not np.isfinite(v).all()
        or set(map(tuple, x)).intersection(map(tuple, v))
    ):
        raise ValidationError("VI exige treino/validação disjuntos e critérios de parada válidos.")
    if _continuation:
        x, v = x.copy(), v.copy()
    params, digest = frozen_critic(initial_parameters)
    previous: VITargets | None = None
    history: list[dict[str, float | int | str]] = []

    def evaluate(states: np.ndarray) -> Generator[object, object, VITargets]:
        if cancel_check is not None and cancel_check():
            raise CancelledError("Época VI cancelada.")
        result = teacher(states, params)
        targets = (
            (yield from cast(Generator[object, object, VITargets], result))
            if _continuation
            else cast(VITargets, result)
        )
        if targets.critic_hash != digest:
            raise ValidationError("Alvos VI não correspondem ao crítico congelado.")
        return targets

    for epoch in range(epochs):
        train = yield from evaluate(x)
        test = yield from evaluate(v)
        row: dict[str, float | int | str] = {
            "epoch": epoch + 1,
            "critic_hash": digest,
            "train_evaluations": train.evaluations,
            "validation_evaluations": test.evaluations,
            "train_unsupported": len(x) - int(train.admissible.sum()),
            "validation_unsupported": len(v) - int(test.admissible.sum()),
        }
        history.append(row)
        if previous is not None and np.array_equal(test.admissible, previous.admissible):
            active = test.admissible
            delta = float(
                np.max(np.abs(test.scores[active] - previous.scores[active]), initial=0.0)
            )
            row["validation_target_change"] = delta
            if delta <= tolerance:
                row["stop_reason"] = "validation_target_tolerance"
                return params, history, train
        updated = regress(x[train.admissible], train.scores[train.admissible], params)
        params, digest = frozen_critic(updated)
        previous = test
    final = yield from evaluate(x)
    history[-1]["stop_reason"] = "epoch_limit"
    history[-1]["final_critic_hash"] = digest
    history[-1]["final_teacher_evaluations"] = final.evaluations
    return params, history, final


def train_vi_critic(
    training_states: np.ndarray,
    validation_states: np.ndarray,
    initial_parameters: Sequence[np.ndarray],
    teacher: Callable[[np.ndarray, tuple[np.ndarray, ...]], VITargets],
    regress: Callable[[np.ndarray, np.ndarray, tuple[np.ndarray, ...]], Sequence[np.ndarray]],
    *,
    epochs: int,
    tolerance: float,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[tuple[np.ndarray, ...], list[dict[str, float | int | str]], VITargets]:
    """Synchronous reference training, using the shared epoch state machine."""
    from .webgpu_batch_continuation import drive_steps

    return drive_steps(
        _train_vi_critic_steps(
            training_states,
            validation_states,
            initial_parameters,
            teacher,
            regress,
            epochs=epochs,
            tolerance=tolerance,
            cancel_check=cancel_check,
        )
    )


def train_vi_batch_steps(*args, **kwargs):
    """Private training continuation; teacher must return vi_batch_steps.

    Regression and its optimizer state must be session-owned by the caller.
    No trained parameters or history are returned until the session finishes.
    """
    return _train_vi_critic_steps(*args, **kwargs, _continuation=True)
