"""RPC adapters for the closed-loop, experiment comparison and SISO tuning workflows.

This module shares the core wire helpers but does not register dispatch routes
or import the dispatcher. Scientific dependencies remain lazy, as elsewhere in
the dispatcher; the state-space and frequency engines own the computations.
"""

from __future__ import annotations

import base64
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import numpy as np

from control_lab.diagnostics import (
    ResourceLimitError,
    Result,
    UnsupportedModelError,
    ValidationError,
    build_provenance,
)

from .controllers import DynamicController
from .experiments import (
    EXPERIMENT_PLANT_KINDS,
    EXPERIMENT_SCHEMA_VERSION,
    ExperimentDefinition,
    ExperimentPlant,
    ExperimentResult,
    RefKey,
    experiment_object_key,
)
from .models import StateSpace, TransferFunction
from .nonlinear_controller import NonlinearDynamicController
from .rpc_support import (
    _build_rpc_response,
    _parse_ref,
    _restore_canonical_object,
    _result_to_rpc_response,
    _to_python_native,
)
from .tensors import array_to_tensor


def _handle_build_experiment_pi(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.statespace.experiment import build_experiment_pi

    payload = req["payload"]
    if set(payload) != {"kp", "ki", "dt"} or req["options"]:
        raise ValidationError(
            "A construção de P/PI requer kp, ki, dt (nulo ou Ts) e options vazio."
        )
    controller = build_experiment_pi(payload["kp"], payload["ki"], payload["dt"])
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="success",
        result={"controller": controller.to_dict()},
        assumptions={"feedback": "negative_unity"},
        diagnostics=None,
        provenance=None,
        warnings=None,
        error=None,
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
    payload: Mapping[str, Any],
    definition: ExperimentDefinition,
    store: Any,
    project_id: str,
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
                raise ValidationError(
                    f"{field} deve incluir todas e somente as revisões do ensaio."
                )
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
    if (
        "experiment" not in payload
        or set(payload) - {"experiment", "plants", "controllers"}
        or req["options"]
    ):
        raise ValidationError(
            "O ensaio requer experiment e revisões exatas de plants e controllers."
        )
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
    result = ExperimentResult.from_dict(
        {
            "kind": "ExperimentResult",
            "schema_version": EXPERIMENT_SCHEMA_VERSION,
            "id": f"experiment-run-{uuid4().hex}",
            "revision": 0,
            "definition_ref": {
                "kind": definition.kind,
                "id": definition.id,
                "revision": definition.revision,
            },
            "engine_version": f"control-lab {app_version} / experiment {experiment_version}",
            "metrics_version": config["metrics_version"],
            "provenance": build_provenance(
                req["operation"], model_revision=definition.revision
            ).to_dict(),
            "cells": engine_out["cells"],
        }
    )
    result.validate_for_definition(definition)
    cells = result.to_dict()["cells"]
    failures = sum(cell["status"] == "failure" for cell in cells)
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="warning" if failures else "success",
        result={"experiment": config, "result": result.to_dict()},
        assumptions={
            "feedback": "negative_unity",
            "profile": "continuous_siso" if continuous else "discrete_siso",
            **({"dt_role": "output_grid_seconds"} if continuous else {}),
        },
        diagnostics={"failed_cells": failures, "total_cells": len(cells)},
        provenance=None,
        warnings=["Há células sem resultado no ensaio."] if failures else None,
        error=None,
        fallback_algorithm=req["operation"],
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
        if not isinstance(ref, Mapping) or set(ref) not in (
            {"id", "revision"},
            {"kind", "id", "revision"},
        ):
            raise ValidationError(f"{ref_field} deve conter id, revision e opcionalmente kind.")
        obj_id, revision = _parse_ref(ref, field_name=ref_field)
        if revision > 2**53 - 1:
            raise ValidationError(f"{ref_field}.revision excede o limite de inteiros seguros.")
        if "kind" in ref and ref["kind"] not in kinds:
            raise UnsupportedModelError(f"{ref_field} não aponta a um tipo aceito.")
        raw = _experiment_store_object(
            store, project_id, (ref.get("kind", kinds[0]), obj_id, revision)
        )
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
    descriptor: Mapping[str, Any],
    plant: Any,
    controller: Any,
) -> dict[str, Any]:
    exportable = (
        isinstance(plant, StateSpace)
        and isinstance(controller, DynamicController)
        and plant.dt is None
        and controller.dt is None
        and plant.n_states > 0
        and (plant.n_inputs, plant.n_outputs, controller.n_inputs, controller.n_outputs)
        == (1, 1, 1, 1)
        and float(plant.D[0, 0]) == 0.0
        and descriptor["scheme"] == "error_feedback"
        and descriptor["feedback_sign"] == "negative"
        and descriptor["simulatable"] is True
    )
    return {
        **descriptor,
        "exportable": exportable,
        "export_reason": None
        if exportable
        else (
            "A exportação desta malha exige StateSpace contínuo SISO estritamente próprio, "
            "realimentação negativa por erro e controlador dinâmico SISO compatível."
        ),
    }


