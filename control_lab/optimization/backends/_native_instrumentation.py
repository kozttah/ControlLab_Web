"""Context-local progress, cancellation and iteration records for the native SDP solver."""

from __future__ import annotations

import contextvars
from dataclasses import dataclass
from typing import Any, Callable

_ACTIVE_PROGRESS_CALLBACK: contextvars.ContextVar[Callable[[dict[str, Any]], Any] | None] = (
    contextvars.ContextVar("_ACTIVE_PROGRESS_CALLBACK", default=None)
)


_ACTIVE_CANCEL_CHECK: contextvars.ContextVar[Callable[[], Any] | None] = contextvars.ContextVar(
    "_ACTIVE_CANCEL_CHECK", default=None
)


def set_progress_callback(cb: Callable[[dict[str, Any]], Any] | None) -> None:
    """Registra callback de progresso por iteração no contexto atual."""
    _ACTIVE_PROGRESS_CALLBACK.set(cb)


def get_progress_callback() -> Callable[[dict[str, Any]], Any] | None:
    """Retorna o callback de progresso ativo no contexto atual."""
    return _ACTIVE_PROGRESS_CALLBACK.get()


def clear_progress_callback() -> None:
    """Remove o callback de progresso ativo no contexto atual."""
    _ACTIVE_PROGRESS_CALLBACK.set(None)


def set_cancel_check(fn: Callable[[], Any] | None) -> None:
    """Registra função de verificação cooperativa de cancelamento no contexto atual."""
    _ACTIVE_CANCEL_CHECK.set(fn)


def get_cancel_check() -> Callable[[], Any] | None:
    """Retorna a função de verificação de cancelamento ativa no contexto atual."""
    return _ACTIVE_CANCEL_CHECK.get()


def clear_cancel_check() -> None:
    """Remove a função de verificação de cancelamento ativa no contexto atual."""
    _ACTIVE_CANCEL_CHECK.set(None)


@dataclass(frozen=True)
class IterationRecord:
    """Registro didático de uma iteração do caminho central primal-dual."""

    iteration: int
    phase: str
    mu: float
    primal_obj: float
    dual_obj: float
    duality_gap: float
    dual_residual_rel: float
    eq_residual_rel: float
    min_eig_primal: float
    min_eig_dual: float
    alpha_primal: float
    alpha_dual: float
    kkt_condition_number: float
    sigma: float
    step_norm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "iteration": int(self.iteration),
            "phase": str(self.phase),
            "mu": float(self.mu),
            "primal_obj": float(self.primal_obj),
            "dual_obj": float(self.dual_obj),
            "duality_gap": float(self.duality_gap),
            "dual_residual_rel": float(self.dual_residual_rel),
            "eq_residual_rel": float(self.eq_residual_rel),
            "min_eig_primal": float(self.min_eig_primal),
            "min_eig_dual": float(self.min_eig_dual),
            "alpha_primal": float(self.alpha_primal),
            "alpha_dual": float(self.alpha_dual),
            "kkt_condition_number": float(self.kkt_condition_number),
            "sigma": float(self.sigma),
            "step_norm": float(self.step_norm),
        }
