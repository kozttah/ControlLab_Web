"""Dispatcher RPC científico canônico em Python para CPython e Pyodide/Worker (CL-DIR-001 Seções 7.2, 8.2, 13.3).

Valida estritamente envelopes `RpcRequest` contra `rpc_request.schema.json`,
despacha exclusivamente às implementações científicas reais (`control_lab.statespace`,
`control_lab.frequency`, `control_lab.identification`, `control_lab.fuzzy`,
`control_lab.optimization`, `control_lab.core`) e serializa envelopes `RpcResponse`
100% conformes a `rpc_response.schema.json`, preservando erros tipados e proveniência.
"""

from __future__ import annotations

import base64
import binascii
import inspect
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any, Callable, TypeGuard

import numpy as np

from control_lab.diagnostics import (
    ControlLabError,
    DimensionMismatchError,
    HypothesisViolatedError,
    Provenance,
    ResourceLimitError,
    Result,
    SchemaUnsupportedError,
    TypedError,
    UnsupportedModelError,
    ValidationError,
    WarningItem,
    build_provenance,
    default_lib_versions,
    ensure_json_finite,
    strict_json_loads,
)

from .controllers import DynamicController, PDCController, StateFeedbackController
from .experiments import (
    EXPERIMENT_PLANT_KINDS,
    EXPERIMENT_SCHEMA_VERSION,
    ExperimentDefinition,
    ExperimentPlant,
    ExperimentResult,
    RefKey,
    experiment_object_key,
)
from .interconnect import interconnect, validate_interconnection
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
from .tensors import array_to_tensor, ensure_finite_float64, pair_to_complex, tensor_to_array

RPC_API_VERSION = "1.0"

_OPERATION_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
_REQUIRED_REQUEST_KEYS = frozenset(
    {
        "api_version",
        "request_id",
        "project_id",
        "project_revision",
        "operation",
        "payload",
        "options",
        "timeout_policy",
    }
)
_RESPONSE_STATUSES = frozenset({"success", "warning", "inconclusive", "failure"})
_UNSET: Any = object()

SUPPORTED_OPERATIONS: frozenset[str] = frozenset(
    {
        "worker.ping",
        "rpc.ping",
        "worker.get_stats",
        "core.capabilities",
        "core.reuse_model",
        "rpc.capabilities",
        "io.export_ctrlab",
        "io.import_ctrlab",
        "io.export_pvm",
        "io.import_pvm",
        "io.extract_lti_from_pvm",
        "io.dataset_to_csv",
        "io.export_pathsim_script",
        "core.interconnect",
        "core.compose_pdc_observer",
        "core.compose_nonlinear_pdc_observer",
        "core.evaluate_nonlinear_controller",
        "core.validate_interconnection",
        "statespace.design_lqr",
        "statespace.design_lqi",
        "statespace.design_pole_placement",
        "statespace.design_observer",
        "statespace.design_kalman",
        "statespace.design_lqg",
        "statespace.analyze",
        "statespace.check_pbh",
        "statespace.gramians",
        "statespace.solve_care",
        "statespace.solve_dare",
        "statespace.solve_lyapunov",
        "statespace.solve_sylvester",
        "statespace.discretize_zoh",
        "statespace.simulate_lti",
        "statespace.build_experiment_pi",
        "statespace.run_experiment",
        "statespace.inspect_closed_loop",
        "statespace.simulate_closed_loop",
        "statespace.export_closed_loop_pvm",
        "frequency.eval_response",
        "frequency.bode",
        "frequency.stability_margins",
        "frequency.root_locus",
        "frequency.step_response",
        "frequency.singular_values",
        "frequency.design_pid",
        "frequency.tune_siso",
        "frequency.design_lead",
        "frequency.design_lag",
        "frequency.design_lead_lag",
        "mimo.singular_values",
        "mimo.rga",
        "mimo.sensitivity",
        "mimo.design_decoupler",
        "mimo.simulate_closed_loop",
        "mimo.design_hinf",
        "identification.fit_arx",
        "identification.fit_oe",
        "identification.fit_subspace",
        "identification.validate_model",
        "identification.select_model_order",
        "identification.preprocess_dataset",
        "identification.split_train_validation",
        "identification.check_persistence_of_excitation",
        "identification.generate_prbs",
        "fuzzy.evaluate",
        "fuzzy.evaluate_surface",
        "fuzzy.fit_anfis",
        "fuzzy.import_fml",
        "fuzzy.export_fml",
        "fuzzy.analyze_sector_premises",
        "fuzzy.derive_ts_sector",
        "fuzzy.derive_ts_tpmt",
        "fuzzy.derive_ts_femt",
        "fuzzy.export_ts_derivation_script",
        "fuzzy.derive_ts_unmeasured_observer_spec",
        "fuzzy.simulate_ts_unmeasured_observer",
        "optimization.export_cvxpy",
        "optimization.export_yalmip",
        "optimization.solve",
        "optimization.verify",
        "optimization.capabilities",
        "optimization.ts_unmeasured_observer_lmi",
    }
)


def _is_non_bool_int(val: Any) -> TypeGuard[int]:
    return isinstance(val, int) and not isinstance(val, bool)


def _to_python_native(obj: Any) -> Any:
    """Converte JsProxy do Pyodide (se aplicável) para objetos Python puros."""
    to_py = getattr(obj, "to_py", None)
    if callable(to_py) and not isinstance(obj, (dict, list, tuple, set, str, bytes)):
        return to_py()
    return obj


def _extract_fallback_envelope(raw: Any) -> tuple[str, str, int]:
    req_id = "invalid-request"
    proj_id = "invalid-project"
    proj_rev = 0
    if isinstance(raw, Mapping):
        cand_id = raw.get("request_id")
        if isinstance(cand_id, str) and len(cand_id.strip()) > 0:
            req_id = cand_id
        cand_proj = raw.get("project_id")
        if isinstance(cand_proj, str) and len(cand_proj.strip()) > 0:
            proj_id = cand_proj
        cand_rev = raw.get("project_revision")
        if _is_non_bool_int(cand_rev) and cand_rev >= 0:
            proj_rev = int(cand_rev)
    return req_id, proj_id, proj_rev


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


def _error_to_rpc_response(
    exc: Exception,
    *,
    request_id: str,
    project_id: str,
    project_revision: int,
    algorithm: str,
) -> dict[str, Any]:
    if isinstance(exc, ControlLabError):
        typed = exc.to_typed_error()
    else:
        typed = TypedError(
            code="INTERNAL_ERROR",
            message=f"Erro inesperado no dispatcher RPC ({type(exc).__name__}): {exc}",
            details={"exception_type": type(exc).__name__},
            next_step="Verifique os parâmetros e os logs locais do motor Python.",
        )
    return _build_rpc_response(
        request_id=request_id,
        project_id=project_id,
        project_revision=project_revision,
        status="failure",
        result=None,
        assumptions={},
        diagnostics={},
        provenance=build_provenance(algorithm),
        warnings=[],
        error=typed,
        fallback_algorithm=algorithm,
    )


def _validate_request_envelope(raw_input: Any, store: Any) -> tuple[dict[str, Any], Any]:
    unwrapped = _to_python_native(raw_input)
    if isinstance(unwrapped, (str, bytes, bytearray)):
        unwrapped = strict_json_loads(unwrapped)

    if not isinstance(unwrapped, Mapping):
        raise ValidationError(
            message=f"RpcRequest deve ser um objeto JSON/Mapping, recebido {type(unwrapped).__name__}.",
        )

    # Suporta envelope de Worker {request, payload, ?store, ?buffers} além de RpcRequest direto
    if (
        "request" in unwrapped
        and "operation" not in unwrapped
        and set(unwrapped.keys()).issubset({"request", "payload", "store", "buffers"})
    ):
        req_part = _to_python_native(unwrapped["request"])
        if not isinstance(req_part, Mapping):
            raise ValidationError("Envelope Worker.request deve ser um objeto Mapping.")
        req_dict = dict(req_part)
        if "payload" in unwrapped and unwrapped["payload"] is not None:
            resolved_payload = _to_python_native(unwrapped["payload"])
            if not isinstance(resolved_payload, Mapping):
                raise ValidationError("Envelope Worker.payload deve ser um objeto Mapping.")
            req_dict["payload"] = dict(resolved_payload)
        if store is None and "store" in unwrapped:
            store = unwrapped["store"]
        if "buffers" in unwrapped and unwrapped["buffers"] is not None:
            resolved_bufs = _to_python_native(unwrapped["buffers"])
            if not isinstance(resolved_bufs, Mapping):
                raise ValidationError("Envelope Worker.buffers deve ser um objeto Mapping.")
    else:
        req_dict = dict(unwrapped)

    keys = set(req_dict.keys())
    extra = keys - _REQUIRED_REQUEST_KEYS
    if extra:
        raise ValidationError(
            message=f"Campos extras proibidos em RpcRequest: {sorted(extra)}",
            parameters={"extra_fields": sorted(extra)},
        )
    missing = _REQUIRED_REQUEST_KEYS - keys
    if missing:
        raise ValidationError(
            message=f"Campos obrigatórios ausentes em RpcRequest: {sorted(missing)}",
            parameters={"missing_fields": sorted(missing)},
        )

    api_version = req_dict["api_version"]
    if not isinstance(api_version, str):
        raise ValidationError("RpcRequest.api_version deve ser string.")
    if api_version != RPC_API_VERSION:
        raise SchemaUnsupportedError(
            message=f"api_version não suportada: {api_version!r} (esperado {RPC_API_VERSION!r}).",
            parameters={"api_version": api_version, "supported": RPC_API_VERSION},
        )

    request_id = req_dict["request_id"]
    if not isinstance(request_id, str) or len(request_id) < 1 or not request_id.strip():
        raise ValidationError("RpcRequest.request_id deve ser string não vazia.")

    project_id = req_dict["project_id"]
    if not isinstance(project_id, str) or len(project_id) < 1 or not project_id.strip():
        raise ValidationError("RpcRequest.project_id deve ser string não vazia.")

    project_revision = req_dict["project_revision"]
    if not _is_non_bool_int(project_revision) or project_revision < 0:
        raise ValidationError(
            f"RpcRequest.project_revision deve ser inteiro >= 0, recebido {project_revision!r}."
        )

    operation = req_dict["operation"]
    if not isinstance(operation, str) or not _OPERATION_RE.fullmatch(operation):
        raise ValidationError(
            message=f"RpcRequest.operation inválido: {operation!r}.",
            parameters={"operation": operation},
        )

    payload_raw = _to_python_native(req_dict["payload"])
    if not isinstance(payload_raw, Mapping):
        raise ValidationError("RpcRequest.payload deve ser um objeto JSON (dict).")

    options_raw = _to_python_native(req_dict["options"])
    if not isinstance(options_raw, Mapping):
        raise ValidationError("RpcRequest.options deve ser um objeto JSON (dict).")

    tp_raw = _to_python_native(req_dict["timeout_policy"])
    if not isinstance(tp_raw, Mapping):
        raise ValidationError("RpcRequest.timeout_policy deve ser um objeto JSON (dict).")
    if "hard_timeout_ms" not in tp_raw:
        raise ValidationError("RpcRequest.timeout_policy exige 'hard_timeout_ms'.")
    hard_ms = tp_raw["hard_timeout_ms"]
    if not _is_non_bool_int(hard_ms) or hard_ms < 1:
        raise ValidationError(
            f"timeout_policy.hard_timeout_ms deve ser inteiro >= 1, recebido {hard_ms!r}."
        )
    if "soft_timeout_ms" in tp_raw:
        soft_ms = tp_raw["soft_timeout_ms"]
        if not _is_non_bool_int(soft_ms) or soft_ms < 1:
            raise ValidationError(
                f"timeout_policy.soft_timeout_ms deve ser inteiro >= 1, recebido {soft_ms!r}."
            )
    if "cancel_on_supersede" in tp_raw and not isinstance(tp_raw["cancel_on_supersede"], bool):
        raise ValidationError("timeout_policy.cancel_on_supersede deve ser booleano.")

    validated = {
        "api_version": api_version,
        "request_id": request_id,
        "project_id": project_id,
        "project_revision": int(project_revision),
        "operation": operation,
        "payload": ensure_json_finite(dict(payload_raw), path="$.payload"),
        "options": ensure_json_finite(dict(options_raw), path="$.options"),
        "timeout_policy": ensure_json_finite(dict(tp_raw), path="$.timeout_policy"),
    }
    return validated, store


# ---------------------------------------------------------------------------
# Helpers de coerção de tensores, referências e modelos
# ---------------------------------------------------------------------------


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


def _lookup_store(store: Any, project_id: str, obj_id: str, revision: int) -> Any:
    if store is None:
        return None

    candidates: list[Any] = []
    if callable(store):
        for args in ((project_id, obj_id, revision), (obj_id, revision), (obj_id,)):
            try:
                found = store(*args)
                if found is not None:
                    candidates.append(found)
                    break
            except TypeError:
                continue
    elif isinstance(store, Mapping):
        for key in (
            (project_id, obj_id, revision),
            (obj_id, revision),
            f"{project_id}:{obj_id}:{revision}",
            f"{obj_id}@{revision}",
            f"{obj_id}:{revision}",
        ):
            if key in store and store[key] is not None:
                candidates.append(store[key])
                break
        if not candidates and project_id in store and isinstance(store[project_id], Mapping):
            proj_bucket = store[project_id]
            if (obj_id, revision) in proj_bucket:
                candidates.append(proj_bucket[(obj_id, revision)])
            elif obj_id in proj_bucket:
                sub = proj_bucket[obj_id]
                if isinstance(sub, Mapping) and revision in sub:
                    candidates.append(sub[revision])
                else:
                    candidates.append(sub)
        if not candidates and obj_id in store and store[obj_id] is not None:
            candidates.append(store[obj_id])
    elif hasattr(store, "get") and callable(store.get):
        for get_args in ((project_id, obj_id, revision), (obj_id, revision), ((obj_id, revision),)):
            try:
                found = store.get(*get_args)
                if found is not None:
                    candidates.append(found)
                    break
            except TypeError:
                continue

    if not candidates:
        return None

    item = _to_python_native(candidates[0])
    if isinstance(item, Mapping) and "value" in item and "kind" not in item:
        item = _to_python_native(item["value"])

    # Valida que revisão do objeto recuperado corresponde exatamente à solicitada
    item_rev = getattr(item, "revision", None)
    if item_rev is None and isinstance(item, Mapping):
        item_rev = item.get("revision")
    if item_rev is not None and _is_non_bool_int(item_rev) and int(item_rev) != revision:
        return None
    return item


def _store_put_object(store: Any, project_id: str, obj: Any) -> None:
    obj_id = getattr(obj, "id", None)
    obj_rev = getattr(obj, "revision", 0)
    if obj_id is None:
        return
    if hasattr(store, "put") and callable(store.put):
        for args in (
            (project_id, obj_id, obj_rev, obj),
            (obj_id, obj_rev, obj),
            ((obj_id, obj_rev), obj),
            (obj,),
        ):
            try:
                store.put(*args)
                return
            except TypeError:
                continue
    elif isinstance(store, dict):
        store[(project_id, obj_id, obj_rev)] = obj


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


def _resolve_from_store_or_inline(
    payload: Mapping[str, Any],
    *,
    inline_keys: tuple[str, ...],
    ref_keys: tuple[str, ...],
    store: Any,
    project_id: str,
) -> Any | None:
    for key in inline_keys:
        if key in payload and payload[key] is not None:
            raw_val = _to_python_native(payload[key])
            if isinstance(raw_val, Mapping) and "kind" not in raw_val and "A" in raw_val:
                return raw_val
            return _restore_canonical_object(raw_val, field_name=key)

    for rkey in ref_keys:
        if rkey in payload and payload[rkey] is not None:
            obj_id, rev = _parse_ref(payload[rkey], field_name=rkey)
            found = _lookup_store(store, project_id, obj_id, rev)
            if found is None:
                raise ValidationError(
                    message=(
                        f"Referência {rkey} (id={obj_id!r}, revision={rev}) não encontrada no store; "
                        "forneça o objeto inline ou registre a revisão solicitada antes da chamada."
                    ),
                    parameters={"ref_field": rkey, "id": obj_id, "revision": rev},
                    next_step="Envie o objeto completo no payload ou registre-o no ModelStore com a mesma revisão.",
                )
            return _restore_canonical_object(found, field_name=rkey)
    return None


def _coerce_array(
    val: Any,
    *,
    name: str,
    ndim: int | None = None,
    shape: tuple[int, ...] | None = None,
    allow_complex: bool = False,
) -> np.ndarray:
    val = _to_python_native(val)
    if isinstance(val, Mapping):
        if "buffer_ref" in val:
            raise ValidationError(
                message=f"Tensor '{name}' referencia buffer_ref={val['buffer_ref']!r} não reidratado.",
                parameters={"field": name, "buffer_ref": val["buffer_ref"]},
            )
        if "shape" in val and ("data" in val or ("real" in val and "imag" in val)):
            target_dtype = None if allow_complex else "float64"
            return tensor_to_array(
                val,
                expected_ndim=ndim,
                expected_shape=shape,
                dtype=target_dtype,
            )
        if allow_complex and "real" in val and "imag" in val:
            arr = pair_to_complex(val)
            if ndim is not None and arr.ndim != ndim:
                raise DimensionMismatchError(f"{name} deve ter {ndim}D, recebido {arr.ndim}D.")
            if shape is not None and arr.shape != shape:
                raise DimensionMismatchError(f"{name} deve ter shape {shape}, recebido {arr.shape}.")
            return arr
        raise ValidationError(f"Estrutura de tensor inválida para '{name}'.")

    return ensure_finite_float64(val, ndim=ndim, shape=shape, name=name)


def _coerce_poles(val: Any, *, name: str = "poles") -> Any:
    val = _to_python_native(val)
    if isinstance(val, Mapping) and "real" in val and "imag" in val:
        return pair_to_complex(val)
    if isinstance(val, list):
        out: list[Any] = []
        for item in val:
            if isinstance(item, Mapping) and "real" in item and "imag" in item:
                out.append(complex(float(item["real"]), float(item["imag"])))
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                out.append(complex(float(item[0]), float(item[1])))
            else:
                out.append(item)
        return out
    return val


def _pick_param(
    payload: Mapping[str, Any],
    options: Mapping[str, Any],
    key: str,
    default: Any = _UNSET,
) -> Any:
    in_p = key in payload and payload[key] is not None
    in_o = key in options and options[key] is not None
    if in_p and in_o:
        if payload[key] != options[key]:
            raise ValidationError(
                message=f"Parâmetro conflitante {key!r} entre payload ({payload[key]!r}) e options ({options[key]!r}).",
                parameters={"parameter": key},
            )
        return payload[key]
    if in_p:
        return payload[key]
    if in_o:
        return options[key]
    return default


def _resolve_omega_arg(payload: Mapping[str, Any], options: Mapping[str, Any]) -> tuple[Any, dict[str, Any]]:
    omega = None
    if "omega" in payload and payload["omega"] is not None:
        omega = _coerce_array(payload["omega"], name="omega", ndim=1)
    kwargs: dict[str, Any] = {}
    n_pts = _pick_param(payload, options, "n_points", _UNSET)
    if n_pts is not _UNSET:
        if not _is_non_bool_int(n_pts) or n_pts < 2:
            raise ValidationError("n_points deve ser inteiro >= 2.")
        kwargs["n_points"] = int(n_pts)
    w_min = payload.get("omega_min", payload.get("w_min", options.get("omega_min", options.get("w_min", _UNSET))))
    w_max = payload.get("omega_max", payload.get("w_max", options.get("omega_max", options.get("w_max", _UNSET))))
    if w_min is not _UNSET and w_min is not None:
        kwargs["omega_min"] = float(w_min)
    if w_max is not _UNSET and w_max is not None:
        kwargs["omega_max"] = float(w_max)
    return omega, kwargs


def _resolve_plant_or_matrices(
    payload: Mapping[str, Any],
    *,
    store: Any,
    project_id: str,
    require_B: bool = False,
) -> tuple[Any, dict[str, Any]]:
    """Retorna `(plant_obj_or_None, raw_matrix_kwargs)` a partir do payload/store."""
    resolved = _resolve_from_store_or_inline(
        payload,
        inline_keys=("plant", "model"),
        ref_keys=("plant_ref", "model_ref"),
        store=store,
        project_id=project_id,
    )
    if resolved is not None:
        if isinstance(resolved, Mapping):
            # Dicionário matricial explícito sem kind canônico
            if "A" not in resolved:
                raise ValidationError("Dicionário de planta requer matriz 'A'.")
            mats: dict[str, Any] = {"A": _coerce_array(resolved["A"], name="A", ndim=2)}
            if "B" in resolved and resolved["B"] is not None:
                mats["B"] = _coerce_array(resolved["B"], name="B", ndim=2)
            elif require_B:
                raise ValidationError("Matriz B é obrigatória para esta operação.")
            if "C" in resolved and resolved["C"] is not None:
                mats["C"] = _coerce_array(resolved["C"], name="C", ndim=2)
            if "D" in resolved and resolved["D"] is not None:
                mats["D"] = _coerce_array(resolved["D"], name="D", ndim=2)
            if "dt" in resolved:
                mats["dt"] = resolved["dt"]
            return None, mats
        return resolved, {}

    if "A" in payload and payload["A"] is not None:
        mats = {"A": _coerce_array(payload["A"], name="A", ndim=2)}
        if "B" in payload and payload["B"] is not None:
            mats["B"] = _coerce_array(payload["B"], name="B", ndim=2)
        elif require_B:
            raise ValidationError("Matriz B é obrigatória para esta operação.")
        if "C" in payload and payload["C"] is not None:
            mats["C"] = _coerce_array(payload["C"], name="C", ndim=2)
        if "D" in payload and payload["D"] is not None:
            mats["D"] = _coerce_array(payload["D"], name="D", ndim=2)
        if "dt" in payload:
            mats["dt"] = payload["dt"]
        return None, mats

    raise ValidationError(
        message="Payload deve fornecer 'plant', 'plant_ref' ou matrizes de estado ('A', ...).",
        next_step="Envie um objeto StateSpace canônico em payload.plant ou registre plant_ref no store.",
    )


def _extract_ss_dims(plant_obj: Any, mats: Mapping[str, Any]) -> tuple[int | None, int | None]:
    if isinstance(plant_obj, StateSpace):
        return plant_obj.n_states, plant_obj.n_inputs
    if "A" in mats:
        A_arr = mats["A"]
        n = int(A_arr.shape[0]) if A_arr.ndim == 2 else None
        B_arr = mats.get("B")
        m = int(B_arr.shape[1]) if (B_arr is not None and B_arr.ndim == 2) else None
        return n, m
    return None, None


# ---------------------------------------------------------------------------
# Handlers por domínio científico
# ---------------------------------------------------------------------------


def _handle_worker_ping(req: dict[str, Any], store: Any) -> dict[str, Any]:
    del store
    prov = build_provenance("worker.ping")
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="success",
        result={
            "pong": True,
            "runtime": "python",
            "api_version": RPC_API_VERSION,
            "supported_operations": sorted(SUPPORTED_OPERATIONS),
        },
        assumptions={"dispatcher": "control_lab.core.rpc"},
        diagnostics={},
        provenance=prov,
        warnings=[],
        error=None,
        fallback_algorithm="worker.ping",
    )


