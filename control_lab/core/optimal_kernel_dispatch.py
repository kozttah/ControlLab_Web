"""Request-scoped routing for trusted optimal-control Worker adapters.

The route describes eligible *future* work, never proof that a kernel ran.
Serialized RPC input supplies the preference, not the callbacks.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .optimal_rust_contract import engine_capabilities

_GRID = frozenset(("optimal_control.prepare", "optimal_control.solve", "optimal_control.rollout"))
_TRAIN = frozenset(("optimal_control.meshless_prepare", "optimal_control.meshless_train"))
_DIAGNOSE = "optimal_control.meshless_diagnose"


@dataclass(frozen=True)
class KernelRoute:
    operation: str
    requested: str
    available: bool
    supported_stages: tuple[str, ...]
    fallback_reason: str | None
    adapter: Mapping[str, Any] | None = None
    force_unavailable: bool = False

    def capabilities(self) -> dict[str, Any]:
        report = engine_capabilities(
            requested=self.requested,
            wasm_available=self.available,
            supported_stages=self.supported_stages,
        )
        report["engine_effective"] = "rust_wasm" if self.adapter is not None else "python"
        report["fallback_reason"] = self.fallback_reason
        return report


def resolve_kernel_route(
    operation: str,
    requested: str,
    *,
    training_method: str | None = None,
    grid_kind: str | None = None,
    point_terminal: bool = False,
    critic_only: bool = False,
    adapters: Mapping[str, Any] | None = None,
) -> KernelRoute:
    """Admit only already verified production routes, independently of adapter presence."""
    wants_rust = requested in ("auto", "rust_wasm")
    if operation in _GRID:
        eligible = (
            operation != "optimal_control.rollout"
            and grid_kind in ("uniform", "adaptive")
            and not point_terminal
        )
        adaptive = grid_kind == "adaptive"
        keys = ("advance", "howard") if adaptive else ("transport", "howard")
        marker = "adaptive_attempted" if adaptive else "uniform_attempted"
        ready = (
            eligible and adapters is not None and all(callable(adapters.get(key)) for key in keys)
        )
        attempted = eligible and adapters is not None and adapters.get(marker) is True
        reason = (
            "wasm_unavailable"
            if not ready and (requested == "rust_wasm" or (attempted and requested == "auto"))
            else None
        )
        return KernelRoute(
            operation,
            requested,
            ready,
            keys if ready else (),
            reason,
            adapters if ready and wants_rust else None,
            force_unavailable=attempted and requested == "rust_wasm" and not ready,
        )
    available = adapters is not None and all(
        callable(adapters.get(name)) for name in ("vi_fn", "vjp_fn")
    )
    if operation == _DIAGNOSE:
        reason = "diagnostic_uses_python_reference" if wants_rust else None
        return KernelRoute(operation, requested, available, (), reason)
    if operation not in _TRAIN:
        raise ValueError(f"Operação sem contrato de roteamento: {operation}.")
    eligible = training_method == "harmonic_vi" and not point_terminal
    stages = (("vi",) if critic_only else ("vi", "actor")) if eligible and available else ()
    reason = None
    if wants_rust and not stages:
        reason = (
            "unsupported_meshless_profile"
            if not eligible and (available or requested == "auto" or operation.endswith("_prepare"))
            else "wasm_unavailable"
        )
    return KernelRoute(
        operation, requested, available, stages, reason, adapters if wants_rust and stages else None
    )
