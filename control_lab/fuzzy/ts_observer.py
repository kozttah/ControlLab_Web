"""Observadores Takagi-Sugeno com premissas não mensuradas aplicados diretamente às não linearidades do sistema (F5).

Suporta três modos explícitos de obtenção da especificação do observador TS sobre a base medida (A_bar_i, C_bar_i):
1. `dmvt_nonlinearity`: Aplicação automática (ou manual via limitantes jacobianos) do Teorema do Valor Médio
   Diferencial (DMVT — Zemouche & Boutayeb, 2013; Nguyen, Campos, Guerra et al., 2021) sobre as parcelas não
   medidas phi(z_m, x, u) e psi(z_m, x, u) nas colunas não medidas x_U, gerando vértices setoriais (dA_k, dC_k).
2. `gradient_factorization`: Fatoração algébrica incremental exata do gradiente
   [phi; psi](x) - [phi; psi](x_tilde) = G(x, x_tilde) (x - x_tilde) com extração de acoplamento direcional via SVD
   (Quintana, Estrada-Manzo & Bernal, Fuzzy Sets and Systems 2020, 10.1016/j.fss.2020.04.012; hal-03425007;
   hal-04307213; 10.1007/s40313-025-01189-y), eliminando o conservadorismo do desacoplamento linha a linha.
3. `user_defined`: Vértices (dA_k, dC_k) informados manualmente pelo usuário sobre a base medida extraída
   automaticamente (A_bar_i, C_bar_i).

Este módulo preserva a API pública e orquestra a especificação; a preparação da
base medida, a construção dos vértices, a validação compartilhada e a execução
em simulação ficam em módulos privados independentes.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np

from control_lab.core.models import TSStateSpace
from control_lab.diagnostics import HypothesisViolatedError, UnsupportedModelError, ValidationError

from ._ts_observer_basis import (
    _allowed_measured_symbols,
    _build_symbolic_vector_product,
    _exact_sensor_coordinates,
    _extract_premise_lists,
    _group_vertex_only_rules,
    _infer_sensor_isolated_states,
    _matrix_to_expr_grid,
    _measured_symbolic_plan,
    _normalize_bounds_dict,
    _parse_expr_grid,
)
from ._ts_observer_simulation import (
    _eval_full_ts_weights_from_state as _eval_full_ts_weights_from_state,
    build_ts_observer_simulation_callbacks,
    simulate_ts_unmeasured_observer,
)
from ._ts_observer_validation import (
    TSUnmeasuredObserverSpec,
    _coerce_finite_matrix,
    _coerce_ts_state_space,
    _readonly_float64,
    _resolve_measured_indices,
    _validate_A_and_C_vertices,
    _validate_user_defined_deltas,
)
from ._ts_observer_vertices import (
    _compute_symbolic_gradient_factorization_vertices,
    _generate_sector_vertices,
    _safe_derivative_extrema,
    _svd_coupled_vertices_from_samples,
)
from .symbolic_qlpv import (
    ParsedExpression,
    differentiate_expression,
    evaluate_scalar,
    parse_expression,
    split_additive_by_variables,
    substitute_variables,
)

_DMVT_REFERENCES: tuple[str, ...] = (
    "Zemouche & Boutayeb (2013) DMVT observer design",
    "Nguyen, Campos, Guerra et al. (2021) TS observer design",
    "10.1016/j.fss.2020.04.012",
)


_GRADIENT_FACTORIZATION_REFERENCES: tuple[str, ...] = (
    "10.1016/j.fss.2020.04.012",
    "hal-03425007",
    "hal-04307213",
    "10.1007/s40313-025-01189-y",
)


_USER_DEFINED_REFERENCES: tuple[str, ...] = (
    "10.1016/j.fss.2020.04.012",
    "Zemouche & Boutayeb (2013) DMVT observer design",
)


SUPPORTED_TS_OBSERVER_METHODS: frozenset[str] = frozenset(
    {
        "dmvt_nonlinearity",
        "gradient_factorization",
        "user_defined",
    }
)


def build_dmvt_nonlinearity_spec(
    A_vertices: Sequence[Any],
    C_vertices: Sequence[Any],
    *,
    jacobian_min: Any,
    jacobian_max: Any,
    output_jacobian_min: Any = None,
    output_jacobian_max: Any = None,
    measured_indices: Sequence[int] | None = None,
    max_sector_vertices: int = 1024,
) -> TSUnmeasuredObserverSpec:
    """Constrói especificação DMVT aplicada diretamente às não linearidades do sistema."""
    a_verts, c_verts, n_states, n_outputs = _validate_A_and_C_vertices(A_vertices, C_vertices)

    j_min = _coerce_finite_matrix(
        jacobian_min, name="jacobian_min", expected_shape=(n_states, n_states)
    )
    j_max = _coerce_finite_matrix(
        jacobian_max, name="jacobian_max", expected_shape=(n_states, n_states)
    )
    delta_a_verts = _generate_sector_vertices(
        j_min,
        j_max,
        name_prefix="jacobian",
        max_sector_vertices=max_sector_vertices,
    )

    if (output_jacobian_min is None) != (output_jacobian_max is None):
        raise ValidationError(
            "output_jacobian_min e output_jacobian_max devem ser fornecidos em conjunto ou ambos omitidos."
        )
    if output_jacobian_min is not None and output_jacobian_max is not None:
        cj_min = _coerce_finite_matrix(
            output_jacobian_min,
            name="output_jacobian_min",
            expected_shape=(n_outputs, n_states),
        )
        cj_max = _coerce_finite_matrix(
            output_jacobian_max,
            name="output_jacobian_max",
            expected_shape=(n_outputs, n_states),
        )
        delta_c_verts = _generate_sector_vertices(
            cj_min,
            cj_max,
            name_prefix="output_jacobian",
            max_sector_vertices=max_sector_vertices,
        )
    else:
        delta_c_verts = (_readonly_float64(np.zeros((n_outputs, n_states), dtype=np.float64)),)

    measured, unmeasured = _resolve_measured_indices(c_verts, n_states, measured_indices)
    return TSUnmeasuredObserverSpec(
        method="dmvt_nonlinearity",
        A_vertices=a_verts,
        C_vertices=c_verts,
        delta_A_vertices=delta_a_verts,
        delta_C_vertices=delta_c_verts,
        n_states=n_states,
        n_outputs=n_outputs,
        measured_indices=measured,
        unmeasured_indices=unmeasured,
        references=_DMVT_REFERENCES,
    )


def build_gradient_factorization_spec(
    A_vertices: Sequence[Any],
    C_vertices: Sequence[Any],
    *,
    delta_A_vertices: Sequence[Any],
    delta_C_vertices: Sequence[Any] | None = None,
    measured_indices: Sequence[int] | None = None,
) -> TSUnmeasuredObserverSpec:
    """Constrói especificação via fatoração algébrica exata de gradiente f(x)-f(x_hat) = A(x,x_hat)e_x."""
    a_verts, c_verts, n_states, n_outputs = _validate_A_and_C_vertices(A_vertices, C_vertices)

    if (
        not isinstance(delta_A_vertices, Sequence)
        or isinstance(delta_A_vertices, (str, bytes))
        or len(delta_A_vertices) == 0
    ):
        raise ValidationError(
            "delta_A_vertices deve ser uma sequência não vazia de matrizes n x n."
        )

    da_list = tuple(
        _coerce_finite_matrix(
            mat, name=f"delta_A_vertices[{idx}]", expected_shape=(n_states, n_states)
        )
        for idx, mat in enumerate(delta_A_vertices)
    )

    if delta_C_vertices is None:
        dc_list: tuple[np.ndarray, ...] = (
            _readonly_float64(np.zeros((n_outputs, n_states), dtype=np.float64)),
        )
    else:
        if (
            not isinstance(delta_C_vertices, Sequence)
            or isinstance(delta_C_vertices, (str, bytes))
            or len(delta_C_vertices) == 0
        ):
            raise ValidationError(
                "delta_C_vertices deve ser uma sequência não vazia de matrizes p x n ou None."
            )
        dc_list = tuple(
            _coerce_finite_matrix(
                mat, name=f"delta_C_vertices[{idx}]", expected_shape=(n_outputs, n_states)
            )
            for idx, mat in enumerate(delta_C_vertices)
        )

    measured, unmeasured = _resolve_measured_indices(c_verts, n_states, measured_indices)
    return TSUnmeasuredObserverSpec(
        method="gradient_factorization",
        A_vertices=a_verts,
        C_vertices=c_verts,
        delta_A_vertices=da_list,
        delta_C_vertices=dc_list,
        n_states=n_states,
        n_outputs=n_outputs,
        measured_indices=measured,
        unmeasured_indices=unmeasured,
        references=_GRADIENT_FACTORIZATION_REFERENCES,
    )


def derive_ts_unmeasured_observer_spec(
    ts_model: TSStateSpace | Mapping[str, Any],
    *,
    method: str = "dmvt_nonlinearity",
    delta_A_vertices: Sequence[Any] | None = None,
    delta_C_vertices: Sequence[Any] | None = None,
    measured_indices: Sequence[int] | None = None,
    max_sector_vertices: int = 1024,
    n_sample_points: int = 512,
) -> TSUnmeasuredObserverSpec:
    """Decompõe automaticamente `TSStateSpace` em base medida `(A_bar_i, C_bar_i)` + perturbações `(dA_k, dC_k)`."""
    ts_obj = _coerce_ts_state_space(ts_model)

    if ts_obj.kind == "polytopic_uncertain":
        raise HypothesisViolatedError(
            message=(
                "TSStateSpace(kind='polytopic_uncertain') possui pesos politópicos desconhecidos em tempo real "
                "e não suporta síntese de observador TS com agendamento parcial."
            ),
            parameters={"ts_kind": ts_obj.kind},
        )
    if ts_obj.dt is not None:
        raise UnsupportedModelError(
            message="derive_ts_unmeasured_observer_spec suporta apenas modelos contínuos no tempo (dt=None).",
            parameters={"dt": ts_obj.dt},
        )

    if not isinstance(method, str) or method.strip().lower() not in SUPPORTED_TS_OBSERVER_METHODS:
        raise ValidationError(
            message=f"Método de observador TS inválido: {method!r}. Suportados: {sorted(SUPPORTED_TS_OBSERVER_METHODS)}.",
            parameters={"method": method, "supported": sorted(SUPPORTED_TS_OBSERVER_METHODS)},
        )
    method_norm = method.strip().lower()

    if (
        isinstance(max_sector_vertices, bool)
        or not isinstance(max_sector_vertices, (int, np.integer))
        or max_sector_vertices < 1
    ):
        raise ValidationError(
            f"max_sector_vertices deve ser inteiro >= 1, recebido {max_sector_vertices!r}."
        )
    if (
        isinstance(n_sample_points, bool)
        or not isinstance(n_sample_points, (int, np.integer))
        or n_sample_points < 8
    ):
        raise ValidationError(
            f"n_sample_points deve ser inteiro >= 8, recebido {n_sample_points!r}."
        )

    max_verts_int = int(max_sector_vertices)
    n_samples_int = int(n_sample_points)

    n_states = ts_obj.n_states
    n_inputs = ts_obj.n_inputs
    n_outputs = ts_obj.n_outputs
    plant_A = tuple(v["A"] for v in ts_obj.vertices)
    plant_B = tuple(v["B"] for v in ts_obj.vertices)
    plant_C = tuple(v["C"] for v in ts_obj.vertices)

    prem_vars, meas_prem_list, unmeas_prem_list = _extract_premise_lists(ts_obj)
    meas_prem_set = set(meas_prem_list)
    unmeas_prem_set = set(unmeas_prem_list)

    ts_deriv = (
        ts_obj.provenance.get("ts_derivation") if isinstance(ts_obj.provenance, Mapping) else None
    )
    has_symbolic = (
        isinstance(ts_deriv, Mapping)
        and "A_expr" in ts_deriv
        and isinstance(ts_deriv.get("state_bounds"), Mapping)
        and len(ts_deriv["state_bounds"]) > 0
    )

    refs = (
        _DMVT_REFERENCES
        if method_norm == "dmvt_nonlinearity"
        else (
            _GRADIENT_FACTORIZATION_REFERENCES
            if method_norm == "gradient_factorization"
            else _USER_DEFINED_REFERENCES
        )
    )

    coverage = "user_supplied" if method_norm == "user_defined" else "numerical_experimental"
    active_measured_axes: list[str] | None = None
    if any(np.any(v["D"] != 0.0) for v in ts_obj.vertices):
        raise UnsupportedModelError(
            "O observador TS com premissas não medidas exige D=0 neste perfil."
        )

    if has_symbolic:
        assert isinstance(ts_deriv, Mapping)
        state_bounds = _normalize_bounds_dict(ts_deriv.get("state_bounds"))
        external_bounds = _normalize_bounds_dict(ts_deriv.get("external_bounds"))
        if len(ts_obj.state_names) == n_states and all(
            nm in state_bounds for nm in ts_obj.state_names
        ):
            state_var_names = list(ts_obj.state_names)
        elif len(state_bounds) == n_states:
            state_var_names = list(state_bounds.keys())
        else:
            raise ValidationError(
                message="state_bounds em provenance.ts_derivation incompatível com n_states.",
                parameters={"n_states": n_states, "state_bounds_keys": list(state_bounds.keys())},
            )

        all_domain_bounds = {**state_bounds, **external_bounds}

        A_parsed = _parse_expr_grid(
            ts_deriv["A_expr"], expected_shape=(n_states, n_states), name="A_expr"
        )
        B_parsed = (
            _parse_expr_grid(ts_deriv["B_expr"], expected_shape=(n_states, n_inputs), name="B_expr")
            if "B_expr" in ts_deriv and ts_deriv["B_expr"] is not None
            else _matrix_to_expr_grid(plant_B[0])
        )
        C_parsed = (
            _parse_expr_grid(
                ts_deriv["C_expr"], expected_shape=(n_outputs, n_states), name="C_expr"
            )
            if "C_expr" in ts_deriv and ts_deriv["C_expr"] is not None
            else _matrix_to_expr_grid(plant_C[0])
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

        # Identifica estados explicitamente marcados como não medidos pelo usuário
        explicitly_unmeas_states: set[int] = set()
        raw_meas_states = ts_deriv.get("measured_states")
        for j_st, s_nm in enumerate(state_var_names):
            if s_nm in unmeas_prem_set:
                explicitly_unmeas_states.add(j_st)
            if isinstance(raw_meas_states, Mapping) and raw_meas_states.get(s_nm) is False:
                explicitly_unmeas_states.add(j_st)
        for sp in sector_prems_clean:
            if not sp["measured"]:
                sp_state_vars = [v for v in sp["parsed"].active_variables if v in state_bounds]
                if len(sp_state_vars) == 1 and sp_state_vars[0] in state_var_names:
                    explicitly_unmeas_states.add(state_var_names.index(sp_state_vars[0]))

        sensors = _exact_sensor_coordinates(C_parsed, explicitly_unmeas_states)
        if measured_indices is not None:
            measured_tup, unmeasured_tup = _resolve_measured_indices(
                (plant_C[0],), n_states, measured_indices
            )
            if any(j not in sensors for j in measured_tup):
                raise HypothesisViolatedError(
                    "O observador exige uma saída constante isolada para cada estado medido."
                )
        else:
            measured_tup = tuple(sorted(sensors))
            unmeasured_tup = tuple(j for j in range(n_states) if j not in sensors)

        allowed_frozen = _allowed_measured_symbols(
            state_var_names, measured_tup, sector_prems_clean, external_bounds
        )

        def _split_grid(
            grid: list[list[ParsedExpression]],
        ) -> tuple[list[list[ParsedExpression]], list[list[ParsedExpression]]]:
            g_m: list[list[ParsedExpression]] = []
            g_u: list[list[ParsedExpression]] = []
            for row in grid:
                rm: list[ParsedExpression] = []
                ru: list[ParsedExpression] = []
                for cell in row:
                    cm, cu = split_additive_by_variables(cell, allowed_frozen)
                    rm.append(cm)
                    ru.append(cu)
                g_m.append(rm)
                g_u.append(ru)
            return g_m, g_u

        A_meas_ast, A_unmeas_ast = _split_grid(A_parsed)
        B_meas_ast, B_unmeas_ast = _split_grid(B_parsed)
        C_meas_ast, C_unmeas_ast = _split_grid(C_parsed)

        if method_norm != "user_defined" and any(
            cell.active_variables or evaluate_scalar(cell, {}) != 0.0
            for row in B_unmeas_ast
            for cell in row
        ):
            raise UnsupportedModelError(
                message="A matriz B depende de premissas não medidas. A decomposição automática não limita a derivada de B(x)u.",
                next_step="Informe vértices manuais que incluam a variação de B(x)u no domínio de entrada.",
            )

        a_bar_tuple, b_bar_tuple, c_bar_tuple, axes = _measured_symbolic_plan(
            (A_meas_ast, B_meas_ast, C_meas_ast),
            sector_prems_clean,
            prem_expr_map,
            all_domain_bounds,
            max_verts_int,
        )
        active_measured_axes = [expr.to_string() for expr, _, _ in axes]

        # Substitui identificadores de premissas pelas expressões de estado em A_unmeas / C_unmeas
        A_unmeas_state = (
            [[substitute_variables(cell, prem_expr_map) for cell in row] for row in A_unmeas_ast]
            if prem_expr_map
            else A_unmeas_ast
        )
        C_unmeas_state = (
            [[substitute_variables(cell, prem_expr_map) for cell in row] for row in C_unmeas_ast]
            if prem_expr_map
            else C_unmeas_ast
        )
        phi_expr = _build_symbolic_vector_product(A_unmeas_state, state_var_names)
        psi_expr = _build_symbolic_vector_product(C_unmeas_state, state_var_names)

        diff_cols = unmeasured_tup if len(unmeasured_tup) > 0 else tuple(range(n_states))
        zero_cols = measured_tup if len(unmeasured_tup) > 0 else ()

        if method_norm == "user_defined":
            da_tuple, dc_tuple = _validate_user_defined_deltas(
                delta_A_vertices,
                delta_C_vertices,
                n_states=n_states,
                n_outputs=n_outputs,
            )
        else:
            dphi_table: dict[tuple[int, int], ParsedExpression] = {}
            dpsi_table: dict[tuple[int, int], ParsedExpression] = {}
            for b_col in diff_cols:
                b_nm = state_var_names[b_col]
                for a_row in range(n_states):
                    dphi_table[(a_row, b_col)] = differentiate_expression(phi_expr[a_row], b_nm)
                for g_row in range(n_outputs):
                    dpsi_table[(g_row, b_col)] = differentiate_expression(psi_expr[g_row], b_nm)

            if method_norm == "dmvt_nonlinearity":
                j_a_min = np.zeros((n_states, n_states), dtype=np.float64)
                j_a_max = np.zeros((n_states, n_states), dtype=np.float64)
                j_c_min = np.zeros((n_outputs, n_states), dtype=np.float64)
                j_c_max = np.zeros((n_outputs, n_states), dtype=np.float64)

                bounded_analytically = True
                for b_col in diff_cols:
                    b_nm = state_var_names[b_col]
                    for a_row in range(n_states):
                        lo_v, hi_v, analytic = _safe_derivative_extrema(
                            phi_expr[a_row],
                            dphi_table[(a_row, b_col)],
                            b_nm,
                            all_domain_bounds,
                            n_sample_points=n_samples_int,
                        )
                        j_a_min[a_row, b_col], j_a_max[a_row, b_col] = lo_v, hi_v
                        bounded_analytically &= analytic
                    for g_row in range(n_outputs):
                        lo_v, hi_v, analytic = _safe_derivative_extrema(
                            psi_expr[g_row],
                            dpsi_table[(g_row, b_col)],
                            b_nm,
                            all_domain_bounds,
                            n_sample_points=n_samples_int,
                        )
                        j_c_min[g_row, b_col], j_c_max[g_row, b_col] = lo_v, hi_v
                        bounded_analytically &= analytic
                if bounded_analytically:
                    coverage = "analytic_interval"

                j_min_stacked = np.vstack([j_a_min, j_c_min])
                j_max_stacked = np.vstack([j_a_max, j_c_max])
                stacked_verts = _generate_sector_vertices(
                    j_min_stacked,
                    j_max_stacked,
                    name_prefix="jacobian",
                    max_sector_vertices=max_verts_int,
                )
                da_tuple = tuple(_readonly_float64(m[:n_states, :]) for m in stacked_verts)
                dc_tuple = tuple(_readonly_float64(m[n_states:, :]) for m in stacked_verts)
            else:
                da_tuple, dc_tuple = _compute_symbolic_gradient_factorization_vertices(
                    phi_expr=phi_expr,
                    psi_expr=psi_expr,
                    dphi_table=dphi_table,
                    dpsi_table=dpsi_table,
                    state_var_names=state_var_names,
                    state_bounds=state_bounds,
                    external_bounds=external_bounds,
                    diff_cols=diff_cols,
                    zero_cols=zero_cols,
                    max_sector_vertices=max_verts_int,
                    n_sample_points=n_samples_int,
                )

        decomp_source = "symbolic_qlpv"

    else:
        # Caso 2: TSStateSpace puramente por vértices (sem A_expr simbólica em provenance)
        a_bar_tuple, b_bar_tuple, c_bar_tuple, res_da, res_dc, groups = _group_vertex_only_rules(
            ts_obj, prem_vars, meas_prem_set
        )

        if method_norm != "user_defined" and any(
            not np.array_equal(plant_B[grp[0]], plant_B[r]) for grp in groups for r in grp
        ):
            raise UnsupportedModelError(
                "A matriz B varia com regras não medidas; não foi limitada a contribuição de B(x)u."
            )

        explicitly_unmeas_vo: set[int] = set()
        for j_st, s_nm in enumerate(ts_obj.state_names):
            if s_nm in unmeas_prem_set:
                explicitly_unmeas_vo.add(j_st)

        out_has_nl_vo = [
            any(not np.allclose(dc[g, :], 0.0, atol=1e-12, rtol=0.0) for dc in res_dc)
            for g in range(n_outputs)
        ]

        if measured_indices is not None:
            measured_tup, unmeasured_tup = _resolve_measured_indices(
                c_bar_tuple, n_states, measured_indices
            )
        else:
            measured_tup, unmeasured_tup, _ = _infer_sensor_isolated_states(
                c_bar_tuple, out_has_nl_vo, explicitly_unmeas_vo
            )

        if method_norm == "user_defined":
            da_tuple, dc_tuple = _validate_user_defined_deltas(
                delta_A_vertices,
                delta_C_vertices,
                n_states=n_states,
                n_outputs=n_outputs,
            )
        elif method_norm == "dmvt_nonlinearity":
            S_res = np.array(
                [np.vstack([da, dc]) for da, dc in zip(res_da, res_dc)], dtype=np.float64
            )
            j_min_vo = np.min(S_res, axis=0)
            j_max_vo = np.max(S_res, axis=0)
            near_eq = np.abs(j_max_vo - j_min_vo) <= 1e-14
            if np.any(near_eq):
                mid_vo = 0.5 * (j_min_vo + j_max_vo)
                mid_vo[np.abs(mid_vo) <= 1e-15] = 0.0
                j_min_vo = np.where(near_eq, mid_vo, j_min_vo)
                j_max_vo = np.where(near_eq, mid_vo, j_max_vo)
            stacked_vo = _generate_sector_vertices(
                j_min_vo,
                j_max_vo,
                name_prefix="vertex_deviation",
                max_sector_vertices=max_verts_int,
            )
            da_tuple = tuple(_readonly_float64(m[:n_states, :]) for m in stacked_vo)
            dc_tuple = tuple(_readonly_float64(m[n_states:, :]) for m in stacked_vo)
        else:
            S_res = np.array(
                [np.vstack([da, dc]) for da, dc in zip(res_da, res_dc)], dtype=np.float64
            )
            da_tuple, dc_tuple = _svd_coupled_vertices_from_samples(
                S_res,
                n_states=n_states,
                n_outputs=n_outputs,
                zero_cols=(),
                max_sector_vertices=max_verts_int,
                polish_fn=None,
            )

        decomp_source = "vertex_averaging"

    model_ref_meta: dict[str, Any] = {
        "id": ts_obj.id,
        "revision": ts_obj.revision,
        "kind": ts_obj.kind,
        "n_plant_rules": ts_obj.n_vertices,
        "n_measured_rules": len(a_bar_tuple),
        "decomposition_source": decomp_source,
        "decomposition_target": "symbolic_original" if has_symbolic else "vertex_model",
        "perturbation_coverage": coverage,
        "active_measured_axes": active_measured_axes,
    }

    return TSUnmeasuredObserverSpec(
        method=method_norm,
        A_vertices=a_bar_tuple,
        C_vertices=c_bar_tuple,
        delta_A_vertices=da_tuple,
        delta_C_vertices=dc_tuple,
        n_states=n_states,
        n_outputs=n_outputs,
        measured_indices=measured_tup,
        unmeasured_indices=unmeasured_tup,
        references=refs,
        B_vertices=b_bar_tuple,
        plant_A_vertices=plant_A,
        plant_B_vertices=plant_B,
        plant_C_vertices=plant_C,
        measured_premises=tuple(meas_prem_list),
        unmeasured_premises=tuple(unmeas_prem_list),
        ts_model_ref=model_ref_meta,
        _ts_model=ts_obj,
    )


__all__ = [
    "SUPPORTED_TS_OBSERVER_METHODS",
    "TSUnmeasuredObserverSpec",
    "build_dmvt_nonlinearity_spec",
    "build_gradient_factorization_spec",
    "build_ts_observer_simulation_callbacks",
    "derive_ts_unmeasured_observer_spec",
    "simulate_ts_unmeasured_observer",
]