def _handle_capabilities(req: dict[str, Any], store: Any) -> dict[str, Any]:
    del store
    from control_lab.optimization.backends.capabilities import describe_solver_capabilities

    opt_caps = describe_solver_capabilities("all")
    prov = build_provenance("core.capabilities")
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="success",
        result={
            "api_version": RPC_API_VERSION,
            "lib_versions": default_lib_versions(),
            "supported_operations": sorted(SUPPORTED_OPERATIONS),
            "optimization_backends": opt_caps,
        },
        assumptions={"runtime": "python"},
        diagnostics={},
        provenance=prov,
        warnings=[],
        error=None,
        fallback_algorithm="core.capabilities",
    )


def _handle_core_reuse_model(req: dict[str, Any], store: Any) -> dict[str, Any]:
    """RPC 1.0 additive operation; model reuse result contract is version 1.0.0.

    Python stores must be explicitly project-bucketed or keyed by
    project/id/revision. A store never falls back to another project or an
    unscoped entry; resolver callables must accept all three identity arguments.
    The JS Worker currently materializes only plant_ref; callers must send model
    inline unless an explicit Python store is provided to dispatch.
    """
    from .model_reuse import reuse_model

    payload = req["payload"]
    if set(payload) - {"model", "model_ref", "target_kind"}:
        raise ValidationError("core.reuse_model aceita apenas model/model_ref e target_kind; dt e identidade não podem ser sobrescritos.")
    if req["options"]:
        raise ValidationError("core.reuse_model versão 1.0.0 exige options vazio.")
    if ("model" in payload) == ("model_ref" in payload):
        raise ValidationError("Forneça exatamente um de model ou model_ref.")
    if "model" in payload:
        source = _restore_canonical_object(payload["model"], field_name="model")
    else:
        ref = payload["model_ref"]
        obj_id, revision = _parse_ref(ref, field_name="model_ref")
        if set(ref) != {"id", "revision"}:
            raise ValidationError("model_ref contém campos desconhecidos.")
        if store is None:
            raise ValidationError(
                "model_ref exige store Python explícito; a ponte Worker atual não reidrata model_ref. Envie o modelo canônico inline.",
                next_step="Materialize a revisão requerida no cliente e envie payload.model, ou forneça store a dispatch em CPython.",
            )
        found = None
        if isinstance(store, Mapping):
            def project_bucket(value: Any) -> bool:
                return isinstance(value, Mapping) and "kind" not in value and "value" not in value

            has_project_keys = any(isinstance(key, tuple) and len(key) == 3 for key in store)
            has_buckets = any(project_bucket(value) for value in store.values())
            if has_project_keys:
                found = store.get((req["project_id"], obj_id, revision))
            elif has_buckets:
                bucket = store.get(req["project_id"])
                if project_bucket(bucket):
                    found = _lookup_store({req["project_id"]: bucket}, req["project_id"], obj_id, revision)
            else:
                raise ValidationError("core.reuse_model exige store com escopo explícito de projeto; use chave (project_id, id, revision) ou bucket por project_id.")
        else:
            resolver = store if callable(store) else getattr(store, "get", None)
            if not callable(resolver):
                raise ValidationError("store deve ser Mapping ou resolver(project_id, id, revision).")
            try:
                found = resolver(req["project_id"], obj_id, revision)
            except TypeError as exc:
                raise ValidationError("Resolver do store exige project_id, id e revision explícitos.") from exc
        if isinstance(found, Mapping) and "value" in found and "kind" not in found:
            found = found["value"]
        if found is None:
            raise ValidationError("model_ref não encontrado no projeto e revisão solicitados.")
        source = _restore_canonical_object(found, field_name="model_ref")
        if source.id != obj_id or source.revision != revision:
            raise ValidationError("model_ref diverge da identidade/revisão do objeto armazenado.")
    res = reuse_model(source, target_kind=payload.get("target_kind", "native"))
    return _result_to_rpc_response(
        res, request_id=req["request_id"], project_id=req["project_id"],
        project_revision=req["project_revision"], fallback_algorithm="core.reuse_model",
    )


def _handle_compose_pdc_observer(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from .composite import SEPARATION_WARNING, compose_pdc_observer_controller

    payload = req["payload"]
    if set(payload) - {"pdc", "pdc_ref", "observer", "observer_ref"} or req["options"]:
        raise ValidationError("core.compose_pdc_observer aceita apenas pdc/pdc_ref, observer/observer_ref e options vazio.")

    def resolve(name: str) -> Any:
        ref_key = f"{name}_ref"
        if (name in payload) == (ref_key in payload):
            raise ValidationError(f"Forneça exatamente um de {name} ou {ref_key}.")
        if name in payload:
            return _restore_canonical_object(payload[name], field_name=name)
        ref = payload[ref_key]
        ident, revision = _parse_ref(ref, field_name=ref_key)
        if set(ref) != {"id", "revision"}:
            raise ValidationError(f"{ref_key} contém campos desconhecidos.")
        project = req["project_id"]
        if isinstance(store, Mapping):
            found = store.get((project, ident, revision))
            if found is None and isinstance(store.get(project), Mapping):
                found = _lookup_store({project: store[project]}, project, ident, revision)
        else:
            resolver = store if callable(store) else getattr(store, "get", None)
            found = None
            if callable(resolver):
                try:
                    found = resolver(project, ident, revision)
                except TypeError as exc:
                    raise ValidationError("Resolver exige o escopo (project_id, id, revision).") from exc
        if isinstance(found, Mapping) and "value" in found and "kind" not in found:
            found = found["value"]
        if found is None:
            raise ValidationError(f"{ref_key} não encontrado no projeto e revisão solicitados.")
        obj = _restore_canonical_object(found, field_name=ref_key)
        if obj.id != ident or obj.revision != revision:
            raise ValidationError(f"{ref_key} diverge da identidade canônica.")
        return obj

    pdc = resolve("pdc")
    observer = resolve("observer")
    result = compose_pdc_observer_controller(pdc, observer)
    return _build_rpc_response(
        request_id=req["request_id"], project_id=req["project_id"], project_revision=req["project_revision"],
        status="warning", result={"controller": result.to_dict(), "separation_warning": SEPARATION_WARNING},
        assumptions={"nominal_only": True}, diagnostics={"closed_loop_verified": False},
        provenance=result.provenance, warnings=[SEPARATION_WARNING], error=None,
        fallback_algorithm="core.compose_pdc_observer",
    )


def _handle_core_nonlinear_controller(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from .composite import SEPARATION_WARNING

    payload, operation = req["payload"], req["operation"]
    if req["options"]:
        raise ValidationError("A operação de controle não linear exige options vazio.")
    if operation == "core.compose_nonlinear_pdc_observer":
        if set(payload) != {"plant", "pdc", "observer"}:
            raise ValidationError("Forneça os DTOs canônicos inline plant, pdc e observer.")
        objects = tuple(_restore_canonical_object(payload[k], field_name=k) for k in ("plant", "pdc", "observer"))
        ctrl = NonlinearDynamicController(*objects)
        value = {"controller": ctrl.to_dict(), "separation_warning": SEPARATION_WARNING}
    else:
        if set(payload) != {"controller", "x_hat", "y"}:
            raise ValidationError("A avaliação exige controller, x_hat e y.")
        ctrl = _restore_canonical_object(payload["controller"], field_name="controller")
        if not isinstance(ctrl, NonlinearDynamicController):
            raise ValidationError("A avaliação exige um NonlinearDynamicController.")
        value = ctrl.evaluate(
            _coerce_array(payload["x_hat"], name="x_hat", ndim=1),
            _coerce_array(payload["y"], name="y", ndim=1),
        )
    return _build_rpc_response(
        request_id=req["request_id"], project_id=req["project_id"], project_revision=req["project_revision"],
        status="warning", result=value, assumptions={"closed_loop_verified": False}, diagnostics={},
        provenance=ctrl.provenance, warnings=[SEPARATION_WARNING], error=None, fallback_algorithm=operation,
    )


def _handle_core_interconnect(req: dict[str, Any], store: Any) -> dict[str, Any]:
    payload = req["payload"]
    plant = _resolve_from_store_or_inline(
        payload,
        inline_keys=("plant",),
        ref_keys=("plant_ref",),
        store=store,
        project_id=req["project_id"],
    )
    controller = _resolve_from_store_or_inline(
        payload,
        inline_keys=("controller",),
        ref_keys=("controller_ref",),
        store=store,
        project_id=req["project_id"],
    )
    if plant is None or controller is None:
        raise ValidationError("Operação de interconexão exige 'plant' e 'controller' (ou *_ref).")

    sign_conv = payload.get("sign_convention", payload.get("feedback_sign"))
    wiring = payload.get("wiring")
    premise_estimator = payload.get("premise_estimator")

    if req["operation"] == "core.validate_interconnection":
        res = validate_interconnection(
            plant,
            controller,
            wiring=wiring,
            sign_convention=sign_conv,
            premise_estimator=premise_estimator,
            raise_on_error=False,
        )
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm="core.validate_interconnection",
        )

    closed_loop = interconnect(
        plant,
        controller,
        wiring=wiring,
        sign_convention=sign_conv,
        premise_estimator=premise_estimator,
    )
    prov = build_provenance(
        "core.interconnect",
        model_revision=getattr(plant, "revision", None),
    )
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="success",
        result={"closed_loop": closed_loop.to_dict()},
        assumptions={"sign_convention": closed_loop.feedback_sign if hasattr(closed_loop, "feedback_sign") else sign_conv},
        diagnostics={},
        provenance=prov,
        warnings=[],
        error=None,
        fallback_algorithm="core.interconnect",
    )


def _handle_statespace_design_lqr(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.statespace import design_lqr, simulate_lti

    payload = req["payload"]
    options = req["options"]

    plant_obj, mats = _resolve_plant_or_matrices(
        payload,
        store=store,
        project_id=req["project_id"],
        require_B=True,
    )
    n_dim, m_dim = _extract_ss_dims(plant_obj, mats)

    if "Q" in payload and payload["Q"] is not None:
        Q_arr = _coerce_array(payload["Q"], name="Q", ndim=2)
    elif "q_scale" in payload and payload["q_scale"] is not None and n_dim is not None:
        q_scale = float(payload["q_scale"])
        if not np.isfinite(q_scale) or q_scale <= 0.0:
            raise ValidationError("q_scale deve ser número real positivo finito.")
        Q_arr = q_scale * np.eye(n_dim, dtype=np.float64)
    else:
        raise ValidationError("Matriz Q (ou q_scale com planta StateSpace) é obrigatória para design_lqr.")

    if "R" in payload and payload["R"] is not None:
        R_arr = _coerce_array(payload["R"], name="R", ndim=2)
    elif "r_scale" in payload and payload["r_scale"] is not None and m_dim is not None:
        r_scale = float(payload["r_scale"])
        if not np.isfinite(r_scale) or r_scale <= 0.0:
            raise ValidationError("r_scale deve ser número real positivo finito.")
        R_arr = r_scale * np.eye(m_dim, dtype=np.float64)
    else:
        raise ValidationError("Matriz R (ou r_scale com planta StateSpace) é obrigatória para design_lqr.")

    x0_arr = None
    if "x0" in payload and payload["x0"] is not None:
        x0_arr = _coerce_array(payload["x0"], name="x0")

    feedback_sign = _pick_param(payload, options, "feedback_sign", "negative")
    method = _pick_param(payload, options, "method", None)
    tol = _pick_param(payload, options, "tol", None)
    reference_map = payload.get("reference_map")
    if isinstance(reference_map, Mapping) and "shape" in reference_map and "data" in reference_map:
        reference_map = _coerce_array(reference_map, name="reference_map", ndim=2)

    if plant_obj is not None:
        res = design_lqr(
            plant=plant_obj,
            Q=Q_arr,
            R=R_arr,
            x0=x0_arr,
            feedback_sign=feedback_sign,
            reference_map=reference_map,
            method=method,
            tol=tol,
            raise_on_error=False,
        )
    else:
        kwargs: dict[str, Any] = {
            "A": mats["A"],
            "B": mats["B"],
            "Q": Q_arr,
            "R": R_arr,
            "x0": x0_arr,
            "feedback_sign": feedback_sign,
            "reference_map": reference_map,
            "method": method,
            "tol": tol,
            "raise_on_error": False,
        }
        if "dt" in mats:
            kwargs["dt"] = mats["dt"]
        res = design_lqr(**kwargs)

    if res.status == "failure":
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm="scipy.linalg.solve_continuous_are",
        )

    data_out = dict(res.data or {})
    compute_tr = bool(_pick_param(payload, options, "compute_time_response", False))
    if compute_tr and isinstance(plant_obj, StateSpace) and "closed_loop" in data_out:
        cl_ss = StateSpace.from_dict(data_out["closed_loop"])
        K_lqr = tensor_to_array(data_out["K_lqr"], expected_ndim=2, dtype="float64")
        n = plant_obj.n_states
        if "t" in payload and payload["t"] is not None:
            t_grid = _coerce_array(payload["t"], name="t", ndim=1)
        elif plant_obj.dt is None:
            t_final = float(_pick_param(payload, options, "t_final", 5.0))
            n_steps = int(_pick_param(payload, options, "n_steps", 101))
            if not np.isfinite(t_final) or t_final <= 0.0 or n_steps < 2:
                raise ValidationError("t_final > 0 e n_steps >= 2 são obrigatórios para resposta temporal.")
            t_grid = np.linspace(0.0, t_final, n_steps, dtype=np.float64)
        else:
            n_steps = int(_pick_param(payload, options, "n_steps", 51))
            if n_steps < 2:
                raise ValidationError("n_steps deve ser >= 2 para resposta temporal discreta.")
            t_grid = np.arange(n_steps, dtype=np.float64) * float(plant_obj.dt)

        if x0_arr is not None:
            x0_sim = x0_arr.reshape((n,))
        else:
            x0_sim = np.zeros((n,), dtype=np.float64)
            if n > 0:
                x0_sim[0] = 1.0

        sim_res = simulate_lti(cl_ss, t_grid, u=None, x0=x0_sim, raise_on_error=False)
        if sim_res.status in ("success", "warning") and sim_res.data is not None:
            t_sim = tensor_to_array(sim_res.data["t"], expected_ndim=1, dtype="float64")
            x_sim = tensor_to_array(sim_res.data["x"], expected_ndim=2, dtype="float64")
            y_sim = tensor_to_array(sim_res.data["y"], expected_ndim=2, dtype="float64")
            u_sim = x_sim @ (-K_lqr.T)
            data_out["time_response"] = {
                "t": t_sim.tolist(),
                "x": x_sim.tolist(),
                "u": u_sim.tolist(),
                "y": y_sim.tolist(),
                "state_names": list(plant_obj.state_names),
                "input_names": list(plant_obj.input_names),
                "output_names": list(plant_obj.output_names),
            }

    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status=res.status,
        result=data_out,
        assumptions=res.assumptions,
        diagnostics=res.diagnostics,
        provenance=res.provenance,
        warnings=res.warnings,
        error=res.error,
        fallback_algorithm="scipy.linalg.solve_continuous_are",
    )


def _handle_statespace_design_lqi(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.statespace import design_lqi

    payload = req["payload"]
    options = req["options"]
    plant_obj, _ = _resolve_plant_or_matrices(payload, store=store, project_id=req["project_id"])
    if not isinstance(plant_obj, StateSpace):
        raise UnsupportedModelError("design_lqi exige modelo StateSpace canônico.")
    if "Q" not in payload or "R" not in payload:
        raise ValidationError("design_lqi exige matrizes 'Q' e 'R'.")
    Q_arr = _coerce_array(payload["Q"], name="Q", ndim=2)
    R_arr = _coerce_array(payload["R"], name="R", ndim=2)
    Q_i_arr = _coerce_array(payload["Q_i"], name="Q_i", ndim=2) if payload.get("Q_i") is not None else None
    x0_arr = _coerce_array(payload["x0"], name="x0") if payload.get("x0") is not None else None
    xi0_arr = _coerce_array(payload["xi0"], name="xi0") if payload.get("xi0") is not None else None
    res = design_lqi(
        plant_obj,
        Q_arr,
        R_arr,
        Q_i=Q_i_arr,
        output_indices=payload.get("output_indices"),
        x0=x0_arr,
        xi0=xi0_arr,
        feedback_sign=_pick_param(payload, options, "feedback_sign", "negative"),
        integral_dt_scaled=bool(payload.get("integral_dt_scaled", True)),
        tol=_pick_param(payload, options, "tol", None),
        raise_on_error=False,
    )
    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm="statespace.design_lqi",
    )


def _handle_statespace_pole_placement(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.statespace import design_observer, design_pole_placement

    payload = req["payload"]
    options = req["options"]
    is_observer = req["operation"] == "statespace.design_observer"
    plant_obj, mats = _resolve_plant_or_matrices(
        payload,
        store=store,
        project_id=req["project_id"],
        require_B=not is_observer,
    )
    if "poles" not in payload or payload["poles"] is None:
        raise ValidationError("Operação de alocação de polos exige 'poles'.")
    poles = _coerce_poles(payload["poles"])
    method = _pick_param(payload, options, "method", "YT")
    tol = _pick_param(payload, options, "tol", None)

    if is_observer:
        if plant_obj is not None:
            res = design_observer(plant_obj, poles=poles, method=method, tol=tol, raise_on_error=False)
        else:
            if "C" not in mats:
                raise ValidationError("design_observer com matrizes exige 'A' e 'C'.")
            res = design_observer(
                mats["A"],
                C_or_poles=mats["C"],
                poles=poles,
                method=method,
                dt=mats.get("dt"),
                tol=tol,
                raise_on_error=False,
            )
        alg = "statespace.design_observer"
    else:
        fb_sign = _pick_param(payload, options, "feedback_sign", "negative")
        ref_map = payload.get("reference_map")
        if plant_obj is not None:
            res = design_pole_placement(
                plant_obj,
                poles=poles,
                feedback_sign=fb_sign,
                reference_map=ref_map,
                method=method,
                tol=tol,
                raise_on_error=False,
            )
        else:
            res = design_pole_placement(
                mats["A"],
                B_or_poles=mats["B"],
                poles=poles,
                feedback_sign=fb_sign,
                reference_map=ref_map,
                method=method,
                dt=mats.get("dt"),
                tol=tol,
                raise_on_error=False,
            )
        alg = "statespace.design_pole_placement"

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=alg,
    )


def _handle_statespace_kalman_lqg(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.statespace import design_kalman, design_lqg

    payload = req["payload"]
    options = req["options"]
    plant_obj, mats = _resolve_plant_or_matrices(payload, store=store, project_id=req["project_id"])
    tol = _pick_param(payload, options, "tol", None)
    if "Qn" not in payload or "Rn" not in payload:
        raise ValidationError("Operação Kalman/LQG exige covariâncias 'Qn' e 'Rn'.")
    Qn_arr = _coerce_array(payload["Qn"], name="Qn", ndim=2)
    Rn_arr = _coerce_array(payload["Rn"], name="Rn", ndim=2)
    G_arr = _coerce_array(payload["G"], name="G", ndim=2) if payload.get("G") is not None else None

    if req["operation"] == "statespace.design_kalman":
        if plant_obj is not None:
            res = design_kalman(
                plant=plant_obj,
                Qn=Qn_arr,
                Rn=Rn_arr,
                G=G_arr,
                tol=tol,
                raise_on_error=False,
            )
        else:
            if "C" not in mats:
                raise ValidationError("design_kalman com matrizes exige 'A' e 'C'.")
            kwargs: dict[str, Any] = {
                "A": mats["A"],
                "C": mats["C"],
                "Qn": Qn_arr,
                "Rn": Rn_arr,
                "G": G_arr,
                "tol": tol,
                "raise_on_error": False,
            }
            if "dt" in mats:
                kwargs["dt"] = mats["dt"]
            res = design_kalman(**kwargs)
        alg = "statespace.design_kalman"
    else:
        if not isinstance(plant_obj, StateSpace):
            raise UnsupportedModelError("design_lqg exige modelo StateSpace canônico.")
        if "Q" not in payload or "R" not in payload:
            raise ValidationError("design_lqg exige matrizes de peso 'Q' e 'R'.")
        Q_arr = _coerce_array(payload["Q"], name="Q", ndim=2)
        R_arr = _coerce_array(payload["R"], name="R", ndim=2)
        x0_init = (
            _coerce_array(payload["initial_state"], name="initial_state")
            if payload.get("initial_state") is not None
            else None
        )
        res = design_lqg(
            plant_obj,
            Q_arr,
            R_arr,
            Qn_arr,
            Rn_arr,
            G=G_arr,
            feedback_sign=_pick_param(payload, options, "feedback_sign", "negative"),
            initial_state=x0_init,
            tol=tol,
            raise_on_error=False,
        )
        alg = "statespace.design_lqg"

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=alg,
    )


def _handle_statespace_analysis(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.statespace import analyze, check_pbh, gramians

    payload = req["payload"]
    options = req["options"]
    plant_obj, mats = _resolve_plant_or_matrices(payload, store=store, project_id=req["project_id"])
    tol = _pick_param(payload, options, "tol", None)
    stab_tol = _pick_param(payload, options, "stab_tol", None)
    op = req["operation"]

    if op == "statespace.analyze":
        comp_gram = bool(_pick_param(payload, options, "compute_gramians", True))
        if plant_obj is not None:
            res = analyze(
                plant_obj,
                tol=tol,
                stab_tol=stab_tol,
                compute_gramians=comp_gram,
                raise_on_error=False,
            )
        else:
            res = analyze(
                mats["A"],
                B=mats.get("B"),
                C=mats.get("C"),
                D=mats.get("D"),
                dt=mats.get("dt"),
                tol=tol,
                stab_tol=stab_tol,
                compute_gramians=comp_gram,
                raise_on_error=False,
            )
    elif op == "statespace.check_pbh":
        if plant_obj is not None:
            res = check_pbh(plant_obj, tol=tol, stab_tol=stab_tol, raise_on_error=False)
        else:
            res = check_pbh(
                mats["A"],
                B=mats.get("B"),
                C=mats.get("C"),
                dt=mats.get("dt"),
                tol=tol,
                stab_tol=stab_tol,
                raise_on_error=False,
            )
    else:  # statespace.gramians
        kind = str(_pick_param(payload, options, "kind", "both"))
        if plant_obj is not None:
            res = gramians(plant_obj, kind=kind, tol=tol, raise_on_error=False)
        else:
            res = gramians(
                mats["A"],
                B=mats.get("B"),
                C=mats.get("C"),
                kind=kind,
                dt=mats.get("dt"),
                tol=tol,
                raise_on_error=False,
            )

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=op,
    )