def _phase17_export_loop(
    plant: StateSpace,
    controller: DynamicController,
    kwargs: Mapping[str, Any],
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
        plant,
        export_controller,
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
    return replace(
        result,
        data={
            "bytes_base64": base64.b64encode(raw).decode("ascii"),
            "size_bytes": len(raw),
            "media_type": "application/json",
            "sha256": result.data["sha256"],
            "descriptor": descriptor,
            "scenario": scenario,
        },
    )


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
        payload,
        "plant",
        (
            "StateSpace",
            "TransferFunction",
            "ts_measured",
            "ts_partially_observed",
            "polytopic_uncertain",
        ),
        store,
        req["project_id"],
        required=False,
    )
    controller = _phase17_object(
        payload,
        "controller",
        ("DynamicController", "StateFeedbackController", "NonlinearDynamicController"),
        store,
        req["project_id"],
    )
    if plant is None and not isinstance(controller, NonlinearDynamicController):
        raise ValidationError("O perfil linear exige uma planta ou referência explícita.")
    kwargs = {k: payload[k] for k in scalar_fields if k in payload}
    if export:
        if not isinstance(plant, StateSpace) or not isinstance(controller, DynamicController):
            raise UnsupportedModelError(
                "A exportação exige StateSpace contínuo e DynamicController compatíveis."
            )
        result = _phase17_export_loop(plant, controller, kwargs)
        return _result_to_rpc_response(
            result,
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )
    if simulate:
        trajectory = simulate_closed_loop(plant, controller, **kwargs)
        data = {
            **trajectory,
            "descriptor": _phase17_export_descriptor(trajectory["descriptor"], plant, controller),
        }
    else:
        inspected = inspect_closed_loop(plant, controller, **kwargs)
        data = {"descriptor": _phase17_export_descriptor(inspected, plant, controller)}
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="success",
        result=data,
        assumptions={"nominal": True, "stability_certificate": False},
        diagnostics=None,
        warnings=None,
        error=None,
        provenance=None,
        fallback_algorithm=op,
    )


def _handle_phase17_tune_siso(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.frequency.siso.phase17_tuning import tune_siso

    payload = req["payload"]
    allowed = {"plant", "plant_ref", "method", "structure", "parameters", "feedback_sign"}
    if set(payload) - allowed or "method" not in payload or req["options"]:
        raise ValidationError(
            "frequency.tune_siso exige method, uma planta canônica e options vazio."
        )
    for label in ("method", "structure", "feedback_sign"):
        if label in payload and not isinstance(payload[label], str):
            raise ValidationError(f"{label} deve ser texto.")
    parameters = payload.get("parameters")
    if parameters is not None and not isinstance(parameters, Mapping):
        raise ValidationError("parameters deve ser um objeto.")
    plant = _phase17_object(
        payload,
        "plant",
        ("StateSpace", "TransferFunction"),
        store,
        req["project_id"],
    )
    res = tune_siso(
        plant,
        method=payload["method"],
        structure=payload.get("structure", "PI"),
        parameters=parameters,
        feedback_sign=payload.get("feedback_sign", "negative"),
        raise_on_error=False,
    )
    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=req["operation"],
    )
