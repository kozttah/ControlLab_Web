"""Conversão explícita de modelos TS/PDC para o perfil executável opt-in PathView."""

from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from control_lab.core.controllers import (
    PDCController,
)
from control_lab.core.models import TSStateSpace
from control_lab.core.tensors import (
    validate_non_empty_str,
)
from control_lab.diagnostics import (
    DimensionMismatchError,
    HypothesisViolatedError,
    SchemaUnsupportedError,
    UnsupportedModelError,
    ValidationError,
    ensure_json_finite,
)
from control_lab.fuzzy.symbolic_qlpv import evaluate_scalar, parse_expression
from control_lab.io.pvm_official import (
    PATHVIEW_COMMIT,
)
from control_lab.io.ts_derivation import emit_python_membership

from ._pvm_common import (
    _SIM_SETTINGS_REQUIRED_KEYS,
    _TS_PDC_ADAPTER_PROFILE,
    DEFAULT_PVM_TIMESTAMP,
    PATHVIEW_SPEC_VERSION,
    _build_simulation_settings,
    _coerce_numeric_input,
    _format_np_array_code,
    _is_real_number,
    _port,
    _resolve_initial_state,
)
from ._pvm_inspection import (
    validate_pvm_structure,
)

_TS_PDC_CALLBACKS = """\
def _pdc_values(x):
    if not np.all(np.isfinite(x)) or np.any(x < PDC_BOUNDS[:, 0]) or np.any(x > PDC_BOUNDS[:, 1]):
        raise ValueError("Estado fora do domínio declarado da receita TS/PDC.")
    h = default_h_fn(x)
    u = PDC_SIGN * (np.tensordot(h, PDC_K, axes=1) @ x)
    return h, u


def pdc_rhs(x, _input, _time):
    h, u = _pdc_values(x)
    return h @ (PDC_A @ x + PDC_B @ u)


def pdc_signals(*state):
    x = np.asarray(state, dtype=float)
    h, u = _pdc_values(x)
    y = h @ (PDC_C @ x + PDC_D @ u)
    return np.concatenate((u, y))
"""


_TS_PDC_CALLBACKS_FF = """\
def pdc_ref(t):
    return PDC_REF if float(t) >= PDC_REF_STEP_TIME else np.zeros_like(PDC_REF)


def _pdc_values(x, r):
    if not np.all(np.isfinite(x)) or np.any(x < PDC_BOUNDS[:, 0]) or np.any(x > PDC_BOUNDS[:, 1]):
        raise ValueError("Estado fora do domínio declarado da receita TS/PDC.")
    h = default_h_fn(x)
    u = PDC_SIGN * (np.tensordot(h, PDC_K, axes=1) @ x) + PDC_NBAR @ r
    return h, u


def pdc_rhs(x, _input, _time):
    r = pdc_ref(_time)
    h, u = _pdc_values(x, r)
    return h @ (PDC_A @ x + PDC_B @ u)


def pdc_signals(*args):
    x = np.asarray(args[:PDC_NX], dtype=float)
    r = np.asarray(args[PDC_NX:], dtype=float)
    h, u = _pdc_values(x, r)
    y = h @ (PDC_C @ x + PDC_D @ u)
    return np.concatenate((u, y))
"""


_TS_PDC_CALLBACKS_INTEGRAL = """\
def pdc_ref(t):
    return PDC_REF if float(t) >= PDC_REF_STEP_TIME else np.zeros_like(PDC_REF)


def _pdc_values(x_aug, r):
    x = x_aug[:PDC_NX]
    xi = x_aug[PDC_NX:]
    if not np.all(np.isfinite(x_aug)) or np.any(x < PDC_BOUNDS[:, 0]) or np.any(x > PDC_BOUNDS[:, 1]):
        raise ValueError("Estado fora do domínio declarado da receita TS/PDC.")
    h = default_h_fn(x)
    u = (
        PDC_SIGN * (np.tensordot(h, PDC_K, axes=1) @ x + np.tensordot(h, PDC_KI, axes=1) @ xi)
        + PDC_NBAR @ r
    )
    return h, u


def pdc_rhs(x_aug, _input, _time):
    r = pdc_ref(_time)
    x = x_aug[:PDC_NX]
    h, u = _pdc_values(x_aug, r)
    dx = h @ (PDC_A @ x + PDC_B @ u)
    y = h @ (PDC_C @ x + PDC_D @ u)
    return np.concatenate((dx, r - y))


def pdc_signals(*args):
    x_aug = np.asarray(args[:PDC_NAUG], dtype=float)
    r = np.asarray(args[PDC_NAUG:], dtype=float)
    x = x_aug[:PDC_NX]
    h, u = _pdc_values(x_aug, r)
    y = h @ (PDC_C @ x + PDC_D @ u)
    return np.concatenate((u, y))
"""


_TS_PDC_DISCRETE_CALLBACKS = """\
def _pdc_values(x):
    if not np.all(np.isfinite(x)) or np.any(x < PDC_BOUNDS[:, 0]) or np.any(x > PDC_BOUNDS[:, 1]):
        raise ValueError("Estado fora do domínio declarado da receita TS/PDC.")
    h = default_h_fn(x)
    u = PDC_SIGN * (np.tensordot(h, PDC_K, axes=1) @ x)
    return h, u


def pdc_step(*delta_state):
    x = np.asarray(delta_state, dtype=float) + PDC_X0
    h, u = _pdc_values(x)
    x_next = h @ (PDC_A @ x + PDC_B @ u)
    return x_next - PDC_X0


def pdc_signals(*delta_state):
    x = np.asarray(delta_state, dtype=float) + PDC_X0
    h, u = _pdc_values(x)
    y = h @ (PDC_C @ x + PDC_D @ u)
    return np.concatenate((x, u, y))
"""


