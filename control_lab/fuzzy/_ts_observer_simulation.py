"""Callbacks de planta/observador e integração RK4 com diagnóstico de convergência."""

from __future__ import annotations

import inspect
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from control_lab.core.models import TSStateSpace
from control_lab.diagnostics import (
    NumericalInconclusiveError,
    UnsupportedModelError,
    ValidationError,
)

from ._ts_observer_basis import (
    _active_symbols,
    _allowed_measured_symbols,
    _build_symbolic_vector_product,
    _eval_expr_grid_scalar,
    _exact_sensor_coordinates,
    _extract_premise_lists,
    _group_vertex_only_rules,
    _is_zero_expr,
    _matrix_to_expr_grid,
    _measured_symbolic_plan,
    _normalize_bounds_dict,
    _parse_expr_grid,
)
from ._ts_observer_validation import (
    TSUnmeasuredObserverSpec,
    _coerce_finite_matrix,
    _coerce_finite_vector,
    _coerce_ts_state_space,
)
from .symbolic_qlpv import (
    ParsedExpression,
    evaluate_scalar,
    parse_expression,
    split_additive_by_variables,
    substitute_variables,
)
from .ts_bridge import evaluate_ts_premise_weights


def _eval_full_ts_weights_from_state(
    ts_obj: TSStateSpace,
    state_vec: np.ndarray,
    *,
    prem_vars: Sequence[str],
    meas_prem_set: set[str],
    unmeas_prem_set: set[str],
    measured_indices: Sequence[int],
    unmeasured_indices: Sequence[int],
    override_env: Mapping[str, float] | None = None,
) -> np.ndarray:
    """Avalia os R pesos convexos h_r(z) da planta TS de forma passiva (sem eval/exec)."""
    n_rules = ts_obj.n_vertices
    if n_rules == 1:
        return np.ones(1, dtype=np.float64)

    env: dict[str, float] = {
        ts_obj.state_names[i]: float(state_vec[i]) for i in range(ts_obj.n_states)
    }
    dom_bounds = _normalize_bounds_dict(
        ts_obj.domain.get("bounds") if isinstance(ts_obj.domain, Mapping) else None
    )

    for k, p_var in enumerate(prem_vars):
        if override_env is not None and p_var in override_env:
            env[p_var] = float(override_env[p_var])
            continue
        if p_var in env:
            if p_var in dom_bounds:
                lo_b, hi_b = dom_bounds[p_var]
                env[p_var] = float(np.clip(env[p_var], lo_b, hi_b))
            continue
        # Mapeia premissas abstratas (ex.: z1 em modelos demo) deterministicamente ao estado correspondente
        if p_var in unmeas_prem_set and len(unmeasured_indices) > 0:
            s_idx = unmeasured_indices[k % len(unmeasured_indices)]
        elif p_var in meas_prem_set and len(measured_indices) > 0:
            s_idx = measured_indices[k % len(measured_indices)]
        else:
            s_idx = k % ts_obj.n_states
        val = float(state_vec[s_idx])
        if p_var in dom_bounds:
            lo_b, hi_b = dom_bounds[p_var]
            val = float(np.clip(val, lo_b, hi_b))
        env[p_var] = val

    if override_env is not None:
        for k_ov, v_ov in override_env.items():
            env[k_ov] = float(v_ov)

    res = evaluate_ts_premise_weights(ts_obj, env)
    if res.status == "success" and res.data is not None:
        return np.asarray(res.data["weights"], dtype=np.float64)

    ms = ts_obj.membership_spec
    funcs = ms.get("functions", [])
    if isinstance(funcs, Sequence) and len(funcs) == n_rules:
        if all(isinstance(f, Mapping) and isinstance(f.get("expression"), str) for f in funcs):
            raw_w: list[float] = []
            for f in funcs:
                w_val = max(0.0, float(evaluate_scalar(str(f["expression"]), env)))
                raw_w.append(w_val)
            w_arr = np.asarray(raw_w, dtype=np.float64)
            s_w = float(np.sum(w_arr))
            if s_w > 1e-12:
                return w_arr / s_w

        n_prem = len(prem_vars)
        if n_prem >= 1 and n_rules == (1 << n_prem) and all(p in dom_bounds for p in prem_vars):
            w0_l: list[float] = []
            w1_l: list[float] = []
            for p_var in prem_vars:
                lo_p, hi_p = dom_bounds[p_var]
                span_p = hi_p - lo_p
                if span_p <= 1e-12:
                    w0_l.append(0.5)
                    w1_l.append(0.5)
                else:
                    zp = float(np.clip(env[p_var], lo_p, hi_p))
                    w0 = (zp - lo_p) / span_p
                    w0_l.append(w0)
                    w1_l.append(1.0 - w0)
            out_w = np.ones(n_rules, dtype=np.float64)
            for r_idx in range(n_rules):
                for k_p in range(n_prem):
                    bit = (r_idx >> (n_prem - 1 - k_p)) & 1
                    out_w[r_idx] *= w0_l[k_p] if bit == 0 else w1_l[k_p]
            return out_w

    return np.full(n_rules, 1.0 / float(n_rules), dtype=np.float64)


