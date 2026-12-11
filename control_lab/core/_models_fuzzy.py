"""Modelos canônicos Takagi–Sugeno e sistemas de inferência fuzzy."""

from __future__ import annotations

import copy
from typing import Any, Mapping, Sequence

import numpy as np

from control_lab.diagnostics import (
    DimensionMismatchError,
    HypothesisViolatedError,
    Provenance,
    UnsupportedModelError,
    ValidationError,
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
    validate_units_dict,
)

TS_MODEL_KINDS: tuple[str, ...] = (
    "ts_measured",
    "polytopic_uncertain",
    "ts_partially_observed",
)


_TS_KIND_SET = frozenset(TS_MODEL_KINDS)


PREMISE_MODES: tuple[str, ...] = (
    "all_measured",
    "partially_observed",
    "unknown_uncertain",
)


_PREMISE_MODE_SET = frozenset(PREMISE_MODES)


class TSStateSpace(_ImmutableModelBase):
    """Modelo Takagi-Sugeno ou politópico incerto com distinção semântica obrigatória (ADR-006)."""

    def __init__(
        self,
        vertices: Sequence[Mapping[str, Any]],
        *,
        kind: str = "ts_measured",
        dt: float | None = None,
        membership_spec: Mapping[str, Any],
        premise_availability: Mapping[str, Any],
        domain: Mapping[str, Any],
        id: str | None = None,
        revision: int = 0,
        state_names: Sequence[str] | None = None,
        input_names: Sequence[str] | None = None,
        output_names: Sequence[str] | None = None,
        units: Mapping[str, Any] | None = None,
        provenance: Mapping[str, Any] | Provenance | None = None,
        schema_version: str = "1.0.0",
        created_at: str | None = None,
    ) -> None:
        if kind not in _TS_KIND_SET:
            raise UnsupportedModelError(
                message=f"TSStateSpace.kind inválido: {kind!r}. Esperado um de {TS_MODEL_KINDS}.",
                parameters={"kind": kind},
            )

        if (
            not isinstance(vertices, Sequence)
            or isinstance(vertices, (str, bytes))
            or len(vertices) < 1
        ):
            raise ValidationError("TSStateSpace.vertices deve ser lista não vazia de vértices.")

        parsed_vertices: list[dict[str, Any]] = []
        seen_vertex_ids: set[str] = set()
        n: int | None = None
        m: int | None = None
        p: int | None = None

        for idx, v in enumerate(vertices):
            if not isinstance(v, Mapping):
                raise ValidationError(
                    f"vertices[{idx}] deve ser Mapping com vertex_id, A, B, C, D."
                )
            for req_k in ("vertex_id", "A", "B", "C", "D"):
                if req_k not in v:
                    raise ValidationError(
                        f"Campo obrigatório ausente em vertices[{idx}]: {req_k!r}"
                    )
            vid = validate_non_empty_str(v["vertex_id"], field_name=f"vertices[{idx}].vertex_id")
            if vid in seen_vertex_ids:
                raise ValidationError(f"vertex_id duplicado em TSStateSpace: {vid!r}")
            seen_vertex_ids.add(vid)

            orders = {"A": "C", "B": "C", "C": "C", "D": "C"}
            mats: dict[str, np.ndarray] = {}
            for mkey in ("A", "B", "C", "D"):
                raw_m = v[mkey]
                if isinstance(raw_m, Mapping) and "shape" in raw_m and "data" in raw_m:
                    orders[mkey] = str(raw_m.get("order", "C"))
                    mats[mkey] = tensor_to_array(
                        raw_m, expected_ndim=2, dtype="float64", strict_dtype=True
                    )
                else:
                    mats[mkey] = ensure_finite_float64(
                        raw_m, ndim=2, name=f"vertices[{idx}].{mkey}"
                    )

            A_v, B_v, C_v, D_v = mats["A"], mats["B"], mats["C"], mats["D"]
            if A_v.shape[0] != A_v.shape[1]:
                raise DimensionMismatchError(
                    f"vertices[{idx}].A deve ser quadrada, recebido {A_v.shape}."
                )
            nv, mv, pv = A_v.shape[0], B_v.shape[1], C_v.shape[0]
            if B_v.shape != (nv, mv) or C_v.shape != (pv, nv) or D_v.shape != (pv, mv):
                raise DimensionMismatchError(
                    f"Dimensões incompatíveis dentro de vertices[{idx}]: A={A_v.shape}, B={B_v.shape}, C={C_v.shape}, D={D_v.shape}."
                )

            if n is None:
                n, m, p = nv, mv, pv
            elif (nv, mv, pv) != (n, m, p):
                raise DimensionMismatchError(
                    message=(
                        f"Todos os vértices de TSStateSpace devem ter dimensões idênticas; "
                        f"vértice 0 tem (n={n}, m={m}, p={p}), vértice {idx} tem (n={nv}, m={mv}, p={pv})."
                    ),
                    parameters={"expected": [n, m, p], "actual": [nv, mv, pv]},
                )

            for arr in (A_v, B_v, C_v, D_v):
                arr.setflags(write=False)

            parsed_vertices.append(
                {
                    "vertex_id": vid,
                    "A": A_v,
                    "B": B_v,
                    "C": C_v,
                    "D": D_v,
                    "_orders": orders,
                }
            )

        assert n is not None and m is not None and p is not None

        # Valida membership_spec
        if not isinstance(membership_spec, Mapping):
            raise ValidationError("membership_spec deve ser Mapping.")
        for req in ("version", "premise_variables", "sum_to_one_domain"):
            if req not in membership_spec:
                raise ValidationError(f"Campo obrigatório ausente em membership_spec: {req!r}")
        clean_ms = ensure_json_finite(dict(membership_spec), path="$.membership_spec")
        validate_non_empty_str(clean_ms["version"], field_name="membership_spec.version")
        if not isinstance(clean_ms["premise_variables"], list) or not all(
            isinstance(x, str) and len(x) > 0 for x in clean_ms["premise_variables"]
        ):
            raise ValidationError(
                "membership_spec.premise_variables deve ser lista de strings não vazias."
            )
        if not isinstance(clean_ms["sum_to_one_domain"], bool):
            raise ValidationError("membership_spec.sum_to_one_domain deve ser booleano.")
        if "functions" in clean_ms and not isinstance(clean_ms["functions"], list):
            raise ValidationError("membership_spec.functions deve ser uma lista de dicts.")

        # Valida premise_availability
        if not isinstance(premise_availability, Mapping):
            raise ValidationError("premise_availability deve ser Mapping.")
        pa_allowed = {
            "mode",
            "measured_premises",
            "unmeasured_premises",
            "estimator_required_for_pdc",
        }
        pa_extra = set(premise_availability.keys()) - pa_allowed
        if pa_extra:
            raise ValidationError(
                f"Campos extras proibidos em premise_availability: {sorted(pa_extra)}"
            )
        for req in ("mode", "measured_premises", "unmeasured_premises"):
            if req not in premise_availability:
                raise ValidationError(f"Campo obrigatório ausente em premise_availability: {req!r}")
        clean_pa = ensure_json_finite(dict(premise_availability), path="$.premise_availability")
        mode = clean_pa["mode"]
        if mode not in _PREMISE_MODE_SET:
            raise ValidationError(f"premise_availability.mode inválido: {mode!r}")
        measured = clean_pa["measured_premises"]
        unmeasured = clean_pa["unmeasured_premises"]
        if not isinstance(measured, list) or not all(isinstance(x, str) for x in measured):
            raise ValidationError(
                "premise_availability.measured_premises deve ser lista de strings."
            )
        if not isinstance(unmeasured, list) or not all(isinstance(x, str) for x in unmeasured):
            raise ValidationError(
                "premise_availability.unmeasured_premises deve ser lista de strings."
            )
        if set(measured) & set(unmeasured):
            raise ValidationError(
                "Premissas não podem aparecer simultaneamente como medidas e não medidas."
            )
        if "estimator_required_for_pdc" in clean_pa and not isinstance(
            clean_pa["estimator_required_for_pdc"], bool
        ):
            raise ValidationError(
                "premise_availability.estimator_required_for_pdc deve ser booleano."
            )

        # Coerência semântica obrigatória (ADR-006 / Seção 4.3)
        req_premises = set(clean_ms["premise_variables"])
        est_req = clean_pa.get("estimator_required_for_pdc")
        if kind == "ts_measured":
            if mode != "all_measured":
                raise HypothesisViolatedError(
                    f"Modelo 'ts_measured' exige premise_availability.mode='all_measured', recebido {mode!r}."
                )
            if unmeasured:
                raise HypothesisViolatedError(
                    "Modelo 'ts_measured' não pode possuir premissas em unmeasured_premises."
                )
            if not req_premises.issubset(set(measured)):
                raise HypothesisViolatedError(
                    "Modelo 'ts_measured' requer todas as premise_variables listadas em measured_premises."
                )
            if est_req is True:
                raise HypothesisViolatedError(
                    "Modelo 'ts_measured' com todas as premissas medidas não deve marcar estimator_required_for_pdc=True."
                )
        elif kind == "polytopic_uncertain":
            if mode != "unknown_uncertain":
                raise HypothesisViolatedError(
                    f"Modelo 'polytopic_uncertain' exige mode='unknown_uncertain', recebido {mode!r}."
                )
            if measured:
                raise HypothesisViolatedError(
                    "Modelo 'polytopic_uncertain' não pode declarar premissas convexas desconhecidas como medidas."
                )
            if est_req is False:
                raise HypothesisViolatedError(
                    "Modelo 'polytopic_uncertain' não pode declarar estimator_required_for_pdc=False."
                )
        elif kind == "ts_partially_observed":
            if mode != "partially_observed":
                raise HypothesisViolatedError(
                    f"Modelo 'ts_partially_observed' exige mode='partially_observed', recebido {mode!r}."
                )
            if not unmeasured:
                raise HypothesisViolatedError(
                    "Modelo 'ts_partially_observed' deve declarar ao menos uma premissa em unmeasured_premises."
                )
            if est_req is False:
                raise HypothesisViolatedError(
                    "Modelo 'ts_partially_observed' requer estimador para premissas não medidas."
                )

        # Valida domain.bounds
        if not isinstance(domain, Mapping) or "bounds" not in domain:
            raise ValidationError("TSStateSpace.domain deve conter 'bounds'.")
        clean_dom = ensure_json_finite(dict(domain), path="$.domain")
        bounds = clean_dom["bounds"]
        if not isinstance(bounds, Mapping):
            raise ValidationError("TSStateSpace.domain.bounds deve ser Mapping.")
        for bname, bpair in bounds.items():
            if not isinstance(bpair, list) or len(bpair) != 2:
                raise ValidationError(f"domain.bounds[{bname!r}] deve ter formato [min, max].")
            lo, hi = bpair
            if (
                isinstance(lo, bool)
                or isinstance(hi, bool)
                or not isinstance(lo, (int, float))
                or not isinstance(hi, (int, float))
            ):
                raise ValidationError(f"Limites de domain.bounds[{bname!r}] devem ser numéricos.")
            if float(lo) > float(hi):
                raise ValidationError(
                    f"Limite inferior > superior em domain.bounds[{bname!r}]: [{lo}, {hi}]."
                )

        self._kind = kind
        self._dt = validate_sample_time(dt)
        self._vertices = tuple(parsed_vertices)
        self._membership_spec = clean_ms
        self._premise_availability = clean_pa
        self._domain = clean_dom
        self._n_states = n
        self._n_inputs = m
        self._n_outputs = p
        self._schema_version = validate_schema_version(schema_version)
        self._revision = validate_revision(revision)
        self._state_names = validate_name_list(state_names, n, prefix="x", field_name="state_names")
        self._input_names = validate_name_list(input_names, m, prefix="u", field_name="input_names")
        self._output_names = validate_name_list(
            output_names, p, prefix="y", field_name="output_names"
        )
        self._units = validate_units_dict(
            units, n_states=n, n_inputs=m, n_outputs=p, require_io=False
        )
        self._provenance = _normalize_provenance_mapping(provenance, "control_lab")
        if created_at is not None:
            validate_non_empty_str(created_at, field_name="created_at")
        self._created_at = created_at

        if id is None:
            digest = compute_canonical_sha256(
                {
                    "kind": self._kind,
                    "dt": self._dt,
                    "n_vertices": len(self._vertices),
                    "membership_spec": self._membership_spec,
                    "premise_availability": self._premise_availability,
                    "domain": self._domain,
                }
            )
            self._id = f"ts-{digest[:12]}"
        else:
            self._id = validate_non_empty_str(id, field_name="id")

        self._lock()

    @property
    def kind(self) -> str:
        return self._kind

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
    def vertices(self) -> tuple[dict[str, Any], ...]:
        return tuple(
            {
                "vertex_id": v["vertex_id"],
                "A": readonly_copy(v["A"]),
                "B": readonly_copy(v["B"]),
                "C": readonly_copy(v["C"]),
                "D": readonly_copy(v["D"]),
            }
            for v in self._vertices
        )

    @property
    def n_vertices(self) -> int:
        return len(self._vertices)

    @property
    def n_states(self) -> int:
        return self._n_states

    @property
    def n_inputs(self) -> int:
        return self._n_inputs

    @property
    def n_outputs(self) -> int:
        return self._n_outputs

    @property
    def membership_spec(self) -> dict[str, Any]:
        return copy.deepcopy(self._membership_spec)

    @property
    def premise_availability(self) -> dict[str, Any]:
        return copy.deepcopy(self._premise_availability)

    @property
    def domain(self) -> dict[str, Any]:
        return copy.deepcopy(self._domain)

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

    def with_revision(self, revision: int | None = None, **updates: Any) -> TSStateSpace:
        raw_keys = frozenset(updates.keys())
        kwargs = dict(
            vertices=updates.pop("vertices", self._vertices),
            kind=updates.pop("kind", self._kind),
            dt=updates.pop("dt", self._dt),
            membership_spec=updates.pop("membership_spec", self._membership_spec),
            premise_availability=updates.pop("premise_availability", self._premise_availability),
            domain=updates.pop("domain", self._domain),
            id=updates.pop("id", self._id),
            state_names=updates.pop("state_names", self._state_names),
            input_names=updates.pop("input_names", self._input_names),
            output_names=updates.pop("output_names", self._output_names),
            units=updates.pop("units", self._units),
            provenance=updates.pop("provenance", self._provenance),
            schema_version=updates.pop("schema_version", self._schema_version),
            created_at=updates.pop("created_at", self._created_at),
        )
        if updates:
            raise ValidationError(
                message=f"Argumentos desconhecidos em TSStateSpace.with_revision: {sorted(updates.keys())}",
                parameters={"unknown_fields": sorted(updates.keys())},
            )
        new_rev = resolve_evolution_revision(
            self._revision,
            revision,
            raw_update_keys=raw_keys,
            cls_name="TSStateSpace",
        )
        kwargs["revision"] = new_rev
        return TSStateSpace(**kwargs)

    def evolve(self, **updates: Any) -> TSStateSpace:
        rev = updates.pop("revision", None)
        return self.with_revision(rev, **updates)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self._schema_version,
            "id": self._id,
            "revision": self._revision,
            "kind": self._kind,
            "dt": self._dt,
            "membership_spec": copy.deepcopy(self._membership_spec),
            "premise_availability": copy.deepcopy(self._premise_availability),
            "domain": copy.deepcopy(self._domain),
            "vertices": [
                {
                    "vertex_id": v["vertex_id"],
                    "A": array_to_tensor(v["A"], dtype="float64", order=v["_orders"]["A"]),
                    "B": array_to_tensor(v["B"], dtype="float64", order=v["_orders"]["B"]),
                    "C": array_to_tensor(v["C"], dtype="float64", order=v["_orders"]["C"]),
                    "D": array_to_tensor(v["D"], dtype="float64", order=v["_orders"]["D"]),
                }
                for v in self._vertices
            ],
            "state_names": list(self._state_names),
            "input_names": list(self._input_names),
            "output_names": list(self._output_names),
            "units": copy.deepcopy(self._units),
            "provenance": copy.deepcopy(self._provenance),
        }
        if self._created_at is not None:
            payload["created_at"] = self._created_at
        return ensure_json_finite(payload)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TSStateSpace:
        if not isinstance(data, Mapping):
            raise ValidationError("TSStateSpace deve ser um objeto JSON.")
        required = {
            "schema_version",
            "id",
            "revision",
            "kind",
            "dt",
            "membership_spec",
            "premise_availability",
            "domain",
            "vertices",
            "state_names",
            "input_names",
            "output_names",
            "units",
            "provenance",
        }
        optional = {"created_at"}
        keys = set(data.keys())
        extra = keys - (required | optional)
        if extra:
            raise ValidationError(f"Campos extras proibidos em TSStateSpace: {sorted(extra)}")
        missing = required - keys
        if missing:
            raise ValidationError(
                f"Campos obrigatórios ausentes em TSStateSpace: {sorted(missing)}"
            )

        validate_schema_version(data["schema_version"])
        for idx, v in enumerate(data["vertices"]):
            if not isinstance(v, Mapping) or set(v.keys()) != {"vertex_id", "A", "B", "C", "D"}:
                raise ValidationError(
                    f"vertices[{idx}] deve conter exatamente vertex_id, A, B, C, D."
                )

        return cls(
            vertices=data["vertices"],
            kind=data["kind"],
            dt=data["dt"],
            membership_spec=data["membership_spec"],
            premise_availability=data["premise_availability"],
            domain=data["domain"],
            id=data["id"],
            revision=data["revision"],
            state_names=data["state_names"],
            input_names=data["input_names"],
            output_names=data["output_names"],
            units=data["units"],
            provenance=data["provenance"],
            schema_version=data["schema_version"],
            created_at=data.get("created_at"),
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> TSStateSpace:
        return cls.from_dict(strict_json_loads(raw))


class FuzzySystem(_ImmutableModelBase):
    """Sistema Fuzzy Mamdani/TS com distinção explícita entre aproximador estático e modelo dinâmico."""

    kind: str = "FuzzySystem"

    def __init__(
        self,
        *,
        inference_type: str = "mamdani",
        input_variables: Sequence[Mapping[str, Any]],
        output_variables: Sequence[Mapping[str, Any]],
        rules: Sequence[Mapping[str, Any]],
        operators: Mapping[str, str] | None = None,
        fml_profile: str = "IEEE-1855-2016",
        is_dynamic_model: bool = False,
        dynamic_semantics: Mapping[str, Any] | None = None,
        id: str | None = None,
        revision: int = 0,
        provenance: Mapping[str, Any] | Provenance | None = None,
        schema_version: str = "1.0.0",
        created_at: str | None = None,
    ) -> None:
        if inference_type not in ("mamdani", "ts"):
            raise ValidationError(
                f"inference_type inválido: {inference_type!r}. Esperado 'mamdani' ou 'ts'."
            )
        if not isinstance(is_dynamic_model, bool):
            raise ValidationError("is_dynamic_model deve ser booleano.")
        if is_dynamic_model and (
            dynamic_semantics is None or not isinstance(dynamic_semantics, Mapping)
        ):
            raise HypothesisViolatedError(
                message="FuzzySystem com is_dynamic_model=True exige dynamic_semantics explícita (estados e dinâmica identificados).",
                next_step="Mantenha is_dynamic_model=False para aproximadores estáticos ou declare dynamic_semantics.",
            )

        if (
            not isinstance(input_variables, Sequence)
            or isinstance(input_variables, (str, bytes))
            or len(input_variables) < 1
        ):
            raise ValidationError("FuzzySystem.input_variables deve ser lista não vazia.")
        if (
            not isinstance(output_variables, Sequence)
            or isinstance(output_variables, (str, bytes))
            or len(output_variables) < 1
        ):
            raise ValidationError("FuzzySystem.output_variables deve ser lista não vazia.")
        if not isinstance(rules, Sequence) or isinstance(rules, (str, bytes)):
            raise ValidationError("FuzzySystem.rules deve ser uma lista.")

        clean_inputs = self._validate_variables(
            input_variables, role="input", inference_type=inference_type
        )
        clean_outputs = self._validate_variables(
            output_variables, role="output", inference_type=inference_type
        )

        in_terms = {v["name"]: {t["name"] for t in v["terms"]} for v in clean_inputs}
        out_terms = {v["name"]: {t["name"] for t in v["terms"]} for v in clean_outputs}

        clean_rules: list[dict[str, Any]] = []
        for idx, r in enumerate(rules):
            if not isinstance(r, Mapping):
                raise ValidationError(f"FuzzySystem.rules[{idx}] deve ser Mapping.")
            cr = ensure_json_finite(dict(r), path=f"$.rules[{idx}]")
            ants = cr.get("antecedents")
            cons = cr.get("consequents")
            if not isinstance(ants, Mapping) or not isinstance(cons, Mapping):
                raise ValidationError(
                    f"rules[{idx}] requer mapeamentos 'antecedents' e 'consequents'."
                )
            for vname, tname in ants.items():
                if vname not in in_terms or tname not in in_terms[vname]:
                    raise ValidationError(
                        f"rules[{idx}] referencia antecedente desconhecido {vname}={tname}."
                    )
            for vname, tname in cons.items():
                if vname not in out_terms or tname not in out_terms[vname]:
                    raise ValidationError(
                        f"rules[{idx}] referencia consequente desconhecido {vname}={tname}."
                    )
            weight = cr.get("weight", 1.0)
            if (
                isinstance(weight, bool)
                or not isinstance(weight, (int, float))
                or not (0.0 < float(weight) <= 1.0)
            ):
                raise ValidationError(f"rules[{idx}].weight deve estar em (0, 1].")
            cr["weight"] = float(weight)
            clean_rules.append(cr)

        default_ops = (
            {
                "and": "min",
                "or": "max",
                "implication": "min",
                "aggregation": "max",
                "defuzzification": "centroid",
            }
            if inference_type == "mamdani"
            else {"and": "prod", "or": "probor", "defuzzification": "wtaver"}
        )
        clean_ops = dict(default_ops)
        if operators is not None:
            if not isinstance(operators, Mapping):
                raise ValidationError("operators deve ser Mapping str -> str.")
            for k, v in operators.items():
                validate_non_empty_str(k, field_name="operator key")
                validate_non_empty_str(v, field_name=f"operators[{k}]")
                clean_ops[k] = v

        validate_non_empty_str(fml_profile, field_name="fml_profile")

        self._inference_type = inference_type
        self._input_variables = tuple(clean_inputs)
        self._output_variables = tuple(clean_outputs)
        self._rules = tuple(clean_rules)
        self._operators = clean_ops
        self._fml_profile = fml_profile
        self._is_dynamic_model = is_dynamic_model
        self._dynamic_semantics = (
            ensure_json_finite(dict(dynamic_semantics), path="$.dynamic_semantics")
            if dynamic_semantics is not None
            else None
        )
        self._schema_version = validate_schema_version(schema_version)
        self._revision = validate_revision(revision)
        self._provenance = _normalize_provenance_mapping(provenance, "control_lab")
        if created_at is not None:
            validate_non_empty_str(created_at, field_name="created_at")
        self._created_at = created_at

        if id is None:
            digest = compute_canonical_sha256(
                {
                    "kind": self.kind,
                    "inference_type": self._inference_type,
                    "inputs": list(self._input_variables),
                    "outputs": list(self._output_variables),
                    "rules": list(self._rules),
                    "is_dynamic_model": self._is_dynamic_model,
                }
            )
            self._id = f"fuzzy-{digest[:12]}"
        else:
            self._id = validate_non_empty_str(id, field_name="id")

        self._lock()

    @staticmethod
    def _validate_variables(
        variables: Sequence[Mapping[str, Any]],
        *,
        role: str,
        inference_type: str,
    ) -> list[dict[str, Any]]:
        seen_names: set[str] = set()
        out: list[dict[str, Any]] = []
        for idx, var in enumerate(variables):
            if not isinstance(var, Mapping):
                raise ValidationError(f"{role}_variables[{idx}] deve ser Mapping.")
            cv = ensure_json_finite(dict(var), path=f"$.{role}_variables[{idx}]")
            name = validate_non_empty_str(
                cv.get("name"), field_name=f"{role}_variables[{idx}].name"
            )
            if name in seen_names:
                raise ValidationError(f"Variável duplicada em {role}_variables: {name!r}")
            seen_names.add(name)

            univ = cv.get("universe")
            if not isinstance(univ, list) or len(univ) != 2:
                raise ValidationError(f"{role}_variables[{idx}].universe deve ser [min, max].")
            lo, hi = univ
            if (
                isinstance(lo, bool)
                or isinstance(hi, bool)
                or not isinstance(lo, (int, float))
                or not isinstance(hi, (int, float))
            ):
                raise ValidationError(f"Limites do universo de {name} devem ser numéricos.")
            if float(lo) >= float(hi):
                raise ValidationError(f"Universo de {name} deve satisfazer min < max.")

            terms = cv.get("terms")
            if not isinstance(terms, list) or len(terms) < 1:
                raise ValidationError(f"{role}_variables[{idx}].terms deve ser lista não vazia.")
            seen_terms: set[str] = set()
            for t_idx, term in enumerate(terms):
                if not isinstance(term, Mapping):
                    raise ValidationError(f"{name}.terms[{t_idx}] deve ser Mapping.")
                tname = validate_non_empty_str(
                    term.get("name"), field_name=f"{name}.terms[{t_idx}].name"
                )
                if tname in seen_terms:
                    raise ValidationError(f"Termo duplicado {tname!r} na variável {name!r}.")
                seen_terms.add(tname)
                if role == "output" and inference_type == "ts":
                    if "type" not in term and "params" not in term and "coefficients" not in term:
                        raise ValidationError(
                            f"Termo TS de saída {name}.{tname} exige 'type'/'params' ou 'coefficients'."
                        )
                else:
                    if "mf" not in term and "type" not in term:
                        raise ValidationError(f"Termo {name}.{tname} exige 'mf' ou 'type'.")
            out.append(cv)
        return out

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
    def inference_type(self) -> str:
        return self._inference_type

    @property
    def input_variables(self) -> tuple[dict[str, Any], ...]:
        return copy.deepcopy(self._input_variables)

    @property
    def output_variables(self) -> tuple[dict[str, Any], ...]:
        return copy.deepcopy(self._output_variables)

    @property
    def rules(self) -> tuple[dict[str, Any], ...]:
        return copy.deepcopy(self._rules)

    @property
    def operators(self) -> dict[str, str]:
        return dict(self._operators)

    @property
    def fml_profile(self) -> str:
        return self._fml_profile

    @property
    def is_dynamic_model(self) -> bool:
        return self._is_dynamic_model

    @property
    def dynamic_semantics(self) -> dict[str, Any] | None:
        return copy.deepcopy(self._dynamic_semantics)

    @property
    def provenance(self) -> dict[str, Any]:
        return copy.deepcopy(self._provenance)

    @property
    def created_at(self) -> str | None:
        return self._created_at

    def with_revision(self, revision: int | None = None, **updates: Any) -> FuzzySystem:
        raw_keys = frozenset(updates.keys())
        kwargs = dict(
            inference_type=updates.pop("inference_type", self._inference_type),
            input_variables=updates.pop("input_variables", self._input_variables),
            output_variables=updates.pop("output_variables", self._output_variables),
            rules=updates.pop("rules", self._rules),
            operators=updates.pop("operators", self._operators),
            fml_profile=updates.pop("fml_profile", self._fml_profile),
            is_dynamic_model=updates.pop("is_dynamic_model", self._is_dynamic_model),
            dynamic_semantics=updates.pop("dynamic_semantics", self._dynamic_semantics),
            id=updates.pop("id", self._id),
            provenance=updates.pop("provenance", self._provenance),
            schema_version=updates.pop("schema_version", self._schema_version),
            created_at=updates.pop("created_at", self._created_at),
        )
        if updates:
            raise ValidationError(
                message=f"Argumentos desconhecidos em FuzzySystem.with_revision: {sorted(updates.keys())}",
                parameters={"unknown_fields": sorted(updates.keys())},
            )
        new_rev = resolve_evolution_revision(
            self._revision,
            revision,
            raw_update_keys=raw_keys,
            cls_name="FuzzySystem",
        )
        kwargs["revision"] = new_rev
        return FuzzySystem(**kwargs)

    def evolve(self, **updates: Any) -> FuzzySystem:
        rev = updates.pop("revision", None)
        return self.with_revision(rev, **updates)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self._schema_version,
            "id": self._id,
            "revision": self._revision,
            "kind": self.kind,
            "inference_type": self._inference_type,
            "fml_profile": self._fml_profile,
            "is_dynamic_model": self._is_dynamic_model,
            "input_variables": copy.deepcopy(list(self._input_variables)),
            "output_variables": copy.deepcopy(list(self._output_variables)),
            "rules": copy.deepcopy(list(self._rules)),
            "operators": dict(self._operators),
            "provenance": copy.deepcopy(self._provenance),
        }
        if self._dynamic_semantics is not None:
            payload["dynamic_semantics"] = copy.deepcopy(self._dynamic_semantics)
        if self._created_at is not None:
            payload["created_at"] = self._created_at
        return ensure_json_finite(payload)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> FuzzySystem:
        if not isinstance(data, Mapping):
            raise ValidationError("FuzzySystem deve ser um objeto JSON.")
        if data.get("kind") != "FuzzySystem":
            raise UnsupportedModelError(
                f"kind esperado 'FuzzySystem', recebido {data.get('kind')!r}."
            )
        for req in (
            "schema_version",
            "id",
            "revision",
            "inference_type",
            "input_variables",
            "output_variables",
            "rules",
            "provenance",
        ):
            if req not in data:
                raise ValidationError(f"Campo obrigatório ausente em FuzzySystem: {req!r}")
        validate_schema_version(data["schema_version"])
        return cls(
            inference_type=data["inference_type"],
            input_variables=data["input_variables"],
            output_variables=data["output_variables"],
            rules=data["rules"],
            operators=data.get("operators"),
            fml_profile=data.get("fml_profile", "IEEE-1855-2016"),
            is_dynamic_model=data.get("is_dynamic_model", False),
            dynamic_semantics=data.get("dynamic_semantics"),
            id=data["id"],
            revision=data["revision"],
            provenance=data["provenance"],
            schema_version=data["schema_version"],
            created_at=data.get("created_at"),
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> FuzzySystem:
        return cls.from_dict(strict_json_loads(raw))
