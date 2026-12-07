"""Passive, revision-pinned SISO experiment definitions and run results."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from typing import Any, ClassVar

from control_lab.diagnostics import ResourceLimitError, ValidationError, ensure_json_finite
from control_lab.diagnostics import strict_json_dumps, strict_json_loads

from .models import StateSpace, TransferFunction, _ImmutableModelBase
from .controllers import DynamicController
from .tensors import validate_non_empty_str

METRICS_VERSION = "1.0.0"
EXPERIMENT_SCHEMA_VERSION = "1.0.0"
MAX_EXPERIMENT_STEPS = 10_000
MAX_STATE_DIMENSION = 128
METRIC_NAMES = frozenset({"iae", "peak_u", "peak_v", "overshoot_percent", "settling_time"})
_SERIES = frozenset({"t", "r", "y", "v", "u", "d"})
_MAX_REQUIREMENTS = 32
RefKey = tuple[str, str, int]
ExperimentPlant = StateSpace | TransferFunction
EXPERIMENT_PLANT_KINDS = ("StateSpace", "TransferFunction")


def _strict_object(
    value: Any, required: set[str], name: str, optional: set[str] | None = None,
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValidationError(f"{name} deve ser objeto.")
    d = dict(value)
    keys = set(d)
    if not required <= keys or keys - required - (optional or set()):
        raise ValidationError(f"{name}: campos obrigatórios ausentes ou campos desconhecidos.")
    return d


def _number(value: Any, name: str) -> float:
    if type(value) not in {float, int}:
        raise ValidationError(f"{name} deve ser numérico.")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValidationError(f"{name} deve ser finito em float64.") from exc
    if not math.isfinite(number):
        raise ValidationError(f"{name} deve ser finito em float64.")
    return number


def _index(value: Any, name: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValidationError(f"{name} deve ser inteiro de {low} a {high}.")
    return value


def _list(value: Any, name: str, *, minimum: int = 0, maximum: int) -> list[Any]:
    if not isinstance(value, list) or len(value) < minimum:
        raise ValidationError(f"{name}: lista ausente ou incompleta.")
    if len(value) > maximum:
        raise ResourceLimitError(f"{name} ultrapassa o limite de {maximum} itens.")
    return value


def experiment_ref_key(value: Any, expected_kind: str | tuple[str, ...]) -> RefKey:
    ref = _strict_object(value, {"kind", "id", "revision"}, "referência")
    kinds = (expected_kind,) if isinstance(expected_kind, str) else expected_kind
    kind = ref["kind"]
    if not isinstance(kind, str) or kind not in kinds:
        raise ValidationError(f"Referência deve apontar a {' ou '.join(kinds)}; recebido {kind!r}.")
    return (
        kind,
        validate_non_empty_str(ref["id"], field_name="referência.id"),
        _index(ref["revision"], "referência.revision", 0, 2**53 - 1),
    )


def experiment_object_key(obj: Any) -> RefKey:
    return (obj.kind, obj.id, obj.revision)


def _check_signal(value: Any, field: str, n_steps: int) -> None:
    spec = _strict_object(value, {"initial", "final", "index"}, field)
    for name in ("initial", "final"):
        _number(spec[name], f"{field}.{name}")
    _index(spec["index"], f"{field}.index", 0, n_steps)


class _ExperimentRecord(_ImmutableModelBase):
    kind: ClassVar[str]

    def __init__(self, data: Mapping[str, Any]) -> None:
        clean = ensure_json_finite(dict(data), path="$.experiment")
        self._validate(clean)
        self._id = clean["id"]
        self._revision = clean["revision"]
        self._canonical_json = strict_json_dumps(clean, sort_keys=True)
        self._lock()

    @classmethod
    def _validate(cls, data: dict[str, Any]) -> None:
        if data["kind"] != cls.kind:
            raise ValidationError(f"Esperado objeto {cls.kind}.")
        if data["schema_version"] != EXPERIMENT_SCHEMA_VERSION:
            raise ValidationError(f"Versão de schema não suportada: {data['schema_version']!r}.")
        if data["metrics_version"] != METRICS_VERSION:
            raise ValidationError(f"Versão de métricas não suportada: {data['metrics_version']!r}.")
        validate_non_empty_str(data["id"], field_name=f"{cls.kind}.id")
        _index(data["revision"], f"{cls.kind}.revision", 0, 2**53 - 1)

    @property
    def id(self) -> str:
        return self._id

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def schema_version(self) -> str:
        return EXPERIMENT_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        value: dict[str, Any] = strict_json_loads(self._canonical_json)
        return value


class ExperimentDefinition(_ExperimentRecord):
    """The complete immutable, versioned scientific input to an experiment."""

    kind = "ExperimentDefinition"

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExperimentDefinition:
        return cls(data)

    @classmethod
    def _validate(cls, data: dict[str, Any]) -> None:
        _strict_object(data, {
            "kind", "id", "revision", "schema_version", "dt", "n_steps", "plant_ref",
            "controller_refs", "scenarios", "units", "metrics_version",
        }, cls.kind, {"time_domain"})
        super()._validate(data)
        time_domain = data.get("time_domain", "discrete")
        if time_domain not in ("discrete", "continuous"):
            raise ValidationError("time_domain deve ser discrete ou continuous.")
        if _number(data["dt"], "dt") <= 0:
            raise ValidationError("dt deve ser positivo.")
        n_steps = _index(data["n_steps"], "n_steps", 2, MAX_EXPERIMENT_STEPS)
        plant = experiment_ref_key(data["plant_ref"], EXPERIMENT_PLANT_KINDS)
        candidates = [
            experiment_ref_key(ref, "DynamicController")
            for ref in _list(data["controller_refs"], "controller_refs", minimum=2, maximum=2)
        ]
        if len(set(candidates)) != 2:
            raise ValidationError("As duas referências de controladores devem ser distintas.")
        units = _strict_object(data["units"], {"output", "input"}, "unidades")
        for unit in ("output", "input"):
            if not isinstance(units[unit], str):
                raise ValidationError(f"units.{unit} deve ser string.")
        seen: set[str] = set()
        for index, raw in enumerate(_list(data["scenarios"], "scenarios", minimum=1, maximum=3)):
            scenario = _strict_object(raw, {"id", "x0", "reference"}, "cenário", {
                "plant_ref", "disturbance", "saturation", "requirements",
                "settling_fraction", "settling_absolute", "settling_window",
            })
            name = validate_non_empty_str(scenario["id"], field_name="cenário.id")
            if name in seen:
                raise ValidationError(f"Cenário duplicado: {name!r}.")
            seen.add(name)
            scenario_plant = plant
            if "plant_ref" in scenario:
                scenario_plant = experiment_ref_key(scenario["plant_ref"], EXPERIMENT_PLANT_KINDS)
                if index == 0 and scenario_plant != plant:
                    raise ValidationError("O primeiro cenário deve usar a planta nominal.")
            x0 = _list(
                scenario["x0"], "x0", minimum=0 if scenario_plant[0] == "TransferFunction" else 1,
                maximum=MAX_STATE_DIMENSION,
            )
            if scenario_plant[0] == "TransferFunction" and x0:
                raise ValidationError("Função de transferência exige repouso inicial: use x0=[].")
            for x in x0:
                _number(x, "x0")
            _check_signal(scenario["reference"], "reference", n_steps)
            if "disturbance" in scenario:
                _check_signal(scenario["disturbance"], "disturbance", n_steps)
                if scenario["disturbance"]["initial"] != 0:
                    raise ValidationError("A perturbação deve começar em zero.")
            ref_signal = scenario["reference"]
            if ref_signal["initial"] == ref_signal["final"] and scenario.get("settling_absolute") is None:
                raise ValidationError("Referência constante exige faixa absoluta de acomodação.")
            if scenario.get("saturation") is not None:
                if time_domain == "continuous":
                    raise ValidationError("O perfil contínuo nominal não admite saturação.")
                limits = _strict_object(scenario["saturation"], {"lower", "upper"}, "saturação")
                if _number(limits["lower"], "saturation.lower") > _number(
                    limits["upper"], "saturation.upper",
                ):
                    raise ValidationError("Limite inferior de saturação supera o superior.")
            if "settling_fraction" in scenario and not 0 < _number(
                scenario["settling_fraction"], "settling_fraction",
            ) <= 1:
                raise ValidationError("settling_fraction deve pertencer a (0, 1].")
            if scenario.get("settling_absolute") is not None and _number(
                scenario["settling_absolute"], "settling_absolute",
            ) <= 0:
                raise ValidationError("settling_absolute deve ser positivo.")
            if "settling_window" in scenario:
                _index(scenario["settling_window"], "settling_window", 2, n_steps + 1)
            for raw_req in _list(
                scenario.get("requirements", []), "requirements", maximum=_MAX_REQUIREMENTS,
            ):
                req = _strict_object(raw_req, {"metric", "sense", "limit", "tolerance"}, "requisito")
                if not isinstance(req["metric"], str) or req["metric"] not in METRIC_NAMES or req["sense"] not in ("lower", "upper"):
                    raise ValidationError("Métrica ou sentido do requisito desconhecido.")
                limit = _number(req["limit"], "limite do requisito")
                tol = _number(req["tolerance"], "tolerância do requisito")
                threshold = limit + tol if req["sense"] == "upper" else limit - tol
                if tol < 0 or not math.isfinite(threshold):
                    raise ValidationError("Tolerância negativa ou limite efetivo não finito.")

    def dependency_keys(self) -> set[RefKey]:
        data = self.to_dict()
        return {
            experiment_ref_key(data["plant_ref"], EXPERIMENT_PLANT_KINDS),
            *(experiment_ref_key(s["plant_ref"], EXPERIMENT_PLANT_KINDS)
              for s in data["scenarios"] if "plant_ref" in s),
            *(experiment_ref_key(r, "DynamicController") for r in data["controller_refs"]),
        }


class ExperimentResult(_ExperimentRecord):
    """Archived run kept separately from its configuration; no recomputation on restore."""

    kind = "ExperimentResult"

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExperimentResult:
        return cls(data)

    @classmethod
    def _validate(cls, data: dict[str, Any]) -> None:
        _strict_object(data, {
            "kind", "id", "revision", "schema_version", "definition_ref", "engine_version",
            "metrics_version", "cells",
        }, cls.kind, {"provenance"})
        super()._validate(data)
        if "provenance" in data and not isinstance(data["provenance"], dict):
            raise ValidationError("provenance deve ser objeto JSON.")
        experiment_ref_key(data["definition_ref"], "ExperimentDefinition")
        validate_non_empty_str(data["engine_version"], field_name="engine_version")
        for raw in _list(data["cells"], "cells", minimum=2, maximum=6):
            cell = _strict_object(raw, {
                "scenario_id", "controller_ref", "plant_ref", "status", "series", "metrics",
                "requirements", "diagnostics",
            }, "célula")
            validate_non_empty_str(cell["scenario_id"], field_name="scenario_id")
            experiment_ref_key(cell["controller_ref"], "DynamicController")
            experiment_ref_key(cell["plant_ref"], EXPERIMENT_PLANT_KINDS)
            if cell["status"] == "success":
                series = _strict_object(cell["series"], set(_SERIES), "series")
                columns = []
                for name in _SERIES:
                    column = _list(series[name], name, minimum=3, maximum=MAX_EXPERIMENT_STEPS + 1)
                    for x in column:
                        _number(x, name)
                    columns.append(len(column))
                if len(set(columns)) != 1:
                    raise ValidationError("Todas as séries do ensaio devem ter a mesma grade.")
                metrics = _strict_object(cell["metrics"], set(METRIC_NAMES), "metrics")
                for name, x in metrics.items():
                    if x is not None and _number(x, name) < 0:
                        raise ValidationError(f"Métrica {name} deve ser não negativa.")
            elif cell["status"] != "failure" or cell["series"] is not None or cell["metrics"] is not None:
                raise ValidationError("Célula sem sucesso não pode publicar séries ou métricas.")
            for raw_req in _list(
                cell["requirements"], "requirements", maximum=_MAX_REQUIREMENTS,
            ):
                req = _strict_object(raw_req, {"metric", "status", "value", "reason"}, "requisito")
                if not isinstance(req["metric"], str) or req["metric"] not in METRIC_NAMES or req["status"] not in (
                    "met", "not_met", "not_applicable", "no_result",
                ):
                    raise ValidationError("Métrica ou estado de requisito desconhecido.")
                if cell["status"] == "failure" and req["status"] != "no_result":
                    raise ValidationError("Célula falha não pode avaliar requisitos.")
                if req["value"] is not None:
                    _number(req["value"], "value")
                if not isinstance(req["reason"], str):
                    raise ValidationError("reason deve ser texto.")
                if req["status"] in ("not_applicable", "no_result") and (
                    req["value"] is not None or not req["reason"].strip()
                ):
                    raise ValidationError("Requisito sem valor precisa de justificativa.")
                if req["status"] == "met" and req["value"] is None:
                    raise ValidationError("Requisito atendido precisa de valor.")
            diagnostics = _list(cell["diagnostics"], "diagnostics", maximum=64)
            for raw_diag in diagnostics:
                diag = _strict_object(raw_diag, {"code", "message"}, "diagnóstico")
                validate_non_empty_str(diag["code"], field_name="code")
                validate_non_empty_str(diag["message"], field_name="message")
            if cell["status"] == "failure" and not diagnostics:
                raise ValidationError("Célula falha deve apresentar diagnóstico.")

    def validate_for_definition(self, definition: ExperimentDefinition) -> None:
        data = self.to_dict()
        config = definition.to_dict()
        if experiment_ref_key(data["definition_ref"], "ExperimentDefinition") != (
            experiment_object_key(definition)
        ):
            raise ValidationError("O resultado não aponta à revisão exata da definição.")
        expected = [(ref, scenario) for ref in config["controller_refs"] for scenario in config["scenarios"]]
        if len(expected) != len(data["cells"]):
            raise ValidationError("Quantidade de células não corresponde ao ensaio.")
        for cell, (ref, scenario) in zip(data["cells"], expected, strict=True):
            if (
                cell["controller_ref"] != ref or cell["scenario_id"] != scenario["id"]
                or cell["plant_ref"] != scenario.get("plant_ref", config["plant_ref"])
            ):
                raise ValidationError("Uma célula não corresponde às referências/revisões do ensaio.")
            requirements = scenario.get("requirements", [])
            if [req["metric"] for req in cell["requirements"]] != [req["metric"] for req in requirements]:
                raise ValidationError("Requisitos do resultado não correspondem à definição.")
            if cell["series"] is not None:
                self._validate_stored_evidence(cell, config, scenario, requirements)

    @staticmethod
    def _validate_stored_evidence(
        cell: dict[str, Any], config: dict[str, Any], scenario: dict[str, Any],
        requirements: list[dict[str, Any]],
    ) -> None:
        series = cell["series"]
        times = series["t"]
        if len(times) != config["n_steps"] + 1 or any(
            t != k * config["dt"] for k, t in enumerate(times)
        ):
            raise ValidationError("Grade temporal arquivada diverge da definição.")
        for name, step in (
            ("r", scenario["reference"]),
            ("d", scenario.get("disturbance", {"initial": 0, "final": 0, "index": 0})),
        ):
            if any(
                val != step["initial" if k < step["index"] else "final"]
                for k, val in enumerate(series[name])
            ):
                raise ValidationError(f"Sinal arquivado {name} diverge do degrau do cenário.")
        saturation = scenario.get("saturation")
        if saturation is not None:
            lower, upper = saturation["lower"], saturation["upper"]
            applied = (max(lower, min(v, upper)) for v in series["v"])
        else:
            applied = iter(series["v"])
        if any(u != expected for u, expected in zip(series["u"], applied, strict=True)):
            raise ValidationError("Atuação arquivada diverge do comando e do limitador do cenário.")
        for stored, criterion in zip(cell["requirements"], requirements, strict=True):
            metric = criterion["metric"]
            value = cell["metrics"][metric]
            if value is None:
                status = "not_met" if metric == "settling_time" else "not_applicable"
            else:
                limit, tolerance = criterion["limit"], criterion["tolerance"]
                met = value <= limit + tolerance if criterion["sense"] == "upper" else value >= limit - tolerance
                status = "met" if met else "not_met"
            if stored["status"] != status or stored["value"] != value:
                raise ValidationError(f"Resultado do requisito {metric!r} diverge da métrica e do limite.")


def validate_experiment_archive(
    models: Sequence[Any], controllers: Sequence[Any], experiments: Sequence[Any],
) -> None:
    """Reject absent/ambiguous exact revision dependencies before a project can be applied."""
    records = [x for x in experiments if isinstance(x, (ExperimentDefinition, ExperimentResult))]
    if any(isinstance(x, (ExperimentDefinition, ExperimentResult)) for x in (*models, *controllers)):
        raise ValidationError("Objetos de ensaio devem pertencer a experiments.json.")
    if not records:
        return  # Legacy projects keep their existing import semantics.
    # Delayed import: the numerical executor itself uses core types.
    from control_lab.statespace.experiment import validate_experiment_bindings

    available: dict[RefKey, Any] = {}
    used_tf_refs = {
        key for record in records if isinstance(record, ExperimentDefinition)
        for key in record.dependency_keys() if key[0] == "TransferFunction"
    }
    assets: list[ExperimentPlant | DynamicController] = [
        x for x in models if (
            isinstance(x, StateSpace)
            or (isinstance(x, TransferFunction) and experiment_object_key(x) in used_tf_refs)
        )
    ]
    assets.extend(x for x in controllers if isinstance(x, DynamicController))
    for obj in [*assets, *records]:
        key = experiment_object_key(obj)
        if key in available:
            raise ValidationError(f"Revisão duplicada no projeto de ensaio: {key!r}.")
        available[key] = obj
    plants = {
        experiment_object_key(x): x for x in assets if isinstance(x, (StateSpace, TransferFunction))
    }
    ctrls = {(x.id, x.revision): x for x in assets if isinstance(x, DynamicController)}
    for record in records:
        if isinstance(record, ExperimentDefinition):
            for key in record.dependency_keys():
                if key not in available:
                    raise ValidationError(f"Dependência exata do ensaio não encontrada: {key!r}.")
            validate_experiment_bindings(record.to_dict(), plants, ctrls)
        else:
            ref = experiment_ref_key(record.to_dict()["definition_ref"], "ExperimentDefinition")
            definition = available.get(ref)
            if not isinstance(definition, ExperimentDefinition):
                raise ValidationError(f"Definição exata do resultado não encontrada: {ref!r}.")
            record.validate_for_definition(definition)