def build_ts_observer_simulation_callbacks(
    ts_model: TSStateSpace | Mapping[str, Any],
    spec: TSUnmeasuredObserverSpec,
) -> dict[str, Callable[..., Any]]:
    """Constrói callbacks fiéis separando dinâmica real da planta e observador agendado apenas por sinais medidos."""
    ts_obj = _coerce_ts_state_space(ts_model)
    n_states = spec.n_states
    n_outputs = spec.n_outputs
    n_inputs = ts_obj.n_inputs
    r_m = len(spec.A_vertices)

    prem_vars, meas_prem_list, unmeas_prem_list = _extract_premise_lists(ts_obj)
    meas_prem_set = set(meas_prem_list)
    unmeas_prem_set = set(unmeas_prem_list)

    c_obs_list = (
        spec.C_vertices
        if len(spec.C_vertices) == r_m
        else tuple(spec.C_vertices[0] for _ in range(r_m))
    )
    b_obs_list = (
        (
            spec.B_vertices
            if len(spec.B_vertices) == r_m
            else tuple(spec.B_vertices[0] for _ in range(r_m))
        )
        if spec.B_vertices is not None
        else tuple(ts_obj.vertices[0]["B"] for _ in range(r_m))
    )

    # Mapa de recuperação de estados medidos x_j a partir de y (sem vazar x real não medido!)
    c0 = c_obs_list[0]
    sensor_map: dict[int, tuple[int, float]] = {}
    for j_m in spec.measured_indices:
        for gamma in range(n_outputs):
            if any(
                not np.allclose(cm[gamma, :], c0[gamma, :], atol=1e-12, rtol=0.0)
                for cm in c_obs_list[1:]
            ):
                continue
            nz = [col for col in range(n_states) if abs(float(c0[gamma, col])) > 1e-12]
            if len(nz) == 1 and nz[0] == j_m:
                sensor_map[j_m] = (gamma, float(c0[gamma, j_m]))
                break

    ts_deriv = (
        ts_obj.provenance.get("ts_derivation") if isinstance(ts_obj.provenance, Mapping) else None
    )
    has_symbolic = (
        isinstance(ts_deriv, Mapping)
        and "A_expr" in ts_deriv
        and isinstance(ts_deriv.get("state_bounds"), Mapping)
        and len(ts_deriv["state_bounds"]) > 0
    )

    if has_symbolic:
        assert isinstance(ts_deriv, Mapping)
        state_bounds = _normalize_bounds_dict(ts_deriv.get("state_bounds"))
        external_bounds = _normalize_bounds_dict(ts_deriv.get("external_bounds"))
        state_var_names = (
            list(ts_obj.state_names)
            if len(ts_obj.state_names) == n_states
            and all(nm in state_bounds for nm in ts_obj.state_names)
            else list(state_bounds.keys())
        )
        all_domain_bounds = {**state_bounds, **external_bounds}
        lo_x = np.array([state_bounds[nm][0] for nm in state_var_names], dtype=np.float64)
        hi_x = np.array([state_bounds[nm][1] for nm in state_var_names], dtype=np.float64)
        ext_mid_env = {k: 0.5 * (v[0] + v[1]) for k, v in external_bounds.items()}

        A_parsed = _parse_expr_grid(
            ts_deriv["A_expr"], expected_shape=(n_states, n_states), name="A_expr"
        )
        B_parsed = (
            _parse_expr_grid(ts_deriv["B_expr"], expected_shape=(n_states, n_inputs), name="B_expr")
            if "B_expr" in ts_deriv and ts_deriv["B_expr"] is not None
            else _matrix_to_expr_grid(ts_obj.vertices[0]["B"])
        )
        C_parsed = (
            _parse_expr_grid(
                ts_deriv["C_expr"], expected_shape=(n_outputs, n_states), name="C_expr"
            )
            if "C_expr" in ts_deriv and ts_deriv["C_expr"] is not None
            else _matrix_to_expr_grid(ts_obj.vertices[0]["C"])
        )

        raw_sector_prems = ts_deriv.get("premises")
        if not isinstance(raw_sector_prems, Sequence):
            raw_sector_prems = ts_obj.membership_spec.get("sector_premises")

        prem_expr_map: dict[str, ParsedExpression] = {}
        sector_prems_clean: list[dict[str, Any]] = []
        if isinstance(raw_sector_prems, Sequence) and len(raw_sector_prems) > 0:
            for p_item in raw_sector_prems:
                if isinstance(p_item, Mapping) and "name" in p_item and "expression" in p_item:
                    p_nm = str(p_item["name"])
                    p_pe = parse_expression(p_item["expression"])
                    prem_expr_map[p_nm] = p_pe
                    is_m = (
                        True
                        if p_nm in meas_prem_set
                        else (
                            False if p_nm in unmeas_prem_set else bool(p_item.get("measured", True))
                        )
                    )
                    sector_prems_clean.append(
                        {
                            "name": p_nm,
                            "parsed": p_pe,
                            "min": float(p_item["min"]),
                            "max": float(p_item["max"]),
                            "measured": is_m,
                        }
                    )

        A_true_state = (
            [[substitute_variables(cell, prem_expr_map) for cell in row] for row in A_parsed]
            if prem_expr_map
            else A_parsed
        )
        B_true_state = (
            [[substitute_variables(cell, prem_expr_map) for cell in row] for row in B_parsed]
            if prem_expr_map
            else B_parsed
        )
        C_true_state = (
            [[substitute_variables(cell, prem_expr_map) for cell in row] for row in C_parsed]
            if prem_expr_map
            else C_parsed
        )

        sensor_map = _exact_sensor_coordinates(
            C_parsed, set(range(n_states)) - set(spec.measured_indices)
        )
        if set(sensor_map) != set(spec.measured_indices):
            raise ValidationError(
                "A composição não dispõe de saídas isoladas para o agendamento medido."
            )
        allowed_frozen = _allowed_measured_symbols(
            state_var_names, spec.measured_indices, sector_prems_clean, external_bounds
        )

        A_meas_ast = [
            [split_additive_by_variables(c, allowed_frozen)[0] for c in row] for row in A_parsed
        ]
        B_meas_ast = [
            [split_additive_by_variables(c, allowed_frozen)[0] for c in row] for row in B_parsed
        ]
        C_meas_ast = [
            [split_additive_by_variables(c, allowed_frozen)[0] for c in row] for row in C_parsed
        ]

        A_unmeas_state = [
            [
                substitute_variables(
                    split_additive_by_variables(c, allowed_frozen)[1], prem_expr_map
                )
                if prem_expr_map
                else split_additive_by_variables(c, allowed_frozen)[1]
                for c in row
            ]
            for row in A_parsed
        ]
        B_unmeas_state = [
            [
                substitute_variables(
                    split_additive_by_variables(c, allowed_frozen)[1], prem_expr_map
                )
                if prem_expr_map
                else split_additive_by_variables(c, allowed_frozen)[1]
                for c in row
            ]
            for row in B_parsed
        ]
        C_unmeas_state = [
            [
                substitute_variables(
                    split_additive_by_variables(c, allowed_frozen)[1], prem_expr_map
                )
                if prem_expr_map
                else split_additive_by_variables(c, allowed_frozen)[1]
                for c in row
            ]
            for row in C_parsed
        ]

        phi_expr = _build_symbolic_vector_product(A_unmeas_state, state_var_names)
        psi_expr = _build_symbolic_vector_product(C_unmeas_state, state_var_names)
        b_unmeas_has_terms = any(not _is_zero_expr(c) for row in B_unmeas_state for c in row)

        if any(
            lo != hi
            for name, (lo, hi) in external_bounds.items()
            if name in _active_symbols(A_true_state, B_true_state, C_true_state)
        ):
            raise UnsupportedModelError(
                "A simulação não recebe séries de premissas externas variáveis."
            )
        _, _, _, active_prems = _measured_symbolic_plan(
            (A_meas_ast, B_meas_ast, C_meas_ast),
            sector_prems_clean,
            prem_expr_map,
            all_domain_bounds,
            r_m,
        )
        if (1 << len(active_prems)) != r_m:
            raise ValidationError("A base medida e seus pesos têm cardinalidades incompatíveis.")

        def _reconstruct_tilde_x_sym(y_val: np.ndarray, x_hat: np.ndarray) -> np.ndarray:
            xt = x_hat.copy()
            for j_m, (g_row, c_gj) in sensor_map.items():
                xt[j_m] = float(y_val[g_row]) / c_gj
            return np.clip(xt, lo_x, hi_x)

        def _measured_premise_sym(
            y_val: np.ndarray, x_hat: np.ndarray, _u_val: np.ndarray | None = None
        ) -> np.ndarray:
            if r_m == 1:
                return np.ones(1, dtype=np.float64)
            xt = _reconstruct_tilde_x_sym(y_val, x_hat)
            env_m = {**ext_mid_env, **{state_var_names[i]: float(xt[i]) for i in range(n_states)}}
            m_p = len(active_prems)
            w0_l: list[float] = []
            w1_l: list[float] = []
            for p_pe, z_lo, z_hi in active_prems:
                zk = float(np.clip(evaluate_scalar(p_pe, env_m), z_lo, z_hi))
                span_z = z_hi - z_lo
                w0 = (zk - z_lo) / span_z if span_z > 1e-12 else 0.5
                w0_l.append(w0)
                w1_l.append(1.0 - w0)
            h_m: np.ndarray = np.ones(r_m, dtype=np.float64)
            for r_idx in range(r_m):
                for k_p in range(m_p):
                    bit = (r_idx >> (m_p - 1 - k_p)) & 1
                    h_m[r_idx] *= w0_l[k_p] if bit == 0 else w1_l[k_p]
            return h_m

        def _plant_rhs_sym(x_cur: np.ndarray, u_val: np.ndarray | None = None) -> np.ndarray:
            xc = np.clip(x_cur, lo_x, hi_x)
            env_p = {**ext_mid_env, **{state_var_names[i]: float(xc[i]) for i in range(n_states)}}
            env_raw = {
                **ext_mid_env,
                **{state_var_names[i]: float(x_cur[i]) for i in range(n_states)},
            }
            try:
                A_x = _eval_expr_grid_scalar(A_true_state, env_raw)
            except ValidationError:
                A_x = _eval_expr_grid_scalar(A_true_state, env_p)
            dx = A_x @ x_cur
            if u_val is not None:
                try:
                    B_x = _eval_expr_grid_scalar(B_true_state, env_raw)
                except ValidationError:
                    B_x = _eval_expr_grid_scalar(B_true_state, env_p)
                dx = dx + B_x @ u_val
            return dx

        def _plant_output_sym(x_cur: np.ndarray, _u_val: np.ndarray | None = None) -> np.ndarray:
            xc = np.clip(x_cur, lo_x, hi_x)
            env_p = {**ext_mid_env, **{state_var_names[i]: float(xc[i]) for i in range(n_states)}}
            env_raw = {
                **ext_mid_env,
                **{state_var_names[i]: float(x_cur[i]) for i in range(n_states)},
            }
            try:
                C_x = _eval_expr_grid_scalar(C_true_state, env_raw)
            except ValidationError:
                C_x = _eval_expr_grid_scalar(C_true_state, env_p)
            return C_x @ x_cur

        def _obs_nonlinearity_sym(
            tilde_x: np.ndarray, u_val: np.ndarray | None = None
        ) -> np.ndarray:
            xt = np.clip(tilde_x, lo_x, hi_x)
            env_t = {**ext_mid_env, **{state_var_names[i]: float(xt[i]) for i in range(n_states)}}
            phi_val = np.array(
                [0.0 if _is_zero_expr(pe) else evaluate_scalar(pe, env_t) for pe in phi_expr],
                dtype=np.float64,
            )
            if b_unmeas_has_terms and u_val is not None:
                B_u = _eval_expr_grid_scalar(B_unmeas_state, env_t)
                phi_val = phi_val + B_u @ u_val
            return phi_val

        def _obs_output_nonlinearity_sym(
            tilde_x: np.ndarray, _u_val: np.ndarray | None = None
        ) -> np.ndarray:
            xt = np.clip(tilde_x, lo_x, hi_x)
            env_t = {**ext_mid_env, **{state_var_names[i]: float(xt[i]) for i in range(n_states)}}
            return np.array(
                [0.0 if _is_zero_expr(pe) else evaluate_scalar(pe, env_t) for pe in psi_expr],
                dtype=np.float64,
            )

        return {
            "plant_rhs_fn": _plant_rhs_sym,
            "plant_output_fn": _plant_output_sym,
            "measured_premise_fn": _measured_premise_sym,
            "reconstruct_tilde_x_fn": _reconstruct_tilde_x_sym,
            "observer_nonlinearity_fn": _obs_nonlinearity_sym,
            "observer_output_nonlinearity_fn": _obs_output_nonlinearity_sym,
        }

    # Caso 2: TSStateSpace puramente por vértices
    _, _, _, _, _, rule_groups = _group_vertex_only_rules(ts_obj, prem_vars, meas_prem_set)
    plant_A_vo = (
        spec.plant_A_vertices
        if spec.plant_A_vertices is not None
        else tuple(v["A"] for v in ts_obj.vertices)
    )
    plant_B_vo = (
        spec.plant_B_vertices
        if spec.plant_B_vertices is not None
        else tuple(v["B"] for v in ts_obj.vertices)
    )
    plant_C_vo = (
        spec.plant_C_vertices
        if spec.plant_C_vertices is not None
        else tuple(v["C"] for v in ts_obj.vertices)
    )
    n_plant_rules = len(plant_A_vo)

    dom_state_bounds = _normalize_bounds_dict(
        ts_obj.domain.get("state_bounds", ts_obj.domain.get("bounds"))
        if isinstance(ts_obj.domain, Mapping)
        else None
    )
    lo_vo = np.array(
        [
            dom_state_bounds[nm][0] if nm in dom_state_bounds else -np.inf
            for nm in ts_obj.state_names
        ],
        dtype=np.float64,
    )
    hi_vo = np.array(
        [
            dom_state_bounds[nm][1] if nm in dom_state_bounds else np.inf
            for nm in ts_obj.state_names
        ],
        dtype=np.float64,
    )
    dom_all_bounds = _normalize_bounds_dict(
        ts_obj.domain.get("bounds") if isinstance(ts_obj.domain, Mapping) else None
    )
    unmeas_mid_override = {
        u_nm: 0.5 * (dom_all_bounds[u_nm][0] + dom_all_bounds[u_nm][1])
        for u_nm in unmeas_prem_list
        if u_nm in dom_all_bounds
    }

    def _reconstruct_tilde_x_vo(y_val: np.ndarray, x_hat: np.ndarray) -> np.ndarray:
        xt = x_hat.copy()
        for j_m, (g_row, c_gj) in sensor_map.items():
            xt[j_m] = float(y_val[g_row]) / c_gj
        return np.clip(xt, lo_vo, hi_vo)

    def _measured_premise_vo(
        y_val: np.ndarray, x_hat: np.ndarray, _u_val: np.ndarray | None = None
    ) -> np.ndarray:
        if r_m == 1:
            return np.ones(1, dtype=np.float64)
        xt = _reconstruct_tilde_x_vo(y_val, x_hat)
        # Marginaliza exatamente os pesos completos com premissas não medidas fixas no ponto médio nominal
        w_full = _eval_full_ts_weights_from_state(
            ts_obj,
            xt,
            prem_vars=prem_vars,
            meas_prem_set=meas_prem_set,
            unmeas_prem_set=unmeas_prem_set,
            measured_indices=spec.measured_indices,
            unmeasured_indices=spec.unmeasured_indices,
            override_env=unmeas_mid_override,
        )
        if len(rule_groups) == r_m:
            w_m = np.array([float(np.sum(w_full[grp])) for grp in rule_groups], dtype=np.float64)
            s_m = float(np.sum(w_m))
            if s_m > 1e-12:
                return w_m / s_m
        return np.full(r_m, 1.0 / float(r_m), dtype=np.float64)

    def _plant_rhs_vo(x_cur: np.ndarray, u_val: np.ndarray | None = None) -> np.ndarray:
        w_p = _eval_full_ts_weights_from_state(
            ts_obj,
            x_cur,
            prem_vars=prem_vars,
            meas_prem_set=meas_prem_set,
            unmeas_prem_set=unmeas_prem_set,
            measured_indices=spec.measured_indices,
            unmeasured_indices=spec.unmeasured_indices,
        )
        A_p = sum(
            (float(w_p[r]) * plant_A_vo[r] for r in range(n_plant_rules)),
            np.zeros((n_states, n_states)),
        )
        dx = A_p @ x_cur
        if u_val is not None:
            B_p = sum(
                (float(w_p[r]) * plant_B_vo[r] for r in range(n_plant_rules)),
                np.zeros((n_states, n_inputs)),
            )
            dx = dx + B_p @ u_val
        return dx

    def _plant_output_vo(x_cur: np.ndarray, _u_val: np.ndarray | None = None) -> np.ndarray:
        w_p = _eval_full_ts_weights_from_state(
            ts_obj,
            x_cur,
            prem_vars=prem_vars,
            meas_prem_set=meas_prem_set,
            unmeas_prem_set=unmeas_prem_set,
            measured_indices=spec.measured_indices,
            unmeasured_indices=spec.unmeasured_indices,
        )
        C_p = sum(
            (float(w_p[r]) * plant_C_vo[r] for r in range(n_plant_rules)),
            np.zeros((n_outputs, n_states)),
        )
        return C_p @ x_cur

    def _obs_nonlinearity_vo(tilde_x: np.ndarray, u_val: np.ndarray | None = None) -> np.ndarray:
        w_hat = _eval_full_ts_weights_from_state(
            ts_obj,
            tilde_x,
            prem_vars=prem_vars,
            meas_prem_set=meas_prem_set,
            unmeas_prem_set=unmeas_prem_set,
            measured_indices=spec.measured_indices,
            unmeasured_indices=spec.unmeasured_indices,
        )
        # Pesos medidos correspondentes por marginalização sobre os grupos
        w_m: np.ndarray
        if r_m == 1:
            w_m = np.ones(1, dtype=np.float64)
        elif len(rule_groups) == r_m:
            w_m_raw = np.array([float(np.sum(w_hat[grp])) for grp in rule_groups], dtype=np.float64)
            s_m = float(np.sum(w_m_raw))
            w_m = w_m_raw / s_m if s_m > 1e-12 else np.full(r_m, 1.0 / float(r_m), dtype=np.float64)
        else:
            w_m = np.full(r_m, 1.0 / float(r_m), dtype=np.float64)

        A_full_hat: np.ndarray = sum(
            (float(w_hat[r]) * plant_A_vo[r] for r in range(n_plant_rules)),
            np.zeros((n_states, n_states)),
        )
        A_meas_hat: np.ndarray = sum(
            (float(w_m[i]) * spec.A_vertices[i] for i in range(r_m)), np.zeros((n_states, n_states))
        )
        phi_val = (A_full_hat - A_meas_hat) @ tilde_x
        if u_val is not None:
            B_full_hat: np.ndarray = sum(
                (float(w_hat[r]) * plant_B_vo[r] for r in range(n_plant_rules)),
                np.zeros((n_states, n_inputs)),
            )
            B_meas_hat: np.ndarray = sum(
                (float(w_m[i]) * b_obs_list[i] for i in range(r_m)), np.zeros((n_states, n_inputs))
            )
            phi_val = phi_val + (B_full_hat - B_meas_hat) @ u_val
        return phi_val

    def _obs_output_nonlinearity_vo(
        tilde_x: np.ndarray, _u_val: np.ndarray | None = None
    ) -> np.ndarray:
        w_hat = _eval_full_ts_weights_from_state(
            ts_obj,
            tilde_x,
            prem_vars=prem_vars,
            meas_prem_set=meas_prem_set,
            unmeas_prem_set=unmeas_prem_set,
            measured_indices=spec.measured_indices,
            unmeasured_indices=spec.unmeasured_indices,
        )
        w_m: np.ndarray
        if r_m == 1:
            w_m = np.ones(1, dtype=np.float64)
        elif len(rule_groups) == r_m:
            w_m_raw = np.array([float(np.sum(w_hat[grp])) for grp in rule_groups], dtype=np.float64)
            s_m = float(np.sum(w_m_raw))
            w_m = w_m_raw / s_m if s_m > 1e-12 else np.full(r_m, 1.0 / float(r_m), dtype=np.float64)
        else:
            w_m = np.full(r_m, 1.0 / float(r_m), dtype=np.float64)

        C_full_hat = sum(
            (float(w_hat[r]) * plant_C_vo[r] for r in range(n_plant_rules)),
            np.zeros((n_outputs, n_states)),
        )
        C_meas_hat = sum(
            (float(w_m[i]) * c_obs_list[i] for i in range(r_m)), np.zeros((n_outputs, n_states))
        )
        return (C_full_hat - C_meas_hat) @ tilde_x

    return {
        "plant_rhs_fn": _plant_rhs_vo,
        "plant_output_fn": _plant_output_vo,
        "measured_premise_fn": _measured_premise_vo,
        "reconstruct_tilde_x_fn": _reconstruct_tilde_x_vo,
        "observer_nonlinearity_fn": _obs_nonlinearity_vo,
        "observer_output_nonlinearity_fn": _obs_output_nonlinearity_vo,
    }


