"""Constantes, validação de entradas e configuração comuns ao formato PathView."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from control_lab.core.models import StateSpace, TSStateSpace
from control_lab.core.tensors import (
    ensure_finite_float64,
    tensor_to_array,
)
from control_lab.diagnostics import (
    DimensionMismatchError,
    ValidationError,
)
from control_lab.io.pvm_official import (
    OFFICIAL_PARAMS,
    PATHVIEW_COMMIT,
)

PATHVIEW_SPEC_VERSION: str = "1.0.0"

DEFAULT_PVM_TIMESTAMP: str = "2026-11-13T00:00:00Z"

DEFAULT_MAX_PVM_BYTES: int = 32 * 1024 * 1024

TS_PDC_RUNTIME_PROFILE = "ts_pdc"

_TS_PDC_ADAPTER_PROFILE = "controllab.pathview.ts_pdc.v1"

_PVM_ROOT_KEYS = frozenset(
    {"version", "metadata", "graph", "events", "codeContext", "simulationSettings"}
)

_SIM_SETTINGS_REQUIRED_KEYS = frozenset(
    {
        "duration",
        "dt",
        "solver",
        "adaptive",
        "atol",
        "rtol",
        "ftol",
        "dt_min",
        "dt_max",
        "ghostTraces",
        "plotResults",
    }
)

_NUMERIC_PARAM_KEYS = frozenset(
    {
        "A",
        "B",
        "C",
        "D",
        "Ac",
        "Bc",
        "Cc",
        "Dc",
        "gain",
        "initial_state",
        "u_min",
        "u_max",
        "value",
        "func",
        "initial_value",
        "min_val",
        "max_val",
    }
)

PATHVIEW_BLOCK_REGISTRY: dict[str, Any] = {
    "spec_version": PATHVIEW_SPEC_VERSION,
    "pathview_version": "0.21.0",
    "pathview_commit": PATHVIEW_COMMIT,
    "adapter_version": "controllab.pathview.scalar.v1",
    "adapter_profiles": [
        "controllab.pathview.scalar.v1",
        "controllab.pathview.clocked.v2",
        _TS_PDC_ADAPTER_PROFILE,
    ],
    "opt_in_runtime_profiles": [TS_PDC_RUNTIME_PROFILE],
    "supported_external_domains": ["continuous", "discrete_single_rate"],
    "discrete_external_status": "single_rate_synchronous_vector_register",
    "external_pathview_verified": False,
    "validation_gate": "G-0D",
    "validation_scope": "per_file_execution",
    "blocks": {
        name: {"params": params, "external_verified": False}
        for name, params in OFFICIAL_PARAMS.items()
    },
    "dec_open_07_decision": "ADR-013",
    "unsupported_pending_dec_open_07": ["PDCController", "FuzzySystem", "TSStateSpace"],
}


def _is_real_number(val: Any) -> bool:
    return (
        isinstance(val, (int, float, np.integer, np.floating))
        and not isinstance(val, (bool, np.bool_))
        and math.isfinite(float(val))
    )


def _is_non_neg_int(val: Any) -> bool:
    return (
        isinstance(val, (int, np.integer))
        and not isinstance(val, (bool, np.bool_))
        and int(val) >= 0
    )


def _port(node_id: str, direction: str, index: int, name: str) -> dict[str, Any]:
    return {
        "nodeId": node_id,
        "direction": direction,
        "index": int(index),
        "name": name,
    }


def _format_np_array_code(var_name: str, arr: np.ndarray) -> str:
    arr64 = np.asarray(arr, dtype=np.float64)
    if arr64.ndim == 1:
        elems = ", ".join(repr(float(v)) for v in arr64.tolist())
        return f"{var_name} = np.array([{elems}], dtype=np.float64)"
    if arr64.ndim == 2:
        rows_s: list[str] = []
        for row in arr64.tolist():
            elems = ", ".join(repr(float(v)) for v in row)
            rows_s.append(f"[{elems}]")
        joined = ", ".join(rows_s)
        return f"{var_name} = np.array([{joined}], dtype=np.float64)"
    return f"{var_name} = np.array({arr64.tolist()!r}, dtype=np.float64)"


def _coerce_numeric_input(val: Any, *, ndim: int | None = None, name: str = "array") -> np.ndarray:
    if isinstance(val, Mapping) and {"shape", "dtype", "data"}.issubset(val.keys()):
        return tensor_to_array(val, expected_ndim=ndim, dtype="float64")
    return ensure_finite_float64(val, ndim=ndim, name=name)


def _parse_saturation_spec(
    scenario: Mapping[str, Any] | None,
    m: int,
) -> dict[str, Any] | None:
    if scenario is None or "saturation" not in scenario or scenario["saturation"] is None:
        return None
    raw_sat = scenario["saturation"]
    if not isinstance(raw_sat, Mapping):
        raise ValidationError("scenario['saturation'] deve ser um Mapping ou None.")

    enabled = raw_sat.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ValidationError("scenario['saturation']['enabled'] deve ser booleano.")

    def _resolve_bound(keys: tuple[str, ...], default_scalar: float, label: str) -> np.ndarray:
        raw_val = None
        for k in keys:
            if k in raw_sat and raw_sat[k] is not None:
                raw_val = raw_sat[k]
                break
        if raw_val is None:
            return np.full((m,), default_scalar, dtype=np.float64)
        if _is_real_number(raw_val):
            return np.full((m,), float(raw_val), dtype=np.float64)
        vec = _coerce_numeric_input(raw_val, name=label)
        if vec.ndim == 2 and vec.shape in ((m, 1), (1, m)):
            vec = vec.reshape((m,))
        if vec.ndim != 1 or vec.shape != (m,):
            raise DimensionMismatchError(
                f"Limite de saturação {label} tem shape {vec.shape}, esperado ({m},)."
            )
        return vec

    u_min = _resolve_bound(("u_min", "min", "lower"), -1e6, "u_min")
    u_max = _resolve_bound(("u_max", "max", "upper"), 1e6, "u_max")
    if np.any(u_min > u_max):
        raise ValidationError(
            message="Limites de saturação inválidos: u_min deve ser <= u_max em todos os canais.",
            parameters={"u_min": u_min.tolist(), "u_max": u_max.tolist()},
        )
    return {
        "enabled": enabled,
        "u_min": [float(v) for v in u_min.tolist()],
        "u_max": [float(v) for v in u_max.tolist()],
    }


def _resolve_initial_state(scenario: Mapping[str, Any] | None, n: int) -> list[float]:
    if scenario is None:
        return [0.0] * n
    raw_x0 = scenario.get("initial_state", scenario.get("x0"))
    if raw_x0 is None:
        return [0.0] * n
    arr = _coerce_numeric_input(raw_x0, name="scenario.initial_state")
    if arr.ndim == 2 and arr.shape in ((n, 1), (1, n)):
        arr = arr.reshape((n,))
    elif arr.ndim != 1:
        raise DimensionMismatchError(
            f"scenario.initial_state deve ser 1D de tamanho {n}, recebido shape={arr.shape}."
        )
    if arr.shape != (n,):
        raise DimensionMismatchError(
            f"scenario.initial_state tem comprimento {arr.shape[0]}, esperado {n}."
        )
    return [float(v) for v in arr.tolist()]


def _resolve_reference_signal_spec(
    scenario: Mapping[str, Any] | None,
    dim: int,
    default_names: Sequence[str],
) -> dict[str, Any]:
    ref_cfg = scenario.get("reference") if scenario is not None else None
    if ref_cfg is not None and not isinstance(ref_cfg, Mapping):
        raise ValidationError("scenario['reference'] deve ser um Mapping.")
    sig_type = "step"
    raw_val: Any = None
    names = list(default_names)
    if isinstance(ref_cfg, Mapping):
        if "type" in ref_cfg and ref_cfg["type"] is not None:
            sig_type = str(ref_cfg["type"])
        if "value" in ref_cfg:
            raw_val = ref_cfg["value"]
        if "names" in ref_cfg and ref_cfg["names"] is not None:
            names = [str(x) for x in ref_cfg["names"]]

    val_vec: np.ndarray
    if raw_val is None:
        val_vec = (
            np.zeros((dim,), dtype=np.float64)
            if sig_type == "zero"
            else np.ones((dim,), dtype=np.float64)
        )
    elif _is_real_number(raw_val):
        val_vec = np.full((dim,), float(raw_val), dtype=np.float64)
    else:
        val_vec = _coerce_numeric_input(raw_val, name="scenario.reference.value")
        if val_vec.ndim == 2 and val_vec.shape in ((dim, 1), (1, dim)):
            val_vec = val_vec.reshape((dim,))
        if val_vec.ndim != 1 or val_vec.shape != (dim,):
            raise DimensionMismatchError(
                f"scenario.reference.value tem shape {val_vec.shape}, esperado ({dim},)."
            )

    return {
        "dim": int(dim),
        "signal_type": sig_type,
        "value": [float(v) for v in val_vec.tolist()],
        "channel_names": names,
    }


def _validate_sim_number_or_str(
    val: Any,
    *,
    key: str,
    allow_empty: bool = False,
) -> tuple[str, float | None]:
    if isinstance(val, (bool, np.bool_)) or not isinstance(
        val, (str, int, float, np.integer, np.floating)
    ):
        raise ValidationError(
            f"simulationSettings.{key} deve ser string numérica ou número finito, recebido {type(val).__name__}."
        )
    if isinstance(val, str):
        stripped = val.strip()
        if stripped == "":
            if allow_empty:
                return "", None
            raise ValidationError(f"simulationSettings.{key} não pode ser vazio.")
        if "\n" in val or "\r" in val:
            raise ValidationError(f"simulationSettings.{key} contém quebra de linha inválida.")
        try:
            num = float(stripped)
        except ValueError as exc:
            raise ValidationError(
                f"simulationSettings.{key} deve representar número finito válido, recebido {val!r}."
            ) from exc
        if not math.isfinite(num) or num <= 0.0:
            raise ValidationError(
                f"simulationSettings.{key} deve ser finito e > 0, recebido {val!r}."
            )
        return stripped, num

    num = float(val)
    if not math.isfinite(num) or num <= 0.0:
        raise ValidationError(f"simulationSettings.{key} deve ser finito e > 0, recebido {val!r}.")
    return str(num), num


def _build_simulation_settings(
    plant: StateSpace | TSStateSpace,
    scenario: Mapping[str, Any] | None,
) -> dict[str, Any]:
    sc = dict(scenario) if scenario is not None else {}
    sim_override = sc.get("simulationSettings")
    if sim_override is not None and not isinstance(sim_override, Mapping):
        raise ValidationError("scenario['simulationSettings'] deve ser Mapping.")
    ov = dict(sim_override) if sim_override is not None else {}

    def _pick(key: str, default: Any) -> Any:
        if key in ov:
            return ov[key]
        if key in sc:
            return sc[key]
        return default

    plant_dt = plant.dt
    is_disc = plant_dt is not None
    default_dt = str(plant_dt) if is_disc else "0.01"
    default_solver = "Discrete" if is_disc else "RKCK54"
    default_adaptive = not is_disc

    dt_str, dt_num = _validate_sim_number_or_str(
        _pick("dt", default_dt), key="dt", allow_empty=False
    )
    assert dt_num is not None
    if plant_dt is not None and not math.isclose(dt_num, plant_dt, rel_tol=1e-12, abs_tol=1e-15):
        raise DimensionMismatchError(
            f"simulationSettings.dt ({dt_str}) incompatível com plant.dt ({plant_dt})."
        )

    duration_str, _ = _validate_sim_number_or_str(_pick("duration", "10"), key="duration")
    atol_str, _ = _validate_sim_number_or_str(_pick("atol", "1e-6"), key="atol")
    rtol_str, _ = _validate_sim_number_or_str(_pick("rtol", "1e-4"), key="rtol")
    ftol_str, _ = _validate_sim_number_or_str(_pick("ftol", "1e-9"), key="ftol")
    dt_min_str, _ = _validate_sim_number_or_str(_pick("dt_min", ""), key="dt_min", allow_empty=True)
    dt_max_str, _ = _validate_sim_number_or_str(_pick("dt_max", ""), key="dt_max", allow_empty=True)

    raw_solver = _pick("solver", default_solver)
    if not isinstance(raw_solver, str) or not raw_solver.strip():
        raise ValidationError(
            f"simulationSettings.solver deve ser string não vazia, recebido {raw_solver!r}."
        )

    # The upstream converter interpolates this token into a Python import;
    # only real, pinned PathSim solver classes may cross the export boundary.
    supported_solvers = {
        "RKCK54",
        "RK4",
        "RKBS32",
        "RKDP54",
        "RKDP87",
        "RKF21",
        "RKF45",
        "RKF78",
        "RKV65",
        "SSPRK22",
        "SSPRK33",
        "SSPRK34",
        "EUF",
        "EUB",
        "DIRK2",
        "DIRK3",
        "ESDIRK32",
        "ESDIRK4",
        "ESDIRK43",
        "ESDIRK54",
        "ESDIRK85",
        "BDF",
        "BDF2",
        "BDF3",
        "BDF4",
        "BDF5",
        "BDF6",
        "GEAR",
        "GEAR21",
        "GEAR32",
        "GEAR43",
        "GEAR52A",
        "GEAR54",
    }
    if is_disc:
        supported_solvers.add("Discrete")  # Internal legacy numeric profile only.
    if raw_solver.strip() not in supported_solvers:
        raise ValidationError("simulationSettings.solver is not a supported PathSim solver class.")

    raw_adaptive = _pick("adaptive", default_adaptive)
    if not isinstance(raw_adaptive, (bool, np.bool_)):
        raise ValidationError(
            f"simulationSettings.adaptive deve ser booleano, recebido {raw_adaptive!r}."
        )

    raw_plot = _pick("plotResults", True)
    if not isinstance(raw_plot, (bool, np.bool_)):
        raise ValidationError(
            f"simulationSettings.plotResults deve ser booleano, recebido {raw_plot!r}."
        )

    raw_ghost = _pick("ghostTraces", 0)
    if isinstance(raw_ghost, (bool, np.bool_)) or not isinstance(raw_ghost, (int, np.integer)):
        raise ValidationError(
            f"simulationSettings.ghostTraces deve ser inteiro >= 0, recebido {raw_ghost!r}."
        )
    ghost_int = int(raw_ghost)
    if ghost_int < 0:
        raise ValidationError("simulationSettings.ghostTraces deve ser >= 0.")

    return {
        "duration": duration_str,
        "dt": dt_str,
        "solver": raw_solver.strip(),
        "adaptive": bool(raw_adaptive),
        "atol": atol_str,
        "rtol": rtol_str,
        "ftol": ftol_str,
        "dt_min": dt_min_str,
        "dt_max": dt_max_str,
        "ghostTraces": ghost_int,
        "plotResults": bool(raw_plot),
    }