def _handle_statespace_equations(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.statespace import solve_care, solve_dare, solve_lyapunov, solve_sylvester

    payload = req["payload"]
    options = req["options"]
    op = req["operation"]
    tol = _pick_param(payload, options, "tol", None)

    if op == "statespace.solve_sylvester":
        for key in ("A", "B", "Q"):
            if key not in payload or payload[key] is None:
                raise ValidationError(f"solve_sylvester exige matriz '{key}'.")
        res = solve_sylvester(
            _coerce_array(payload["A"], name="A", ndim=2),
            _coerce_array(payload["B"], name="B", ndim=2),
            _coerce_array(payload["Q"], name="Q", ndim=2),
            add_q=bool(payload.get("add_q", False)),
            tol=tol,
            raise_on_error=False,
        )
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm="scipy.linalg.solve_sylvester",
        )

    if op == "statespace.solve_lyapunov":
        plant_obj, mats = _resolve_plant_or_matrices(payload, store=store, project_id=req["project_id"])
        if "Q" not in payload or payload["Q"] is None:
            raise ValidationError("solve_lyapunov exige matriz 'Q'.")
        Q_arr = _coerce_array(payload["Q"], name="Q", ndim=2)
        domain = _pick_param(payload, options, "domain", None)
        require_sym = bool(_pick_param(payload, options, "require_symmetric", True))
        if plant_obj is not None:
            res = solve_lyapunov(
                plant_obj,
                Q_arr,
                domain=domain,
                require_symmetric=require_sym,
                tol=tol,
                raise_on_error=False,
            )
        else:
            res = solve_lyapunov(
                mats["A"],
                Q_arr,
                domain=domain,
                dt=mats.get("dt"),
                require_symmetric=require_sym,
                tol=tol,
                raise_on_error=False,
            )
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm="statespace.solve_lyapunov",
        )

    # CARE / DARE
    plant_obj, mats = _resolve_plant_or_matrices(
        payload,
        store=store,
        project_id=req["project_id"],
        require_B=True,
    )
    if "Q" not in payload or "R" not in payload:
        raise ValidationError(f"{op} exige matrizes 'Q' e 'R'.")
    Q_arr = _coerce_array(payload["Q"], name="Q", ndim=2)
    R_arr = _coerce_array(payload["R"], name="R", ndim=2)
    x0_arr = _coerce_array(payload["x0"], name="x0") if payload.get("x0") is not None else None
    check_hyp = bool(_pick_param(payload, options, "check_hypotheses", True))
    solver_fn = solve_care if op == "statespace.solve_care" else solve_dare

    if plant_obj is not None:
        res = solver_fn(
            plant=plant_obj,
            Q=Q_arr,
            R=R_arr,
            x0=x0_arr,
            tol=tol,
            check_hypotheses=check_hyp,
            raise_on_error=False,
        )
    else:
        kwargs: dict[str, Any] = {
            "A": mats["A"],
            "B": mats["B"],
            "Q": Q_arr,
            "R": R_arr,
            "x0": x0_arr,
            "tol": tol,
            "check_hypotheses": check_hyp,
            "raise_on_error": False,
        }
        if "dt" in mats:
            kwargs["dt"] = mats["dt"]
        res = solver_fn(**kwargs)

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=op,
    )


