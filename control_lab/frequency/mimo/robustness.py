"""Continuous MIMO uncertainty loops and full-band small-gain certificates."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from control_lab.core.models import StateSpace, TransferFunction
from control_lab.diagnostics import (
    NumericalInconclusiveError,
    UnsupportedModelError,
    ValidationError,
)

from .certified_interconnection import MatrixBound, block, closeloop, hstack, vstack
from .synthesis import (
    _eval_sv_max_at_omega,
    _expand_weight_to_ss,
    _to_state_space,
    _try_solve_hinf_gamma_detailed,
)

TOPOLOGIES = ("additive", "input_multiplicative", "output_multiplicative")
EXACT = MatrixBound.exact


def _zeros(rows: int, cols: int) -> MatrixBound:
    return EXACT(np.zeros((rows, cols)))


def _dto(bounds: dict[str, MatrixBound], **dims: int) -> dict[str, Any]:
    return {**{key: val.x for key, val in bounds.items()}, **dims, "_bounds": bounds}


def _closed(p: dict[str, Any], k: StateSpace) -> tuple[MatrixBound, ...]:
    return closeloop(p["_bounds"], (k.A, k.B, k.C, k.D))


@dataclass(frozen=True)
class FirstOrderWeight:
    dc_gain: float
    hf_gain: float
    corner: float

    @property
    def n_states(self) -> int:
        return 1


def _safe_realize(model: Any, **options: Any) -> StateSpace:
    if isinstance(model, TransferFunction) or (
        isinstance(model, Mapping) and model.get("kind") == "TransferFunction"
    ):
        raise UnsupportedModelError(
            "O certificado MIMO exige uma realização explícita em espaço de estados; "
            "não converte funções de transferência automaticamente."
        )
    return _to_state_space(model, **options)


def uncertainty_plant(plant: Any, topology: str, weight: Any) -> dict[str, Any]:
    """Build the open port [d;u] -> [q;y]; y is the physical measured output."""
    if topology not in TOPOLOGIES:
        raise ValidationError("Escolha uma topologia de incerteza suportada.")
    g = _safe_realize(plant, name="planta nominal")
    if g.dt is not None:
        raise UnsupportedModelError("Robustez MIMO requer planta LTI contínua.")
    p, m, n = g.n_outputs, g.n_inputs, g.n_states
    k = m if topology == "input_multiplicative" else p
    if isinstance(weight, bool) or isinstance(weight, (str, dict)) or weight is None:
        raise ValidationError("Informe um ganho positivo ou filtro escalar estável.")
    if isinstance(weight, (int, float)):
        if not math.isfinite(weight) or weight <= 0:
            raise ValidationError("O ganho do peso de incerteza deve ser positivo e finito.")
    elif isinstance(weight, FirstOrderWeight):
        if any(
            not math.isfinite(v) or v <= 0.0
            for v in (weight.dc_gain, weight.hf_gain, weight.corner)
        ):
            raise ValidationError(
                "Ganhos DC/alta frequência e canto devem ser positivos e finitos."
            )
    else:
        weight = _safe_realize(
            weight,
            expected_dt=None,
            has_expected_dt=True,
            expected_shape=(1, 1),
            name="peso de incerteza",
        )
    if max(m, p) > 4 or n + k * getattr(weight, "n_states", 0) > 36:
        raise UnsupportedModelError("Perfil inicial: até 4 canais e 36 estados incluindo o peso.")
    if isinstance(weight, FirstOrderWeight):
        eye = EXACT(np.eye(k))
        # xdot = wc*(-x+d); y = (W0-Winf)*x + Winf*d.
        # Preserve even a small nonzero feedthrough; no polynomial trimming.
        wc0 = EXACT(np.array(weight.corner))
        hf = EXACT(np.array(weight.hf_gain))
        dc = EXACT(np.array(weight.dc_gain))
        wa, wb = -eye.elementwise(wc0), eye.elementwise(wc0)
        wc, wd = eye.elementwise(dc - hf), eye.elementwise(hf)
        nw = k
    else:
        w = _expand_weight_to_ss(weight, k, "uncertainty")
        if w.n_states and max(np.linalg.eigvals(w.A).real) >= -1e-10:
            raise ValidationError("O peso de incerteza deve ser estável.")
        wa, wb, wc, wd = map(EXACT, (w.A, w.B, w.C, w.D))
        nw = w.n_states
    ga, gb, gc, gd = map(EXACT, (g.A, g.B, g.C, g.D))
    input_mult = topology == "input_multiplicative"
    if topology == "output_multiplicative":
        c1, d12 = hstack(gc, _zeros(p, nw)), gd
    else:
        c1, d12 = _zeros(m, n + nw), EXACT(np.eye(m))
    bounds = dict(
        A=block([[ga, gb @ wc if input_mult else _zeros(n, nw)], [_zeros(nw, n), wa]]),
        B1=vstack(gb @ wd if input_mult else _zeros(n, k), wb),
        B2=vstack(gb, _zeros(nw, m)),
        C1=c1,
        C2=hstack(gc, gd @ wc if input_mult else wc),
        D11=_zeros(c1.x.shape[0], k),
        D12=d12,
        D21=gd @ wd if input_mult else wd,
        D22=gd,
    )
    return _dto(bounds, n_states=n + nw, n_w=k, n_u=m, n_z=c1.x.shape[0], n_y=p)


def _signed_controller(controller: Any, p: dict[str, Any]) -> StateSpace:
    k = _safe_realize(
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


def _verified_pd(mat: np.ndarray, formation_error: np.ndarray) -> bool:
    """Check strict positivity against both formation and factorization error.

    After diagonal congruence, take an approximate Cholesky factor L and
    inverse Z. With r >= ||I-LZ||_2 < 1, the smallest eigenvalue of LL^T
    is at least (1-r)^2/||Z||_2^2. Compare it with an upper bound for
    the residual to the intended matrix. Use Frobenius upper bounds and
    standard gamma_k-style absolute-product allowances for binary64
    operations, including the scaling and residual arithmetic.
    """
    from scipy.linalg import solve_triangular

    diag = np.diag(mat)
    if not np.all(np.isfinite(mat)) or not np.all(diag > 0.0):
        return False
    eps = np.finfo(float).eps
    tiny = np.finfo(float).tiny
    guard = 16.0 * (mat.shape[0] + 1) * eps
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            scales = 1.0 / np.sqrt(diag)
            a = (mat * scales[:, None]) * scales
            e = ((formation_error * scales[:, None]) * scales) * (1.0 + guard)
            a = 0.5 * (a + a.T)
            eye = np.eye(a.shape[0])
            factor = np.linalg.cholesky(a)
            z = solve_triangular(factor, eye, lower=True)
            # The two products and subtraction below are themselves rounded.
            rr = eye - factor @ z
            ri = np.linalg.norm(np.abs(rr) + guard * (eye + np.abs(factor) @ np.abs(z)) + tiny)
            if not math.isfinite(float(ri)) or ri >= 1.0:
                return False
            err = np.linalg.norm(
                np.abs(a - factor @ factor.T)
                + e
                + guard * (np.abs(a) + np.abs(factor) @ np.abs(factor).T)
                + tiny
            )
            zn = np.linalg.norm(z) * (1.0 + guard)
            return bool(
                math.isfinite(float(err))
                and math.isfinite(float(zn))
                and (1.0 - ri) ** 2 > err * zn**2 * (1.0 + guard)
            )
    except (np.linalg.LinAlgError, FloatingPointError, ValueError):
        return False


def _verified_brl(sys: tuple[MatrixBound, ...], level: float, storage: np.ndarray) -> bool:
    """Verify the BRL against all enclosed realization matrices."""
    a, b, c, d = sys
    with np.errstate(over="ignore", invalid="ignore"):
        ap = MatrixBound(a.x.T, a.e.T) @ EXACT(storage)
        ap_t = MatrixBound(ap.x.T, ap.e.T)
        pb = EXACT(storage) @ b
        nw, nz = b.x.shape[1], c.x.shape[0]
        # Treat the square as a rounded operation on the exact supplied level.
        wi = (
            EXACT(np.eye(nw))
            .elementwise(EXACT(np.array(level)))
            .elementwise(EXACT(np.array(level)))
        )
        matrix = block(
            [
                [-ap - ap_t, -pb, -MatrixBound(c.x.T, c.e.T)],
                [-MatrixBound(pb.x.T, pb.e.T), wi, -MatrixBound(d.x.T, d.e.T)],
                [-c, -d, EXACT(np.eye(nz))],
            ]
        )
    return (not storage.size or _verified_pd(storage, np.zeros_like(storage))) and _verified_pd(
        matrix.x, matrix.e
    )


def _brl_storage_check(sys: tuple[MatrixBound, ...], level: float) -> bool:
    """Generate a candidate by CARE, then prove strict inequalities separately."""
    from scipy.linalg import solve_continuous_are, solve_continuous_lyapunov

    a, b, c, d = (part.x for part in sys)
    if not 0.0 < level < math.sqrt(np.finfo(float).max):
        return False
    if not a.size:
        return _verified_brl(sys, level, a)
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            r = d.T @ d - level**2 * np.eye(b.shape[1])
            s = c.T @ d
            q = c.T @ c
            p = solve_continuous_are(a, b, q, r, s=s)
            gain = np.linalg.solve(r, b.T @ p + s.T)
            shifted = a - b @ gain
            # Strictify the Riccati equality using the Lyapunov equation in
            # the stabilizing graph. A failed candidate is never evidence of
            # a lower bound, instability, or absence of a possible certificate.
            eye = np.eye(a.shape[0])
            lift = solve_continuous_lyapunov(shifted.T, -eye)
            lift = 0.5 * (lift + lift.T)
            lb = lift @ b
            curvature = float(np.linalg.norm(lb @ np.linalg.solve(r, lb.T), ord="fro"))
            size = float(np.linalg.norm(lift, ord="fro"))
            tau = min(
                (1.0 + float(np.linalg.norm(p, ord="fro"))) / max(size, 1e-100),
                0.25 / max(curvature, 1e-100),
            )
            storage = p + tau * lift
            storage = 0.5 * (storage + storage.T)
            return _verified_brl(sys, level, storage)
    except (np.linalg.LinAlgError, FloatingPointError, ValueError, OverflowError):
        return False


def _norm_bracket(sys: tuple[MatrixBound, ...], probe: float = 1.0) -> tuple[float, float | None]:
    """Use grid samples only from below and a verified strict BRL above."""
    a, b, c, d = (part.x for part in sys)
    lower = max(
        float(np.linalg.norm(d, 2)), *(_eval_sv_max_at_omega(a, b, c, d, w) for w in _grid())
    )
    if not math.isfinite(lower):
        return lower, None

    def brl(level: float) -> bool:
        return _brl_storage_check(sys, level)

    if not a.size:
        if not np.any(d) and not np.any(sys[-1].e):
            return 0.0, 0.0
        strict_level = lower * (1.0 + 1e-8)
        if brl(strict_level):
            return lower, strict_level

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


def _scale_system(ss: tuple[MatrixBound, ...], scale: np.ndarray) -> tuple[MatrixBound, ...]:
    a, b, c, d = ss
    rows = EXACT(scale[:, None])
    return (a, b.divide_exact(scale), c.elementwise(rows), d.elementwise(rows).divide_exact(scale))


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
    ss = _closed(p, k)
    pole = _internal(ss[0].x)
    if pole is not None and pole >= -1e-8:
        return dict(
            status="nominal_not_certified",
            nominal_max_real_pole=pole,
            reason="A realização nominal tem polo instável ou perto do eixo imaginário.",
        )
    lower, upper = _norm_bracket(ss)
    scale = None
    if structure == "diagonal":
        scale = _find_scale(tuple(x.x for x in ss), np.ones(p["n_w"]))
        _, scaled_upper = _norm_bracket(_scale_system(ss, scale))
        if scaled_upper is not None and (upper is None or scaled_upper <= upper):
            upper = scaled_upper
        else:
            scale = np.ones(p["n_w"])
    # A sampled norm is a valid lower bound for a full block, but NOT a lower bound for mu.
    status = "inconclusive" if upper is None else ("certified" if upper < 1.0 else "not_certified")
    return dict(
        status=status,
        reason={
            "inconclusive": "Não foi possível validar uma cota superior de faixa inteira.",
            "not_certified": "A cota superior verificada não ficou abaixo de 1; não é contraexemplo.",
        }.get(status),
        nominal_max_real_pole=pole,
        upper_bound=upper,
        sampled_return_peak=lower if structure == "full" and math.isfinite(lower) else None,
        radius_lower_bound=float(np.nextafter(1.0 / upper, 0.0)) if upper and upper > 0.0 else None,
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
    dq = EXACT((scale if nw == nz else np.ones(nz))[:, None])
    aw, b1, b2, c1, c2, d11, d12, d21, d22 = (
        p["_bounds"][key] for key in ("A", "B1", "B2", "C1", "C2", "D11", "D12", "D21", "D22")
    )
    e = EXACT(np.array(error_weight)).divide_exact(gamma)
    u = EXACT(np.array(effort_weight)).divide_exact(gamma)
    iy, iu = EXACT(np.eye(ny)), EXACT(np.eye(nu))
    bounds = dict(
        A=aw,
        B1=hstack(b1.divide_exact(di), _zeros(n, ny)),
        B2=b2,
        C1=vstack(c1.elementwise(dq), -e.elementwise(c2), _zeros(nu, n)),
        C2=-c2,
        D11=block(
            [
                [d11.elementwise(dq).divide_exact(di), _zeros(nz, ny)],
                [-e.elementwise(d21).divide_exact(di), e.elementwise(iy)],
                [_zeros(nu, nw), _zeros(nu, ny)],
            ]
        ),
        D12=vstack(d12.elementwise(dq), -e.elementwise(d22), u.elementwise(iu)),
        D21=hstack(-d21.divide_exact(di), iy),
        D22=-d22,
    )
    return _dto(bounds, n_states=n, n_w=nw + ny, n_u=nu, n_z=nz + ny + nu, n_y=ny)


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
        try:
            checked = _closed(gp, k)
            raw = (
                _closed(
                    _performance_plant(
                        p, error_weight, effort_weight, np.ones(p["n_w"]), gamma_target
                    ),
                    k,
                )
                if structure == "diagonal"
                else checked
            )
        except NumericalInconclusiveError:
            rounds.append(None)
            break
        new_scale = (
            _find_scale(tuple(part.x for part in raw), scale) if structure == "diagonal" else scale
        )
        _, bound = _norm_bracket(checked)
        used_scale = scale
        if not np.allclose(scale, new_scale):
            updated = _performance_plant(p, error_weight, effort_weight, new_scale, gamma_target)
            try:
                _, after = _norm_bracket(_closed(updated, k))
            except NumericalInconclusiveError:
                after = None
            if after is not None and (bound is None or after < bound):
                bound = after
                used_scale = new_scale
        rounds.append(bound)
        if bound is not None and bound < best_bound:
            best, best_bound, best_scale = k, bound, used_scale
        if np.allclose(scale, new_scale):
            break
        scale = new_scale
    if best_bound < 1.0:
        status, reason = "certified", None
    elif math.isfinite(best_bound):
        status = "not_certified"
        reason = "Os candidatos encontrados não passaram no teste conjunto; isso não prova inviabilidade."
    else:
        status = "inconclusive"
        reason = (
            "A busca H∞ não encontrou um candidato no perfil DGKF."
            if not rounds
            else "A verificação BRL não validou uma cota para os candidatos."
        )
    metrics = dict(
        status=status,
        reason=reason,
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
    closed = _closed(
        _performance_plant(p, error_weight, effort_weight, np.ones(p["n_w"]), 1.0), best
    )
    a, b, c, d = closed
    nw, nz = p["n_w"], p["n_z"]
    _, nominal_upper = _norm_bracket(
        (
            a,
            b.part(slice(None), slice(nw, None)),
            c.part(slice(nz, None), slice(None)),
            d.part(slice(nz, None), slice(nw, None)),
        ),
        gamma_target,
    )
    metrics["nominal_performance_upper_bound"] = nominal_upper
    return best, metrics
