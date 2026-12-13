"""Continuous MIMO uncertainty loops and full-band small-gain certificates."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from control_lab.core.models import StateSpace
from control_lab.diagnostics import UnsupportedModelError, ValidationError

from .synthesis import (
    _build_closed_loop_tzw,
    _eval_sv_max_at_omega,
    _expand_weight_to_ss,
    _hamiltonian_brl_check,
    _to_state_space,
    _try_solve_hinf_gamma_detailed,
)

TOPOLOGIES = ("additive", "input_multiplicative", "output_multiplicative")


def uncertainty_plant(plant: Any, topology: str, weight: Any) -> dict[str, Any]:
    """Build the open port [d;u] -> [q;y]; y is the physical measured output."""
    if topology not in TOPOLOGIES:
        raise ValidationError("Escolha uma topologia de incerteza suportada.")
    g = _to_state_space(plant, name="planta nominal")
    if g.dt is not None:
        raise UnsupportedModelError("Robustez MIMO requer planta LTI contínua.")
    p, m, n = g.n_outputs, g.n_inputs, g.n_states
    k = m if topology == "input_multiplicative" else p
    if isinstance(weight, bool) or isinstance(weight, (str, dict)) or weight is None:
        raise ValidationError("Informe um ganho positivo ou filtro escalar estável.")
    if isinstance(weight, (int, float)):
        if not math.isfinite(weight) or weight <= 0:
            raise ValidationError("O ganho do peso de incerteza deve ser positivo e finito.")
    else:
        weight = _to_state_space(
            weight,
            expected_dt=None,
            has_expected_dt=True,
            expected_shape=(1, 1),
            name="peso de incerteza",
        )
    if max(m, p) > 4 or n + k * getattr(weight, "n_states", 0) > 36:
        raise UnsupportedModelError("Perfil inicial: até 4 canais e 36 estados incluindo o peso.")
    w = _expand_weight_to_ss(weight, k, "uncertainty")
    if w.n_states and max(np.linalg.eigvals(w.A).real) >= -1e-10:
        raise ValidationError("O peso de incerteza deve ser estável.")
    A = np.block(
        [
            [g.A, g.B @ w.C if topology == "input_multiplicative" else np.zeros((n, w.n_states))],
            [np.zeros((w.n_states, n)), w.A],
        ]
    )
    B1 = np.vstack([g.B @ w.D if topology == "input_multiplicative" else np.zeros((n, k)), w.B])
    B2 = np.vstack([g.B, np.zeros((w.n_states, m))])
    if topology == "output_multiplicative":
        C1 = np.hstack([g.C, np.zeros((p, w.n_states))])
        D12 = g.D.copy()
    else:
        C1 = np.zeros((m, n + w.n_states))
        D12 = np.eye(m)
    C2 = np.hstack([g.C, g.D @ w.C if topology == "input_multiplicative" else w.C])
    D21 = g.D @ w.D if topology == "input_multiplicative" else w.D
    D11 = np.zeros((C1.shape[0], k))
    return dict(
        A=A,
        B1=B1,
        B2=B2,
        C1=C1,
        C2=C2,
        D11=D11,
        D12=D12,
        D21=D21,
        D22=g.D,
        n_states=A.shape[0],
        n_w=k,
        n_u=m,
        n_z=C1.shape[0],
        n_y=p,
    )


def _signed_controller(controller: Any, p: dict[str, Any]) -> StateSpace:
    k = _to_state_space(
        controller,
        expected_dt=None,
        has_expected_dt=True,
        expected_shape=(p["n_u"], p["n_y"]),
        name="controlador",
    )
    if getattr(controller, "feedback_sign", "negative") != "negative":
        raise UnsupportedModelError("Este diagrama e perfil exigem realimentação negativa.")
    return StateSpace(A=k.A, B=k.B, C=-k.C, D=-k.D, dt=None)


def _internal(acl: np.ndarray) -> float | None:
    return float(max(np.linalg.eigvals(acl).real)) if acl.size else None


def _grid() -> np.ndarray:
    return np.r_[0.0, np.geomspace(1e-3, 1e3, 61)]


def _norm_bracket(ss: tuple[np.ndarray, ...], probe: float = 1.0) -> tuple[float, float | None]:
    """Lower bound from samples; upper from an independent all-frequency level check."""
    a, b, c, d = ss
    lower = max(
        float(np.linalg.norm(d, 2)), *(_eval_sv_max_at_omega(a, b, c, d, w) for w in _grid())
    )
    if not math.isfinite(lower):
        return lower, None
    if not a.size:
        return lower, lower

    def brl(level: float) -> bool:
        return _hamiltonian_brl_check(a, b, c, d, level, imag_tol=1e-7)[0]

    hi = max(1e-5, probe, lower * 1.001)
    for _ in range(20):
        if brl(hi):
            break
        hi *= 2.0
    else:
        return lower, None
    lo = lower
    if lower < 1.0 < hi:
        if brl(1.0):
            hi = 1.0
        else:
            lo = 1.0  # Search bound only, never report a failed check as a lower witness.
    for _ in range(24):
        if hi - lo <= 1e-5 * max(1.0, hi):
            break
        mid = (hi + lo) / 2.0
        if brl(mid):
            hi = mid
        else:
            lo = mid
    return lower, hi


def _scale_system(ss: tuple[np.ndarray, ...], scale: np.ndarray) -> tuple[np.ndarray, ...]:
    a, b, c, d = ss
    return a, b / scale, c * scale[:, None], d * scale[:, None] / scale


def _find_scale(ss: tuple[np.ndarray, ...], scale: np.ndarray) -> np.ndarray:
    """Find a constant diagonal D on a grid. The final norm check is not on the grid."""
    from scipy.optimize import minimize

    a, b, c, d = ss
    eye = np.eye(a.shape[0])
    samples = [d]
    for w in _grid():
        samples.append(c @ np.linalg.solve(1j * w * eye - a, b) + d if a.size else d)
    m_vals = np.stack(samples)

    def cost(v: np.ndarray) -> float:
        dd = np.exp(np.r_[0.0, v])
        dout = np.r_[dd, np.ones(d.shape[0] - dd.size)]
        din = np.r_[dd, np.ones(d.shape[1] - dd.size)]
        return float(
            np.max(np.linalg.svd(m_vals * dout[None, :, None] / din, compute_uv=False)[:, 0])
        )

    start = np.log(scale[1:] / scale[0])
    fit = minimize(
        cost,
        start,
        method="Powell",
        bounds=[(-3.0, 3.0)] * start.size,
        options={"maxiter": 10, "maxfev": 130},
    )
    # Keep the initial scaling unless the candidate improves the sampled objective.
    return np.exp(np.r_[0.0, fit.x]) if fit.fun < cost(start) else scale


def _validate_structure(p: dict[str, Any], structure: str) -> None:
    if structure not in ("full", "diagonal"):
        raise ValidationError("Escolha bloco cheio ou blocos escalares complexos independentes.")
    if structure == "diagonal" and not (p["n_w"] == p["n_z"] and 2 <= p["n_w"] <= 4):
        raise UnsupportedModelError("Blocos diagonais exigem porta quadrada de 2 a 4 canais.")


def analyze_uncertainty(
    plant: Any, controller: Any, topology: str, weight: Any, structure: str = "full"
) -> dict[str, Any]:
    p = uncertainty_plant(plant, topology, weight)
    _validate_structure(p, structure)
    k = _signed_controller(controller, p)
    if k.n_states > 36:
        raise UnsupportedModelError("Perfil inicial: controlador de até 36 estados.")
    ss = _build_closed_loop_tzw(p, k)
    pole = _internal(ss[0])
    if pole is not None and pole >= -1e-8:
        return dict(status="nominal_not_certified", nominal_max_real_pole=pole)
    lower, upper = _norm_bracket(ss)
    scale = None
    if structure == "diagonal":
        scale = _find_scale(ss, np.ones(p["n_w"]))
        _, scaled_upper = _norm_bracket(_scale_system(ss, scale))
        if scaled_upper is not None and (upper is None or scaled_upper <= upper):
            upper = scaled_upper
        else:
            scale = np.ones(p["n_w"])
    # A sampled norm is a valid lower bound for a full block, but NOT a lower bound for mu.
    status = "inconclusive" if upper is None else ("certified" if upper < 1.0 else "not_certified")
    return dict(
        status=status,
        nominal_max_real_pole=pole,
        upper_bound=upper,
        full_block_lower_bound=lower if structure == "full" and math.isfinite(lower) else None,
        radius_lower_bound=1.0 / upper if upper and upper > 0.0 else None,
        return_is_static_zero=bool(upper == 0.0),
        structure=structure,
        scale=scale.tolist() if scale is not None else None,
    )


def _performance_plant(
    p: dict[str, Any], error_weight: float, effort_weight: float, scale: np.ndarray, gamma: float
) -> dict[str, Any]:
    """Open [scaled d;r;u] -> [scaled q; z/gamma; e], e=r-y."""
    nw, nz, nu, ny = (p[key] for key in ("n_w", "n_z", "n_u", "n_y"))
    n = p["n_states"]
    di = scale if nw == nz else np.ones(nw)
    dq = scale if nw == nz else np.ones(nz)
    e, u = error_weight / gamma, effort_weight / gamma
    return dict(
        A=p["A"],
        B1=np.hstack([p["B1"] / di, np.zeros((n, ny))]),
        B2=p["B2"],
        C1=np.vstack([p["C1"] * dq[:, None], -e * p["C2"], np.zeros((nu, n))]),
        C2=-p["C2"],
        D11=np.block(
            [
                [p["D11"] * dq[:, None] / di, np.zeros((nz, ny))],
                [-e * p["D21"] / di, e * np.eye(ny)],
                [np.zeros((nu, nw)), np.zeros((nu, ny))],
            ]
        ),
        D12=np.vstack([p["D12"] * dq[:, None], -e * p["D22"], u * np.eye(nu)]),
        D21=np.hstack([-p["D21"] / di, np.eye(ny)]),
        D22=-p["D22"],
        n_states=n,
        n_w=nw + ny,
        n_u=nu,
        n_z=nz + ny + nu,
        n_y=ny,
    )


def synthesize_uncertainty(
    plant: Any,
    topology: str,
    weight: Any,
    structure: str = "full",
    error_weight: float = 1.0,
    effort_weight: float = 0.1,
    gamma_target: float = 1.2,
) -> tuple[StateSpace | None, dict[str, Any]]:
    """Seek joint robust stability/performance at a target; bounded constant D–K for diagonal Delta."""
    for value in (error_weight, effort_weight, gamma_target):
        if (
            not isinstance(value, (float, int))
            or isinstance(value, bool)
            or not math.isfinite(value)
            or value <= 0.0
        ):
            raise ValidationError("Pesos de erro e esforço e γ alvo devem ser positivos e finitos.")
    p = uncertainty_plant(plant, topology, weight)
    _validate_structure(p, structure)
    scale = np.ones(p["n_w"])
    best: StateSpace | None = None
    best_bound = math.inf
    best_scale = scale
    rounds: list[float | None] = []
    for _ in range(1 if structure == "full" else 3):
        gp = _performance_plant(p, error_weight, effort_weight, scale, gamma_target)
        sol = None
        for level in (0.9999, 1.1, 1.4, 2.0) if structure == "diagonal" else (0.9999,):
            sol = _try_solve_hinf_gamma_detailed(gp, level)
            if sol is not None:
                break
        if sol is None:
            break
        k = sol["controller"]
        raw = _build_closed_loop_tzw(
            _performance_plant(p, error_weight, effort_weight, np.ones(p["n_w"]), gamma_target), k
        )
        new_scale = _find_scale(raw, scale) if structure == "diagonal" else scale
        _, bound = _norm_bracket(_build_closed_loop_tzw(gp, k))
        used_scale = scale
        if not np.allclose(scale, new_scale):
            updated = _performance_plant(p, error_weight, effort_weight, new_scale, gamma_target)
            _, after = _norm_bracket(_build_closed_loop_tzw(updated, k))
            if after is not None and (bound is None or after < bound):
                bound = after
                used_scale = new_scale
        rounds.append(bound)
        if bound is not None and bound < best_bound:
            best, best_bound, best_scale = k, bound, used_scale
        if np.allclose(scale, new_scale):
            break
        scale = new_scale
    metrics = dict(
        status="certified" if best_bound < 1.0 else "not_certified",
        joint_upper_bound=best_bound if math.isfinite(best_bound) else None,
        robust_performance_bound=gamma_target if best_bound < 1.0 else None,
        iteration_bounds=rounds,
        structure=structure,
        performance_scale=best_scale.tolist() if structure == "diagonal" else None,
    )
    if best is None or best_bound >= 1.0:
        return None, metrics
    # K maps r-y to u. Publish the usual negative-feedback realization on y.
    metrics["stability"] = analyze_uncertainty(plant, best, topology, weight, structure)
    closed = _build_closed_loop_tzw(
        _performance_plant(p, error_weight, effort_weight, np.ones(p["n_w"]), 1.0), best
    )
    a, b, c, d = closed
    nw, nz = p["n_w"], p["n_z"]
    _, nominal_upper = _norm_bracket((a, b[:, nw:], c[nz:], d[nz:, nw:]), gamma_target)
    metrics["nominal_performance_upper_bound"] = nominal_upper
    return best, metrics
