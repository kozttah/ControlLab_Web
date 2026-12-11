"""Separação de premissas e preparação da base medida, simbólica ou por vértices."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from control_lab.core.models import TSStateSpace
from control_lab.diagnostics import DimensionMismatchError, UnsupportedModelError, ValidationError

from ._ts_observer_validation import _readonly_float64
from .symbolic_qlpv import (
    BinaryOpNode,
    ExprNode,
    NumberNode,
    ParsedExpression,
    UnaryOpNode,
    VarNode,
    _interval_eval,
    build_parsed_expression,
    differentiate_expression,
    evaluate_scalar,
    parse_expression,
    substitute_variables,
)


def _extract_premise_lists(ts_obj: TSStateSpace) -> tuple[list[str], list[str], list[str]]:
    ms = ts_obj.membership_spec
    prem_vars = [str(v) for v in ms.get("premise_variables", [])]
    pa = ts_obj.premise_availability
    if isinstance(pa, Mapping) and ("measured_premises" in pa or "unmeasured_premises" in pa):
        meas = [str(v) for v in pa.get("measured_premises", [])]
        unmeas = [str(v) for v in pa.get("unmeasured_premises", [])]
    elif ts_obj.kind == "ts_measured":
        meas = list(prem_vars)
        unmeas = []
    else:
        meas = []
        unmeas = list(prem_vars)
    return prem_vars, meas, unmeas


def _parse_expr_grid(
    raw_grid: Sequence[Sequence[Any]],
    *,
    expected_shape: tuple[int, int],
    name: str,
) -> list[list[ParsedExpression]]:
    n_r, n_c = expected_shape
    if (
        not isinstance(raw_grid, Sequence)
        or isinstance(raw_grid, (str, bytes))
        or len(raw_grid) != n_r
    ):
        raise DimensionMismatchError(f"Matriz simbólica {name} deve ter {n_r} linhas.")
    rows: list[list[ParsedExpression]] = []
    for i, r in enumerate(raw_grid):
        if not isinstance(r, Sequence) or isinstance(r, (str, bytes)) or len(r) != n_c:
            raise DimensionMismatchError(f"Linha {i} de {name} deve ter {n_c} colunas.")
        rows.append([parse_expression(cell) for cell in r])
    return rows


def _matrix_to_expr_grid(mat: np.ndarray) -> list[list[ParsedExpression]]:
    return [
        [parse_expression(float(mat[i, j])) for j in range(mat.shape[1])]
        for i in range(mat.shape[0])
    ]


def _eval_expr_grid_scalar(
    grid: list[list[ParsedExpression]],
    env: Mapping[str, float],
) -> np.ndarray:
    n_r = len(grid)
    n_c = len(grid[0])
    out: np.ndarray = np.empty((n_r, n_c), dtype=np.float64)
    for i in range(n_r):
        for j in range(n_c):
            out[i, j] = evaluate_scalar(grid[i][j], env)
    return _readonly_float64(out)


def _is_zero_expr(pe: ParsedExpression) -> bool:
    if len(pe.active_variables) > 0:
        return False
    return abs(evaluate_scalar(pe, {})) <= 1e-15


def _infer_sensor_isolated_states(
    c_bar_tuple: tuple[np.ndarray, ...],
    output_has_nonlinearity: Sequence[bool],
    explicitly_unmeasured_state_indices: set[int],
) -> tuple[tuple[int, ...], tuple[int, ...], dict[int, tuple[int, float]]]:
    """Identifica estados isolados em sensores lineares constantes sem não linearidade de saída."""
    c0 = c_bar_tuple[0]
    n_outputs, n_states = c0.shape
    sensor_map: dict[int, tuple[int, float]] = {}

    for gamma in range(n_outputs):
        if output_has_nonlinearity[gamma]:
            continue
        if any(
            not np.allclose(c_mat[gamma, :], c0[gamma, :], atol=1e-12, rtol=0.0)
            for c_mat in c_bar_tuple[1:]
        ):
            continue
        nz_cols = [j for j in range(n_states) if abs(float(c0[gamma, j])) > 1e-12]
        if len(nz_cols) == 1:
            j_col = nz_cols[0]
            if j_col not in explicitly_unmeasured_state_indices and j_col not in sensor_map:
                sensor_map[j_col] = (gamma, float(c0[gamma, j_col]))

    measured = tuple(sorted(sensor_map.keys()))
    unmeasured = tuple(j for j in range(n_states) if j not in sensor_map)
    return measured, unmeasured, sensor_map


def _normalize_bounds_dict(raw: Mapping[str, Any] | None) -> dict[str, tuple[float, float]]:
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, tuple[float, float]] = {}
    for k, v in raw.items():
        if isinstance(v, Sequence) and not isinstance(v, (str, bytes)) and len(v) == 2:
            lo, hi = float(v[0]), float(v[1])
            if math.isfinite(lo) and math.isfinite(hi) and lo <= hi:
                out[str(k)] = (lo, hi)
    return out


def _build_symbolic_vector_product(
    mat_grid: list[list[ParsedExpression]],
    var_names: Sequence[str],
) -> list[ParsedExpression]:
    """Constrói vetor simbólico `mat_grid(x) @ [var_0, ..., var_{c-1}]^T` simplificado."""
    n_r = len(mat_grid)
    n_c = len(mat_grid[0])
    out: list[ParsedExpression] = []
    for i in range(n_r):
        acc: ExprNode = NumberNode(0.0)
        for j in range(n_c):
            cell = mat_grid[i][j]
            if _is_zero_expr(cell):
                continue
            prod = BinaryOpNode("*", cell.ast, VarNode(var_names[j]))
            acc = (
                prod
                if isinstance(acc, NumberNode) and acc.value == 0.0
                else BinaryOpNode("+", acc, prod)
            )
        out.append(build_parsed_expression(acc))
    return out


def _active_symbols(*grids: list[list[ParsedExpression]]) -> set[str]:
    return {v for grid in grids for row in grid for cell in row for v in cell.active_variables}


def _linear_symbolic_atoms(
    pe: ParsedExpression,
) -> tuple[float, dict[str, tuple[ParsedExpression, float]]]:
    """Keep exact affine coefficients of shared subexpressions (keyed by AST text).

    Distinct nonlinear atoms are independent coordinates of a bounding tensor,
    never a regression of the original matrix entries.
    """
    atoms: dict[str, tuple[ParsedExpression, float]] = {}
    constant = 0.0

    def collect(node: ExprNode, gain: float) -> None:
        nonlocal constant
        parsed = build_parsed_expression(node)
        if not parsed.active_variables:
            constant += gain * evaluate_scalar(parsed, {})
        elif isinstance(node, UnaryOpNode):
            collect(node.operand, -gain if node.op == "-" else gain)
        elif isinstance(node, BinaryOpNode) and node.op in ("+", "-"):
            collect(node.left, gain)
            collect(node.right, gain if node.op == "+" else -gain)
        elif isinstance(node, BinaryOpNode) and node.op in ("*", "/"):
            left, right = (build_parsed_expression(n) for n in (node.left, node.right))
            if not right.active_variables:
                scalar = evaluate_scalar(right, {})
                if node.op == "/" and scalar == 0.0:
                    raise ValidationError("Divisão por zero na base medida do observador.")
                collect(node.left, gain * scalar if node.op == "*" else gain / scalar)
            elif node.op == "*" and not left.active_variables:
                collect(node.right, gain * evaluate_scalar(left, {}))
            else:
                add_atom(parsed, gain)
        else:
            add_atom(parsed, gain)

    def add_atom(parsed: ParsedExpression, gain: float) -> None:
        key = parsed.to_string()
        atoms[key] = (parsed, atoms[key][1] + gain if key in atoms else gain)

    collect(pe.ast, 1.0)
    # ParsedExpression contains dict fields and is not hashable.
    return constant, {key: (atom, gain) for key, (atom, gain) in atoms.items() if gain != 0.0}


def _finite_interval(
    pe: ParsedExpression, bounds: Mapping[str, tuple[float, float]]
) -> tuple[float, float] | None:
    if any(v not in bounds for v in pe.active_variables):
        return None
    try:
        result = _interval_eval(pe.ast, bounds)
    except (OverflowError, ZeroDivisionError, ValueError):
        return None
    if result is None or not all(np.isfinite(result)) or result[0] > result[1]:
        return None
    return float(result[0]), float(result[1])


def _extract_measured_vertices_from_direct_exprs(
    A_meas: list[list[ParsedExpression]],
    B_meas: list[list[ParsedExpression]],
    C_meas: list[list[ParsedExpression]],
    all_bounds: Mapping[str, tuple[float, float]],
    max_vertices: int,
) -> tuple[
    tuple[np.ndarray, ...],
    tuple[np.ndarray, ...],
    tuple[np.ndarray, ...],
    list[tuple[ParsedExpression, float, float]],
]:
    """Reconstruct the measured symbolic map with an exact tensor basis.

    Works for symbolic recipes behind non-sector derivations without assuming
    that their imported/interpolated TS representation is exact off-grid.
    Bounds can be conservative; coefficient decomposition is structural.
    """
    grids = (A_meas, B_meas, C_meas)
    bases: list[np.ndarray] = [np.zeros((len(g), len(g[0])), dtype=np.float64) for g in grids]
    coefficients: dict[str, tuple[ParsedExpression, list[np.ndarray]]] = {}
    for gi, grid in enumerate(grids):
        for i, row in enumerate(grid):
            for j, pe in enumerate(row):
                constant, atoms = _linear_symbolic_atoms(pe)
                bases[gi][i, j] = constant
                for key, (atom, gain) in atoms.items():
                    if key not in coefficients:
                        coefficients[key] = (atom, [np.zeros_like(m) for m in bases])
                    coefficients[key][1][gi][i, j] = gain

    axes: list[tuple[ParsedExpression, float, float]] = []
    directions: list[list[np.ndarray]] = []
    for atom, mats in coefficients.values():
        interval = _finite_interval(atom, all_bounds)
        if interval is None:
            raise UnsupportedModelError(
                message=f"Não foi possível limitar a base medida para {atom.to_string()}.",
                next_step="Use uma expressão medida com faixa verificável ou um modelo setorial explícito.",
            )
        lo, hi = interval
        if lo == hi:
            for base, mat in zip(bases, mats):
                base += lo * mat
        else:
            axes.append((atom, lo, hi))
            directions.append(mats)

    n_rules = 1 << len(axes)
    if n_rules > max_vertices:
        raise UnsupportedModelError(
            message=f"A base medida exige {n_rules} vértices (limite de {max_vertices}).",
            next_step="Reduza o número de direções medidas independentes.",
        )
    outputs: list[list[np.ndarray]] = [[], [], []]
    for i in range(n_rules):
        vertex = [b.copy() for b in bases]
        for k, ((_, lo, hi), mats) in enumerate(zip(axes, directions)):
            z = lo if (i >> (len(axes) - 1 - k)) & 1 else hi
            for out, direction in zip(vertex, mats):
                out += z * direction
        for collection, mat in zip(outputs, vertex):
            collection.append(_readonly_float64(mat))
    return tuple(outputs[0]), tuple(outputs[1]), tuple(outputs[2]), axes


def _measured_symbolic_plan(
    grids: tuple[
        list[list[ParsedExpression]], list[list[ParsedExpression]], list[list[ParsedExpression]]
    ],
    sector_prems: Sequence[Mapping[str, Any]],
    premise_exprs: Mapping[str, ParsedExpression],
    bounds: Mapping[str, tuple[float, float]],
    max_vertices: int,
) -> tuple[
    tuple[np.ndarray, ...],
    tuple[np.ndarray, ...],
    tuple[np.ndarray, ...],
    list[tuple[ParsedExpression, float, float]],
]:
    active = _active_symbols(*grids)
    if active - premise_exprs.keys() or any(
        not _is_zero_expr(differentiate_expression(differentiate_expression(cell, name), name))
        for grid in grids
        for row in grid
        for cell in row
        for name in cell.active_variables
    ):
        substituted = tuple(
            [[substitute_variables(c, premise_exprs) for c in row] for row in grid]
            for grid in grids
        )
        return _extract_measured_vertices_from_direct_exprs(
            substituted[0], substituted[1], substituted[2], bounds, max_vertices
        )
    used = [sp for sp in sector_prems if sp["measured"] and sp["name"] in active]
    if len(used) != len(active):
        raise ValidationError("A base medida depende de uma premissa que não é mensurada.")
    if (1 << len(used)) > max_vertices:
        raise UnsupportedModelError("A base medida excede o limite de vértices.")
    outputs: list[list[np.ndarray]] = [[], [], []]
    for i in range(1 << len(used)):
        env = {
            sp["name"]: float(sp["min"] if (i >> (len(used) - 1 - k)) & 1 else sp["max"])
            for k, sp in enumerate(used)
        }
        for out, grid in zip(outputs, grids):
            out.append(_eval_expr_grid_scalar(grid, env))
    axes = [(sp["parsed"], float(sp["min"]), float(sp["max"])) for sp in used]
    return tuple(outputs[0]), tuple(outputs[1]), tuple(outputs[2]), axes


def _exact_sensor_coordinates(
    output_grid: list[list[ParsedExpression]],
    excluded: set[int],
) -> dict[int, tuple[int, float]]:
    """Only a constant pure output row supports recovering a state from y."""
    sensor: dict[int, tuple[int, float]] = {}
    for i, row in enumerate(output_grid):
        if any(cell.active_variables for cell in row):
            continue
        coefficients = [evaluate_scalar(cell, {}) for cell in row]
        nonzero = [j for j, coef in enumerate(coefficients) if coef != 0.0]
        if len(nonzero) == 1 and nonzero[0] not in excluded:
            j = nonzero[0]
            sensor.setdefault(j, (i, coefficients[j]))
    return sensor


def _allowed_measured_symbols(
    state_names: Sequence[str],
    measured: Sequence[int],
    sector_prems: Sequence[Mapping[str, Any]],
    external_bounds: Mapping[str, tuple[float, float]],
) -> frozenset[str]:
    available = {state_names[j] for j in measured}
    # This observer interface has y and u only, no varying separate schedule.
    available.update(name for name, (lo, hi) in external_bounds.items() if lo == hi)
    allowed = available - {sp["name"] for sp in sector_prems}
    allowed.update(
        sp["name"]
        for sp in sector_prems
        if sp["measured"] and set(sp["parsed"].active_variables) <= available
    )
    return frozenset(allowed)


def _group_vertex_only_rules(
    ts_obj: TSStateSpace,
    prem_vars: Sequence[str],
    meas_prem_set: set[str],
) -> tuple[
    tuple[np.ndarray, ...],
    tuple[np.ndarray, ...],
    tuple[np.ndarray, ...],
    list[np.ndarray],
    list[np.ndarray],
    list[list[int]],
]:
    """Agrupa os R vértices pelas premissas medidas, extraindo (A_bar_i, B_bar_i, C_bar_i) e desvios residuais."""
    n_rules = ts_obj.n_vertices
    verts = ts_obj.vertices
    n_prem = len(prem_vars)
    meas_pos = [k for k, v in enumerate(prem_vars) if v in meas_prem_set]
    ms = ts_obj.membership_spec
    funcs = ms.get("functions", [])

    # 1. Caso todos medidos (nenhuma premissa não medida)
    if len(meas_pos) == n_prem and (ts_obj.kind == "ts_measured" or len(meas_prem_set) == n_prem):
        a_bar = tuple(v["A"] for v in verts)
        b_bar = tuple(v["B"] for v in verts)
        c_bar = tuple(v["C"] for v in verts)
        res_da = [np.zeros_like(verts[0]["A"])]
        res_dc = [np.zeros_like(verts[0]["C"])]
        groups = [[r] for r in range(n_rules)]
        return a_bar, b_bar, c_bar, res_da, res_dc, groups

    # 2. Caso nenhuma premissa medida -> r_m = 1 média aritmética global
    if len(meas_pos) == 0:
        a_mean = _readonly_float64(
            sum((v["A"] for v in verts), np.zeros_like(verts[0]["A"])) / float(n_rules)
        )
        b_mean = _readonly_float64(
            sum((v["B"] for v in verts), np.zeros_like(verts[0]["B"])) / float(n_rules)
        )
        c_mean = _readonly_float64(
            sum((v["C"] for v in verts), np.zeros_like(verts[0]["C"])) / float(n_rules)
        )
        res_da = [v["A"] - a_mean for v in verts]
        res_dc = [v["C"] - c_mean for v in verts]
        return (a_mean,), (b_mean,), (c_mean,), res_da, res_dc, [list(range(n_rules))]

    # An explicit tensor axis layout takes precedence over the rule count,
    # which can match 2**n_prem even when the vertex order isn't binary.
    has_tensor_indices = isinstance(funcs, Sequence) and any(
        isinstance(f, Mapping) and "axis_basis_indices" in f for f in funcs
    )
    # 3. Hipercubo binário padrão R = 2^{n_prem}
    if n_prem >= 1 and n_rules == (1 << n_prem) and not has_tensor_indices:
        rule_bits: list[tuple[int, ...]] = []
        has_explicit_bits = (
            isinstance(funcs, Sequence)
            and len(funcs) == n_rules
            and all(
                isinstance(f, Mapping)
                and isinstance(f.get("bits"), Sequence)
                and len(f["bits"]) == n_prem
                for f in funcs
            )
        )
        for r_idx in range(n_rules):
            if has_explicit_bits:
                bits_t = tuple(int(b) for b in funcs[r_idx]["bits"])
            else:
                bits_t = tuple((r_idx >> (n_prem - 1 - k)) & 1 for k in range(n_prem))
            rule_bits.append(bits_t)

        m_p = len(meas_pos)
        r_m = 1 << m_p
        groups_bin: list[list[int]] = []
        a_list: list[np.ndarray] = []
        b_list: list[np.ndarray] = []
        c_list: list[np.ndarray] = []
        res_da_bin: list[np.ndarray] = []
        res_dc_bin: list[np.ndarray] = []

        for g_idx in range(r_m):
            target_m_bits = tuple((g_idx >> (m_p - 1 - idx)) & 1 for idx in range(m_p))
            grp = [
                r_idx
                for r_idx in range(n_rules)
                if tuple(rule_bits[r_idx][k] for k in meas_pos) == target_m_bits
            ]
            if not grp:
                continue
            groups_bin.append(grp)
            inv_len = 1.0 / float(len(grp))
            a_g = _readonly_float64(
                sum((verts[r]["A"] for r in grp), np.zeros_like(verts[0]["A"])) * inv_len
            )
            b_g = _readonly_float64(
                sum((verts[r]["B"] for r in grp), np.zeros_like(verts[0]["B"])) * inv_len
            )
            c_g = _readonly_float64(
                sum((verts[r]["C"] for r in grp), np.zeros_like(verts[0]["C"])) * inv_len
            )
            a_list.append(a_g)
            b_list.append(b_g)
            c_list.append(c_g)
            for r in grp:
                res_da_bin.append(verts[r]["A"] - a_g)
                res_dc_bin.append(verts[r]["C"] - c_g)

        return tuple(a_list), tuple(b_list), tuple(c_list), res_da_bin, res_dc_bin, groups_bin

    # 4. Produto tensorial TPMT com `axis_basis_indices`
    has_tpmt_idx = (
        isinstance(funcs, Sequence)
        and len(funcs) == n_rules
        and all(
            isinstance(f, Mapping)
            and isinstance(f.get("axis_basis_indices"), Sequence)
            and len(f["axis_basis_indices"]) == n_prem
            for f in funcs
        )
    )
    if has_tpmt_idx:
        grouped_map: dict[tuple[int, ...], list[int]] = {}
        for r_idx in range(n_rules):
            b_idx = funcs[r_idx]["axis_basis_indices"]
            m_key = tuple(int(b_idx[k]) for k in meas_pos)
            grouped_map.setdefault(m_key, []).append(r_idx)
        groups_tp = [grouped_map[k] for k in sorted(grouped_map.keys())]
        a_list_tp: list[np.ndarray] = []
        b_list_tp: list[np.ndarray] = []
        c_list_tp: list[np.ndarray] = []
        res_da_tp: list[np.ndarray] = []
        res_dc_tp: list[np.ndarray] = []
        for grp in groups_tp:
            inv_len = 1.0 / float(len(grp))
            a_g = _readonly_float64(
                sum((verts[r]["A"] for r in grp), np.zeros_like(verts[0]["A"])) * inv_len
            )
            b_g = _readonly_float64(
                sum((verts[r]["B"] for r in grp), np.zeros_like(verts[0]["B"])) * inv_len
            )
            c_g = _readonly_float64(
                sum((verts[r]["C"] for r in grp), np.zeros_like(verts[0]["C"])) * inv_len
            )
            a_list_tp.append(a_g)
            b_list_tp.append(b_g)
            c_list_tp.append(c_g)
            for r in grp:
                res_da_tp.append(verts[r]["A"] - a_g)
                res_dc_tp.append(verts[r]["C"] - c_g)
        return tuple(a_list_tp), tuple(b_list_tp), tuple(c_list_tp), res_da_tp, res_dc_tp, groups_tp

    # 5. Fallback geral sem estrutura fatorial binária: base constante r_m = 1 + desvios A_r - A_bar_1
    a_mean_fb = _readonly_float64(
        sum((v["A"] for v in verts), np.zeros_like(verts[0]["A"])) / float(n_rules)
    )
    b_mean_fb = _readonly_float64(
        sum((v["B"] for v in verts), np.zeros_like(verts[0]["B"])) / float(n_rules)
    )
    c_mean_fb = _readonly_float64(
        sum((v["C"] for v in verts), np.zeros_like(verts[0]["C"])) / float(n_rules)
    )
    res_da_fb = [v["A"] - a_mean_fb for v in verts]
    res_dc_fb = [v["C"] - c_mean_fb for v in verts]
    return (a_mean_fb,), (b_mean_fb,), (c_mean_fb,), res_da_fb, res_dc_fb, [list(range(n_rules))]
