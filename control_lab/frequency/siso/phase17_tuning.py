"""Explicit SISO tuning profiles; no implicit temporal model conversion."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import Any

import numpy as np
from scipy import optimize, signal

from control_lab.core.controllers import DynamicController, _validate_feedback_sign
from control_lab.core.interconnect import interconnect
from control_lab.core.models import StateSpace, TransferFunction
from control_lab.diagnostics import (
    CancelledError,
    ControlLabError,
    HypothesisViolatedError,
    NumericalInconclusiveError,
    Result,
    UnsupportedModelError,
    ValidationError,
    WarningItem,
    build_provenance,
)

from ._utils import extract_siso_tf_channel, handle_failure
from .design import _series_tf, _tf_to_dynamic_controller, design_pid
from .margins import stability_margins

_PROFILE_LIMIT = 32
_PROFILES = {
    "manual": {"Kp", "Ki", "Kd", "N"},
    "crossover": {"omega_gc", "target_phase_margin_deg", "N"},
    "legacy_crossover": {"omega_gc", "target_phase_margin_deg", "N"},
    "simc": {"reduction_mode", "process_gain", "tau1", "delay", "tau2", "tau_c", "N"},
    "cohen_coon": {"reduction_mode", "process_gain", "tau1", "delay", "N"},
    "ziegler_nichols": {"reduction_mode", "process_gain", "tau1", "delay", "N"},
    "amigo": {"reduction_mode", "process_gain", "tau1", "delay", "N"},
    "optimize": {"Kp", "Ki", "Kd", "N", "index", "horizon", "control_limit"},
    "direct": {"target_time_constant", "target_order", "target_dc_gain", "target_tf"},
}
_EMPIRICAL_SOURCES = {
    "simc": "https://skoge.folk.ntnu.no/publications/2003/tuningPID/",
    "cohen_coon": "https://doi.org/10.1115/1.4015451",
    "ziegler_nichols": "https://doi.org/10.1115/1.4019264",
    "amigo": "https://doi.org/10.1016/j.jprocont.2004.01.002",
}


def _number(parameters: Mapping[str, Any], key: str, default: float | None = None) -> float:
    value = parameters.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise ValidationError(f"{key} precisa ser um número real finito.")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValidationError(f"{key} precisa ser um número real finito.") from exc
    if not math.isfinite(result):
        raise ValidationError(f"{key} precisa ser um número real finito.")
    return result


def _positive(parameters: Mapping[str, Any], key: str, default: float | None = None) -> float:
    value = _number(parameters, key, default)
    if value <= 0.0:
        raise ValidationError(f"{key} deve ser estritamente positivo.")
    return value


def _gains(parameters: Mapping[str, Any], structure: str) -> tuple[float, float, float]:
    kp, ki, kd = (_number(parameters, key, 0.0) for key in ("Kp", "Ki", "Kd"))
    if structure == "PI" and kd != 0.0:
        raise ValidationError("Um PI não possui ação derivativa; use Kd=0 ou selecione PID.")
    if ki == 0.0 or (structure == "PID" and kd == 0.0):
        raise HypothesisViolatedError(
            "A estrutura PI requer Ki não nulo; PID requer Ki e Kd não nulos."
        )
    return kp, ki, kd


def _tf(num: Any, den: Any, dt: float | None, provenance: dict[str, Any] | None = None) -> TransferFunction:
    numerator = np.trim_zeros(np.asarray(num, dtype=np.float64), "f")
    denominator = np.trim_zeros(np.asarray(den, dtype=np.float64), "f")
    if numerator.size == 0 or denominator.size == 0 or not (
        np.all(np.isfinite(numerator)) and np.all(np.isfinite(denominator))
    ):
        raise NumericalInconclusiveError("Polinômios inválidos ou fora do intervalo numérico.")
    # The controller remains proper; no hidden differentiation or rational approximation.
    if numerator.size > denominator.size:
        raise HypothesisViolatedError("O controlador exato não é próprio; use um alvo de ordem maior.")
    return TransferFunction(
        num=numerator,
        den=denominator,
        dt=dt,
        variable="s" if dt is None else "z",
        poly_order="descending",
        provenance=provenance,
    )


def _pid(
    gains: tuple[float, float, float],
    n: float,
    dt: float | None,
    provenance: dict[str, Any] | None = None,
) -> TransferFunction:
    kp, ki, kd = gains
    if dt is None:
        if kd == 0.0:
            return _tf([kp, ki], [1.0, 0.0], None, provenance)
        return _tf([kp + kd * n, kp * n + ki, ki * n], [1.0, n, 0.0], None, provenance)
    # q=(z-1)/(Ts*z), I=1/q and D=N*q/(q+N), in parallel. The
    # direct feedthrough is intentional (backward Euler), not Phase 16's Euler PI.
    qi, qd = np.array([1.0, -1.0]), np.array([dt, 0.0])
    pole = qi + n * qd
    if kd == 0.0:
        return _tf(kp * qi + ki * qd, qi, dt, provenance)
    den = np.polymul(qi, pole)
    num = kp * den + ki * np.polymul(qd, pole) + kd * n * np.polymul(qi, qi)
    return _tf(num, den, dt, provenance)


def _strictly_stable(poles: np.ndarray, dt: float | None) -> bool:
    if not np.all(np.isfinite(poles)):
        return False
    if poles.size == 0:
        return True
    return bool(
        np.all(np.real(poles) < -1e-9) if dt is None else np.all(np.abs(poles) < 1.0 - 1e-9)
    )


def _is_minimum_phase(ch: Mapping[str, Any]) -> bool:
    num = np.trim_zeros(ch["num"], "f")
    return bool(num.size > 0 and _strictly_stable(np.roots(num), ch["dt"]))


def _loop(plant: StateSpace, tf: TransferFunction, sign: str) -> tuple[DynamicController, StateSpace]:
    controller = _tf_to_dynamic_controller(tf, feedback_sign=sign)
    cl = interconnect(plant, controller, sign_convention=sign)
    if not isinstance(cl, StateSpace):
        raise UnsupportedModelError("O projeto SISO requer uma realização linear para a malha.")
    return controller, cl


def _at(ch: Mapping[str, Any], z: complex) -> complex:
    denominator = complex(np.polyval(ch["den"], z))
    if abs(denominator) < 1e-15 or not math.isfinite(abs(denominator)):
        raise NumericalInconclusiveError("Avaliação de frequência singular para o modelo.")
    result = complex(np.polyval(ch["num"], z)) / denominator
    if not math.isfinite(abs(result)):
        raise NumericalInconclusiveError("Avaliação de frequência não finita.")
    return result


def _crossover(
    ch: Mapping[str, Any],
    params: Mapping[str, Any],
    n: float,
    structure: str,
    sign: str,
) -> tuple[tuple[float, float, float], dict[str, Any]]:
    dt = ch["dt"]
    target = _positive(params, "omega_gc", 2.0 if dt is None else min(2.0, 0.2 * math.pi / dt))
    pm = _positive(params, "target_phase_margin_deg", 55.0)
    if pm >= 180.0 or (dt is not None and target >= math.pi / dt):
        raise ValidationError("Use margem em (0, 180)° e cruzamento abaixo de Nyquist no discreto.")
    w_point = 1j * target if dt is None else complex(np.exp(1j * target * dt))
    q = w_point if dt is None else (w_point - 1.0) / (dt * w_point)
    if abs(q) <= 1e-14:
        raise NumericalInconclusiveError("Cruzamento próximo demais de DC para a sintonia.")
    g = _at(ch, w_point) * (1.0 if sign == "negative" else -1.0)
    if abs(g) <= 1e-12:
        raise HypothesisViolatedError("O modelo tem ganho nulo ou insuficiente no cruzamento pedido.")
    desired = complex(np.exp(1j * math.radians(-180.0 + pm))) / g
    ib, db = 1.0 / q, n * q / (q + n)
    # One complex equation gives two real constraints. In PID only,
    # impose an explicit third constraint rather than pretending uniqueness.
    rho = 0.1 * target
    a, b = (1.0 + rho * ib, db) if structure == "PID" else (1.0 + 0j, ib)
    matrix = np.array([[a.real, b.real], [a.imag, b.imag]], dtype=float)
    if np.linalg.cond(matrix) > 1e10:
        raise NumericalInconclusiveError("As bases do controlador estão mal condicionadas no alvo.")
    first, second = (float(gain) for gain in np.linalg.solve(matrix, [desired.real, desired.imag]))
    gains = (first, rho * first, second) if structure == "PID" else (first, second, 0.0)
    if abs(gains[1]) < 1e-12 or (structure == "PID" and abs(gains[2]) < 1e-12):
        raise HypothesisViolatedError("O alvo degenera a estrutura pedida; escolha outra frequência/margem.")
    actual = g * (gains[0] + gains[1] * ib + gains[2] * db)
    return gains, {
        "algorithm": "crossover_point_matching",
        "description": (
            "Iguala o ganho e a fase da malha no ponto selecionado, incluindo o filtro derivativo. "
            "Um cruzamento local não garante que esta seja a margem crítica."
        ),
        "target_omega_gc": target,
        "target_phase_margin_deg": pm,
        "point_gain": float(abs(actual)),
        "point_phase_deg": float(np.angle(actual, deg=True)),
        "equation": "G·(Kp+Ki/q+Kd·N·q/(q+N))=exp(j(−π+PM)); PID: Ki=0,1·ωc·Kp",
        "classification": "exact_at_point_only",
    }


def _automatic_reduction(
    ch: Mapping[str, Any], plant: StateSpace, order: int,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Screen FOPDT/SOPDT models of stable, all-pole real-lag systems."""
    poles = np.linalg.eigvals(plant.A)
    if poles.size == 0 or np.any(np.abs(poles.imag) > 1e-4 * np.abs(poles.real)):
        raise HypothesisViolatedError(
            "A redução automática usa constantes de tempo reais; o modelo é estático ou tem polos oscilatórios.",
            next_step="Informe um modelo reduzido validado ou selecione outro método.",
        )
    taus = np.sort(-1.0 / poles.real)[::-1]
    if any(taus <= 0):
        raise HypothesisViolatedError("A redução automática exige polos reais estritamente estáveis.")
    scale = float(taus[0])
    numerator = np.trim_zeros(ch["num"], "f")
    all_pole = numerator.size == 1
    if numerator.size > 1 and numerator[-1] != 0 and ch["source_kind"] == "StateSpace":
        # ss2tf can leave leading roundoff coefficients on a real all-pole
        # realization. Only admit StateSpace conversion noise at a scaled
        # characteristic rate; original SS is still used in all fit checks.
        active = np.flatnonzero(numerator[:-1])
        scaled_coeff_logs = (
            np.log(np.abs(numerator[active])) - np.log(abs(numerator[-1]))
            - (len(numerator)-1-active)*np.log(scale)
        )
        all_pole = bool(np.all(scaled_coeff_logs <= np.log(64*np.finfo(float).eps)))
    if not all_pole or plant.D[0, 0] != 0:
        raise HypothesisViolatedError(
            "A redução automática inicial exige uma planta sem zeros e estritamente própria.",
            next_step="Informe um modelo reduzido manualmente ou selecione outro método.",
        )
    normalized = taus / scale
    k = float((plant.D - plant.C @ np.linalg.solve(plant.A, plant.B))[0, 0])
    if not math.isfinite(k) or k == 0.0:
        raise NumericalInconclusiveError("Não foi possível confirmar o ganho estático da planta.")
    # Use the unsimplified original state space for both error checks. Time
    # normalization changes units here solely to choose a meaningful grid.
    scaled_a, scaled_b = scale * plant.A, scale * plant.B
    time = np.linspace(0, 8, 641)
    _, y, _ = signal.lsim((scaled_a, scaled_b, plant.C, plant.D), U=np.ones_like(time), T=time)
    omega = np.geomspace(0.1, 2.0, 61)
    original = np.array([
        (plant.C @ np.linalg.solve(1j*w * np.eye(plant.n_states) - scaled_a, scaled_b)
         + plant.D)[0, 0] / k for w in omega
    ])
    candidates: dict[int, tuple[dict[str, float], dict[str, Any]]] = {}
    step_limit, frequency_limit = 0.10, 0.15
    for m in (1, 2):
        if taus.size < m:
            continue
        lag = normalized[:m].copy()
        # Skogestad half rule: the largest discarded lag is shared by the
        # fastest retained lag and the effective delay. All faster lags go to delay.
        theta = 0.0
        if len(normalized) > m:
            half = normalized[m] / 2
            lag[-1] += half
            theta = float(half + np.sum(normalized[m+1:]))
        lag = np.sort(lag)[::-1]
        active = np.maximum(time - theta, 0)
        if m == 1:
            step = -np.expm1(-active / lag[0])
        elif abs(lag[0] - lag[1]) <= 1e-6 * lag[0]:
            q = active / np.mean(lag)
            step = -np.expm1(-q) - q * np.exp(-q)
        else:
            a, b = lag
            step = (a * (-np.expm1(-active / a)) - b * (-np.expm1(-active / b))) / (a - b)
        response = np.exp(-1j * omega * theta) / np.prod(1.0 + 1j * omega[:, None] * lag, axis=1)
        step_error = float(np.max(np.abs(y / k - step)))
        frequency_error = float(np.max(np.abs(response - original) / np.maximum(1e-9, np.abs(original))))
        if not math.isfinite(step_error) or not math.isfinite(frequency_error):
            raise NumericalInconclusiveError("A comparação entre planta e modelo reduzido não foi finita.")
        model = {"process_gain": k, "tau1": float(scale * lag[0]), "delay": scale * theta}
        if m == 2:
            model["tau2"] = float(scale * lag[1])
        candidates[m] = (model, {
            "order": m, "step_error": step_error, "frequency_error": frequency_error,
            "accepted": step_error <= step_limit and frequency_error <= frequency_limit,
        })
    recommended = next((m for m, (_, errors) in candidates.items() if errors["accepted"]), None)
    chosen = candidates.get(order)
    if chosen is None or not chosen[1]["accepted"]:
        status = f"degrau {100*chosen[1]['step_error']:.1f}% e frequência {100*chosen[1]['frequency_error']:.1f}%" if chosen else "ordem indisponível"
        suggestion = f" A triagem recomenda ordem {recommended}." if recommended is not None else ""
        raise HypothesisViolatedError(
            f"A regra exige modelo reduzido de ordem {order}; o ajuste automático não passou ({status}).{suggestion}",
            parameters={
                "required_order": order, "recommended_order": recommended,
                "candidates": [errors for _, errors in candidates.values()],
            },
            next_step="Selecione uma regra compatível com a ordem sugerida ou informe um modelo reduzido validado.",
        )
    return chosen[0], {
        "algorithm": "skogestad_half_rule",
        "classification": "heuristic",
        "selected_order": order,
        "recommended_order": recommended,
        "step_error_limit": step_limit,
        "frequency_error_limit": frequency_limit,
        "frequency_band_rad_s": [float(omega[0] / scale), float(omega[-1] / scale)],
        "step_horizon_s": float(time[-1] * scale),
        "effective_delay_origin": "neglected_lags_only",
        "candidates": [errors for _, errors in candidates.values()],
    }


