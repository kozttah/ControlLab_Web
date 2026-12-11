"""Registro canônico e imutável de um ensaio científico."""

from __future__ import annotations

import copy
from typing import Any, Mapping

from control_lab.diagnostics import (
    Provenance,
    Result,
    UnsupportedModelError,
    ValidationError,
    ensure_json_finite,
    strict_json_loads,
)

from ._model_base import (
    _ImmutableModelBase,
    _normalize_provenance_mapping,
)
from .tensors import (
    compute_canonical_sha256,
    resolve_evolution_revision,
    validate_non_empty_str,
    validate_revision,
    validate_schema_version,
)


class Experiment(_ImmutableModelBase):
    """Registro auditável e imutável de experimento científico."""

    kind: str = "Experiment"

    def __init__(
        self,
        *,
        method: str,
        model_ref: Mapping[str, Any] | None = None,
        controller_ref: Mapping[str, Any] | None = None,
        parameters: Mapping[str, Any] | None = None,
        tolerances: Mapping[str, Any] | None = None,
        results: Result | Mapping[str, Any] | None = None,
        data_source: str | Mapping[str, Any] | None = None,
        id: str | None = None,
        revision: int = 0,
        provenance: Mapping[str, Any] | Provenance | None = None,
        schema_version: str = "1.0.0",
        created_at: str | None = None,
    ) -> None:
        validate_non_empty_str(method, field_name="method")
        if model_ref is not None:
            if (
                not isinstance(model_ref, Mapping)
                or "id" not in model_ref
                or "revision" not in model_ref
            ):
                raise ValidationError("Experiment.model_ref deve conter 'id' e 'revision'.")
            clean_model_ref = ensure_json_finite(dict(model_ref), path="$.model_ref")
        else:
            clean_model_ref = None

        if controller_ref is not None:
            if (
                not isinstance(controller_ref, Mapping)
                or "id" not in controller_ref
                or "revision" not in controller_ref
            ):
                raise ValidationError("Experiment.controller_ref deve conter 'id' e 'revision'.")
            clean_ctrl_ref = ensure_json_finite(dict(controller_ref), path="$.controller_ref")
        else:
            clean_ctrl_ref = None

        clean_params = (
            ensure_json_finite(dict(parameters), path="$.parameters")
            if parameters is not None
            else {}
        )
        clean_tols = (
            ensure_json_finite(dict(tolerances), path="$.tolerances")
            if tolerances is not None
            else {}
        )

        if results is None:
            resolved_results: Result | dict[str, Any] | None = None
        elif isinstance(results, Result):
            resolved_results = results
        elif isinstance(results, Mapping):
            resolved_results = ensure_json_finite(dict(results), path="$.results")
        else:
            raise ValidationError("Experiment.results deve ser Result, dict ou None.")

        if data_source is not None and not isinstance(data_source, (str, Mapping)):
            raise ValidationError("Experiment.data_source deve ser str, dict ou None.")
        clean_ds = (
            ensure_json_finite(dict(data_source), path="$.data_source")
            if isinstance(data_source, Mapping)
            else data_source
        )

        self._method = method
        self._model_ref = clean_model_ref
        self._controller_ref = clean_ctrl_ref
        self._parameters = clean_params
        self._tolerances = clean_tols
        self._results = resolved_results
        self._data_source = clean_ds
        self._schema_version = validate_schema_version(schema_version)
        self._revision = validate_revision(revision)
        self._provenance = _normalize_provenance_mapping(provenance, method)
        if created_at is not None:
            validate_non_empty_str(created_at, field_name="created_at")
        self._created_at = created_at

        if id is None:
            digest = compute_canonical_sha256(
                {
                    "kind": self.kind,
                    "method": self._method,
                    "model_ref": self._model_ref,
                    "controller_ref": self._controller_ref,
                    "parameters": self._parameters,
                }
            )
            self._id = f"exp-{digest[:12]}"
        else:
            self._id = validate_non_empty_str(id, field_name="id")

        self._lock()

    @property
    def id(self) -> str:
        return self._id

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def schema_version(self) -> str:
        return self._schema_version

    @property
    def method(self) -> str:
        return self._method

    @property
    def model_ref(self) -> dict[str, Any] | None:
        return copy.deepcopy(self._model_ref)

    @property
    def controller_ref(self) -> dict[str, Any] | None:
        return copy.deepcopy(self._controller_ref)

    @property
    def parameters(self) -> dict[str, Any]:
        return copy.deepcopy(self._parameters)

    @property
    def tolerances(self) -> dict[str, Any]:
        return copy.deepcopy(self._tolerances)

    @property
    def results(self) -> Result | dict[str, Any] | None:
        if isinstance(self._results, Result):
            return self._results
        return copy.deepcopy(self._results)

    @property
    def data_source(self) -> str | dict[str, Any] | None:
        return copy.deepcopy(self._data_source)

    @property
    def provenance(self) -> dict[str, Any]:
        return copy.deepcopy(self._provenance)

    @property
    def created_at(self) -> str | None:
        return self._created_at

    def with_revision(self, revision: int | None = None, **updates: Any) -> Experiment:
        raw_keys = frozenset(updates.keys())
        kwargs = dict(
            method=updates.pop("method", self._method),
            model_ref=updates.pop("model_ref", self._model_ref),
            controller_ref=updates.pop("controller_ref", self._controller_ref),
            parameters=updates.pop("parameters", self._parameters),
            tolerances=updates.pop("tolerances", self._tolerances),
            results=updates.pop("results", self._results),
            data_source=updates.pop("data_source", self._data_source),
            id=updates.pop("id", self._id),
            provenance=updates.pop("provenance", self._provenance),
            schema_version=updates.pop("schema_version", self._schema_version),
            created_at=updates.pop("created_at", self._created_at),
        )
        if updates:
            raise ValidationError(
                message=f"Argumentos desconhecidos em Experiment.with_revision: {sorted(updates.keys())}",
                parameters={"unknown_fields": sorted(updates.keys())},
            )
        new_rev = resolve_evolution_revision(
            self._revision,
            revision,
            raw_update_keys=raw_keys,
            cls_name="Experiment",
        )
        kwargs["revision"] = new_rev
        return Experiment(**kwargs)

    def evolve(self, **updates: Any) -> Experiment:
        rev = updates.pop("revision", None)
        return self.with_revision(rev, **updates)

    def to_dict(self) -> dict[str, Any]:
        if isinstance(self._results, Result):
            res_dict: dict[str, Any] | None = self._results.to_dict()
        elif self._results is None:
            res_dict = None
        else:
            res_dict = copy.deepcopy(self._results)
        payload: dict[str, Any] = {
            "schema_version": self._schema_version,
            "id": self._id,
            "revision": self._revision,
            "kind": self.kind,
            "method": self._method,
            "model_ref": copy.deepcopy(self._model_ref),
            "controller_ref": copy.deepcopy(self._controller_ref),
            "parameters": copy.deepcopy(self._parameters),
            "tolerances": copy.deepcopy(self._tolerances),
            "results": res_dict,
            "data_source": copy.deepcopy(self._data_source),
            "provenance": copy.deepcopy(self._provenance),
        }
        if self._created_at is not None:
            payload["created_at"] = self._created_at
        return ensure_json_finite(payload)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Experiment:
        if not isinstance(data, Mapping):
            raise ValidationError("Experiment deve ser um objeto JSON.")
        if data.get("kind") != "Experiment":
            raise UnsupportedModelError(
                f"kind esperado 'Experiment', recebido {data.get('kind')!r}."
            )
        for req in ("schema_version", "id", "revision", "method", "provenance"):
            if req not in data:
                raise ValidationError(f"Campo obrigatório ausente em Experiment: {req!r}")
        validate_schema_version(data["schema_version"])
        raw_res = data.get("results")
        parsed_res: Result | Mapping[str, Any] | None = raw_res
        if isinstance(raw_res, Mapping) and {
            "status",
            "data",
            "assumptions",
            "diagnostics",
            "provenance",
            "warnings",
            "error",
        }.issubset(raw_res.keys()):
            parsed_res = Result.from_dict(raw_res)

        return cls(
            method=data["method"],
            model_ref=data.get("model_ref"),
            controller_ref=data.get("controller_ref"),
            parameters=data.get("parameters"),
            tolerances=data.get("tolerances"),
            results=parsed_res,
            data_source=data.get("data_source"),
            id=data["id"],
            revision=data["revision"],
            provenance=data["provenance"],
            schema_version=data["schema_version"],
            created_at=data.get("created_at"),
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> Experiment:
        return cls.from_dict(strict_json_loads(raw))
