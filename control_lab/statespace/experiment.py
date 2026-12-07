"""Scientific motor for discrete and nominal continuous SISO experiments.

No model conversion, port reinterpretation, resampling, or hidden anti-windup
is performed here. The bridge resolves pinned model references before calling
this module. Continuous models stay continuous; the uniform grid defines output
observations and the event times of piecewise constant references and loads.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast

import numpy as np
from scipy.linalg import expm

from control_lab.core.controllers import DynamicController
from control_lab.core.experiments import EXPERIMENT_PLANT_KINDS, ExperimentPlant, RefKey
from control_lab.core.models import StateSpace, TransferFunction
from control_lab.diagnostics import (
    CancelledError,
    ControlLabError,
    DimensionMismatchError,
    HypothesisViolatedError,
    NumericalInconclusiveError,
    UnsupportedModelError,
    ValidationError,
)

MAX_SAMPLES = 10_001
MAX_STATES = 128
# The pair form remains for legacy Python callers. Internally resolved RPC and ZIP
# objects always use the full kind/id/revision tuple.
_PlantBindings = Mapping[RefKey, ExperimentPlant] | Mapping[tuple[str, int], ExperimentPlant]


def _real(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise ValidationError(f"{name} precisa ser um número real finito.")
    try:
        resolved = float(value)
    except OverflowError as exc:
        raise ValidationError(f"{name} precisa ser um número real finito.") from exc
    if not math.isfinite(resolved):
        raise ValidationError(f"{name} precisa ser um número real finito.")
    return resolved


def _period(value: Any, name: str = "Ts") -> float:
    dt = _real(value, name)
    if dt <= 0.0:
        raise ValidationError(f"{name} precisa ser estritamente positivo.")
    return dt


def _integer(value: Any, name: str, low: int, high: int) -> int:
    if (
        isinstance(value, bool) or not isinstance(value, (int, np.integer))
        or not low <= value <= high
    ):
        raise ValidationError(f"{name} precisa ser um inteiro no intervalo [{low}, {high}].")
    return int(value)


def build_experiment_pi(
    kp: float,
    ki: float,
    dt: float | None,
    *,
    id: str | None = None,
    revision: int = 0,
) -> DynamicController:
    """Build an immutable causal P/PI whose input port is the error r - y."""
    kp, ki = _real(kp, "Kp"), _real(ki, "Ki")
    period = _period(dt) if dt is not None else None
    if ki == 0.0:
        a, b, c = np.empty((0, 0)), np.empty((0, 1)), np.empty((1, 0))
        names: list[str] = []
    else:
        a = np.array([[0.0 if period is None else 1.0]])
        b = np.array([[1.0 if period is None else period]])
        c = np.array([[ki]])
        names = ["integral_error"]
    return DynamicController(
        Ac=a,
        Bc=b,
        Cc=c,
        Dc=[[kp]],
        feedback_sign="negative",
        interconnection_scheme="error_feedback",
        dt=period,
        id=id,
        revision=revision,
        state_names=names,
        provenance={
            "source": "statespace.build_experiment_pi",
            "recipe": "phase17_continuous_pi_v1" if period is None else "phase16_euler_pi_v1",
            "kp": kp,
            "ki": ki,
            "integrator": "continuous" if period is None else "forward_euler",
            "anti_windup": False,
        },
    )


def _validate_pair(
    plant: StateSpace, controller: DynamicController, dt: float, *, continuous: bool,
) -> None:
    if not isinstance(plant, StateSpace) or not isinstance(controller, DynamicController):
        raise UnsupportedModelError(
            "O ensaio requer uma planta StateSpace e um DynamicController linear."
        )
    if (plant.n_inputs, plant.n_outputs, controller.n_inputs, controller.n_outputs) != (1, 1, 1, 1):
        raise DimensionMismatchError("Planta e controlador do ensaio precisam ser SISO.")
    if plant.n_states > MAX_STATES or controller.n_states > MAX_STATES:
        raise ValidationError(f"Cada realização pode ter no máximo {MAX_STATES} estados.")
    if continuous and (plant.dt is not None or controller.dt is not None):
        raise HypothesisViolatedError(
            "Planta e controlador do ensaio contínuo precisam ser contínuos.",
            next_step="Selecione realizações contínuas, sem conversão implícita.",
        )
    if not continuous and (plant.dt != dt or controller.dt != dt):
        raise HypothesisViolatedError(
            "Planta, controlador e ensaio precisam ter o mesmo período discreto.",
            next_step="Selecione revisões com o mesmo Ts, sem reamostragem implícita.",
        )
    if float(plant.D[0, 0]) != 0.0:
        raise HypothesisViolatedError(
            "A planta precisa ser estritamente própria (D=0), sem laço algébrico.",
        )
    ports = controller.ports
    if (
        controller.resolved_scheme != "error_feedback"
        or controller.feedback_sign != "negative"
        or [x["role"] for x in ports["inputs"]] != ["error"]
        or [x["role"] for x in ports["outputs"]] != ["u"]
    ):
        raise HypothesisViolatedError(
            "O perfil exige controlador causal com porta de erro e realimentação negativa."
        )
    if np.any(controller.initial_state != 0):
        raise HypothesisViolatedError("A realização do controlador precisa declarar estado inicial nulo.")
    plant_units = plant.units
    controller_units = controller.units or {}
    if plant_units.get("time", "s") != "s" or controller_units.get("time", "s") != "s":
        raise HypothesisViolatedError("O eixo de tempo do ensaio é em segundos, sem conversão implícita.")
    for plant_key, controller_key in (("inputs", "outputs"), ("outputs", "inputs")):
        p_units, c_units = plant_units.get(plant_key), controller_units.get(controller_key)
        if (
            isinstance(p_units, (list, tuple)) and len(p_units) == 1 and p_units[0]
            and isinstance(c_units, (list, tuple)) and len(c_units) == 1 and c_units[0]
            and p_units[0] != c_units[0]
        ):
            raise HypothesisViolatedError("Unidades incompatíveis entre os canais de planta e controlador.")


def _vector_x0(value: Any, n: int) -> np.ndarray:
    if not isinstance(value, (list, tuple, np.ndarray)) or (isinstance(value, np.ndarray) and value.ndim != 1):
        raise DimensionMismatchError(f"x0 deve ser um vetor de tamanho {n}.")
    if len(value) != n:
        raise DimensionMismatchError(f"x0 deve ser um vetor de tamanho {n}.")
    return np.array([_real(v, "x0") for v in value], dtype=np.float64)


def _generate_series(
    plant: StateSpace,
    controller: DynamicController,
    *,
    dt: float,
    n_samples: int,
    x: np.ndarray,
    r: np.ndarray,
    d: np.ndarray,
    limits: tuple[float, float] | None,
    check_cancelled: Callable[[], None] | None,
) -> dict[str, np.ndarray]:
    """Perform one paired trajectory; all diagnostics use un-decimated data."""
    z = np.zeros(controller.n_states, dtype=np.float64)
    a, b, c = plant.A, plant.B[:, 0], plant.C[0, :]
    ac, bc, cc = controller.Ac, controller.Bc[:, 0], controller.Cc[0, :]
    dc = float(controller.Dc[0, 0])

    y: np.ndarray = np.empty(n_samples, dtype=np.float64)
    v = np.empty_like(y)
    u = np.empty_like(y)
    with np.errstate(over="ignore", invalid="ignore"):
        t = np.arange(n_samples, dtype=np.float64) * dt
        if not np.all(np.isfinite(t)):
            raise ValidationError("A grade temporal excede a faixa numérica suportada.")
        for k in range(n_samples):
            if check_cancelled is not None and k % 64 == 0:
                check_cancelled()
            yk = float(c @ x)
            ek = float(r[k]) - yk
            vk = float(cc @ z) + dc * ek
            uk = vk if limits is None else min(limits[1], max(limits[0], vk))
            total_input = uk + float(d[k])
            if not all(math.isfinite(value) for value in (yk, ek, vk, uk, total_input)):
                raise NumericalInconclusiveError(
                    f"Trajetória não finita na amostra k={k}.",
                    parameters={"sample_index": k},
                )
            y[k], v[k], u[k] = yk, vk, uk
            if k == n_samples - 1:
                break
            x = a @ x + b * total_input
            z = ac @ z + bc * ek
            if not (np.all(np.isfinite(x)) and np.all(np.isfinite(z))):
                raise NumericalInconclusiveError(
                    f"Estado não finito ao avançar para k={k + 1}.",
                    parameters={"sample_index": k + 1},
                )
    return {"t": t, "r": r, "y": y, "u": u, "v": v, "d": d}


def _time_into_final_band(
    y: np.ndarray,
    target: float,
    band: float,
    start_index: int,
    dt: float,
    min_samples: int,
) -> float | None:
    """Find the first sample in the trailing contiguous in-band window."""
    first = len(y)
    for index in range(len(y) - 1, start_index - 1, -1):
        if abs(float(y[index]) - target) > band:
            break
        first = index
    if len(y) - first < min_samples:
        return None
    return (first - start_index) * dt


def _trajectory_metrics(
    series: dict[str, np.ndarray],
    *,
    dt: float,
    reference_before: float,
    reference_after: float,
    reference_index: int,
    disturbance_index: int | None,
    relative_band: float,
    absolute_band: float | None,
    min_samples: int,
    saturated: bool,
) -> dict[str, float | None]:
    y, r, u, v = (series[key] for key in ("y", "r", "u", "v"))
    amplitude = reference_after - reference_before
    if not math.isfinite(amplitude):
        raise ValidationError("A amplitude do degrau excede a precisão suportada.")
    band = relative_band * abs(amplitude) if amplitude != 0.0 else absolute_band
    if band is None or not math.isfinite(band) or band <= 0.0:
        raise ValidationError("É necessária uma banda de acomodação positiva e finita.")
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        # This start-of-sample quadrature excludes k=N; the display and peak do not.
        iae = float(dt * np.sum(np.abs(r[:-1] - y[:-1])))
        overshoot: float | None = None
        if amplitude != 0.0:
            sign = math.copysign(1.0, amplitude)
            peak = float(np.max(sign * (y[reference_index:] - reference_after)))
            overshoot = max(0.0, peak) / abs(amplitude) * 100.0
    metrics = {
        "iae": iae,
        "peak_u": float(np.max(np.abs(u))),
        "peak_v": float(np.max(np.abs(v))) if saturated else None,
        "overshoot_percent": overshoot,
        "settling_time": _time_into_final_band(
            y, reference_after, band, reference_index, dt, min_samples
        ),
        "load_recovery_time": (
            _time_into_final_band(y, reference_after, band, disturbance_index, dt, min_samples)
            if disturbance_index is not None else None
        ),
    }
    if not all(value is None or math.isfinite(value) for value in metrics.values()):
        raise NumericalInconclusiveError("Uma métrica do ensaio excedeu a faixa numérica suportada.")
    return metrics


def _strictly_proper_loop_matrix(plant: StateSpace, controller: DynamicController) -> np.ndarray:
    """Use the declared state coordinates; no pole-zero cancellation or reduction."""
    a, b, c = plant.A, plant.B, plant.C
    with np.errstate(over="ignore", invalid="ignore"):
        acl = np.block([
            [a - b @ controller.Dc @ c, b @ controller.Cc],
            [-controller.Bc @ c, controller.Ac],
        ])
    if not np.all(np.isfinite(acl)):
        raise NumericalInconclusiveError("A matriz de malha fechada não é finita.")
    return acl


def _generate_continuous_series(
    plant: StateSpace,
    controller: DynamicController,
    *,
    dt: float,
    x: np.ndarray,
    r: np.ndarray,
    d: np.ndarray,
    check_cancelled: Callable[[], None],
) -> dict[str, np.ndarray]:
    """Exact linear flow between input jumps; observations use right limits."""
    check_cancelled()
    a = _strictly_proper_loop_matrix(plant, controller)
    n = a.shape[0]
    state = np.concatenate((x, np.zeros(controller.n_states, dtype=np.float64)))
    # xdot = Acl x + Br r + Bd d. The block exponential avoids Acl^-1
    # and works for singular Acl (e.g. marginal modes) as well.
    augmented = np.zeros((n + 2, n + 2), dtype=np.float64)
    augmented[:n, :n] = a
    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        augmented[:plant.n_states, n:n + 1] = plant.B @ controller.Dc
        augmented[plant.n_states:n, n:n + 1] = controller.Bc
        augmented[:plant.n_states, n + 1:n + 2] = plant.B
        scaled = augmented * dt
        if not np.all(np.isfinite(scaled)):
            raise NumericalInconclusiveError("O fluxo contínuo excedeu a faixa numérica suportada.")
        try:
            flow = expm(scaled)[:n]
        except (ValueError, OverflowError, np.linalg.LinAlgError) as exc:
            raise NumericalInconclusiveError("Não foi possível calcular o fluxo contínuo.") from exc
        if not np.all(np.isfinite(flow)):
            raise NumericalInconclusiveError("O fluxo contínuo não é finito.")
        check_cancelled()

        phi, gamma = flow[:, :n], flow[:, n:]
        t = np.arange(len(r), dtype=np.float64) * dt
        y, u = np.empty_like(t), np.empty_like(t)
        c, cc, dc = plant.C[0, :], controller.Cc[0, :], float(controller.Dc[0, 0])
        for k in range(len(r)):
            if k % 64 == 0:
                check_cancelled()
            y[k] = c @ state[:plant.n_states]
            err = float(r[k]) - float(y[k])
            u[k] = cc @ state[plant.n_states:] + dc * err
            if not all(math.isfinite(value) for value in (y[k], err, u[k])):
                raise NumericalInconclusiveError(
                    f"Trajetória contínua não finita na amostra k={k}.",
                    parameters={"sample_index": k},
                )
            if k + 1 < len(r):
                state = phi @ state + gamma[:, 0] * r[k] + gamma[:, 1] * d[k]
                if not np.all(np.isfinite(state)):
                    raise NumericalInconclusiveError(
                        f"Estado contínuo não finito ao avançar para k={k + 1}.",
                        parameters={"sample_index": k + 1},
                    )
    return {"t": t, "r": r, "y": y, "u": u, "v": u, "d": d}


def _unsaturated_poles(plant: StateSpace, controller: DynamicController) -> np.ndarray:
    """Poles of the associated LTI loop (never a saturated-system certificate)."""
    acl = _strictly_proper_loop_matrix(plant, controller)
    if acl.size == 0:
        return np.empty(0, dtype=np.complex128)
    try:
        eig = np.linalg.eigvals(acl)
    except np.linalg.LinAlgError as exc:
        raise NumericalInconclusiveError("O cálculo de polos da malha linear não convergiu.") from exc
    if not np.all(np.isfinite(eig)):
        raise NumericalInconclusiveError("Os polos da malha linear não são finitos.")
    return eig


def _stability_diagnostic(
    plant: StateSpace, controller: DynamicController, *, continuous: bool, saturated: bool,
) -> dict[str, str] | None:
    eig = _unsaturated_poles(plant, controller)
    if continuous:
        if eig.size == 0:
            return None
        spectral_abscissa = float(np.max(eig.real))
        coefficient, limit = spectral_abscissa, 0.0
        evidence = f"maior parte real {spectral_abscissa:.12g} s⁻¹"
    else:
        spectral_radius = float(np.max(np.abs(eig))) if eig.size else 0.0
        if not math.isfinite(spectral_radius):
            raise NumericalInconclusiveError("O raio espectral da malha linear não é finito.")
        coefficient, limit = spectral_radius, 1.0
        evidence = f"raio espectral {spectral_radius:.12g}"
    if coefficient < limit - 1e-9:
        return None
    mode = "instável" if coefficient > limit + 1e-9 else "próxima do limite de estabilidade"
    scope = " sem saturação" if saturated else ""
    return {
        "code": "UNSATURATED_LOOP_NOT_ASYMPTOTICALLY_STABLE",
        "message": f"Malha LTI{scope} {mode} ({evidence}).",
    }


@dataclass(frozen=True)
class _Scenario:
    id: str
    plant_ref: dict[str, Any]
    x0: Any
    reference_before: float
    reference_after: float
    reference_index: int
    disturbance_index: int | None
    r: np.ndarray
    d: np.ndarray
    limits: tuple[float, float] | None
    relative_band: float
    absolute_band: float | None
    min_samples: int
    requirements: tuple[tuple[str, str, float, float], ...]


_METRICS = frozenset({"iae", "peak_u", "peak_v", "overshoot_percent", "settling_time"})
_MAX_SAFE_INTEGER = 2**53 - 1


def _mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValidationError(f"{label} deve ser um objeto.")
    return value


def _bounded_list(value: Any, label: str, low: int, high: int) -> list[Any]:
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise ValidationError(f"{label} deve ser uma lista com {low} a {high} itens.")
    return value


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{label} deve ser uma string não vazia.")
    return value


def _ref(raw: Any, expected_kind: str | tuple[str, ...]) -> dict[str, Any]:
    ref = _mapping(raw, "Revisão")
    kinds = (expected_kind,) if isinstance(expected_kind, str) else expected_kind
    kind = ref.get("kind")
    if not isinstance(kind, str) or kind not in kinds:
        raise UnsupportedModelError(f"A referência do ensaio deve apontar para {' ou '.join(kinds)}.")
    return {
        "kind": kind,
        "id": _text(ref.get("id"), "Identidade do ativo"),
        "revision": _integer(ref.get("revision"), "Revisão do ativo", 0, _MAX_SAFE_INTEGER),
    }


def _ref_key(ref: Mapping[str, Any]) -> tuple[str, int]:
    return str(ref["id"]), int(ref["revision"])


def _bound_plant(ref: Mapping[str, Any], plants: _PlantBindings) -> ExperimentPlant:
    kind = str(ref["kind"])
    identity = _ref_key(ref)
    key: RefKey = (kind, *identity)
    index = cast(Mapping[RefKey | tuple[str, int], ExperimentPlant], plants)
    plant = index[key] if key in index else index.get(identity)
    if (
        not isinstance(plant, (StateSpace, TransferFunction))
        or (plant.kind, plant.id, plant.revision) != key
    ):
        raise ValidationError(f"Revisão exata da planta não encontrada: {key!r}.")
    return plant


def _realize_transfer_function(plant: TransferFunction) -> StateSpace:
    """Use an internal controllable companion realization, never an archived asset."""
    if not plant.is_siso:
        raise DimensionMismatchError("A função de transferência do ensaio precisa ser SISO.")
    plant.reject_external_delay()
    num, den = plant._channel_descending_z_or_s(0, 0)
    n = len(den) - 1
    if n <= 0 or (len(num) >= len(den) and np.any(num)):
        raise HypothesisViolatedError(
            "A função de transferência precisa ser estritamente própria (D=0), sem laço algébrico.",
        )
    if n > MAX_STATES:
        raise ValidationError(f"Cada realização pode ter no máximo {MAX_STATES} estados.")
    # Unlike tf2ss, do not trim small nonzero leading coefficients by a numerical
    # threshold. This model uses denominator coefficients as declared, without
    # pole-zero cancellations or substitutions of the original asset.
    with np.errstate(over="ignore", invalid="ignore", divide="ignore", under="ignore"):
        lead = den[0]
        normalized_a = den[1:] / lead
        normalized_b = num / lead
    if (
        not np.all(np.isfinite(normalized_a)) or not np.all(np.isfinite(normalized_b))
        or np.any((den[1:] != 0) & (normalized_a == 0))
        or np.any((num != 0) & (normalized_b == 0))
    ):
        raise NumericalInconclusiveError("Os coeficientes normalizados da FT excedem a faixa numérica.")
    a: np.ndarray = np.zeros((n, n), dtype=np.float64)
    b: np.ndarray = np.zeros((n, 1), dtype=np.float64)
    c: np.ndarray = np.zeros((1, n), dtype=np.float64)
    a[0, :] = -normalized_a
    a[1:, :-1] = np.eye(n - 1)
    b[0, 0] = 1.0
    c[0, n - len(num):] = normalized_b
    return StateSpace(
        a, b, c, [[0.0]], dt=plant.dt, input_names=plant.input_names, output_names=plant.output_names,
        units=plant.units, provenance={
            "converted_from": {"kind": plant.kind, "id": plant.id, "revision": plant.revision},
        },
    )


def _parse_requirements(raw: Any) -> tuple[tuple[str, str, float, float], ...]:
    requirements: list[tuple[str, str, float, float]] = []
    for item in _bounded_list(raw, "Requisitos", 0, 32):
        req = _mapping(item, "Requisito")
        metric = _text(req.get("metric"), "Métrica")
        sense = _text(req.get("sense"), "Sentido do limite")
        if metric not in _METRICS or sense not in ("lower", "upper"):
            raise ValidationError(f"Requisito do ensaio não suportado: {metric}/{sense}.")
        limit = _real(req.get("limit"), "Limite do requisito")
        tol = _real(req.get("tolerance"), "Tolerância do requisito")
        threshold = limit + tol if sense == "upper" else limit - tol
        if tol < 0.0 or not math.isfinite(threshold):
            raise ValidationError("Tolerância negativa ou limite efetivo não finito.")
        requirements.append((metric, sense, limit, tol))
    return tuple(requirements)


def _step(signal: Any, label: str, n_steps: int) -> tuple[float, float, int, np.ndarray]:
    value = _mapping(signal, label)
    before = _real(value.get("initial"), f"{label}.initial")
    after = _real(value.get("final"), f"{label}.final")
    index = _integer(value.get("index"), f"{label}.index", 0, n_steps)
    samples: np.ndarray = np.full(n_steps + 1, before, dtype=np.float64)
    samples[index:] = after
    return before, after, index, samples


def _parse_scenario(value: Any, nominal_ref: dict[str, Any], n_steps: int) -> _Scenario:
    scenario = _mapping(value, "Cenário")
    ref = _ref(scenario["plant_ref"], EXPERIMENT_PLANT_KINDS) if "plant_ref" in scenario else nominal_ref
    start, end, reference_index, r = _step(scenario.get("reference"), "Referência", n_steps)
    # For a constant reference, there is no step origin: the observation starts at k=0.
    if start == end:
        reference_index = 0
    load = scenario.get("disturbance")
    d: np.ndarray
    if load is None:
        disturbance_index, d = None, np.zeros(n_steps + 1, dtype=np.float64)
    else:
        load_before, load_after, load_index, d = _step(load, "Perturbação", n_steps)
        if load_before != 0.0:
            raise ValidationError("A carga deve começar em zero antes do degrau.")
        disturbance_index = load_index if load_after != 0.0 else None
    raw_limits = scenario.get("saturation")
    limits = None
    if raw_limits is not None:
        saturation = _mapping(raw_limits, "Saturação")
        low = _real(saturation.get("lower"), "Limite inferior de saturação")
        high = _real(saturation.get("upper"), "Limite superior de saturação")
        if low > high:
            raise ValidationError("O limite inferior de saturação não pode exceder o superior.")
        limits = (low, high)
    relative = _real(scenario.get("settling_fraction", 0.02), "Fração da faixa de acomodação")
    abs_raw = scenario.get("settling_absolute")
    absolute = None if abs_raw is None else _real(abs_raw, "Faixa absoluta de acomodação")
    if not 0.0 < relative <= 1.0 or (absolute is not None and absolute <= 0.0):
        raise ValidationError("A faixa de acomodação precisa ser positiva; fração máxima igual a 1.")
    if start == end and absolute is None:
        raise ValidationError("Referência constante exige faixa absoluta para acomodação.")
    if not math.isfinite(end - start):
        raise ValidationError("A amplitude da referência excede a faixa numérica suportada.")
    return _Scenario(
        id=_text(scenario.get("id"), "Identidade do cenário"),
        plant_ref=ref,
        x0=scenario.get("x0"),
        reference_before=start,
        reference_after=end,
        reference_index=reference_index,
        disturbance_index=disturbance_index,
        r=r,
        d=d,
        limits=limits,
        relative_band=relative,
        absolute_band=absolute,
        min_samples=_integer(
            scenario.get("settling_window", 2),
            "Janela de acomodação", 2, n_steps + 1,
        ),
        requirements=_parse_requirements(scenario.get("requirements", [])),
    )


def _check_experiment_units(
    units: Mapping[str, Any], plant: StateSpace, controller: DynamicController,
) -> None:
    for signal, plant_key, controller_key in (
        ("input", "inputs", "outputs"), ("output", "outputs", "inputs"),
    ):
        p_units = plant.units.get(plant_key)
        c_units = (controller.units or {}).get(controller_key)
        expected = units.get(signal)
        if not isinstance(expected, str):
            raise ValidationError("Declare as unidades de entrada e saída do ensaio.")
        for available in (p_units, c_units):
            if available is not None and (
                not isinstance(available, (list, tuple)) or len(available) != 1
                or not isinstance(available[0], str)
            ):
                raise DimensionMismatchError("A unidade do canal SISO deve ter uma única entrada.")
            if available and available[0] and available[0] != expected:
                raise HypothesisViolatedError(
                    f"Unidade declarada para o canal {signal} não corresponde à realização."
                )


def _judgments(
    requirements: tuple[tuple[str, str, float, float], ...],
    metrics: Mapping[str, float | None] | None,
) -> list[dict[str, str | float | None]]:
    out: list[dict[str, str | float | None]] = []
    for metric, sense, limit, tol in requirements:
        value = None if metrics is None else metrics[metric]
        if metrics is None:
            status, reason = "no_result", "A execução desta célula falhou."
        elif value is None:
            if metric == "settling_time":
                status, reason = "not_met", "Não acomodou no horizonte."
            else:
                status, reason = "not_applicable", "A métrica não se aplica a este cenário."
        elif (value <= limit + tol if sense == "upper" else value >= limit - tol):
            status, reason = "met", "O valor atende ao limite com a tolerância informada."
        else:
            status, reason = "not_met", "O valor não atende ao limite com a tolerância informada."
        out.append({"metric": metric, "status": status, "value": value, "reason": reason})
    return out


def _validate_cell(
    scenario: _Scenario,
    source: ExperimentPlant,
    controller: DynamicController,
    dt: float,
    units: Mapping[str, Any],
    *,
    continuous: bool,
) -> tuple[StateSpace, np.ndarray]:
    if isinstance(source, TransferFunction):
        if not isinstance(scenario.x0, list) or scenario.x0:
            raise ValidationError("Função de transferência exige repouso inicial: use x0=[].")
        plant = _realize_transfer_function(source)
        x0 = np.zeros(plant.n_states, dtype=np.float64)
    else:
        plant = source
        x0 = _vector_x0(scenario.x0, plant.n_states)
    _validate_pair(plant, controller, dt, continuous=continuous)
    _check_experiment_units(units, plant, controller)
    return plant, x0


def _execute_cell(
    s: _Scenario,
    controller_ref: dict[str, Any],
    source: ExperimentPlant,
    controller: DynamicController,
    *,
    dt: float,
    n_steps: int,
    units: Mapping[str, Any],
    check_cancelled: Callable[[], None],
    continuous: bool,
) -> dict[str, Any]:
    cell: dict[str, Any] = {
        "scenario_id": s.id, "controller_ref": controller_ref, "plant_ref": s.plant_ref,
    }
    try:
        plant, x = _validate_cell(s, source, controller, dt, units, continuous=continuous)
        if continuous:
            series = _generate_continuous_series(
                plant, controller, dt=dt, x=x, r=s.r, d=s.d, check_cancelled=check_cancelled,
            )
        else:
            series = _generate_series(
                plant, controller, dt=dt, n_samples=n_steps + 1,
                x=x, r=s.r, d=s.d, limits=s.limits, check_cancelled=check_cancelled,
            )
        metrics = _trajectory_metrics(
            series, dt=dt, reference_before=s.reference_before, reference_after=s.reference_after,
            reference_index=s.reference_index, disturbance_index=s.disturbance_index,
            relative_band=s.relative_band, absolute_band=s.absolute_band, min_samples=s.min_samples,
            saturated=s.limits is not None,
        )
        diagnostics: list[dict[str, str]] = []
        if metrics["settling_time"] is None:
            diagnostics.append({"code": "NOT_SETTLED", "message": "Não acomodou no horizonte."})
        load_time = metrics.pop("load_recovery_time")
        if s.disturbance_index is not None:
            if load_time is None:
                diagnostics.append({
                    "code": "LOAD_NOT_RECOVERED",
                    "message": "Não retornou à faixa de referência após o início do degrau de carga.",
                })
            else:
                diagnostics.append({
                    "code": "LOAD_RECOVERY_TIME",
                    "message": f"Retornou à faixa {load_time:.12g} s após o degrau de carga.",
                })
        stability = _stability_diagnostic(
            plant, controller, continuous=continuous, saturated=s.limits is not None,
        )
        if stability is not None:
            diagnostics.append(stability)
        if s.limits is not None:
            diagnostics.append({
                "code": "SATURATION_WITHOUT_ANTI_WINDUP",
                "message": "O limitador não realimenta a dinâmica interna do controlador.",
            })
        return {
            **cell, "status": "success", "series": {k: v.tolist() for k, v in series.items()},
            "metrics": metrics, "requirements": _judgments(s.requirements, metrics),
            "diagnostics": diagnostics,
        }
    except CancelledError:
        raise
    except ControlLabError as exc:
        return {
            **cell, "status": "failure", "series": None, "metrics": None,
            "requirements": _judgments(s.requirements, None),
            "diagnostics": [{"code": exc.code, "message": exc.message}],
        }


def _read_bindings(
    definition: Mapping[str, Any],
    plants: _PlantBindings,
    controllers: Mapping[tuple[str, int], DynamicController],
) -> tuple[
    float, int, list[dict[str, Any]], list[_Scenario], Mapping[str, Any], bool,
]:
    domain = definition.get("time_domain", "discrete")
    if not isinstance(domain, str) or domain not in ("discrete", "continuous"):
        raise ValidationError("time_domain deve ser discrete ou continuous.")
    continuous = domain == "continuous"
    dt = _period(definition.get("dt"), "Passo da grade (s)" if continuous else "Ts")
    n_steps = _integer(definition.get("n_steps"), "Número de passos", 2, MAX_SAMPLES - 1)
    if not math.isfinite(n_steps * dt):
        raise ValidationError("A grade temporal excede a faixa numérica suportada.")
    nominal_ref = _ref(definition.get("plant_ref"), EXPERIMENT_PLANT_KINDS)
    candidate_refs = [
        _ref(c, "DynamicController") for c in
        _bounded_list(definition.get("controller_refs"), "Controladores", 2, 2)
    ]
    if candidate_refs[0] == candidate_refs[1]:
        raise ValidationError("O ensaio exige duas referências de controlador distintas.")
    scenarios = [
        _parse_scenario(s, nominal_ref, n_steps) for s in
        _bounded_list(definition.get("scenarios"), "Cenários", 1, 3)
    ]
    if continuous and any(s.limits is not None for s in scenarios):
        raise UnsupportedModelError(
            "O ensaio contínuo nominal não inclui saturação.",
            next_step="Remova os limites de atuação para executar a comparação contínua.",
        )
    if scenarios[0].plant_ref != nominal_ref:
        raise ValidationError("O primeiro cenário deve usar a revisão da planta nominal.")
    if len({s.id for s in scenarios}) != len(scenarios):
        raise ValidationError("Os cenários devem ter identidades distintas.")
    units = _mapping(definition.get("units"), "Unidades")
    for s in scenarios:
        _bound_plant(s.plant_ref, plants)
    for r in candidate_refs:
        c_key = _ref_key(r)
        c = controllers.get(c_key)
        if not isinstance(c, DynamicController) or (c.id, c.revision) != c_key:
            raise ValidationError(f"Revisão exata do controlador não encontrada: {c_key!r}.")
    return dt, n_steps, candidate_refs, scenarios, units, continuous


def validate_experiment_bindings(
    definition: Mapping[str, Any],
    plants: _PlantBindings,
    controllers: Mapping[tuple[str, int], DynamicController],
) -> None:
    """Reject inadmissible persisted bindings without computing a trajectory.

    Restore paths require every pinned pair to satisfy the structural profile
    before replacing a live session. At execution time, a separate failure of
    one pair still leaves the other trajectories available.
    """
    dt, _, candidate_refs, scenarios, units, continuous = _read_bindings(definition, plants, controllers)
    for controller_ref in candidate_refs:
        controller = controllers[_ref_key(controller_ref)]
        for scenario in scenarios:
            _validate_cell(
                scenario, _bound_plant(scenario.plant_ref, plants), controller, dt, units,
                continuous=continuous,
            )


def run_experiment(
    definition: Mapping[str, Any],
    plants: _PlantBindings,
    controllers: Mapping[tuple[str, int], DynamicController],
    *,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Execute ordered candidate×scenario cells; callbacks never mutate the models.

    Reject incompatible overall definitions/dependencies. A run-specific numerical or
    compatibility failure leaves that cell without a trajectory or metrics, while
    other candidate×scenario cells still run. Cancellation aborts the whole call.
    """
    def check_cancelled() -> None:
        if cancelled is not None and cancelled():
            raise CancelledError("O ensaio foi cancelado.")

    dt, n_steps, candidate_refs, scenarios, units, continuous = _read_bindings(definition, plants, controllers)
    total = len(candidate_refs) * len(scenarios)
    cells: list[dict[str, Any]] = []
    check_cancelled()
    if progress is not None:
        progress(0, total)
    for controller_ref in candidate_refs:
        controller = controllers[_ref_key(controller_ref)]
        for scenario in scenarios:
            check_cancelled()
            cells.append(_execute_cell(
                scenario, controller_ref, _bound_plant(scenario.plant_ref, plants), controller,
                dt=dt, n_steps=n_steps, units=units, check_cancelled=check_cancelled,
                continuous=continuous,
            ))
            if progress is not None:
                progress(len(cells), total)
    check_cancelled()
    return {"cells": cells}
