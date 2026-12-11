"""Modelos LTI canônicos: espaço de estados e funções de transferência."""

from __future__ import annotations

import copy
import math
from typing import Any, Mapping, Sequence

import numpy as np
import scipy.signal

from control_lab.diagnostics import (
    DimensionMismatchError,
    Provenance,
    UnsupportedModelError,
    ValidationError,
    WarningItem,
    ensure_json_finite,
    strict_json_loads,
)

from ._model_base import (
    _ImmutableModelBase,
    _normalize_provenance_mapping,
)
from .tensors import (
    array_to_tensor,
    compute_canonical_sha256,
    ensure_finite_float64,
    readonly_copy,
    resolve_evolution_revision,
    tensor_to_array,
    validate_name_list,
    validate_non_empty_str,
    validate_revision,
    validate_sample_time,
    validate_schema_version,
    validate_sha256_hex,
    validate_units_dict,
)


class StateSpace(_ImmutableModelBase):
    """Modelo LTI em espaço de estados contínuo ou discreto, imutável por revisão."""

    kind: str = "StateSpace"

    def __init__(
        self,
        A: Any,
        B: Any,
        C: Any,
        D: Any = None,
        dt: float | None = None,
        *,
        id: str | None = None,
        revision: int = 0,
        state_names: Sequence[str] | None = None,
        input_names: Sequence[str] | None = None,
        output_names: Sequence[str] | None = None,
        units: Mapping[str, Any] | None = None,
        provenance: Mapping[str, Any] | Provenance | None = None,
        schema_version: str = "1.0.0",
        created_at: str | None = None,
        content_hash: str | None = None,
        matrix_orders: Mapping[str, str] | None = None,
    ) -> None:
        A_arr = ensure_finite_float64(A, ndim=2, name="A")
        n, n2 = A_arr.shape
        if n != n2:
            raise DimensionMismatchError(
                message=f"Matriz A deve ser quadrada (n, n), recebido shape={A_arr.shape}.",
                parameters={"A_shape": list(A_arr.shape)},
                next_step="Forneça uma matriz A quadrada n x n.",
            )

        B_arr = ensure_finite_float64(B, ndim=2, name="B")
        if B_arr.shape[0] != n:
            raise DimensionMismatchError(
                message=f"Dimensão incompatível entre A {A_arr.shape} e B {B_arr.shape}: linhas de B devem ser {n}.",
                parameters={"A_shape": list(A_arr.shape), "B_shape": list(B_arr.shape)},
                next_step="Ajuste o número de linhas de B para igualar o número de estados n.",
            )
        m = B_arr.shape[1]

        C_arr = ensure_finite_float64(C, ndim=2, name="C")
        if C_arr.shape[1] != n:
            raise DimensionMismatchError(
                message=f"Dimensão incompatível entre A {A_arr.shape} e C {C_arr.shape}: colunas de C devem ser {n}.",
                parameters={"A_shape": list(A_arr.shape), "C_shape": list(C_arr.shape)},
                next_step="Ajuste o número de colunas de C para igualar n.",
            )
        p = C_arr.shape[0]

        if D is None:
            D_arr = np.zeros((p, m), dtype=np.float64)
        else:
            D_arr = ensure_finite_float64(D, ndim=2, name="D")
            if D_arr.shape != (p, m):
                raise DimensionMismatchError(
                    message=f"Dimensão incompatível de D {D_arr.shape}; esperado ({p}, {m}) conforme C e B.",
                    parameters={"D_shape": list(D_arr.shape), "expected_shape": [p, m]},
                    next_step="Ajuste D para shape (p, m).",
                )

        for arr in (A_arr, B_arr, C_arr, D_arr):
            arr.setflags(write=False)

        resolved_dt = validate_sample_time(dt)
        resolved_schema = validate_schema_version(schema_version)
        resolved_rev = validate_revision(revision)
        resolved_states = validate_name_list(state_names, n, prefix="x", field_name="state_names")
        resolved_inputs = validate_name_list(input_names, m, prefix="u", field_name="input_names")
        resolved_outputs = validate_name_list(
            output_names, p, prefix="y", field_name="output_names"
        )
        resolved_units = validate_units_dict(
            units, n_states=n, n_inputs=m, n_outputs=p, require_io=True
        )
        resolved_prov = _normalize_provenance_mapping(provenance, "control_lab")

        if created_at is not None:
            validate_non_empty_str(created_at, field_name="created_at")
        resolved_hash = validate_sha256_hex(content_hash)

        orders = {"A": "C", "B": "C", "C": "C", "D": "C"}
        if matrix_orders is not None:
            for k, v in matrix_orders.items():
                if k in orders:
                    if v not in ("C", "F"):
                        raise ValidationError(f"Ordem de matriz inválida para {k}: {v!r}")
                    orders[k] = v

        self._A = A_arr
        self._B = B_arr
        self._C = C_arr
        self._D = D_arr
        self._dt = resolved_dt
        self._schema_version = resolved_schema
        self._revision = resolved_rev
        self._state_names = resolved_states
        self._input_names = resolved_inputs
        self._output_names = resolved_outputs
        self._units = resolved_units
        self._provenance = resolved_prov
        self._created_at = created_at
        self._content_hash = resolved_hash
        self._matrix_orders = orders

        if id is None:
            digest = compute_canonical_sha256(
                {
                    "kind": self.kind,
                    "dt": self._dt,
                    "A": array_to_tensor(self._A, dtype="float64", order="C"),
                    "B": array_to_tensor(self._B, dtype="float64", order="C"),
                    "C": array_to_tensor(self._C, dtype="float64", order="C"),
                    "D": array_to_tensor(self._D, dtype="float64", order="C"),
                    "state_names": list(self._state_names),
                    "input_names": list(self._input_names),
                    "output_names": list(self._output_names),
                    "units": self._units,
                }
            )
            self._id = f"ss-{digest[:12]}"
        else:
            self._id = validate_non_empty_str(id, field_name="id")

        self._lock()

    @property
    def A(self) -> np.ndarray:
        return readonly_copy(self._A)

    @property
    def B(self) -> np.ndarray:
        return readonly_copy(self._B)

    @property
    def C(self) -> np.ndarray:
        return readonly_copy(self._C)

    @property
    def D(self) -> np.ndarray:
        return readonly_copy(self._D)

    @property
    def dt(self) -> float | None:
        return self._dt

    @property
    def id(self) -> str:
        return self._id

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def schema_version(self) -> str:
        return self._schema_version

    @property
    def state_names(self) -> tuple[str, ...]:
        return self._state_names

    @property
    def input_names(self) -> tuple[str, ...]:
        return self._input_names

    @property
    def output_names(self) -> tuple[str, ...]:
        return self._output_names

    @property
    def units(self) -> dict[str, Any]:
        return copy.deepcopy(self._units)

    @property
    def provenance(self) -> dict[str, Any]:
        return copy.deepcopy(self._provenance)

    @property
    def created_at(self) -> str | None:
        return self._created_at

    @property
    def content_hash(self) -> str | None:
        return self._content_hash

    @property
    def n_states(self) -> int:
        return int(self._A.shape[0])

    @property
    def n_inputs(self) -> int:
        return int(self._B.shape[1])

    @property
    def n_outputs(self) -> int:
        return int(self._C.shape[0])

    @property
    def is_continuous(self) -> bool:
        return self._dt is None

    @property
    def is_discrete(self) -> bool:
        return self._dt is not None

    def poles(self) -> np.ndarray:
        return np.linalg.eigvals(self._A)

    def _base_payload_for_hash(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self._schema_version,
            "id": self._id,
            "revision": self._revision,
            "kind": self.kind,
            "dt": self._dt,
            "state_names": list(self._state_names),
            "input_names": list(self._input_names),
            "output_names": list(self._output_names),
            "matrices": {
                "A": array_to_tensor(self._A, dtype="float64", order=self._matrix_orders["A"]),
                "B": array_to_tensor(self._B, dtype="float64", order=self._matrix_orders["B"]),
                "C": array_to_tensor(self._C, dtype="float64", order=self._matrix_orders["C"]),
                "D": array_to_tensor(self._D, dtype="float64", order=self._matrix_orders["D"]),
            },
            "units": copy.deepcopy(self._units),
            "provenance": copy.deepcopy(self._provenance),
        }
        if self._created_at is not None:
            payload["created_at"] = self._created_at
        return payload

    def compute_content_hash(self) -> str:
        return compute_canonical_sha256(self._base_payload_for_hash())

    def with_content_hash(self) -> StateSpace:
        digest = self.compute_content_hash()
        return self.with_revision(self._revision, content_hash=digest)

    def with_revision(self, revision: int | None = None, **updates: Any) -> StateSpace:
        raw_keys = frozenset(updates.keys())
        A = updates.pop("A", self._A)
        B = updates.pop("B", self._B)
        C = updates.pop("C", self._C)
        D = updates.pop("D", self._D)
        dt = updates.pop("dt", self._dt)

        A_new = ensure_finite_float64(A, ndim=2, name="A")
        B_new = ensure_finite_float64(B, ndim=2, name="B")
        C_new = ensure_finite_float64(C, ndim=2, name="C")
        n_new, m_new, p_new = A_new.shape[0], B_new.shape[1], C_new.shape[0]

        state_names = updates.pop(
            "state_names", self._state_names if n_new == self.n_states else None
        )
        input_names = updates.pop(
            "input_names", self._input_names if m_new == self.n_inputs else None
        )
        output_names = updates.pop(
            "output_names", self._output_names if p_new == self.n_outputs else None
        )

        if "units" in updates:
            units = updates.pop("units")
        elif n_new == self.n_states and m_new == self.n_inputs and p_new == self.n_outputs:
            units = self._units
        else:
            units = {"time": self._units.get("time", "s")}

        id_val = updates.pop("id", self._id)
        provenance_val = updates.pop("provenance", self._provenance)
        schema_val = updates.pop("schema_version", self._schema_version)
        created_val = updates.pop("created_at", self._created_at)
        hash_provided = "content_hash" in raw_keys
        same_rev = (
            isinstance(revision, int)
            and not isinstance(revision, bool)
            and revision == self._revision
        )
        hash_val = updates.pop("content_hash", self._content_hash if same_rev else None)
        orders_val = updates.pop("matrix_orders", self._matrix_orders)
        if updates:
            raise ValidationError(
                message=f"Argumentos desconhecidos em StateSpace.with_revision: {sorted(updates.keys())}",
                parameters={"unknown_fields": sorted(updates.keys())},
            )

        new_rev = resolve_evolution_revision(
            self._revision,
            revision,
            raw_update_keys=raw_keys,
            allowed_same_revision_keys=frozenset({"content_hash", "provenance"}),
            sealed_content_hash=self._content_hash,
            content_hash_provided=hash_provided,
            content_hash_value=hash_val,
            cls_name="StateSpace",
        )

        out = StateSpace(
            A=A_new,
            B=B_new,
            C=C_new,
            D=D,
            dt=dt,
            id=id_val,
            revision=new_rev,
            state_names=state_names,
            input_names=input_names,
            output_names=output_names,
            units=units,
            provenance=provenance_val,
            schema_version=schema_val,
            created_at=created_val,
            content_hash=hash_val,
            matrix_orders=orders_val,
        )
        if (
            new_rev == self._revision
            and hash_provided
            and out.content_hash != out.compute_content_hash()
        ):
            raise ValidationError(
                message="content_hash fornecido não corresponde ao conteúdo canônico na mesma revisão.",
                parameters={"current_revision": self._revision},
            )
        return out

    def evolve(self, **updates: Any) -> StateSpace:
        rev = updates.pop("revision", None)
        return self.with_revision(rev, **updates)

    def to_dict(self, *, include_content_hash: bool = False) -> dict[str, Any]:
        payload = self._base_payload_for_hash()
        if self._content_hash is not None:
            payload["content_hash"] = self._content_hash
        elif include_content_hash:
            payload["content_hash"] = self.compute_content_hash()
        return ensure_json_finite(payload)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> StateSpace:
        if not isinstance(data, Mapping):
            raise ValidationError("StateSpace deve ser um objeto JSON.")
        required = {
            "schema_version",
            "id",
            "revision",
            "kind",
            "dt",
            "state_names",
            "input_names",
            "output_names",
            "matrices",
            "units",
            "provenance",
        }
        optional = {"created_at", "content_hash"}
        keys = set(data.keys())
        extra = keys - (required | optional)
        if extra:
            raise ValidationError(f"Campos extras proibidos em StateSpace: {sorted(extra)}")
        missing = required - keys
        if missing:
            raise ValidationError(f"Campos obrigatórios ausentes em StateSpace: {sorted(missing)}")

        if data["kind"] != "StateSpace":
            raise UnsupportedModelError(f"kind esperado 'StateSpace', recebido {data['kind']!r}.")

        validate_schema_version(data["schema_version"])

        matrices = data["matrices"]
        if not isinstance(matrices, Mapping) or set(matrices.keys()) != {"A", "B", "C", "D"}:
            raise ValidationError(
                "StateSpace.matrices deve conter exatamente as chaves A, B, C, D."
            )

        A = tensor_to_array(matrices["A"], expected_ndim=2, dtype="float64", strict_dtype=True)
        B = tensor_to_array(matrices["B"], expected_ndim=2, dtype="float64", strict_dtype=True)
        C = tensor_to_array(matrices["C"], expected_ndim=2, dtype="float64", strict_dtype=True)
        D = tensor_to_array(matrices["D"], expected_ndim=2, dtype="float64", strict_dtype=True)

        units = data["units"]
        if not isinstance(units, Mapping) or not {"time", "inputs", "outputs"}.issubset(
            units.keys()
        ):
            raise ValidationError("StateSpace.units requer campos 'time', 'inputs' e 'outputs'.")

        orders = {k: str(matrices[k]["order"]) for k in ("A", "B", "C", "D")}
        return cls(
            A=A,
            B=B,
            C=C,
            D=D,
            dt=data["dt"],
            id=data["id"],
            revision=data["revision"],
            state_names=data["state_names"],
            input_names=data["input_names"],
            output_names=data["output_names"],
            units=units,
            provenance=data["provenance"],
            schema_version=data["schema_version"],
            created_at=data.get("created_at"),
            content_hash=data.get("content_hash"),
            matrix_orders=orders,
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> StateSpace:
        return cls.from_dict(strict_json_loads(raw))


def _normalize_poly_matrix(
    raw: Any,
    *,
    name: str,
) -> tuple[tuple[tuple[np.ndarray, ...], ...], int, int]:
    """Normaliza entrada SISO (1D) ou MIMO (matriz p x m de polinômios 1D)."""
    if raw is None or isinstance(raw, (str, bytes, Mapping)):
        raise ValidationError(f"TransferFunction.{name} inválido.")

    # Detecta SISO 1D: [1.0, 2.0] ou np.ndarray 1D
    if isinstance(raw, np.ndarray) and raw.ndim == 1:
        arr = ensure_finite_float64(raw, ndim=1, name=f"{name}[0,0]")
        if arr.size == 0:
            raise ValidationError(f"Polinômio em {name} não pode ser vazio.")
        arr.setflags(write=False)
        return ((arr,),), 1, 1

    if (
        isinstance(raw, Sequence)
        and len(raw) > 0
        and all(
            isinstance(x, (int, float, np.integer, np.floating)) and not isinstance(x, bool)
            for x in raw
        )
    ):
        arr = ensure_finite_float64(raw, ndim=1, name=f"{name}[0,0]")
        arr.setflags(write=False)
        return ((arr,),), 1, 1

    if not isinstance(raw, Sequence) or len(raw) == 0:
        raise ValidationError(
            f"TransferFunction.{name} deve ser lista/matriz não vazia de polinômios."
        )

    rows: list[tuple[np.ndarray, ...]] = []
    expected_m: int | None = None
    for i, row in enumerate(raw):
        if not isinstance(row, Sequence) or isinstance(row, (str, bytes)) or len(row) == 0:
            raise ValidationError(
                f"TransferFunction.{name}[{i}] deve ser linha não vazia de polinômios."
            )
        if expected_m is None:
            expected_m = len(row)
        elif len(row) != expected_m:
            raise DimensionMismatchError(
                f"TransferFunction.{name} tem linhas de comprimentos diferentes ({expected_m} vs {len(row)})."
            )
        row_arrs: list[np.ndarray] = []
        for j, poly in enumerate(row):
            p_arr = ensure_finite_float64(poly, ndim=1, name=f"{name}[{i},{j}]")
            if p_arr.size == 0:
                raise ValidationError(f"Polinômio {name}[{i},{j}] não pode ser vazio.")
            p_arr.setflags(write=False)
            row_arrs.append(p_arr)
        rows.append(tuple(row_arrs))

    assert expected_m is not None
    return tuple(rows), len(rows), expected_m


class TransferFunction(_ImmutableModelBase):
    """Função de transferência contínua (s) ou discreta (z, z^-1), SISO e MIMO."""

    kind: str = "TransferFunction"
    _EXTERNAL_DELAY_FIELDS = frozenset(
        {
            "delay",
            "delay_s",
            "delay_seconds",
            "delay_samples",
            "input_delay",
            "output_delay",
            "transport_delay",
            "dead_time",
            "dead_time_s",
        }
    )

    def __init__(
        self,
        num: Any,
        den: Any,
        dt: float | None = None,
        *,
        variable: str | None = None,
        poly_order: str = "descending",
        id: str | None = None,
        revision: int = 0,
        input_names: Sequence[str] | None = None,
        output_names: Sequence[str] | None = None,
        units: Mapping[str, Any] | None = None,
        provenance: Mapping[str, Any] | Provenance | None = None,
        schema_version: str = "1.0.0",
        created_at: str | None = None,
    ) -> None:
        resolved_dt = validate_sample_time(dt)
        if variable is None:
            resolved_var = "s" if resolved_dt is None else "z"
        else:
            resolved_var = variable

        if resolved_dt is None:
            if resolved_var != "s":
                raise ValidationError(
                    message=f"Sistema contínuo (dt=None) requer variable='s', recebido {resolved_var!r}.",
                    parameters={"dt": None, "variable": resolved_var},
                )
        else:
            if resolved_var not in ("z", "z^-1"):
                raise ValidationError(
                    message=f"Sistema discreto (dt={resolved_dt}) requer variable 'z' ou 'z^-1', recebido {resolved_var!r}.",
                    parameters={"dt": resolved_dt, "variable": resolved_var},
                )

        if poly_order not in ("descending", "ascending"):
            raise ValidationError(
                f"poly_order inválido: {poly_order!r}. Use 'descending' ou 'ascending'."
            )

        num_mat, p_num, m_num = _normalize_poly_matrix(num, name="num")
        den_mat, p_den, m_den = _normalize_poly_matrix(den, name="den")
        if (p_num, m_num) != (p_den, m_den):
            raise DimensionMismatchError(
                message=f"Dimensões de num {(p_num, m_num)} e den {(p_den, m_den)} não coincidem.",
                parameters={"num_shape": [p_num, m_num], "den_shape": [p_den, m_den]},
            )

        for i in range(p_den):
            for j in range(m_den):
                if np.all(den_mat[i][j] == 0.0):
                    raise ValidationError(
                        message=f"Denominador identicamente nulo no canal ({i}, {j}).",
                        parameters={"output_index": i, "input_index": j},
                    )

        self._num = num_mat
        self._den = den_mat
        self._n_outputs = p_num
        self._n_inputs = m_num
        self._dt = resolved_dt
        self._variable = resolved_var
        self._poly_order = poly_order
        self._schema_version = validate_schema_version(schema_version)
        self._revision = validate_revision(revision)
        self._input_names = validate_name_list(
            input_names, m_num, prefix="u", field_name="input_names"
        )
        self._output_names = validate_name_list(
            output_names, p_num, prefix="y", field_name="output_names"
        )
        self._units = validate_units_dict(units, n_inputs=m_num, n_outputs=p_num, require_io=True)
        self._provenance = _normalize_provenance_mapping(provenance, "control_lab")
        if created_at is not None:
            validate_non_empty_str(created_at, field_name="created_at")
        self._created_at = created_at
        self._warnings = tuple(self._compute_conditioning_warnings())

        if id is None:
            digest = compute_canonical_sha256(
                {
                    "kind": self.kind,
                    "dt": self._dt,
                    "variable": self._variable,
                    "poly_order": self._poly_order,
                    "num": [[a.tolist() for a in row] for row in self._num],
                    "den": [[a.tolist() for a in row] for row in self._den],
                }
            )
            self._id = f"tf-{digest[:12]}"
        else:
            self._id = validate_non_empty_str(id, field_name="id")

        self._lock()

    def _compute_conditioning_warnings(self) -> list[WarningItem]:
        warnings_found: list[WarningItem] = []
        max_deg = 0
        max_ratio = 1.0
        near_singular_lead = False
        for i in range(self._n_outputs):
            for j in range(self._n_inputs):
                for poly, is_den in ((self._num[i][j], False), (self._den[i][j], True)):
                    deg = max(0, poly.size - 1)
                    max_deg = max(max_deg, deg)
                    nz = np.abs(poly[poly != 0.0])
                    if nz.size > 0:
                        ratio = float(np.max(nz)) / float(np.min(nz))
                        max_ratio = max(max_ratio, ratio)
                    if is_den and poly.size > 1:
                        lead = abs(float(poly[0] if self._poly_order == "descending" else poly[-1]))
                        pmax = float(np.max(np.abs(poly)))
                        if pmax > 0.0 and lead < 1e-12 * pmax:
                            near_singular_lead = True

        if max_deg >= 12 or max_ratio > 1e10 or near_singular_lead:
            warnings_found.append(
                WarningItem(
                    code="ILL_CONDITIONED_POLYNOMIAL",
                    message=(
                        "Função de transferência potencialmente mal condicionada "
                        f"(grau_max={max_deg}, razão_coeficientes={max_ratio:.3e})."
                    ),
                    details={
                        "max_degree": max_deg,
                        "max_coeff_ratio": max_ratio,
                        "near_singular_leading_den": near_singular_lead,
                    },
                )
            )
        return warnings_found

    @property
    def num(self) -> tuple[tuple[np.ndarray, ...], ...]:
        return tuple(tuple(readonly_copy(arr) for arr in row) for row in self._num)

    @property
    def den(self) -> tuple[tuple[np.ndarray, ...], ...]:
        return tuple(tuple(readonly_copy(arr) for arr in row) for row in self._den)

    @property
    def dt(self) -> float | None:
        return self._dt

    @property
    def variable(self) -> str:
        return self._variable

    @property
    def poly_order(self) -> str:
        return self._poly_order

    @property
    def id(self) -> str:
        return self._id

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def schema_version(self) -> str:
        return self._schema_version

    @property
    def input_names(self) -> tuple[str, ...]:
        return self._input_names

    @property
    def output_names(self) -> tuple[str, ...]:
        return self._output_names

    @property
    def units(self) -> dict[str, Any]:
        return copy.deepcopy(self._units)

    @property
    def provenance(self) -> dict[str, Any]:
        return copy.deepcopy(self._provenance)

    @property
    def created_at(self) -> str | None:
        return self._created_at

    @property
    def n_inputs(self) -> int:
        return self._n_inputs

    @property
    def n_outputs(self) -> int:
        return self._n_outputs

    @property
    def is_siso(self) -> bool:
        return self._n_inputs == 1 and self._n_outputs == 1

    @property
    def warnings(self) -> tuple[WarningItem, ...]:
        return self._warnings

    def assess_conditioning(self) -> dict[str, Any]:
        return {
            "is_ill_conditioned": len(self._warnings) > 0,
            "warnings": [w.to_dict() for w in self._warnings],
        }

    def _channel_descending_z_or_s(self, i: int, j: int) -> tuple[np.ndarray, np.ndarray]:
        num_ij = self._num[i][j].copy()
        den_ij = self._den[i][j].copy()
        if self._poly_order == "ascending":
            num_ij = num_ij[::-1]
            den_ij = den_ij[::-1]
        if self._variable == "z^-1":
            # num(z^-1)/den(z^-1) = (z^k * num_asc) / (z^k * den_asc)
            num_asc = self._num[i][j] if self._poly_order == "ascending" else self._num[i][j][::-1]
            den_asc = self._den[i][j] if self._poly_order == "ascending" else self._den[i][j][::-1]
            deg = max(num_asc.size, den_asc.size) - 1
            num_z: np.ndarray = np.zeros(deg + 1, dtype=np.float64)
            den_z: np.ndarray = np.zeros(deg + 1, dtype=np.float64)
            for idx, val in enumerate(num_asc):
                num_z[deg - idx] = val
            for idx, val in enumerate(den_asc):
                den_z[deg - idx] = val
            num_ij, den_ij = num_z[::-1], den_z[::-1]
        num_ij = np.trim_zeros(num_ij, "f")
        den_ij = np.trim_zeros(den_ij, "f")
        if num_ij.size == 0:
            num_ij = np.array([0.0], dtype=np.float64)
        if den_ij.size == 0:
            raise ValidationError(f"Denominador nulo no canal ({i}, {j}).")
        return num_ij, den_ij

    def reject_external_delay(self) -> None:
        """Guard realizations which cannot apply a separately declared delay."""
        for key in sorted(self._EXTERNAL_DELAY_FIELDS.intersection(self._provenance)):
            delay = self._provenance[key]
            if delay is not None and (type(delay) not in (int, float) or delay != 0):
                raise UnsupportedModelError(
                    f"A FT declara atraso externo ({key}), não representado pelos polinômios.",
                    next_step="Use uma FT sem atraso externo; atrasos discretos podem ser codificados em z^-1.",
                )

    def to_state_space(self) -> StateSpace:
        """Converte TransferFunction própria (SISO ou MIMO) em StateSpace com detecção de mal condicionamento."""
        A_blocks: list[np.ndarray] = []
        B_blocks: list[np.ndarray] = []
        C_blocks: list[np.ndarray] = []
        D_mat: np.ndarray = np.zeros((self._n_outputs, self._n_inputs), dtype=np.float64)
        extra_warnings: list[dict[str, Any]] = [w.to_dict() for w in self._warnings]

        for i in range(self._n_outputs):
            for j in range(self._n_inputs):
                num_ij, den_ij = self._channel_descending_z_or_s(i, j)
                if num_ij.size > den_ij.size:
                    raise UnsupportedModelError(
                        message=f"Função de transferência imprópria no canal ({i}, {j}): grau(num) > grau(den).",
                        parameters={
                            "output": i,
                            "input": j,
                            "deg_num": num_ij.size - 1,
                            "deg_den": den_ij.size - 1,
                        },
                    )
                den_max = float(np.max(np.abs(den_ij)))
                if (
                    abs(float(den_ij[0])) <= 1e-15 * max(1.0, den_max)
                    if den_ij.size > 1
                    else float(den_ij[0]) == 0.0
                ):
                    raise ValidationError(
                        f"Coeficiente líder do denominador próximo de zero no canal ({i}, {j})."
                    )

                # Canais nulos ou puramente estáticos não têm dinâmica: evitar scipy.signal.tf2ss
                # (que fabrica polo espúrio em 0.0 e emite BadCoefficients).
                if np.all(num_ij == 0.0):
                    D_mat[i, j] = 0.0
                    continue
                if den_ij.size == 1:
                    d_val = float(num_ij[0] / den_ij[0])
                    if not math.isfinite(d_val):
                        raise ValidationError(f"Ganho estático não finito no canal ({i}, {j}).")
                    D_mat[i, j] = d_val
                    continue

                A_ij, B_ij, C_ij, D_ij = scipy.signal.tf2ss(num_ij, den_ij)
                if A_ij.shape[0] >= 2:
                    cond_a = float(np.linalg.cond(A_ij))
                    if not math.isfinite(cond_a) or cond_a > 1e10:
                        extra_warnings.append(
                            WarningItem(
                                code="ILL_CONDITIONED_CONVERSION",
                                message=f"Realização de estado mal condicionada no canal ({i}, {j}): cond(A)={cond_a:.3e}.",
                                details={
                                    "channel": [i, j],
                                    "cond_A": cond_a if math.isfinite(cond_a) else -1.0,
                                },
                            ).to_dict()
                        )
                n_ij = A_ij.shape[0]
                if n_ij > 0:
                    A_blocks.append(A_ij)
                    B_full = np.zeros((n_ij, self._n_inputs), dtype=np.float64)
                    B_full[:, [j]] = B_ij
                    B_blocks.append(B_full)
                    C_full = np.zeros((self._n_outputs, n_ij), dtype=np.float64)
                    C_full[[i], :] = C_ij
                    C_blocks.append(C_full)
                D_mat[i, j] = float(D_ij[0, 0])

        if A_blocks:
            n_tot = sum(blk.shape[0] for blk in A_blocks)
            A_tot = np.zeros((n_tot, n_tot), dtype=np.float64)
            offset = 0
            for blk in A_blocks:
                k = blk.shape[0]
                A_tot[offset : offset + k, offset : offset + k] = blk
                offset += k
            B_tot = np.vstack(B_blocks)
            C_tot = np.hstack(C_blocks)
        else:
            A_tot = np.zeros((0, 0), dtype=np.float64)
            B_tot = np.zeros((0, self._n_inputs), dtype=np.float64)
            C_tot = np.zeros((self._n_outputs, 0), dtype=np.float64)

        prov = copy.deepcopy(self._provenance)
        prov["converted_from"] = {
            "kind": "TransferFunction",
            "id": self._id,
            "revision": self._revision,
        }
        if extra_warnings:
            prov["conversion_warnings"] = extra_warnings

        return StateSpace(
            A=A_tot,
            B=B_tot,
            C=C_tot,
            D=D_mat,
            dt=self._dt,
            input_names=self._input_names,
            output_names=self._output_names,
            units=self._units,
            provenance=prov,
        )

    @classmethod
    def from_state_space(cls, ss: StateSpace) -> TransferFunction:
        if not isinstance(ss, StateSpace):
            raise UnsupportedModelError("from_state_space requer uma instância StateSpace.")
        p, m = ss.n_outputs, ss.n_inputs
        num_grid: list[list[np.ndarray]] = [[np.array([0.0]) for _ in range(m)] for _ in range(p)]
        den_grid: list[list[np.ndarray]] = [[np.array([1.0]) for _ in range(m)] for _ in range(p)]
        if ss.n_states == 0:
            for i in range(p):
                for j in range(m):
                    num_grid[i][j] = np.array([float(ss.D[i, j])], dtype=np.float64)
                    den_grid[i][j] = np.array([1.0], dtype=np.float64)
        else:
            for j in range(m):
                nums_j, den_j = scipy.signal.ss2tf(ss.A, ss.B, ss.C, ss.D, input=j)
                den_clean = np.trim_zeros(np.asarray(den_j, dtype=np.float64), "f")
                if den_clean.size == 0:
                    den_clean = np.array([1.0], dtype=np.float64)
                for i in range(p):
                    num_clean = np.trim_zeros(np.asarray(nums_j[i], dtype=np.float64), "f")
                    if num_clean.size == 0:
                        num_clean = np.array([0.0], dtype=np.float64)
                    num_grid[i][j] = num_clean
                    den_grid[i][j] = den_clean
        prov = ss.provenance
        prov["converted_from"] = {"kind": "StateSpace", "id": ss.id, "revision": ss.revision}
        return cls(
            num=num_grid,
            den=den_grid,
            dt=ss.dt,
            variable="s" if ss.dt is None else "z",
            poly_order="descending",
            input_names=ss.input_names,
            output_names=ss.output_names,
            units=ss.units,
            provenance=prov,
        )

    def with_revision(self, revision: int | None = None, **updates: Any) -> TransferFunction:
        raw_keys = frozenset(updates.keys())
        kwargs = dict(
            num=updates.pop("num", self._num),
            den=updates.pop("den", self._den),
            dt=updates.pop("dt", self._dt),
            variable=updates.pop("variable", self._variable),
            poly_order=updates.pop("poly_order", self._poly_order),
            id=updates.pop("id", self._id),
            input_names=updates.pop("input_names", self._input_names),
            output_names=updates.pop("output_names", self._output_names),
            units=updates.pop("units", self._units),
            provenance=updates.pop("provenance", self._provenance),
            schema_version=updates.pop("schema_version", self._schema_version),
            created_at=updates.pop("created_at", self._created_at),
        )
        if updates:
            raise ValidationError(
                message=f"Argumentos desconhecidos em TransferFunction.with_revision: {sorted(updates.keys())}",
                parameters={"unknown_fields": sorted(updates.keys())},
            )
        new_rev = resolve_evolution_revision(
            self._revision,
            revision,
            raw_update_keys=raw_keys,
            cls_name="TransferFunction",
        )
        kwargs["revision"] = new_rev
        return TransferFunction(**kwargs)

    def evolve(self, **updates: Any) -> TransferFunction:
        rev = updates.pop("revision", None)
        return self.with_revision(rev, **updates)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self._schema_version,
            "id": self._id,
            "revision": self._revision,
            "kind": self.kind,
            "dt": self._dt,
            "variable": self._variable,
            "poly_order": self._poly_order,
            "input_names": list(self._input_names),
            "output_names": list(self._output_names),
            "num": [
                [array_to_tensor(a, dtype="float64", order="C") for a in row] for row in self._num
            ],
            "den": [
                [array_to_tensor(a, dtype="float64", order="C") for a in row] for row in self._den
            ],
            "units": copy.deepcopy(self._units),
            "warnings": [w.to_dict() for w in self._warnings],
            "provenance": copy.deepcopy(self._provenance),
        }
        if self._created_at is not None:
            payload["created_at"] = self._created_at
        return ensure_json_finite(payload)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TransferFunction:
        if not isinstance(data, Mapping):
            raise ValidationError("TransferFunction deve ser um objeto JSON.")
        if data.get("kind") != "TransferFunction":
            raise UnsupportedModelError(
                f"kind esperado 'TransferFunction', recebido {data.get('kind')!r}."
            )
        delay_fields = cls._EXTERNAL_DELAY_FIELDS.intersection(data)
        if delay_fields:
            raise UnsupportedModelError(
                f"A FT canônica não possui campos de atraso externo: {', '.join(sorted(delay_fields))}.",
            )
        for req in (
            "schema_version",
            "id",
            "revision",
            "dt",
            "variable",
            "poly_order",
            "num",
            "den",
            "units",
            "provenance",
        ):
            if req not in data:
                raise ValidationError(f"Campo obrigatório ausente em TransferFunction: {req!r}")
        validate_schema_version(data["schema_version"])
        num_raw = data["num"]
        den_raw = data["den"]
        if not isinstance(num_raw, list) or not isinstance(den_raw, list):
            raise ValidationError(
                "num e den em TransferFunction serializada devem ser matrizes 2D."
            )
        num_arrs = [
            [
                tensor_to_array(cell, expected_ndim=1, dtype="float64", strict_dtype=True)
                for cell in row
            ]
            for row in num_raw
        ]
        den_arrs = [
            [
                tensor_to_array(cell, expected_ndim=1, dtype="float64", strict_dtype=True)
                for cell in row
            ]
            for row in den_raw
        ]
        return cls(
            num=num_arrs,
            den=den_arrs,
            dt=data["dt"],
            variable=data["variable"],
            poly_order=data["poly_order"],
            id=data["id"],
            revision=data["revision"],
            input_names=data.get("input_names"),
            output_names=data.get("output_names"),
            units=data["units"],
            provenance=data["provenance"],
            schema_version=data["schema_version"],
            created_at=data.get("created_at"),
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> TransferFunction:
        return cls.from_dict(strict_json_loads(raw))