def _count_positional_args(fn: Callable[..., Any]) -> int:
    sig = inspect.signature(fn)
    count = 0
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_POSITIONAL:
            return 2
        if param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            count += 1
    return count


def _normalize_weights(raw_weights: Any, n_vertices: int) -> np.ndarray:
    arr = _coerce_finite_vector(raw_weights, name="premise_weights", expected_len=n_vertices)
    if np.any(arr < -1e-12):
        raise ValidationError(
            message=f"Pesos de premissa devem ser não negativos, recebido min={float(np.min(arr)):.3e}.",
            parameters={"min_weight": float(np.min(arr))},
        )
    arr = np.maximum(arr, 0.0)
    total = float(np.sum(arr))
    if total <= 0.0:
        raise ValidationError("Soma dos pesos de premissa deve ser estritamente positiva.")
    return arr / total


def simulate_ts_unmeasured_observer(
    spec: TSUnmeasuredObserverSpec,
    observer_gains_L: Sequence[Any],
    *,
    x0: Sequence[float] | np.ndarray,
    x_hat0: Sequence[float] | np.ndarray,
    t_span: tuple[float, float],
    dt: float,
    u_fn: Callable[..., Any] | None = None,
    nonlinearity_fn: Callable[..., Any] | None = None,
    premise_fn: Callable[..., Any] | None = None,
    output_nonlinearity_fn: Callable[..., Any] | None = None,
    B_vertices: Sequence[Any] | None = None,
    ts_model: TSStateSpace | Mapping[str, Any] | None = None,
    convergence_tol: float = 1e-3,
) -> dict[str, Any]:
    """Simula planta não linear/TS + observador TS com premissa não mensurada via RK4."""
    if not isinstance(spec, TSUnmeasuredObserverSpec):
        raise ValidationError("spec deve ser uma instância de TSUnmeasuredObserverSpec.")

    n = spec.n_states
    p = spec.n_outputs
    r = len(spec.A_vertices)

    if (
        not isinstance(observer_gains_L, Sequence)
        or isinstance(observer_gains_L, (str, bytes))
        or len(observer_gains_L) not in (1, r)
    ):
        raise ValidationError(
            message=f"observer_gains_L deve conter 1 ou {r} matrizes de ganho ({n} x {p}).",
            parameters={
                "expected_count": r,
                "actual_count": len(observer_gains_L)
                if isinstance(observer_gains_L, Sequence)
                else None,
            },
        )

    L_list = tuple(
        _coerce_finite_matrix(mat, name=f"observer_gains_L[{idx}]", expected_shape=(n, p))
        for idx, mat in enumerate(observer_gains_L)
    )
    if len(L_list) == 1 and r > 1:
        L_list = tuple(L_list[0] for _ in range(r))

    c_list = spec.C_vertices
    if len(c_list) == 1 and r > 1:
        c_list = tuple(c_list[0] for _ in range(r))

    effective_b_in = B_vertices if B_vertices is not None else spec.B_vertices
    b_list: tuple[np.ndarray, ...] | None = None
    if effective_b_in is not None:
        if (
            not isinstance(effective_b_in, Sequence)
            or isinstance(effective_b_in, (str, bytes))
            or len(effective_b_in) not in (1, r)
        ):
            raise ValidationError(f"B_vertices deve conter 1 ou {r} matrizes.")
        b_first = _coerce_finite_matrix(effective_b_in[0], name="B_vertices[0]")
        if b_first.shape[0] != n:
            raise ValidationError(
                f"B_vertices[0] deve ter {n} linhas, recebido {b_first.shape[0]}."
            )
        m_inputs = b_first.shape[1]
        b_parsed = [b_first] + [
            _coerce_finite_matrix(
                effective_b_in[idx], name=f"B_vertices[{idx}]", expected_shape=(n, m_inputs)
            )
            for idx in range(1, len(effective_b_in))
        ]
        b_list = (
            tuple(b_parsed[0] for _ in range(r))
            if len(b_parsed) == 1 and r > 1
            else tuple(b_parsed)
        )

    x_init = _coerce_finite_vector(x0, name="x0", expected_len=n)
    x_hat_init = _coerce_finite_vector(x_hat0, name="x_hat0", expected_len=n)

    if not isinstance(t_span, (tuple, list)) or len(t_span) != 2:
        raise ValidationError("t_span deve ser uma tupla (t0, tf).")
    t0 = float(t_span[0])
    tf = float(t_span[1])
    dt_val = float(dt)
    if not (np.isfinite(t0) and np.isfinite(tf) and np.isfinite(dt_val)):
        raise ValidationError("t_span e dt devem ser finitos.")
    if tf <= t0:
        raise ValidationError(f"t_span inválido: tf ({tf}) deve ser maior que t0 ({t0}).")
    if dt_val <= 0.0:
        raise ValidationError(f"dt deve ser estritamente positivo, recebido {dt_val}.")

    u_arity = _count_positional_args(u_fn) if u_fn is not None else 0

    def _eval_u(t_cur: float, x_cur: np.ndarray) -> np.ndarray | None:
        if u_fn is None:
            return None
        raw_u = u_fn(t_cur) if u_arity <= 1 else u_fn(t_cur, x_cur)
        u_arr = np.atleast_1d(np.asarray(raw_u, dtype=np.float64)).ravel()
        if not np.all(np.isfinite(u_arr)):
            raise ValidationError("u_fn retornou valores não finitos.")
        return u_arr

    active_ts_model: TSStateSpace | Mapping[str, Any] | None = ts_model
    if (
        active_ts_model is None
        and spec._ts_model is not None
        and nonlinearity_fn is None
        and premise_fn is None
        and output_nonlinearity_fn is None
    ):
        active_ts_model = spec._ts_model

    use_ts_callbacks = (
        active_ts_model is not None
        and nonlinearity_fn is None
        and premise_fn is None
        and output_nonlinearity_fn is None
    )

    if use_ts_model_mode := use_ts_callbacks:
        assert active_ts_model is not None
        cbs = build_ts_observer_simulation_callbacks(active_ts_model, spec)
        plant_rhs_cb = cbs["plant_rhs_fn"]
        plant_out_cb = cbs["plant_output_fn"]
        meas_prem_cb = cbs["measured_premise_fn"]
        tilde_x_cb = cbs["reconstruct_tilde_x_fn"]
        obs_nl_cb = cbs["observer_nonlinearity_fn"]
        obs_out_nl_cb = cbs["observer_output_nonlinearity_fn"]

        def _eval_y_and_yhat_model(
            x_cur: np.ndarray,
            xh_cur: np.ndarray,
            u_val: np.ndarray | None,
        ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
            y_p = plant_out_cb(x_cur, u_val)
            w_m = _normalize_weights(meas_prem_cb(y_p, xh_cur, u_val), r)
            tilde_x = tilde_x_cb(y_p, xh_cur)
            c_zero: np.ndarray = np.zeros((p, n), dtype=np.float64)
            C_obs: np.ndarray = sum((w_m[i] * c_list[i] for i in range(r)), c_zero)
            psi_obs = obs_out_nl_cb(tilde_x, u_val)
            y_o = C_obs @ xh_cur + psi_obs
            return y_p, y_o, w_m, tilde_x

        def _rhs(t_cur: float, aug_state: np.ndarray) -> np.ndarray:
            x_cur = aug_state[:n]
            xh_cur = aug_state[n:]
            u_val = _eval_u(t_cur, x_cur)

            dx = plant_rhs_cb(x_cur, u_val)
            y_plant, y_obs, w_obs, tilde_x = _eval_y_and_yhat_model(x_cur, xh_cur, u_val)

            a_zero: np.ndarray = np.zeros((n, n), dtype=np.float64)
            l_zero: np.ndarray = np.zeros((n, p), dtype=np.float64)
            A_obs: np.ndarray = sum((w_obs[i] * spec.A_vertices[i] for i in range(r)), a_zero)
            L_obs: np.ndarray = sum((w_obs[i] * L_list[i] for i in range(r)), l_zero)
            bu_obs: np.ndarray = np.zeros(n, dtype=np.float64)
            if b_list is not None and u_val is not None:
                b_zero: np.ndarray = np.zeros_like(b_list[0])
                B_obs: np.ndarray = sum((w_obs[i] * b_list[i] for i in range(r)), b_zero)
                bu_obs = B_obs @ u_val

            phi_obs = obs_nl_cb(tilde_x, u_val)
            dx_hat = A_obs @ xh_cur + bu_obs + phi_obs + L_obs @ (y_plant - y_obs)
            return np.concatenate((dx, dx_hat))

    else:
        nl_arity = _count_positional_args(nonlinearity_fn) if nonlinearity_fn is not None else 0
        out_nl_arity = (
            _count_positional_args(output_nonlinearity_fn)
            if output_nonlinearity_fn is not None
            else 0
        )
        prem_arity = _count_positional_args(premise_fn) if premise_fn is not None else 0

        def _eval_nonlinearity(
            fn: Callable[..., Any] | None,
            arity: int,
            state: np.ndarray,
            u_val: np.ndarray | None,
            out_len: int,
        ) -> np.ndarray:
            if fn is None:
                return np.zeros(out_len, dtype=np.float64)
            raw = fn(state) if arity <= 1 else fn(state, u_val)
            return _coerce_finite_vector(raw, name="nonlinearity", expected_len=out_len)

        def _eval_weights(state: np.ndarray, u_val: np.ndarray | None) -> np.ndarray:
            if premise_fn is None:
                return np.full(r, 1.0 / r, dtype=np.float64)
            raw = premise_fn(state) if prem_arity <= 1 else premise_fn(state, u_val)
            return _normalize_weights(raw, r)

        def _eval_y_and_yhat_legacy(
            x_cur: np.ndarray,
            xh_cur: np.ndarray,
            u_val: np.ndarray | None,
        ) -> tuple[np.ndarray, np.ndarray]:
            w_p = _eval_weights(x_cur, u_val)
            w_o = _eval_weights(xh_cur, u_val)
            cp_zero: np.ndarray = np.zeros((p, n), dtype=np.float64)
            co_zero: np.ndarray = np.zeros((p, n), dtype=np.float64)
            C_p: np.ndarray = sum((w_p[i] * c_list[i] for i in range(r)), cp_zero)
            C_o: np.ndarray = sum((w_o[i] * c_list[i] for i in range(r)), co_zero)
            psi_x = _eval_nonlinearity(output_nonlinearity_fn, out_nl_arity, x_cur, u_val, p)
            psi_xh = _eval_nonlinearity(output_nonlinearity_fn, out_nl_arity, xh_cur, u_val, p)
            return C_p @ x_cur + psi_x, C_o @ xh_cur + psi_xh

        def _rhs(t_cur: float, aug_state: np.ndarray) -> np.ndarray:
            x_cur = aug_state[:n]
            xh_cur = aug_state[n:]

            u_val = _eval_u(t_cur, x_cur)
            w_plant = _eval_weights(x_cur, u_val)
            w_obs = _eval_weights(xh_cur, u_val)

            A_plant = sum(w_plant[i] * spec.A_vertices[i] for i in range(r))
            C_plant = sum(w_plant[i] * c_list[i] for i in range(r))

            A_obs = sum(w_obs[i] * spec.A_vertices[i] for i in range(r))
            C_obs = sum(w_obs[i] * c_list[i] for i in range(r))
            L_obs = sum(w_obs[i] * L_list[i] for i in range(r))

            phi_x = _eval_nonlinearity(nonlinearity_fn, nl_arity, x_cur, u_val, n)
            phi_xh = _eval_nonlinearity(nonlinearity_fn, nl_arity, xh_cur, u_val, n)

            psi_x = _eval_nonlinearity(output_nonlinearity_fn, out_nl_arity, x_cur, u_val, p)
            psi_xh = _eval_nonlinearity(output_nonlinearity_fn, out_nl_arity, xh_cur, u_val, p)

            bu_plant: np.ndarray = np.zeros(n, dtype=np.float64)
            bu_obs: np.ndarray = np.zeros(n, dtype=np.float64)
            if b_list is not None and u_val is not None:
                B_plant = sum(w_plant[i] * b_list[i] for i in range(r))
                B_obs = sum(w_obs[i] * b_list[i] for i in range(r))
                bu_plant = B_plant @ u_val
                bu_obs = B_obs @ u_val

            y_plant = C_plant @ x_cur + psi_x
            y_obs = C_obs @ xh_cur + psi_xh
            innovation = y_plant - y_obs

            dx = A_plant @ x_cur + bu_plant + phi_x
            dx_hat = A_obs @ xh_cur + bu_obs + phi_xh + L_obs @ innovation
            return np.concatenate((dx, dx_hat))

    n_steps = max(1, int(np.ceil((tf - t0) / dt_val)))
    t_list: list[float] = [t0]
    x_hist: list[np.ndarray] = [x_init.copy()]
    xh_hist: list[np.ndarray] = [x_hat_init.copy()]

    aug = np.concatenate((x_init, x_hat_init))
    t_cur = t0
    for step in range(n_steps):
        h = dt_val if step < n_steps - 1 else (tf - t_cur)
        if h <= 0.0:
            break
        k1 = _rhs(t_cur, aug)
        k2 = _rhs(t_cur + 0.5 * h, aug + 0.5 * h * k1)
        k3 = _rhs(t_cur + 0.5 * h, aug + 0.5 * h * k2)
        k4 = _rhs(t_cur + h, aug + h * k3)
        aug = aug + (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
        if not np.all(np.isfinite(aug)):
            raise NumericalInconclusiveError(
                message="Simulação do observador TS divergiu para valores não finitos.",
                parameters={"step": step, "t": t_cur + h},
            )
        t_cur = t0 + (step + 1) * dt_val if step < n_steps - 1 else tf
        t_list.append(t_cur)
        x_hist.append(aug[:n].copy())
        xh_hist.append(aug[n:].copy())

    t_arr = np.asarray(t_list, dtype=np.float64)
    x_arr = np.vstack(x_hist)
    xh_arr = np.vstack(xh_hist)
    err_arr = x_arr - xh_arr
    max_final_error = float(np.linalg.norm(err_arr[-1]))
    converged = bool(max_final_error < convergence_tol)

    y_hist: list[np.ndarray] = []
    yhat_hist: list[np.ndarray] = []
    for k_idx in range(t_arr.size):
        tk = float(t_arr[k_idx])
        xk = x_arr[k_idx]
        xhk = xh_arr[k_idx]
        uk = _eval_u(tk, xk)
        if use_ts_model_mode:
            yk, yhk, _, _ = _eval_y_and_yhat_model(xk, xhk, uk)
        else:
            yk, yhk = _eval_y_and_yhat_legacy(xk, xhk, uk)
        y_hist.append(yk)
        yhat_hist.append(yhk)

    return {
        "t": t_arr,
        "x": x_arr,
        "x_hat": xh_arr,
        "y": np.vstack(y_hist),
        "y_hat": np.vstack(yhat_hist),
        "error": err_arr,
        "max_final_error": max_final_error,
        "converged": converged,
    }
