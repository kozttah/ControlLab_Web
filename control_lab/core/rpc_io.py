"""Adaptadores RPC de intercâmbio e exportação passiva de projetos."""

from __future__ import annotations

import base64
import binascii
from collections.abc import Mapping
from typing import Any

from control_lab.diagnostics import (
    ResourceLimitError,
    ValidationError,
    WarningItem,
    build_provenance,
)

from .controllers import PDCController
from .models import (
    Dataset,
    TSStateSpace,
)
from .rpc_inputs import (
    _resolve_from_store_or_inline,
    _store_put_object,
)
from .rpc_support import (
    _build_rpc_response,
    _parse_ref,
    _result_to_rpc_response,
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
                if (
                    obj is None
                    or not isinstance(obj, expected)
                    or (obj.id, obj.revision) != (obj_id, revision)
                ):
                    raise ValidationError(
                        f"{ref_key} deve identificar a revisão exata de {expected.__name__}."
                    )
                payload[field] = obj.to_dict()
                del payload[ref_key]
    result = dispatch_file(req["operation"], payload, req["project_id"], req["project_revision"])
    return _result_to_rpc_response(
        result,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=req["operation"],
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
                "io.export_pathsim_script exige 'plant'/'plant_ref' ou 'fuzzy_system'/'system_ref'."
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
        raise ValidationError(
            "io.dataset_to_csv exige um objeto Dataset válido em 'dataset' ou 'dataset_ref'."
        )

    delimiter = payload.get("delimiter", ",")
    if not isinstance(delimiter, str):
        raise ValidationError(
            f"delimiter deve ser string (',', '\\t' ou ';'), recebido {delimiter!r}."
        )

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