_TS_PDC_DISCRETE_CALLBACKS_FF = """\
def _pdc_values(x, r):
    if not np.all(np.isfinite(x)) or np.any(x < PDC_BOUNDS[:, 0]) or np.any(x > PDC_BOUNDS[:, 1]):
        raise ValueError("Estado fora do domínio declarado da receita TS/PDC.")
    h = default_h_fn(x)
    u = PDC_SIGN * (np.tensordot(h, PDC_K, axes=1) @ x) + PDC_NBAR @ r
    return h, u


def pdc_step(*args):
    x = np.asarray(args[:PDC_NX], dtype=float) + PDC_X0
    r = np.asarray(args[PDC_NX:], dtype=float)
    h, u = _pdc_values(x, r)
    x_next = h @ (PDC_A @ x + PDC_B @ u)
    return x_next - PDC_X0


def pdc_signals(*args):
    x = np.asarray(args[:PDC_NX], dtype=float) + PDC_X0
    r = np.asarray(args[PDC_NX:], dtype=float)
    h, u = _pdc_values(x, r)
    y = h @ (PDC_C @ x + PDC_D @ u)
    return np.concatenate((x, u, y))
"""


_TS_PDC_DISCRETE_CALLBACKS_INTEGRAL = """\
def _pdc_values(x_aug, r):
    x = x_aug[:PDC_NX]
    xi = x_aug[PDC_NX:]
    if not np.all(np.isfinite(x_aug)) or np.any(x < PDC_BOUNDS[:, 0]) or np.any(x > PDC_BOUNDS[:, 1]):
        raise ValueError("Estado fora do domínio declarado da receita TS/PDC.")
    h = default_h_fn(x)
    u = (
        PDC_SIGN * (np.tensordot(h, PDC_K, axes=1) @ x + np.tensordot(h, PDC_KI, axes=1) @ xi)
        + PDC_NBAR @ r
    )
    return h, u


def pdc_step(*args):
    x_aug = np.asarray(args[:PDC_NAUG], dtype=float) + PDC_X0
    r = np.asarray(args[PDC_NAUG:], dtype=float)
    x = x_aug[:PDC_NX]
    xi = x_aug[PDC_NX:]
    h, u = _pdc_values(x_aug, r)
    x_next = h @ (PDC_A @ x + PDC_B @ u)
    y = h @ (PDC_C @ x + PDC_D @ u)
    xi_next = xi + PDC_DT * (r - y)
    return np.concatenate((x_next, xi_next)) - PDC_X0


def pdc_signals(*args):
    x_aug = np.asarray(args[:PDC_NAUG], dtype=float) + PDC_X0
    r = np.asarray(args[PDC_NAUG:], dtype=float)
    x = x_aug[:PDC_NX]
    h, u = _pdc_values(x_aug, r)
    y = h @ (PDC_C @ x + PDC_D @ u)
    return np.concatenate((x_aug, u, y))
"""


_TS_PDC_TRACKING_KEYS = frozenset(
    {
        "tracking_mode",
        "reference",
        "reference_step_time",
        "feedforward_gain",
        "N_bar",
        "integral_gains",
        "integral_gain",
        "integral_initial_state",
    }
)


def _validate_pdc_state_bounds(plant: TSStateSpace, x0: list[float]) -> np.ndarray:
    """Validate finite non-degenerate state bounds and ensure x0 lies inside the domain."""
    domain = plant.domain
    state_bounds = domain.get("state_bounds", domain["bounds"])
    if not isinstance(state_bounds, Mapping) or not set(plant.state_names) <= state_bounds.keys():
        raise ValidationError("A receita TS/PDC deve declarar limites para cada estado.")
    bounds = _coerce_numeric_input(
        [state_bounds[n] for n in plant.state_names], ndim=2, name="domain.state_bounds"
    )
    if bounds.shape != (plant.n_states, 2) or np.any(bounds[:, 0] >= bounds[:, 1]):
        raise ValidationError(
            "Cada estado requer um intervalo de operação finito e não degenerado."
        )
    if np.any(x0 < bounds[:, 0]) or np.any(x0 > bounds[:, 1]):
        raise HypothesisViolatedError(
            "Condição inicial fora do domínio de estados da receita TS/PDC."
        )
    return bounds