def _handle_build_experiment_pi(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.statespace.experiment import build_experiment_pi

    payload = req["payload"]
    if set(payload) != {"kp", "ki", "dt"} or req["options"]:
        raise ValidationError("A construção de P/PI requer kp, ki, dt (nulo ou Ts) e options vazio.")
    controller = build_experiment_pi(payload["kp"], payload["ki"], payload["dt"])
    return _build_rpc_response(
        request_id=req["request_id"], project_id=req["project_id"],
        project_revision=req["project_revision"], status="success",
        result={"controller": controller.to_dict()}, assumptions={"feedback": "negative_unity"},
        diagnostics=None, provenance=None, warnings=None, error=None,
        fallback_algorithm=req["operation"],
    )


def _experiment_store_object(store: Any, project_id: str, key: RefKey) -> Any:
    _, obj_id, revision = key
    if isinstance(store, Mapping):
        # Unlike older operations, never resolve an unscoped global object by ID.
        for scoped_key in ((project_id, *key), (project_id, obj_id, revision)):
            if scoped_key in store:
                return store[scoped_key]
        bucket = store.get(project_id)
        if isinstance(bucket, Mapping):
            return bucket[key] if key in bucket else bucket.get((obj_id, revision))
        return None
    resolver = store if callable(store) else getattr(store, "get", None)
    if callable(resolver):
        try:
            return resolver(project_id, obj_id, revision)
        except TypeError as exc:
            raise ValidationError("Resolver requer project_id, id e revision explícitos.") from exc
    return None


def _experiment_assets(
    payload: Mapping[str, Any], definition: ExperimentDefinition, store: Any, project_id: str,
) -> tuple[dict[RefKey, ExperimentPlant], dict[tuple[str, int], DynamicController]]:
    deps = definition.dependency_keys()
    plants: dict[RefKey, ExperimentPlant] = {}
    ctrls: dict[tuple[str, int], DynamicController] = {}
    fields: tuple[tuple[str, tuple[str, ...], tuple[type, ...]], ...] = (
        ("plants", EXPERIMENT_PLANT_KINDS, (StateSpace, TransferFunction)),
        ("controllers", ("DynamicController",), (DynamicController,)),
    )
    for field, kinds, classes in fields:
        required = {key for key in deps if key[0] in kinds}
        if field in payload:
            values = payload[field]
            if not isinstance(values, list) or len(values) != len(required):
                raise ValidationError(f"{field} deve incluir todas e somente as revisões do ensaio.")
        else:
            values = [_experiment_store_object(store, project_id, key) for key in sorted(required)]
        found: set[RefKey] = set()
        for raw in values:
            if isinstance(raw, Mapping) and "value" in raw and "kind" not in raw:
                raw = raw["value"]
            obj = _restore_canonical_object(raw, field_name=field)
            if not isinstance(obj, classes):
                raise ValidationError(f"{field} só aceita objetos {' ou '.join(kinds)}.")
            key = experiment_object_key(obj)
            if key not in required or key in found:
                raise ValidationError(f"{field}: revisão ausente, incorreta ou ambígua: {key!r}.")
            found.add(key)
            if isinstance(obj, (StateSpace, TransferFunction)):
                plants[key] = obj
            elif isinstance(obj, DynamicController):
                ctrls[(obj.id, obj.revision)] = obj
        if found != required:
            raise ValidationError(f"As dependências de {field} não estão completas.")
    return plants, ctrls


def _handle_run_experiment(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from importlib.metadata import PackageNotFoundError, version
    from uuid import uuid4

    from control_lab.statespace.experiment import run_experiment

    payload = req["payload"]
    if "experiment" not in payload or set(payload) - {"experiment", "plants", "controllers"} or req["options"]:
        raise ValidationError("O ensaio requer experiment e revisões exatas de plants e controllers.")
    raw = payload["experiment"]
    if not isinstance(raw, Mapping):
        raise ValidationError("experiment deve ser ExperimentDefinition canônico.")
    definition = ExperimentDefinition.from_dict(raw)
    config = definition.to_dict()
    continuous = config.get("time_domain") == "continuous"
    plants, ctrls = _experiment_assets(payload, definition, store, req["project_id"])
    engine_out = run_experiment(config, plants, ctrls)
    has_transfer_function = any(isinstance(p, TransferFunction) for p in plants.values())
    experiment_version = "1.2.0" if has_transfer_function else "1.1.0" if continuous else "1.0.0"
    try:
        app_version = version("control-lab")
    except PackageNotFoundError:
        app_version = "1.0.0"
    result = ExperimentResult.from_dict({
        "kind": "ExperimentResult",
        "schema_version": EXPERIMENT_SCHEMA_VERSION,
        "id": f"experiment-run-{uuid4().hex}",
        "revision": 0,
        "definition_ref": {"kind": definition.kind, "id": definition.id, "revision": definition.revision},
        "engine_version": f"control-lab {app_version} / experiment {experiment_version}",
        "metrics_version": config["metrics_version"],
        "provenance": build_provenance(req["operation"], model_revision=definition.revision).to_dict(),
        "cells": engine_out["cells"],
    })
    result.validate_for_definition(definition)
    cells = result.to_dict()["cells"]
    failures = sum(cell["status"] == "failure" for cell in cells)
    return _build_rpc_response(
        request_id=req["request_id"], project_id=req["project_id"],
        project_revision=req["project_revision"], status="warning" if failures else "success",
        result={"experiment": config, "result": result.to_dict()},
        assumptions={
            "feedback": "negative_unity",
            "profile": "continuous_siso" if continuous else "discrete_siso",
            **({"dt_role": "output_grid_seconds"} if continuous else {}),
        },
        diagnostics={"failed_cells": failures, "total_cells": len(cells)},
        provenance=None, warnings=["Há células sem resultado no ensaio."] if failures else None,
        error=None, fallback_algorithm=req["operation"],
    )


def _phase17_object(
    payload: Mapping[str, Any],
    field: str,
    kinds: tuple[str, ...],
    store: Any,
    project_id: str,
    *,
    required: bool = True,
) -> Any:
    """Resolve one canonical value or an exact same-project identity and revision."""
    ref_field = f"{field}_ref"
    if field in payload and ref_field in payload:
        raise ValidationError(f"Forneça somente {field} ou {ref_field}, não ambos.")
    if field not in payload and ref_field not in payload:
        if required:
            raise ValidationError(f"Forneça {field} ou {ref_field}.")
        return None
    if field in payload:
        obj = _restore_canonical_object(payload[field], field_name=field)
    else:
        ref = payload[ref_field]
        if not isinstance(ref, Mapping) or set(ref) not in ({"id", "revision"}, {"kind", "id", "revision"}):
            raise ValidationError(f"{ref_field} deve conter id, revision e opcionalmente kind.")
        obj_id, revision = _parse_ref(ref, field_name=ref_field)
        if revision > 2**53 - 1:
            raise ValidationError(f"{ref_field}.revision excede o limite de inteiros seguros.")
        if "kind" in ref and ref["kind"] not in kinds:
            raise UnsupportedModelError(f"{ref_field} não aponta a um tipo aceito.")
        raw = _experiment_store_object(store, project_id, (ref.get("kind", kinds[0]), obj_id, revision))
        raw = _to_python_native(raw)
        if isinstance(raw, Mapping) and "value" in raw and "kind" not in raw:
            raw = raw["value"]
        if raw is None:
            raise ValidationError(
                f"{ref_field} (id={obj_id!r}, revision={revision}) não encontrado no projeto."
            )
        obj = _restore_canonical_object(raw, field_name=ref_field)
        if (obj.id, obj.revision) != (obj_id, revision) or (
            "kind" in ref and obj.kind != ref["kind"]
        ):
            raise ValidationError(f"{ref_field} diverge da identidade, revisão ou tipo armazenado.")
    if obj.kind not in kinds:
        raise UnsupportedModelError(f"{field}: tipo {obj.kind!r} não aceito.")
    return obj


def _phase17_export_descriptor(
    descriptor: Mapping[str, Any], plant: Any, controller: Any,
) -> dict[str, Any]:
    exportable = (
        isinstance(plant, StateSpace)
        and isinstance(controller, DynamicController)
        and plant.dt is None and controller.dt is None and plant.n_states > 0
        and (plant.n_inputs, plant.n_outputs, controller.n_inputs, controller.n_outputs) == (1, 1, 1, 1)
        and float(plant.D[0, 0]) == 0.0
        and descriptor["scheme"] == "error_feedback"
        and descriptor["feedback_sign"] == "negative"
        and descriptor["simulatable"] is True
    )
    return {
        **descriptor,
        "exportable": exportable,
        "export_reason": None if exportable else (
            "A exportação desta malha exige StateSpace contínuo SISO estritamente próprio, "
            "realimentação negativa por erro e controlador dinâmico SISO compatível."
        ),
    }


def _phase17_export_loop(
    plant: StateSpace, controller: DynamicController, kwargs: Mapping[str, Any],
) -> Result:
    from control_lab.io.pvm import DEFAULT_MAX_PVM_BYTES, export_pvm
    from control_lab.statespace.phase17_loop import inspect_closed_loop, simulate_closed_loop

    inspected = inspect_closed_loop(plant, controller, feedback_sign=kwargs.get("feedback_sign"))
    descriptor = _phase17_export_descriptor(inspected, plant, controller)
    if not descriptor["exportable"]:
        raise UnsupportedModelError(descriptor["export_reason"])

    # Reuse F2's interpretation and validation of the exact snapshot and input.
    # The solver below belongs to the generated external simulation only; no
    # code from the generated graph or an imported file is executed here.
    trajectory = simulate_closed_loop(plant, controller, **kwargs)
    time, signals = trajectory["time"], trajectory["signals"]
    horizon = time[-1]
    n_steps = len(time) - 1
    plant_x0 = signals["x"][0]
    ctrl_x0 = signals["controller_state"][0] if controller.n_states else []
    reference = signals["r"][0]
    scenario = {
        "x0": plant_x0,
        "controller_x0": ctrl_x0,
        "reference": reference,
        "horizon": horizon,
        "n_steps": n_steps,
        "dt": horizon / n_steps,
        "solver": "RK4",
        "adaptive": False,
    }
    # The generic exporter reads controller.initial_state. An override is local
    # to the scenario (not registered as a different revision in the project).
    controller_data = controller.to_dict()
    controller_data["initial_state"] = array_to_tensor(np.asarray(ctrl_x0, dtype=np.float64))
    export_controller = DynamicController.from_dict(controller_data)
    result = export_pvm(
        plant, export_controller,
        scenario={
            "x0": plant_x0,
            "reference": {"type": "step", "value": reference},
            "sign_convention": descriptor["feedback_sign"],
            "simulationSettings": {
                "duration": horizon,
                "dt": scenario["dt"],
                "solver": scenario["solver"],
                "adaptive": scenario["adaptive"],
            },
        },
        name="ControlLab_Phase17_ClosedLoop",
        raise_on_error=True,
    )
    assert result.data is not None
    raw = result.data["pvm_json"].encode("utf-8")
    if len(raw) > DEFAULT_MAX_PVM_BYTES:
        raise ResourceLimitError(f"O arquivo .pvm ultrapassa {DEFAULT_MAX_PVM_BYTES} bytes.")
    return replace(result, data={
        "bytes_base64": base64.b64encode(raw).decode("ascii"),
        "size_bytes": len(raw),
        "media_type": "application/json",
        "sha256": result.data["sha256"],
        "descriptor": descriptor,
        "scenario": scenario,
    })


def _handle_phase17_closed_loop(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.statespace.phase17_loop import inspect_closed_loop, simulate_closed_loop

    payload = req["payload"]
    op = req["operation"]
    simulate = op == "statespace.simulate_closed_loop"
    export = op == "statespace.export_closed_loop_pvm"
    model_fields = {"plant", "plant_ref", "controller", "controller_ref"}
    scalar_fields = {"feedback_sign"}
    if simulate or export:
        scalar_fields |= {"x0", "controller_x0", "horizon", "n_steps", "reference"}
    if set(payload) - model_fields - scalar_fields or req["options"]:
        raise ValidationError(f"Campos ou options não suportados em {op}.")
    plant = _phase17_object(
        payload, "plant", ("StateSpace", "TransferFunction", "ts_measured", "ts_partially_observed",
                           "polytopic_uncertain"),
        store, req["project_id"], required=False,
    )
    controller = _phase17_object(
        payload, "controller", ("DynamicController", "StateFeedbackController", "NonlinearDynamicController"),
        store, req["project_id"],
    )
    if plant is None and not isinstance(controller, NonlinearDynamicController):
        raise ValidationError("O perfil linear exige uma planta ou referência explícita.")
    kwargs = {k: payload[k] for k in scalar_fields if k in payload}
    if export:
        if not isinstance(plant, StateSpace) or not isinstance(controller, DynamicController):
            raise UnsupportedModelError("A exportação exige StateSpace contínuo e DynamicController compatíveis.")
        result = _phase17_export_loop(plant, controller, kwargs)
        return _result_to_rpc_response(
            result, request_id=req["request_id"], project_id=req["project_id"],
            project_revision=req["project_revision"], fallback_algorithm=op,
        )
    if simulate:
        trajectory = simulate_closed_loop(plant, controller, **kwargs)
        data = {**trajectory, "descriptor": _phase17_export_descriptor(trajectory["descriptor"], plant, controller)}
    else:
        inspected = inspect_closed_loop(plant, controller, **kwargs)
        data = {"descriptor": _phase17_export_descriptor(inspected, plant, controller)}
    return _build_rpc_response(
        request_id=req["request_id"], project_id=req["project_id"],
        project_revision=req["project_revision"], status="success", result=data,
        assumptions={"nominal": True, "stability_certificate": False},
        diagnostics=None, warnings=None, error=None, provenance=None, fallback_algorithm=op,
    )


def _handle_phase17_tune_siso(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.frequency.siso.phase17_tuning import tune_siso

    payload = req["payload"]
    allowed = {"plant", "plant_ref", "method", "structure", "parameters", "feedback_sign"}
    if set(payload) - allowed or "method" not in payload or req["options"]:
        raise ValidationError("frequency.tune_siso exige method, uma planta canônica e options vazio.")
    for label in ("method", "structure", "feedback_sign"):
        if label in payload and not isinstance(payload[label], str):
            raise ValidationError(f"{label} deve ser texto.")
    parameters = payload.get("parameters")
    if parameters is not None and not isinstance(parameters, Mapping):
        raise ValidationError("parameters deve ser um objeto.")
    plant = _phase17_object(
        payload, "plant", ("StateSpace", "TransferFunction"), store, req["project_id"],
    )
    res = tune_siso(
        plant, method=payload["method"], structure=payload.get("structure", "PI"),
        parameters=parameters, feedback_sign=payload.get("feedback_sign", "negative"),
        raise_on_error=False,
    )
    return _result_to_rpc_response(
        res, request_id=req["request_id"], project_id=req["project_id"],
        project_revision=req["project_revision"], fallback_algorithm=req["operation"],
    )


def _handle_statespace_sim_discretize(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.statespace import discretize_zoh, simulate_lti

    payload = req["payload"]
    options = req["options"]
    plant_obj, _ = _resolve_plant_or_matrices(payload, store=store, project_id=req["project_id"])
    if not isinstance(plant_obj, StateSpace):
        raise UnsupportedModelError(f"{req['operation']} exige modelo StateSpace canônico.")

    if req["operation"] == "statespace.discretize_zoh":
        if "dt" not in payload or payload["dt"] is None:
            raise ValidationError("discretize_zoh exige 'dt' positivo.")
        res = discretize_zoh(
            plant_obj,
            payload["dt"],
            tol=_pick_param(payload, options, "tol", None),
            raise_on_error=False,
        )
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm="scipy.linalg.expm.zoh",
        )

    # simulate_lti
    if "t" in payload and payload["t"] is not None:
        t_arr = _coerce_array(payload["t"], name="t", ndim=1)
    elif "t_final" in payload or "n_steps" in payload:
        n_steps = int(payload.get("n_steps", 101))
        if n_steps < 2:
            raise ValidationError("n_steps deve ser >= 2.")
        if plant_obj.dt is not None:
            t_arr = np.arange(n_steps, dtype=np.float64) * float(plant_obj.dt)
        else:
            t_final = float(payload.get("t_final", 5.0))
            if not np.isfinite(t_final) or t_final <= 0.0:
                raise ValidationError("t_final deve ser número finito > 0.")
            t_arr = np.linspace(0.0, t_final, n_steps, dtype=np.float64)
    else:
        raise ValidationError("simulate_lti exige vetor 't' ou ('t_final', 'n_steps').")

    u_arr = _coerce_array(payload["u"], name="u") if payload.get("u") is not None else None
    x0_arr = _coerce_array(payload["x0"], name="x0") if payload.get("x0") is not None else None
    method = str(_pick_param(payload, options, "method", "auto"))
    rtol = float(_pick_param(payload, options, "rtol", 1e-9))
    atol = float(_pick_param(payload, options, "atol", 1e-12))

    res = simulate_lti(
        plant_obj,
        t_arr,
        u=u_arr,
        x0=x0_arr,
        method=method,
        rtol=rtol,
        atol=atol,
        raise_on_error=False,
    )
    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm="statespace.simulate_lti",
    )


def _attach_nyquist_contour(
    response: Result,
    plant: Any,
    *,
    delay: float,
    use_pade: bool,
    pade_order: int,
    feedback_sign: str,
) -> Result:
    from control_lab.frequency.siso.nyquist import nyquist_contour_siso

    data = response.data
    if data is None:
        return response
    try:
        omega = _coerce_array(data["omega"], name="omega", ndim=1)
        contour = nyquist_contour_siso(
            plant,
            w_min=float(omega[0]),
            w_max=float(omega[-1]),
            n_points=max(2, len(omega)),
            delay=delay,
            use_pade=use_pade,
            pade_order=pade_order,
            feedback_sign=feedback_sign,
        )
        contour_data = contour.data
        if contour_data is not None:
            contour_data.update(
                status=contour.status,
                diagnostics=contour.diagnostics,
                provenance=contour.provenance.to_dict(),
            )
            return replace(response, data={**data, "nyquist_contour": contour_data})
        reason = contour.error.message if contour.error else "O contorno de Nyquist não pôde ser calculado."
    except (ControlLabError, ArithmeticError, ValueError) as exc:
        reason = f"O contorno de Nyquist não pôde ser calculado: {exc}"

    fallback = {
        "segments": [],
        "critical_point": {"real": 1 if feedback_sign == "positive" else -1, "imag": 0},
        "p": None,
        "n": None,
        "z": None,
        "conclusion": "inconclusive",
        "status": "inconclusive",
        "diagnostics": {},
        "provenance": build_provenance(
            "frequency.siso.nyquist_contour_siso", model_revision=getattr(plant, "revision", None)
        ).to_dict(),
        "reason_code": "CONTOUR_UNAVAILABLE",
        "reason": reason,
    }
    return replace(response, data={**data, "nyquist_contour": fallback})


def _opt_finite_float(
    payload: Mapping[str, Any],
    options: Mapping[str, Any],
    keys: tuple[str, ...],
    *,
    default: float | None = None,
) -> float | None:
    for key in keys:
        val = _pick_param(payload, options, key, _UNSET)
        if val is not _UNSET and val is not None:
            if isinstance(val, bool) or not isinstance(val, (int, float, np.integer, np.floating)):
                raise ValidationError(f"Parâmetro {key!r} deve ser número real finito, recebido {val!r}.")
            fval = float(val)
            if not math.isfinite(fval):
                raise ValidationError(f"Parâmetro {key!r} deve ser finito, recebido {val!r}.")
            return fval
    return default


def _handle_frequency(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.frequency import (
        bode,
        eval_response,
        rga,
        root_locus,
        sensitivity,
        singular_values,
        stability_margins,
        step_response_siso,
    )
    from control_lab.frequency.siso.design import (
        design_lag,
        design_lead,
        design_lead_lag,
        design_pid,
    )

    payload = req["payload"]
    options = req["options"]
    op = req["operation"]

    plant_obj = _resolve_from_store_or_inline(
        payload,
        inline_keys=("plant", "model"),
        ref_keys=("plant_ref", "model_ref"),
        store=store,
        project_id=req["project_id"],
    )

    if op in (
        "frequency.design_pid",
        "frequency.design_lead",
        "frequency.design_lag",
        "frequency.design_lead_lag",
    ):
        feedback_sign = str(_pick_param(payload, options, "feedback_sign", "negative"))
        if op == "frequency.design_pid":
            kp_val = _opt_finite_float(payload, options, ("Kp", "kp"), default=None)
            ki_val = _opt_finite_float(payload, options, ("Ki", "ki"), default=0.0)
            kd_val = _opt_finite_float(payload, options, ("Kd", "kd"), default=0.0)
            n_val = _opt_finite_float(payload, options, ("N", "n", "derivative_filter_n"), default=20.0)
            bw_val = _opt_finite_float(
                payload, options, ("target_bandwidth", "wc", "omega_gc", "target_omega_gc"), default=None
            )
            pm_val = _opt_finite_float(
                payload, options, ("target_phase_margin_deg", "phase_margin_deg"), default=60.0
            )
            assert ki_val is not None and kd_val is not None and n_val is not None and pm_val is not None
            res = design_pid(
                plant_obj,
                Kp=kp_val,
                Ki=ki_val,
                Kd=kd_val,
                N=n_val,
                target_bandwidth=bw_val,
                target_phase_margin_deg=pm_val,
                feedback_sign=feedback_sign,
                raise_on_error=False,
            )
        else:
            if plant_obj is None:
                raise ValidationError(f"Operação {op} exige 'plant' ou 'plant_ref'.")
            pm_val = _opt_finite_float(
                payload, options, ("target_phase_margin_deg", "phase_margin_deg"), default=50.0
            )
            assert pm_val is not None
            if op == "frequency.design_lead":
                wgc_val = _opt_finite_float(payload, options, ("target_omega_gc", "wc", "omega_gc"), default=None)
                dc_val = _opt_finite_float(payload, options, ("dc_gain_boost",), default=1.0)
                safety_val = _opt_finite_float(payload, options, ("safety_margin_deg",), default=5.0)
                assert dc_val is not None and safety_val is not None
                res = design_lead(
                    plant_obj,
                    target_phase_margin_deg=pm_val,
                    target_omega_gc=wgc_val,
                    dc_gain_boost=dc_val,
                    safety_margin_deg=safety_val,
                    feedback_sign=feedback_sign,
                    raise_on_error=False,
                )
            elif op == "frequency.design_lag":
                dc_val = _opt_finite_float(payload, options, ("dc_gain_boost",), default=5.0)
                safety_val = _opt_finite_float(payload, options, ("safety_margin_deg",), default=8.0)
                zero_off = _opt_finite_float(payload, options, ("zero_decade_offset",), default=0.1)
                assert dc_val is not None and safety_val is not None and zero_off is not None
                res = design_lag(
                    plant_obj,
                    target_phase_margin_deg=pm_val,
                    dc_gain_boost=dc_val,
                    safety_margin_deg=safety_val,
                    zero_decade_offset=zero_off,
                    feedback_sign=feedback_sign,
                    raise_on_error=False,
                )
            else:  # frequency.design_lead_lag
                mode_val = str(_pick_param(payload, options, "mode", "lead_lag"))
                wgc_val = _opt_finite_float(payload, options, ("target_omega_gc", "wc", "omega_gc"), default=None)
                dc_val = _opt_finite_float(payload, options, ("dc_gain_boost",), default=2.0)
                assert dc_val is not None
                res = design_lead_lag(
                    plant_obj,
                    mode=mode_val,
                    target_phase_margin_deg=pm_val,
                    target_omega_gc=wgc_val,
                    dc_gain_boost=dc_val,
                    feedback_sign=feedback_sign,
                    raise_on_error=False,
                )

        if res.status != "failure" and res.data is not None and store is not None:
            ctrl_dict = res.data.get("controller")
            if isinstance(ctrl_dict, Mapping) and "kind" in ctrl_dict:
                _store_put_object(store, req["project_id"], restore_model(ctrl_dict))

        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    if plant_obj is None:
        raise ValidationError(f"Operação {op} exige 'plant' ou 'plant_ref'.")

    omega, w_kwargs = _resolve_omega_arg(payload, options)

    if op in ("frequency.eval_response", "frequency.bode", "frequency.stability_margins"):
        delay = float(_pick_param(payload, options, "delay", 0.0))
        use_pade = bool(_pick_param(payload, options, "use_pade", False))
        pade_order = int(_pick_param(payload, options, "pade_order", 1))
        fn = (
            eval_response
            if op == "frequency.eval_response"
            else (bode if op == "frequency.bode" else stability_margins)
        )
        res = fn(
            plant_obj,
            omega,
            delay=delay,
            use_pade=use_pade,
            pade_order=pade_order,
            raise_on_error=False,
            **w_kwargs,
        )
        if (
            op == "frequency.eval_response"
            and _pick_param(payload, options, "include_nyquist_contour", False) is True
        ):
            res = _attach_nyquist_contour(
                res,
                plant_obj,
                delay=delay,
                use_pade=use_pade,
                pade_order=pade_order,
                feedback_sign=_pick_param(payload, options, "feedback_sign", "negative"),
            )
    elif op == "frequency.root_locus":
        gains = _coerce_array(payload["gains"], name="gains", ndim=1) if payload.get("gains") is not None else None
        extra: dict[str, Any] = {
            "feedback_sign": _pick_param(payload, options, "feedback_sign", "negative"),
            "raise_on_error": False,
        }
        if "n_gains" in payload:
            extra["n_gains"] = int(payload["n_gains"])
        if "k_max" in payload and payload["k_max"] is not None:
            extra["k_max"] = float(payload["k_max"])
        res = root_locus(plant_obj, gains, **extra)
    elif op == "frequency.step_response":
        t_arr = _coerce_array(payload["t"], name="t", ndim=1) if payload.get("t") is not None else None
        extra_step: dict[str, Any] = {
            "amplitude": float(payload.get("amplitude", 1.0)),
            "raise_on_error": False,
        }
        if "n_points" in payload:
            extra_step["n_points"] = int(payload["n_points"])
        if "t_final" in payload and payload["t_final"] is not None:
            extra_step["t_final"] = float(payload["t_final"])
        res = step_response_siso(plant_obj, t_arr, **extra_step)
    elif op in ("frequency.singular_values", "mimo.singular_values"):
        res = singular_values(plant_obj, omega, raise_on_error=False, **w_kwargs)
    elif op == "mimo.rga":
        res = rga(plant_obj, omega, raise_on_error=False)
    else:  # mimo.sensitivity
        ctrl = _resolve_from_store_or_inline(
            payload,
            inline_keys=("controller",),
            ref_keys=("controller_ref",),
            store=store,
            project_id=req["project_id"],
        )
        res = sensitivity(
            plant_obj,
            controller=ctrl,
            omega=omega,
            feedback_sign=_pick_param(payload, options, "feedback_sign", "negative"),
            raise_on_error=False,
            **w_kwargs,
        )

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=op,
    )


def _resolve_optional_mimo_weight(raw_val: Any, *, field_name: str) -> Any:
    if raw_val is None:
        return None
    val = _to_python_native(raw_val)
    if isinstance(val, Mapping) and "kind" in val:
        return _restore_canonical_object(val, field_name=field_name)
    if isinstance(val, Mapping):
        return dict(val)
    return val


def _handle_mimo_synthesis(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.frequency.mimo import (
        design_hinf_mixed_sensitivity,
        design_svd_decoupler,
        simulate_mimo_closed_loop,
    )

    payload = req["payload"]
    options = req["options"]
    op = req["operation"]

    plant_obj = _resolve_from_store_or_inline(
        payload,
        inline_keys=("plant", "model"),
        ref_keys=("plant_ref", "model_ref"),
        store=store,
        project_id=req["project_id"],
    )
    if plant_obj is None:
        raise ValidationError(f"Operação {op} exige 'plant' ou 'plant_ref'.")

    if op == "mimo.design_decoupler":
        omega_targets_raw = _pick_param(payload, options, "omega_targets", None)
        omega_targets: list[float] | None = None
        if omega_targets_raw is not None:
            raw_ot = _to_python_native(omega_targets_raw)
            if not isinstance(raw_ot, (list, tuple, np.ndarray)) and not (
                isinstance(raw_ot, Mapping) and "shape" in raw_ot and "data" in raw_ot
            ):
                raise ValidationError("omega_targets deve ser uma lista não vazia de números finitos.")
            if isinstance(raw_ot, (list, tuple)) and any(isinstance(x, bool) for x in raw_ot):
                raise ValidationError("omega_targets não pode conter booleanos.")
            ot_arr = _coerce_array(raw_ot, name="omega_targets", ndim=1)
            if ot_arr.size == 0:
                raise ValidationError("omega_targets deve ser uma lista não vazia.")
            omega_targets = [float(x) for x in ot_arr.tolist()]

        omega_target_raw = _pick_param(payload, options, "omega_target", 1.0)
        raw_o = _to_python_native(omega_target_raw)
        omega_target: float | list[float]
        if isinstance(raw_o, (list, tuple, np.ndarray)) or (
            isinstance(raw_o, Mapping) and "shape" in raw_o and "data" in raw_o
        ):
            if isinstance(raw_o, (list, tuple)) and any(isinstance(x, bool) for x in raw_o):
                raise ValidationError("omega_target não pode conter booleanos.")
            o_arr = _coerce_array(raw_o, name="omega_target", ndim=1)
            if o_arr.size == 0:
                raise ValidationError("omega_target como lista não pode ser vazio.")
            omega_target = [float(x) for x in o_arr.tolist()]
        elif isinstance(raw_o, (int, float)) and not isinstance(raw_o, bool):
            if not np.isfinite(float(raw_o)):
                raise ValidationError("omega_target deve ser um número finito.")
            omega_target = float(raw_o)
        else:
            raise ValidationError(
                "omega_target deve ser um escalar numérico finito ou uma lista não vazia de números finitos."
            )

        realization_mode = _pick_param(payload, options, "realization_mode", "auto")
        order = payload.get("order")
        if order is not None:
            if not _is_non_bool_int(order) or order < 0 or order > 6:
                raise ValidationError(
                    "order deve ser inteiro entre 0 e 6.",
                    parameters={"order": order},
                )
            order = int(order)
        dt_val = _pick_param(payload, options, "dt", None)
        decoupler_kwargs: dict[str, Any] = {
            "omega_target": omega_target,
            "realization_mode": realization_mode,
            "order": order,
            "dt": dt_val,
            "raise_on_error": False,
        }
        if omega_targets is not None:
            decoupler_kwargs["omega_targets"] = omega_targets
        res = design_svd_decoupler(plant_obj, **decoupler_kwargs)
    elif op == "mimo.simulate_closed_loop":
        has_ctrl = (
            ("controller" in payload and payload["controller"] is not None)
            or ("controller_ref" in payload and payload["controller_ref"] is not None)
        )
        has_gains = "controller_gains" in payload and payload["controller_gains"] is not None
        if has_ctrl and has_gains:
            raise ValidationError(
                "Forneça apenas um entre 'controller'/'controller_ref' e 'controller_gains'."
            )

        ctrl: Any = None
        if has_gains:
            raw_gains = _to_python_native(payload["controller_gains"])
            if isinstance(raw_gains, (int, float)) and not isinstance(raw_gains, bool):
                n_in = getattr(plant_obj, "n_inputs", None)
                dim = int(n_in) if isinstance(n_in, int) and n_in >= 1 else 1
                ctrl = np.full(dim, float(raw_gains), dtype=np.float64)
            else:
                ctrl = _coerce_array(raw_gains, name="controller_gains")
        elif has_ctrl:
            if "controller" in payload and payload["controller"] is not None:
                raw_ctrl = _to_python_native(payload["controller"])
                if isinstance(raw_ctrl, (int, float)) and not isinstance(raw_ctrl, bool):
                    n_in = getattr(plant_obj, "n_inputs", None)
                    dim = int(n_in) if isinstance(n_in, int) and n_in >= 1 else 1
                    ctrl = np.full(dim, float(raw_ctrl), dtype=np.float64)
                elif isinstance(raw_ctrl, (list, tuple, np.ndarray)) or (
                    isinstance(raw_ctrl, Mapping) and "kind" not in raw_ctrl and "shape" in raw_ctrl
                ):
                    ctrl = _coerce_array(raw_ctrl, name="controller")
                else:
                    ctrl = _restore_canonical_object(raw_ctrl, field_name="controller")
            else:
                ctrl = _resolve_from_store_or_inline(
                    payload,
                    inline_keys=(),
                    ref_keys=("controller_ref",),
                    store=store,
                    project_id=req["project_id"],
                )

        dec: Any = None
        if "decoupler" in payload and payload["decoupler"] is not None:
            raw_dec = _to_python_native(payload["decoupler"])
            if isinstance(raw_dec, (list, tuple, np.ndarray)) or (
                isinstance(raw_dec, Mapping) and "kind" not in raw_dec and "shape" in raw_dec
            ):
                dec = _coerce_array(raw_dec, name="decoupler")
            else:
                dec = _restore_canonical_object(raw_dec, field_name="decoupler")
        elif "decoupler_ref" in payload and payload["decoupler_ref"] is not None:
            dec = _resolve_from_store_or_inline(
                payload,
                inline_keys=(),
                ref_keys=("decoupler_ref",),
                store=store,
                project_id=req["project_id"],
            )

        feedback_sign = _pick_param(payload, options, "feedback_sign", "negative")
        t_final = _pick_param(payload, options, "t_final", 10.0)
        n_points = _pick_param(payload, options, "n_points", 200)
        res = simulate_mimo_closed_loop(
            plant_obj,
            controller=ctrl,
            decoupler=dec,
            feedback_sign=feedback_sign,
            t_final=t_final,
            n_points=n_points,
            raise_on_error=False,
        )
    else:  # mimo.design_hinf
        w_s = _resolve_optional_mimo_weight(payload.get("w_s"), field_name="w_s")
        w_u = _resolve_optional_mimo_weight(payload.get("w_u"), field_name="w_u")
        w_t = _resolve_optional_mimo_weight(payload.get("w_t"), field_name="w_t")
        omega, _ = _resolve_omega_arg(payload, options)
        gamma_tol = _pick_param(payload, options, "gamma_tol", 1e-2)
        res = design_hinf_mixed_sensitivity(
            plant_obj,
            w_s=w_s,
            w_u=w_u,
            w_t=w_t,
            omega=omega,
            gamma_tol=gamma_tol,
            raise_on_error=False,
        )

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=op,
    )


def _parse_int_range(raw: Any, *, name: str, min_val: int = 1) -> tuple[int, ...]:
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence) or len(raw) == 0:
        raise ValidationError(f"{name} deve ser uma lista não vazia de inteiros >= {min_val}.")
    out: list[int] = []
    for item in raw:
        if not _is_non_bool_int(item) or int(item) < min_val:
            raise ValidationError(f"Elemento inválido em {name}: {item!r} (esperado inteiro >= {min_val}).")
        out.append(int(item))
    return tuple(out)


def _handle_identification(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.identification import (
        DEFAULT_COND_WARN_THRESHOLD,
        DEFAULT_RANK_RTOL,
        check_persistence_of_excitation,
        fit_arx,
        fit_oe,
        fit_subspace,
        generate_prbs,
        preprocess_dataset,
        resolve_dataset_inputs,
        select_model_order,
        split_dataset,
        split_train_validation,
        validate_model,
    )

    payload = req["payload"]
    options = req["options"]
    op = req["operation"]

    if op == "identification.generate_prbs":
        n_samples_raw = payload.get("n_samples")
        if not _is_non_bool_int(n_samples_raw) or int(n_samples_raw) < 1:
            raise ValidationError(f"n_samples deve ser inteiro >= 1, recebido {n_samples_raw!r}.")
        n_samples = int(n_samples_raw)
        if n_samples > 100_000:
            raise ResourceLimitError(
                message=f"n_samples={n_samples} excede o limite seguro de 100000 amostras para PRBS.",
                parameters={"n_samples": n_samples, "max_samples": 100_000},
            )

        dt_raw = payload.get("dt", 0.1)
        if isinstance(dt_raw, bool) or not isinstance(dt_raw, (int, float, np.integer, np.floating)):
            raise ValidationError(f"dt deve ser número real positivo finito, recebido {dt_raw!r}.")
        dt_prbs = float(dt_raw)
        if not math.isfinite(dt_prbs) or dt_prbs <= 0.0:
            raise ValidationError(f"dt deve ser número real positivo finito, recebido {dt_raw!r}.")

        reg_raw = payload.get("register_length", payload.get("register_bits", payload.get("order", 9)))
        if not _is_non_bool_int(reg_raw):
            raise ValidationError(f"register_length deve ser inteiro em [2, 16], recebido {reg_raw!r}.")
        reg_len = int(reg_raw)

        clk_raw = payload.get("clock_divider", payload.get("clock_period", 1))
        if not _is_non_bool_int(clk_raw) or int(clk_raw) < 1:
            raise ValidationError(f"clock_divider deve ser inteiro >= 1, recebido {clk_raw!r}.")
        clk_div = int(clk_raw)

        n_ch_raw = payload.get("n_channels", 1)
        if not _is_non_bool_int(n_ch_raw) or not (1 <= int(n_ch_raw) <= 16):
            raise ValidationError(f"n_channels deve ser inteiro em [1, 16], recebido {n_ch_raw!r}.")
        n_channels = int(n_ch_raw)

        seed_raw = payload.get("seed")
        if seed_raw is not None and not _is_non_bool_int(seed_raw):
            raise ValidationError(f"seed deve ser inteiro ou null, recebido {seed_raw!r}.")
        seed_val: int | None = int(seed_raw) if seed_raw is not None else None

        if "levels" in payload and payload["levels"] is not None:
            raw_levels = payload["levels"]
            if (
                isinstance(raw_levels, (str, bytes))
                or not isinstance(raw_levels, Sequence)
                or len(raw_levels) != 2
                or any(isinstance(v, bool) or not isinstance(v, (int, float, np.integer, np.floating)) for v in raw_levels)
            ):
                raise ValidationError("levels deve ser um par [low, high] de números reais finitos.")
            levels_pair = (float(raw_levels[0]), float(raw_levels[1]))
        else:
            amp_raw = payload.get("amplitude", 1.0)
            if isinstance(amp_raw, bool) or not isinstance(amp_raw, (int, float, np.integer, np.floating)):
                raise ValidationError(f"amplitude deve ser número real positivo finito, recebido {amp_raw!r}.")
            amp_val = float(amp_raw)
            if not math.isfinite(amp_val) or amp_val <= 0.0:
                raise ValidationError(f"amplitude deve ser número real positivo finito, recebido {amp_raw!r}.")
            levels_pair = (-amp_val, amp_val)

        ds_id_raw = payload.get("dataset_id", "prbs_dataset")
        if not isinstance(ds_id_raw, str) or not ds_id_raw.strip():
            raise ValidationError("dataset_id deve ser string não vazia.")
        ds_id = ds_id_raw.strip()

        u_prbs = generate_prbs(
            n_samples,
            register_length=reg_len,
            clock_divider=clk_div,
            levels=levels_pair,
            n_channels=n_channels,
            seed=seed_val,
        )
        t_prbs = np.arange(n_samples, dtype=np.float64) * dt_prbs
        u_mat = u_prbs.reshape(-1, 1) if u_prbs.ndim == 1 else u_prbs
        y_zero: np.ndarray = np.zeros((n_samples, 1), dtype=np.float64)
        ds_prbs = Dataset(
            t=t_prbs,
            u=u_mat,
            y=y_zero,
            dt=dt_prbs,
            id=ds_id,
            provenance={
                "algorithm": "identification.generate_prbs",
                "register_length": reg_len,
                "clock_divider": clk_div,
                "levels": [levels_pair[0], levels_pair[1]],
                "n_channels": n_channels,
                "seed": seed_val,
            },
        )
        if store is not None:
            _store_put_object(store, req["project_id"], ds_prbs)

        result_prbs: dict[str, Any] = {
            "u": u_prbs.tolist(),
            "t": t_prbs.tolist(),
            "dt": dt_prbs,
            "n_samples": n_samples,
            "n_channels": n_channels,
            "register_length": reg_len,
            "clock_divider": clk_div,
            "levels": [levels_pair[0], levels_pair[1]],
            "seed": seed_val,
            "dataset": ds_prbs.to_dict(),
            "dataset_ref": {"id": ds_prbs.id, "revision": ds_prbs.revision},
        }
        return _build_rpc_response(
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            status="success",
            result=result_prbs,
            assumptions={
                "deterministic_lfsr": True,
                "register_length": reg_len,
                "clock_divider": clk_div,
                "dt": dt_prbs,
            },
            diagnostics={
                "n_samples": n_samples,
                "n_channels": n_channels,
                "period_samples": ((1 << reg_len) - 1) * clk_div,
            },
            provenance=build_provenance("identification.generate_prbs", seed=seed_val),
            warnings=[],
            error=None,
            fallback_algorithm=op,
        )

    if op == "identification.check_persistence_of_excitation":
        ds_pe = _resolve_from_store_or_inline(
            payload,
            inline_keys=("dataset",),
            ref_keys=("dataset_ref",),
            store=store,
            project_id=req["project_id"],
        )
        u_pe: Any = ds_pe
        if u_pe is None:
            if payload.get("u") is None:
                raise ValidationError("check_persistence_of_excitation exige 'dataset' (ou 'dataset_ref') ou 'u'.")
            u_pe = _coerce_array(payload["u"], name="u")

        order_raw = payload.get("order")
        if not _is_non_bool_int(order_raw) or int(order_raw) < 1:
            raise ValidationError(f"order deve ser inteiro >= 1, recebido {order_raw!r}.")
        rtol_val = _opt_finite_float(payload, options, ("rank_rtol", "rtol"), default=DEFAULT_RANK_RTOL)
        cond_val = _opt_finite_float(
            payload, options, ("cond_warn_threshold",), default=DEFAULT_COND_WARN_THRESHOLD
        )
        assert rtol_val is not None and cond_val is not None
        res = check_persistence_of_excitation(
            u_pe,
            int(order_raw),
            rank_rtol=rtol_val,
            cond_warn_threshold=cond_val,
            raise_on_error=False,
        )
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    if op == "identification.preprocess_dataset":
        ds_pre = _resolve_from_store_or_inline(
            payload,
            inline_keys=("dataset",),
            ref_keys=("dataset_ref",),
            store=store,
            project_id=req["project_id"],
        )
        u_pre = _coerce_array(payload["u"], name="u") if payload.get("u") is not None else None
        y_pre = _coerce_array(payload["y"], name="y") if payload.get("y") is not None else None
        t_pre = _coerce_array(payload["t"], name="t", ndim=1) if payload.get("t") is not None else None
        detrend_mode = str(payload.get("detrend_mode", payload.get("detrend", "mean")))
        norm_raw = payload.get("normalize", payload.get("standardize", False))
        if not isinstance(norm_raw, bool):
            raise ValidationError("normalize/standardize deve ser booleano.")
        fit_stats_raw = payload.get("fit_stats", payload.get("stats", payload.get("preprocessing_info")))
        if fit_stats_raw is not None and not isinstance(fit_stats_raw, Mapping):
            raise ValidationError("fit_stats deve ser um objeto JSON (Mapping) ou null.")
        res = preprocess_dataset(
            dataset=ds_pre,
            u=u_pre,
            y=y_pre,
            t=t_pre,
            dt=payload.get("dt"),
            detrend_mode=detrend_mode,
            normalize=norm_raw,
            fit_stats=fit_stats_raw,
            allow_irregular_sampling=bool(payload.get("allow_irregular_sampling", False)),
            raise_on_error=False,
        )
        if res.status != "failure" and res.data is not None:
            pre_info = res.data["preprocessing_info"]
            enriched_pre = dict(res.data)
            enriched_pre["stats"] = pre_info
            enriched_pre["fit_stats"] = pre_info
            if store is not None and isinstance(enriched_pre.get("dataset"), Mapping):
                ds_obj = restore_model(enriched_pre["dataset"])
                _store_put_object(store, req["project_id"], ds_obj)
                enriched_pre["dataset_ref"] = {"id": ds_obj.id, "revision": ds_obj.revision}
            res = replace(res, data=enriched_pre)
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    if op == "identification.split_train_validation":
        ds_sp = _resolve_from_store_or_inline(
            payload,
            inline_keys=("dataset",),
            ref_keys=("dataset_ref",),
            store=store,
            project_id=req["project_id"],
        )
        u_sp = _coerce_array(payload["u"], name="u") if payload.get("u") is not None else None
        y_sp = _coerce_array(payload["y"], name="y") if payload.get("y") is not None else None
        t_sp = _coerce_array(payload["t"], name="t", ndim=1) if payload.get("t") is not None else None
        ratio_val = _opt_finite_float(payload, options, ("train_ratio", "train_fraction"), default=0.7)
        assert ratio_val is not None
        n_tr_raw = payload.get("n_train")
        n_va_raw = payload.get("n_val")
        if n_tr_raw is not None and not _is_non_bool_int(n_tr_raw):
            raise ValidationError(f"n_train deve ser inteiro >= 1, recebido {n_tr_raw!r}.")
        if n_va_raw is not None and not _is_non_bool_int(n_va_raw):
            raise ValidationError(f"n_val deve ser inteiro >= 1, recebido {n_va_raw!r}.")
        detrend_mode = str(payload.get("detrend_mode", payload.get("detrend", "none")))
        norm_raw = payload.get("normalize", payload.get("standardize", False))
        if not isinstance(norm_raw, bool):
            raise ValidationError("normalize/standardize deve ser booleano.")
        res = split_train_validation(
            dataset=ds_sp,
            u=u_sp,
            y=y_sp,
            t=t_sp,
            dt=payload.get("dt"),
            train_ratio=ratio_val,
            n_train=int(n_tr_raw) if n_tr_raw is not None else None,
            n_val=int(n_va_raw) if n_va_raw is not None else None,
            detrend_mode=detrend_mode,
            normalize=norm_raw,
            allow_irregular_sampling=bool(payload.get("allow_irregular_sampling", False)),
            raise_on_error=False,
        )
        if res.status != "failure" and res.data is not None:
            enriched_sp = dict(res.data)
            enriched_sp["split_info"] = res.data["split_metadata"]
            enriched_sp["fit_stats"] = res.data["preprocessing_info"]
            if store is not None:
                for key_ds, key_ref in (("train_dataset", "train_dataset_ref"), ("val_dataset", "val_dataset_ref")):
                    if isinstance(enriched_sp.get(key_ds), Mapping):
                        obj_ds = restore_model(enriched_sp[key_ds])
                        _store_put_object(store, req["project_id"], obj_ds)
                        enriched_sp[key_ref] = {"id": obj_ds.id, "revision": obj_ds.revision}
            res = replace(res, data=enriched_sp)
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    if op == "identification.select_model_order":
        ds_sel = _resolve_from_store_or_inline(
            payload,
            inline_keys=("train_dataset", "dataset"),
            ref_keys=("train_dataset_ref", "dataset_ref"),
            store=store,
            project_id=req["project_id"],
        )
        val_ds_sel = _resolve_from_store_or_inline(
            payload,
            inline_keys=("val_dataset",),
            ref_keys=("val_dataset_ref",),
            store=store,
            project_id=req["project_id"],
        )
        allow_irreg_sel = bool(payload.get("allow_irregular_sampling", False))
        if ds_sel is None:
            u_sel = _coerce_array(payload["u"], name="u") if payload.get("u") is not None else None
            y_sel = _coerce_array(payload["y"], name="y") if payload.get("y") is not None else None
            t_sel = _coerce_array(payload["t"], name="t", ndim=1) if payload.get("t") is not None else None
            ds_sel = resolve_dataset_inputs(
                dataset=None,
                u=u_sel,
                y=y_sel,
                t=t_sel,
                dt=payload.get("dt"),
                require_uniform=not allow_irreg_sel,
                allow_irregular_sampling=allow_irreg_sel,
            )
        if val_ds_sel is None and payload.get("train_ratio") is not None:
            tr_ratio = _opt_finite_float(payload, options, ("train_ratio",), default=None)
            assert tr_ratio is not None
            ds_sel, val_ds_sel = split_dataset(
                dataset=ds_sel,
                train_ratio=tr_ratio,
                allow_irregular_sampling=allow_irreg_sel,
            )

        family_val = str(_pick_param(payload, options, "family", "arx"))
        criterion_val = str(_pick_param(payload, options, "criterion", "bic"))
        sub_method = str(_pick_param(payload, options, "subspace_method", "moesp"))
        horizon_raw = payload.get("horizon")
        if horizon_raw is not None and (not _is_non_bool_int(horizon_raw) or int(horizon_raw) < 2):
            raise ValidationError(f"horizon deve ser inteiro >= 2, recebido {horizon_raw!r}.")
        seed_sel = payload.get("seed")
        if seed_sel is not None and not _is_non_bool_int(seed_sel):
            raise ValidationError(f"seed deve ser inteiro ou null, recebido {seed_sel!r}.")

        cand_raw = payload.get("candidates")
        orders_raw = payload.get("orders")
        cand_map: Mapping[str, Any] = cand_raw if isinstance(cand_raw, Mapping) else {}
        default_orders: tuple[int, ...] | None = None
        if orders_raw is not None:
            default_orders = _parse_int_range(orders_raw, name="orders", min_val=1)
        elif cand_raw is not None and not isinstance(cand_raw, Mapping):
            default_orders = _parse_int_range(cand_raw, name="candidates", min_val=1)

        na_raw = payload.get("na_range", cand_map.get("na_range"))
        nb_raw = payload.get("nb_range", cand_map.get("nb_range"))
        nf_raw = payload.get("nf_range", cand_map.get("nf_range"))
        nk_raw = payload.get("nk_range", cand_map.get("nk_range"))
        ord_raw = payload.get("order_range", cand_map.get("order_range"))

        na_range = _parse_int_range(na_raw, name="na_range", min_val=1) if na_raw is not None else (default_orders or (1, 2, 3, 4))
        nb_range = _parse_int_range(nb_raw, name="nb_range", min_val=1) if nb_raw is not None else (default_orders or (1, 2, 3, 4))
        nf_range = _parse_int_range(nf_raw, name="nf_range", min_val=1) if nf_raw is not None else (default_orders or (1, 2, 3, 4))
        nk_range = _parse_int_range(nk_raw, name="nk_range", min_val=0) if nk_raw is not None else (1,)
        order_range = _parse_int_range(ord_raw, name="order_range", min_val=1) if ord_raw is not None else (default_orders or (1, 2, 3, 4))

        res = select_model_order(
            ds_sel,
            val_ds_sel,
            family=family_val,
            criterion=criterion_val,
            na_range=na_range,
            nb_range=nb_range,
            nf_range=nf_range,
            nk_range=nk_range,
            order_range=order_range,
            horizon=int(horizon_raw) if horizon_raw is not None else None,
            subspace_method=sub_method,
            allow_irregular_sampling=allow_irreg_sel,
            seed=int(seed_sel) if seed_sel is not None else None,
            raise_on_error=False,
        )
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    if op == "identification.validate_model":
        model = _resolve_from_store_or_inline(
            payload,
            inline_keys=("model", "plant"),
            ref_keys=("model_ref", "plant_ref"),
            store=store,
            project_id=req["project_id"],
        )
        val_ds = _resolve_from_store_or_inline(
            payload,
            inline_keys=("val_dataset", "dataset"),
            ref_keys=("val_dataset_ref", "dataset_ref"),
            store=store,
            project_id=req["project_id"],
        )
        if model is None or val_ds is None:
            raise ValidationError("validate_model exige 'model' e 'val_dataset'.")
        train_ds = _resolve_from_store_or_inline(
            payload,
            inline_keys=("train_dataset",),
            ref_keys=("train_dataset_ref",),
            store=store,
            project_id=req["project_id"],
        )
        res = validate_model(model, val_ds, train_dataset=train_ds, raise_on_error=False)
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

    ds = _resolve_from_store_or_inline(
        payload,
        inline_keys=("dataset",),
        ref_keys=("dataset_ref",),
        store=store,
        project_id=req["project_id"],
    )
    val_ds = _resolve_from_store_or_inline(
        payload,
        inline_keys=("val_dataset",),
        ref_keys=("val_dataset_ref",),
        store=store,
        project_id=req["project_id"],
    )
    u_arr = _coerce_array(payload["u"], name="u") if payload.get("u") is not None else None
    y_arr = _coerce_array(payload["y"], name="y") if payload.get("y") is not None else None
    t_arr = _coerce_array(payload["t"], name="t", ndim=1) if payload.get("t") is not None else None
    dt_val = payload.get("dt")
    allow_irreg = bool(payload.get("allow_irregular_sampling", False))
    seed = payload.get("seed")

    if op == "identification.fit_arx":
        res = fit_arx(
            dataset=ds,
            val_dataset=val_ds,
            u=u_arr,
            y=y_arr,
            t=t_arr,
            dt=dt_val,
            na=int(payload.get("na", 2)),
            nb=payload.get("nb", 2),
            nk=payload.get("nk", 1),
            detrend=str(payload.get("detrend", "none")),
            allow_irregular_sampling=allow_irreg,
            seed=seed,
            raise_on_error=False,
        )
    elif op == "identification.fit_oe":
        res = fit_oe(
            dataset=ds,
            val_dataset=val_ds,
            u=u_arr,
            y=y_arr,
            t=t_arr,
            dt=dt_val,
            nb=payload.get("nb", 2),
            nf=int(payload.get("nf", 2)),
            nk=payload.get("nk", 1),
            allow_irregular_sampling=allow_irreg,
            seed=seed,
            raise_on_error=False,
        )
    else:  # fit_subspace
        res = fit_subspace(
            dataset=ds,
            val_dataset=val_ds,
            u=u_arr,
            y=y_arr,
            t=t_arr,
            dt=dt_val,
            order=payload.get("order"),
            horizon=payload.get("horizon"),
            method=str(_pick_param(payload, options, "method", "moesp")),
            estimate_feedthrough=bool(payload.get("estimate_feedthrough", False)),
            allow_irregular_sampling=allow_irreg,
            seed=seed,
            raise_on_error=False,
        )

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=op,
    )


def _extract_ts_observer_matrices(
    payload: Mapping[str, Any],
    *,
    store: Any,
    project_id: str,
    require_ts_continuous: bool = True,
) -> tuple[TSStateSpace | None, list[np.ndarray], list[np.ndarray], list[np.ndarray] | None]:
    ts_obj = _resolve_from_store_or_inline(
        payload,
        inline_keys=("ts_model", "plant", "model"),
        ref_keys=("ts_model_ref", "plant_ref", "model_ref"),
        store=store,
        project_id=project_id,
    )
    if ts_obj is not None:
        if not isinstance(ts_obj, TSStateSpace):
            raise UnsupportedModelError(
                f"Operação de observador TS exige TSStateSpace, recebido {type(ts_obj).__name__}."
            )
        if ts_obj.kind == "polytopic_uncertain":
            raise UnsupportedModelError(
                "Observador TS com premissas não medidas não é aplicável a TSStateSpace(kind='polytopic_uncertain')."
            )
        if require_ts_continuous and ts_obj.dt is not None:
            raise UnsupportedModelError(
                f"Observador TS contínuo exige dt=None, recebido dt={ts_obj.dt}."
            )
        a_list = [np.asarray(v["A"], dtype=np.float64) for v in ts_obj.vertices]
        c_list = [np.asarray(v["C"], dtype=np.float64) for v in ts_obj.vertices]
        b_list = [np.asarray(v["B"], dtype=np.float64) for v in ts_obj.vertices]
        return ts_obj, a_list, c_list, b_list

    if "A_vertices" in payload and "C_vertices" in payload:
        raw_a = payload["A_vertices"]
        raw_c = payload["C_vertices"]
        if isinstance(raw_a, (str, bytes)) or not isinstance(raw_a, Sequence) or len(raw_a) == 0:
            raise ValidationError("A_vertices deve ser uma lista não vazia de matrizes 2D.")
        if isinstance(raw_c, (str, bytes)) or not isinstance(raw_c, Sequence) or len(raw_c) == 0:
            raise ValidationError("C_vertices deve ser uma lista não vazia de matrizes 2D.")
        a_list = [_coerce_array(mat, name=f"A_vertices[{i}]", ndim=2) for i, mat in enumerate(raw_a)]
        c_list = [_coerce_array(mat, name=f"C_vertices[{i}]", ndim=2) for i, mat in enumerate(raw_c)]
        if len(c_list) == 1 and len(a_list) > 1:
            c_list = [c_list[0] for _ in range(len(a_list))]
        b_list_opt: list[np.ndarray] | None = None
        if payload.get("B_vertices") is not None:
            raw_b = payload["B_vertices"]
            if isinstance(raw_b, (str, bytes)) or not isinstance(raw_b, Sequence) or len(raw_b) == 0:
                raise ValidationError("B_vertices deve ser uma lista não vazia de matrizes 2D.")
            b_list_opt = [_coerce_array(mat, name=f"B_vertices[{i}]", ndim=2) for i, mat in enumerate(raw_b)]
        return None, a_list, c_list, b_list_opt

    raise ValidationError(
        "Informe 'ts_model' (ou 'ts_model_ref') ou matrizes explícitas 'A_vertices' e 'C_vertices'."
    )


def _resolve_ts_observer_method(
    payload: Mapping[str, Any],
    options: Mapping[str, Any],
    *,
    ts_obj: TSStateSpace | None,
    infer_user_defined: bool = False,
) -> str:
    from control_lab.fuzzy.ts_observer import SUPPORTED_TS_OBSERVER_METHODS

    raw_method = _pick_param(payload, options, "method", _UNSET)
    if raw_method is not _UNSET:
        if not isinstance(raw_method, str) or raw_method.strip().lower() not in SUPPORTED_TS_OBSERVER_METHODS:
            raise ValidationError(
                message=(
                    f"Método de observador TS inválido: {raw_method!r}. "
                    f"Suportados: {sorted(SUPPORTED_TS_OBSERVER_METHODS)}."
                ),
                parameters={"method": raw_method, "supported": sorted(SUPPORTED_TS_OBSERVER_METHODS)},
            )
        return raw_method.strip().lower()

    if (
        infer_user_defined
        and ts_obj is not None
        and payload.get("delta_A_vertices") is not None
        and payload.get("jacobian_min") is None
        and payload.get("jacobian_max") is None
    ):
        return "user_defined"
    return "dmvt_nonlinearity"


def _parse_ts_observer_spec_options(
    payload: Mapping[str, Any],
    options: Mapping[str, Any],
) -> tuple[list[np.ndarray] | None, list[np.ndarray] | None, list[int] | None, int, int]:
    da_in: list[np.ndarray] | None = None
    dc_in: list[np.ndarray] | None = None

    if payload.get("delta_A_vertices") is not None:
        raw_da = payload["delta_A_vertices"]
        if isinstance(raw_da, (str, bytes)) or not isinstance(raw_da, Sequence) or len(raw_da) == 0:
            raise ValidationError("delta_A_vertices deve ser uma lista não vazia de matrizes 2D.")
        da_in = [_coerce_array(m, name=f"delta_A_vertices[{i}]", ndim=2) for i, m in enumerate(raw_da)]

    if payload.get("delta_C_vertices") is not None:
        raw_dc = payload["delta_C_vertices"]
        if isinstance(raw_dc, (str, bytes)) or not isinstance(raw_dc, Sequence) or len(raw_dc) == 0:
            raise ValidationError("delta_C_vertices deve ser uma lista não vazia de matrizes 2D.")
        dc_in = [_coerce_array(m, name=f"delta_C_vertices[{i}]", ndim=2) for i, m in enumerate(raw_dc)]

    meas_idx_list: list[int] | None = None
    raw_meas_idx = _pick_param(payload, options, "measured_indices", None)
    if raw_meas_idx is not None:
        raw_meas_idx = _to_python_native(raw_meas_idx)
        if isinstance(raw_meas_idx, (str, bytes)) or not isinstance(raw_meas_idx, Sequence):
            raise ValidationError("measured_indices deve ser uma sequência de inteiros.")
        meas_idx_list = []
        for idx_item in raw_meas_idx:
            if isinstance(idx_item, bool) or not isinstance(idx_item, (int, np.integer)):
                raise ValidationError(f"Índice medido inválido: {idx_item!r}.")
            meas_idx_list.append(int(idx_item))

    max_sec_raw = _pick_param(payload, options, "max_sector_vertices", 1024)
    if isinstance(max_sec_raw, bool) or not isinstance(max_sec_raw, (int, np.integer)) or int(max_sec_raw) < 1:
        raise ValidationError(f"max_sector_vertices deve ser inteiro >= 1, recebido {max_sec_raw!r}.")

    n_samp_raw = _pick_param(payload, options, "n_sample_points", 512)
    if isinstance(n_samp_raw, bool) or not isinstance(n_samp_raw, (int, np.integer)) or int(n_samp_raw) < 8:
        raise ValidationError(f"n_sample_points deve ser inteiro >= 8, recebido {n_samp_raw!r}.")

    return da_in, dc_in, meas_idx_list, int(max_sec_raw), int(n_samp_raw)


def _handle_fuzzy_derive_ts_unmeasured_observer_spec(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.fuzzy.ts_observer import derive_ts_unmeasured_observer_spec

    payload = req["payload"]
    options = req["options"]

    ts_obj = _resolve_from_store_or_inline(
        payload,
        inline_keys=("ts_model", "plant", "model"),
        ref_keys=("ts_model_ref", "plant_ref", "model_ref"),
        store=store,
        project_id=req["project_id"],
    )
    if ts_obj is None:
        raise ValidationError(
            "fuzzy.derive_ts_unmeasured_observer_spec exige 'ts_model' (ou 'ts_model_ref')."
        )
    if not isinstance(ts_obj, TSStateSpace):
        raise UnsupportedModelError(
            f"fuzzy.derive_ts_unmeasured_observer_spec exige TSStateSpace, recebido {type(ts_obj).__name__}."
        )
    if ts_obj.kind == "polytopic_uncertain":
        raise UnsupportedModelError(
            "Observador TS com premissas não medidas não é aplicável a TSStateSpace(kind='polytopic_uncertain')."
        )
    if ts_obj.dt is not None:
        raise UnsupportedModelError(
            f"Observador TS contínuo exige dt=None, recebido dt={ts_obj.dt}."
        )

    method_val = _resolve_ts_observer_method(payload, options, ts_obj=ts_obj, infer_user_defined=False)
    da_in, dc_in, meas_idx_list, max_sec_int, n_samp_int = _parse_ts_observer_spec_options(payload, options)

    spec = derive_ts_unmeasured_observer_spec(
        ts_obj,
        method=method_val,
        delta_A_vertices=da_in,
        delta_C_vertices=dc_in,
        measured_indices=meas_idx_list,
        max_sector_vertices=max_sec_int,
        n_sample_points=n_samp_int,
    )

    meas_a = [m.tolist() for m in spec.A_vertices]
    meas_c = [m.tolist() for m in spec.C_vertices]
    meas_b = [m.tolist() for m in spec.B_vertices] if spec.B_vertices is not None else None
    da_ser = [m.tolist() for m in spec.delta_A_vertices]
    dc_ser = [m.tolist() for m in spec.delta_C_vertices]
    n_plant_rules = len(ts_obj.vertices)
    n_meas_rules = len(spec.A_vertices)
    n_pert = len(spec.delta_A_vertices)

    diagnostics = {
        "n_states": spec.n_states,
        "n_outputs": spec.n_outputs,
        "n_plant_rules": n_plant_rules,
        "n_measured_rules": n_meas_rules,
        "n_perturbations": n_pert,
        "n_measured_indices": len(spec.measured_indices),
        "n_unmeasured_indices": len(spec.unmeasured_indices),
        "code_executed": False,
    }
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="success",
        result={
            "method": spec.method,
            "measured_A_vertices": meas_a,
            "measured_C_vertices": meas_c,
            "measured_B_vertices": meas_b,
            "Am_vertices": meas_a,
            "Cm_vertices": meas_c,
            "delta_A_vertices": da_ser,
            "delta_C_vertices": dc_ser,
            "n_states": spec.n_states,
            "n_outputs": spec.n_outputs,
            "n_plant_rules": n_plant_rules,
            "n_measured_rules": n_meas_rules,
            "n_perturbations": n_pert,
            "measured_indices": list(spec.measured_indices),
            "unmeasured_indices": list(spec.unmeasured_indices),
            "measured_premises": list(spec.measured_premises),
            "unmeasured_premises": list(spec.unmeasured_premises),
            "references": list(spec.references),
            "ts_model_ref": (
                dict(spec.ts_model_ref)
                if spec.ts_model_ref is not None
                else {"id": ts_obj.id, "revision": ts_obj.revision}
            ),
            "code_executed": False,
        },
        assumptions={
            "code_executed": False,
            "method": spec.method,
            "measured_base_decomposition": True,
        },
        diagnostics=diagnostics,
        provenance=build_provenance(
            "fuzzy.derive_ts_unmeasured_observer_spec",
            model_revision=ts_obj.revision,
        ),
        warnings=[],
        error=None,
        fallback_algorithm="fuzzy.derive_ts_unmeasured_observer_spec",
    )


def _handle_fuzzy_simulate_ts_unmeasured_observer(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.fuzzy.ts_observer import (
        _eval_full_ts_weights_from_state,
        _extract_premise_lists,
        build_dmvt_nonlinearity_spec,
        build_gradient_factorization_spec,
        build_ts_observer_simulation_callbacks,
        derive_ts_unmeasured_observer_spec,
        simulate_ts_unmeasured_observer,
    )

    payload = req["payload"]
    options = req["options"]

    ts_obj, a_list, c_list, b_list = _extract_ts_observer_matrices(
        payload,
        store=store,
        project_id=req["project_id"],
        require_ts_continuous=True,
    )

    use_auto_ts_spec = (
        ts_obj is not None
        and payload.get("jacobian_min") is None
        and payload.get("jacobian_max") is None
        and payload.get("premise_weights") is None
    )

    b_list_override: list[np.ndarray] | None = None
    premise_fn: Callable[[np.ndarray], np.ndarray] | None = None

    if use_auto_ts_spec:
        assert ts_obj is not None
        method_val = _resolve_ts_observer_method(payload, options, ts_obj=ts_obj, infer_user_defined=True)
        da_in, dc_in, meas_idx_list, max_sec_int, n_samp_int = _parse_ts_observer_spec_options(payload, options)
        spec = derive_ts_unmeasured_observer_spec(
            ts_obj,
            method=method_val,
            delta_A_vertices=da_in,
            delta_C_vertices=dc_in,
            measured_indices=meas_idx_list,
            max_sector_vertices=max_sec_int,
            n_sample_points=n_samp_int,
        )
        a_list = list(spec.A_vertices)
        c_list = list(spec.C_vertices)
        n_states = int(spec.n_states)
        n_outputs = int(spec.n_outputs)
        n_rules = len(spec.A_vertices)
        if payload.get("B_vertices") is not None:
            raw_b_ov = payload["B_vertices"]
            if isinstance(raw_b_ov, (str, bytes)) or not isinstance(raw_b_ov, Sequence) or len(raw_b_ov) == 0:
                raise ValidationError("B_vertices deve ser uma lista não vazia de matrizes 2D.")
            b_list_override = [_coerce_array(mat, name=f"B_vertices[{i}]", ndim=2) for i, mat in enumerate(raw_b_ov)]
    else:
        n_states = int(a_list[0].shape[0])
        n_outputs = int(c_list[0].shape[0])
        n_rules = len(a_list)

        if payload.get("jacobian_min") is not None or payload.get("jacobian_max") is not None:
            if payload.get("jacobian_min") is None or payload.get("jacobian_max") is None:
                raise ValidationError("jacobian_min e jacobian_max devem ser fornecidos em conjunto.")
            spec = build_dmvt_nonlinearity_spec(
                a_list,
                c_list,
                jacobian_min=_coerce_array(payload["jacobian_min"], name="jacobian_min", ndim=2),
                jacobian_max=_coerce_array(payload["jacobian_max"], name="jacobian_max", ndim=2),
                output_jacobian_min=(
                    _coerce_array(payload["output_jacobian_min"], name="output_jacobian_min", ndim=2)
                    if payload.get("output_jacobian_min") is not None
                    else None
                ),
                output_jacobian_max=(
                    _coerce_array(payload["output_jacobian_max"], name="output_jacobian_max", ndim=2)
                    if payload.get("output_jacobian_max") is not None
                    else None
                ),
            )
        else:
            raw_da = payload.get("delta_A_vertices")
            raw_dc = payload.get("delta_C_vertices")
            da_list = (
                [_coerce_array(m, name=f"delta_A_vertices[{i}]", ndim=2) for i, m in enumerate(raw_da)]
                if isinstance(raw_da, Sequence) and not isinstance(raw_da, (str, bytes)) and len(raw_da) > 0
                else [np.zeros((n_states, n_states), dtype=np.float64)]
            )
            dc_list = (
                [_coerce_array(m, name=f"delta_C_vertices[{i}]", ndim=2) for i, m in enumerate(raw_dc)]
                if isinstance(raw_dc, Sequence) and not isinstance(raw_dc, (str, bytes)) and len(raw_dc) > 0
                else None
            )
            spec = build_gradient_factorization_spec(
                a_list,
                c_list,
                delta_A_vertices=da_list,
                delta_C_vertices=dc_list,
            )

        # Função de pesos de premissa estritamente passiva (sem eval/exec, ADR-013)
        if payload.get("premise_weights") is not None:
            w_fixed = _coerce_array(payload["premise_weights"], name="premise_weights", ndim=1, shape=(n_rules,))
            if np.any(w_fixed < 0.0) or float(np.sum(w_fixed)) <= 0.0:
                raise ValidationError("premise_weights deve ser não negativo com soma positiva.")
            w_norm = w_fixed / float(np.sum(w_fixed))

            def _fixed_premise(_state: np.ndarray) -> np.ndarray:
                return w_norm

            premise_fn = _fixed_premise
        elif ts_obj is not None and n_rules == 2 and isinstance(ts_obj.domain, Mapping):
            bounds_map = ts_obj.domain.get("state_bounds", ts_obj.domain.get("bounds"))
            first_bound: tuple[float, float] | None = None
            if isinstance(bounds_map, Mapping) and len(ts_obj.state_names) > 0:
                b0 = bounds_map.get(ts_obj.state_names[0])
                if isinstance(b0, Sequence) and not isinstance(b0, (str, bytes)) and len(b0) == 2:
                    lo_b, hi_b = float(b0[0]), float(b0[1])
                    if math.isfinite(lo_b) and math.isfinite(hi_b) and hi_b > lo_b:
                        first_bound = (lo_b, hi_b)

            if first_bound is not None:
                lo_v, hi_v = first_bound
                span_v = hi_v - lo_v

                def _linear_two_rule_premise(state: np.ndarray) -> np.ndarray:
                    w1 = float(np.clip((float(state[0]) - lo_v) / span_v, 0.0, 1.0))
                    return np.array([1.0 - w1, w1], dtype=np.float64)

                premise_fn = _linear_two_rule_premise
            else:
                def _uniform_premise_2(_state: np.ndarray) -> np.ndarray:
                    return np.full(n_rules, 1.0 / n_rules, dtype=np.float64)

                premise_fn = _uniform_premise_2
        else:
            def _uniform_premise(_state: np.ndarray) -> np.ndarray:
                return np.full(n_rules, 1.0 / n_rules, dtype=np.float64)

            premise_fn = _uniform_premise

    raw_gains = payload.get("observer_gains", payload.get("observer_gains_L", payload.get("L_i")))
    if raw_gains is None or isinstance(raw_gains, (str, bytes)) or not isinstance(raw_gains, Sequence) or len(raw_gains) == 0:
        raise ValidationError("fuzzy.simulate_ts_unmeasured_observer exige 'observer_gains' (ou 'L_i').")
    gains_l = [_coerce_array(mat, name=f"observer_gains[{i}]", ndim=2) for i, mat in enumerate(raw_gains)]

    if "x0" not in payload or "x_hat0" not in payload:
        raise ValidationError("fuzzy.simulate_ts_unmeasured_observer exige 'x0' e 'x_hat0'.")
    x0_vec = _coerce_array(payload["x0"], name="x0", ndim=1)
    xh0_vec = _coerce_array(payload["x_hat0"], name="x_hat0", ndim=1)

    t_eval_arr: np.ndarray | None = None
    if payload.get("t_eval") is not None:
        t_eval_arr = _coerce_array(payload["t_eval"], name="t_eval", ndim=1)
        if t_eval_arr.size < 2 or not bool(np.all(np.diff(t_eval_arr) > 0.0)):
            raise ValidationError("t_eval deve conter ao menos 2 instantes estritamente crescentes.")
        t_span_pair = (float(t_eval_arr[0]), float(t_eval_arr[-1]))
        dt_sim = float(payload["dt"]) if payload.get("dt") is not None else float(np.median(np.diff(t_eval_arr)))
    else:
        raw_span = payload.get("t_span", [0.0, 5.0])
        if isinstance(raw_span, (str, bytes)) or not isinstance(raw_span, Sequence) or len(raw_span) != 2:
            raise ValidationError("t_span deve ser um par [t0, tf].")
        t_span_pair = (float(raw_span[0]), float(raw_span[1]))
        dt_raw = payload.get("dt", 0.02)
        if isinstance(dt_raw, bool) or not isinstance(dt_raw, (int, float, np.integer, np.floating)):
            raise ValidationError("dt deve ser número real positivo finito.")
        dt_sim = float(dt_raw)

    if not math.isfinite(dt_sim) or dt_sim <= 0.0:
        raise ValidationError(f"dt deve ser estritamente positivo e finito, recebido {dt_sim!r}.")
    if t_span_pair[1] <= t_span_pair[0]:
        raise ValidationError(f"t_span inválido: tf ({t_span_pair[1]}) deve ser > t0 ({t_span_pair[0]}).")

    n_steps_est = int(math.ceil((t_span_pair[1] - t_span_pair[0]) / dt_sim))
    if n_steps_est > 50_000:
        raise ResourceLimitError(
            message=f"Simulação excede limite seguro de 50000 passos (solicitado {n_steps_est}).",
            parameters={"n_steps": n_steps_est, "max_steps": 50_000},
        )

    conv_tol = _opt_finite_float(payload, options, ("convergence_tol",), default=1e-3)
    assert conv_tol is not None
    if conv_tol <= 0.0:
        raise ValidationError("convergence_tol deve ser > 0.")

    # Entrada u opcional ou realimentação por controller_gains / K_i
    u_fn: Callable[[float, np.ndarray], np.ndarray] | None = None
    raw_k = payload.get("controller_gains", payload.get("K_i"))
    if raw_k is not None:
        fb_sign_str = str(_pick_param(payload, options, "feedback_sign", "negative")).lower().strip()
        if fb_sign_str not in ("negative", "positive"):
            raise ValidationError(f"feedback_sign inválido: {fb_sign_str!r}.")
        s_val = -1.0 if fb_sign_str == "negative" else 1.0

        if use_auto_ts_spec:
            assert ts_obj is not None
            n_plant_rules = len(ts_obj.vertices)
            allowed_k_counts = {1, n_rules, n_plant_rules}
            if isinstance(raw_k, (str, bytes)) or not isinstance(raw_k, Sequence) or len(raw_k) not in allowed_k_counts:
                raise ValidationError(
                    f"controller_gains/K_i deve conter {sorted(allowed_k_counts)} matrizes."
                )
            k_list = [_coerce_array(mat, name=f"controller_gains[{i}]", ndim=2) for i, mat in enumerate(raw_k)]
            if len(k_list) == 1:
                k_single = k_list[0]

                def _single_k_u_fn(_t: float, x_cur: np.ndarray) -> np.ndarray:
                    return s_val * (k_single @ x_cur)

                u_fn = _single_k_u_fn
            elif len(k_list) == n_rules:
                cbs_k = build_ts_observer_simulation_callbacks(ts_obj, spec)
                p_out_cb = cbs_k["plant_output_fn"]
                m_prem_cb = cbs_k["measured_premise_fn"]

                def _meas_pdc_u_fn(_t: float, x_cur: np.ndarray) -> np.ndarray:
                    yk_cur = p_out_cb(x_cur, None)
                    wk_m = m_prem_cb(yk_cur, x_cur, None)
                    k_eff = sum((float(wk_m[i]) * k_list[i] for i in range(n_rules)), np.zeros_like(k_list[0]))
                    return s_val * (k_eff @ x_cur)

                u_fn = _meas_pdc_u_fn
            else:
                prem_vars_k, meas_p_k, unmeas_p_k = _extract_premise_lists(ts_obj)
                meas_set_k = set(meas_p_k)
                unmeas_set_k = set(unmeas_p_k)

                def _plant_pdc_u_fn(_t: float, x_cur: np.ndarray) -> np.ndarray:
                    wk_full = _eval_full_ts_weights_from_state(
                        ts_obj,
                        x_cur,
                        prem_vars=prem_vars_k,
                        meas_prem_set=meas_set_k,
                        unmeas_prem_set=unmeas_set_k,
                        measured_indices=spec.measured_indices,
                        unmeasured_indices=spec.unmeasured_indices,
                    )
                    k_eff = sum((float(wk_full[i]) * k_list[i] for i in range(n_plant_rules)), np.zeros_like(k_list[0]))
                    return s_val * (k_eff @ x_cur)

                u_fn = _plant_pdc_u_fn
        else:
            assert premise_fn is not None
            if isinstance(raw_k, (str, bytes)) or not isinstance(raw_k, Sequence) or len(raw_k) not in (1, n_rules):
                raise ValidationError(f"controller_gains/K_i deve conter 1 ou {n_rules} matrizes.")
            k_list = [_coerce_array(mat, name=f"controller_gains[{i}]", ndim=2) for i, mat in enumerate(raw_k)]
            if len(k_list) == 1 and n_rules > 1:
                k_list = [k_list[0] for _ in range(n_rules)]
            prem_legacy_fn = premise_fn

            def _pdc_u_fn(_t: float, x_cur: np.ndarray) -> np.ndarray:
                w = prem_legacy_fn(x_cur)
                k_eff = sum((float(w[i]) * k_list[i] for i in range(n_rules)), np.zeros_like(k_list[0]))
                return s_val * (k_eff @ x_cur)

            u_fn = _pdc_u_fn
    elif payload.get("u") is not None:
        u_raw = payload["u"]
        if isinstance(u_raw, (int, float, np.integer, np.floating)) and not isinstance(u_raw, bool):
            u_const = np.array([float(u_raw)], dtype=np.float64)
            if not np.all(np.isfinite(u_const)):
                raise ValidationError("u deve ser finito.")

            def _const_scalar_u(_t: float, _x: np.ndarray) -> np.ndarray:
                return u_const

            u_fn = _const_scalar_u
        else:
            u_arr_in = _coerce_array(u_raw, name="u")
            if u_arr_in.ndim == 1:
                u_vec_c = u_arr_in.copy()

                def _const_vec_u(_t: float, _x: np.ndarray) -> np.ndarray:
                    return u_vec_c

                u_fn = _const_vec_u
            elif u_arr_in.ndim == 2:
                n_u_rows = u_arr_in.shape[0]
                t0_u, tf_u = t_span_pair
                u_table = u_arr_in.copy()

                def _table_u(t_cur: float, _x: np.ndarray) -> np.ndarray:
                    frac = (t_cur - t0_u) / max(1e-12, tf_u - t0_u)
                    idx = int(np.clip(round(frac * (n_u_rows - 1)), 0, n_u_rows - 1))
                    return u_table[idx]

                u_fn = _table_u
            else:
                raise DimensionMismatchError(f"u deve ser escalar, 1D ou 2D, recebido {u_arr_in.ndim}D.")

    if use_auto_ts_spec:
        sim = simulate_ts_unmeasured_observer(
            spec,
            gains_l,
            x0=x0_vec,
            x_hat0=xh0_vec,
            t_span=t_span_pair,
            dt=dt_sim,
            u_fn=u_fn,
            B_vertices=b_list_override,
            ts_model=ts_obj,
            convergence_tol=conv_tol,
        )
    else:
        sim = simulate_ts_unmeasured_observer(
            spec,
            gains_l,
            x0=x0_vec,
            x_hat0=xh0_vec,
            t_span=t_span_pair,
            dt=dt_sim,
            u_fn=u_fn,
            premise_fn=premise_fn,
            B_vertices=b_list,
            convergence_tol=conv_tol,
        )

    t_out = sim["t"]
    x_out = sim["x"]
    xh_out = sim["x_hat"]
    y_out = sim["y"]
    yh_out = sim["y_hat"]
    e_out = sim["error"]
    err_norm = np.linalg.norm(e_out, axis=1)

    u_rows: list[np.ndarray] = []
    if u_fn is not None:
        for k_idx in range(t_out.size):
            u_rows.append(np.atleast_1d(u_fn(float(t_out[k_idx]), x_out[k_idx])))
    u_out_list = np.vstack(u_rows).tolist() if u_rows else []

    diagnostics = {
        "n_states": n_states,
        "n_outputs": n_outputs,
        "n_rules": n_rules,
        "n_steps": int(t_out.size),
        "initial_error_norm": float(err_norm[0]) if err_norm.size > 0 else 0.0,
        "max_error_norm": float(np.max(err_norm)) if err_norm.size > 0 else 0.0,
        "max_final_error": float(sim["max_final_error"]),
        "converged": bool(sim["converged"]),
        "convergence_tol": conv_tol,
    }
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="success",
        result={
            "t": t_out.tolist(),
            "x": x_out.tolist(),
            "x_hat": xh_out.tolist(),
            "e": e_out.tolist(),
            "error": e_out.tolist(),
            "error_norm": err_norm.tolist(),
            "y": y_out.tolist(),
            "y_hat": yh_out.tolist(),
            "u": u_out_list,
            "max_final_error": float(sim["max_final_error"]),
            "initial_error_norm": diagnostics["initial_error_norm"],
            "max_error_norm": diagnostics["max_error_norm"],
            "converged": bool(sim["converged"]),
            "n_steps": int(t_out.size),
        },
        assumptions={
            "code_executed": False,
            "integrator": "RK4",
            "dt": dt_sim,
            "t_span": [t_span_pair[0], t_span_pair[1]],
            "method": spec.method,
        },
        diagnostics=diagnostics,
        provenance=build_provenance("fuzzy.simulate_ts_unmeasured_observer"),
        warnings=[],
        error=None,
        fallback_algorithm="fuzzy.simulate_ts_unmeasured_observer",
    )


def _handle_fuzzy(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.fuzzy import evaluate, evaluate_surface, export_fml, fit_anfis, import_fml

    payload = req["payload"]
    op = req["operation"]

    if op == "fuzzy.derive_ts_unmeasured_observer_spec":
        return _handle_fuzzy_derive_ts_unmeasured_observer_spec(req, store)

    if op == "fuzzy.simulate_ts_unmeasured_observer":
        return _handle_fuzzy_simulate_ts_unmeasured_observer(req, store)

    if op == "fuzzy.fit_anfis":
        if "X" not in payload or "y" not in payload:
            raise ValidationError("Operação fuzzy.fit_anfis exige 'X' e 'y' no payload.")
        X_arr = _coerce_array(payload["X"], name="X")
        if X_arr.ndim == 1:
            X_arr = X_arr.reshape(-1, 1)
        elif X_arr.ndim != 2:
            raise DimensionMismatchError(f"X deve ser 1D ou 2D (N, n_inputs), recebido {X_arr.ndim}D.")
        y_arr = _coerce_array(payload["y"], name="y")
        if y_arr.ndim not in (1, 2) or (y_arr.ndim == 2 and y_arr.shape[1] < 1):
            raise DimensionMismatchError(
                f"y deve ser 1D (N,) ou 2D (N, n_outputs) com n_outputs >= 1, recebido {y_arr.ndim}D."
            )

        n_mfs = payload.get("n_mfs", 2)
        mf_type_raw = payload.get("mf_type", "gaussian")
        mf_type: str | list[str]
        if isinstance(mf_type_raw, str):
            mf_type = mf_type_raw
        elif isinstance(mf_type_raw, (list, tuple)):
            mf_type = [str(v) for v in mf_type_raw]
        else:
            raise ValidationError("mf_type deve ser string ou sequência de strings.")

        max_epochs_raw = payload.get("max_epochs", 30)
        if isinstance(max_epochs_raw, bool) or not isinstance(max_epochs_raw, int):
            raise ValidationError("max_epochs deve ser inteiro >= 1.")
        learning_rate = float(payload.get("learning_rate", 0.02))
        validation_split = float(payload.get("validation_split", 0.2))
        input_names = payload.get("input_names")
        output_name = str(payload.get("output_name", "y"))

        fit_kwargs: dict[str, Any] = {
            "n_mfs": n_mfs,
            "mf_type": mf_type,
            "max_epochs": max_epochs_raw,
            "learning_rate": learning_rate,
            "validation_split": validation_split,
            "input_names": input_names,
            "output_name": output_name,
        }
        if payload.get("output_names") is not None:
            fit_kwargs["output_names"] = payload["output_names"]
        if payload.get("X_val") is not None:
            X_val_arr = _coerce_array(payload["X_val"], name="X_val")
            if X_val_arr.ndim == 1:
                X_val_arr = X_val_arr.reshape(-1, 1)
            elif X_val_arr.ndim != 2:
                raise DimensionMismatchError(
                    f"X_val deve ser 1D ou 2D (N, n_inputs), recebido {X_val_arr.ndim}D."
                )
            fit_kwargs["X_val"] = X_val_arr
        if payload.get("y_val") is not None:
            y_val_arr = _coerce_array(payload["y_val"], name="y_val")
            if y_val_arr.ndim not in (1, 2) or (y_val_arr.ndim == 2 and y_val_arr.shape[1] < 1):
                raise DimensionMismatchError(
                    f"y_val deve ser 1D (N,) ou 2D (N, n_outputs) com n_outputs >= 1, recebido {y_val_arr.ndim}D."
                )
            fit_kwargs["y_val"] = y_val_arr
        if payload.get("early_stopping_patience") is not None:
            patience_raw = payload["early_stopping_patience"]
            if isinstance(patience_raw, bool) or not isinstance(patience_raw, int):
                raise ValidationError("early_stopping_patience deve ser inteiro.")
            fit_kwargs["early_stopping_patience"] = patience_raw
        if payload.get("seed") is not None:
            seed_raw = payload["seed"]
            if isinstance(seed_raw, bool) or not isinstance(seed_raw, int):
                raise ValidationError("seed deve ser inteiro.")
            fit_kwargs["seed"] = seed_raw
        if payload.get("rcond") is not None:
            fit_kwargs["rcond"] = float(payload["rcond"])

        res = fit_anfis(X_arr, y_arr, **fit_kwargs)
        if res.status != "failure" and res.data is not None and isinstance(res.data, Mapping):
            result_data = dict(res.data)
            fs_raw = result_data.get("fuzzy_system")
            fs_obj: FuzzySystem | None = None
            if isinstance(fs_raw, FuzzySystem):
                fs_obj = fs_raw
                result_data["fuzzy_system"] = fs_obj.to_dict()
            elif isinstance(fs_raw, Mapping) and fs_raw.get("kind") == "FuzzySystem":
                fs_obj = restore_model(fs_raw)
            if fs_obj is not None and store is not None:
                _store_put_object(store, req["project_id"], fs_obj)
                result_data["fuzzy_system_ref"] = {"id": fs_obj.id, "revision": fs_obj.revision}
            return _build_rpc_response(
                request_id=req["request_id"],
                project_id=req["project_id"],
                project_revision=req["project_revision"],
                status=res.status,
                result=result_data,
                assumptions=res.assumptions,
                diagnostics=res.diagnostics,
                provenance=res.provenance,
                warnings=res.warnings,
                error=res.error,
                fallback_algorithm="fuzzy.fit_anfis",
            )

        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm="fuzzy.fit_anfis",
        )

    if op == "fuzzy.import_fml":
        xml_content = payload.get("xml_content", payload.get("xml"))
        if not isinstance(xml_content, str):
            raise ValidationError("fuzzy.import_fml exige 'xml_content' em string.")
        res = import_fml(xml_content)
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm="fuzzy.import_fml",
        )

    system = _resolve_from_store_or_inline(
        payload,
        inline_keys=("system", "plant", "model"),
        ref_keys=("system_ref", "plant_ref", "model_ref"),
        store=store,
        project_id=req["project_id"],
    )
    if system is None:
        raise ValidationError(f"Operação {op} exige 'system' FuzzySystem (ou system_ref).")

    if op == "fuzzy.export_fml":
        res = export_fml(system)
    elif op == "fuzzy.evaluate_surface" or (op == "fuzzy.evaluate" and "inputs" not in payload):
        n_pts = int(payload.get("n_points", payload.get("grid_points", 25)))
        grid_res = int(payload.get("grid_resolution", 101))
        surface_output_name = payload.get("output_name")
        if surface_output_name is not None and not isinstance(surface_output_name, str):
            raise ValidationError("output_name em fuzzy.evaluate_surface deve ser string ou None.")
        res = evaluate_surface(
            system,
            input_axes=payload.get("input_axes"),
            fixed_inputs=payload.get("fixed_inputs"),
            output_name=surface_output_name,
            n_points=n_pts,
            grid_resolution=grid_res,
        )
    else:
        res = evaluate(
            system,
            payload["inputs"],
            grid_resolution=int(payload.get("grid_resolution", 201)),
            saturate_inputs=bool(payload.get("saturate_inputs", True)),
            coupled_mamdani=bool(payload.get("coupled_mamdani", False)),
        )

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=op,
    )


