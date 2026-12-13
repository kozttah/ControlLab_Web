"""Adaptadores RPC de resposta em frequência e síntese SISO/MIMO."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import numpy as np

from control_lab.diagnostics import (
    ControlLabError,
    Result,
    ValidationError,
    build_provenance,
)

from .rpc_inputs import (
    _coerce_array,
    _opt_finite_float,
    _parse_ref,
    _pick_param,
    _resolve_from_store_or_inline,
    _resolve_omega_arg,
    _store_put_object,
)
from .rpc_support import (
    _is_non_bool_int,
    _restore_canonical_object,
    _result_to_rpc_response,
    _to_python_native,
)
from .serialization import restore_model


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
        reason = (
            contour.error.message
            if contour.error
            else "O contorno de Nyquist não pôde ser calculado."
        )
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


def _handle_frequency(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.frequency import (
        bode,
        eval_response,
        nyquist_generalized,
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
            n_val = _opt_finite_float(
                payload, options, ("N", "n", "derivative_filter_n"), default=20.0
            )
            bw_val = _opt_finite_float(
                payload,
                options,
                ("target_bandwidth", "wc", "omega_gc", "target_omega_gc"),
                default=None,
            )
            pm_val = _opt_finite_float(
                payload, options, ("target_phase_margin_deg", "phase_margin_deg"), default=60.0
            )
            assert (
                ki_val is not None
                and kd_val is not None
                and n_val is not None
                and pm_val is not None
            )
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
                wgc_val = _opt_finite_float(
                    payload, options, ("target_omega_gc", "wc", "omega_gc"), default=None
                )
                dc_val = _opt_finite_float(payload, options, ("dc_gain_boost",), default=1.0)
                safety_val = _opt_finite_float(
                    payload, options, ("safety_margin_deg",), default=5.0
                )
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
                safety_val = _opt_finite_float(
                    payload, options, ("safety_margin_deg",), default=8.0
                )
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
                wgc_val = _opt_finite_float(
                    payload, options, ("target_omega_gc", "wc", "omega_gc"), default=None
                )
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
        gains = (
            _coerce_array(payload["gains"], name="gains", ndim=1)
            if payload.get("gains") is not None
            else None
        )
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
        t_arr = (
            _coerce_array(payload["t"], name="t", ndim=1) if payload.get("t") is not None else None
        )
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
    else:  # mimo.sensitivity or mimo.nyquist_generalized
        ctrl = _resolve_from_store_or_inline(
            payload,
            inline_keys=("controller",),
            ref_keys=("controller_ref",),
            store=store,
            project_id=req["project_id"],
        )
        closed_analysis = nyquist_generalized if op == "mimo.nyquist_generalized" else sensitivity
        res = closed_analysis(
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


def _resolve_mimo_integral_outputs(raw: Any) -> tuple[int, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple)) or any(not _is_non_bool_int(i) or i < 0 for i in raw):
        raise ValidationError("integral_outputs deve listar índices inteiros de saída (base zero).")
    indices = tuple(int(i) for i in raw)
    if len(indices) != len(set(indices)):
        raise ValidationError("Não repita uma saída em integral_outputs.")
    return indices


def _handle_mimo_synthesis(req: dict[str, Any], store: Any) -> dict[str, Any]:
    from control_lab.frequency.mimo import (
        design_svd_decoupler,
        simulate_mimo_closed_loop,
    )

    payload = req["payload"]
    options = req["options"]
    op = req["operation"]

    if op in ("mimo.analyze_uncertainty", "mimo.synthesize_uncertainty"):
        if "model" in payload or "model_ref" in payload:
            raise ValidationError("Neste perfil, use plant ou plant_ref.")
        plant_obj = _resolve_uncertainty_source(payload, "plant", store, req["project_id"])
        return _result_to_rpc_response(
            _handle_mimo_uncertainty(req, store, plant_obj),
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            fallback_algorithm=op,
        )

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
                raise ValidationError(
                    "omega_targets deve ser uma lista não vazia de números finitos."
                )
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
        has_ctrl = ("controller" in payload and payload["controller"] is not None) or (
            "controller_ref" in payload and payload["controller_ref"] is not None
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
        from control_lab.frequency.mimo.synthesis import design_hinf_mixed_sensitivity_lmi

        w_s = _resolve_optional_mimo_weight(payload.get("w_s"), field_name="w_s")
        w_u = _resolve_optional_mimo_weight(payload.get("w_u"), field_name="w_u")
        w_t = _resolve_optional_mimo_weight(payload.get("w_t"), field_name="w_t")
        omega, _ = _resolve_omega_arg(payload, options)
        gamma_tol = _pick_param(payload, options, "gamma_tol", 1e-2)
        gamma_target = _pick_param(payload, options, "gamma_target", 1.0)
        res = design_hinf_mixed_sensitivity_lmi(
            plant_obj,
            w_s=w_s,
            w_u=w_u,
            w_t=w_t,
            omega=omega,
            gamma_tol=gamma_tol,
            gamma_target=gamma_target,
            integral_outputs=_resolve_mimo_integral_outputs(payload.get("integral_outputs")),
            raise_on_error=False,
        )

    return _result_to_rpc_response(
        res,
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        fallback_algorithm=op,
    )


def _resolve_uncertainty_source(
    payload: Mapping[str, Any], field: str, store: Any, project_id: str
) -> Any:
    ref_key = f"{field}_ref"
    kinds = {"StateSpace"}
    if field == "controller":
        kinds.add("DynamicController")
    if (field in payload) == (ref_key in payload):
        raise ValidationError(f"Informe exatamente uma fonte: {field} ou {ref_key}.")
    if field in payload:
        obj = _restore_canonical_object(payload[field], field_name=field)
    else:
        ref = payload[ref_key]
        oid, revision = _parse_ref(ref, field_name=ref_key)
        if not isinstance(ref, Mapping) or not set(ref) <= {"id", "revision", "kind"}:
            raise ValidationError(f"{ref_key} deve usar id, revisão e tipo opcional.")
        try:
            if isinstance(store, Mapping):
                raw = store.get((project_id, oid, revision))
            elif callable(store):
                raw = store(project_id, oid, revision)
            elif callable(getattr(store, "get", None)):
                raw = store.get(project_id, oid, revision)
            else:
                raw = None
        except (KeyError, TypeError):
            raw = None
        if raw is None:
            raise ValidationError(f"{ref_key} não encontrado no projeto e revisão solicitados.")
        raw = _to_python_native(raw)
        if isinstance(raw, Mapping) and "value" in raw and "kind" not in raw:
            raw = raw["value"]
        obj = _restore_canonical_object(raw, field_name=ref_key)
        if (getattr(obj, "id", None), getattr(obj, "revision", None)) != (oid, revision) or (
            "kind" in ref and ref["kind"] != getattr(obj, "kind", None)
        ):
            raise ValidationError(f"{ref_key} diverge da identidade, revisão ou tipo registrado.")
    if getattr(obj, "kind", None) not in kinds:
        raise ValidationError(
            f"O tipo de {field} não é suportado no perfil MIMO 1; use uma realização explícita em espaço de estados."
        )
    return obj


def _handle_mimo_uncertainty(req: dict[str, Any], store: Any, plant: Any) -> Result:
    from control_lab.core.controllers import DynamicController
    from control_lab.frequency.mimo.robustness import (
        FirstOrderWeight,
        analyze_uncertainty,
        synthesize_uncertainty,
    )

    op, payload = req["operation"], req["payload"]
    version = payload.get("profile_version", 1)
    if not _is_non_bool_int(version) or version != 1:
        raise ValidationError("Versão do perfil de robustez não suportada.")
    topology = payload.get("topology")
    if not isinstance(topology, str):
        raise ValidationError("Informe uma topologia de incerteza.")
    structure = payload.get("structure", "full")
    if not isinstance(structure, str):
        raise ValidationError("Informe uma estrutura de incerteza.")
    if op != "mimo.analyze_uncertainty" and any(
        name in payload for name in ("controller", "controller_ref", "identity_controller")
    ):
        raise ValidationError("A síntese calcula K; não recebe controlador prévio.")
    if op == "mimo.analyze_uncertainty" and "integral_outputs" in payload:
        raise ValidationError("A análise usa a ação integral já presente no controlador.")
    order = payload.get("reduce_order")
    if "reduce_order" in payload and (
        op != "mimo.analyze_uncertainty"
        or not _is_non_bool_int(order)
        or order < 0
        or payload.get("identity_controller")
        or "gamma_target" not in payload
    ):
        raise ValidationError(
            "Redução exige controlador explícito, ordem inteira e meta de desempenho."
        )
    if "identity_controller" in payload and not isinstance(payload["identity_controller"], bool):
        raise ValidationError("identity_controller deve ser booleano.")
    scaling_mode = payload.get("scaling_mode", "constant")
    if not isinstance(scaling_mode, str) or scaling_mode not in {"constant", "dynamic"}:
        raise ValidationError("Escala D deve ser constante ou dinâmica.")
    from control_lab.frequency.mimo.dk_scaling import DEFAULT_D_ORDER

    scaling_max_order = payload.get("scaling_max_order", DEFAULT_D_ORDER)
    weight = payload.get("weight_gain")
    config: dict[str, Any] = {
        "topology": topology,
        "structure": structure,
        "profile_version": version,
        "scaling_mode": scaling_mode,
        "scaling_max_order": scaling_max_order,
    }
    if "weight_filter" in payload:
        if weight is not None:
            raise ValidationError("Forneça o ganho ou o filtro, não ambos.")
        spec = payload["weight_filter"]
        if not isinstance(spec, Mapping):
            raise ValidationError("Peso dinâmico exige ganhos DC/alta frequência e canto.")
        low = _opt_finite_float(spec, {}, ("dc_gain",))
        high = _opt_finite_float(spec, {}, ("hf_gain",))
        corner = _opt_finite_float(spec, {}, ("corner",))
        if low is None or high is None or corner is None or min(low, high, corner) <= 0:
            raise ValidationError("Ganhos DC/alta frequência e canto devem ser positivos.")
        weight = FirstOrderWeight(low, high, corner)
        config["weight_filter"] = {"dc_gain": low, "hf_gain": high, "corner": corner}
    else:
        config["weight_gain"] = weight
    plant_ref = {"kind": plant.kind, "id": plant.id, "revision": plant.revision}
    sources = {"plant": plant_ref}
    ctrl: Any = None
    if op == "mimo.analyze_uncertainty":
        if payload.get("identity_controller") is True:
            if "controller" in payload or "controller_ref" in payload:
                raise ValidationError("Escolha um único controlador para analisar.")
            if plant.n_inputs != plant.n_outputs:
                raise ValidationError("O exemplo K identidade exige planta quadrada.")
            sources["controller"] = {"kind": "identity", "dimension": plant.n_inputs}
            ctrl = np.eye(plant.n_inputs)
        else:
            ctrl = _resolve_uncertainty_source(payload, "controller", store, req["project_id"])
            sources["controller"] = {
                "kind": ctrl.kind,
                "id": ctrl.id,
                "revision": ctrl.revision,
            }
        if "gamma_target" in payload:
            config.update(
                error_weight=payload.get("error_weight", 1.0),
                effort_weight=payload.get("effort_weight", 0.1),
                gamma_target=payload["gamma_target"],
            )
        elif "error_weight" in payload or "effort_weight" in payload:
            raise ValidationError("Para testar desempenho de um controlador, informe gamma_target.")
        if order is None:
            data = analyze_uncertainty(
                plant,
                ctrl,
                topology,
                weight,
                structure,
                scaling_mode=scaling_mode,
                scaling_max_order=scaling_max_order,
                error_weight=config.get("error_weight", 1.0),
                effort_weight=config.get("effort_weight", 0.1),
                gamma_target=config.get("gamma_target"),
            )
        else:
            from control_lab.frequency.mimo.robust_reduction import reduce_robust_controller

            config["reduce_order"] = order
            reduced, data = reduce_robust_controller(
                plant,
                ctrl,
                topology,
                weight,
                order,
                structure,
                error_weight=config["error_weight"],
                effort_weight=config["effort_weight"],
                gamma_target=config["gamma_target"],
                scaling_mode=scaling_mode,
                scaling_max_order=scaling_max_order,
            )
            if reduced is not None:
                data["controller"] = DynamicController(
                    reduced.A,
                    reduced.B,
                    reduced.C,
                    reduced.D,
                    feedback_sign="negative",
                    provenance=build_provenance(
                        "mimo.reduce_robust_controller",
                        model_revision=plant.revision,
                        parameters=config,
                        sources=sources,
                    ),
                ).to_dict()
    else:
        config.update(
            error_weight=payload.get("error_weight", 1.0),
            effort_weight=payload.get("effort_weight", 0.1),
            gamma_target=payload.get("gamma_target", 1.2),
            integral_outputs=_resolve_mimo_integral_outputs(payload.get("integral_outputs")),
        )
        k, data = synthesize_uncertainty(
            plant,
            topology,
            weight,
            structure,
            error_weight=config["error_weight"],
            effort_weight=config["effort_weight"],
            gamma_target=config["gamma_target"],
            scaling_mode=scaling_mode,
            scaling_max_order=scaling_max_order,
            integral_outputs=config["integral_outputs"],
        )
        if k is not None:
            ctr = DynamicController(
                k.A,
                k.B,
                k.C,
                k.D,
                feedback_sign="negative",
                provenance=build_provenance(
                    op,
                    model_revision=plant.revision,
                    parameters=config,
                    sources=sources,
                ),
            )
            data["controller"] = ctr.to_dict()
    data["profile_version"] = 1
    return Result(
        status="success" if data["status"] == "certified" else "inconclusive",
        data=data,
        assumptions={
            "time_domain": "continuous",
            "topology": topology,
            "structure": structure,
            "delta_norm_upper": 1.0,
            "feedback": "negative_for_plain_lti",
        },
        diagnostics={"scientific_status": data["status"], "reason": data.get("reason")},
        provenance=build_provenance(
            op, model_revision=plant.revision, parameters=config, sources=sources
        ),
    )