def _validate_pdc_sector_recipe(plant: TSStateSpace, x0: list[float]) -> np.ndarray:
    """Check the recorded sector domain and correspondence of the rules to the vertices."""
    spec = plant.membership_spec
    if spec["version"] != PATHVIEW_SPEC_VERSION:
        raise SchemaUnsupportedError(
            "A receita setorial TS/PDC exige membership_spec.version='1.0.0'."
        )
    names = spec["premise_variables"]
    premises = spec.get("sector_premises")
    if (
        not isinstance(premises, list)
        or not all(isinstance(p, Mapping) for p in premises)
        or [p.get("name") for p in premises] != names
        or len(set(names)) != len(names)
        or not spec["sum_to_one_domain"]
    ):
        raise ValidationError(
            "Receita setorial deve declarar premissas ordenadas e partição de unidade."
        )

    bounds = _validate_pdc_state_bounds(plant, x0)

    env = dict(zip(plant.state_names, x0))
    for premise in premises:
        expression = parse_expression(premise.get("expression"))
        if (
            premise.get("measured") is not True
            or not set(expression.active_variables) <= env.keys()
        ):
            raise UnsupportedModelError(
                "O perfil TS/PDC exige premissas medidas dependentes apenas dos estados."
            )
        lo, hi = premise.get("min"), premise.get("max")
        if not _is_real_number(lo) or not _is_real_number(hi):
            raise ValidationError("A receita setorial requer limites finitos para cada premissa.")
        span = float(hi) - float(lo)
        if not math.isfinite(span) or span <= 1e-12:
            raise ValidationError("Intervalo inválido para uma premissa da receita setorial.")
        value = evaluate_scalar(expression, env)
        margin = 32 * np.finfo(float).eps * max(1, abs(lo), abs(hi))
        if value < lo - margin or value > hi + margin:
            raise HypothesisViolatedError(
                "Condição inicial produz premissas fora do domínio setorial."
            )

    functions = spec.get("functions", [])
    vertices = plant.vertices
    if len(functions) != len(vertices) or len(vertices) != 2 ** len(premises):
        raise ValidationError("A receita setorial exige uma regra para cada canto e vértice.")
    observed = set()
    for function, vertex in zip(functions, vertices):
        bits = function.get("bits") if isinstance(function, Mapping) else None
        if (
            not isinstance(bits, list)
            or len(bits) != len(premises)
            or any(type(b) is not int or b not in (0, 1) for b in bits)
            or function.get("vertex_id") != vertex["vertex_id"]
            or tuple(bits) in observed
        ):
            raise ValidationError(
                "Cantos da receita setorial devem corresponder aos vértices na ordem declarada."
            )
        observed.add(tuple(bits))
    return bounds


def _validate_pdc_tpmt_recipe(plant: TSStateSpace, x0: list[float]) -> np.ndarray:
    """Validate stored TPMT grids, convex weighting tables, state-only premises, and rule indices."""
    spec = plant.membership_spec
    if spec["version"] != PATHVIEW_SPEC_VERSION:
        raise SchemaUnsupportedError("A receita TPMT TS/PDC exige membership_spec.version='1.0.0'.")
    names = spec["premise_variables"]
    axes = spec.get("tpmt_axes")
    if (
        not isinstance(axes, list)
        or not axes
        or not all(isinstance(a, Mapping) for a in axes)
        or [a.get("variable") for a in axes] != names
        or len(set(names)) != len(names)
        or not spec["sum_to_one_domain"]
    ):
        raise ValidationError(
            "Receita TPMT deve declarar tpmt_axes ordenados e partição de unidade."
        )

    bounds = _validate_pdc_state_bounds(plant, x0)
    env = dict(zip(plant.state_names, x0))
    axis_ranks: list[int] = []
    for axis in axes:
        expression = parse_expression(axis.get("expression", axis.get("variable")))
        if not set(expression.active_variables) <= env.keys():
            raise UnsupportedModelError(
                "O perfil TS/PDC exige premissas medidas dependentes apenas dos estados."
            )
        grid = _coerce_numeric_input(axis.get("grid"), ndim=1, name="tpmt_axes.grid")
        if grid.size < 2 or not np.all(np.diff(grid) > 0.0):
            raise ValidationError("Grade TPMT deve conter >= 2 pontos estritamente crescentes.")
        table = _coerce_numeric_input(
            axis.get("weights_table"), ndim=2, name="tpmt_axes.weights_table"
        )
        if table.shape[0] != grid.size or table.shape[1] < 1:
            raise ValidationError("weights_table TPMT incompatível com o tamanho da grade.")
        if (
            float(np.min(table)) < -1e-9
            or float(np.max(np.abs(np.sum(table, axis=1) - 1.0))) > 1e-6
        ):
            raise HypothesisViolatedError(
                "Pesos TPMT violam não-negatividade ou partição de unidade (SN-NN)."
            )
        if "bounds" in axis and axis["bounds"] is not None:
            ax_bounds = _coerce_numeric_input(axis["bounds"], ndim=1, name="tpmt_axes.bounds")
            if (
                ax_bounds.shape != (2,)
                or ax_bounds[0] >= ax_bounds[1]
                or abs(float(ax_bounds[0]) - float(grid[0])) > 1e-9
                or abs(float(ax_bounds[1]) - float(grid[-1])) > 1e-9
            ):
                raise ValidationError("Limites declarados do eixo TPMT divergem da grade.")
        value = evaluate_scalar(expression, env)
        lo, hi = float(grid[0]), float(grid[-1])
        margin = 32 * np.finfo(float).eps * max(1.0, abs(lo), abs(hi))
        if value < lo - margin or value > hi + margin:
            raise HypothesisViolatedError("Condição inicial produz premissas fora do domínio TPMT.")
        axis_ranks.append(int(table.shape[1]))

    functions = spec.get("functions", [])
    vertices = plant.vertices
    if len(functions) != len(vertices) or len(vertices) != math.prod(axis_ranks):
        raise ValidationError("A receita TPMT exige correspondência exata entre regras e vértices.")
    observed: set[tuple[int, ...]] = set()
    for function, vertex in zip(functions, vertices):
        indices = function.get("axis_basis_indices") if isinstance(function, Mapping) else None
        if (
            not isinstance(indices, list)
            or len(indices) != len(axes)
            or any(
                type(idx) is not int or idx < 0 or idx >= axis_ranks[d]
                for d, idx in enumerate(indices)
            )
            or function.get("vertex_id") != vertex["vertex_id"]
            or tuple(indices) in observed
        ):
            raise ValidationError(
                "Índices de base TPMT devem corresponder aos vértices na ordem declarada."
            )
        observed.add(tuple(indices))
    return bounds


