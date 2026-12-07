"""Typed, passive closed-loop inspection and nominal trajectory recipes."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from numbers import Real
from typing import Any, Literal, TypeAlias, TypedDict

import numpy as np
from scipy.integrate import solve_ivp

from control_lab.core.controllers import DynamicController, StateFeedbackController
from control_lab.core.interconnect import interconnect
from control_lab.core.models import StateSpace, TransferFunction, TSStateSpace
from control_lab.core.nonlinear_controller import PROFILE, NonlinearDynamicController
from control_lab.core.tensors import ensure_finite_float64, tensor_to_array
from control_lab.diagnostics import (
    CancelledError,
    ControlLabError,
    HypothesisViolatedError,
    NumericalInconclusiveError,
    ResourceLimitError,
    UnsupportedModelError,
    ValidationError,
)
from control_lab.fuzzy.symbolic_qlpv import evaluate_scalar, parse_expression

from .simulation import simulate_lti

MAX_STEPS = 2_000
MAX_STATES = 128
MAX_RHS_EVALUATIONS = 30_000
MAX_SECTOR_WEIGHTS = 4_096

Plant: TypeAlias = StateSpace | TransferFunction | TSStateSpace
Controller: TypeAlias = DynamicController | StateFeedbackController | NonlinearDynamicController


class ModelRef(TypedDict):
    kind: str
    id: str
    revision: int


class Port(TypedDict):
    name: str
    role: str
    dimension: int


class Block(TypedDict):
    id: str
    label: str
    inputs: list[Port]
    outputs: list[Port]


# Python's reserved keyword is represented verbatim on the wire.
Connection = TypedDict(
    "Connection", {
        "from": str, "to": str, "signal": str, "dimension": int,
        "from_offset": int, "to_offset": int,
    },
)


class ClosedLoopDescriptor(TypedDict):
    schema_version: Literal["1.0.0"]
    profile: str
    time_domain: Literal["continuous", "discrete"]
    dt: float | None
    plant_ref: ModelRef
    controller_ref: ModelRef
    feedback_sign: str
    scheme: str
    reference_available: bool
    reference_dimension: int
    simulatable: bool
    reason: str | None
    blocks: list[Block]
    connections: list[Connection]
    plant_state_dimension: int
    controller_state_dimension: int
    units: dict[str, Any]
    controller_internal_structure: str
    state_basis: str


class Trajectory(TypedDict):
    descriptor: ClosedLoopDescriptor
    time: list[float]
    signals: dict[str, list[list[float]]]
    diagnostics: list[dict[str, str]]


@dataclass(frozen=True)
class _BoundLoop:
    descriptor: ClosedLoopDescriptor
    plant: StateSpace | TSStateSpace
    controller: Controller
    model: StateSpace | None = None


def _ref(obj: Plant | Controller) -> ModelRef:
    return {"kind": obj.kind, "id": obj.id, "revision": obj.revision}


def _port(name: str, dimension: int, role: str | None = None) -> Port:
    return {"name": name, "role": role or name, "dimension": dimension}


def _block(key: str, label: str, ins: list[Port], outs: list[Port]) -> Block:
    return {"id": key, "label": label, "inputs": ins, "outputs": outs}


def _edge(
    source: str, target: str, signal: str, size: int, *, from_offset: int = 0, to_offset: int = 0,
) -> Connection:
    return {
        "from": source, "to": target, "signal": signal, "dimension": size,
        "from_offset": from_offset, "to_offset": to_offset,
    }


def _port_roles(ports: list[dict[str, Any]]) -> list[Port]:
    names = [port["name"] for port in ports]
    if len(names) != len(set(names)):
        raise ValidationError("A inspeção exige nomes únicos de portas por direção.")
    return [_port(port["name"], port["size"], port["role"]) for port in ports]


def _declared_plant_ref(controller: Controller) -> Mapping[str, Any] | None:
    provenance = controller.provenance
    for item in (provenance, provenance.get("ts_observer")):
        if isinstance(item, Mapping):
            ref = item.get("plant_ref")
            if isinstance(ref, Mapping) and "id" in ref and "revision" in ref:
                return ref
    return None


def _linear_graph(
    plant: StateSpace, controller: DynamicController | StateFeedbackController, sign: str,
) -> tuple[str, list[Block], list[Connection], int]:
    n, m, p = plant.n_states, plant.n_inputs, plant.n_outputs
    plant_outs = [_port("y", p)]
    blocks = [_block("plant", "Planta", [_port("u", m)], plant_outs)]
    edges: list[Connection] = []
    direction = "−" if sign == "negative" else "+"
    if isinstance(controller, StateFeedbackController):
        # A state port is declared only when the controller really uses it.
        blocks[0]["outputs"].append(_port("x", n, "full_state"))
        blocks.append(_block("controller", f"Realimentação de estados ({direction}Kx)", [_port("x", n, "full_state")], [_port("u", m)]))
        edges.append(_edge("plant.x", "controller.x", "x", n))
        ref = controller.reference_matrix
        if ref is not None:
            nr = int(ref.shape[1])
            blocks.extend([
                _block("reference", "Referência", [], [_port("r", nr)]),
                _block("prefilter", "Mapa de referência", [_port("r", nr)], [_port("u_ff", m)]),
                _block("actuation_sum", "Soma da atuação", [_port("u_fb", m), _port("u_ff", m)], [_port("u", m)]),
            ])
            edges.extend([
                _edge("reference.r", "prefilter.r", "r", nr),
                _edge("prefilter.u_ff", "actuation_sum.u_ff", "u_ff", m),
                _edge("controller.u", "actuation_sum.u_fb", "u_fb", m),
                _edge("actuation_sum.u", "plant.u", "u", m),
            ])
        else:
            nr = 0
            edges.append(_edge("controller.u", "plant.u", "u", m))
        return "state_feedback", blocks, edges, nr

    scheme = controller.resolved_scheme
    ports = controller.ports
    output_ports = _port_roles(ports["outputs"])
    input_ports = _port_roles(ports["inputs"])
    blocks.append(_block("controller", "Controlador dinâmico", input_ports, output_ports))
    ref_width = sum(port["dimension"] for port in input_ports if port["role"] == "r")
    if scheme == "error_feedback":
        ref_width = p
        blocks.extend([
            _block("reference", "Referência", [], [_port("r", p)]),
            _block("error_sum", f"Erro: e = r {direction} y", [_port("r", p), _port("y", p)], [_port("e", p, "error")]),
        ])
        edges.extend([_edge("reference.r", "error_sum.r", "r", p), _edge("plant.y", "error_sum.y", "y", p)])
        offset = 0
        for port in input_ports:
            edges.append(_edge("error_sum.e", f"controller.{port['name']}", "e", port["dimension"], from_offset=offset))
            offset += port["dimension"]
    elif scheme == "two_dof":
        blocks.extend([
            _block("reference", "Referência", [], [_port("r", ref_width)]),
            _block("measurement_sign", f"Sinal da medida: {direction}y", [_port("y", p)], [_port("signed_y", p)]),
        ])
        edges.append(_edge("plant.y", "measurement_sign.y", "y", p))
        offsets = {"r": 0, "y": 0}
        for port in input_ports:
            role = port["role"]
            source, signal = ("reference.r", "r") if role == "r" else ("measurement_sign.signed_y", "signed_y")
            edges.append(_edge(source, f"controller.{port['name']}", signal, port["dimension"], from_offset=offsets[role]))
            offsets[role] += port["dimension"]
    else:
        # In the canonical output-feedback interconnect the target input
        # is an additive plant-input port, not a tracking reference.
        ref_width = 0
        offset = 0
        for port in input_ports:
            edges.append(_edge("plant.y", f"controller.{port['name']}", "y", port["dimension"], from_offset=offset))
            offset += port["dimension"]
        blocks.append(_block("actuation_sign", f"Sinal da atuação: {direction}u_c", [_port("u_c", m)], [_port("u", m)]))
        edges.append(_edge("actuation_sign.u", "plant.u", "u", m))
    offset = 0
    for port in output_ports:
        if port["role"] != "u":
            continue
        signed = scheme in ("output_feedback", "observer_based")
        target, signal = ("actuation_sign.u_c", "u_c") if signed else ("plant.u", "u")
        edges.append(_edge(f"controller.{port['name']}", target, signal, port["dimension"], to_offset=offset))
        offset += port["dimension"]
    return scheme, blocks, edges, ref_width


def _nonlinear_graph(plant: TSStateSpace, sign: str) -> tuple[list[Block], list[Connection]]:
    n, m, p = plant.n_states, plant.n_inputs, plant.n_outputs
    direction = "−" if sign == "negative" else "+"
    measured = set(plant.premise_availability["measured_premises"])
    uses_sensor = any(
        axis["name"] in measured and parse_expression(axis["expression"]).active_variables
        for axis in plant.membership_spec["sector_premises"]
    )
    pdc_inputs = [_port("y", p), _port("x_hat", n)] if uses_sensor else [_port("x_hat", n)]
    blocks = [
        _block("plant", "Planta TS setorial", [_port("u", m)], [_port("y", p)]),
        _block("pdc_law", f"Lei PDC ({direction}K(h)x̂)", pdc_inputs, [_port("u", m)]),
        _block("observer", "Dinâmica do observador TS", [_port("y", p), _port("u", m)], [_port("x_hat", n)]),
    ]
    edges = [
        _edge("plant.y", "observer.y", "y", p),
        _edge("observer.x_hat", "pdc_law.x_hat", "x_hat", n),
        _edge("pdc_law.u", "plant.u", "u", m),
        _edge("pdc_law.u", "observer.u", "u", m),
    ]
    if uses_sensor:
        edges.insert(0, _edge("plant.y", "pdc_law.y", "y", p))
    return blocks, edges


def _resolve(plant: Plant | None, controller: Controller, feedback_sign: str | None) -> _BoundLoop:
    if not isinstance(controller, (DynamicController, StateFeedbackController, NonlinearDynamicController)):
        raise UnsupportedModelError("Controlador incompatível com a inspeção nominal da Fase 17.")
    sign = controller.feedback_sign
    if feedback_sign is not None and feedback_sign != sign:
        raise ValidationError("Sinal solicitado diverge da revisão do controlador; crie outra revisão para alterá-lo.")
    linear_model: StateSpace | None = None
    realized: StateSpace | TSStateSpace
    state_basis = "canonical"
    if isinstance(controller, NonlinearDynamicController):
        saved = controller.to_dict()["plant"]
        if plant is not None and (not isinstance(plant, TSStateSpace) or plant.to_dict() != saved):
            raise HypothesisViolatedError("A planta fornecida não é o snapshot TS da composição não linear.")
        realized = TSStateSpace.from_dict(saved)
        plant_ref = _ref(realized)
        blocks, edges = _nonlinear_graph(realized, sign)
        profile, scheme = PROFILE, "sector_observer_regulation"
        internal, ref_width = "ts_pdc_observer", 0
        nc = controller.n_states
    else:
        if isinstance(plant, TransferFunction) and isinstance(controller, DynamicController):
            plant.reject_external_delay()
            realized = plant.to_state_space()
            state_basis = "transfer_function_realization"
        elif isinstance(plant, StateSpace):
            realized = plant
        else:
            raise UnsupportedModelError("Selecione uma planta linear canônica; realimentação de estados exige StateSpace.")
        plant_ref = _ref(plant)
        if (ref := _declared_plant_ref(controller)) is not None and (
            ref["id"], ref["revision"]
        ) != (plant_ref["id"], plant_ref["revision"]):
            raise HypothesisViolatedError("A revisão selecionada difere da associação de planta declarada pelo controlador.")
        if controller.dt != realized.dt:
            raise HypothesisViolatedError("Os períodos/domínios da planta e do controlador diferem; não há conversão implícita.")
        if isinstance(controller, StateFeedbackController) and controller.state_coordinates != realized.state_names:
            raise HypothesisViolatedError("A ordem e os nomes das coordenadas da planta diferem dos estados esperados pelo controlador.")
        checked = interconnect(realized, controller, sign_convention=sign)
        if not isinstance(checked, StateSpace):
            raise UnsupportedModelError("A malha linear deve produzir uma realização em espaço de estados.")
        linear_model = checked
        scheme, blocks, edges, ref_width = _linear_graph(realized, controller, sign)
        internal = "state_feedback_gain" if isinstance(controller, StateFeedbackController) else "not_declared"
        profile = "lti_nominal_v1"
        nc = 0 if isinstance(controller, StateFeedbackController) else controller.n_states
    reason = None
    if max(realized.n_states + nc, realized.n_inputs, realized.n_outputs, ref_width) > MAX_STATES:
        reason = f"O perfil nominal requer até {MAX_STATES} estados combinados e canais por porta."
    if isinstance(realized, TSStateSpace) and realized.n_vertices > MAX_SECTOR_WEIGHTS:
        reason = f"A simulação setorial nominal admite até {MAX_SECTOR_WEIGHTS} vértices."
    units = realized.units
    descriptor: ClosedLoopDescriptor = {
        "schema_version": "1.0.0",
        "profile": profile,
        "time_domain": "continuous" if realized.dt is None else "discrete",
        "dt": realized.dt,
        "plant_ref": plant_ref,
        "controller_ref": _ref(controller),
        "feedback_sign": sign,
        "scheme": scheme,
        "reference_available": ref_width > 0,
        "reference_dimension": ref_width,
        "simulatable": reason is None,
        "reason": reason,
        "blocks": blocks,
        "connections": edges,
        "plant_state_dimension": realized.n_states,
        "controller_state_dimension": nc,
        "units": {
            "r": list(linear_model.units.get("inputs", [""] * ref_width)) if linear_model is not None and ref_width else [],
            "y": list(units.get("outputs", [""] * realized.n_outputs)),
            "u": list(units.get("inputs", [""] * realized.n_inputs)),
            "time": str(units.get("time", "s")),
        },
        "controller_internal_structure": internal,
        "state_basis": state_basis,
    }
    return _BoundLoop(descriptor, realized, controller, linear_model)


def inspect_closed_loop(
    plant: Plant | None, controller: Controller, *, feedback_sign: str | None = None,
) -> ClosedLoopDescriptor:
    """Return passive ports and wiring; do not integrate or claim stability."""
    return _resolve(plant, controller, feedback_sign).descriptor


def _vector(raw: Any, size: int, name: str, default: np.ndarray | None = None) -> np.ndarray:
    if raw is None:
        return np.zeros(size) if default is None else default
    return ensure_finite_float64(raw, ndim=1, shape=(size,), name=name)


def _time_grid(dt: float | None, horizon: float | None, n_steps: int) -> np.ndarray:
    if isinstance(n_steps, bool) or not isinstance(n_steps, int) or not 1 <= n_steps <= MAX_STEPS:
        raise ValidationError(f"n_steps precisa ser um inteiro entre 1 e {MAX_STEPS}.")
    if horizon is not None and (
        isinstance(horizon, bool) or not isinstance(horizon, Real) or not math.isfinite(horizon) or horizon <= 0
    ):
        raise ValidationError("horizon precisa ser um número real, finito e positivo.")
    if dt is None:
        end = 5.0 if horizon is None else float(horizon)
    else:
        end = n_steps * dt
        if horizon is not None and not math.isclose(float(horizon), end, rel_tol=1e-12):
            raise HypothesisViolatedError("O horizonte discreto deve coincidir com n_steps × período do modelo.")
    if not math.isfinite(end) or end <= 0.0:
        raise ValidationError("Horizonte incompatível com uma grade temporal finita.")
    time = np.linspace(0.0, end, n_steps + 1)
    if not np.all(np.diff(time) > 0):
        raise ValidationError("Grade temporal não estritamente crescente.")
    return time


def _role_indices(controller: DynamicController, direction: str, role: str) -> list[int]:
    offset = 0
    index: list[int] = []
    for port in controller.ports[direction]:
        length = port["size"]
        if port["role"] == role:
            index.extend(range(offset, offset + length))
        offset += length
    return index


def _simulate_linear(
    loop: _BoundLoop, time: np.ndarray, x0: np.ndarray, xc0: np.ndarray,
    reference: Any, check_cancelled: Callable[[], None],
) -> tuple[dict[str, np.ndarray], list[dict[str, str]]]:
    ctrl = loop.controller
    model = loop.model
    assert isinstance(loop.plant, StateSpace) and model is not None
    sign = -1.0 if loop.descriptor["feedback_sign"] == "negative" else 1.0
    has_ref = loop.descriptor["reference_available"]
    if not has_ref:
        if reference is not None:
            raise HypothesisViolatedError("Esta configuração de regulação não declara porta de referência.")
        r = np.zeros((time.size, model.n_inputs))
    else:
        width = loop.descriptor["reference_dimension"]
        ref_raw = reference
        if ref_raw is None:
            ref_raw = [1.0] * width
        elif width == 1 and isinstance(ref_raw, Real) and not isinstance(ref_raw, bool):
            ref_raw = [ref_raw]
        r = np.repeat(_vector(ref_raw, width, "reference")[None, :], time.size, axis=0)
    check_cancelled()
    result = simulate_lti(model, time, r, np.concatenate((x0, xc0)), raise_on_error=True)
    check_cancelled()
    data = result.data
    if data is None:
        raise NumericalInconclusiveError("A simulação linear não produziu uma trajetória válida.")
    n = loop.plant.n_states
    x_all, y = tensor_to_array(data["x"], expected_ndim=2), tensor_to_array(data["y"], expected_ndim=2)
    x, xc = x_all[:, :n], x_all[:, n:]
    signals = {"x": x, "y": y}
    if isinstance(ctrl, StateFeedbackController):
        u = sign * (x @ ctrl.K.T)
        if (ref_map := ctrl.reference_matrix) is not None:
            u = u + r @ ref_map.T
    else:
        assert isinstance(ctrl, DynamicController)
        scheme = loop.descriptor["scheme"]
        ports_u = _role_indices(ctrl, "outputs", "u")
        u0 = xc @ ctrl.Cc[ports_u, :].T
        dc = ctrl.Dc[ports_u, :]
        if scheme == "error_feedback":
            e = r + sign * y
            u = u0 + e @ dc.T
            signals["e"] = e
        elif scheme == "two_dof":
            u = u0 + sign * (y @ dc[:, _role_indices(ctrl, "inputs", "y")].T)
            u = u + r @ dc[:, _role_indices(ctrl, "inputs", "r")].T
        else:
            u = sign * (u0 + y @ dc.T)
        if ctrl.n_states:
            signals["controller_state"] = xc
    signals["u"] = u
    if has_ref:
        signals["r"] = r
    diagnostics = [{"code": "NOMINAL_ONLY", "message": "Uma trajetória nominal não certifica robustez."}]
    if model.n_states:
        eig = np.linalg.eigvals(model.A)
        stability_index = float(np.max(np.real(eig))) if model.dt is None else float(np.max(np.abs(eig))) - 1.0
        if stability_index >= -1e-9:
            diagnostics.append({
                "code": "NOMINAL_LOOP_NOT_ASYMPTOTICALLY_STABLE",
                "message": "A análise dos polos da realização indica instabilidade, marginalidade ou proximidade da fronteira.",
            })
    return signals, diagnostics


def _simulate_nonlinear(
    loop: _BoundLoop, time: np.ndarray, x0: np.ndarray, xc0: np.ndarray,
    check_cancelled: Callable[[], None],
) -> tuple[dict[str, np.ndarray], list[dict[str, str]]]:
    plant, ctrl = loop.plant, loop.controller
    assert isinstance(plant, TSStateSpace) and isinstance(ctrl, NonlinearDynamicController)
    profile = plant.membership_spec
    axes = profile["sector_premises"]
    exprs = [parse_expression(axis["expression"]) for axis in axes]
    limits = [(float(axis["min"]), float(axis["max"])) for axis in axes]
    functions = profile["functions"]
    bits = np.array([item["bits"] for item in functions], dtype=bool)
    vertices = plant.vertices
    a, b, c = (np.stack([v[name] for v in vertices]) for name in ("A", "B", "C"))
    state_names = plant.state_names
    bounds = plant.domain["bounds"]
    n = plant.n_states

    def point(t: float, value: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        check_cancelled()
        x, xc = value[:n], value[n:]
        try:
            _require_finite({"estado": value})
            env = dict(zip(state_names, x.tolist(), strict=True))
            for name, val in env.items():
                if name in bounds and not bounds[name][0] <= val <= bounds[name][1]:
                    raise HypothesisViolatedError(f"Estado da planta {name!r} fora do domínio da receita setorial.")
            z = np.asarray([float(evaluate_scalar(expr, env)) for expr in exprs], dtype=np.float64)
            # Evaluate oracle-prescribed sector axes explicitly even when a
            # premise label aliases a state name. Alias is not an override.
            q = np.asarray([(zj - lo) / (hi - lo) for zj, (lo, hi) in zip(z, limits, strict=True)])
            if not np.all(np.isfinite(q)) or np.any(q < -1e-12) or np.any(q > 1.0 + 1e-12):
                raise HypothesisViolatedError("Planta fora da partição setorial.")
            q = np.clip(q, 0.0, 1.0)
            w = np.prod(np.where(bits, 1.0 - q, q), axis=1)
            af, bf, cf = (np.tensordot(w, coeff, axes=1) for coeff in (a, b, c))
            y = cf @ x
            update = ctrl.evaluate(xc, y)
            u = np.asarray(update["u"], dtype=np.float64)
            dx, dc = af @ x + bf @ u, np.asarray(update["state_update"], dtype=np.float64)
            y_hat = np.asarray(update["y_hat"], dtype=np.float64)
            _require_finite({"y": y, "u": u, "estado atualizado": dx, "observador atualizado": dc})
            return np.concatenate((dx, dc)), y, u, y_hat
        except CancelledError:
            raise
        except ControlLabError as exc:
            exception_type = NumericalInconclusiveError if isinstance(exc, NumericalInconclusiveError) else HypothesisViolatedError
            raise exception_type(
                f"Simulação setorial interrompida em t={t:.12g}: {exc.message}",
                parameters={"time": float(t), "cause": exc.code},
            ) from exc

    initial = np.concatenate((x0, xc0))
    signals: dict[str, np.ndarray]
    if plant.dt is None:
        evaluations = 0

        def rhs(t: float, states: np.ndarray) -> np.ndarray:
            nonlocal evaluations
            evaluations += 1
            if evaluations > MAX_RHS_EVALUATIONS:
                raise ResourceLimitError(f"Cota do integrador nominal atingida em t={t:.12g}.")
            return point(t, states)[0]

        sol = solve_ivp(
            rhs, (float(time[0]), float(time[-1])), initial, t_eval=time,
            method="DOP853", rtol=1e-9, atol=1e-11, max_step=float(time[1] - time[0]),
        )
        if not sol.success or sol.y.shape != (initial.size, time.size):
            raise NumericalInconclusiveError(f"O integrador não terminou a trajetória setorial: {sol.message}")
        states = sol.y.T
        values = [point(float(t), state)[1:] for t, state in zip(time, states, strict=True)]
    else:
        states = np.empty((time.size, initial.size))
        values = []
        curr = initial
        for k, t in enumerate(time):
            states[k] = curr
            curr, y, u, yhat = point(float(t), curr)
            values.append((y, u, yhat))
    y_all, u_all, yhat_all = map(np.vstack, zip(*values, strict=True))
    x, xhat = states[:, :n], states[:, n:]
    signals = {
        "x": x, "x_hat": xhat, "estimation_error": x - xhat,
        "y": y_all, "y_hat": yhat_all, "u": u_all,
    }
    diagnostics = [{
        "code": "NOMINAL_ONLY",
        "message": "Regulação setorial simulada pela lei não linear; não certifica estabilidade, robustez ou separação.",
    }]
    return signals, diagnostics


def _require_finite(signals: Mapping[str, np.ndarray]) -> None:
    for key, arr in signals.items():
        if not np.all(np.isfinite(arr)) or np.any(np.abs(arr) > 1e150):
            raise NumericalInconclusiveError(f"Sinal {key!r} não finito ou divergente numericamente.")


def simulate_closed_loop(
    plant: Plant | None, controller: Controller, *, feedback_sign: str | None = None,
    x0: Any = None, controller_x0: Any = None, horizon: float | None = None,
    n_steps: int = 100, reference: Any = None, cancelled: Callable[[], bool] | None = None,
) -> Trajectory:
    """Evaluate the same resolved wiring with a step or an initial-condition trajectory."""

    def check_cancelled() -> None:
        if cancelled is not None and cancelled():
            raise CancelledError("Simulação nominal cancelada.")

    check_cancelled()
    loop = _resolve(plant, controller, feedback_sign)
    desc = loop.descriptor
    if not desc["simulatable"]:
        raise ResourceLimitError(desc["reason"] or "O perfil apenas pode ser inspecionado.")
    time = _time_grid(desc["dt"], horizon, n_steps)
    initial = _vector(x0, desc["plant_state_dimension"], "x0")
    ctrl_default = controller.initial_state if isinstance(controller, (DynamicController, NonlinearDynamicController)) else None
    if isinstance(controller, StateFeedbackController) and controller_x0 is not None:
        raise ValidationError("O controlador estático não possui estado inicial.")
    internal = _vector(controller_x0, desc["controller_state_dimension"], "controller_x0", ctrl_default)
    if isinstance(controller, NonlinearDynamicController):
        if reference is not None:
            raise HypothesisViolatedError("A composição PDC + observador TS não possui porta de referência.")
        signals, diagnostics = _simulate_nonlinear(loop, time, initial, internal, check_cancelled)
    else:
        signals, diagnostics = _simulate_linear(loop, time, initial, internal, reference, check_cancelled)
    check_cancelled()
    _require_finite(signals)
    return {
        "descriptor": desc,
        "time": time.tolist(),
        "signals": {key: value.tolist() for key, value in signals.items()},
        "diagnostics": diagnostics,
    }
