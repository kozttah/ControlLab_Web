"""Resolução de referências e normalização de entradas RPC compartilhadas pelas famílias."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np

from control_lab.diagnostics import (
    DimensionMismatchError,
    ValidationError,
)

from .models import (
    StateSpace,
)
from .rpc_support import (
    _is_non_bool_int,
    _parse_ref,
    _restore_canonical_object,
    _to_python_native,
)
from .tensors import ensure_finite_float64, pair_to_complex, tensor_to_array

_UNSET: Any = object()


def _lookup_store(store: Any, project_id: str, obj_id: str, revision: int) -> Any:
    if store is None:
        return None

    candidates: list[Any] = []
    if callable(store):
        for args in ((project_id, obj_id, revision), (obj_id, revision), (obj_id,)):
            try:
                found = store(*args)
                if found is not None:
                    candidates.append(found)
                    break
            except TypeError:
                continue
    elif isinstance(store, Mapping):
        for key in (
            (project_id, obj_id, revision),
            (obj_id, revision),
            f"{project_id}:{obj_id}:{revision}",
            f"{obj_id}@{revision}",
            f"{obj_id}:{revision}",
        ):
            if key in store and store[key] is not None:
                candidates.append(store[key])
                break
        if not candidates and project_id in store and isinstance(store[project_id], Mapping):
            proj_bucket = store[project_id]
            if (obj_id, revision) in proj_bucket:
                candidates.append(proj_bucket[(obj_id, revision)])
            elif obj_id in proj_bucket:
                sub = proj_bucket[obj_id]
                if isinstance(sub, Mapping) and revision in sub:
                    candidates.append(sub[revision])
                else:
                    candidates.append(sub)
        if not candidates and obj_id in store and store[obj_id] is not None:
            candidates.append(store[obj_id])
    elif hasattr(store, "get") and callable(store.get):
        for get_args in ((project_id, obj_id, revision), (obj_id, revision), ((obj_id, revision),)):
            try:
                found = store.get(*get_args)
                if found is not None:
                    candidates.append(found)
                    break
            except TypeError:
                continue

    if not candidates:
        return None

    item = _to_python_native(candidates[0])
    if isinstance(item, Mapping) and "value" in item and "kind" not in item:
        item = _to_python_native(item["value"])

    # Valida que revisão do objeto recuperado corresponde exatamente à solicitada
    item_rev = getattr(item, "revision", None)
    if item_rev is None and isinstance(item, Mapping):
        item_rev = item.get("revision")
    if item_rev is not None and _is_non_bool_int(item_rev) and int(item_rev) != revision:
        return None
    return item


def _store_put_object(store: Any, project_id: str, obj: Any) -> None:
    obj_id = getattr(obj, "id", None)
    obj_rev = getattr(obj, "revision", 0)
    if obj_id is None:
        return
    if hasattr(store, "put") and callable(store.put):
        for args in (
            (project_id, obj_id, obj_rev, obj),
            (obj_id, obj_rev, obj),
            ((obj_id, obj_rev), obj),
            (obj,),
        ):
            try:
                store.put(*args)
                return
            except TypeError:
                continue
    elif isinstance(store, dict):
        store[(project_id, obj_id, obj_rev)] = obj


def _resolve_from_store_or_inline(
    payload: Mapping[str, Any],
    *,
    inline_keys: tuple[str, ...],
    ref_keys: tuple[str, ...],
    store: Any,
    project_id: str,
) -> Any | None:
    for key in inline_keys:
        if key in payload and payload[key] is not None:
            raw_val = _to_python_native(payload[key])
            if isinstance(raw_val, Mapping) and "kind" not in raw_val and "A" in raw_val:
                return raw_val
            return _restore_canonical_object(raw_val, field_name=key)

    for rkey in ref_keys:
        if rkey in payload and payload[rkey] is not None:
            obj_id, rev = _parse_ref(payload[rkey], field_name=rkey)
            found = _lookup_store(store, project_id, obj_id, rev)
            if found is None:
                raise ValidationError(
                    message=(
                        f"Referência {rkey} (id={obj_id!r}, revision={rev}) não encontrada no store; "
                        "forneça o objeto inline ou registre a revisão solicitada antes da chamada."
                    ),
                    parameters={"ref_field": rkey, "id": obj_id, "revision": rev},
                    next_step="Envie o objeto completo no payload ou registre-o no ModelStore com a mesma revisão.",
                )
            return _restore_canonical_object(found, field_name=rkey)
    return None


def _coerce_array(
    val: Any,
    *,
    name: str,
    ndim: int | None = None,
    shape: tuple[int, ...] | None = None,
    allow_complex: bool = False,
) -> np.ndarray:
    val = _to_python_native(val)
    if isinstance(val, Mapping):
        if "buffer_ref" in val:
            raise ValidationError(
                message=f"Tensor '{name}' referencia buffer_ref={val['buffer_ref']!r} não reidratado.",
                parameters={"field": name, "buffer_ref": val["buffer_ref"]},
            )
        if "shape" in val and ("data" in val or ("real" in val and "imag" in val)):
            target_dtype = None if allow_complex else "float64"
            return tensor_to_array(
                val,
                expected_ndim=ndim,
                expected_shape=shape,
                dtype=target_dtype,
            )
        if allow_complex and "real" in val and "imag" in val:
            arr = pair_to_complex(val)
            if ndim is not None and arr.ndim != ndim:
                raise DimensionMismatchError(f"{name} deve ter {ndim}D, recebido {arr.ndim}D.")
            if shape is not None and arr.shape != shape:
                raise DimensionMismatchError(
                    f"{name} deve ter shape {shape}, recebido {arr.shape}."
                )
            return arr
        raise ValidationError(f"Estrutura de tensor inválida para '{name}'.")

    return ensure_finite_float64(val, ndim=ndim, shape=shape, name=name)


def _coerce_poles(val: Any, *, name: str = "poles") -> Any:
    val = _to_python_native(val)
    if isinstance(val, Mapping) and "real" in val and "imag" in val:
        return pair_to_complex(val)
    if isinstance(val, list):
        out: list[Any] = []
        for item in val:
            if isinstance(item, Mapping) and "real" in item and "imag" in item:
                out.append(complex(float(item["real"]), float(item["imag"])))
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                out.append(complex(float(item[0]), float(item[1])))
            else:
                out.append(item)
        return out
    return val


def _pick_param(
    payload: Mapping[str, Any],
    options: Mapping[str, Any],
    key: str,
    default: Any = _UNSET,
) -> Any:
    in_p = key in payload and payload[key] is not None
    in_o = key in options and options[key] is not None
    if in_p and in_o:
        if payload[key] != options[key]:
            raise ValidationError(
                message=f"Parâmetro conflitante {key!r} entre payload ({payload[key]!r}) e options ({options[key]!r}).",
                parameters={"parameter": key},
            )
        return payload[key]
    if in_p:
        return payload[key]
    if in_o:
        return options[key]
    return default


def _resolve_omega_arg(
    payload: Mapping[str, Any], options: Mapping[str, Any]
) -> tuple[Any, dict[str, Any]]:
    omega = None
    if "omega" in payload and payload["omega"] is not None:
        omega = _coerce_array(payload["omega"], name="omega", ndim=1)
    kwargs: dict[str, Any] = {}
    n_pts = _pick_param(payload, options, "n_points", _UNSET)
    if n_pts is not _UNSET:
        if not _is_non_bool_int(n_pts) or n_pts < 2:
            raise ValidationError("n_points deve ser inteiro >= 2.")
        kwargs["n_points"] = int(n_pts)
    w_min = payload.get(
        "omega_min", payload.get("w_min", options.get("omega_min", options.get("w_min", _UNSET)))
    )
    w_max = payload.get(
        "omega_max", payload.get("w_max", options.get("omega_max", options.get("w_max", _UNSET)))
    )
    if w_min is not _UNSET and w_min is not None:
        kwargs["omega_min"] = float(w_min)
    if w_max is not _UNSET and w_max is not None:
        kwargs["omega_max"] = float(w_max)
    return omega, kwargs


def _resolve_plant_or_matrices(
    payload: Mapping[str, Any],
    *,
    store: Any,
    project_id: str,
    require_B: bool = False,
) -> tuple[Any, dict[str, Any]]:
    """Retorna `(plant_obj_or_None, raw_matrix_kwargs)` a partir do payload/store."""
    resolved = _resolve_from_store_or_inline(
        payload,
        inline_keys=("plant", "model"),
        ref_keys=("plant_ref", "model_ref"),
        store=store,
        project_id=project_id,
    )
    if resolved is not None:
        if isinstance(resolved, Mapping):
            # Dicionário matricial explícito sem kind canônico
            if "A" not in resolved:
                raise ValidationError("Dicionário de planta requer matriz 'A'.")
            mats: dict[str, Any] = {"A": _coerce_array(resolved["A"], name="A", ndim=2)}
            if "B" in resolved and resolved["B"] is not None:
                mats["B"] = _coerce_array(resolved["B"], name="B", ndim=2)
            elif require_B:
                raise ValidationError("Matriz B é obrigatória para esta operação.")
            if "C" in resolved and resolved["C"] is not None:
                mats["C"] = _coerce_array(resolved["C"], name="C", ndim=2)
            if "D" in resolved and resolved["D"] is not None:
                mats["D"] = _coerce_array(resolved["D"], name="D", ndim=2)
            if "dt" in resolved:
                mats["dt"] = resolved["dt"]
            return None, mats
        return resolved, {}

    if "A" in payload and payload["A"] is not None:
        mats = {"A": _coerce_array(payload["A"], name="A", ndim=2)}
        if "B" in payload and payload["B"] is not None:
            mats["B"] = _coerce_array(payload["B"], name="B", ndim=2)
        elif require_B:
            raise ValidationError("Matriz B é obrigatória para esta operação.")
        if "C" in payload and payload["C"] is not None:
            mats["C"] = _coerce_array(payload["C"], name="C", ndim=2)
        if "D" in payload and payload["D"] is not None:
            mats["D"] = _coerce_array(payload["D"], name="D", ndim=2)
        if "dt" in payload:
            mats["dt"] = payload["dt"]
        return None, mats

    raise ValidationError(
        message="Payload deve fornecer 'plant', 'plant_ref' ou matrizes de estado ('A', ...).",
        next_step="Envie um objeto StateSpace canônico em payload.plant ou registre plant_ref no store.",
    )


def _extract_ss_dims(plant_obj: Any, mats: Mapping[str, Any]) -> tuple[int | None, int | None]:
    if isinstance(plant_obj, StateSpace):
        return plant_obj.n_states, plant_obj.n_inputs
    if "A" in mats:
        A_arr = mats["A"]
        n = int(A_arr.shape[0]) if A_arr.ndim == 2 else None
        B_arr = mats.get("B")
        m = int(B_arr.shape[1]) if (B_arr is not None and B_arr.ndim == 2) else None
        return n, m
    return None, None


def _opt_finite_float(
    payload: Mapping[str, Any],
    options: Mapping[str, Any],
    keys: tuple[str, ...],
    *,
    default: float | None = None,
) -> float | None:
    for key in keys:
        val = _pick_param(payload, options, key, _UNSET)
        if val is not _UNSET and val is not None:
            if isinstance(val, bool) or not isinstance(val, (int, float, np.integer, np.floating)):
                raise ValidationError(
                    f"Parâmetro {key!r} deve ser número real finito, recebido {val!r}."
                )
            fval = float(val)
            if not math.isfinite(fval):
                raise ValidationError(f"Parâmetro {key!r} deve ser finito, recebido {val!r}.")
            return fval
    return default