def _validate_pdc_femt_recipe(plant: TSStateSpace, x0: list[float]) -> np.ndarray:
    """Validate stored FEMT mesh (Kuhn or Delaunay), convex nodal weights, and x0 convex hull."""
    spec = plant.membership_spec
    if spec["version"] != PATHVIEW_SPEC_VERSION:
        raise SchemaUnsupportedError("A receita FEMT TS/PDC exige membership_spec.version='1.0.0'.")
    names = spec["premise_variables"]
    mesh = spec.get("femt_mesh")
    if not isinstance(mesh, Mapping) or not spec["sum_to_one_domain"]:
        raise ValidationError("Receita FEMT deve declarar femt_mesh e partição de unidade.")
    mesh_kind = mesh.get("mesh_kind")
    if mesh_kind not in ("kuhn_delaunay", "delaunay"):
        raise ValidationError(f"Tipo de malha FEMT não suportado: {mesh_kind!r}.")
    variables = mesh.get("variables")
    if (
        not isinstance(variables, list)
        or not variables
        or variables != names
        or len(set(names)) != len(names)
    ):
        raise ValidationError("Variáveis da malha FEMT devem coincidir com premise_variables.")

    bounds = _validate_pdc_state_bounds(plant, x0)
    env = dict(zip(plant.state_names, x0))
    p0_vals: list[float] = []
    for var in variables:
        expression = parse_expression(var)
        if not set(expression.active_variables) <= env.keys():
            raise UnsupportedModelError(
                "O perfil TS/PDC exige premissas medidas dependentes apenas dos estados."
            )
        p0_vals.append(evaluate_scalar(expression, env))
    p0 = np.asarray(p0_vals, dtype=float)
    d_dim = len(variables)

    mesh_bounds = _coerce_numeric_input(mesh.get("bounds"), ndim=2, name="femt_mesh.bounds")
    if mesh_bounds.shape != (d_dim, 2) or np.any(mesh_bounds[:, 0] >= mesh_bounds[:, 1]):
        raise ValidationError("Limites da malha FEMT inválidos ou degenerados.")
    margin = (
        32
        * np.finfo(float).eps
        * np.maximum(1.0, np.maximum(np.abs(mesh_bounds[:, 0]), np.abs(mesh_bounds[:, 1])))
    )
    if np.any(p0 < mesh_bounds[:, 0] - margin) or np.any(p0 > mesh_bounds[:, 1] + margin):
        raise HypothesisViolatedError("Condição inicial produz premissas fora do domínio FEMT.")

    nodal = _coerce_numeric_input(mesh.get("nodal_weights"), ndim=2, name="femt_mesh.nodal_weights")
    if nodal.shape[0] < 2 or nodal.shape[1] != plant.n_vertices:
        raise ValidationError("nodal_weights FEMT incompatível com o número de vértices.")
    if float(np.min(nodal)) < -1e-9 or float(np.max(np.abs(np.sum(nodal, axis=1) - 1.0))) > 1e-6:
        raise HypothesisViolatedError(
            "Pesos nodais FEMT violam não-negatividade ou partição de unidade."
        )

    functions = spec.get("functions", [])
    vertices = plant.vertices
    if len(functions) != len(vertices) or any(
        not isinstance(fn, Mapping) or fn.get("vertex_id") != v["vertex_id"]
        for fn, v in zip(functions, vertices)
    ):
        raise ValidationError("Regras FEMT devem corresponder aos vértices na ordem declarada.")

    if mesh_kind == "kuhn_delaunay":
        axes_grids = mesh.get("axes_grids")
        if not isinstance(axes_grids, list) or len(axes_grids) != d_dim:
            raise ValidationError("Malha kuhn_delaunay exige axes_grids com um vetor por eixo.")
        grid_sizes: list[int] = []
        for idx, raw_g in enumerate(axes_grids):
            grid = _coerce_numeric_input(raw_g, ndim=1, name=f"femt_mesh.axes_grids[{idx}]")
            if grid.size < 2 or not np.all(np.diff(grid) > 0.0):
                raise ValidationError(
                    "axes_grids FEMT deve ser estritamente crescente (>= 2 pontos)."
                )
            if (
                abs(float(grid[0]) - float(mesh_bounds[idx, 0])) > 1e-9
                or abs(float(grid[-1]) - float(mesh_bounds[idx, 1])) > 1e-9
            ):
                raise ValidationError("Extremos de axes_grids FEMT divergem de femt_mesh.bounds.")
            grid_sizes.append(int(grid.size))
        if math.prod(grid_sizes) != nodal.shape[0]:
            raise ValidationError(
                "Produto das grades FEMT difere do número de nós em nodal_weights."
            )
    else:
        nodes = _coerce_numeric_input(mesh.get("nodes"), ndim=2, name="femt_mesh.nodes")
        if nodes.shape != (nodal.shape[0], d_dim):
            raise ValidationError(
                "femt_mesh.nodes tem shape incompatível com nodal_weights e variáveis."
            )
        raw_simplices = mesh.get("simplices")
        if not isinstance(raw_simplices, list) or not raw_simplices:
            raise ValidationError("Malha Delaunay FEMT exige lista não vazia de simplices.")
        simplices_arr = np.asarray(raw_simplices)
        if (
            simplices_arr.ndim != 2
            or simplices_arr.shape[1] != d_dim + 1
            or not np.issubdtype(simplices_arr.dtype, np.integer)
            or int(np.min(simplices_arr)) < 0
            or int(np.max(simplices_arr)) >= nodes.shape[0]
        ):
            raise ValidationError(
                "femt_mesh.simplices contém índices inválidos ou shape incompatível."
            )
        if d_dim == 1:
            n_lo, n_hi = float(np.min(nodes[:, 0])), float(np.max(nodes[:, 0]))
            if p0[0] < n_lo - float(margin[0]) or p0[0] > n_hi + float(margin[0]):
                raise HypothesisViolatedError(
                    "Condição inicial fora do fecho convexo da triangulação FEMT."
                )
        else:
            inside = False
            for indices in simplices_arr:
                verts = nodes[indices]
                try:
                    tail = np.linalg.solve((verts[1:] - verts[0]).T, p0 - verts[0])
                except np.linalg.LinAlgError:
                    continue
                bary = np.r_[1.0 - tail.sum(), tail]
                if float(np.min(bary)) >= -1e-10 and abs(float(np.sum(bary)) - 1.0) <= 1e-9:
                    inside = True
                    break
            if not inside:
                raise HypothesisViolatedError(
                    "Condição inicial fora do fecho convexo da triangulação FEMT."
                )
    return bounds