def _handle_ts_derivation(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.fuzzy.femt import derive_ts_femt
    from control_lab.fuzzy.sector_nonlinearity import analyze_sector_premises, derive_ts_sector
    from control_lab.fuzzy.tpmt import derive_ts_tpmt

    del store
    operation = req["operation"]
    engines = {
        "fuzzy.analyze_sector_premises": analyze_sector_premises,
        "fuzzy.derive_ts_sector": derive_ts_sector,
        "fuzzy.derive_ts_tpmt": derive_ts_tpmt,
        "fuzzy.derive_ts_femt": derive_ts_femt,
    }
    engine = engines[operation]
    try:
        arguments = inspect.signature(engine).bind(**req["payload"])
    except TypeError as exc:
        raise ValidationError(f"Payload inválido para {operation}: {exc}.") from exc

    return _result_to_rpc_response(
        engine(*arguments.args, **arguments.kwargs),
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=operation,
    )


def _handle_export_ts_derivation_script(req: dict[str, Any], store: Any) -> dict[str, Any]:
    operation = req["operation"]
    payload = req["payload"]
    extra = set(payload) - {"model", "model_ref", "language"}
    if extra:
        raise ValidationError(f"Campos extras não suportados em {operation}: {sorted(extra)}.")
    if (payload.get("model") is None) == (payload.get("model_ref") is None):
        raise ValidationError(f"{operation} exige exatamente um entre 'model' e 'model_ref'.")

    language = payload.get("language")
    if language not in ("python", "matlab"):
        raise ValidationError("payload.language deve ser 'python' ou 'matlab'.")
    model = _resolve_from_store_or_inline(
        payload,
        inline_keys=("model",),
        ref_keys=("model_ref",),
        store=store,
        project_id=req["project_id"],
    )
    if not isinstance(model, TSStateSpace):
        raise ValidationError(f"{operation} exige um modelo TSStateSpace.")

    from control_lab.io.ts_derivation import export_ts_derivation_script

    extension, media_type = ("py", "text/x-python") if language == "python" else ("m", "text/x-matlab")
    result = Result(
        status="success",
        data={
            "script": export_ts_derivation_script(model, language),
            "filename": f"controllab_ts_derivation.{extension}",
            "media_type": media_type,
            "language": language,
            "code_executed": False,
            "requires_explicit_user_execution": True,
        },
        provenance=build_provenance(operation, model_revision=model.revision),
    )
    return _result_to_rpc_response(
        result,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=operation,
    )


def _resolve_sdp_problem_from_payload(
    payload: Mapping[str, Any],
    *,
    store: Any,
    project_id: str,
) -> Any:
    from control_lab.optimization import (
        CanonicalSDPProblem,
        continuous_stabilization_lmi,
        lqr_lmi,
        hinf_brl_lmi,
        regional_pole_placement_lmi,
        ts_pdc_stabilization_lmi,
    )

    if "problem" in payload and payload["problem"] is not None:
        prob = payload["problem"]
        if isinstance(prob, CanonicalSDPProblem):
            return prob
        if isinstance(prob, Mapping):
            if "canonical_sdp" in prob:
                return CanonicalSDPProblem.from_fixture_case(prob)
            return CanonicalSDPProblem.from_dict(prob)
        raise ValidationError("Campo 'problem' deve ser CanonicalSDPProblem ou dict compatível.")

    if "canonical_sdp" in payload and payload["canonical_sdp"] is not None:
        return CanonicalSDPProblem.from_fixture_case({"canonical_sdp": payload["canonical_sdp"]})

    template = payload.get("template")
    if isinstance(template, str) and template.strip():
        t_key = template.strip().lower()
        if t_key in ("quadratic_stabilization", "continuous_stabilization", "decay_rate"):
            plant_obj, mats = _resolve_plant_or_matrices(payload, store=store, project_id=project_id, require_B=True)
            alpha = float(payload.get("alpha", 0.0 if t_key != "decay_rate" else 0.5))
            fb_sign = str(payload.get("feedback_sign", "positive"))
            if plant_obj is not None:
                return continuous_stabilization_lmi(plant_obj, alpha=alpha, feedback_sign=fb_sign)
            return continuous_stabilization_lmi(mats["A"], mats["B"], alpha=alpha, feedback_sign=fb_sign)
        if t_key == "lqr_lmi":
            plant_obj, mats = _resolve_plant_or_matrices(payload, store=store, project_id=project_id, require_B=True)
            return lqr_lmi(plant_obj if plant_obj is not None else mats["A"],
                           None if plant_obj is not None else mats["B"],
                           Q_cost=_coerce_array(payload["Q_cost"], name="Q_cost", ndim=2) if "Q_cost" in payload else None,
                           R_cost=_coerce_array(payload["R_cost"], name="R_cost", ndim=2) if "R_cost" in payload else None,
                           feedback_sign=str(payload.get("feedback_sign", "negative")))
        if t_key == "regional_pole_placement":
            plant_obj, mats = _resolve_plant_or_matrices(payload, store=store, project_id=project_id, require_B=True)
            radius = float(payload["radius"])
            alpha_opt: float | None = float(payload["alpha"]) if payload.get("alpha") is not None else None
            fb_sign = str(payload.get("feedback_sign", "positive"))
            if plant_obj is not None:
                return regional_pole_placement_lmi(plant_obj, radius=radius, alpha=alpha_opt, feedback_sign=fb_sign)
            return regional_pole_placement_lmi(mats["A"], mats["B"], radius=radius, alpha=alpha_opt, feedback_sign=fb_sign)
        if t_key == "hinf_brl":
            for k in ("A", "B1", "B2", "C1"):
                if k not in payload:
                    raise ValidationError(f"Template hinf_brl exige matriz '{k}'.")
            return hinf_brl_lmi(
                _coerce_array(payload["A"], name="A", ndim=2),
                _coerce_array(payload["B1"], name="B1", ndim=2),
                _coerce_array(payload["B2"], name="B2", ndim=2),
                _coerce_array(payload["C1"], name="C1", ndim=2),
                D11=_coerce_array(payload["D11"], name="D11", ndim=2) if payload.get("D11") is not None else None,
                D12=_coerce_array(payload["D12"], name="D12", ndim=2) if payload.get("D12") is not None else None,
                gamma=float(payload["gamma"]) if payload.get("gamma") is not None else None,
                feedback_sign=str(payload.get("feedback_sign", "positive")),
            )
        if t_key == "ts_pdc_stabilization":
            ts_obj = _resolve_from_store_or_inline(
                payload,
                inline_keys=("ts_model", "plant"),
                ref_keys=("ts_model_ref", "plant_ref"),
                store=store,
                project_id=project_id,
            )
            if not isinstance(ts_obj, TSStateSpace):
                raise UnsupportedModelError("ts_pdc_stabilization exige modelo TSStateSpace.")
            return ts_pdc_stabilization_lmi(
                ts_obj,
                alpha=float(payload.get("alpha", 0.0)),
                feedback_sign=str(payload.get("feedback_sign", "positive")),
                premise_estimator=payload.get("premise_estimator"),
            )
        raise ValidationError(f"Template SDP desconhecido: {template!r}.")

    raise ValidationError(
        "Operação de otimização exige 'problem', 'canonical_sdp' ou 'template' com planta."
    )


def _handle_optimization_ts_unmeasured_observer_lmi(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.fuzzy.ts_observer import (
        TSUnmeasuredObserverSpec,
        build_dmvt_nonlinearity_spec,
        derive_ts_unmeasured_observer_spec,
    )
    from control_lab.optimization import solve
    from control_lab.optimization.modeling.templates import (
        recover_ts_observer_gains,
        ts_unmeasured_observer_lmi,
    )

    payload = req["payload"]
    options = req["options"]

    ts_obj, a_list, c_list, b_list = _extract_ts_observer_matrices(
        payload,
        store=store,
        project_id=req["project_id"],
        require_ts_continuous=True,
    )

    method_val = _resolve_ts_observer_method(payload, options, ts_obj=ts_obj, infer_user_defined=True)
    da_in, dc_in, meas_idx_list, max_sec_int, n_samp_int = _parse_ts_observer_spec_options(payload, options)

    spec: TSUnmeasuredObserverSpec | None = None
    da_list: list[np.ndarray] | None = None
    dc_list: list[np.ndarray] | None = None
    lipschitz_used: float | None = None

    if payload.get("jacobian_min") is not None or payload.get("jacobian_max") is not None:
        if payload.get("jacobian_min") is None or payload.get("jacobian_max") is None:
            raise ValidationError("jacobian_min e jacobian_max devem ser fornecidos em conjunto.")
        n_states = int(a_list[0].shape[0])
        n_outputs = int(c_list[0].shape[0])
        n_rules = len(a_list)
        dmvt_spec = build_dmvt_nonlinearity_spec(
            a_list,
            c_list,
            jacobian_min=_coerce_array(payload["jacobian_min"], name="jacobian_min", ndim=2),
            jacobian_max=_coerce_array(payload["jacobian_max"], name="jacobian_max", ndim=2),
            output_jacobian_min=(
                _coerce_array(payload["output_jacobian_min"], name="output_jacobian_min", ndim=2)
                if payload.get("output_jacobian_min") is not None
                else None
            ),
            output_jacobian_max=(
                _coerce_array(payload["output_jacobian_max"], name="output_jacobian_max", ndim=2)
                if payload.get("output_jacobian_max") is not None
                else None
            ),
            measured_indices=meas_idx_list,
            max_sector_vertices=max_sec_int,
        )
        dmvt_pairs = [(da_m, dc_m) for da_m in dmvt_spec.delta_A_vertices for dc_m in dmvt_spec.delta_C_vertices]
        if len(dmvt_pairs) > max_sec_int:
            raise ValidationError(
                message=(
                    f"Número de vértices setoriais DMVT conjuntos ({len(dmvt_pairs)}) "
                    f"excede max_sector_vertices={max_sec_int}."
                ),
                parameters={"n_vertices": len(dmvt_pairs), "max_sector_vertices": max_sec_int},
            )
        da_list = [p[0] for p in dmvt_pairs]
        dc_list = [p[1] for p in dmvt_pairs]
    elif ts_obj is not None:
        spec = derive_ts_unmeasured_observer_spec(
            ts_obj,
            method=method_val,
            delta_A_vertices=da_in,
            delta_C_vertices=dc_in,
            measured_indices=meas_idx_list,
            max_sector_vertices=max_sec_int,
            n_sample_points=n_samp_int,
        )
        a_list = list(spec.A_vertices)
        c_list = list(spec.C_vertices)
        if len(c_list) == 1 and len(a_list) > 1:
            c_list = [c_list[0] for _ in range(len(a_list))]
        b_list = list(spec.B_vertices) if spec.B_vertices is not None else None
        da_list = list(spec.delta_A_vertices)
        dc_list = list(spec.delta_C_vertices)
        n_states = int(spec.n_states)
        n_outputs = int(spec.n_outputs)
        n_rules = len(a_list)

        lip_val = _opt_finite_float(payload, options, ("lipschitz_bound", "gamma"), default=None)
        if lip_val is not None:
            if lip_val < 0.0:
                raise ValidationError(f"lipschitz_bound/gamma deve ser >= 0, recebido {lip_val!r}.")
            lipschitz_used = lip_val
            if lip_val > 0.0 and all(bool(np.allclose(m, 0.0, atol=1e-15, rtol=0.0)) for m in da_list):
                eye_n = np.eye(n_states, dtype=np.float64)
                da_list = [-lip_val * eye_n, lip_val * eye_n]
                if dc_list is not None and len(dc_list) == 1:
                    dc_list = [dc_list[0], dc_list[0]]
    else:
        n_states = int(a_list[0].shape[0])
        n_outputs = int(c_list[0].shape[0])
        n_rules = len(a_list)
        da_list = da_in
        dc_list = dc_in

        lip_val = _opt_finite_float(payload, options, ("lipschitz_bound", "gamma"), default=None)
        if lip_val is not None:
            if lip_val < 0.0:
                raise ValidationError(f"lipschitz_bound/gamma deve ser >= 0, recebido {lip_val!r}.")
            lipschitz_used = lip_val
            if da_list is None and lip_val > 0.0:
                eye_n = np.eye(n_states, dtype=np.float64)
                da_list = [-lip_val * eye_n, lip_val * eye_n]

        if method_val == "user_defined" and da_list is None:
            raise ValidationError("Modo 'user_defined' exige 'delta_A_vertices' explícito.")

    alpha_val = _opt_finite_float(payload, options, ("alpha", "decay_rate"), default=0.0)
    eps_lmi_val = _opt_finite_float(payload, options, ("eps_lmi",), default=1e-4)
    eps_p_val = _opt_finite_float(payload, options, ("eps_p",), default=1e-4)
    assert alpha_val is not None and eps_lmi_val is not None and eps_p_val is not None

    solve_flag = payload.get("solve", True)
    if not isinstance(solve_flag, bool):
        raise ValidationError("Parâmetro 'solve' deve ser booleano.")

    problem = ts_unmeasured_observer_lmi(
        a_list,
        c_list,
        delta_A_vertices=da_list,
        delta_C_vertices=dc_list,
        alpha=alpha_val,
        eps_lmi=eps_lmi_val,
        eps_p=eps_p_val,
        method=method_val,
    )

    meas_a_ser = [m.tolist() for m in a_list]
    meas_c_ser = [m.tolist() for m in c_list]
    da_ser = [m.tolist() for m in da_list] if da_list is not None else []
    dc_ser = [m.tolist() for m in dc_list] if dc_list is not None else []
    meas_prems_out = list(spec.measured_premises) if spec is not None else []
    unmeas_prems_out = list(spec.unmeasured_premises) if spec is not None else []

    if not solve_flag:
        return _build_rpc_response(
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            status="success",
            result={
                "solved": False,
                "problem": problem.to_dict(),
                "n_rules": n_rules,
                "n_measured_rules": n_rules,
                "n_states": n_states,
                "n_outputs": n_outputs,
                "alpha": alpha_val,
                "method": method_val,
                "measured_A_vertices": meas_a_ser,
                "measured_C_vertices": meas_c_ser,
                "delta_A_vertices": da_ser,
                "delta_C_vertices": dc_ser,
                "measured_premises": meas_prems_out,
                "unmeasured_premises": unmeas_prems_out,
            },
            assumptions={
                "template": "ts_unmeasured_observer_lmi",
                "method": method_val,
                "alpha": alpha_val,
                "lipschitz_bound": lipschitz_used,
                "ts_kind": ts_obj.kind if ts_obj is not None else "explicit_vertices",
            },
            diagnostics={
                "n_vars": problem.n_vars,
                "n_rules": n_rules,
                "n_measured_rules": n_rules,
                "n_perturbations": int(problem.metadata.get("n_perturbations", 1)),
            },
            provenance=build_provenance("optimization.ts_unmeasured_observer_lmi"),
            warnings=[],
            error=None,
            fallback_algorithm="optimization.ts_unmeasured_observer_lmi",
        )

    backend = _pick_param(payload, options, "backend", "auto")
    solver_opts = payload.get("solver_options")
    tols = payload.get("tolerances", options.get("tolerances"))
    sol_res = solve(
        problem,
        backend=backend,
        options=solver_opts,
        tolerances=tols,
        verify_solution=True,
        raise_on_error=False,
    )
    if sol_res.status == "failure" or sol_res.data is None:
        return _result_to_rpc_response(
            sol_res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm="optimization.ts_unmeasured_observer_lmi",
        )

    sol_data = dict(sol_res.data)
    raw_ver = sol_data.get("verification")
    ver_data: dict[str, Any] = dict(raw_ver) if isinstance(raw_ver, Mapping) else {}
    audit_feas = ver_data.get("audit_feasibility")
    cert_status = ver_data.get("certificate_status", sol_data.get("certificate_status"))

    if (
        sol_data.get("x") is None
        or audit_feas == "violated"
        or cert_status == "failed_validation"
        or sol_res.status == "inconclusive"
    ):
        return _result_to_rpc_response(
            sol_res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm="optimization.ts_unmeasured_observer_lmi",
        )

    x_vec = _coerce_array(sol_data["x"], name="x", ndim=1)
    vars_map = problem.reconstruct_variables(x_vec)
    p_mat = 0.5 * (vars_map["P"] + vars_map["P"].T)
    p_eigs = np.linalg.eigvalsh(p_mat)
    p_min_eig = float(np.min(p_eigs))
    if not math.isfinite(p_min_eig) or p_min_eig <= 0.0:
        raise HypothesisViolatedError(
            f"Matriz de Lyapunov P recuperada não é estritamente definida positiva (min_eig={p_min_eig:.3e})."
        )

    gains_l = recover_ts_observer_gains(problem, x_vec)
    for idx_g, gain_mat in enumerate(gains_l):
        if not np.all(np.isfinite(gain_mat)):
            raise HypothesisViolatedError(f"Ganho de observador L_{idx_g} recuperado contém valores não finitos.")

    gains_serialized = [g.tolist() for g in gains_l]

    a_zero_nom: np.ndarray = np.zeros((n_states, n_states), dtype=np.float64)
    a_nom: np.ndarray = sum(a_list, a_zero_nom) / float(len(a_list))
    c_full_obs = c_list if len(c_list) == len(a_list) else [c_list[0] for _ in a_list]
    c_zero_nom: np.ndarray = np.zeros((n_outputs, n_states), dtype=np.float64)
    c_nom: np.ndarray = sum(c_full_obs, c_zero_nom) / float(len(c_full_obs))
    l_zero_nom: np.ndarray = np.zeros((n_states, n_outputs), dtype=np.float64)
    l_nom: np.ndarray = sum(gains_l, l_zero_nom) / float(len(gains_l))
    ac_obs: np.ndarray = a_nom - (l_nom @ c_nom)

    b_full_obs: list[np.ndarray] | None = None
    if b_list is not None and len(b_list) > 0 and b_list[0].shape[1] >= 1:
        b_full_obs = b_list if len(b_list) == len(a_list) else [b_list[0] for _ in a_list]
        m_in = int(b_full_obs[0].shape[1])
        b_zero_nom: np.ndarray = np.zeros((n_states, m_in), dtype=np.float64)
        b_nom: np.ndarray = sum(b_full_obs, b_zero_nom) / float(len(b_full_obs))
        bc_obs: np.ndarray = np.hstack([l_nom, b_nom])
        ports_obs: dict[str, Any] = {
            "inputs": [
                {"name": "y", "role": "y", "size": n_outputs},
                {"name": "u", "role": "u_ff", "size": m_in},
            ],
            "outputs": [{"name": "x_hat", "role": "aux", "size": n_states}],
        }
    else:
        bc_obs = l_nom
        ports_obs = {
            "inputs": [{"name": "y", "role": "y", "size": n_outputs}],
            "outputs": [{"name": "x_hat", "role": "aux", "size": n_states}],
        }

    cc_obs: np.ndarray = np.eye(n_states, dtype=np.float64)
    dc_obs: np.ndarray = np.zeros((n_states, int(bc_obs.shape[1])), dtype=np.float64)
    state_names_obs = (
        [f"{nm}_hat" for nm in ts_obj.state_names]
        if ts_obj is not None
        else [f"x{i + 1}_hat" for i in range(n_states)]
    )
    raw_obs_id = payload.get("observer_id")
    if isinstance(raw_obs_id, str) and raw_obs_id.strip():
        obs_id: str | None = raw_obs_id.strip()
    elif ts_obj is not None:
        obs_id = f"obs-ts-{ts_obj.id}"
    else:
        obs_id = None

    prov_obs = build_provenance(
        "optimization.ts_unmeasured_observer_lmi",
        model_revision=ts_obj.revision if ts_obj is not None else None,
        ts_observer={
            "observer_kind": "TSUnmeasuredObserver",
            "method": method_val,
            "alpha": alpha_val,
            "n_measured_rules": n_rules,
            "n_perturbations": int(problem.metadata.get("n_perturbations", 1)),
            "L_i": gains_serialized,
            "P": p_mat.tolist(),
            "P_min_eigenvalue": p_min_eig,
            "measured_A_vertices": meas_a_ser,
            "measured_C_vertices": meas_c_ser,
            **({"measured_B_vertices": [value.tolist() for value in b_full_obs]} if b_full_obs else {}),
            "delta_A_vertices": da_ser,
            "delta_C_vertices": dc_ser,
            "measured_premises": meas_prems_out,
            "unmeasured_premises": unmeas_prems_out,
            "plant_ref": {"id": ts_obj.id, "revision": ts_obj.revision} if ts_obj is not None else None,
        },
    )
    obs_ctrl = DynamicController(
        Ac=ac_obs,
        Bc=bc_obs,
        Cc=cc_obs,
        Dc=dc_obs,
        feedback_sign="negative",
        ports=ports_obs,
        interconnection_scheme="observer_based",
        dt=None,
        id=obs_id,
        state_names=state_names_obs,
        provenance=prov_obs,
    )
    obs_dict = obs_ctrl.to_dict()
    DynamicController.from_dict(obs_dict)
    if store is not None:
        _store_put_object(store, req["project_id"], obs_ctrl)

    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status=sol_res.status,
        result={
            "solved": True,
            "problem": problem.to_dict(),
            "solution": sol_data,
            "verification": dict(ver_data),
            "certificate_status": cert_status,
            "audit_feasibility": audit_feas,
            "P": p_mat.tolist(),
            "L_i": gains_serialized,
            "observer_gains_L": gains_serialized,
            "P_min_eigenvalue": p_min_eig,
            "n_rules": n_rules,
            "n_measured_rules": n_rules,
            "n_states": n_states,
            "n_outputs": n_outputs,
            "alpha": alpha_val,
            "method": method_val,
            "measured_A_vertices": meas_a_ser,
            "measured_C_vertices": meas_c_ser,
            "delta_A_vertices": da_ser,
            "delta_C_vertices": dc_ser,
            "measured_premises": meas_prems_out,
            "unmeasured_premises": unmeas_prems_out,
            "observer_controller": obs_dict,
            "observer_controller_ref": {"id": obs_ctrl.id, "revision": obs_ctrl.revision},
        },
        assumptions={
            "template": "ts_unmeasured_observer_lmi",
            "method": method_val,
            "alpha": alpha_val,
            "lipschitz_bound": lipschitz_used,
            "ts_kind": ts_obj.kind if ts_obj is not None else "explicit_vertices",
            "gain_recovery_via_linear_solve": True,
        },
        diagnostics={
            **dict(sol_res.diagnostics),
            "P_min_eigenvalue": p_min_eig,
            "n_rules": n_rules,
            "n_measured_rules": n_rules,
            "n_states": n_states,
            "n_outputs": n_outputs,
        },
        provenance=sol_res.provenance,
        warnings=sol_res.warnings,
        error=sol_res.error,
        fallback_algorithm="optimization.ts_unmeasured_observer_lmi",
    )


def _handle_optimization(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.optimization import describe_solver_capabilities, solve, verify

    payload = req["payload"]
    options = req["options"]
    op = req["operation"]

    if op == "optimization.ts_unmeasured_observer_lmi":
        return _handle_optimization_ts_unmeasured_observer_lmi(req, store)

    if op == "optimization.capabilities":
        backend = str(_pick_param(payload, options, "backend", "auto"))
        caps = describe_solver_capabilities(backend)
        return _build_rpc_response(
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            status="success",
            result={"capabilities": caps},
            assumptions={"backend": backend},
            diagnostics={},
            provenance=build_provenance("optimization.capabilities"),
            warnings=[],
            error=None,
            fallback_algorithm="optimization.capabilities",
        )

    problem = _resolve_sdp_problem_from_payload(payload, store=store, project_id=req["project_id"])
    tols = payload.get("tolerances", options.get("tolerances"))

    if op == "optimization.verify":
        sol_raw = payload.get("solution", payload)
        sol_dict = dict(sol_raw) if isinstance(sol_raw, Mapping) else sol_raw
        if isinstance(sol_dict, dict):
            if "x" in sol_dict and sol_dict["x"] is not None:
                sol_dict["x"] = _coerce_array(sol_dict["x"], name="x", ndim=1)
            for list_key in ("dual_Z", "farkas_Z"):
                if list_key in sol_dict and isinstance(sol_dict[list_key], list):
                    sol_dict[list_key] = [
                        _coerce_array(item, name=f"{list_key}[{i}]", ndim=2)
                        for i, item in enumerate(sol_dict[list_key])
                    ]
            for vec_key in (
                "dual_eq",
                "dual_ineq",
                "farkas_eq",
                "farkas_ineq",
                "recession_direction",
                "feasible_x0",
            ):
                if vec_key in sol_dict and sol_dict[vec_key] is not None:
                    sol_dict[vec_key] = _coerce_array(sol_dict[vec_key], name=vec_key, ndim=1)

        claimed = payload.get("claimed_status")
        res = verify(
            problem,
            sol_dict,
            claimed_status=claimed,
            tolerances=tols,
            raise_on_error=False,
        )
        return _result_to_rpc_response(
            res,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm="optimization.verification.verify",
        )

    if op in ("optimization.export_cvxpy", "optimization.export_yalmip"):
        from control_lab.optimization import export_to_cvxpy_script, export_to_yalmip_script
        is_python = op == "optimization.export_cvxpy"
        script = export_to_cvxpy_script(problem) if is_python else export_to_yalmip_script(problem)
        return _build_rpc_response(
            request_id=req["request_id"], project_id=req["project_id"],
            project_revision=req["project_revision"], status="success",
            result={"script": script, "filename": "controllab_sdp.py" if is_python else "controllab_sdp.m",
                    "media_type": "text/x-python" if is_python else "text/plain"},
            assumptions={"offline_execution": True}, diagnostics={},
            provenance=build_provenance(op), warnings=[], error=None, fallback_algorithm=op,
        )

    # optimization.solve
    backend = _pick_param(payload, options, "backend", "auto")
    solver_opts = payload.get("solver_options")
    verify_sol = bool(_pick_param(payload, options, "verify_solution", True))
    res = solve(
        problem,
        backend=backend,
        options=solver_opts,
        tolerances=tols,
        verify_solution=verify_sol,
        raise_on_error=False,
    )
    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm="optimization.solve",
    )


def _handle_file(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.io.rpc import dispatch_file

    payload = req["payload"]
    if req["operation"] == "io.export_pvm":
        from control_lab.io.pvm import TS_PDC_RUNTIME_PROFILE

        if payload.get("runtime_profile") == TS_PDC_RUNTIME_PROFILE:
            payload = dict(payload)
            for field, expected in (("plant", TSStateSpace), ("controller", PDCController)):
                ref_key = f"{field}_ref"
                if ref_key not in payload:
                    continue
                if field in payload:
                    raise ValidationError(f"Informe {field} ou {ref_key}, sem duplicar a seleção.")
                ref = payload[ref_key]
                obj_id, revision = _parse_ref(ref, field_name=ref_key)
                if set(ref) != {"id", "revision"}:
                    raise ValidationError(f"{ref_key} deve conter somente id e revision.")
                obj = _resolve_from_store_or_inline(
                    payload,
                    inline_keys=(),
                    ref_keys=(ref_key,),
                    store=store,
                    project_id=req["project_id"],
                )
                if obj is None or not isinstance(obj, expected) or (obj.id, obj.revision) != (obj_id, revision):
                    raise ValidationError(
                        f"{ref_key} deve identificar a revisão exata de {expected.__name__}."
                    )
                payload[field] = obj.to_dict()
                del payload[ref_key]
    result = dispatch_file(req["operation"], payload, req["project_id"], req["project_revision"])
    return _result_to_rpc_response(
        result, request_id=req["request_id"], project_id=req["project_id"],
        project_revision=req["project_revision"], fallback_algorithm=req["operation"],
    )


def _handle_export_pathsim_script(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from dataclasses import replace

    from control_lab.io.pvm import generate_pathsim_script

    payload = req["payload"]
    allowed_keys = {
        "plant",
        "plant_ref",
        "fuzzy_system",
        "fuzzy_system_ref",
        "system",
        "system_ref",
        "model",
        "model_ref",
        "controller",
        "controller_ref",
        "scenario",
        "filename",
    }
    extra = set(payload.keys()) - allowed_keys
    if extra:
        raise ValidationError(
            message=f"Campos extras não suportados em io.export_pathsim_script: {sorted(extra)}.",
            parameters={"extra_fields": sorted(extra)},
        )

    plant_obj = _resolve_from_store_or_inline(
        payload,
        inline_keys=("plant", "fuzzy_system", "system", "model"),
        ref_keys=("plant_ref", "fuzzy_system_ref", "system_ref", "model_ref"),
        store=store,
        project_id=req["project_id"],
    )
    if plant_obj is None:
        raise ValidationError(
            message=(
                "io.export_pathsim_script exige 'plant'/'plant_ref' ou "
                "'fuzzy_system'/'system_ref'."
            ),
            next_step="Envie um modelo canônico (TSStateSpace, FuzzySystem ou StateSpace) no payload ou via store.",
        )

    ctrl_obj = _resolve_from_store_or_inline(
        payload,
        inline_keys=("controller",),
        ref_keys=("controller_ref",),
        store=store,
        project_id=req["project_id"],
    )

    scenario = payload.get("scenario")
    if scenario is not None and not isinstance(scenario, Mapping):
        raise ValidationError("payload.scenario deve ser um objeto JSON (Mapping) ou null.")

    raw_filename = payload.get("filename")
    if raw_filename is not None:
        if not isinstance(raw_filename, str) or not raw_filename.strip():
            raise ValidationError("payload.filename deve ser string não vazia quando fornecido.")
        filename = raw_filename.strip()
        if not filename.endswith(".py"):
            filename = f"{filename}.py"
    else:
        filename = "controllab_pathsim_simulation.py"

    res = generate_pathsim_script(
        plant_obj,
        controller=ctrl_obj,
        scenario=scenario,
        raise_on_error=False,
    )
    if res.status != "failure" and res.data is not None:
        enriched = dict(res.data)
        enriched["filename"] = filename
        enriched["media_type"] = "text/x-python"
        enriched["code_executed"] = False
        enriched["requires_explicit_user_execution"] = True
        enriched["language"] = "python"
        res = replace(res, data=enriched)

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm="io.export_pathsim_script",
    )


def _handle_io_extract_lti_from_pvm(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.io.pvm import DEFAULT_MAX_PVM_BYTES, extract_lti_from_pvm, load_pvm

    payload = req["payload"]
    allowed_keys = {"pvm", "bytes_base64"}
    extra = set(payload.keys()) - allowed_keys
    if extra:
        raise ValidationError(
            message=f"Campos extras não suportados em io.extract_lti_from_pvm: {sorted(extra)}.",
            parameters={"extra_fields": sorted(extra)},
        )

    has_pvm = "pvm" in payload and payload["pvm"] is not None
    has_b64 = "bytes_base64" in payload and payload["bytes_base64"] is not None
    if has_pvm == has_b64:
        raise ValidationError(
            "io.extract_lti_from_pvm exige exatamente um entre 'pvm' (dict/JSON string) ou 'bytes_base64'."
        )

    raw_source: Mapping[str, Any] | str | bytes
    if has_b64:
        encoded = payload["bytes_base64"]
        if not isinstance(encoded, str) or not encoded:
            raise ValidationError("bytes_base64 deve conter um arquivo .pvm codificado em base64.")
        if len(encoded) > 4 * ((DEFAULT_MAX_PVM_BYTES + 2) // 3):
            raise ResourceLimitError("Arquivo .pvm codificado excede o limite do formato.")
        try:
            decoded = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValidationError("bytes_base64 inválido em io.extract_lti_from_pvm.") from exc
        if len(decoded) > DEFAULT_MAX_PVM_BYTES:
            raise ResourceLimitError("Arquivo .pvm decodificado excede o limite do formato.")
        raw_source = decoded
    else:
        pvm_val = payload["pvm"]
        if isinstance(pvm_val, (bytes, bytearray, memoryview)):
            raw_bytes = bytes(pvm_val)
            if len(raw_bytes) > DEFAULT_MAX_PVM_BYTES:
                raise ResourceLimitError("Arquivo .pvm excede o limite do formato.")
            raw_source = raw_bytes
        elif isinstance(pvm_val, str):
            if len(pvm_val.encode("utf-8")) > DEFAULT_MAX_PVM_BYTES:
                raise ResourceLimitError("Conteúdo JSON .pvm excede o limite do formato.")
            raw_source = pvm_val
        elif isinstance(pvm_val, Mapping):
            raw_source = pvm_val
        else:
            raise ValidationError(
                f"Campo 'pvm' deve ser dict, string JSON ou bytes, recebido {type(pvm_val).__name__}."
            )

    # ADR-013: carregamento e validação estritamente passivos (jamais executa codeContext.code)
    pvm_dict = load_pvm(raw_source, max_bytes=DEFAULT_MAX_PVM_BYTES)
    warnings_out: list[WarningItem] = []
    has_code_ctx = bool(pvm_dict["codeContext"]["code"].strip())
    if has_code_ctx:
        warnings_out.append(
            WarningItem(
                code="UNTRUSTED_CODE_CONTEXT_IGNORED",
                message=(
                    "io.extract_lti_from_pvm ignorou codeContext.code (ADR-013 passivo) "
                    "e extraiu exclusivamente a partir do grafo numérico."
                ),
                details={"code_executed": False},
            )
        )

    ss_model = extract_lti_from_pvm(pvm_dict)
    if store is not None:
        _store_put_object(store, req["project_id"], ss_model)

    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="warning" if warnings_out else "success",
        result={
            "model": ss_model.to_dict(),
            "model_ref": {"id": ss_model.id, "revision": ss_model.revision},
            "code_executed": False,
            "n_states": ss_model.n_states,
            "n_inputs": ss_model.n_inputs,
            "n_outputs": ss_model.n_outputs,
            "dt": ss_model.dt,
            "source_name": pvm_dict["metadata"]["name"],
        },
        assumptions={
            "code_executed": False,
            "passive_import": True,
            "adr_013_compliant": True,
        },
        diagnostics={
            "code_executed": False,
            "has_code_context": has_code_ctx,
            "n_nodes": len(pvm_dict["graph"]["nodes"]),
            "n_connections": len(pvm_dict["graph"]["connections"]),
        },
        provenance=build_provenance("io.extract_lti_from_pvm"),
        warnings=warnings_out,
        error=None,
        fallback_algorithm="io.extract_lti_from_pvm",
    )


def _handle_io_dataset_to_csv(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.io.ctrlab import _sanitize_dataset_filename, dataset_to_csv

    payload = req["payload"]
    allowed_keys = {"dataset", "dataset_ref", "delimiter", "include_metadata_comments", "filename"}
    extra = set(payload.keys()) - allowed_keys
    if extra:
        raise ValidationError(
            message=f"Campos extras não suportados em io.dataset_to_csv: {sorted(extra)}.",
            parameters={"extra_fields": sorted(extra)},
        )

    ds_obj = _resolve_from_store_or_inline(
        payload,
        inline_keys=("dataset",),
        ref_keys=("dataset_ref",),
        store=store,
        project_id=req["project_id"],
    )
    if not isinstance(ds_obj, Dataset):
        raise ValidationError("io.dataset_to_csv exige um objeto Dataset válido em 'dataset' ou 'dataset_ref'.")

    delimiter = payload.get("delimiter", ",")
    if not isinstance(delimiter, str):
        raise ValidationError(f"delimiter deve ser string (',', '\\t' ou ';'), recebido {delimiter!r}.")

    include_meta = payload.get("include_metadata_comments", True)
    if not isinstance(include_meta, bool):
        raise ValidationError("include_metadata_comments deve ser booleano.")

    raw_filename = payload.get("filename")
    if raw_filename is not None:
        if not isinstance(raw_filename, str) or not raw_filename.strip():
            raise ValidationError("filename deve ser string não vazia quando fornecido.")
        filename = raw_filename.strip()
        if not filename.endswith(".csv"):
            filename = f"{filename}.csv"
    else:
        filename = f"{_sanitize_dataset_filename(ds_obj.id)}.csv"

    csv_text = dataset_to_csv(
        ds_obj,
        delimiter=delimiter,
        include_metadata_comments=include_meta,
    )
    columns = ["t", *ds_obj.input_names, *ds_obj.output_names]

    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="success",
        result={
            "csv_text": csv_text,
            "filename": filename,
            "media_type": "text/csv; charset=utf-8",
            "n_samples": ds_obj.n_samples,
            "columns": columns,
            "delimiter": delimiter,
            "include_metadata_comments": include_meta,
        },
        assumptions={
            "deterministic_csv": True,
            "code_executed": False,
        },
        diagnostics={
            "n_samples": ds_obj.n_samples,
            "n_columns": len(columns),
            "size_bytes": len(csv_text.encode("utf-8")),
        },
        provenance=build_provenance("io.dataset_to_csv", model_revision=ds_obj.revision),
        warnings=[],
        error=None,
        fallback_algorithm="io.dataset_to_csv",
    )


_DISPATCH_TABLE = {
    "core.reuse_model": _handle_core_reuse_model,
    "io.export_ctrlab": _handle_file,
    "io.import_ctrlab": _handle_file,
    "io.export_pvm": _handle_file,
    "io.import_pvm": _handle_file,
    "io.extract_lti_from_pvm": _handle_io_extract_lti_from_pvm,
    "io.dataset_to_csv": _handle_io_dataset_to_csv,
    "io.export_pathsim_script": _handle_export_pathsim_script,
    "worker.ping": _handle_worker_ping,
    "rpc.ping": _handle_worker_ping,
    "worker.get_stats": _handle_capabilities,
    "core.capabilities": _handle_capabilities,
    "rpc.capabilities": _handle_capabilities,
    "core.interconnect": _handle_core_interconnect,
    "core.compose_pdc_observer": _handle_compose_pdc_observer,
    "core.compose_nonlinear_pdc_observer": _handle_core_nonlinear_controller,
    "core.evaluate_nonlinear_controller": _handle_core_nonlinear_controller,
    "core.validate_interconnection": _handle_core_interconnect,
    "statespace.design_lqr": _handle_statespace_design_lqr,
    "statespace.design_lqi": _handle_statespace_design_lqi,
    "statespace.design_pole_placement": _handle_statespace_pole_placement,
    "statespace.design_observer": _handle_statespace_pole_placement,
    "statespace.design_kalman": _handle_statespace_kalman_lqg,
    "statespace.design_lqg": _handle_statespace_kalman_lqg,
    "statespace.analyze": _handle_statespace_analysis,
    "statespace.check_pbh": _handle_statespace_analysis,
    "statespace.gramians": _handle_statespace_analysis,
    "statespace.solve_care": _handle_statespace_equations,
    "statespace.solve_dare": _handle_statespace_equations,
    "statespace.solve_lyapunov": _handle_statespace_equations,
    "statespace.solve_sylvester": _handle_statespace_equations,
    "statespace.discretize_zoh": _handle_statespace_sim_discretize,
    "statespace.simulate_lti": _handle_statespace_sim_discretize,
    "statespace.build_experiment_pi": _handle_build_experiment_pi,
    "statespace.run_experiment": _handle_run_experiment,
    "statespace.inspect_closed_loop": _handle_phase17_closed_loop,
    "statespace.simulate_closed_loop": _handle_phase17_closed_loop,
    "statespace.export_closed_loop_pvm": _handle_phase17_closed_loop,
    "frequency.eval_response": _handle_frequency,
    "frequency.bode": _handle_frequency,
    "frequency.stability_margins": _handle_frequency,
    "frequency.root_locus": _handle_frequency,
    "frequency.step_response": _handle_frequency,
    "frequency.singular_values": _handle_frequency,
    "frequency.design_pid": _handle_frequency,
    "frequency.tune_siso": _handle_phase17_tune_siso,
    "frequency.design_lead": _handle_frequency,
    "frequency.design_lag": _handle_frequency,
    "frequency.design_lead_lag": _handle_frequency,
    "mimo.singular_values": _handle_frequency,
    "mimo.rga": _handle_frequency,
    "mimo.sensitivity": _handle_frequency,
    "mimo.design_decoupler": _handle_mimo_synthesis,
    "mimo.simulate_closed_loop": _handle_mimo_synthesis,
    "mimo.design_hinf": _handle_mimo_synthesis,
    "identification.fit_arx": _handle_identification,
    "identification.fit_oe": _handle_identification,
    "identification.fit_subspace": _handle_identification,
    "identification.validate_model": _handle_identification,
    "identification.select_model_order": _handle_identification,
    "identification.preprocess_dataset": _handle_identification,
    "identification.split_train_validation": _handle_identification,
    "identification.check_persistence_of_excitation": _handle_identification,
    "identification.generate_prbs": _handle_identification,
    "fuzzy.evaluate": _handle_fuzzy,
    "fuzzy.evaluate_surface": _handle_fuzzy,
    "fuzzy.fit_anfis": _handle_fuzzy,
    "fuzzy.import_fml": _handle_fuzzy,
    "fuzzy.export_fml": _handle_fuzzy,
    "fuzzy.analyze_sector_premises": _handle_ts_derivation,
    "fuzzy.derive_ts_sector": _handle_ts_derivation,
    "fuzzy.derive_ts_tpmt": _handle_ts_derivation,
    "fuzzy.derive_ts_femt": _handle_ts_derivation,
    "fuzzy.export_ts_derivation_script": _handle_export_ts_derivation_script,
    "fuzzy.derive_ts_unmeasured_observer_spec": _handle_fuzzy,
    "fuzzy.simulate_ts_unmeasured_observer": _handle_fuzzy,
    "optimization.export_cvxpy": _handle_optimization,
    "optimization.export_yalmip": _handle_optimization,
    "optimization.solve": _handle_optimization,
    "optimization.verify": _handle_optimization,
    "optimization.capabilities": _handle_optimization,
    "optimization.ts_unmeasured_observer_lmi": _handle_optimization,
}


def _rehydrate_buffers(
    obj: Any,
    buffers: Mapping[str, Any] | None,
    *,
    _inside_packed: bool = False,
) -> Any:
    """Reidrata BufferTensorRef recursivamente quando `buffers` explícito é fornecido.

    Para subárvores sob ``F_k_packed`` (ADR-015), aplica caminho rápido *zero-copy*:
    valida ``shape``/``dtype``/``order``/comprimento em bytes e finitude em C,
    retornando ``np.ndarray`` diretamente sem expansão para listas Python.
    """
    if buffers is None:
        return obj
    if isinstance(obj, list):
        return [_rehydrate_buffers(item, buffers, _inside_packed=_inside_packed) for item in obj]
    if isinstance(obj, Mapping):
        if "buffer_ref" in obj and set(obj.keys()) == {"shape", "dtype", "order", "buffer_ref"}:
            ref_id = obj["buffer_ref"]
            if not isinstance(ref_id, str) or not ref_id.strip():
                raise ValidationError("BufferTensorRef.buffer_ref deve ser string não vazia.")
            if ref_id not in buffers:
                raise ValidationError(
                    message=f"BufferTensorRef {ref_id!r} não encontrado no mapa de buffers fornecido.",
                    parameters={"buffer_ref": ref_id},
                )
            raw_buf = _to_python_native(buffers[ref_id])
            shape = obj["shape"]
            dtype_str = obj["dtype"]
            order = obj["order"]
            if not isinstance(shape, list) or len(shape) < 1 or any(not _is_non_bool_int(d) or d < 0 for d in shape):
                raise ValidationError(f"BufferTensorRef.shape inválido: {shape!r}")
            if order not in ("C", "F"):
                raise ValidationError(f"BufferTensorRef.order inválido: {order!r}")
            np_dtype_map = {
                "float64": np.float64,
                "float32": np.float32,
                "int64": np.int64,
                "int32": np.int32,
                "complex128": np.complex128,
                "complex64": np.complex64,
                "bool": np.bool_,
            }
            if dtype_str not in np_dtype_map:
                raise ValidationError(f"BufferTensorRef.dtype inválido: {dtype_str!r}")
            np_dt = np.dtype(np_dtype_map[dtype_str])
            if isinstance(raw_buf, (bytes, bytearray, memoryview)):
                try:
                    arr = np.frombuffer(raw_buf, dtype=np_dt)
                except (ValueError, TypeError) as exc:
                    byte_len = raw_buf.nbytes if isinstance(raw_buf, memoryview) else len(raw_buf)
                    raise DimensionMismatchError(
                        message=f"Buffer {ref_id!r} incompatível com dtype={dtype_str!r}: {exc}",
                        parameters={
                            "buffer_ref": ref_id,
                            "dtype": dtype_str,
                            "byte_length": byte_len,
                        },
                    ) from exc
                expected_count = int(np.prod(shape))
                if arr.size != expected_count:
                    raise DimensionMismatchError(
                        f"Buffer {ref_id!r} tem {arr.size} elementos, esperado {expected_count} para shape={shape}."
                    )
                arr = arr.reshape(tuple(shape), order=order)
            else:
                try:
                    arr = np.asarray(raw_buf, dtype=np_dt)
                except (ValueError, TypeError) as exc:
                    raise ValidationError(
                        message=f"Conteúdo de buffer {ref_id!r} inválido para dtype={dtype_str!r}: {exc}",
                        parameters={"buffer_ref": ref_id, "dtype": dtype_str},
                    ) from exc
                if list(arr.shape) != shape:
                    raise DimensionMismatchError(
                        f"Buffer {ref_id!r} tem shape {list(arr.shape)}, esperado {shape}."
                    )
            if (
                np.issubdtype(arr.dtype, np.floating)
                or np.issubdtype(arr.dtype, np.complexfloating)
            ) and not bool(np.all(np.isfinite(arr))):
                raise ValidationError(
                    message=f"Buffer {ref_id!r} contém valores não finitos (NaN ou Inf).",
                    parameters={"buffer_ref": ref_id, "dtype": dtype_str},
                )
            if _inside_packed:
                return arr
            return array_to_tensor(arr, dtype=dtype_str, order=order)
        return {
            k: _rehydrate_buffers(v, buffers, _inside_packed=(_inside_packed or k == "F_k_packed"))
            for k, v in obj.items()
        }
    return obj


def dispatch(
    request: Any,
    *,
    store: Any = None,
    buffers: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Despacha RpcRequest canônico (ou envelope Worker) para o motor científico ControlLab.

    Nunca propaga exceções cruas; toda falha de validação, esquema, dimensão ou
    hipótese matemática retorna um `RpcResponse` estritamente válido com `status='failure'`
    e `error` tipado segundo `rpc_response.schema.json`.
    """
    raw_py = _to_python_native(request)
    if (
        isinstance(raw_py, Mapping)
        and "request" in raw_py
        and "operation" not in raw_py
        and isinstance(_to_python_native(raw_py.get("request")), Mapping)
    ):
        req_id, proj_id, proj_rev = _extract_fallback_envelope(_to_python_native(raw_py["request"]))
        op_hint = str(_to_python_native(raw_py["request"]).get("operation") or "core.rpc")
    else:
        req_id, proj_id, proj_rev = _extract_fallback_envelope(raw_py)
        op_hint = (
            str(raw_py.get("operation") or "core.rpc")
            if isinstance(raw_py, Mapping)
            else "core.rpc"
        )

    try:
        envelope_input = raw_py
        if isinstance(envelope_input, (str, bytes, bytearray)):
            envelope_input = strict_json_loads(envelope_input)

        validated_req, resolved_store = _validate_request_envelope(envelope_input, store)

        resolved_buffers = _to_python_native(buffers) if buffers is not None else None
        if (
            resolved_buffers is None
            and isinstance(envelope_input, Mapping)
            and "request" in envelope_input
            and "operation" not in envelope_input
            and "buffers" in envelope_input
            and envelope_input["buffers"] is not None
        ):
            resolved_buffers = _to_python_native(envelope_input["buffers"])

        if resolved_buffers is not None:
            if not isinstance(resolved_buffers, Mapping):
                raise ValidationError("Envelope Worker.buffers deve ser um objeto Mapping.")
            validated_req["payload"] = _rehydrate_buffers(
                validated_req["payload"],
                resolved_buffers,
            )
    except Exception as exc:
        return _error_to_rpc_response(
            exc,
            request_id=req_id,
            project_id=proj_id,
            project_revision=proj_rev,
            algorithm=op_hint,
        )

    req_id = validated_req["request_id"]
    proj_id = validated_req["project_id"]
    proj_rev = validated_req["project_revision"]
    op = validated_req["operation"]

    handler = _DISPATCH_TABLE.get(op)
    if handler is None:
        return _error_to_rpc_response(
            UnsupportedModelError(
                message=f"Operação RPC não suportada: {op!r}.",
                parameters={"operation": op, "supported_operations": sorted(SUPPORTED_OPERATIONS)},
                next_step="Consulte core.capabilities ou worker.ping para listar operações suportadas.",
            ),
            request_id=req_id,
            project_id=proj_id,
            project_revision=proj_rev,
            algorithm=op,
        )

    try:
        return handler(validated_req, resolved_store)
    except Exception as exc:
        return _error_to_rpc_response(
            exc,
            request_id=req_id,
            project_id=proj_id,
            project_revision=proj_rev,
            algorithm=op,
        )


dispatch_rpc = dispatch

__all__ = [
    "RPC_API_VERSION",
    "SUPPORTED_OPERATIONS",
    "dispatch",
    "dispatch_rpc",
]
