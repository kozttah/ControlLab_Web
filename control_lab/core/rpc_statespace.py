"""Adaptadores RPC de análise, síntese e simulação em espaço de estados."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from control_lab.diagnostics import (
    UnsupportedModelError,
    ValidationError,
)

from .models import (
    StateSpace,
)
from .rpc_inputs import (
    _coerce_array,
    _coerce_poles,
    _extract_ss_dims,
    _pick_param,
    _resolve_plant_or_matrices,
)
from .rpc_support import (
    _build_rpc_response,
    _result_to_rpc_response,
)
from .tensors import tensor_to_array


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
        raise ValidationError(
            "Matriz Q (ou q_scale com planta StateSpace) é obrigatória para design_lqr."
        )

    if "R" in payload and payload["R"] is not None:
        R_arr = _coerce_array(payload["R"], name="R", ndim=2)
    elif "r_scale" in payload and payload["r_scale"] is not None and m_dim is not None:
        r_scale = float(payload["r_scale"])
        if not np.isfinite(r_scale) or r_scale <= 0.0:
            raise ValidationError("r_scale deve ser número real positivo finito.")
        R_arr = r_scale * np.eye(m_dim, dtype=np.float64)
    else:
        raise ValidationError(
            "Matriz R (ou r_scale com planta StateSpace) é obrigatória para design_lqr."
        )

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
                raise ValidationError(
                    "t_final > 0 e n_steps >= 2 são obrigatórios para resposta temporal."
                )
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
    Q_i_arr = (
        _coerce_array(payload["Q_i"], name="Q_i", ndim=2)
        if payload.get("Q_i") is not None
        else None
    )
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
            res = design_observer(
                plant_obj, poles=poles, method=method, tol=tol, raise_on_error=False
            )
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
        plant_obj, mats = _resolve_plant_or_matrices(
            payload, store=store, project_id=req["project_id"]
        )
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
