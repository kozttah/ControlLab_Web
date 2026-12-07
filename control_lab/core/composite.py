"""Passive composition of registered TS observer and PDC laws."""

from collections.abc import Mapping
from typing import Any

import numpy as np

from control_lab.diagnostics import (
    DimensionMismatchError,
    HypothesisViolatedError,
    ValidationError,
    build_provenance,
)

from .controllers import DynamicController, PDCController
from .tensors import compute_canonical_sha256, ensure_finite_float64

SEPARATION_WARNING = (
    "O princípio da separação não garante estabilidade para a composição TS/não linear. "
    "Faça uma verificação conjunta ou simule em malha fechada; a realização nominal "
    "não é uma certificação nem a lei agendada completa."
)


def _names(raw: Any, name: str) -> list[str]:
    if not isinstance(raw, list) or any(not isinstance(x, str) or not x.strip() for x in raw):
        raise ValidationError(f"{name} deve ser uma lista de nomes não vazios.")
    if len(set(raw)) != len(raw):
        raise ValidationError(f"{name} contém nomes duplicados.")
    return raw


def _series(
    raw: Any, name: str, shape: tuple[int, int], count: int | None = None,
) -> list[np.ndarray]:
    if not isinstance(raw, list) or not raw:
        raise ValidationError(f"ts_observer.{name} deve conter uma lista não vazia de matrizes.")
    if count is not None and len(raw) != count:
        raise DimensionMismatchError(f"ts_observer.{name} deve possuir {count} matrizes.")
    result = [ensure_finite_float64(v, ndim=2, name=f"{name}[{i}]") for i, v in enumerate(raw)]
    if any(a.shape != shape for a in result):
        raise DimensionMismatchError(f"Cada matriz de ts_observer.{name} deve ter shape {shape}.")
    return result


def _mean(values: Any) -> np.ndarray:
    # Weight before adding so same-sign finite values near float64 max do not overflow.
    return np.sum([v / len(values) for v in values], axis=0)