def _empirical(
    ch: Mapping[str, Any],
    plant: StateSpace,
    method: str,
    structure: str,
    params: Mapping[str, Any],
    sign: str,
) -> tuple[tuple[float, float, float], dict[str, Any]]:
    if ch["dt"] is not None or sign != "negative":
        raise UnsupportedModelError("A variante publicada da regra pressupõe planta contínua e realimentação negativa.")
    mode = params.get("reduction_mode", "manual")
    if mode not in ("manual", "automatic"):
        raise ValidationError("Selecione redução manual ou automática.")
    if not _strictly_stable(np.linalg.eigvals(plant.A), None) or (
        mode == "manual" and not _is_minimum_phase(ch)
    ):
        raise HypothesisViolatedError("Esta variante requer planta estável, autorregulante e de fase mínima.")
    reduction: dict[str, Any] | None = None
    if mode == "automatic":
        if {"process_gain", "tau1", "tau2", "delay"} & params.keys():
            raise ValidationError("Não combine parâmetros do modelo manual com redução automática.")
        model, reduction = _automatic_reduction(ch, plant, 2 if method == "simc" and structure == "PID" else 1)
        params = {**params, **model}
    k = _number(params, "process_gain")
    tau = _positive(params, "tau1")
    delay = _number(params, "delay")
    if mode == "automatic" and method != "simc" and delay <= 0.0:
        raise HypothesisViolatedError(
            "A redução automática encontrou atraso efetivo nulo; a regra selecionada exige atraso positivo.",
            next_step="Use SIMC ou informe um modelo manual se houver atraso real conhecido.",
        )
    if k == 0.0 or delay < 0.0 or (method != "simc" and delay <= 0.0):
        raise HypothesisViolatedError("Informe ganho não nulo e atraso positivo (SIMC também admite atraso zero).")
    dc = k if mode == "automatic" else complex(_at(ch, 0j)).real
    if dc == 0.0 or np.sign(dc) != np.sign(k):
        raise HypothesisViolatedError("O ganho da aproximação deve ter o mesmo sinal do ganho estático da planta.")
    pid = structure == "PID"
    td = 0.0
    extra: dict[str, Any] = {}
    if method == "simc":
        if not pid and "tau2" in params:
            raise ValidationError("O SIMC PI usa o modelo reduzido de primeira ordem; não informe tau2.")
        tau_c = _positive(params, "tau_c", delay if delay > 0.0 else tau)
        kc, ti = (tau / (tau_c + delay)) / k, min(tau, 4.0 * (tau_c + delay))
        if pid:
            td = _positive(params, "tau2")
            if td > tau:
                raise ValidationError("Para SIMC PID, use 0<τ2≤τ1 no modelo reduzido.")
        extra["tau_c"] = tau_c
        equation = "Kc=τ1/[K(τc+θ)]; Ti=min(τ1,4(τc+θ)); PID em série: Td=τ2"
    elif method == "cohen_coon":
        ratio = delay / tau
        if pid:
            kc = (4.0 / 3.0 + ratio / 4.0) / (k * ratio)
            ti = delay * (32.0 + 6.0 * ratio) / (13.0 + 8.0 * ratio)
            td = delay * 4.0 / (11.0 + 2.0 * ratio)
            equation = "r=θ/τ1; Kc=(4/3+r/4)/(K·r); Ti=θ(32+6r)/(13+8r); Td=4θ/(11+2r)"
        else:
            kc = (0.9 + ratio / 12.0) / (k * ratio)
            ti = delay * (30.0 + 3.0 * ratio) / (9.0 + 20.0 * ratio)
            equation = "r=θ/τ1; Kc=(0,9+r/12)/(K·r); Ti=θ(30+3r)/(9+20r)"
    elif method == "ziegler_nichols":
        kc = (1.2 if pid else 0.9) * (tau / delay) / k
        ti = (2.0 if pid else 1.0 / 0.3) * delay
        td = 0.5 * delay if pid else 0.0
        equation = (
            "Curva de reação: Kc=1,2τ1/(Kθ); Ti=2θ; Td=θ/2" if pid
            else "Curva de reação: Kc=0,9τ1/(Kθ); Ti=θ/0,3"
        )
    else:
        if pid:
            kc = (0.2 + 0.45 * tau / delay) / k
            ti = delay * (0.4 * delay + 0.8 * tau) / (delay + 0.1 * tau)
            td = 0.5 * delay * tau / (0.3 * delay + tau)
            equation = "Kc=(0,2+0,45τ1/θ)/K; Ti=θ(0,4θ+0,8τ1)/(θ+0,1τ1); Td=0,5θτ1/(0,3θ+τ1)"
        else:
            kc = (0.15 + (0.35 - delay * tau / (delay + tau)**2) * tau / delay) / k
            ti = delay * (0.35 + 13.0 * tau**2 / (tau**2 + 12.0 * delay * tau + 7.0 * delay**2))
            equation = "Kc=[0,15+(0,35−θτ1/(θ+τ1)^2)τ1/θ]/K; Ti=θ[0,35+13τ1²/(τ1²+12θτ1+7θ²)]"
        extra["setpoint_weighting"] = "not_applied_1dof"
        extra["source_pi"] = "Åström & Hägglund, Advanced PID Control (ISA, 2006), p. 228."
    series = method == "simc" and pid
    # Expand the interacting SIMC gains into parallel ideal form first.
    # The user-selected derivative filter is then applied in the parallel realization.
    kp, ki, kd = kc * (1.0 + td / ti) if series else kc, kc / ti, kc * td
    return (kp, ki, kd), {
        "algorithm": method,
        "classification": "heuristic",
        "description": (
            ("Ganhos da regra na aproximação calculada pela meia-regra de Skogestad. "
             if reduction is not None else "Ganhos da regra na aproximação informada pelo usuário. ")
            + "As margens a seguir são calculadas na planta original."
        ),
        "model_source": mode,
        **({"reduction": reduction} if reduction is not None else {}),
        "source": _EMPIRICAL_SOURCES[method],
        "equation": equation,
        "reduced_model": {"process_gain": k, "tau1": tau, "delay": delay, "tau2": td if series else None},
        "recipe_form": "interacting_series_then_parallel_ideal" if series else "ideal_noninteracting",
        "recipe_parameters": {"Kc": kc, "Ti": ti, "Td": td},
        **extra,
    }


