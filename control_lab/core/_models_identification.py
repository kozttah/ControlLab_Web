"""Dados amostrados e resultados canônicos de identificação."""

from __future__ import annotations

import copy
import math
from typing import Any, Mapping, Sequence

import numpy as np

from control_lab.diagnostics import (
    DimensionMismatchError,
    HypothesisViolatedError,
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
from ._models_fuzzy import (
    _TS_KIND_SET,
    TSStateSpace,
)
from ._models_linear import (
    StateSpace,
    TransferFunction,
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
    validate_units_dict,
)


class Dataset(_ImmutableModelBase):
    """Séries temporais experimentais t, u, y (SISO/MIMO) com verificação de amostragem."""

    kind: str = "Dataset"

    def __init__(
        self,
        t: Any,
        u: Any,
        y: Any,
        *,
        dt: float | None = None,
        require_uniform: bool = False,
        sampling_rtol: float = 1e-6,
        id: str | None = None,
        revision: int = 0,
        input_names: Sequence[str] | None = None,
        output_names: Sequence[str] | None = None,
        units: Mapping[str, Any] | None = None,
        provenance: Mapping[str, Any] | Provenance | None = None,
        schema_version: str = "1.0.0",
        created_at: str | None = None,
    ) -> None:
        t_arr = ensure_finite_float64(t, ndim=1, name="t")
        if t_arr.size < 1:
            raise ValidationError("Dataset.t deve conter pelo menos 1 amostra.")
        if t_arr.size >= 2 and not np.all(np.diff(t_arr) > 0.0):
            raise ValidationError(
                message="Dataset.t deve ser estritamente crescente.",
                next_step="Ordene e remova timestamps duplicados ou regressivos.",
            )

        u_raw = ensure_finite_float64(u, name="u")
        if u_raw.ndim == 1:
            u_arr = u_raw.reshape(-1, 1)
        elif u_raw.ndim == 2:
            u_arr = u_raw
        else:
            raise DimensionMismatchError(f"Dataset.u deve ser 1D ou 2D, recebido {u_raw.ndim}D.")

        y_raw = ensure_finite_float64(y, name="y")
        if y_raw.ndim == 1:
            y_arr = y_raw.reshape(-1, 1)
        elif y_raw.ndim == 2:
            y_arr = y_raw
        else:
            raise DimensionMismatchError(f"Dataset.y deve ser 1D ou 2D, recebido {y_raw.ndim}D.")

        n_samples = t_arr.shape[0]
        if u_arr.shape[0] != n_samples or y_arr.shape[0] != n_samples:
            raise DimensionMismatchError(
                message=(
                    f"Comprimento das séries incompatível: len(t)={n_samples}, "
                    f"u.shape[0]={u_arr.shape[0]}, y.shape[0]={y_arr.shape[0]}."
                ),
                parameters={"len_t": n_samples, "u_rows": u_arr.shape[0], "y_rows": y_arr.shape[0]},
            )
        if u_arr.shape[1] < 1 or y_arr.shape[1] < 1:
            raise DimensionMismatchError(
                "Dataset deve possuir ao menos 1 canal de entrada e 1 de saída."
            )

        for arr in (t_arr, u_arr, y_arr):
            arr.setflags(write=False)

        resolved_dt = validate_sample_time(dt)
        if sampling_rtol <= 0.0 or not math.isfinite(sampling_rtol):
            raise ValidationError("sampling_rtol deve ser finito > 0.")

        if n_samples >= 2:
            diffs = np.diff(t_arr)
            dt_mean = float(np.mean(diffs))
            dt_min = float(np.min(diffs))
            dt_max = float(np.max(diffs))
            ref_dt = resolved_dt if resolved_dt is not None else dt_mean
            deviations = np.abs(diffs - ref_dt)
            max_jitter = float(np.max(deviations))
            rel_jitter = float(max_jitter / ref_dt) if ref_dt > 0.0 else float("inf")
            irregular_idx = [
                int(i) for i in np.where(deviations > sampling_rtol * ref_dt)[0].tolist()
            ]
            is_uniform = len(irregular_idx) == 0
        else:
            dt_mean = resolved_dt if resolved_dt is not None else 0.0
            dt_min = dt_mean
            dt_max = dt_mean
            max_jitter = 0.0
            rel_jitter = 0.0
            irregular_idx = []
            is_uniform = True

        sampling_diag: dict[str, Any] = {
            "n_samples": int(n_samples),
            "is_uniform": bool(is_uniform),
            "dt_declared": resolved_dt,
            "dt_mean": dt_mean,
            "dt_min": dt_min,
            "dt_max": dt_max,
            "max_jitter": max_jitter,
            "rel_jitter": rel_jitter,
            "sampling_rtol": float(sampling_rtol),
            "irregular_count": len(irregular_idx),
        }

        if require_uniform and not is_uniform:
            raise ValidationError(
                message=f"Amostragem irregular detectada (rel_jitter={rel_jitter:.3e} > rtol={sampling_rtol:.3e}).",
                parameters=sampling_diag,
                next_step="Reamostre os dados ou desative require_uniform se usar método compatível.",
            )

        m = u_arr.shape[1]
        p = y_arr.shape[1]
        self._t = t_arr
        self._u = u_arr
        self._y = y_arr
        self._dt = resolved_dt
        self._sampling_diagnostics = sampling_diag
        self._schema_version = validate_schema_version(schema_version)
        self._revision = validate_revision(revision)
        self._input_names = validate_name_list(input_names, m, prefix="u", field_name="input_names")
        self._output_names = validate_name_list(
            output_names, p, prefix="y", field_name="output_names"
        )
        self._units = validate_units_dict(units, n_inputs=m, n_outputs=p, require_io=True)
        self._provenance = _normalize_provenance_mapping(provenance, "control_lab")
        if created_at is not None:
            validate_non_empty_str(created_at, field_name="created_at")
        self._created_at = created_at
        self._warnings: tuple[WarningItem, ...] = (
            (
                WarningItem(
                    code="NON_UNIFORM_SAMPLING",
                    message=f"Amostragem não uniforme detectada ({len(irregular_idx)} intervalos fora da tolerância).",
                    details=sampling_diag,
                ),
            )
            if not is_uniform
            else ()
        )

        if id is None:
            digest = compute_canonical_sha256(
                {
                    "kind": self.kind,
                    "t": array_to_tensor(self._t, dtype="float64", order="C"),
                    "u": array_to_tensor(self._u, dtype="float64", order="C"),
                    "y": array_to_tensor(self._y, dtype="float64", order="C"),
                }
            )
            self._id = f"ds-{digest[:12]}"
        else:
            self._id = validate_non_empty_str(id, field_name="id")

        self._lock()

    @property
    def t(self) -> np.ndarray:
        return readonly_copy(self._t)

    @property
    def u(self) -> np.ndarray:
        return readonly_copy(self._u)

    @property
    def y(self) -> np.ndarray:
        return readonly_copy(self._y)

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
    def n_samples(self) -> int:
        return int(self._t.shape[0])

    @property
    def n_inputs(self) -> int:
        return int(self._u.shape[1])

    @property
    def n_outputs(self) -> int:
        return int(self._y.shape[1])

    @property
    def is_uniform_sampling(self) -> bool:
        return bool(self._sampling_diagnostics["is_uniform"])

    @property
    def sampling_diagnostics(self) -> dict[str, Any]:
        return copy.deepcopy(self._sampling_diagnostics)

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
    def warnings(self) -> tuple[WarningItem, ...]:
        return self._warnings

    def train_val_split(
        self,
        *,
        train_fraction: float = 0.7,
        train_slice: slice | None = None,
        val_slice: slice | None = None,
    ) -> tuple[Dataset, Dataset]:
        """Divide Dataset em partições disjuntas de treino e validação."""
        n = self.n_samples
        if n < 2:
            raise ValidationError(
                "São necessárias pelo menos 2 amostras para particionar treino/validação."
            )
        if train_slice is None and val_slice is None:
            if not (0.0 < train_fraction < 1.0):
                raise ValidationError("train_fraction deve estar estritamente em (0, 1).")
            split_idx = max(1, min(n - 1, int(round(n * train_fraction))))
            train_idx = np.arange(0, split_idx)
            val_idx = np.arange(split_idx, n)
        elif train_slice is not None and val_slice is not None:
            all_idx = np.arange(n)
            train_idx = all_idx[train_slice]
            val_idx = all_idx[val_slice]
            if train_idx.size == 0 or val_idx.size == 0:
                raise ValidationError("Partições de treino e validação devem ser não vazias.")
            if set(train_idx.tolist()) & set(val_idx.tolist()):
                raise HypothesisViolatedError(
                    "Contaminação detectada: treino e validação possuem amostras sobrepostas."
                )
        else:
            raise ValidationError("Forneça ambos train_slice e val_slice ou nenhum.")

        prov_tr = copy.deepcopy(self._provenance)
        prov_tr["partition"] = {
            "role": "train",
            "parent_id": self._id,
            "parent_revision": self._revision,
        }
        prov_va = copy.deepcopy(self._provenance)
        prov_va["partition"] = {
            "role": "validation",
            "parent_id": self._id,
            "parent_revision": self._revision,
        }

        ds_train = Dataset(
            t=self._t[train_idx],
            u=self._u[train_idx],
            y=self._y[train_idx],
            dt=self._dt,
            id=f"{self._id}-train",
            revision=self._revision,
            input_names=self._input_names,
            output_names=self._output_names,
            units=self._units,
            provenance=prov_tr,
        )
        ds_val = Dataset(
            t=self._t[val_idx],
            u=self._u[val_idx],
            y=self._y[val_idx],
            dt=self._dt,
            id=f"{self._id}-val",
            revision=self._revision,
            input_names=self._input_names,
            output_names=self._output_names,
            units=self._units,
            provenance=prov_va,
        )
        return ds_train, ds_val

    def with_revision(self, revision: int | None = None, **updates: Any) -> Dataset:
        raw_keys = frozenset(updates.keys())
        kwargs = dict(
            t=updates.pop("t", self._t),
            u=updates.pop("u", self._u),
            y=updates.pop("y", self._y),
            dt=updates.pop("dt", self._dt),
            require_uniform=updates.pop("require_uniform", False),
            sampling_rtol=updates.pop("sampling_rtol", self._sampling_diagnostics["sampling_rtol"]),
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
                message=f"Argumentos desconhecidos em Dataset.with_revision: {sorted(updates.keys())}",
                parameters={"unknown_fields": sorted(updates.keys())},
            )
        new_rev = resolve_evolution_revision(
            self._revision,
            revision,
            raw_update_keys=raw_keys,
            cls_name="Dataset",
        )
        kwargs["revision"] = new_rev
        return Dataset(**kwargs)

    def evolve(self, **updates: Any) -> Dataset:
        rev = updates.pop("revision", None)
        return self.with_revision(rev, **updates)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self._schema_version,
            "id": self._id,
            "revision": self._revision,
            "kind": self.kind,
            "dt": self._dt,
            "input_names": list(self._input_names),
            "output_names": list(self._output_names),
            "t": array_to_tensor(self._t, dtype="float64", order="C"),
            "u": array_to_tensor(self._u, dtype="float64", order="C"),
            "y": array_to_tensor(self._y, dtype="float64", order="C"),
            "sampling_diagnostics": copy.deepcopy(self._sampling_diagnostics),
            "units": copy.deepcopy(self._units),
            "provenance": copy.deepcopy(self._provenance),
        }
        if self._created_at is not None:
            payload["created_at"] = self._created_at
        return ensure_json_finite(payload)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Dataset:
        if not isinstance(data, Mapping):
            raise ValidationError("Dataset deve ser um objeto JSON.")
        if data.get("kind") != "Dataset":
            raise UnsupportedModelError(f"kind esperado 'Dataset', recebido {data.get('kind')!r}.")
        for req in ("schema_version", "id", "revision", "t", "u", "y", "units", "provenance"):
            if req not in data:
                raise ValidationError(f"Campo obrigatório ausente em Dataset: {req!r}")
        validate_schema_version(data["schema_version"])
        return cls(
            t=tensor_to_array(data["t"], expected_ndim=1, dtype="float64", strict_dtype=True),
            u=tensor_to_array(data["u"], expected_ndim=2, dtype="float64", strict_dtype=True),
            y=tensor_to_array(data["y"], expected_ndim=2, dtype="float64", strict_dtype=True),
            dt=data.get("dt"),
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
    def from_json(cls, raw: str | bytes) -> Dataset:
        return cls.from_dict(strict_json_loads(raw))


class IdentifiedModel(_ImmutableModelBase):
    """Modelo identificado com partição treino/validação, métricas e diagnósticos de ruído/excitação."""

    kind: str = "IdentifiedModel"

    def __init__(
        self,
        model: StateSpace | TransferFunction | TSStateSpace | Mapping[str, Any],
        *,
        algorithm: str,
        dataset_ref: Mapping[str, Any] | None = None,
        partitions: Mapping[str, Any] | None = None,
        metrics: Mapping[str, Any] | None = None,
        noise_hypothesis: Mapping[str, Any] | None = None,
        excitation_diagnostics: Mapping[str, Any] | None = None,
        covariance: Any = None,
        residual_diagnostics: Mapping[str, Any] | None = None,
        id: str | None = None,
        revision: int = 0,
        provenance: Mapping[str, Any] | Provenance | None = None,
        schema_version: str = "1.0.0",
        created_at: str | None = None,
    ) -> None:
        if isinstance(model, (StateSpace, TransferFunction, TSStateSpace)):
            resolved_model = model
        elif isinstance(model, Mapping):
            resolved_model = ensure_json_finite(dict(model), path="$.model")
        else:
            raise UnsupportedModelError(f"IdentifiedModel.model inválido: {type(model).__name__}.")

        validate_non_empty_str(algorithm, field_name="algorithm")

        if dataset_ref is not None:
            if not isinstance(dataset_ref, Mapping) or "id" not in dataset_ref:
                raise ValidationError("IdentifiedModel.dataset_ref deve conter ao menos 'id'.")
            clean_ds_ref = ensure_json_finite(dict(dataset_ref), path="$.dataset_ref")
        else:
            clean_ds_ref = None

        clean_partitions = (
            ensure_json_finite(dict(partitions), path="$.partitions")
            if partitions is not None
            else {}
        )
        if "train_indices" in clean_partitions and "validation_indices" in clean_partitions:
            tr_set = set(clean_partitions["train_indices"])
            va_set = set(clean_partitions["validation_indices"])
            if tr_set & va_set:
                raise HypothesisViolatedError(
                    "Contaminação de partições em IdentifiedModel: train_indices e validation_indices se sobrepõem."
                )

        clean_metrics = (
            ensure_json_finite(dict(metrics), path="$.metrics") if metrics is not None else {}
        )
        clean_noise = (
            ensure_json_finite(dict(noise_hypothesis), path="$.noise_hypothesis")
            if noise_hypothesis is not None
            else {}
        )
        clean_excit = (
            ensure_json_finite(dict(excitation_diagnostics), path="$.excitation_diagnostics")
            if excitation_diagnostics is not None
            else {}
        )
        clean_resid = (
            ensure_json_finite(dict(residual_diagnostics), path="$.residual_diagnostics")
            if residual_diagnostics is not None
            else {}
        )

        if covariance is not None:
            cov_arr = ensure_finite_float64(covariance, ndim=2, name="covariance")
            if cov_arr.shape[0] != cov_arr.shape[1]:
                raise DimensionMismatchError("covariance deve ser matriz quadrada.")
            cov_arr.setflags(write=False)
        else:
            cov_arr = None

        self._model = resolved_model
        self._algorithm = algorithm
        self._dataset_ref = clean_ds_ref
        self._partitions = clean_partitions
        self._metrics = clean_metrics
        self._noise_hypothesis = clean_noise
        self._excitation_diagnostics = clean_excit
        self._covariance = cov_arr
        self._residual_diagnostics = clean_resid
        self._schema_version = validate_schema_version(schema_version)
        self._revision = validate_revision(revision)
        self._provenance = _normalize_provenance_mapping(provenance, algorithm)
        if created_at is not None:
            validate_non_empty_str(created_at, field_name="created_at")
        self._created_at = created_at

        if id is None:
            model_dict = self._model.to_dict() if hasattr(self._model, "to_dict") else self._model
            digest = compute_canonical_sha256(
                {
                    "kind": self.kind,
                    "algorithm": self._algorithm,
                    "model": model_dict,
                    "metrics": self._metrics,
                }
            )
            self._id = f"idmod-{digest[:12]}"
        else:
            self._id = validate_non_empty_str(id, field_name="id")

        self._lock()

    @property
    def model(self) -> StateSpace | TransferFunction | TSStateSpace | dict[str, Any]:
        return copy.deepcopy(self._model) if isinstance(self._model, dict) else self._model

    @property
    def algorithm(self) -> str:
        return self._algorithm

    @property
    def dataset_ref(self) -> dict[str, Any] | None:
        return copy.deepcopy(self._dataset_ref)

    @property
    def partitions(self) -> dict[str, Any]:
        return copy.deepcopy(self._partitions)

    @property
    def metrics(self) -> dict[str, Any]:
        return copy.deepcopy(self._metrics)

    @property
    def noise_hypothesis(self) -> dict[str, Any]:
        return copy.deepcopy(self._noise_hypothesis)

    @property
    def excitation_diagnostics(self) -> dict[str, Any]:
        return copy.deepcopy(self._excitation_diagnostics)

    @property
    def covariance(self) -> np.ndarray | None:
        return readonly_copy(self._covariance) if self._covariance is not None else None

    @property
    def residual_diagnostics(self) -> dict[str, Any]:
        return copy.deepcopy(self._residual_diagnostics)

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
    def provenance(self) -> dict[str, Any]:
        return copy.deepcopy(self._provenance)

    @property
    def created_at(self) -> str | None:
        return self._created_at

    def with_revision(self, revision: int | None = None, **updates: Any) -> IdentifiedModel:
        raw_keys = frozenset(updates.keys())
        kwargs = dict(
            model=updates.pop("model", self._model),
            algorithm=updates.pop("algorithm", self._algorithm),
            dataset_ref=updates.pop("dataset_ref", self._dataset_ref),
            partitions=updates.pop("partitions", self._partitions),
            metrics=updates.pop("metrics", self._metrics),
            noise_hypothesis=updates.pop("noise_hypothesis", self._noise_hypothesis),
            excitation_diagnostics=updates.pop(
                "excitation_diagnostics", self._excitation_diagnostics
            ),
            covariance=updates.pop("covariance", self._covariance),
            residual_diagnostics=updates.pop("residual_diagnostics", self._residual_diagnostics),
            id=updates.pop("id", self._id),
            provenance=updates.pop("provenance", self._provenance),
            schema_version=updates.pop("schema_version", self._schema_version),
            created_at=updates.pop("created_at", self._created_at),
        )
        if updates:
            raise ValidationError(
                message=f"Argumentos desconhecidos em IdentifiedModel.with_revision: {sorted(updates.keys())}",
                parameters={"unknown_fields": sorted(updates.keys())},
            )
        new_rev = resolve_evolution_revision(
            self._revision,
            revision,
            raw_update_keys=raw_keys,
            cls_name="IdentifiedModel",
        )
        kwargs["revision"] = new_rev
        return IdentifiedModel(**kwargs)

    def evolve(self, **updates: Any) -> IdentifiedModel:
        rev = updates.pop("revision", None)
        return self.with_revision(rev, **updates)

    def to_dict(self) -> dict[str, Any]:
        if isinstance(self._model, (StateSpace, TransferFunction, TSStateSpace)):
            model_payload: dict[str, Any] = self._model.to_dict()
        else:
            model_payload = copy.deepcopy(self._model)
        payload: dict[str, Any] = {
            "schema_version": self._schema_version,
            "id": self._id,
            "revision": self._revision,
            "kind": self.kind,
            "algorithm": self._algorithm,
            "model": model_payload,
            "dataset_ref": copy.deepcopy(self._dataset_ref),
            "partitions": copy.deepcopy(self._partitions),
            "metrics": copy.deepcopy(self._metrics),
            "noise_hypothesis": copy.deepcopy(self._noise_hypothesis),
            "excitation_diagnostics": copy.deepcopy(self._excitation_diagnostics),
            "residual_diagnostics": copy.deepcopy(self._residual_diagnostics),
            "provenance": copy.deepcopy(self._provenance),
        }
        if self._covariance is not None:
            payload["covariance"] = array_to_tensor(self._covariance, dtype="float64", order="C")
        if self._created_at is not None:
            payload["created_at"] = self._created_at
        return ensure_json_finite(payload)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> IdentifiedModel:
        if not isinstance(data, Mapping):
            raise ValidationError("IdentifiedModel deve ser um objeto JSON.")
        if data.get("kind") != "IdentifiedModel":
            raise UnsupportedModelError(
                f"kind esperado 'IdentifiedModel', recebido {data.get('kind')!r}."
            )
        for req in ("schema_version", "id", "revision", "algorithm", "model", "provenance"):
            if req not in data:
                raise ValidationError(f"Campo obrigatório ausente em IdentifiedModel: {req!r}")
        validate_schema_version(data["schema_version"])
        raw_model = data["model"]
        model_obj: Any = raw_model
        if isinstance(raw_model, Mapping):
            mkind = raw_model.get("kind")
            if mkind == "StateSpace":
                model_obj = StateSpace.from_dict(raw_model)
            elif mkind == "TransferFunction":
                model_obj = TransferFunction.from_dict(raw_model)
            elif mkind in _TS_KIND_SET:
                model_obj = TSStateSpace.from_dict(raw_model)

        cov = None
        if data.get("covariance") is not None:
            cov = tensor_to_array(
                data["covariance"], expected_ndim=2, dtype="float64", strict_dtype=True
            )

        return cls(
            model=model_obj,
            algorithm=data["algorithm"],
            dataset_ref=data.get("dataset_ref"),
            partitions=data.get("partitions"),
            metrics=data.get("metrics"),
            noise_hypothesis=data.get("noise_hypothesis"),
            excitation_diagnostics=data.get("excitation_diagnostics"),
            covariance=cov,
            residual_diagnostics=data.get("residual_diagnostics"),
            id=data["id"],
            revision=data["revision"],
            provenance=data["provenance"],
            schema_version=data["schema_version"],
            created_at=data.get("created_at"),
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> IdentifiedModel:
        return cls.from_dict(strict_json_loads(raw))
