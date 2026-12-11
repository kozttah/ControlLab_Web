"""Adaptadores e entradas RPC dos observadores Takagi–Sugeno."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Callable

import numpy as np

from control_lab.diagnostics import (
    DimensionMismatchError,
    ResourceLimitError,
    UnsupportedModelError,
    ValidationError,
    build_provenance,
)

from .models import (
    TSStateSpace,
)
from .rpc_inputs import (
    _UNSET,
    _coerce_array,
    _opt_finite_float,
    _pick_param,
    _resolve_from_store_or_inline,
)
from .rpc_support import (
    _build_rpc_response,
    _to_python_native,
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
        a_list = [
            _coerce_array(mat, name=f"A_vertices[{i}]", ndim=2) for i, mat in enumerate(raw_a)
        ]
        c_list = [
            _coerce_array(mat, name=f"C_vertices[{i}]", ndim=2) for i, mat in enumerate(raw_c)
        ]
        if len(c_list) == 1 and len(a_list) > 1:
            c_list = [c_list[0] for _ in range(len(a_list))]
        b_list_opt: list[np.ndarray] | None = None
        if payload.get("B_vertices") is not None:
            raw_b = payload["B_vertices"]
            if (
                isinstance(raw_b, (str, bytes))
                or not isinstance(raw_b, Sequence)
                or len(raw_b) == 0
            ):
                raise ValidationError("B_vertices deve ser uma lista não vazia de matrizes 2D.")
            b_list_opt = [
                _coerce_array(mat, name=f"B_vertices[{i}]", ndim=2) for i, mat in enumerate(raw_b)
            ]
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
        if (
            not isinstance(raw_method, str)
            or raw_method.strip().lower() not in SUPPORTED_TS_OBSERVER_METHODS
        ):
            raise ValidationError(
                message=(
                    f"Método de observador TS inválido: {raw_method!r}. "
                    f"Suportados: {sorted(SUPPORTED_TS_OBSERVER_METHODS)}."
                ),
                parameters={
                    "method": raw_method,
                    "supported": sorted(SUPPORTED_TS_OBSERVER_METHODS),
                },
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
        da_in = [
            _coerce_array(m, name=f"delta_A_vertices[{i}]", ndim=2) for i, m in enumerate(raw_da)
        ]

    if payload.get("delta_C_vertices") is not None:
        raw_dc = payload["delta_C_vertices"]
        if isinstance(raw_dc, (str, bytes)) or not isinstance(raw_dc, Sequence) or len(raw_dc) == 0:
            raise ValidationError("delta_C_vertices deve ser uma lista não vazia de matrizes 2D.")
        dc_in = [
            _coerce_array(m, name=f"delta_C_vertices[{i}]", ndim=2) for i, m in enumerate(raw_dc)
        ]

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
    if (
        isinstance(max_sec_raw, bool)
        or not isinstance(max_sec_raw, (int, np.integer))
        or int(max_sec_raw) < 1
    ):
        raise ValidationError(
            f"max_sector_vertices deve ser inteiro >= 1, recebido {max_sec_raw!r}."
        )

    n_samp_raw = _pick_param(payload, options, "n_sample_points", 512)
    if (
        isinstance(n_samp_raw, bool)
        or not isinstance(n_samp_raw, (int, np.integer))
        or int(n_samp_raw) < 8
    ):
        raise ValidationError(f"n_sample_points deve ser inteiro >= 8, recebido {n_samp_raw!r}.")

    return da_in, dc_in, meas_idx_list, int(max_sec_raw), int(n_samp_raw)


def _handle_fuzzy_derive_ts_unmeasured_observer_spec(
    req: dict[str, Any], store: Any
) -> dict[str, Any]:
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

    method_val = _resolve_ts_observer_method(
        payload, options, ts_obj=ts_obj, infer_user_defined=False
    )
    da_in, dc_in, meas_idx_list, max_sec_int, n_samp_int = _parse_ts_observer_spec_options(
        payload, options
    )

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


def _handle_fuzzy_simulate_ts_unmeasured_observer(
    req: dict[str, Any], store: Any
) -> dict[str, Any]:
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
        method_val = _resolve_ts_observer_method(
            payload, options, ts_obj=ts_obj, infer_user_defined=True
        )
        da_in, dc_in, meas_idx_list, max_sec_int, n_samp_int = _parse_ts_observer_spec_options(
            payload, options
        )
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
            if (
                isinstance(raw_b_ov, (str, bytes))
                or not isinstance(raw_b_ov, Sequence)
                or len(raw_b_ov) == 0
            ):
                raise ValidationError("B_vertices deve ser uma lista não vazia de matrizes 2D.")
            b_list_override = [
                _coerce_array(mat, name=f"B_vertices[{i}]", ndim=2)
                for i, mat in enumerate(raw_b_ov)
            ]
    else:
        n_states = int(a_list[0].shape[0])
        n_outputs = int(c_list[0].shape[0])
        n_rules = len(a_list)

        if payload.get("jacobian_min") is not None or payload.get("jacobian_max") is not None:
            if payload.get("jacobian_min") is None or payload.get("jacobian_max") is None:
                raise ValidationError(
                    "jacobian_min e jacobian_max devem ser fornecidos em conjunto."
                )
            spec = build_dmvt_nonlinearity_spec(
                a_list,
                c_list,
                jacobian_min=_coerce_array(payload["jacobian_min"], name="jacobian_min", ndim=2),
                jacobian_max=_coerce_array(payload["jacobian_max"], name="jacobian_max", ndim=2),
                output_jacobian_min=(
                    _coerce_array(
                        payload["output_jacobian_min"], name="output_jacobian_min", ndim=2
                    )
                    if payload.get("output_jacobian_min") is not None
                    else None
                ),
                output_jacobian_max=(
                    _coerce_array(
                        payload["output_jacobian_max"], name="output_jacobian_max", ndim=2
                    )
                    if payload.get("output_jacobian_max") is not None
                    else None
                ),
            )
        else:
            raw_da = payload.get("delta_A_vertices")
            raw_dc = payload.get("delta_C_vertices")
            da_list = (
                [
                    _coerce_array(m, name=f"delta_A_vertices[{i}]", ndim=2)
                    for i, m in enumerate(raw_da)
                ]
                if isinstance(raw_da, Sequence)
                and not isinstance(raw_da, (str, bytes))
                and len(raw_da) > 0
                else [np.zeros((n_states, n_states), dtype=np.float64)]
            )
            dc_list = (
                [
                    _coerce_array(m, name=f"delta_C_vertices[{i}]", ndim=2)
                    for i, m in enumerate(raw_dc)
                ]
                if isinstance(raw_dc, Sequence)
                and not isinstance(raw_dc, (str, bytes))
                and len(raw_dc) > 0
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
            w_fixed = _coerce_array(
                payload["premise_weights"], name="premise_weights", ndim=1, shape=(n_rules,)
            )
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
    if (
        raw_gains is None
        or isinstance(raw_gains, (str, bytes))
        or not isinstance(raw_gains, Sequence)
        or len(raw_gains) == 0
    ):
        raise ValidationError(
            "fuzzy.simulate_ts_unmeasured_observer exige 'observer_gains' (ou 'L_i')."
        )
    gains_l = [
        _coerce_array(mat, name=f"observer_gains[{i}]", ndim=2) for i, mat in enumerate(raw_gains)
    ]

    if "x0" not in payload or "x_hat0" not in payload:
        raise ValidationError("fuzzy.simulate_ts_unmeasured_observer exige 'x0' e 'x_hat0'.")
    x0_vec = _coerce_array(payload["x0"], name="x0", ndim=1)
    xh0_vec = _coerce_array(payload["x_hat0"], name="x_hat0", ndim=1)

    t_eval_arr: np.ndarray | None = None
    if payload.get("t_eval") is not None:
        t_eval_arr = _coerce_array(payload["t_eval"], name="t_eval", ndim=1)
        if t_eval_arr.size < 2 or not bool(np.all(np.diff(t_eval_arr) > 0.0)):
            raise ValidationError(
                "t_eval deve conter ao menos 2 instantes estritamente crescentes."
            )
        t_span_pair = (float(t_eval_arr[0]), float(t_eval_arr[-1]))
        dt_sim = (
            float(payload["dt"])
            if payload.get("dt") is not None
            else float(np.median(np.diff(t_eval_arr)))
        )
    else:
        raw_span = payload.get("t_span", [0.0, 5.0])
        if (
            isinstance(raw_span, (str, bytes))
            or not isinstance(raw_span, Sequence)
            or len(raw_span) != 2
        ):
            raise ValidationError("t_span deve ser um par [t0, tf].")
        t_span_pair = (float(raw_span[0]), float(raw_span[1]))
        dt_raw = payload.get("dt", 0.02)
        if isinstance(dt_raw, bool) or not isinstance(
            dt_raw, (int, float, np.integer, np.floating)
        ):
            raise ValidationError("dt deve ser número real positivo finito.")
        dt_sim = float(dt_raw)

    if not math.isfinite(dt_sim) or dt_sim <= 0.0:
        raise ValidationError(f"dt deve ser estritamente positivo e finito, recebido {dt_sim!r}.")
    if t_span_pair[1] <= t_span_pair[0]:
        raise ValidationError(
            f"t_span inválido: tf ({t_span_pair[1]}) deve ser > t0 ({t_span_pair[0]})."
        )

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
        fb_sign_str = (
            str(_pick_param(payload, options, "feedback_sign", "negative")).lower().strip()
        )
        if fb_sign_str not in ("negative", "positive"):
            raise ValidationError(f"feedback_sign inválido: {fb_sign_str!r}.")
        s_val = -1.0 if fb_sign_str == "negative" else 1.0

        if use_auto_ts_spec:
            assert ts_obj is not None
            n_plant_rules = len(ts_obj.vertices)
            allowed_k_counts = {1, n_rules, n_plant_rules}
            if (
                isinstance(raw_k, (str, bytes))
                or not isinstance(raw_k, Sequence)
                or len(raw_k) not in allowed_k_counts
            ):
                raise ValidationError(
                    f"controller_gains/K_i deve conter {sorted(allowed_k_counts)} matrizes."
                )
            k_list = [
                _coerce_array(mat, name=f"controller_gains[{i}]", ndim=2)
                for i, mat in enumerate(raw_k)
            ]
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
                    k_eff = sum(
                        (float(wk_m[i]) * k_list[i] for i in range(n_rules)),
                        np.zeros_like(k_list[0]),
                    )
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
                    k_eff = sum(
                        (float(wk_full[i]) * k_list[i] for i in range(n_plant_rules)),
                        np.zeros_like(k_list[0]),
                    )
                    return s_val * (k_eff @ x_cur)

                u_fn = _plant_pdc_u_fn
        else:
            assert premise_fn is not None
            if (
                isinstance(raw_k, (str, bytes))
                or not isinstance(raw_k, Sequence)
                or len(raw_k) not in (1, n_rules)
            ):
                raise ValidationError(f"controller_gains/K_i deve conter 1 ou {n_rules} matrizes.")
            k_list = [
                _coerce_array(mat, name=f"controller_gains[{i}]", ndim=2)
                for i, mat in enumerate(raw_k)
            ]
            if len(k_list) == 1 and n_rules > 1:
                k_list = [k_list[0] for _ in range(n_rules)]
            prem_legacy_fn = premise_fn

            def _pdc_u_fn(_t: float, x_cur: np.ndarray) -> np.ndarray:
                w = prem_legacy_fn(x_cur)
                k_eff = sum(
                    (float(w[i]) * k_list[i] for i in range(n_rules)), np.zeros_like(k_list[0])
                )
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
                raise DimensionMismatchError(
                    f"u deve ser escalar, 1D ou 2D, recebido {u_arr_in.ndim}D."
                )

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
