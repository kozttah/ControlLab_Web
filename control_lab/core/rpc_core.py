"""Adaptadores RPC de reúso, composição e interconexão de modelos."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from control_lab.diagnostics import (
    ValidationError,
    build_provenance,
)

from .interconnect import interconnect, validate_interconnection
from .nonlinear_controller import NonlinearDynamicController
from .rpc_inputs import (
    _coerce_array,
    _lookup_store,
    _resolve_from_store_or_inline,
)
from .rpc_support import (
    _build_rpc_response,
    _parse_ref,
    _restore_canonical_object,
    _result_to_rpc_response,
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
        raise ValidationError(
            "core.reuse_model aceita apenas model/model_ref e target_kind; dt e identidade não podem ser sobrescritos."
        )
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
                    found = _lookup_store(
                        {req["project_id"]: bucket}, req["project_id"], obj_id, revision
                    )
            else:
                raise ValidationError(
                    "core.reuse_model exige store com escopo explícito de projeto; use chave (project_id, id, revision) ou bucket por project_id."
                )
        else:
            resolver = store if callable(store) else getattr(store, "get", None)
            if not callable(resolver):
                raise ValidationError(
                    "store deve ser Mapping ou resolver(project_id, id, revision)."
                )
            try:
                found = resolver(req["project_id"], obj_id, revision)
            except TypeError as exc:
                raise ValidationError(
                    "Resolver do store exige project_id, id e revision explícitos."
                ) from exc
        if isinstance(found, Mapping) and "value" in found and "kind" not in found:
            found = found["value"]
        if found is None:
            raise ValidationError("model_ref não encontrado no projeto e revisão solicitados.")
        source = _restore_canonical_object(found, field_name="model_ref")
        if source.id != obj_id or source.revision != revision:
            raise ValidationError("model_ref diverge da identidade/revisão do objeto armazenado.")
    res = reuse_model(source, target_kind=payload.get("target_kind", "native"))
    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm="core.reuse_model",
    )


def _handle_compose_pdc_observer(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from .composite import SEPARATION_WARNING, compose_pdc_observer_controller

    payload = req["payload"]
    if set(payload) - {"pdc", "pdc_ref", "observer", "observer_ref"} or req["options"]:
        raise ValidationError(
            "core.compose_pdc_observer aceita apenas pdc/pdc_ref, observer/observer_ref e options vazio."
        )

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
                    raise ValidationError(
                        "Resolver exige o escopo (project_id, id, revision)."
                    ) from exc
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
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="warning",
        result={"controller": result.to_dict(), "separation_warning": SEPARATION_WARNING},
        assumptions={"nominal_only": True},
        diagnostics={"closed_loop_verified": False},
        provenance=result.provenance,
        warnings=[SEPARATION_WARNING],
        error=None,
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
        objects = tuple(
            _restore_canonical_object(payload[k], field_name=k)
            for k in ("plant", "pdc", "observer")
        )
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
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="warning",
        result=value,
        assumptions={"closed_loop_verified": False},
        diagnostics={},
        provenance=ctrl.provenance,
        warnings=[SEPARATION_WARNING],
        error=None,
        fallback_algorithm=operation,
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
        assumptions={
            "sign_convention": closed_loop.feedback_sign
            if hasattr(closed_loop, "feedback_sign")
            else sign_conv
        },
        diagnostics={},
        provenance=prov,
        warnings=[],
        error=None,
        fallback_algorithm="core.interconnect",
    )
