"""Adaptadores RPC de problemas LMI/SDP e recuperação de soluções."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np

from control_lab.diagnostics import (
    HypothesisViolatedError,
    UnsupportedModelError,
    ValidationError,
    build_provenance,
)

from .controllers import DynamicController
from .models import (
    TSStateSpace,
)
from .rpc_fuzzy_observer import (
    _extract_ts_observer_matrices,
    _parse_ts_observer_spec_options,
    _resolve_ts_observer_method,
)
from .rpc_inputs import (
    _coerce_array,
    _opt_finite_float,
    _pick_param,
    _resolve_from_store_or_inline,
    _resolve_plant_or_matrices,
    _store_put_object,
)
from .rpc_support import (
    _build_rpc_response,
    _result_to_rpc_response,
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
        hinf_brl_lmi,
        lqr_lmi,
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
            plant_obj, mats = _resolve_plant_or_matrices(
                payload, store=store, project_id=project_id, require_B=True
            )
            alpha = float(payload.get("alpha", 0.0 if t_key != "decay_rate" else 0.5))
            fb_sign = str(payload.get("feedback_sign", "positive"))
            if plant_obj is not None:
                return continuous_stabilization_lmi(plant_obj, alpha=alpha, feedback_sign=fb_sign)
            return continuous_stabilization_lmi(
                mats["A"], mats["B"], alpha=alpha, feedback_sign=fb_sign
            )
        if t_key == "lqr_lmi":
            plant_obj, mats = _resolve_plant_or_matrices(
                payload, store=store, project_id=project_id, require_B=True
            )
            return lqr_lmi(
                plant_obj if plant_obj is not None else mats["A"],
                None if plant_obj is not None else mats["B"],
                Q_cost=_coerce_array(payload["Q_cost"], name="Q_cost", ndim=2)
                if "Q_cost" in payload
                else None,
                R_cost=_coerce_array(payload["R_cost"], name="R_cost", ndim=2)
                if "R_cost" in payload
                else None,
                feedback_sign=str(payload.get("feedback_sign", "negative")),
            )
        if t_key == "regional_pole_placement":
            plant_obj, mats = _resolve_plant_or_matrices(
                payload, store=store, project_id=project_id, require_B=True
            )
            radius = float(payload["radius"])
            alpha_opt: float | None = (
                float(payload["alpha"]) if payload.get("alpha") is not None else None
            )
            fb_sign = str(payload.get("feedback_sign", "positive"))
            if plant_obj is not None:
                return regional_pole_placement_lmi(
                    plant_obj, radius=radius, alpha=alpha_opt, feedback_sign=fb_sign
                )
            return regional_pole_placement_lmi(
                mats["A"], mats["B"], radius=radius, alpha=alpha_opt, feedback_sign=fb_sign
            )
        if t_key == "hinf_brl":
            for k in ("A", "B1", "B2", "C1"):
                if k not in payload:
                    raise ValidationError(f"Template hinf_brl exige matriz '{k}'.")
            return hinf_brl_lmi(
                _coerce_array(payload["A"], name="A", ndim=2),
                _coerce_array(payload["B1"], name="B1", ndim=2),
                _coerce_array(payload["B2"], name="B2", ndim=2),
                _coerce_array(payload["C1"], name="C1", ndim=2),
                D11=_coerce_array(payload["D11"], name="D11", ndim=2)
                if payload.get("D11") is not None
                else None,
                D12=_coerce_array(payload["D12"], name="D12", ndim=2)
                if payload.get("D12") is not None
                else None,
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


def _handle_optimization_ts_unmeasured_observer_lmi(
    req: dict[str, Any], store: Any
) -> dict[str, Any]:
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

    method_val = _resolve_ts_observer_method(
        payload, options, ts_obj=ts_obj, infer_user_defined=True
    )
    da_in, dc_in, meas_idx_list, max_sec_int, n_samp_int = _parse_ts_observer_spec_options(
        payload, options
    )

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
        dmvt_pairs = [
            (da_m, dc_m)
            for da_m in dmvt_spec.delta_A_vertices
            for dc_m in dmvt_spec.delta_C_vertices
        ]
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
            if lip_val > 0.0 and all(
                bool(np.allclose(m, 0.0, atol=1e-15, rtol=0.0)) for m in da_list
            ):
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
            raise HypothesisViolatedError(
                f"Ganho de observador L_{idx_g} recuperado contém valores não finitos."
            )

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
            **(
                {"measured_B_vertices": [value.tolist() for value in b_full_obs]}
                if b_full_obs
                else {}
            ),
            "delta_A_vertices": da_ser,
            "delta_C_vertices": dc_ser,
            "measured_premises": meas_prems_out,
            "unmeasured_premises": unmeas_prems_out,
            "plant_ref": {"id": ts_obj.id, "revision": ts_obj.revision}
            if ts_obj is not None
            else None,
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
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            status="success",
            result={
                "script": script,
                "filename": "controllab_sdp.py" if is_python else "controllab_sdp.m",
                "media_type": "text/x-python" if is_python else "text/plain",
            },
            assumptions={"offline_execution": True},
            diagnostics={},
            provenance=build_provenance(op),
            warnings=[],
            error=None,
            fallback_algorithm=op,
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
