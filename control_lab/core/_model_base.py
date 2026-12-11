"""Base imutável e normalização de proveniência dos modelos canônicos."""

from __future__ import annotations

from typing import Any, Callable, Mapping, TypeVar

from control_lab.diagnostics import (
    Provenance,
    ValidationError,
    ensure_json_finite,
    strict_json_dumps,
)


class _ImmutableModelBase:
    """Base auxiliar que bloqueia mutação pós-inicialização e oferece evolução por revisão."""

    _locked: bool = False

    def __setattr__(self, name: str, value: Any) -> None:
        if getattr(self, "_locked", False):
            raise AttributeError(
                f"{type(self).__name__} é imutável por revisão; use with_revision() ou evolve()."
            )
        object.__setattr__(self, name, value)

    def __delattr__(self, name: str) -> None:
        raise AttributeError(
            f"{type(self).__name__} é imutável por revisão; não é permitido remover atributos."
        )

    def _lock(self) -> None:
        object.__setattr__(self, "_locked", True)

    def to_dict(self) -> dict[str, Any]:  # pragma: no cover - interface abstrata
        raise NotImplementedError

    def to_json(self, *, indent: int | None = None, sort_keys: bool = True) -> str:
        return strict_json_dumps(self.to_dict(), indent=indent, sort_keys=sort_keys)


_ModelT = TypeVar("_ModelT")


def _evolve_revision(with_revision: Callable[..., _ModelT], updates: dict[str, Any]) -> _ModelT:
    """Forward the optional revision through the model's existing validation."""
    revision = updates.pop("revision", None)
    return with_revision(revision, **updates)


def _normalize_provenance_mapping(
    provenance: Mapping[str, Any] | Provenance | None, default_source: str
) -> dict[str, Any]:
    if provenance is None:
        return {"source": default_source}
    if isinstance(provenance, Provenance):
        return provenance.to_dict()
    if isinstance(provenance, Mapping):
        return ensure_json_finite(dict(provenance), path="$.provenance")
    raise ValidationError("provenance deve ser dict/Mapping ou Provenance.")