def compose_pdc_observer_controller(pdc: PDCController, observer: DynamicController) -> DynamicController:
    """Return a canonical y→u controller plus passive, model-linked descriptions of both TS laws.

    The nominal realization is a representative only. The membership law is obtained
    from the exact plant revision referenced in provenance, not inferred from averages.
    """
    if not isinstance(pdc, PDCController) or not isinstance(observer, DynamicController):
        raise ValidationError("A composição exige PDCController e DynamicController canônicos.")
    if pdc.dt != observer.dt:
        raise HypothesisViolatedError("PDC e observador devem ter o mesmo domínio temporal e dt.")
    if observer.interconnection_scheme != "observer_based":
        raise HypothesisViolatedError("Selecione um observador TS, não um controlador de saída genérico.")
    obs = observer.provenance.get("ts_observer")
    if not isinstance(obs, Mapping) or observer.provenance.get("ts_observer_pdc_composite") is not None:
        raise ValidationError("O observador deve conter proveniência ts_observer não composta.")

    n, m = pdc.n_states, pdc.n_inputs
    if observer.n_states != n or observer.n_outputs != n:
        raise DimensionMismatchError("O observador deve estimar os mesmos n estados usados pelo PDC.")
    ports = observer.ports
    inputs = ports["inputs"]
    if (
        len(inputs) != 2 or {entry["role"] for entry in inputs} != {"y", "u_ff"}
        or len(ports["outputs"]) != 1 or ports["outputs"][0]["role"] != "aux"
        or not np.array_equal(observer.Cc, np.eye(n)) or np.any(observer.Dc)
    ):
        raise HypothesisViolatedError("O observador canônico deve expor (y, u) → x_hat sem alimentação direta.")
    by_role = {entry["role"]: entry["size"] for entry in inputs}
    p = int(by_role["y"])
    if by_role["u_ff"] != m:
        raise DimensionMismatchError("A porta de atuação do observador deve ter os mesmos m canais do PDC.")
    if pdc.state_coordinates and observer.state_names:
        mapped = tuple(x.removesuffix("_hat") for x in observer.state_names)
        if mapped != pdc.state_coordinates:
            raise HypothesisViolatedError("As coordenadas de estado do PDC e do observador divergem.")

    membership = pdc.membership_ref
    source = obs.get("plant_ref")
    if (
        not isinstance(source, Mapping)
        or source.get("id") != membership["model_id"]
        or type(source.get("revision")) is not int
        or source.get("revision") != membership["model_revision"]
        or obs.get("membership_version", membership["membership_version"]) != membership["membership_version"]
    ):
        raise HypothesisViolatedError("O observador e o PDC devem referenciar a mesma planta, revisão e base de pertinência.")
    measured = _names(obs.get("measured_premises"), "measured_premises")
    unmeasured = _names(obs.get("unmeasured_premises"), "unmeasured_premises")
    required = _names(pdc.measurement_requirements["required_premise_variables"], "required_premise_variables")
    kind = "ts_partially_observed" if unmeasured else "ts_measured"
    if (
        set(measured) & set(unmeasured)
        or not set(required) <= set(measured + unmeasured)
        or kind not in pdc.measurement_requirements["allowed_ts_kinds"]
    ):
        raise HypothesisViolatedError("Premissas ou tipo TS incompatíveis entre PDC e observador.")
    a_rules = _series(obs.get("measured_A_vertices"), "measured_A_vertices", (n, n))
    count = len(a_rules)
    c_rules = _series(obs.get("measured_C_vertices"), "measured_C_vertices", (p, n), count)
    l_rules = _series(obs.get("L_i"), "L_i", (n, p), count)
    declared_count = obs.get("n_measured_rules", count)
    plant_count = obs.get("n_plant_rules", pdc.n_rules)
    if (
        type(declared_count) is not int or declared_count != count
        or type(plant_count) is not int or plant_count != pdc.n_rules
        or (not unmeasured and pdc.n_rules != count)
        or (unmeasured and pdc.n_rules < count)
        or (not measured and count != 1)
    ):
        raise DimensionMismatchError("O número de ganhos e regras medidas não é compatível com o agendamento TS.")
    da = obs.get("delta_A_vertices")
    dc = obs.get("delta_C_vertices")
    if da is not None or dc is not None:
        da_rules = _series(da, "delta_A_vertices", (n, n))
        _series(dc, "delta_C_vertices", (p, n), len(da_rules))
        n_delta = obs.get("n_perturbations", len(da_rules))
        if type(n_delta) is not int or n_delta != len(da_rules):
            raise DimensionMismatchError("A contagem de perturbações não corresponde aos vértices declarados.")

    a = _mean(a_rules)
    c = _mean(c_rules)
    l_nom = _mean(l_rules)
    k = _mean(pdc.K_i)
    bcols = (slice(p, p + m) if inputs[0]["role"] == "y" else slice(0, m))
    ycols = (slice(0, p) if inputs[0]["role"] == "y" else slice(m, m + p))
    b = observer.Bc[:, bcols]
    raw_b_rules = obs.get("measured_B_vertices")
    b_rules = None if raw_b_rules is None else _series(raw_b_rules, "measured_B_vertices", (n, m), count)
    if b_rules is not None and not np.allclose(b, _mean(b_rules), rtol=1e-10, atol=1e-12):
        raise HypothesisViolatedError("O B nominal não corresponde à média dos vértices medidos do observador.")
    with np.errstate(over="ignore", invalid="ignore"):
        core = a - l_nom @ c
        if (
            not np.allclose(observer.Bc[:, ycols], l_nom, rtol=1e-10, atol=1e-12)
            or not np.allclose(observer.Ac, core, rtol=1e-10, atol=1e-12)
        ):
            raise HypothesisViolatedError("A realização nominal do observador diverge dos vértices e ganhos declarados.")
        sign = -1.0 if pdc.feedback_sign == "negative" else 1.0
        ac = core + sign * (b @ k)

    law = {
        "version": "1.0.0",
        "plant_ref": {"id": membership["model_id"], "revision": membership["model_revision"]},
        "membership_ref": membership,
        "pdc_ref": {"id": pdc.id, "revision": pdc.revision},
        "observer_ref": {"id": observer.id, "revision": observer.revision},
        "pdc": pdc.to_dict(),
        "observer": dict(obs),
        "premise_sources": {v: ("measured" if v in measured else "estimation_required") for v in required},
        "nominal_B": b.tolist(),
        "observer_B_source": "embedded" if b_rules is not None else "requires_plant_ref",
        "premise_estimation_verified": False,
        "initial_state": observer.initial_state.tolist(),
        "nominal_only": True,
        "closed_loop_verified": False,
        "reference_input_included": False,
        "separation_warning": SEPARATION_WARNING,
    }
    digest = compute_canonical_sha256(law)
    result = DynamicController(
        Ac=ac, Bc=l_nom, Cc=k, Dc=np.zeros((m, p)), dt=pdc.dt,
        feedback_sign=pdc.feedback_sign, interconnection_scheme="observer_based",
        state_names=observer.state_names or tuple(f"x{i + 1}_hat" for i in range(n)),
        initial_state=observer.initial_state, id=f"ctrl-ts-composite-{digest[:12]}",
        provenance=build_provenance("core.compose_pdc_observer", ts_observer_pdc_composite=law),
    )
    return DynamicController.from_dict(result.to_dict())
