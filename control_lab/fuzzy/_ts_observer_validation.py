"""Contrato e validação compartilhados do observador TS com premissas não mensuradas."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from control_lab.core.models import TSStateSpace
from control_lab.core.tensors import ensure_finite_float64
from control_lab.diagnostics import ControlLabError, ValidationError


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
            parameters={
                "name": name,
                "expected_shape": list(expected_shape),
                "actual_shape": list(arr.shape),
            },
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
    if (
        not isinstance(A_vertices, Sequence)
        or isinstance(A_vertices, (str, bytes))
        or len(A_vertices) == 0
    ):
        raise ValidationError(
            "A_vertices deve ser uma sequência não vazia de matrizes quadradas n x n."
        )
    if (
        not isinstance(C_vertices, Sequence)
        or isinstance(C_vertices, (str, bytes))
        or len(C_vertices) == 0
    ):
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


def _coerce_ts_state_space(ts_model: TSStateSpace | Mapping[str, Any]) -> TSStateSpace:
    if isinstance(ts_model, TSStateSpace):
        return ts_model
    if isinstance(ts_model, Mapping):
        return TSStateSpace.from_dict(ts_model)
    raise ValidationError(
        f"ts_model deve ser uma instância de TSStateSpace ou dicionário serializado, recebido {type(ts_model).__name__}."
    )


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
        _coerce_finite_matrix(
            mat, name=f"delta_A_vertices[{idx}]", expected_shape=(n_states, n_states)
        )
        for idx, mat in enumerate(delta_A_vertices)
    )

    if delta_C_vertices is None:
        zero_dc = _readonly_float64(np.zeros((n_outputs, n_states), dtype=np.float64))
        dc_tuple = tuple(zero_dc for _ in da_tuple)
    else:
        if (
            isinstance(delta_C_vertices, (str, bytes))
            or not isinstance(delta_C_vertices, Sequence)
            or len(delta_C_vertices) == 0
        ):
            raise ValidationError(
                "delta_C_vertices deve ser uma sequência não vazia de matrizes p x n ou None."
            )
        dc_raw = tuple(
            _coerce_finite_matrix(
                mat, name=f"delta_C_vertices[{idx}]", expected_shape=(n_outputs, n_states)
            )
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