def _validate_pdc_recipe(plant: TSStateSpace, x0: list[float]) -> tuple[np.ndarray, str]:
    """Validate any supported TS/PDC derived recipe (sector, TPMT, or FEMT)."""
    kind = plant.membership_spec.get("representation_kind")
    if kind == "sector_nonlinearity":
        return _validate_pdc_sector_recipe(plant, x0), "sector_nonlinearity"
    if kind == "tpmt_interpolated":
        return _validate_pdc_tpmt_recipe(plant, x0), "tpmt_interpolated"
    if kind == "femt_simplicial":
        return _validate_pdc_femt_recipe(plant, x0), "femt_simplicial"
    raise UnsupportedModelError(
        f"O perfil TS/PDC do PathView aceita receitas sector_nonlinearity, tpmt_interpolated e "
        f"femt_simplicial; recebido {kind!r}. Use o script PathSim para outras receitas."
    )


def _parse_pdc_tracking(
    plant: TSStateSpace,
    controller: PDCController,
    sc: Mapping[str, Any],
) -> dict[str, Any]:
    """Parse and validate optional constant/step tracking configuration for TS/PDC."""
    raw_mode = sc.get("tracking_mode")
    if raw_mode is not None and (
        not isinstance(raw_mode, str) or raw_mode not in {"regulation", "feedforward", "integral"}
    ):
        raise ValidationError(
            f"tracking_mode inválido: {raw_mode!r}. Use 'regulation', 'feedforward' ou 'integral'."
        )

    if "feedforward_gain" in sc and "N_bar" in sc:
        raise ValidationError("Informe feedforward_gain ou N_bar, sem duplicar ambos.")
    if "integral_gains" in sc and "integral_gain" in sc:
        raise ValidationError("Informe integral_gains ou integral_gain, sem duplicar ambos.")

    raw_ref = sc.get("reference")
    raw_ff = sc.get("feedforward_gain", sc.get("N_bar"))
    raw_ki = sc.get("integral_gains", sc.get("integral_gain"))
    raw_step_time = sc.get("reference_step_time")
    raw_xi0 = sc.get("integral_initial_state")

    has_any_tracking = any(v is not None for v in (raw_ref, raw_ff, raw_ki, raw_step_time, raw_xi0))
    if raw_mode == "regulation":
        if has_any_tracking:
            raise ValidationError(
                "tracking_mode='regulation' não pode ser combinado com parâmetros de rastreamento."
            )
        return {
            "mode": "regulation",
            "reference": None,
            "step_time": 0.0,
            "N_bar": None,
            "K_i_int": None,
            "xi0": None,
        }
    if not has_any_tracking and raw_mode is None:
        return {
            "mode": "regulation",
            "reference": None,
            "step_time": 0.0,
            "N_bar": None,
            "K_i_int": None,
            "xi0": None,
        }

    # Parse reference vector and step_time
    step_time = 0.0
    if raw_step_time is not None:
        if (
            not _is_real_number(raw_step_time)
            or not math.isfinite(float(raw_step_time))
            or float(raw_step_time) < 0.0
        ):
            raise ValidationError("reference_step_time deve ser número real finito >= 0.")
        step_time = float(raw_step_time)

    ref_vec: np.ndarray | None = None
    if raw_ref is not None:
        if isinstance(raw_ref, Mapping):
            ref_type = raw_ref.get("type", "step")
            if ref_type not in {"constant", "step"}:
                raise UnsupportedModelError(
                    f"Rastreamento TS/PDC suporta apenas referência 'constant' ou 'step', recebido {ref_type!r}."
                )
            if "value" not in raw_ref or raw_ref["value"] is None:
                raise ValidationError("scenario.reference como objeto exige campo 'value' finito.")
            if "step_time" in raw_ref and raw_ref["step_time"] is not None:
                st_in = raw_ref["step_time"]
                if (
                    not _is_real_number(st_in)
                    or not math.isfinite(float(st_in))
                    or float(st_in) < 0.0
                ):
                    raise ValidationError(
                        "scenario.reference.step_time deve ser número real finito >= 0."
                    )
                if raw_step_time is not None and abs(float(st_in) - step_time) > 1e-12:
                    raise ValidationError(
                        "reference_step_time difere de scenario.reference.step_time."
                    )
                step_time = float(st_in)
            val_raw = raw_ref["value"]
            if _is_real_number(val_raw):
                ref_vec = np.array([float(val_raw)], dtype=np.float64)
            else:
                ref_vec = _coerce_numeric_input(val_raw, name="scenario.reference.value").reshape(
                    -1
                )
        elif _is_real_number(raw_ref):
            ref_vec = np.array([float(raw_ref)], dtype=np.float64)
        else:
            ref_vec = _coerce_numeric_input(raw_ref, name="scenario.reference").reshape(-1)
        if ref_vec is None or ref_vec.size < 1:
            raise ValidationError("Vetor de referência não pode ser vazio.")

    # Resolve tracking mode
    if raw_mode == "integral" or raw_ki is not None or raw_xi0 is not None:
        mode = "integral"
    else:
        mode = "feedforward"

    m, p, n_rules = plant.n_inputs, plant.n_outputs, plant.n_vertices

    if mode == "integral":
        if raw_ki is None:
            raise ValidationError(
                "tracking_mode='integral' exige integral_gains (ou integral_gain) explícito."
            )
        if ref_vec is None:
            raise ValidationError("tracking_mode='integral' exige vetor 'reference' explícito.")
        if ref_vec.shape != (p,):
            raise DimensionMismatchError(
                f"Referência em modo integral deve ter comprimento {p} (n_outputs), recebido {ref_vec.shape}."
            )
        ki_arr = _coerce_numeric_input(raw_ki, name="scenario.integral_gains")
        if ki_arr.ndim == 2:
            if ki_arr.shape != (m, p):
                raise DimensionMismatchError(
                    f"integral_gain deve ter shape ({m}, {p}), recebido {ki_arr.shape}."
                )
            ki_stack = np.broadcast_to(ki_arr[None, :, :], (n_rules, m, p)).copy()
        elif ki_arr.ndim == 3:
            if ki_arr.shape != (n_rules, m, p):
                raise DimensionMismatchError(
                    f"integral_gains deve ter shape ({n_rules}, {m}, {p}), recebido {ki_arr.shape}."
                )
            ki_stack = ki_arr.copy()
        else:
            raise DimensionMismatchError(
                f"integral_gains deve ser 2D ({m}, {p}) ou 3D ({n_rules}, {m}, {p}), recebido ndim={ki_arr.ndim}."
            )

        if raw_ff is not None:
            n_bar = _coerce_numeric_input(raw_ff, ndim=2, name="scenario.feedforward_gain")
            if n_bar.shape != (m, p):
                raise DimensionMismatchError(
                    f"feedforward_gain em modo integral deve ter shape ({m}, {p}), recebido {n_bar.shape}."
                )
        elif controller.reference_matrix is not None:
            n_bar = np.asarray(controller.reference_matrix, dtype=np.float64)
            if n_bar.shape != (m, p):
                raise DimensionMismatchError(
                    f"controller.reference_map tem shape {n_bar.shape}, esperado ({m}, {p})."
                )
        else:
            n_bar = np.zeros((m, p), dtype=np.float64)

        if raw_xi0 is not None:
            xi0 = _coerce_numeric_input(raw_xi0, name="scenario.integral_initial_state").reshape(-1)
            if xi0.shape != (p,):
                raise DimensionMismatchError(
                    f"integral_initial_state deve ter comprimento {p}, recebido {xi0.shape}."
                )
        else:
            xi0 = np.zeros((p,), dtype=np.float64)

        return {
            "mode": "integral",
            "reference": ref_vec,
            "step_time": step_time,
            "N_bar": n_bar,
            "K_i_int": ki_stack,
            "xi0": xi0,
        }

    # Feedforward mode
    if ref_vec is None:
        raise ValidationError("Rastreamento por pré-compensação exige vetor 'reference' explícito.")
    if raw_ff is not None:
        n_bar = _coerce_numeric_input(raw_ff, ndim=2, name="scenario.feedforward_gain")
    elif controller.reference_matrix is not None:
        n_bar = np.asarray(controller.reference_matrix, dtype=np.float64)
    else:
        raise ValidationError(
            "Rastreamento por pré-compensação exige feedforward_gain/N_bar explícito ou controller.reference_map."
        )
    if n_bar.shape != (m, ref_vec.size):
        raise DimensionMismatchError(
            f"feedforward_gain/N_bar deve ter shape ({m}, {ref_vec.size}), recebido {n_bar.shape}."
        )
    return {
        "mode": "feedforward",
        "reference": ref_vec,
        "step_time": step_time,
        "N_bar": n_bar,
        "K_i_int": None,
        "xi0": None,
    }


