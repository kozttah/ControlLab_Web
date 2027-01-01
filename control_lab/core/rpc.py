"""Dispatcher RPC científico canônico em Python para CPython e Pyodide/Worker (CL-DIR-001 Seções 7.2, 8.2, 13.3).

Valida estritamente envelopes `RpcRequest` contra `rpc_request.schema.json`,
despacha exclusivamente às implementações científicas reais (`control_lab.statespace`,
`control_lab.frequency`, `control_lab.identification`, `control_lab.fuzzy`,
`control_lab.optimization`, `control_lab.core`) e serializa envelopes `RpcResponse`
100% conformes a `rpc_response.schema.json`, preservando erros tipados e proveniência.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

import numpy as np

from control_lab.diagnostics import (
    ControlLabError,
    DimensionMismatchError,
    SchemaUnsupportedError,
    TypedError,
    UnsupportedModelError,
    ValidationError,
    build_provenance,
    default_lib_versions,
    ensure_json_finite,
    strict_json_loads,
)

from .rpc_core import (
    _handle_compose_pdc_observer,
    _handle_core_interconnect,
    _handle_core_nonlinear_controller,
    _handle_core_reuse_model,
)
from .rpc_frequency import (
    _handle_frequency,
    _handle_mimo_synthesis,
)
from .rpc_fuzzy import (
    _handle_export_ts_derivation_script,
    _handle_fuzzy,
    _handle_ts_derivation,
)
from .rpc_identification import (
    _handle_identification,
)
from .rpc_io import (
    _handle_export_pathsim_script,
    _handle_file,
    _handle_io_dataset_to_csv,
    _handle_io_extract_lti_from_pvm,
)
from .rpc_optimization import (
    _handle_optimization,
)
from .rpc_optimization import (
    _resolve_sdp_problem_from_payload as _resolve_sdp_problem_from_payload,
)
from .rpc_statespace import (
    _handle_statespace_analysis,
    _handle_statespace_design_lqi,
    _handle_statespace_design_lqr,
    _handle_statespace_equations,
    _handle_statespace_kalman_lqg,
    _handle_statespace_pole_placement,
    _handle_statespace_sim_discretize,
)
from .rpc_support import (
    RPC_API_VERSION as RPC_API_VERSION,
)
from .rpc_support import (
    _build_rpc_response as _build_rpc_response,
)
from .rpc_support import (
    _is_non_bool_int,
    _to_python_native,
)
from .rpc_support import (
    _normalize_provenance_dict as _normalize_provenance_dict,
)
from .rpc_workflows import (
    _handle_build_experiment_pi,
    _handle_phase17_closed_loop,
    _handle_phase17_tune_siso,
    _handle_run_experiment,
)
from .tensors import array_to_tensor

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


def _handle_optimal_control(
    req: dict[str, Any],
    store: Any,
    *,
    progress: Callable[[dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    grid_rust_kernels: Mapping[str, Any] | None = None,
    grid_deadline_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    del store
    from .rpc_optimal_control import handle

    return handle(
        req,
        progress=progress,
        cancel_check=cancel_check,
        rust_kernels=grid_rust_kernels,
        deadline_check=grid_deadline_check,
    )


def _handle_meshless(
    req: dict[str, Any],
    store: Any,
    *,
    progress: Callable[[dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    meshless_rust_kernels: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    del store
    from .rpc_meshless import handle

    return handle(
        req, progress=progress, cancel_check=cancel_check, rust_kernels=meshless_rust_kernels
    )


def _handle_webgpu_product(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from .rpc_webgpu_product import handle

    return handle(req, store)


_DISPATCH_TABLE: dict[str, Callable[[dict[str, Any], Any], dict[str, Any]]] = {
    "optimal_control.meshless_prepare": _handle_meshless,
    "optimal_control.meshless_webgpu_prepare": _handle_webgpu_product,
    "optimal_control.meshless_webgpu_train": _handle_webgpu_product,
    "optimal_control.meshless_train": _handle_meshless,
    "optimal_control.meshless_diagnose": _handle_meshless,
    "optimal_control.meshless_value_view": _handle_meshless,
    "optimal_control.meshless_rollout": _handle_meshless,
    "optimal_control.prepare": _handle_optimal_control,
    "optimal_control.solve": _handle_optimal_control,
    "optimal_control.rollout": _handle_optimal_control,
    "optimal_control.value_view": _handle_optimal_control,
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
    "mimo.nyquist_generalized": _handle_frequency,
    "mimo.design_decoupler": _handle_mimo_synthesis,
    "mimo.simulate_closed_loop": _handle_mimo_synthesis,
    "mimo.design_hinf": _handle_mimo_synthesis,
    "mimo.analyze_uncertainty": _handle_mimo_synthesis,
    "mimo.synthesize_uncertainty": _handle_mimo_synthesis,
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

# Registro único: capacidades e resolução compartilham a mesma origem.
SUPPORTED_OPERATIONS: frozenset[str] = frozenset(_DISPATCH_TABLE)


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
            if (
                not isinstance(shape, list)
                or len(shape) < 1
                or any(not _is_non_bool_int(d) or d < 0 for d in shape)
            ):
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
    progress: Callable[[dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    meshless_rust_kernels: Mapping[str, Any] | None = None,
    grid_rust_kernels: Mapping[str, Any] | None = None,
    grid_deadline_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Despacha RpcRequest canônico (ou envelope Worker) para o motor científico ControlLab.

    Nunca propaga exceções cruas; toda falha de validação, esquema, dimensão ou
    hipótese matemática retorna um `RpcResponse` estritamente válido com `status='failure'`
    e `error` tipado segundo `rpc_response.schema.json`.
    """
    # Runtime-only bridge callbacks must never pass through the serialized request.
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
        if handler is _handle_optimal_control:
            return _handle_optimal_control(
                validated_req,
                resolved_store,
                progress=progress,
                cancel_check=cancel_check,
                grid_rust_kernels=grid_rust_kernels,
                grid_deadline_check=grid_deadline_check,
            )
        if handler is _handle_meshless:
            return _handle_meshless(
                validated_req,
                resolved_store,
                progress=progress,
                cancel_check=cancel_check,
                meshless_rust_kernels=meshless_rust_kernels,
            )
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
