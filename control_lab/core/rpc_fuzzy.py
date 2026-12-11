"""Adaptadores RPC de inferência, ANFIS, FML e derivação TS."""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from typing import Any, Callable

from control_lab.diagnostics import (
    DimensionMismatchError,
    Result,
    ValidationError,
    build_provenance,
)

from .models import (
    FuzzySystem,
    TSStateSpace,
)
from .rpc_fuzzy_observer import (
    _handle_fuzzy_derive_ts_unmeasured_observer_spec,
    _handle_fuzzy_simulate_ts_unmeasured_observer,
)
from .rpc_inputs import (
    _coerce_array,
    _resolve_from_store_or_inline,
    _store_put_object,
)
from .rpc_support import (
    _build_rpc_response,
    _result_to_rpc_response,
)
from .serialization import restore_model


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
            raise DimensionMismatchError(
                f"X deve ser 1D ou 2D (N, n_inputs), recebido {X_arr.ndim}D."
            )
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
    engines: dict[str, Callable[..., Result]] = {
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

    extension, media_type = (
        ("py", "text/x-python") if language == "python" else ("m", "text/x-matlab")
    )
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
