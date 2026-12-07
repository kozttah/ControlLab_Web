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
"""

from __future__ import annotations

import inspect
import itertools
import math
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

import numpy as np
from scipy import linalg as scipy_linalg
from scipy.optimize import minimize, minimize_scalar
from scipy.stats import qmc

from control_lab.core.models import TSStateSpace
from control_lab.core.tensors import ensure_finite_float64
from control_lab.diagnostics import (
    ControlLabError,
    DimensionMismatchError,
    HypothesisViolatedError,
    NumericalInconclusiveError,
    UnsupportedModelError,
    ValidationError,
)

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
    evaluate_vectorized,
    find_global_extrema,
    parse_expression,
    split_additive_by_variables,
    substitute_variables,
)
from .ts_bridge import evaluate_ts_premise_weights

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


@dataclass(frozen=True)
class TSUnmeasuredObserverSpec:
    """Especificação imutável de observador Takagi-Sugeno com premissas não mensuradas."""

    method: str
    A_vertices: tuple[np.ndarray, ...]
    C_vertices: tuple[np.ndarray, ...]
    delta_A_vertices: tuple[np.ndarray, ...]
    delta_C_vertices: tuple[np.ndarray, ...]
    n_states: int
    n_outputs: int
    measured_indices: tuple[int, ...]
    unmeasured_indices: tuple[int, ...]
    references: tuple[str, ...]
    B_vertices: tuple[np.ndarray, ...] | None = None
    plant_A_vertices: tuple[np.ndarray, ...] | None = None
    plant_B_vertices: tuple[np.ndarray, ...] | None = None
    plant_C_vertices: tuple[np.ndarray, ...] | None = None
    measured_premises: tuple[str, ...] = ()
    unmeasured_premises: tuple[str, ...] = ()
    ts_model_ref: dict[str, Any] | None = None
    _ts_model: TSStateSpace | None = field(default=None, repr=False, compare=False)


def _readonly_float64(arr: np.ndarray) -> np.ndarray:
    out = np.array(arr, dtype=np.float64, copy=True)
    out.setflags(write=False)
    return out


def _coerce_finite_matrix(
    value: Any,
    *,
    name: str,
    expected_shape: tuple[int, int] | None = None,
) -> np.ndarray:
    try:
        arr = ensure_finite_float64(value, ndim=2, name=name)
    except ControlLabError as exc:
        raise ValidationError(
            message=exc.message,
            parameters=exc.parameters,
            next_step=exc.next_step,
        ) from exc
    if expected_shape is not None and arr.shape != expected_shape:
        raise ValidationError(
            message=f"{name} deve ter shape {expected_shape}, recebido {arr.shape}.",
            parameters={"name": name, "expected_shape": list(expected_shape), "actual_shape": list(arr.shape)},
        )
    return _readonly_float64(arr)


def _coerce_finite_vector(
    value: Any,
    *,
    name: str,
    expected_len: int,
) -> np.ndarray:
    try:
        arr = ensure_finite_float64(value, ndim=1, name=name)
    except ControlLabError as exc:
        raise ValidationError(
            message=exc.message,
            parameters=exc.parameters,
            next_step=exc.next_step,
        ) from exc
    if arr.size != expected_len:
        raise ValidationError(
            message=f"{name} deve ter comprimento {expected_len}, recebido {arr.size}.",
            parameters={"name": name, "expected_len": expected_len, "actual_len": int(arr.size)},
        )
    return np.array(arr, dtype=np.float64, copy=True)


def _validate_A_and_C_vertices(
    A_vertices: Sequence[Any],
    C_vertices: Sequence[Any],
) -> tuple[tuple[np.ndarray, ...], tuple[np.ndarray, ...], int, int]:
    if not isinstance(A_vertices, Sequence) or isinstance(A_vertices, (str, bytes)) or len(A_vertices) == 0:
        raise ValidationError("A_vertices deve ser uma sequência não vazia de matrizes quadradas n x n.")
    if not isinstance(C_vertices, Sequence) or isinstance(C_vertices, (str, bytes)) or len(C_vertices) == 0:
        raise ValidationError("C_vertices deve ser uma sequência não vazia de matrizes p x n.")

    a_first = _coerce_finite_matrix(A_vertices[0], name="A_vertices[0]")
    n_states, n_cols = a_first.shape
    if n_states == 0 or n_states != n_cols:
        raise ValidationError(
            message=f"A_vertices[0] deve ser quadrada e não vazia (n x n), recebido {a_first.shape}.",
            parameters={"shape": list(a_first.shape)},
        )

    a_list: list[np.ndarray] = [a_first]
    for idx in range(1, len(A_vertices)):
        a_list.append(
            _coerce_finite_matrix(
                A_vertices[idx],
                name=f"A_vertices[{idx}]",
                expected_shape=(n_states, n_states),
            )
        )

    c_first = _coerce_finite_matrix(C_vertices[0], name="C_vertices[0]")
    n_outputs, c_cols = c_first.shape
    if n_outputs == 0 or c_cols != n_states:
        raise ValidationError(
            message=f"C_vertices[0] deve ter shape (p, {n_states}) com p >= 1, recebido {c_first.shape}.",
            parameters={"expected_cols": n_states, "actual_shape": list(c_first.shape)},
        )

    c_list: list[np.ndarray] = [c_first]
    for idx in range(1, len(C_vertices)):
        c_list.append(
            _coerce_finite_matrix(
                C_vertices[idx],
                name=f"C_vertices[{idx}]",
                expected_shape=(n_outputs, n_states),
            )
        )

    if len(c_list) not in (1, len(a_list)):
        raise ValidationError(
            message=(
                f"C_vertices deve ter comprimento 1 (saída compartilhada) ou igual a A_vertices ({len(a_list)}), "
                f"recebido {len(c_list)}."
            ),
            parameters={"n_A": len(a_list), "n_C": len(c_list)},
        )

    return tuple(a_list), tuple(c_list), n_states, n_outputs


def _resolve_measured_indices(
    C_vertices: tuple[np.ndarray, ...],
    n_states: int,
    measured_indices: Sequence[int] | None,
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    if measured_indices is None:
        inferred = tuple(
            j for j in range(n_states) if any(bool(np.any(C[:, j] != 0.0)) for C in C_vertices)
        )
        unmeasured = tuple(j for j in range(n_states) if j not in inferred)
        return inferred, unmeasured

    if isinstance(measured_indices, (str, bytes)):
        raise ValidationError("measured_indices deve ser uma sequência de inteiros.")

    seen: set[int] = set()
    cleaned: list[int] = []
    for raw_idx in measured_indices:
        if isinstance(raw_idx, bool) or not isinstance(raw_idx, (int, np.integer)):
            raise ValidationError(f"Índice medido inválido: {raw_idx!r}.")
        idx = int(raw_idx)
        if idx < 0 or idx >= n_states:
            raise ValidationError(
                message=f"Índice medido {idx} fora do intervalo [0, {n_states - 1}].",
                parameters={"index": idx, "n_states": n_states},
            )
        if idx in seen:
            raise ValidationError(
                message=f"Índice medido duplicado: {idx}.",
                parameters={"index": idx},
            )
        seen.add(idx)
        cleaned.append(idx)

    measured_tuple = tuple(cleaned)
    unmeasured_tuple = tuple(j for j in range(n_states) if j not in seen)
    return measured_tuple, unmeasured_tuple


def _generate_sector_vertices(
    j_min: np.ndarray,
    j_max: np.ndarray,
    *,
    name_prefix: str,
    max_sector_vertices: int,
) -> tuple[np.ndarray, ...]:
    if np.any(j_min > j_max):
        bad_idx = np.argwhere(j_min > j_max)[0]
        i, j = int(bad_idx[0]), int(bad_idx[1])
        raise ValidationError(
            message=(
                f"{name_prefix}_min[{i}, {j}] = {j_min[i, j]} excede "
                f"{name_prefix}_max[{i}, {j}] = {j_max[i, j]}."
            ),
            parameters={"row": i, "col": j, "j_min": float(j_min[i, j]), "j_max": float(j_max[i, j])},
        )

    varying_mask = j_min != j_max
    varying_coords = np.argwhere(varying_mask)
    n_varying = int(varying_coords.shape[0])

    if n_varying == 0:
        return (_readonly_float64(j_min),)

    n_vertices = 1 << n_varying
    if n_vertices > max_sector_vertices:
        raise ValidationError(
            message=(
                f"Número de vértices setoriais DMVT ({n_vertices}) excede o limite max_sector_vertices={max_sector_vertices}."
            ),
            parameters={"n_varying": n_varying, "n_vertices": n_vertices, "max_sector_vertices": max_sector_vertices},
        )

    base = np.array(j_min, dtype=np.float64, copy=True)
    vertices: list[np.ndarray] = []
    coord_pairs = [(int(r), int(c)) for r, c in varying_coords]
    for bits in itertools.product((0, 1), repeat=n_varying):
        mat = base.copy()
        for bit, (r, c) in zip(bits, coord_pairs):
            if bit == 1:
                mat[r, c] = j_max[r, c]
        mat.setflags(write=False)
        vertices.append(mat)
    return tuple(vertices)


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

    j_min = _coerce_finite_matrix(jacobian_min, name="jacobian_min", expected_shape=(n_states, n_states))
    j_max = _coerce_finite_matrix(jacobian_max, name="jacobian_max", expected_shape=(n_states, n_states))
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
        raise ValidationError("delta_A_vertices deve ser uma sequência não vazia de matrizes n x n.")

    da_list = tuple(
        _coerce_finite_matrix(mat, name=f"delta_A_vertices[{idx}]", expected_shape=(n_states, n_states))
        for idx, mat in enumerate(delta_A_vertices)
    )

    if delta_C_vertices is None:
        dc_list: tuple[np.ndarray, ...] = (_readonly_float64(np.zeros((n_outputs, n_states), dtype=np.float64)),)
    else:
        if (
            not isinstance(delta_C_vertices, Sequence)
            or isinstance(delta_C_vertices, (str, bytes))
            or len(delta_C_vertices) == 0
        ):
            raise ValidationError("delta_C_vertices deve ser uma sequência não vazia de matrizes p x n ou None.")
        dc_list = tuple(
            _coerce_finite_matrix(mat, name=f"delta_C_vertices[{idx}]", expected_shape=(n_outputs, n_states))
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


# ---------------------------------------------------------------------------
# Decomposição Automática TS: Base Medida (A_bar_i, C_bar_i) + (dA_k, dC_k)
# ---------------------------------------------------------------------------


def _coerce_ts_state_space(ts_model: TSStateSpace | Mapping[str, Any]) -> TSStateSpace:
    if isinstance(ts_model, TSStateSpace):
        return ts_model
    if isinstance(ts_model, Mapping):
        return TSStateSpace.from_dict(ts_model)
    raise ValidationError(
        f"ts_model deve ser uma instância de TSStateSpace ou dicionário serializado, recebido {type(ts_model).__name__}."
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
    if not isinstance(raw_grid, Sequence) or isinstance(raw_grid, (str, bytes)) or len(raw_grid) != n_r:
        raise DimensionMismatchError(f"Matriz simbólica {name} deve ter {n_r} linhas.")
    rows: list[list[ParsedExpression]] = []
    for i, r in enumerate(raw_grid):
        if not isinstance(r, Sequence) or isinstance(r, (str, bytes)) or len(r) != n_c:
            raise DimensionMismatchError(f"Linha {i} de {name} deve ter {n_c} colunas.")
        rows.append([parse_expression(cell) for cell in r])
    return rows


def _matrix_to_expr_grid(mat: np.ndarray) -> list[list[ParsedExpression]]:
    return [[parse_expression(float(mat[i, j])) for j in range(mat.shape[1])] for i in range(mat.shape[0])]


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
        if any(not np.allclose(c_mat[gamma, :], c0[gamma, :], atol=1e-12, rtol=0.0) for c_mat in c_bar_tuple[1:]):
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
            acc = prod if isinstance(acc, NumberNode) and acc.value == 0.0 else BinaryOpNode("+", acc, prod)
        out.append(build_parsed_expression(acc))
    return out


def _active_symbols(*grids: list[list[ParsedExpression]]) -> set[str]:
    return {v for grid in grids for row in grid for cell in row for v in cell.active_variables}


def _linear_symbolic_atoms(pe: ParsedExpression) -> tuple[float, dict[str, tuple[ParsedExpression, float]]]:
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


def _finite_interval(pe: ParsedExpression, bounds: Mapping[str, tuple[float, float]]) -> tuple[float, float] | None:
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
    grids: tuple[list[list[ParsedExpression]], list[list[ParsedExpression]], list[list[ParsedExpression]]],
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
        for grid in grids for row in grid for cell in row for name in cell.active_variables
    ):
        substituted = tuple([[substitute_variables(c, premise_exprs) for c in row] for row in grid] for grid in grids)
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
        env = {sp["name"]: float(sp["min"] if (i >> (len(used) - 1 - k)) & 1 else sp["max"])
               for k, sp in enumerate(used)}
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
    allowed.update(sp["name"] for sp in sector_prems
                   if sp["measured"] and set(sp["parsed"].active_variables) <= available)
    return frozenset(allowed)


def _safe_derivative_extrema(
    func_expr: ParsedExpression,
    deriv_expr: ParsedExpression,
    var_name: str,
    domain_bounds: Mapping[str, tuple[float, float]],
    *,
    n_sample_points: int,
) -> tuple[float, float, bool]:
    """Return interval evidence when available, otherwise numerical evidence only."""
    if not deriv_expr.active_variables:
        cval = evaluate_scalar(deriv_expr, {})
        return cval, cval, True
    interval = _finite_interval(deriv_expr, domain_bounds)
    if interval is not None:
        return interval[0], interval[1], True

    bounds_seq = {k: [v[0], v[1]] for k, v in domain_bounds.items()}
    sobol_n = max(2048, n_sample_points * 8)
    try:
        ext = find_global_extrema(deriv_expr, bounds_seq, sobol_samples=sobol_n)
        return (float(ext["computed_min"]), float(ext["computed_max"]), False)
    except ValidationError:
        # Fallback interior caso a derivada tenha singularidade exatamente na fronteira (ex.: sqrt(x) em x=0)
        shrunk_bounds: dict[str, list[float]] = {}
        for k, (lo, hi) in domain_bounds.items():
            eps_b = 1e-7 * max(1.0, hi - lo) if hi > lo else 0.0
            shrunk_bounds[k] = [lo + eps_b, hi - eps_b] if hi - lo > 4.0 * eps_b else [lo, hi]
        try:
            ext2 = find_global_extrema(deriv_expr, shrunk_bounds, sobol_samples=sobol_n)
            return (float(ext2["computed_min"]), float(ext2["computed_max"]), False)
        except ValidationError:
            # Diferenças finitas centrais vetorizadas no interior
            act = [v for v in func_expr.active_variables if v in domain_bounds]
            if var_name not in act:
                return (0.0, 0.0, False)
            d = len(act)
            lo_a = np.array([domain_bounds[v][0] for v in act], dtype=np.float64)
            hi_a = np.array([domain_bounds[v][1] for v in act], dtype=np.float64)
            v_idx = act.index(var_name)
            span_v = float(hi_a[v_idx] - lo_a[v_idx])
            if span_v <= 1e-14:
                return (0.0, 0.0, False)
            h_fd = max(1e-7, 1e-6 * span_v)
            sampler = qmc.Sobol(d=d, scramble=True, seed=42)
            pts = lo_a + (0.001 + 0.998 * sampler.random_base2(m=10)) * (hi_a - lo_a)
            pts_p = pts.copy()
            pts_m = pts.copy()
            pts_p[:, v_idx] = np.minimum(hi_a[v_idx], pts[:, v_idx] + h_fd)
            pts_m[:, v_idx] = np.maximum(lo_a[v_idx], pts[:, v_idx] - h_fd)
            denom = np.maximum(1e-14, pts_p[:, v_idx] - pts_m[:, v_idx])
            fp = evaluate_vectorized(func_expr, {act[i]: pts_p[:, i] for i in range(d)})
            fm = evaluate_vectorized(func_expr, {act[i]: pts_m[:, i] for i in range(d)})
            df_vals = (fp - fm) / denom
            return (float(np.min(df_vals)), float(np.max(df_vals)), False)


def _canonicalize_svd_modes(vt_rows: np.ndarray) -> np.ndarray:
    """Fixa determinismo de sinal em cada linha de `Vt` (maior entrada em módulo torna-se positiva)."""
    modes = np.array(vt_rows, dtype=np.float64, copy=True)
    for q in range(modes.shape[0]):
        row = modes[q]
        idx_max = int(np.argmax(np.abs(row)))
        if row[idx_max] < 0.0:
            modes[q] = -row
    return modes


def _svd_coupled_vertices_from_samples(
    G_samples: np.ndarray,
    *,
    n_states: int,
    n_outputs: int,
    zero_cols: Sequence[int],
    max_sector_vertices: int,
    polish_fn: Callable[[np.ndarray, np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]] | None = None,
) -> tuple[tuple[np.ndarray, ...], tuple[np.ndarray, ...]]:
    """Extrai acoplamento direcional via SVD centrada sobre amostras `G_samples` de shape `(N, n+p, n)`."""
    n_rows = n_states + n_outputs
    n_pts = G_samples.shape[0]
    G_flat = G_samples.reshape(n_pts, n_rows * n_states)

    if zero_cols:
        G_masked = G_samples.copy()
        for zc in zero_cols:
            G_masked[:, :, zc] = 0.0
        G_flat = G_masked.reshape(n_pts, n_rows * n_states)

    G0_flat = np.mean(G_flat, axis=0)
    Dev = G_flat - G0_flat[None, :]

    max_dev = float(np.max(np.abs(Dev)))
    if max_dev <= 1e-13:
        G0 = G0_flat.reshape(n_rows, n_states)
        G0[np.abs(G0) <= 1e-15] = 0.0
        return (
            (_readonly_float64(G0[:n_states, :]),),
            (_readonly_float64(G0[n_states:, :]),),
        )

    _, s_vals, vt = scipy_linalg.svd(Dev, full_matrices=False)
    s_arr = np.asarray(s_vals, dtype=np.float64)
    thresh = 1e-9 * max(1.0, float(s_arr[0]))
    d_eff = int(np.sum(s_arr > thresh))

    if d_eff == 0:
        G0 = G0_flat.reshape(n_rows, n_states)
        G0[np.abs(G0) <= 1e-15] = 0.0
        return (
            (_readonly_float64(G0[:n_states, :]),),
            (_readonly_float64(G0[n_states:, :]),),
        )

    n_vertices = 1 << d_eff
    if n_vertices > max_sector_vertices:
        raise ValidationError(
            message=(
                f"Número de vértices acoplados da fatoração de gradiente ({n_vertices}, d_eff={d_eff}) "
                f"excede max_sector_vertices={max_sector_vertices}."
            ),
            parameters={"d_eff": d_eff, "n_vertices": n_vertices, "max_sector_vertices": max_sector_vertices},
        )

    modes = _canonicalize_svd_modes(np.asarray(vt[:d_eff], dtype=np.float64))
    Z_samples = Dev @ modes.T  # (n_pts, d_eff)
    z_min = np.min(Z_samples, axis=0)
    z_max = np.max(Z_samples, axis=0)

    if polish_fn is not None:
        z_min_pol, z_max_pol = polish_fn(G0_flat, modes, Z_samples)
        z_min = np.minimum(z_min, z_min_pol)
        z_max = np.maximum(z_max, z_max_pol)

    da_verts: list[np.ndarray] = []
    dc_verts: list[np.ndarray] = []
    for bits in itertools.product((0, 1), repeat=d_eff):
        z_corner = np.array([z_min[q] if bits[q] == 0 else z_max[q] for q in range(d_eff)], dtype=np.float64)
        G_vert = (G0_flat + z_corner @ modes).reshape(n_rows, n_states)
        for zc in zero_cols:
            G_vert[:, zc] = 0.0
        G_vert[np.abs(G_vert) <= 1e-15] = 0.0
        da_verts.append(_readonly_float64(G_vert[:n_states, :]))
        dc_verts.append(_readonly_float64(G_vert[n_states:, :]))

    return tuple(da_verts), tuple(dc_verts)


def _compute_symbolic_gradient_factorization_vertices(
    *,
    phi_expr: Sequence[ParsedExpression],
    psi_expr: Sequence[ParsedExpression],
    dphi_table: dict[tuple[int, int], ParsedExpression],
    dpsi_table: dict[tuple[int, int], ParsedExpression],
    state_var_names: Sequence[str],
    state_bounds: Mapping[str, tuple[float, float]],
    external_bounds: Mapping[str, tuple[float, float]],
    diff_cols: Sequence[int],
    zero_cols: Sequence[int],
    max_sector_vertices: int,
    n_sample_points: int,
) -> tuple[tuple[np.ndarray, ...], tuple[np.ndarray, ...]]:
    """Constrói G(x, x_tilde) telescópico coordenada a coordenada e extrai 2^{d_eff} vértices acoplados."""
    n_states = len(phi_expr)
    n_outputs = len(psi_expr)
    n_rows = n_states + n_outputs
    all_F = list(phi_expr) + list(psi_expr)

    # Atalho rápido se phi e psi forem identicamente nulos nas colunas diff_cols
    all_derivs_zero = all(
        _is_zero_expr(dphi_table[(a, b)]) for a in range(n_states) for b in diff_cols
    ) and all(
        _is_zero_expr(dpsi_table[(g, b)]) for g in range(n_outputs) for b in diff_cols
    )
    if all_derivs_zero:
        return (
            (_readonly_float64(np.zeros((n_states, n_states), dtype=np.float64)),),
            (_readonly_float64(np.zeros((n_outputs, n_states), dtype=np.float64)),),
        )

    ext_names = list(external_bounds.keys())
    n_ext = len(ext_names)
    lo_x = np.array([state_bounds[v][0] for v in state_var_names], dtype=np.float64)
    hi_x = np.array([state_bounds[v][1] for v in state_var_names], dtype=np.float64)
    lo_e = np.array([external_bounds[v][0] for v in ext_names], dtype=np.float64) if n_ext > 0 else np.zeros(0)
    hi_e = np.array([external_bounds[v][1] for v in ext_names], dtype=np.float64) if n_ext > 0 else np.zeros(0)

    def _eval_F_batch(x_mat: np.ndarray, e_mat: np.ndarray) -> np.ndarray:
        n_p = x_mat.shape[0]
        env_v: dict[str, np.ndarray] = {state_var_names[i]: x_mat[:, i] for i in range(n_states)}
        for k_e in range(n_ext):
            env_v[ext_names[k_e]] = e_mat[:, k_e]
        out = np.empty((n_p, n_rows), dtype=np.float64)
        for r_i, pe in enumerate(all_F):
            if _is_zero_expr(pe):
                out[:, r_i] = 0.0
            else:
                out[:, r_i] = np.broadcast_to(evaluate_vectorized(pe, env_v), (n_p,))
        return out

    def _eval_dF_col_batch(beta: int, x_mat: np.ndarray, e_mat: np.ndarray) -> np.ndarray:
        n_p = x_mat.shape[0]
        if n_p == 0:
            return np.empty((0, n_rows), dtype=np.float64)
        env_v: dict[str, np.ndarray] = {state_var_names[i]: x_mat[:, i] for i in range(n_states)}
        for k_e in range(n_ext):
            env_v[ext_names[k_e]] = e_mat[:, k_e]
        out = np.empty((n_p, n_rows), dtype=np.float64)
        for a in range(n_states):
            pe = dphi_table[(a, beta)]
            if _is_zero_expr(pe):
                out[:, a] = 0.0
            else:
                out[:, a] = np.broadcast_to(evaluate_vectorized(pe, env_v), (n_p,))
        for g in range(n_outputs):
            pe = dpsi_table[(g, beta)]
            if _is_zero_expr(pe):
                out[:, n_states + g] = 0.0
            else:
                out[:, n_states + g] = np.broadcast_to(evaluate_vectorized(pe, env_v), (n_p,))
        return out

    def _eval_G_batch(x_mat: np.ndarray, xt_mat: np.ndarray, e_mat: np.ndarray) -> np.ndarray:
        n_p = x_mat.shape[0]
        G = np.zeros((n_p, n_rows, n_states), dtype=np.float64)
        v_prev = x_mat.copy()
        for b_col in diff_cols:
            v_prev[:, b_col] = xt_mat[:, b_col]
        F_prev = _eval_F_batch(v_prev, e_mat)

        for b_col in diff_cols:
            v_next = v_prev.copy()
            v_next[:, b_col] = x_mat[:, b_col]
            F_next = _eval_F_batch(v_next, e_mat)
            delta = x_mat[:, b_col] - v_prev[:, b_col]
            far = np.abs(delta) > 1e-6
            if np.any(far):
                G[far, :, b_col] = (F_next[far] - F_prev[far]) / delta[far, None]
            near = ~far
            if np.any(near):
                v_mid = 0.5 * (v_prev[near] + v_next[near])
                e_sub = e_mat[near]
                d_lo = _eval_dF_col_batch(b_col, v_prev[near], e_sub)
                d_mid = _eval_dF_col_batch(b_col, v_mid, e_sub)
                d_hi = _eval_dF_col_batch(b_col, v_next[near], e_sub)
                G[near, :, b_col] = (d_lo + 4.0 * d_mid + d_hi) / 6.0
            v_prev = v_next
            F_prev = F_next
        return G

    # 1. Amostras diagonais (x = x_tilde, onde residem os extremos jacobianos pelo TVM)
    d_diag = n_states + n_ext
    lo_diag = np.concatenate([lo_x, lo_e])
    hi_diag = np.concatenate([hi_x, hi_e])
    diag_blocks: list[np.ndarray] = []
    if d_diag <= 8:
        diag_blocks.append(np.array(list(itertools.product(*zip(lo_diag.tolist(), hi_diag.tolist()))), dtype=np.float64))
    diag_blocks.append((0.5 * (lo_diag + hi_diag))[None, :])
    diag_blocks.append(np.clip(np.zeros(d_diag, dtype=np.float64), lo_diag, hi_diag)[None, :])
    m_pow = max(6, int(math.ceil(math.log2(max(64, n_sample_points)))))
    sampler_diag = qmc.Sobol(d=max(1, d_diag), scramble=True, seed=20260412)
    u_diag = sampler_diag.random_base2(m=m_pow)[:n_sample_points]
    diag_blocks.append(lo_diag + u_diag * (hi_diag - lo_diag))
    W_diag = np.vstack(diag_blocks)
    n_diag = W_diag.shape[0]

    # 2. Amostras fora da diagonal (pares independentes nas coordenadas diff_cols)
    k_u = len(diff_cols)
    d_pair = n_states + n_ext + k_u
    lo_u = lo_x[list(diff_cols)]
    hi_u = hi_x[list(diff_cols)]
    lo_pair = np.concatenate([lo_x, lo_e, lo_u])
    hi_pair = np.concatenate([hi_x, hi_e, hi_u])
    pair_blocks: list[np.ndarray] = []
    if d_pair <= 8:
        pair_blocks.append(np.array(list(itertools.product(*zip(lo_pair.tolist(), hi_pair.tolist()))), dtype=np.float64))
    sampler_pair = qmc.Sobol(d=max(1, d_pair), scramble=True, seed=20260413)
    u_pair = sampler_pair.random_base2(m=m_pow)[:n_sample_points]
    pair_blocks.append(lo_pair + u_pair * (hi_pair - lo_pair))
    W_pair = np.vstack(pair_blocks)

    # Monta lote unificado (x_all, xt_all, e_all)
    x_diag = W_diag[:, :n_states]
    e_diag = W_diag[:, n_states : n_states + n_ext]
    xt_diag = x_diag.copy()

    x_off = W_pair[:, :n_states]
    e_off = W_pair[:, n_states : n_states + n_ext]
    xt_off = x_off.copy()
    for idx_u, b_col in enumerate(diff_cols):
        xt_off[:, b_col] = W_pair[:, n_states + n_ext + idx_u]

    x_all = np.vstack([x_diag, x_off])
    xt_all = np.vstack([xt_diag, xt_off])
    e_all = np.vstack([e_diag, e_off])

    G_samples = _eval_G_batch(x_all, xt_all, e_all)

    def _polish_zeta_bounds(
        G0_flat: np.ndarray,
        modes: np.ndarray,
        Z_samples: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        d_eff_loc = modes.shape[0]
        z_lo_out = np.min(Z_samples, axis=0).copy()
        z_hi_out = np.max(Z_samples, axis=0).copy()

        # Identifica variáveis realmente ativas nas derivadas para polimento rápido e exato
        active_var_set: set[str] = set()
        for b_col in diff_cols:
            for a in range(n_states):
                active_var_set.update(dphi_table[(a, b_col)].active_variables)
            for g in range(n_outputs):
                active_var_set.update(dpsi_table[(g, b_col)].active_variables)

        diag_var_names = list(state_var_names) + ext_names
        act_diag_idx = [i for i, nm in enumerate(diag_var_names) if nm in active_var_set and hi_diag[i] > lo_diag[i]]
        if not act_diag_idx:
            return z_lo_out, z_hi_out

        mid_diag = 0.5 * (lo_diag + hi_diag)
        Z_diag = Z_samples[:n_diag]
        Z_off = Z_samples[n_diag:]

        for q in range(d_eff_loc):
            m_q = modes[q]

            if len(act_diag_idx) == 1:
                idx_1d = act_diag_idx[0]
                b0, b1 = float(lo_diag[idx_1d]), float(hi_diag[idx_1d])

                def _eval_1d(val_s: float, sign: float) -> float:
                    w_v = mid_diag.copy()
                    w_v[idx_1d] = float(np.clip(val_s, b0, b1))
                    xv = w_v[:n_states][None, :]
                    ev = w_v[n_states:][None, :]
                    gv = _eval_G_batch(xv, xv, ev).reshape(-1)
                    return sign * float(np.dot(gv - G0_flat, m_q))

                grid_1d = np.linspace(b0, b1, 65)
                for sgn, best_ref in ((1.0, z_lo_out), (-1.0, z_hi_out)):
                    vals_1d = np.array([_eval_1d(float(gv), sgn) for gv in grid_1d])
                    top_k = np.argsort(vals_1d)[:4]
                    win = (b1 - b0) / 32.0
                    for tk in top_k:
                        c0 = float(grid_1d[tk])
                        res_1d = minimize_scalar(
                            _eval_1d,
                            bounds=(max(b0, c0 - win), min(b1, c0 + win)),
                            args=(sgn,),
                            method="bounded",
                            options={"xatol": 1e-13},
                        )
                        val_pol = _eval_1d(float(res_1d.x), 1.0)
                        if sgn > 0.0 and val_pol < best_ref[q]:
                            best_ref[q] = val_pol
                        elif sgn < 0.0 and val_pol > best_ref[q]:
                            best_ref[q] = val_pol
            else:
                sub_bounds = [(float(lo_diag[i]), float(hi_diag[i])) for i in act_diag_idx]

                def _obj_diag(sub_v: np.ndarray, sign: float) -> float:
                    w_v = mid_diag.copy()
                    for k_sub, full_i in enumerate(act_diag_idx):
                        w_v[full_i] = float(np.clip(sub_v[k_sub], lo_diag[full_i], hi_diag[full_i]))
                    xv = w_v[:n_states][None, :]
                    ev = w_v[n_states:][None, :]
                    gv = _eval_G_batch(xv, xv, ev).reshape(-1)
                    return sign * float(np.dot(gv - G0_flat, m_q))

                min_idx_d = np.argsort(Z_diag[:, q])[:4]
                max_idx_d = np.argsort(-Z_diag[:, q])[:4]
                for sgn, cand_indices in ((1.0, min_idx_d), (-1.0, max_idx_d)):
                    for ci in cand_indices:
                        x0_sub = W_diag[int(ci), act_diag_idx]
                        res_d = minimize(
                            _obj_diag,
                            x0=x0_sub,
                            args=(sgn,),
                            method="L-BFGS-B",
                            bounds=sub_bounds,
                            options={"ftol": 1e-14, "gtol": 1e-11, "maxiter": 80},
                        )
                        f_pol = _obj_diag(np.asarray(res_d.x, dtype=np.float64), 1.0)
                        if sgn > 0.0 and f_pol < z_lo_out[q]:
                            z_lo_out[q] = f_pol
                        elif sgn < 0.0 and f_pol > z_hi_out[q]:
                            z_hi_out[q] = f_pol

            # Polimento adicional sobre o espaço de pares (x, x_tilde) se houver > 1 coluna não medida
            if k_u > 1 and Z_off.shape[0] > 0:
                pair_bounds = [(float(lo_pair[i]), float(hi_pair[i])) for i in range(d_pair)]

                def _obj_pair(w_p: np.ndarray, sign: float) -> float:
                    wc = np.clip(w_p, lo_pair, hi_pair)
                    xv = wc[:n_states][None, :]
                    ev = wc[n_states : n_states + n_ext][None, :]
                    xtv = xv.copy()
                    for idx_u, b_col in enumerate(diff_cols):
                        xtv[0, b_col] = wc[n_states + n_ext + idx_u]
                    gv = _eval_G_batch(xv, xtv, ev).reshape(-1)
                    return sign * float(np.dot(gv - G0_flat, m_q))

                for sgn, cand_p in ((1.0, np.argsort(Z_off[:, q])[:3]), (-1.0, np.argsort(-Z_off[:, q])[:3])):
                    for ci in cand_p:
                        res_p = minimize(
                            _obj_pair,
                            x0=W_pair[int(ci)],
                            args=(sgn,),
                            method="L-BFGS-B",
                            bounds=pair_bounds,
                            options={"ftol": 1e-14, "gtol": 1e-11, "maxiter": 60},
                        )
                        f_pol = _obj_pair(np.asarray(res_p.x, dtype=np.float64), 1.0)
                        if sgn > 0.0 and f_pol < z_lo_out[q]:
                            z_lo_out[q] = f_pol
                        elif sgn < 0.0 and f_pol > z_hi_out[q]:
                            z_hi_out[q] = f_pol

        return z_lo_out, z_hi_out

    return _svd_coupled_vertices_from_samples(
        G_samples,
        n_states=n_states,
        n_outputs=n_outputs,
        zero_cols=zero_cols,
        max_sector_vertices=max_sector_vertices,
        polish_fn=_polish_zeta_bounds,
    )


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
        a_mean = _readonly_float64(sum((v["A"] for v in verts), np.zeros_like(verts[0]["A"])) / float(n_rules))
        b_mean = _readonly_float64(sum((v["B"] for v in verts), np.zeros_like(verts[0]["B"])) / float(n_rules))
        c_mean = _readonly_float64(sum((v["C"] for v in verts), np.zeros_like(verts[0]["C"])) / float(n_rules))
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
            and all(isinstance(f, Mapping) and isinstance(f.get("bits"), Sequence) and len(f["bits"]) == n_prem for f in funcs)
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
            a_g = _readonly_float64(sum((verts[r]["A"] for r in grp), np.zeros_like(verts[0]["A"])) * inv_len)
            b_g = _readonly_float64(sum((verts[r]["B"] for r in grp), np.zeros_like(verts[0]["B"])) * inv_len)
            c_g = _readonly_float64(sum((verts[r]["C"] for r in grp), np.zeros_like(verts[0]["C"])) * inv_len)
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
            a_g = _readonly_float64(sum((verts[r]["A"] for r in grp), np.zeros_like(verts[0]["A"])) * inv_len)
            b_g = _readonly_float64(sum((verts[r]["B"] for r in grp), np.zeros_like(verts[0]["B"])) * inv_len)
            c_g = _readonly_float64(sum((verts[r]["C"] for r in grp), np.zeros_like(verts[0]["C"])) * inv_len)
            a_list_tp.append(a_g)
            b_list_tp.append(b_g)
            c_list_tp.append(c_g)
            for r in grp:
                res_da_tp.append(verts[r]["A"] - a_g)
                res_dc_tp.append(verts[r]["C"] - c_g)
        return tuple(a_list_tp), tuple(b_list_tp), tuple(c_list_tp), res_da_tp, res_dc_tp, groups_tp

    # 5. Fallback geral sem estrutura fatorial binária: base constante r_m = 1 + desvios A_r - A_bar_1
    a_mean_fb = _readonly_float64(sum((v["A"] for v in verts), np.zeros_like(verts[0]["A"])) / float(n_rules))
    b_mean_fb = _readonly_float64(sum((v["B"] for v in verts), np.zeros_like(verts[0]["B"])) / float(n_rules))
    c_mean_fb = _readonly_float64(sum((v["C"] for v in verts), np.zeros_like(verts[0]["C"])) / float(n_rules))
    res_da_fb = [v["A"] - a_mean_fb for v in verts]
    res_dc_fb = [v["C"] - c_mean_fb for v in verts]
    return (a_mean_fb,), (b_mean_fb,), (c_mean_fb,), res_da_fb, res_dc_fb, [list(range(n_rules))]


def _validate_user_defined_deltas(
    delta_A_vertices: Sequence[Any] | None,
    delta_C_vertices: Sequence[Any] | None,
    *,
    n_states: int,
    n_outputs: int,
) -> tuple[tuple[np.ndarray, ...], tuple[np.ndarray, ...]]:
    if (
        delta_A_vertices is None
        or isinstance(delta_A_vertices, (str, bytes))
        or not isinstance(delta_A_vertices, Sequence)
        or len(delta_A_vertices) == 0
    ):
        raise ValidationError(
            "Modo 'user_defined' exige 'delta_A_vertices' como uma sequência não vazia de matrizes n x n."
        )

    da_tuple = tuple(
        _coerce_finite_matrix(mat, name=f"delta_A_vertices[{idx}]", expected_shape=(n_states, n_states))
        for idx, mat in enumerate(delta_A_vertices)
    )

    if delta_C_vertices is None:
        zero_dc = _readonly_float64(np.zeros((n_outputs, n_states), dtype=np.float64))
        dc_tuple = tuple(zero_dc for _ in da_tuple)
    else:
        if isinstance(delta_C_vertices, (str, bytes)) or not isinstance(delta_C_vertices, Sequence) or len(delta_C_vertices) == 0:
            raise ValidationError("delta_C_vertices deve ser uma sequência não vazia de matrizes p x n ou None.")
        dc_raw = tuple(
            _coerce_finite_matrix(mat, name=f"delta_C_vertices[{idx}]", expected_shape=(n_outputs, n_states))
            for idx, mat in enumerate(delta_C_vertices)
        )
        if len(dc_raw) == len(da_tuple):
            dc_tuple = dc_raw
        elif len(dc_raw) == 1:
            dc_tuple = tuple(dc_raw[0] for _ in da_tuple)
        elif len(da_tuple) == 1:
            da_tuple = tuple(da_tuple[0] for _ in dc_raw)
            dc_tuple = dc_raw
        else:
            raise ValidationError(
                message=(
                    f"delta_A_vertices ({len(da_tuple)}) e delta_C_vertices ({len(dc_raw)}) "
                    "devem ter o mesmo comprimento ou um deles comprimento 1."
                ),
                parameters={"n_delta_A": len(da_tuple), "n_delta_C": len(dc_raw)},
            )

    return da_tuple, dc_tuple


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

    if isinstance(max_sector_vertices, bool) or not isinstance(max_sector_vertices, (int, np.integer)) or max_sector_vertices < 1:
        raise ValidationError(f"max_sector_vertices deve ser inteiro >= 1, recebido {max_sector_vertices!r}.")
    if isinstance(n_sample_points, bool) or not isinstance(n_sample_points, (int, np.integer)) or n_sample_points < 8:
        raise ValidationError(f"n_sample_points deve ser inteiro >= 8, recebido {n_sample_points!r}.")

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

    ts_deriv = ts_obj.provenance.get("ts_derivation") if isinstance(ts_obj.provenance, Mapping) else None
    has_symbolic = (
        isinstance(ts_deriv, Mapping)
        and "A_expr" in ts_deriv
        and isinstance(ts_deriv.get("state_bounds"), Mapping)
        and len(ts_deriv["state_bounds"]) > 0
    )

    refs = (
        _DMVT_REFERENCES
        if method_norm == "dmvt_nonlinearity"
        else (_GRADIENT_FACTORIZATION_REFERENCES if method_norm == "gradient_factorization" else _USER_DEFINED_REFERENCES)
    )

    coverage = "user_supplied" if method_norm == "user_defined" else "numerical_experimental"
    active_measured_axes: list[str] | None = None
    if any(np.any(v["D"] != 0.0) for v in ts_obj.vertices):
        raise UnsupportedModelError("O observador TS com premissas não medidas exige D=0 neste perfil.")

    if has_symbolic:
        assert isinstance(ts_deriv, Mapping)
        state_bounds = _normalize_bounds_dict(ts_deriv.get("state_bounds"))
        external_bounds = _normalize_bounds_dict(ts_deriv.get("external_bounds"))
        if len(ts_obj.state_names) == n_states and all(nm in state_bounds for nm in ts_obj.state_names):
            state_var_names = list(ts_obj.state_names)
        elif len(state_bounds) == n_states:
            state_var_names = list(state_bounds.keys())
        else:
            raise ValidationError(
                message="state_bounds em provenance.ts_derivation incompatível com n_states.",
                parameters={"n_states": n_states, "state_bounds_keys": list(state_bounds.keys())},
            )

        all_domain_bounds = {**state_bounds, **external_bounds}

        A_parsed = _parse_expr_grid(ts_deriv["A_expr"], expected_shape=(n_states, n_states), name="A_expr")
        B_parsed = (
            _parse_expr_grid(ts_deriv["B_expr"], expected_shape=(n_states, n_inputs), name="B_expr")
            if "B_expr" in ts_deriv and ts_deriv["B_expr"] is not None
            else _matrix_to_expr_grid(plant_B[0])
        )
        C_parsed = (
            _parse_expr_grid(ts_deriv["C_expr"], expected_shape=(n_outputs, n_states), name="C_expr")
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
                        else (False if p_nm in unmeas_prem_set else bool(p_item.get("measured", True)))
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
            measured_tup, unmeasured_tup = _resolve_measured_indices((plant_C[0],), n_states, measured_indices)
            if any(j not in sensors for j in measured_tup):
                raise HypothesisViolatedError("O observador exige uma saída constante isolada para cada estado medido.")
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
            for row in B_unmeas_ast for cell in row
        ):
            raise UnsupportedModelError(
                message="A matriz B depende de premissas não medidas. A decomposição automática não limita a derivada de B(x)u.",
                next_step="Informe vértices manuais que incluam a variação de B(x)u no domínio de entrada.",
            )

        a_bar_tuple, b_bar_tuple, c_bar_tuple, axes = _measured_symbolic_plan(
            (A_meas_ast, B_meas_ast, C_meas_ast), sector_prems_clean,
            prem_expr_map, all_domain_bounds, max_verts_int,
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
                            phi_expr[a_row], dphi_table[(a_row, b_col)], b_nm,
                            all_domain_bounds, n_sample_points=n_samples_int,
                        )
                        j_a_min[a_row, b_col], j_a_max[a_row, b_col] = lo_v, hi_v
                        bounded_analytically &= analytic
                    for g_row in range(n_outputs):
                        lo_v, hi_v, analytic = _safe_derivative_extrema(
                            psi_expr[g_row], dpsi_table[(g_row, b_col)], b_nm,
                            all_domain_bounds, n_sample_points=n_samples_int,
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
            measured_tup, unmeasured_tup = _resolve_measured_indices(c_bar_tuple, n_states, measured_indices)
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
            S_res = np.array([np.vstack([da, dc]) for da, dc in zip(res_da, res_dc)], dtype=np.float64)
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
            S_res = np.array([np.vstack([da, dc]) for da, dc in zip(res_da, res_dc)], dtype=np.float64)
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


# ---------------------------------------------------------------------------
# Callbacks de Simulação Fiel Planta Não Linear / TS vs Observador Medido
# ---------------------------------------------------------------------------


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

    c_obs_list = spec.C_vertices if len(spec.C_vertices) == r_m else tuple(spec.C_vertices[0] for _ in range(r_m))
    b_obs_list = (
        (spec.B_vertices if len(spec.B_vertices) == r_m else tuple(spec.B_vertices[0] for _ in range(r_m)))
        if spec.B_vertices is not None
        else tuple(ts_obj.vertices[0]["B"] for _ in range(r_m))
    )

    # Mapa de recuperação de estados medidos x_j a partir de y (sem vazar x real não medido!)
    c0 = c_obs_list[0]
    sensor_map: dict[int, tuple[int, float]] = {}
    for j_m in spec.measured_indices:
        for gamma in range(n_outputs):
            if any(not np.allclose(cm[gamma, :], c0[gamma, :], atol=1e-12, rtol=0.0) for cm in c_obs_list[1:]):
                continue
            nz = [col for col in range(n_states) if abs(float(c0[gamma, col])) > 1e-12]
            if len(nz) == 1 and nz[0] == j_m:
                sensor_map[j_m] = (gamma, float(c0[gamma, j_m]))
                break

    ts_deriv = ts_obj.provenance.get("ts_derivation") if isinstance(ts_obj.provenance, Mapping) else None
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
            if len(ts_obj.state_names) == n_states and all(nm in state_bounds for nm in ts_obj.state_names)
            else list(state_bounds.keys())
        )
        all_domain_bounds = {**state_bounds, **external_bounds}
        lo_x = np.array([state_bounds[nm][0] for nm in state_var_names], dtype=np.float64)
        hi_x = np.array([state_bounds[nm][1] for nm in state_var_names], dtype=np.float64)
        ext_mid_env = {k: 0.5 * (v[0] + v[1]) for k, v in external_bounds.items()}

        A_parsed = _parse_expr_grid(ts_deriv["A_expr"], expected_shape=(n_states, n_states), name="A_expr")
        B_parsed = (
            _parse_expr_grid(ts_deriv["B_expr"], expected_shape=(n_states, n_inputs), name="B_expr")
            if "B_expr" in ts_deriv and ts_deriv["B_expr"] is not None
            else _matrix_to_expr_grid(ts_obj.vertices[0]["B"])
        )
        C_parsed = (
            _parse_expr_grid(ts_deriv["C_expr"], expected_shape=(n_outputs, n_states), name="C_expr")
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
                        else (False if p_nm in unmeas_prem_set else bool(p_item.get("measured", True)))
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
            raise ValidationError("A composição não dispõe de saídas isoladas para o agendamento medido.")
        allowed_frozen = _allowed_measured_symbols(
            state_var_names, spec.measured_indices, sector_prems_clean, external_bounds
        )

        A_meas_ast = [[split_additive_by_variables(c, allowed_frozen)[0] for c in row] for row in A_parsed]
        B_meas_ast = [[split_additive_by_variables(c, allowed_frozen)[0] for c in row] for row in B_parsed]
        C_meas_ast = [[split_additive_by_variables(c, allowed_frozen)[0] for c in row] for row in C_parsed]

        A_unmeas_state = [
            [
                substitute_variables(split_additive_by_variables(c, allowed_frozen)[1], prem_expr_map)
                if prem_expr_map
                else split_additive_by_variables(c, allowed_frozen)[1]
                for c in row
            ]
            for row in A_parsed
        ]
        B_unmeas_state = [
            [
                substitute_variables(split_additive_by_variables(c, allowed_frozen)[1], prem_expr_map)
                if prem_expr_map
                else split_additive_by_variables(c, allowed_frozen)[1]
                for c in row
            ]
            for row in B_parsed
        ]
        C_unmeas_state = [
            [
                substitute_variables(split_additive_by_variables(c, allowed_frozen)[1], prem_expr_map)
                if prem_expr_map
                else split_additive_by_variables(c, allowed_frozen)[1]
                for c in row
            ]
            for row in C_parsed
        ]

        phi_expr = _build_symbolic_vector_product(A_unmeas_state, state_var_names)
        psi_expr = _build_symbolic_vector_product(C_unmeas_state, state_var_names)
        b_unmeas_has_terms = any(not _is_zero_expr(c) for row in B_unmeas_state for c in row)

        if any(lo != hi for name, (lo, hi) in external_bounds.items()
               if name in _active_symbols(A_true_state, B_true_state, C_true_state)):
            raise UnsupportedModelError(
                "A simulação não recebe séries de premissas externas variáveis."
            )
        _, _, _, active_prems = _measured_symbolic_plan(
            (A_meas_ast, B_meas_ast, C_meas_ast), sector_prems_clean,
            prem_expr_map, all_domain_bounds, r_m,
        )
        if (1 << len(active_prems)) != r_m:
            raise ValidationError("A base medida e seus pesos têm cardinalidades incompatíveis.")

        def _reconstruct_tilde_x_sym(y_val: np.ndarray, x_hat: np.ndarray) -> np.ndarray:
            xt = x_hat.copy()
            for j_m, (g_row, c_gj) in sensor_map.items():
                xt[j_m] = float(y_val[g_row]) / c_gj
            return np.clip(xt, lo_x, hi_x)

        def _measured_premise_sym(y_val: np.ndarray, x_hat: np.ndarray, _u_val: np.ndarray | None = None) -> np.ndarray:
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
            env_raw = {**ext_mid_env, **{state_var_names[i]: float(x_cur[i]) for i in range(n_states)}}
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
            env_raw = {**ext_mid_env, **{state_var_names[i]: float(x_cur[i]) for i in range(n_states)}}
            try:
                C_x = _eval_expr_grid_scalar(C_true_state, env_raw)
            except ValidationError:
                C_x = _eval_expr_grid_scalar(C_true_state, env_p)
            return C_x @ x_cur

        def _obs_nonlinearity_sym(tilde_x: np.ndarray, u_val: np.ndarray | None = None) -> np.ndarray:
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

        def _obs_output_nonlinearity_sym(tilde_x: np.ndarray, _u_val: np.ndarray | None = None) -> np.ndarray:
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
    plant_A_vo = spec.plant_A_vertices if spec.plant_A_vertices is not None else tuple(v["A"] for v in ts_obj.vertices)
    plant_B_vo = spec.plant_B_vertices if spec.plant_B_vertices is not None else tuple(v["B"] for v in ts_obj.vertices)
    plant_C_vo = spec.plant_C_vertices if spec.plant_C_vertices is not None else tuple(v["C"] for v in ts_obj.vertices)
    n_plant_rules = len(plant_A_vo)

    dom_state_bounds = _normalize_bounds_dict(
        ts_obj.domain.get("state_bounds", ts_obj.domain.get("bounds"))
        if isinstance(ts_obj.domain, Mapping)
        else None
    )
    lo_vo = np.array(
        [dom_state_bounds[nm][0] if nm in dom_state_bounds else -np.inf for nm in ts_obj.state_names],
        dtype=np.float64,
    )
    hi_vo = np.array(
        [dom_state_bounds[nm][1] if nm in dom_state_bounds else np.inf for nm in ts_obj.state_names],
        dtype=np.float64,
    )
    dom_all_bounds = _normalize_bounds_dict(ts_obj.domain.get("bounds") if isinstance(ts_obj.domain, Mapping) else None)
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

    def _measured_premise_vo(y_val: np.ndarray, x_hat: np.ndarray, _u_val: np.ndarray | None = None) -> np.ndarray:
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
        A_p = sum((float(w_p[r]) * plant_A_vo[r] for r in range(n_plant_rules)), np.zeros((n_states, n_states)))
        dx = A_p @ x_cur
        if u_val is not None:
            B_p = sum((float(w_p[r]) * plant_B_vo[r] for r in range(n_plant_rules)), np.zeros((n_states, n_inputs)))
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
        C_p = sum((float(w_p[r]) * plant_C_vo[r] for r in range(n_plant_rules)), np.zeros((n_outputs, n_states)))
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

        A_full_hat: np.ndarray = sum((float(w_hat[r]) * plant_A_vo[r] for r in range(n_plant_rules)), np.zeros((n_states, n_states)))
        A_meas_hat: np.ndarray = sum((float(w_m[i]) * spec.A_vertices[i] for i in range(r_m)), np.zeros((n_states, n_states)))
        phi_val = (A_full_hat - A_meas_hat) @ tilde_x
        if u_val is not None:
            B_full_hat: np.ndarray = sum(
                (float(w_hat[r]) * plant_B_vo[r] for r in range(n_plant_rules)), np.zeros((n_states, n_inputs))
            )
            B_meas_hat: np.ndarray = sum((float(w_m[i]) * b_obs_list[i] for i in range(r_m)), np.zeros((n_states, n_inputs)))
            phi_val = phi_val + (B_full_hat - B_meas_hat) @ u_val
        return phi_val

    def _obs_output_nonlinearity_vo(tilde_x: np.ndarray, _u_val: np.ndarray | None = None) -> np.ndarray:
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
            (float(w_hat[r]) * plant_C_vo[r] for r in range(n_plant_rules)), np.zeros((n_outputs, n_states))
        )
        C_meas_hat = sum((float(w_m[i]) * c_obs_list[i] for i in range(r_m)), np.zeros((n_outputs, n_states)))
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
        if param.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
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
                "actual_count": len(observer_gains_L) if isinstance(observer_gains_L, Sequence) else None,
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
            raise ValidationError(f"B_vertices[0] deve ter {n} linhas, recebido {b_first.shape[0]}.")
        m_inputs = b_first.shape[1]
        b_parsed = [b_first] + [
            _coerce_finite_matrix(effective_b_in[idx], name=f"B_vertices[{idx}]", expected_shape=(n, m_inputs))
            for idx in range(1, len(effective_b_in))
        ]
        b_list = tuple(b_parsed[0] for _ in range(r)) if len(b_parsed) == 1 and r > 1 else tuple(b_parsed)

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
        out_nl_arity = _count_positional_args(output_nonlinearity_fn) if output_nonlinearity_fn is not None else 0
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


__all__ = [
    "SUPPORTED_TS_OBSERVER_METHODS",
    "TSUnmeasuredObserverSpec",
    "build_dmvt_nonlinearity_spec",
    "build_gradient_factorization_spec",
    "build_ts_observer_simulation_callbacks",
    "derive_ts_unmeasured_observer_spec",
    "simulate_ts_unmeasured_observer",
]