def _make_ts_pdc_pvm(plant, controller, scenario, created_at, modified_at, name) -> dict[str, Any]:
    if not isinstance(plant, TSStateSpace) or not isinstance(controller, PDCController):
        raise UnsupportedModelError("runtime_profile='ts_pdc' exige TSStateSpace e PDCController.")
    controller.validate_against_ts_model(plant)
    if plant.kind != "ts_measured":
        raise UnsupportedModelError(
            "O perfil TS/PDC do PathView exige modelo com premissas medidas (kind='ts_measured')."
        )
    is_discrete = plant.dt is not None
    dt_val: float | None = None
    if is_discrete:
        assert plant.dt is not None
        dt_val = float(plant.dt)
        if not math.isfinite(dt_val) or dt_val <= 0.0:
            raise ValidationError(
                "Modelo TS/PDC discreto exige período de amostragem dt finito > 0."
            )

    if (
        controller.state_coordinates is not None
        and controller.state_coordinates != plant.state_names
    ):
        raise HypothesisViolatedError(
            "As coordenadas do controlador devem coincidir com a ordem dos estados do modelo."
        )

    if not isinstance(scenario, Mapping):
        raise ValidationError(
            "A exportação TS/PDC exige um cenário com condição inicial explícita."
        )
    sc = ensure_json_finite(dict(scenario), path="$.scenario")
    unsupported = set(sc) - (
        _SIM_SETTINGS_REQUIRED_KEYS
        | _TS_PDC_TRACKING_KEYS
        | {
            "x0",
            "initial_state",
            "sign_convention",
            "simulationSettings",
            "created_at",
            "modified_at",
        }
    )
    if unsupported:
        raise UnsupportedModelError(
            f"Campos fora do perfil TS/PDC: {sorted(unsupported)}.",
            next_step="Use regulação ou rastreamento constante/degrau, ou o script PathSim quando compatível.",
        )
    initial_keys = {"x0", "initial_state"} & sc.keys()
    if len(initial_keys) != 1 or sc[next(iter(initial_keys))] is None:
        raise ValidationError(
            "Informe exatamente uma condição inicial explícita (initial_state ou x0)."
        )
    sign = controller.feedback_sign
    if sc.get("sign_convention", sign) != sign:
        raise ValidationError(
            "A convenção do cenário deve coincidir com feedback_sign do controlador."
        )

    override = sc.get("simulationSettings", {})
    if not isinstance(override, Mapping) or set(override) - _SIM_SETTINGS_REQUIRED_KEYS:
        raise ValidationError(
            "simulationSettings TS/PDC deve conter apenas configurações do integrador."
        )
    settings = _build_simulation_settings(plant, sc)
    if is_discrete and settings["solver"] == "Discrete":
        settings["solver"] = "RKCK54"
    for key in ("duration", "dt", "atol", "rtol", "ftol", "dt_min", "dt_max"):
        if settings[key] != "":
            settings[key] = repr(float(settings[key]))

    x0 = _resolve_initial_state(sc, plant.n_states)
    bounds, representation_kind = _validate_pdc_recipe(plant, x0)
    tracking = _parse_pdc_tracking(plant, controller, sc)
    tracking_mode: str = tracking["mode"]
    time_domain = "discrete" if is_discrete else "continuous"

    created = validate_non_empty_str(
        created_at if created_at is not None else sc.get("created_at", DEFAULT_PVM_TIMESTAMP),
        field_name="created_at",
    )
    modified = validate_non_empty_str(
        modified_at if modified_at is not None else sc.get("modified_at", created),
        field_name="modified_at",
    )
    label = validate_non_empty_str(
        name if name is not None else f"TS/PDC {plant.id}", field_name="name"
    )
    vertices = plant.vertices
    states = list(plant.state_names)
    signals = [f"u: {n}" for n in plant.input_names] + [f"y: {n}" for n in plant.output_names]

    if tracking_mode == "integral":
        xi0 = tracking["xi0"]
        assert xi0 is not None
        x0_aug = np.concatenate((np.asarray(x0, dtype=float), xi0))
        aug_states = states + [f"xi_{i + 1}" for i in range(plant.n_outputs)]
        ref_vec = tracking["reference"]
        assert ref_vec is not None
        ref_names = [f"r: {n}" for n in plant.output_names]
        labels = (
            [f"x: {n}" for n in states]
            + [f"xi: {n}" for n in plant.output_names]
            + signals
            + ref_names
        )
    elif tracking_mode == "feedforward":
        x0_aug = np.asarray(x0, dtype=float)
        aug_states = states
        ref_vec = tracking["reference"]
        assert ref_vec is not None
        ref_names = [f"r: r{i + 1}" for i in range(ref_vec.size)]
        labels = [f"x: {n}" for n in states] + signals + ref_names
    else:
        x0_aug = np.asarray(x0, dtype=float)
        aug_states = states
        ref_vec = None
        ref_names = []
        labels = [f"x: {n}" for n in states] + signals

    arrays: dict[str, np.ndarray] = {
        **{f"PDC_{key}": np.stack([v[key] for v in vertices]) for key in ("A", "B", "C", "D")},
        "PDC_K": np.stack(controller.K_i),
        "PDC_BOUNDS": bounds,
        "PDC_X0": x0_aug,
    }
    extra_consts: list[str] = []
    if is_discrete:
        assert dt_val is not None
        extra_consts.append(f"PDC_DT = {dt_val!r}")
    if tracking_mode in ("feedforward", "integral"):
        assert ref_vec is not None
        n_bar = tracking["N_bar"]
        assert n_bar is not None
        arrays["PDC_REF"] = ref_vec
        arrays["PDC_NBAR"] = n_bar
        extra_consts.append(f"PDC_REF_STEP_TIME = {float(tracking['step_time'])!r}")
        extra_consts.append(f"PDC_NX = {plant.n_states!r}")
        if tracking_mode == "integral":
            ki_stack = tracking["K_i_int"]
            assert ki_stack is not None
            arrays["PDC_KI"] = ki_stack
            extra_consts.append(f"PDC_NAUG = {int(x0_aug.size)!r}")

    if is_discrete:
        if tracking_mode == "regulation":
            callbacks_src = _TS_PDC_DISCRETE_CALLBACKS
        elif tracking_mode == "feedforward":
            callbacks_src = _TS_PDC_DISCRETE_CALLBACKS_FF
        else:
            callbacks_src = _TS_PDC_DISCRETE_CALLBACKS_INTEGRAL
    else:
        if tracking_mode == "regulation":
            callbacks_src = _TS_PDC_CALLBACKS
        elif tracking_mode == "feedforward":
            callbacks_src = _TS_PDC_CALLBACKS_FF
        else:
            callbacks_src = _TS_PDC_CALLBACKS_INTEGRAL

    code = [
        "import numpy as np",
        *(_format_np_array_code(key, values) for key, values in arrays.items()),
        f"PDC_SIGN = {-1 if sign == 'negative' else 1}",
        *extra_consts,
        f"PDC_LABELS = {labels!r}",
        *emit_python_membership(plant, check_domain=True),
        callbacks_src,
    ]

    def node(nid, kind, x, y, inputs, outputs, params):
        return {
            "id": nid,
            "type": kind,
            "name": nid,
            "position": {"x": x, "y": y},
            "inputs": [_port(nid, "input", i, s) for i, s in enumerate(inputs)],
            "outputs": [_port(nid, "output", i, s) for i, s in enumerate(outputs)],
            "params": params,
        }

    def connection(source, src, target, dst):
        return {
            "id": f"{source}_{src}_{target}_{dst}",
            "sourceNodeId": source,
            "sourcePortIndex": src,
            "targetNodeId": target,
            "targetPortIndex": dst,
        }

    nodes: list[dict[str, Any]] = []
    connections: list[dict[str, Any]] = []

    ref_node_ids: list[str] = []
    if ref_vec is not None:
        st = float(tracking["step_time"])
        for r_idx, r_val in enumerate(ref_vec.tolist()):
            rnid = f"pdc_ref_{r_idx}"
            ref_node_ids.append(rnid)
            func_expr = (
                f"lambda t: {float(r_val)!r}"
                if st == 0.0
                else f"lambda t: {float(r_val)!r} if t >= {st!r} else 0.0"
            )
            nodes.append(
                node(rnid, "Source", -160, 80 + 90 * r_idx, (), (f"r{r_idx}",), {"func": func_expr})
            )

    n_aug = len(aug_states)
    if not is_discrete:
        obs_inputs = aug_states + [f"r{i}" for i in range(len(ref_node_ids))]
        nodes.extend(
            [
                node(
                    "pdc_ode",
                    "ODE",
                    80,
                    80,
                    (),
                    aug_states,
                    {"func": "pdc_rhs", "initial_value": "PDC_X0"},
                ),
                node(
                    "pdc_observables",
                    "Function",
                    360,
                    220,
                    obs_inputs,
                    signals,
                    {"func": "pdc_signals"},
                ),
                node("pdc_scope", "Scope", 640, 80, labels, (), {"labels": "PDC_LABELS"}),
            ]
        )
        connections.extend(connection("pdc_ode", i, "pdc_observables", i) for i in range(n_aug))
        connections.extend(connection("pdc_ode", i, "pdc_scope", i) for i in range(n_aug))
        connections.extend(
            connection("pdc_observables", i, "pdc_scope", n_aug + i) for i in range(len(signals))
        )
        for r_idx, rnid in enumerate(ref_node_ids):
            connections.append(connection(rnid, 0, "pdc_observables", n_aug + r_idx))
            connections.append(connection(rnid, 0, "pdc_scope", n_aug + len(signals) + r_idx))
    else:
        assert dt_val is not None
        delta_names = [f"delta_{s}" for s in aug_states]
        step_inputs = delta_names + [f"r{i}" for i in range(len(ref_node_ids))]
        obs_outputs = aug_states + signals
        nodes.extend(
            [
                node(
                    "pdc_state_reg",
                    "SampleHold",
                    80,
                    80,
                    [f"next_{s}" for s in delta_names],
                    delta_names,
                    {"T": repr(dt_val), "tau": repr(dt_val)},
                ),
                node(
                    "pdc_step",
                    "Function",
                    80,
                    260,
                    step_inputs,
                    [f"next_{s}" for s in delta_names],
                    {"func": "pdc_step"},
                ),
                node(
                    "pdc_observables",
                    "Function",
                    360,
                    160,
                    step_inputs,
                    obs_outputs,
                    {"func": "pdc_signals"},
                ),
                node("pdc_scope", "Scope", 640, 80, labels, (), {"labels": "PDC_LABELS"}),
            ]
        )
        for i in range(n_aug):
            connections.append(connection("pdc_state_reg", i, "pdc_step", i))
            connections.append(connection("pdc_step", i, "pdc_state_reg", i))
            connections.append(connection("pdc_state_reg", i, "pdc_observables", i))
        for i in range(len(obs_outputs)):
            connections.append(connection("pdc_observables", i, "pdc_scope", i))
        for r_idx, rnid in enumerate(ref_node_ids):
            connections.append(connection(rnid, 0, "pdc_step", n_aug + r_idx))
            connections.append(connection(rnid, 0, "pdc_observables", n_aug + r_idx))
            connections.append(connection(rnid, 0, "pdc_scope", len(obs_outputs) + r_idx))

    metadata: dict[str, Any] = {
        "created": created,
        "modified": modified,
        "name": label,
        "generator": "ControlLab Web",
        "adapter_profile": _TS_PDC_ADAPTER_PROFILE,
        "pathview_target_version": "0.21.0",
        "pathview_target_commit": PATHVIEW_COMMIT,
        "pathsim_target_version": "0.31.0",
        "external_pathview_verified": False,
        "requires_explicit_user_execution": True,
        "interconnection_kind": "ts_pdc",
        "representation_kind": representation_kind,
        "time_domain": time_domain,
        "dt": dt_val,
        "tracking_mode": tracking_mode,
        "feedback_sign": sign,
        "plant_ref": {"id": plant.id, "revision": plant.revision},
        "controller_ref": {"id": controller.id, "revision": controller.revision},
    }
    if tracking_mode != "regulation":
        assert ref_vec is not None
        metadata["tracking"] = {
            "mode": tracking_mode,
            "reference": [float(v) for v in ref_vec.tolist()],
            "step_time": float(tracking["step_time"]),
            "has_feedforward": bool(
                tracking["N_bar"] is not None and np.any(tracking["N_bar"] != 0.0)
            ),
            "has_integral": bool(tracking["K_i_int"] is not None),
        }

    return validate_pvm_structure(
        {
            "version": PATHVIEW_SPEC_VERSION,
            "metadata": metadata,
            "graph": {"nodes": nodes, "connections": connections},
            "events": [],
            "codeContext": {"code": "\n".join(code)},
            "simulationSettings": settings,
        },
        require_known_blocks=True,
    )