def _remove_shared_numerator_factor(
    target_num: np.ndarray, plant_num: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Remove a common numerator factor, accepting only coefficient-level backward error.

    Euclidean remainders suggest a candidate; no distance-based root
    matching is used. If divisions cannot be verified, retain the original
    polynomials and let the strict controller stability check reject the case.
    """
    originals = [np.trim_zeros(poly, "f") for poly in (target_num, plant_num)]
    if any(poly.size == 0 for poly in originals):
        raise HypothesisViolatedError("A planta e o alvo precisam ter numerador não nulo na síntese direta.")
    scales = [float(np.max(np.abs(poly))) for poly in originals]
    normalized = [poly/scale for poly, scale in zip(originals, scales, strict=True)]
    first, second = sorted(normalized, key=len, reverse=True)
    tol = 32.0*np.finfo(float).eps*max(map(len, normalized))
    while len(second) > 1 and abs(second[0]) > tol:
        def divide(poly: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            q, r = np.polynomial.polynomial.polydiv(poly[::-1], second[::-1])
            return q[::-1], np.trim_zeros(r[::-1], "f")

        quotients = [divide(poly)[0] for poly in normalized]
        verified = []
        for poly, quotient in zip(normalized, quotients, strict=True):
            reconstructed = np.polymul(quotient, second)
            verified.append(
                reconstructed.shape == poly.shape
                and np.all(np.abs(reconstructed - poly) <= tol*np.maximum(np.abs(poly), np.abs(reconstructed)))
            )
        if all(verified):
            return quotients[0]*scales[0], quotients[1]*scales[1], len(second)-1
        remainder = divide(first)[1]
        if not 0 < len(remainder) < len(second):
            break
        first, second = second, remainder/np.max(np.abs(remainder))
    return originals[0], originals[1], 0


def _direct(
    plant: StateSpace,
    ch: Mapping[str, Any],
    params: Mapping[str, Any],
    sign: str,
) -> tuple[TransferFunction, dict[str, Any], dict[str, Any], TransferFunction]:
    if sign != "negative":
        raise UnsupportedModelError("A síntese direta inicial só admite realimentação negativa unitária.")
    dt = plant.dt
    if not _strictly_stable(np.linalg.eigvals(plant.A), dt):
        raise HypothesisViolatedError(
            "Este perfil de síntese direta exige a planta original estritamente estável em malha aberta.",
            next_step="Escolha um método que não inverta o modelo.",
        )
    target: TransferFunction
    target_params: dict[str, Any]
    if "target_tf" in params:
        if set(params) != {"target_tf"} or not isinstance(params["target_tf"], Mapping):
            raise ValidationError("Forneça somente a função de transferência alvo ou os parâmetros do alvo padrão.")
        target = TransferFunction.from_dict(params["target_tf"])
        target.reject_external_delay()
        target_params = {"target": "explicit_transfer_function"}
    else:
        tau = _positive(params, "target_time_constant")
        target_dc_gain = _number(params, "target_dc_gain", 0.9)
        if target_dc_gain == 0.0:
            raise HypothesisViolatedError("O alvo padrão precisa de ganho DC não nulo.")
        order = params.get("target_order", 1)
        if isinstance(order, bool) or not isinstance(order, int) or order not in (1, 2):
            raise ValidationError("target_order deve ser 1 ou 2 no perfil de alvo padrão.")
        if dt is None:
            target = _tf([target_dc_gain], np.polynomial.polynomial.polypow([1.0, tau], order)[::-1], None)
        else:
            decay = math.exp(-dt / tau)
            gain = -math.expm1(-dt / tau)
            target = _tf([target_dc_gain * gain ** order], np.polynomial.polynomial.polypow([-decay, 1.0], order)[::-1], dt)
        target_params = {
            "target": "nominal_repeated_real_pole", "target_time_constant": tau,
            "target_order": order, "target_dc_gain": target_dc_gain,
        }
    if target.dt != dt or not target.is_siso:
        raise HypothesisViolatedError("O alvo deve ser SISO, no mesmo domínio e período da planta.")
    tn, td = target._channel_descending_z_or_s(0, 0)
    if len(td) > _PROFILE_LIMIT + 1 or not _strictly_stable(np.roots(td), dt):
        raise HypothesisViolatedError("O alvo precisa ser estritamente estável e de ordem até 32.")
    # Retain the plant as-is for all physical internal stability/target checks.
    # The common numerator factor belongs to the algebra for C and must not
    # become an unstable hidden state of its transfer-function realization.
    tn_reduced, gn_reduced, shared_degree = _remove_shared_numerator_factor(tn, ch["num"])
    num = np.polymul(tn_reduced, ch["den"])
    den = np.polymul(np.polysub(td, tn), gn_reduced)
    den = np.trim_zeros(den, "f")
    if den.size == 0 or not _strictly_stable(np.roots(den), dt):
        raise HypothesisViolatedError(
            "O controlador não é BIBO-estável: há polo marginal ou instável.",
            next_step=(
                "Preserve em T_d os zeros não mínimos da planta, com suas multiplicidades. "
                "Ganho DC unitário em T_d pode exigir ação integral (polo marginal)."
            ),
        )
    controller = _tf(num, den, dt, {
        "source": "frequency.tune_siso", "method": "direct", "target_tf": target.to_dict(),
        "plant_ref": {"id": plant.id, "revision": plant.revision},
    })
    return controller, target_params, {
        "algorithm": "direct_synthesis",
        "classification": "exact_nominal",
        "description": (
            "A malha nominal segue o alvo; o controlador precisa ser próprio e BIBO-estável. "
            "A realização original da planta é mantida na verificação de estabilidade interna."
        ),
        "equation": "C=Td/[G(1−Td)]",
        "target_tf": target.to_dict(),
        "inverse_profile": "open_loop_stable_controller_bibo_and_internal_stability",
        "controller_bibo_stable": True,
        "shared_numerator_factor_degree": shared_degree,
    }, target


def _verify_direct_target(closed_loop: StateSpace, target: TransferFunction) -> float:
    """Cross-check the realized reference transfer without simplification/cancellation."""
    target_ss = target.to_state_space()

    def evaluate(ss: StateSpace, point: complex) -> complex:
        if ss.n_states == 0:
            return complex(ss.D[0, 0])
        c = point * np.eye(ss.n_states) - ss.A
        return complex((ss.C @ np.linalg.solve(c, ss.B) + ss.D)[0, 0])

    if closed_loop.dt is None:
        target_rate = max(1e-8, float(np.max(np.abs(np.linalg.eigvals(target_ss.A)), initial=0.0)))
        samples = [complex(0.0), *(1j * target_rate * np.geomspace(0.01, 100.0, 15))]
    else:
        samples = list(np.exp(1j * np.linspace(0.0, math.pi, 16)))
    errors = []
    for point in samples:
        expected = evaluate(target_ss, point)
        errors.append(abs(evaluate(closed_loop, point) - expected) / max(1.0, abs(expected)))
    residual = max(errors)
    if not math.isfinite(residual) or residual > 1e-7:
        raise NumericalInconclusiveError(
            "A realização da malha não reproduziu o alvo dentro da tolerância numérica."
        )
    return float(residual)


def _finite_objective(
    plant: StateSpace,
    tf: TransferFunction,
    sign: str,
    time: np.ndarray,
    index: str,
) -> tuple[float, float] | None:
    controller, cl = _loop(plant, tf, sign)
    if not _strictly_stable(np.linalg.eigvals(cl.A), plant.dt):
        return None
    # Include the commanded u, not a clipped signal. This optimization does
    # not simulate an actuator limiter or assume anti-windup.
    s = -1.0 if sign == "negative" else 1.0
    dc, dp = float(controller.Dc[0, 0]), float(plant.D[0, 0])
    scale = 1.0 / (1.0 - s * dc * dp)
    uc = scale * np.hstack([s * dc * plant.C, controller.Cc])
    ud = np.array([[scale * dc]])
    out_c, out_d = np.vstack([cl.C, uc]), np.vstack([cl.D, ud])
    r = np.ones_like(time)
    if plant.dt is None:
        _, output, _ = signal.lsim((cl.A, cl.B, out_c, out_d), U=r, T=time, interp=False)
    else:
        # dlsim can undercount the final sample after floating-point time
        # division. In its native sample mode, input count determines count.
        _, output, _ = signal.dlsim((cl.A, cl.B, out_c, out_d, plant.dt), u=r)
    error = np.abs(1.0 - output[:, 0])
    if index == "ISE":
        error = error**2
    elif index == "ITAE":
        error = time * error
    value = float(np.trapezoid(error, x=time)) if plant.dt is None else float(plant.dt * np.sum(error[:-1]))
    peak = float(np.max(np.abs(output[:, 1])))
    return (value, peak) if math.isfinite(value) and math.isfinite(peak) else None


def _optimize(
    plant: StateSpace,
    params: Mapping[str, Any],
    n: float,
    sign: str,
    structure: str,
    cancelled: Callable[[], bool] | None,
) -> tuple[tuple[float, float, float], dict[str, Any]]:
    baseline = _gains(params, structure)
    index = params.get("index", "IAE")
    if index not in ("IAE", "ISE", "ITAE"):
        raise ValidationError("O índice precisa ser IAE, ISE ou ITAE.")
    dt = plant.dt
    horizon = _positive(params, "horizon", 10.0 if dt is None else 200.0 * dt)
    limit = _positive(params, "control_limit") if "control_limit" in params else None
    if dt is None:
        time = np.linspace(0.0, horizon, 321)
    else:
        steps = horizon / dt
        if not 2 <= steps <= 1200 or not math.isclose(steps, round(steps), rel_tol=1e-10, abs_tol=1e-10):
            raise ValidationError("O horizonte discreto deve ser um múltiplo inteiro de Ts, entre 2 e 1200 passos.")
        time = dt * np.arange(round(steps) + 1, dtype=float)

    def check_cancelled() -> None:
        if cancelled is not None and cancelled():
            raise CancelledError("A otimização da sintonia foi cancelada.")

    def simulate(gains: tuple[float, float, float]) -> tuple[float, float] | None:
        check_cancelled()
        try:
            _gains({"Kp": gains[0], "Ki": gains[1], "Kd": gains[2]}, structure)
            with np.errstate(over="raise", divide="raise", invalid="raise"):
                return _finite_objective(plant, _pid(gains, n, dt), sign, time, index)
        except (NumericalInconclusiveError, ControlLabError, FloatingPointError, np.linalg.LinAlgError):
            return None

    seed = simulate(baseline)
    if seed is None or (limit is not None and seed[1] > limit):
        raise HypothesisViolatedError(
            "O controlador inicial precisa ser estabilizante e respeitar o limite opcional de atuação."
        )
    d = 2 if structure == "PI" else 3
    scales = np.maximum(np.abs(np.asarray(baseline[:d], dtype=float)), 1e-6)
    evaluations, best, best_gains = 0, seed, baseline

    def objective(offset: np.ndarray) -> float:
        nonlocal evaluations, best, best_gains
        gp = np.asarray(baseline[:d]) + scales * offset
        gains = (float(gp[0]), float(gp[1]), float(gp[2]) if d == 3 else 0.0)
        result = simulate(gains)
        evaluations += 1
        if result is None or (limit is not None and result[1] > limit):
            return 2.0  # the incumbent's normalized feasible score is at most 1
        if result[0] < best[0]:
            best, best_gains = result, gains
        return min(1.99, result[0] / max(seed[0], 1e-15))

    solver = optimize.minimize(
        objective, np.zeros(d), method="Powell", bounds=[(-5.0, 5.0)] * d,
        options={"maxiter": 35, "maxfev": 145, "xtol": 1e-3, "ftol": 1e-4},
    )
    check_cancelled()
    return best_gains, {
        "algorithm": "bounded_seeded_powell",
        "classification": "local_finite_horizon",
        "description": (
            "Busca local: degrau unitário, repouso inicial e planta nominal. Candidatos instáveis ou "
            "fora do limite são descartados. O limite é verificado na grade; não é certificação de pico entre amostras."
        ),
        "index": index,
        "horizon": float(time[-1]),
        "evaluation_step": float(time[1]),
        "quadrature": "trapezoidal" if dt is None else "left_rectangles",
        "control_limit": limit,
        "initial_value": seed[0],
        "final_value": best[0],
        "initial_peak_u": seed[1],
        "final_peak_u": best[1],
        "initial_gains": dict(zip(("Kp", "Ki", "Kd"), baseline, strict=True)),
        "evaluations": evaluations,
        "converged": bool(solver.success),
        "improved": best[0] < seed[0],
    }


def tune_siso(
    plant: Any,
    *,
    method: str,
    structure: str = "PI",
    parameters: Mapping[str, Any] | None = None,
    feedback_sign: str = "negative",
    raise_on_error: bool = False,
    cancelled: Callable[[], bool] | None = None,
) -> Result:
    """Tune a named structure or derive a realizable direct-synthesis controller."""
    provenance = build_provenance("frequency.tune_siso", model_revision=getattr(plant, "revision", None))
    warnings: list[WarningItem] = []
    try:
        sign = _validate_feedback_sign(feedback_sign)
        if not isinstance(method, str) or method not in _PROFILES:
            raise ValidationError("Método de sintonia desconhecido.")
        if method != "direct" and structure not in ("PI", "PID"):
            raise ValidationError("Selecione a estrutura PI ou PID.")
        if parameters is not None and not isinstance(parameters, Mapping):
            raise ValidationError("parameters precisa ser um objeto.")
        params = dict(parameters or {})
        if set(params) - _PROFILES[method]:
            raise ValidationError("Há parâmetros não aplicáveis ao método selecionado.")
        if not isinstance(plant, (StateSpace, TransferFunction)):
            raise UnsupportedModelError("Use uma planta SISO LTI (StateSpace ou TransferFunction).")
        if isinstance(plant, StateSpace) and plant.n_states > _PROFILE_LIMIT:
            raise ValidationError("A sintonia admite plantas com até 32 estados.")
        if isinstance(plant, TransferFunction):
            plant.reject_external_delay()
        ch = extract_siso_tf_channel(plant)
        if len(ch["den"]) > _PROFILE_LIMIT + 1:
            raise ValidationError("A sintonia admite plantas com até 32 estados.")
        ss = ch["ss"] if ch["ss"] is not None else ch["tf"].to_state_space()
        dt = ss.dt
        n = _positive(params, "N", 20.0)
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            target_tf: TransferFunction | None = None
            if method == "direct":
                structure = "dynamic"
                tf, actual_params, evidence, target_tf = _direct(ss, ch, params, sign)
            else:
                if method == "manual":
                    gains, evidence = _gains(params, structure), {
                        "algorithm": "manual",
                        "description": "Os ganhos são fornecidos, não sintonizados.",
                    }
                elif method == "crossover":
                    gains, evidence = _crossover(ch, params, n, structure, sign)
                elif method == "legacy_crossover":
                    if dt is not None or sign != "negative":
                        raise UnsupportedModelError("A estimativa antiga só é exposta no contínuo, com realimentação negativa.")
                    target = _positive(params, "omega_gc", 2.0)
                    pm = _positive(params, "target_phase_margin_deg", 55.0)
                    if pm >= 180.0:
                        raise ValidationError("Use margem em (0, 180)°.")
                    legacy = design_pid(
                        plant, N=n, target_bandwidth=target, target_phase_margin_deg=pm,
                        feedback_sign=sign, raise_on_error=True,
                    )
                    if legacy.data is None or legacy.data["structure"] != structure:
                        raise HypothesisViolatedError(
                            "A estimativa antiga resultou em outra estrutura.",
                            next_step="Use a síntese por cruzamento para restringir PI/PID explicitamente.",
                        )
                    p = legacy.data["parameters"]
                    gains = (p["Kp"], p["Ki"], p["Kd"])
                    evidence = {
                        "algorithm": "legacy_crossover_estimate",
                        "description": "Heurística antiga; impõe piso em Kp e calcula a derivada sem considerar o filtro.",
                        "equation": "Kp=max(0,001, cos(φ)/|G|); q=sin(φ)/|G|; q≥0: Kd=q/ωc, Ki=0,1ωcKp; q<0: Kd=0, Ki=−ωc q",
                        "target_omega_gc": target,
                        "target_phase_margin_deg": pm,
                        "classification": "heuristic",
                    }
                elif method == "optimize":
                    gains, evidence = _optimize(ss, params, n, sign, structure, cancelled)
                    if not evidence["improved"]:
                        warnings.append(WarningItem(
                            code="NO_IMPROVEMENT",
                            message="A busca local não melhorou o controlador inicial; os ganhos iniciais foram preservados.",
                        ))
                    elif not evidence["converged"]:
                        warnings.append(WarningItem(
                            code="OPTIMIZATION_BUDGET_REACHED",
                            message="A busca não certificou convergência; apresentado o melhor candidato viável encontrado.",
                        ))
                else:
                    gains, evidence = _empirical(ch, ss, method, structure, params, sign)
                actual_params = dict(zip(("Kp", "Ki", "Kd"), gains, strict=True)) | {"N": n}
                _gains(actual_params, structure)
                tf = _pid(gains, n, dt, {
                    "source": "frequency.tune_siso", "method": method, "structure": structure,
                    "gains": actual_params, "tuning_inputs": params, "feedback_sign": sign,
                    "plant_ref": {"id": plant.id, "revision": plant.revision},
                    "discrete_realization": "backward_euler" if dt is not None else None,
                    "tuning_evidence": evidence,
                })
            controller, closed_loop = _loop(ss, tf, sign)
            if method == "direct" and not _strictly_stable(np.linalg.eigvals(controller.Ac), dt):
                raise HypothesisViolatedError("A realização do controlador não passou no teste de estabilidade BIBO.")
            stable = _strictly_stable(np.linalg.eigvals(closed_loop.A), dt)
            if not stable:
                if method == "direct":
                    raise HypothesisViolatedError("A realização completa não passou na verificação de estabilidade interna.")
                warnings.append(WarningItem(
                    code="CLOSED_LOOP_NOT_ASYMPTOTICALLY_STABLE",
                    message="A malha resultante não é assintoticamente estável no modelo informado.",
                ))
            if target_tf is not None:
                evidence["target_check_max_scaled_error"] = _verify_direct_target(closed_loop, target_tf)
            series = _series_tf(tf, ch["tf"])
            if sign == "positive":
                cn, cd = series._channel_descending_z_or_s(0, 0)
                series = _tf(-cn, cd, dt)
            margins = stability_margins(series)
        margin_data = margins.data
        if margin_data is None:
            warnings.append(WarningItem(
                code="MARGINS_UNAVAILABLE", message="Não foi possível medir as margens da malha resultante.",
            ))
        actual_pm = margin_data.get("critical_phase_margin_deg") if margin_data is not None else None
        evidence = {
            **evidence, "sample_time": dt, "point_margin_is_not_global": True,
            "measured_critical_phase_margin_deg": actual_pm,
            "realization_equation": (
                "C=Kp+Ki/q+Kd·N·q/(q+N); q=(z−1)/(Ts·z)" if dt is not None
                else "C=Kp+Ki/s+Kd·N·s/(s+N)"
            ) if method != "direct" else None,
            "integrator": "backward_euler" if dt is not None and method != "direct" else None,
            "derivative": "backward_euler_filtered" if dt is not None and structure == "PID" else None,
        }
        return Result(
            status="warning" if warnings else "success",
            data={
                "controller": controller.to_dict(), "controller_tf": tf.to_dict(),
                "controller_ref": {"id": controller.id, "revision": controller.revision},
                "controller_kind": controller.kind, "closed_loop": closed_loop.to_dict(),
                "method": method, "structure": structure, "parameters": actual_params,
                "margins_after": margin_data, "evidence": evidence,
            },
            assumptions={
                "domain": "continuous" if dt is None else "discrete",
                "feedback_sign": sign, "no_implicit_discretization": True,
                "controller_configuration": "1dof_error_feedback",
            },
            diagnostics={
                "closed_loop_stable": stable, "phase_margin_after_deg": actual_pm,
                "controller_states": controller.n_states,
            },
            provenance=provenance, warnings=tuple(warnings), error=None,
        )
    except ControlLabError as exc:
        return handle_failure(exc, raise_on_error=raise_on_error, provenance=provenance)
    except (ArithmeticError, FloatingPointError, np.linalg.LinAlgError) as exc:
        return handle_failure(
            NumericalInconclusiveError(f"Sintonia numericamente inconclusiva: {exc}."),
            raise_on_error=raise_on_error, provenance=provenance,
        )
