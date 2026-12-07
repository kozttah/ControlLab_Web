"""Internal shared RPC wire primitives, independent of dispatcher registration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeGuard

from control_lab.diagnostics import (
    Provenance,
    Result,
    TypedError,
    ValidationError,
    WarningItem,
    build_provenance,
    default_lib_versions,
    ensure_json_finite,
)

from .controllers import DynamicController, PDCController, StateFeedbackController
from .experiments import ExperimentDefinition, ExperimentResult
from .models import (
    Dataset,
    Experiment,
    FuzzySystem,
    IdentifiedModel,
    StateSpace,
    TSStateSpace,
    TransferFunction,
)
from .nonlinear_controller import NonlinearDynamicController
from .serialization import restore_model

RPC_API_VERSION = "1.0"
_RESPONSE_STATUSES = frozenset({"success", "warning", "inconclusive", "failure"})


def _is_non_bool_int(val: Any) -> TypeGuard[int]:
    return isinstance(val, int) and not isinstance(val, bool)


def _to_python_native(obj: Any) -> Any:
    """Converte JsProxy do Pyodide (se aplicável) para objetos Python puros."""
    to_py = getattr(obj, "to_py", None)
    if callable(to_py) and not isinstance(obj, (dict, list, tuple, set, str, bytes)):
        return to_py()
    return obj


def _normalize_provenance_dict(
    prov: Provenance | Mapping[str, Any] | None,
    *,
    algorithm: str,
    model_revision: int | None = None,
) -> dict[str, Any]:
    if isinstance(prov, Provenance):
        out = prov.to_dict()
    elif isinstance(prov, Mapping):
        out = dict(prov)
        alg = out.get("algorithm")
        if not isinstance(alg, str) or not alg.strip():
            out["algorithm"] = algorithm
        libs = out.get("lib_versions")
        if not isinstance(libs, Mapping) or not libs:
            out["lib_versions"] = default_lib_versions()
        else:
            out["lib_versions"] = {str(k): str(v) for k, v in libs.items()}
    else:
        out = build_provenance(algorithm, model_revision=model_revision).to_dict()

    if model_revision is not None and out.get("model_revision") is None:
        out["model_revision"] = model_revision
    return ensure_json_finite(out, path="$.provenance")


def _build_rpc_response(
    *,
    request_id: str,
    project_id: str,
    project_revision: int,
    status: str,
    result: dict[str, Any] | None,
    assumptions: Mapping[str, Any] | None,
    diagnostics: Mapping[str, Any] | None,
    provenance: Provenance | Mapping[str, Any] | None,
    warnings: list[Any] | tuple[Any, ...] | None,
    error: TypedError | Mapping[str, Any] | None,
    fallback_algorithm: str,
) -> dict[str, Any]:
    if status not in _RESPONSE_STATUSES:
        status = "failure"

    if status == "failure":
        clean_result = None
        if isinstance(error, TypedError):
            clean_error: dict[str, Any] | None = error.to_dict()
        elif isinstance(error, Mapping):
            clean_error = TypedError.from_dict(error).to_dict()
        else:
            clean_error = TypedError(
                code="INTERNAL_ERROR",
                message="Falha científica ou operacional sem detalhes tipados.",
            ).to_dict()
    else:
        clean_result = ensure_json_finite(dict(result or {}), path="$.result")
        if status == "inconclusive" and error is not None:
            clean_error = (
                error.to_dict()
                if isinstance(error, TypedError)
                else TypedError.from_dict(error).to_dict()
            )
        else:
            clean_error = None

    clean_assumptions = ensure_json_finite(dict(assumptions or {}), path="$.assumptions")
    clean_diagnostics = ensure_json_finite(dict(diagnostics or {}), path="$.diagnostics")
    clean_provenance = _normalize_provenance_dict(provenance, algorithm=fallback_algorithm)

    clean_warnings: list[Any] = []
    for item in warnings or ():
        if isinstance(item, WarningItem):
            clean_warnings.append(item.to_dict())
        elif isinstance(item, Mapping):
            clean_warnings.append(WarningItem.from_dict(item).to_dict())
        elif isinstance(item, str) and item.strip():
            clean_warnings.append(item)

    response = {
        "api_version": RPC_API_VERSION,
        "request_id": request_id,
        "project_id": project_id,
        "project_revision": project_revision,
        "status": status,
        "result": clean_result,
        "assumptions": clean_assumptions,
        "diagnostics": clean_diagnostics,
        "provenance": clean_provenance,
        "warnings": clean_warnings,
        "error": clean_error,
    }
    return ensure_json_finite(response, path="$.rpc_response")


def _result_to_rpc_response(
    res: Result,
    *,
    request_id: str,
    project_id: str,
    project_revision: int,
    fallback_algorithm: str,
) -> dict[str, Any]:
    return _build_rpc_response(
        request_id=request_id,
        project_id=project_id,
        project_revision=project_revision,
        status=res.status,
        result=res.data,
        assumptions=res.assumptions,
        diagnostics=res.diagnostics,
        provenance=res.provenance,
        warnings=res.warnings,
        error=res.error,
        fallback_algorithm=fallback_algorithm,
    )


def _parse_ref(ref: Any, *, field_name: str = "ref") -> tuple[str, int]:
    if not isinstance(ref, Mapping):
        raise ValidationError(f"{field_name} deve ser um objeto com 'id' e 'revision'.")
    obj_id = ref.get("id")
    rev = ref.get("revision")
    if not isinstance(obj_id, str) or not obj_id.strip():
        raise ValidationError(f"{field_name}.id deve ser string não vazia.")
    if not _is_non_bool_int(rev) or rev < 0:
        raise ValidationError(f"{field_name}.revision deve ser inteiro >= 0.")
    return obj_id, int(rev)


def _restore_canonical_object(raw_obj: Any, *, field_name: str = "model") -> Any:
    raw_obj = _to_python_native(raw_obj)
    if isinstance(
        raw_obj,
        (
            StateSpace,
            TransferFunction,
            TSStateSpace,
            FuzzySystem,
            Dataset,
            IdentifiedModel,
            Experiment,
            ExperimentDefinition,
            ExperimentResult,
            StateFeedbackController,
            DynamicController,
            NonlinearDynamicController,
            PDCController,
        ),
    ):
        return raw_obj
    if isinstance(raw_obj, Mapping):
        if "kind" not in raw_obj:
            raise ValidationError(f"Objeto {field_name} deve conter campo canônico 'kind'.")
        return restore_model(raw_obj)
    raise ValidationError(f"Objeto {field_name} inválido: esperado modelo canônico ou dict.")
