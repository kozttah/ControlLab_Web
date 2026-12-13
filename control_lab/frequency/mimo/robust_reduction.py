"""Balanced-truncation candidates with independent robust MIMO recertification."""

from __future__ import annotations

from typing import Any

import numpy as np

from control_lab.core.models import StateSpace
from control_lab.diagnostics import (
    NumericalInconclusiveError,
    UnsupportedModelError,
    ValidationError,
)

from .dk_scaling import DEFAULT_D_ORDER
from .robustness import (
    _safe_realize,
    _validate_gamma,
    _validate_mode,
    analyze_uncertainty,
)


def balanced_candidate(k: StateSpace, order: int) -> tuple[StateSpace, list[float]]:
    """Only stable standalone K is admissible; Hankel values are not a certificate."""
    from scipy.linalg import solve_continuous_lyapunov

    if type(order) is not int or not 0 <= order < k.n_states:
        raise ValidationError("Ordem reduzida deve ser inteira, entre zero e a ordem original − 1.")
    if k.n_states > 64:
        raise UnsupportedModelError("Redução MIMO: controlador de até 64 estados.")
    if k.dt is not None:
        raise UnsupportedModelError("Redução robusta requer um controlador contínuo.")
    if np.max(np.linalg.eigvals(k.A).real) >= -1e-10:
        raise UnsupportedModelError(
            "Truncamento balanceado exige controlador estável isoladamente. "
            "Não reduz integradores nem controladores de polos instáveis."
        )

    def sqrt_factor(gramian: np.ndarray) -> np.ndarray:
        vals, vec = np.linalg.eigh(0.5 * (gramian + gramian.T))
        eps = np.finfo(float).eps
        if vals[0] < -64 * k.n_states * eps * max(abs(vals[-1]), np.finfo(float).tiny):
            raise np.linalg.LinAlgError("Gramiana numericamente indefinida")
        return vec * np.sqrt(np.maximum(vals, 0.0))[None, :]

    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            r_ctrl = sqrt_factor(solve_continuous_lyapunov(k.A, -(k.B @ k.B.T)))
            r_obs = sqrt_factor(solve_continuous_lyapunov(k.A.T, -(k.C.T @ k.C)))
            u, s, vh = np.linalg.svd(r_obs.T @ r_ctrl)
            rank = int(np.count_nonzero(s > s[0] * 1e-12))
            cut = min(order, rank)
            inv_sqrt = 1.0 / np.sqrt(s[:cut])
            t = (r_ctrl @ vh.T[:, :cut]) * inv_sqrt[None, :]
            ti = inv_sqrt[:, None] * (u[:, :cut].T @ r_obs.T)
            return StateSpace(ti @ k.A @ t, ti @ k.B, k.C @ t, k.D), s.tolist()
    except (np.linalg.LinAlgError, FloatingPointError, ValueError) as exc:
        raise NumericalInconclusiveError(
            "Não foi possível obter uma realização reduzida por truncamento balanceado."
        ) from exc


def reduce_robust_controller(
    plant: Any,
    controller: Any,
    topology: str,
    weight: Any,
    order: int,
    structure: str = "full",
    error_weight: Any = 1.0,
    effort_weight: Any = 0.1,
    gamma_target: float = 1.2,
    scaling_mode: str = "constant",
    *,
    scaling_max_order: int = DEFAULT_D_ORDER,
) -> tuple[StateSpace | None, dict[str, Any]]:
    """Keep original and return reduced K only if its original target is certified."""
    _validate_gamma(gamma_target)
    _validate_mode(scaling_mode)
    if getattr(controller, "feedback_sign", "negative") != "negative":
        raise UnsupportedModelError(
            "Redução pressupõe a mesma convenção de realimentação negativa."
        )
    k = _safe_realize(controller, name="controlador para redução")
    candidate, hankel = balanced_candidate(k, order)

    def evaluate(obj: StateSpace) -> dict[str, Any]:
        return analyze_uncertainty(
            plant,
            obj,
            topology,
            weight,
            structure,
            scaling_mode,
            error_weight=error_weight,
            effort_weight=effort_weight,
            gamma_target=gamma_target,
            scaling_max_order=scaling_max_order,
        )

    original = evaluate(k)
    reduced = evaluate(candidate)
    certified_perf = reduced.get("performance_status") == "certified"
    certified_stab = reduced["status"] == "certified"
    ok = certified_perf and certified_stab
    return (candidate if ok else None), dict(
        status="certified" if ok else "not_certified",
        reason=None
        if ok
        else (
            "O controlador reduzido não passou na verificação independente; mantenha o original."
        ),
        original_order=k.n_states,
        reduced_order=candidate.n_states,
        hankel_singular_values=hankel,
        original=original,
        reduced=reduced,
    )
