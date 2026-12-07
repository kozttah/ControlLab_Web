"""Executable, passive TS/PDC observer controller (explicit sector profile)."""

from __future__ import annotations

from collections.abc import Mapping
from itertools import product
from typing import TYPE_CHECKING, Any, NoReturn

import numpy as np

from control_lab.diagnostics import DimensionMismatchError, HypothesisViolatedError, ValidationError

from .composite import SEPARATION_WARNING, compose_pdc_observer_controller
from .controllers import Controller, DynamicController, PDCController
from .models import TSStateSpace
from .tensors import (
    compute_canonical_sha256,
    ensure_finite_float64,
    validate_non_empty_str,
    validate_revision,
)

if TYPE_CHECKING:
    from control_lab.fuzzy.symbolic_qlpv import ParsedExpression

PROFILE = "ts_pdc_sector_observer_explicit_v1"
_FIELDS = {"kind", "schema_version", "id", "revision", "profile", "plant", "pdc", "observer", "provenance"}


def _hypothesis(message: str) -> NoReturn:
    raise HypothesisViolatedError(
        message,
        next_step="Use premissas setoriais dependentes dos estados; premissas medidas devem ser recuperáveis diretamente de y.",
    )


class NonlinearDynamicController(Controller):
    """State x_hat, input y, output u; CT derivative or DT next state.

    This profile embeds immutable source DTOs so its behavior does not depend
    on the currently selected Workspace revision. No Python/JS/bytecode or
    arbitrary callbacks are accepted. The sector parser is declarative.
    """

    kind = "NonlinearDynamicController"

    def __init__(
        self, plant: TSStateSpace, pdc: PDCController, observer: DynamicController,
        *, id: str | None = None, revision: int = 0,
    ) -> None:
        from control_lab.fuzzy.symbolic_qlpv import parse_expression

        if not isinstance(plant, TSStateSpace):
            raise ValidationError("A composição não linear requer uma planta TS canônica.")
        nominal = compose_pdc_observer_controller(pdc, observer)
        if pdc.reference_map is not None:
            _hypothesis("Este perfil é de regulação (sem entrada de referência); o mapa de referência não pode ser descartado.")
        mref = pdc.membership_ref
        spec = plant.membership_spec
        if (plant.id, plant.revision, spec["version"]) != (
            mref["model_id"], mref["model_revision"], mref["membership_version"],
        ):
            _hypothesis("A planta não corresponde à identidade/revisão da base de pertinência.")
        if plant.dt != pdc.dt or plant.kind not in pdc.measurement_requirements["allowed_ts_kinds"]:
            _hypothesis("O tipo e o período da planta devem corresponder ao PDC e ao observador.")
        n, m, p = plant.n_states, plant.n_inputs, plant.n_outputs
        if (pdc.n_states, pdc.n_inputs, nominal.n_inputs) != (n, m, p) or pdc.n_rules != plant.n_vertices:
            raise DimensionMismatchError("Dimensões ou número de regras diferem entre planta, PDC e observador.")
        if spec.get("representation_kind") != "sector_nonlinearity" or spec.get("sum_to_one_domain") is not True:
            _hypothesis("A forma executável inicial só aceita uma receita setorial canônica.")
        obs = observer.provenance["ts_observer"]
        availability = plant.premise_availability
        measured = set(availability["measured_premises"])
        unmeasured = set(availability["unmeasured_premises"])
        if measured != set(obs["measured_premises"]) or unmeasured != set(obs["unmeasured_premises"]):
            _hypothesis("A divisão entre premissas medidas/não medidas diverge da planta.")
        axes = spec.get("sector_premises")
        premise_names = spec["premise_variables"]
        if (
            not isinstance(axes, list) or any(not isinstance(a, Mapping) for a in axes)
            or [a.get("name") for a in axes] != premise_names
            or len(set(premise_names)) != len(premise_names)
            or set(premise_names) != measured | unmeasured
        ):
            _hypothesis("Receita setorial sem correspondência inequívoca entre premissas e eixos.")
        if plant.domain.get("external_bounds"):
            _hypothesis("Este perfil não inventa valores para entradas externas de agendamento.")

        variables = plant.state_names
        if (
            (pdc.state_coordinates is not None and pdc.state_coordinates != variables)
            or (observer.state_names is not None
                and tuple(name.removesuffix("_hat") for name in observer.state_names) != variables)
        ):
            _hypothesis("A ordem e os nomes dos estados precisam coincidir com a planta TS.")
        verts = plant.vertices
        if any(np.any(v["D"]) for v in verts):
            _hypothesis("Este perfil não pressupõe medição instantânea com alimentação direta D não nula.")
        sensors: dict[str, tuple[int, float]] = {}
        expressions: list[ParsedExpression] = []
        bounds: list[tuple[float, float]] = []
        measured_positions: list[int] = []
        for idx, axis in enumerate(axes):
            if "measured" in axis and axis["measured"] is not (premise_names[idx] in measured):
                _hypothesis("A receita setorial contradiz a disponibilidade registrada das premissas.")
            parsed = parse_expression(axis.get("expression"))
            deps = set(parsed.active_variables)
            if not deps <= set(variables):
                _hypothesis("A expressão usa sinal externo ou atuação instantânea; seria necessário declarar entradas ou resolver o laço.")
            lo, hi = axis.get("min"), axis.get("max")
            if (
                isinstance(lo, bool) or isinstance(hi, bool)
                or not isinstance(lo, int | float) or not isinstance(hi, int | float)
                or not np.isfinite(hi - lo) or hi <= lo
            ):
                _hypothesis("Limites setoriais devem ser finitos e não degenerados.")
            bounds.append((float(lo), float(hi)))
            expressions.append(parsed)
            if premise_names[idx] in measured:
                measured_positions.append(idx)
                for name in deps:
                    j = variables.index(name)
                    if name not in sensors:
                        for k, row in enumerate(verts[0]["C"]):
                            if row[j] != 0 and np.count_nonzero(row) == 1 and all(
                                np.array_equal(v["C"][k], row) for v in verts[1:]
                            ):
                                sensors[name] = (k, float(row[j]))
                                break
                    if name not in sensors:
                        _hypothesis(f"A premissa medida {premise_names[idx]!r} usa {name!r}, sem sensor isolado em y.")

        functions = spec.get("functions")
        bits: list[tuple[int, ...]] = []
        if not isinstance(functions, list) or len(functions) != len(verts):
            _hypothesis("A receita precisa declarar os bits de todos os vértices.")
        for i, fn in enumerate(functions):
            if isinstance(fn, Mapping) and fn.get("vertex_id", verts[i]["vertex_id"]) != verts[i]["vertex_id"]:
                _hypothesis("A identidade de uma função setorial diverge do vértice correspondente.")
            b = fn.get("bits") if isinstance(fn, Mapping) else None
            if not isinstance(b, list) or len(b) != len(axes) or any(type(x) is not int or x not in (0, 1) for x in b):
                _hypothesis("Bits setoriais inválidos.")
            bits.append(tuple(b))
        if len(axes) > 20 or len(bits) != 2 ** len(axes) or len(set(bits)) != len(bits):
            _hypothesis("O hipercubo da receita precisa estar completo e sem repetições.")

        gain_count = len(obs["L_i"])
        # Measured observer uses plant order if all are measured, and
        # lexicographic projected bits when the engine groups partial rules.
        measured_bits = bits if len(measured_positions) == len(axes) else list(
            product((0, 1), repeat=len(measured_positions))
        )
        if gain_count != len(measured_bits):
            _hypothesis("Os ganhos do observador não correspondem à base de premissas medidas.")
        if "measured_B_vertices" not in obs:
            _hypothesis("O observador não registrou B por regra; recalcule-o na Aba 7 para usar a lei não linear.")
        self._plant, self._pdc, self._observer = plant, pdc, observer
        self._nominal = nominal
        self._state_bounds = tuple(plant.domain["bounds"].get(name) for name in variables)
        self._expressions = tuple(expressions)
        self._bounds = tuple(bounds)
        self._bits = tuple(bits)
        self._measured_bits = tuple(measured_bits)
        self._positions = tuple(measured_positions)
        self._sensors = tuple((variables.index(name), output, gain) for name, (output, gain) in sensors.items())
        self._raw = tuple(np.stack([v[key] for v in verts]) for key in ("A", "B", "C"))
        self._base = tuple(np.asarray(obs[key], dtype=float) for key in (
            "measured_A_vertices", "measured_B_vertices", "measured_C_vertices", "L_i",
        ))
        self._gains = np.stack(pdc.K_i)
        self._revision = validate_revision(revision)
        stable_key = {"profile": PROFILE, "plant": plant.to_dict(), "pdc": pdc.to_dict(), "observer": observer.to_dict()}
        self._id = validate_non_empty_str(id, field_name="id") if id is not None else (
            f"ctrl-nonlinear-{compute_canonical_sha256(stable_key)[:16]}"
        )
        self._lock()

    @property
    def id(self) -> str:
        return self._id

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def schema_version(self) -> str:
        return "1.0.0"

    @property
    def feedback_sign(self) -> str:
        return self._pdc.feedback_sign

    @property
    def dt(self) -> float | None:
        return self._plant.dt

    @property
    def n_states(self) -> int:
        return self._plant.n_states

    @property
    def n_inputs(self) -> int:
        return self._plant.n_outputs

    @property
    def n_outputs(self) -> int:
        return self._plant.n_inputs

    @property
    def provenance(self) -> dict[str, Any]:
        return {"source": "core.compose_nonlinear_pdc_observer", "profile": PROFILE,
                "closed_loop_verified": False, "separation_warning": SEPARATION_WARNING}

    @property
    def initial_state(self) -> np.ndarray:
        return self._observer.initial_state

    @property
    def nominal_preview(self) -> DynamicController:
        return self._nominal

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "schema_version": self.schema_version, "id": self.id,
            "revision": self.revision, "profile": PROFILE, "plant": self._plant.to_dict(),
            "pdc": self._pdc.to_dict(), "observer": self._observer.to_dict(),
            "provenance": self.provenance,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> NonlinearDynamicController:
        if (
            not isinstance(raw, Mapping) or set(raw) != _FIELDS
            or raw.get("kind") != cls.kind or raw.get("schema_version") != "1.0.0"
            or raw.get("profile") != PROFILE
            or not isinstance(raw.get("id"), str)
            or not isinstance(raw.get("provenance"), Mapping)
            or any(not isinstance(raw[key], Mapping) for key in ("plant", "pdc", "observer"))
        ):
            raise ValidationError("DTO inválido para NonlinearDynamicController (perfil setorial explícito).")
        return cls(
            TSStateSpace.from_dict(raw["plant"]), PDCController.from_dict(raw["pdc"]),
            DynamicController.from_dict(raw["observer"]), id=raw["id"], revision=raw["revision"],
        )

    def evaluate(self, x_hat: Any, y: Any) -> dict[str, Any]:
        """Evaluate the concrete nonlinear law at a point; does not integrate the plant."""
        from control_lab.fuzzy.symbolic_qlpv import evaluate_scalar

        x = ensure_finite_float64(x_hat, ndim=1, name="x_hat")
        measured_y = ensure_finite_float64(y, ndim=1, name="y")
        if x.shape != (self.n_states,) or measured_y.shape != (self.n_inputs,):
            raise DimensionMismatchError("Tamanhos de x_hat ou y incompatíveis com o controlador.")
        xt = x.copy()
        for state, sensor, scale in self._sensors:
            xt[state] = measured_y[sensor] / scale
        for value, interval in zip(xt, self._state_bounds, strict=True):
            if interval is not None and not interval[0] <= value <= interval[1]:
                _hypothesis("O estado reconstruído está fora do domínio da receita setorial.")
        env = dict(zip(self._plant.state_names, xt.tolist(), strict=True))
        weights = []
        for expr, (lo, hi) in zip(self._expressions, self._bounds, strict=True):
            z = float(evaluate_scalar(expr, env))
            q = (z - lo) / (hi - lo)
            if not np.isfinite(q) or not -1e-12 <= q <= 1 + 1e-12:
                _hypothesis("O ponto de operação está fora do domínio da partição setorial.")
            q = min(1.0, max(0.0, q))
            weights.append((q, 1 - q))

        def activation(bits: tuple[int, ...], indices: tuple[int, ...]) -> float:
            return float(np.prod([weights[i][bit] for i, bit in zip(indices, bits, strict=True)]))

        w = np.array([activation(bits, tuple(range(len(weights)))) for bits in self._bits])
        wm = np.array([
            activation(tuple(bits[i] for i in self._positions), self._positions)
            if len(self._positions) == len(weights) else activation(bits, self._positions)
            for bits in self._measured_bits
        ])
        af, bf, cf = (np.tensordot(w, a, axes=1) for a in self._raw)
        am, bm, cm, lm = (np.tensordot(wm, a, axes=1) for a in self._base)
        # The same signed PDC output feeds the actuator and the observer.
        sign = -1 if self.feedback_sign == "negative" else 1
        u = sign * (np.tensordot(w, self._gains, axes=1) @ x)
        y_hat = cm @ x + (cf - cm) @ xt
        update = am @ x + bm @ u + (af - am) @ xt + (bf - bm) @ u + lm @ (measured_y - y_hat)
        if not all(np.all(np.isfinite(a)) for a in (u, update, y_hat)):
            _hypothesis("A avaliação produziu valores não finitos.")
        return {
            "u": u.tolist(), "y_hat": y_hat.tolist(),
            "state_update": update.tolist(),
            "update_kind": "derivative" if self.dt is None else "next_state",
        }
