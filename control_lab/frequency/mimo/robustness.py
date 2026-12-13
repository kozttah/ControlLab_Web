"""Continuous MIMO uncertainty loops and full-band small-gain certificates."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from control_lab.core.models import StateSpace, TransferFunction
from control_lab.diagnostics import (
    NumericalInconclusiveError,
    ResourceLimitError,
    UnsupportedModelError,
    ValidationError,
)

from .certified_interconnection import MatrixBound, block, closeloop, hstack, vstack
from .dk_scaling import (
    DEFAULT_D_ORDER,
    FIT_EXCESS_LIMIT,
    MAX_D_ORDER,
    BoundSystem,
    PairedScale,
    diagonal_system,
    identity_scale,
    left_filter,
    propose_scales,
    right_filter,
    scale_system,
)
from .hinf_lmi import solve_hinf_target
from .synthesis import (
    _eval_sv_max_at_omega,
    _expand_weight_to_ss,
    _to_state_space,
    performance_weight_bounds,
)

TOPOLOGIES = ("additive", "input_multiplicative", "output_multiplicative")
EXACT = MatrixBound.exact


def _number(value: Any, label: str, *, strictly_positive: bool = False) -> float:
    try:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError("tipo não numérico")
        val = float(value)
    except (ValueError, OverflowError) as exc:
        raise ValidationError(f"{label} deve ser um número real finito.") from exc
    if not math.isfinite(val) or val < 0.0 or (strictly_positive and val == 0.0):
        qualifier = "positivo" if strictly_positive else "não negativo"
        raise ValidationError(f"{label} deve ser finito e {qualifier}.")
    return val


def _zeros(rows: int, cols: int) -> MatrixBound:
    return EXACT(np.zeros((rows, cols)))


def _dto(bounds: dict[str, MatrixBound], **dims: int) -> dict[str, Any]:
    return {**{key: val.x for key, val in bounds.items()}, **dims, "_bounds": bounds}


def _closed(p: dict[str, Any], k: StateSpace) -> BoundSystem:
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
    if not isinstance(topology, str) or topology not in TOPOLOGIES:
        raise ValidationError("Escolha uma topologia de incerteza suportada.")
    g = _safe_realize(plant, name="planta nominal")
    if g.dt is not None:
        raise UnsupportedModelError("Robustez MIMO requer planta LTI contínua.")
    p, m, n = g.n_outputs, g.n_inputs, g.n_states
    k = m if topology == "input_multiplicative" else p
    if isinstance(weight, bool) or isinstance(weight, (str, dict)) or weight is None:
        raise ValidationError("Informe um ganho positivo ou filtro escalar estável.")
    if isinstance(weight, (int, float)):
        weight = _number(weight, "Ganho do peso de incerteza", strictly_positive=True)
    elif isinstance(weight, FirstOrderWeight):
        weight = FirstOrderWeight(
            _number(weight.dc_gain, "Ganho DC do peso de incerteza", strictly_positive=True),
            _number(weight.hf_gain, "Ganho em alta frequência", strictly_positive=True),
            _number(weight.corner, "Frequência de canto", strictly_positive=True),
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
    if not isinstance(structure, str) or structure not in ("full", "diagonal"):
        raise ValidationError("Escolha bloco cheio ou blocos escalares complexos independentes.")
    if structure == "diagonal" and not (p["n_w"] == p["n_z"] and 2 <= p["n_w"] <= 4):
        raise UnsupportedModelError("Blocos diagonais exigem porta quadrada de 2 a 4 canais.")


def analyze_uncertainty(
    plant: Any,
    controller: Any,
    topology: str,
    weight: Any,
    structure: str = "full",
    scaling_mode: str = "constant",
    *,
    error_weight: Any = 1.0,
    effort_weight: Any = 0.1,
    gamma_target: float | None = None,
    scaling_max_order: int = DEFAULT_D_ORDER,
) -> dict[str, Any]:
    _validate_mode(scaling_mode)
    _validate_scaling_order(scaling_max_order)
    p = uncertainty_plant(plant, topology, weight)
    _validate_structure(p, structure)
    k = _signed_controller(controller, p)
    if k.n_states > 64:
        raise UnsupportedModelError("Perfil MIMO: controlador de até 64 estados.")
    performance = None
    if gamma_target is not None:
        _validate_gamma(gamma_target)
        performance = _performance_plant(p, error_weight, effort_weight, gamma_target)
    ss = _closed(p, k)
    pole = _internal(ss[0].x)
    if pole is not None and pole >= -1e-8:
        return dict(
            status="nominal_not_certified",
            nominal_max_real_pole=pole,
            reason="A realização nominal tem polo instável ou perto do eixo imaginário.",
            **({"performance_status": "nominal_not_certified"} if performance is not None else {}),
        )
    lower, upper = _norm_bracket(ss)
    scale = None
    dynamic_scale = None
    tried_order = 0
    used_order = 0
    if structure == "diagonal":
        scale = _find_scale(tuple(x.x for x in ss), np.ones(p["n_w"]))
        _, scaled_upper = _norm_bracket(_scale_system(ss, scale))
        if scaled_upper is not None and (upper is None or scaled_upper <= upper):
            upper = scaled_upper
        else:
            scale = np.ones(p["n_w"])
        if scaling_mode == "dynamic":
            sizes = (1,) * p["n_w"]
            old_upper = upper
            upper, candidate, tried_order = _choose_scales(
                ss,
                sizes,
                sizes,
                scaling_max_order,
                upper,
                identity_scale(sizes, sizes),
                dynamic_only=True,
            )
            if candidate.dynamic and (
                old_upper is None or (upper is not None and upper < old_upper)
            ):
                dynamic_scale = _scale_info(candidate, include_reference=True)
                used_order = candidate.order
                scale = None
    # A sampled norm is a valid lower bound for a full block, but NOT a lower bound for mu.
    status = "inconclusive" if upper is None else ("certified" if upper < 1.0 else "not_certified")
    data = dict(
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
        scaling_mode="dynamic" if dynamic_scale is not None else "constant",
        dynamic_scale=dynamic_scale,
        scaling_order=used_order,
        scaling_order_tried=tried_order,
    )
    if performance is not None:
        assert gamma_target is not None
        # The performance plant measures e=r-y, so it receives the original
        # K, not the sign-changed realization used for the stability loop.
        unsigned_k = StateSpace(k.A, k.B, -k.C, -k.D)
        raw = _closed(performance, unsigned_k)
        rows, cols = _performance_partition(p, structure)
        joint, paired, unscaled, tried = _verify_performance(
            raw, rows, cols, scaling_mode, max_order=scaling_max_order
        )
        data["performance_scaling_order_tried"] = tried
        data.update(_performance_data(joint, paired, gamma_target))
        data["unscaled_joint_upper_bound"] = unscaled
        data["nominal_performance_upper_bound"] = _nominal_bound(
            p, unsigned_k, error_weight, effort_weight, gamma_target
        )
    return data


def _validate_mode(scaling_mode: str) -> None:
    if not isinstance(scaling_mode, str) or scaling_mode not in ("constant", "dynamic"):
        raise ValidationError("Escolha escala D constante ou dinâmica.")


def _validate_scaling_order(order: Any) -> None:
    if type(order) is not int or not 1 <= order <= MAX_D_ORDER:
        raise ValidationError(f"Ordem máxima da escala D deve ser inteira de 1 a {MAX_D_ORDER}.")


def _validate_gamma(gamma: float) -> None:
    val = _number(gamma, "γ alvo", strictly_positive=True)
    if not math.sqrt(np.finfo(float).tiny) <= val < math.sqrt(np.finfo(float).max):
        raise ValidationError("O quadrado do γ alvo deve caber em precisão dupla normalizada.")


def _fit_grid() -> np.ndarray:
    return np.r_[_grid(), math.inf]


def _scale_info(scale: PairedScale, *, include_reference: bool = False) -> list[dict[str, Any]]:
    blocks = scale.blocks if include_reference else scale.blocks[:-1]
    return [asdict(d) for d in blocks]


def _performance_partition(
    p: dict[str, Any], structure: str
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Rows: [q; z]; columns: [d; r]. Delta maps rows to columns."""
    if structure == "diagonal":
        rows = cols = (1,) * p["n_w"]
    else:
        rows, cols = (p["n_z"],), (p["n_w"],)
    return (*rows, p["n_y"] + p["n_u"]), (*cols, p["n_y"])


def _performance_plant(
    p: dict[str, Any], error_weight: Any, effort_weight: Any, gamma: float
) -> dict[str, Any]:
    """Open [d;r;u] -> [q; z/gamma; e], e=r-y, z=[W_e e;W_u u]."""
    nw, nz, nu, ny = (p[key] for key in ("n_w", "n_z", "n_u", "n_y"))
    n = p["n_states"]
    aw, b1, b2, c1, c2, d11, d12, d21, d22 = (
        p["_bounds"][key] for key in ("A", "B1", "B2", "C1", "C2", "D11", "D12", "D21", "D22")
    )
    iy, iu = EXACT(np.eye(ny)), EXACT(np.eye(nu))
    bounds = dict(
        A=aw,
        B1=hstack(b1, _zeros(n, ny)),
        B2=b2,
        C1=vstack(c1, -c2, _zeros(nu, n)),
        C2=-c2,
        D11=block(
            [
                [d11, _zeros(nz, ny)],
                [-d21, iy],
                [_zeros(nu, nw), _zeros(nu, ny)],
            ]
        ),
        D12=vstack(d12, -d22, iu),
        D21=hstack(-d21, iy),
        D22=-d22,
    )

    def weighted(spec: Any, channels: int, label: str) -> BoundSystem:
        # Keep the audited profile strict: do not let a malformed DTO be
        # reinterpreted as a permissive legacy preset.
        def check(item: Any, per_channel: bool = False) -> None:
            model_kind = item.get("kind") if isinstance(item, Mapping) else None
            if isinstance(item, TransferFunction) or model_kind == "TransferFunction":
                raise UnsupportedModelError(
                    f"{label}: use um peso explícito em espaço de estados, não uma TF."
                )
            if isinstance(item, StateSpace) or model_kind == "StateSpace":
                return
            if isinstance(item, Mapping):
                keys = set(item)
                if keys == {"channels"} and not per_channel:
                    entries = item["channels"]
                    if not isinstance(entries, (list, tuple)) or len(entries) != channels:
                        raise ValidationError(f"{label}: informe exatamente {channels} canais.")
                    for channel in entries:
                        check(channel, per_channel=True)
                    return
                if keys == {"gain"}:
                    _number(item["gain"], f"Ganho de {label}")
                    return
                if keys == {"dc_gain", "hf_gain", "corner"}:
                    _number(item["dc_gain"], f"Ganho DC de {label}")
                    _number(item["hf_gain"], f"Ganho em alta frequência de {label}")
                    _number(
                        item["corner"], f"Frequência de canto de {label}", strictly_positive=True
                    )
                    return
                raise ValidationError(f"Formato de peso de desempenho {label} não reconhecido.")
            _number(item, f"Ganho de {label}")

        check(spec)
        w = performance_weight_bounds(spec, channels, label)
        try:
            with np.errstate(over="raise", invalid="raise", divide="raise"):
                return w["A"], w["B"], w["C"].divide_exact(gamma), w["D"].divide_exact(gamma)
        except (FloatingPointError, OverflowError) as exc:
            raise ValidationError(f"Peso {label}/γ fora da faixa numérica do certificado.") from exc

    filters = diagonal_system(
        [
            (_zeros(0, 0), _zeros(0, nz), _zeros(nz, 0), EXACT(np.eye(nz))),
            weighted(error_weight, ny, "W_e"),
            weighted(effort_weight, nu, "W_u"),
        ]
    )
    bounds = left_filter(bounds, filters)
    return _dto(
        bounds,
        n_states=bounds["A"].x.shape[0],
        n_w=nw + ny,
        n_u=nu,
        n_z=nz + ny + nu,
        n_y=ny,
    )


def _scaled_plant(p: dict[str, Any], scale: PairedScale) -> dict[str, Any]:
    if not any(d.dynamic or d.gain != 1.0 for d in scale.blocks):
        return p
    bounds = left_filter(
        right_filter(p["_bounds"], scale.inverse_input_filter()), scale.output_filter()
    )
    return _dto(
        bounds,
        n_states=bounds["A"].x.shape[0],
        **{name: p[name] for name in ("n_w", "n_z", "n_u", "n_y")},
    )


def _choose_scales(
    raw: BoundSystem,
    rows: tuple[int, ...],
    cols: tuple[int, ...],
    max_order: int,
    best: float | None,
    scale: PairedScale,
    *,
    dynamic_only: bool = False,
) -> tuple[float | None, PairedScale, int]:
    tried = 0
    for order, candidate, excess in propose_scales(raw, rows, cols, _fit_grid(), max_order):
        tried = order
        if candidate != scale and (not dynamic_only or candidate.dynamic):
            _, upper = _norm_bracket(scale_system(raw, candidate))
            if upper is not None and (best is None or upper < best):
                best, scale = upper, candidate
        if excess is not None and excess <= FIT_EXCESS_LIMIT and best is not None and best < 1:
            break
    return best, scale, tried


def _verify_performance(
    raw: BoundSystem,
    rows: tuple[int, ...],
    cols: tuple[int, ...],
    mode: str,
    seed: PairedScale | None = None,
    seed_bound: float | None = None,
    *,
    max_order: int = DEFAULT_D_ORDER,
) -> tuple[float | None, PairedScale, float | None, int]:
    """Full-band check always uses the enclosed dynamic paired realization."""
    _, unscaled = _norm_bracket(raw)
    best, scale = unscaled, identity_scale(rows, cols)
    if seed is not None and seed_bound is not None and (best is None or seed_bound < best):
        best, scale = seed_bound, seed
    best, scale, tried = _choose_scales(
        raw, rows, cols, max_order if mode == "dynamic" else 0, best, scale
    )
    return best, scale, unscaled, tried


def _performance_data(upper: float | None, scale: PairedScale, gamma: float) -> dict[str, Any]:
    certified = upper is not None and upper < 1.0
    return dict(
        performance_status="certified"
        if certified
        else ("inconclusive" if upper is None else "not_certified"),
        joint_upper_bound=upper,
        robust_performance_bound=gamma if certified else None,
        performance_scale=None if scale.dynamic else [d.gain for d in scale.blocks[:-1]],
        performance_dynamic_scale=_scale_info(scale) if scale.dynamic else None,
        performance_scaling_mode="dynamic" if scale.dynamic else "constant",
        performance_scaling_order=scale.order,
    )


def _nominal_bound(
    p: dict[str, Any], k: StateSpace, error_weight: Any, effort_weight: Any, gamma: float
) -> float | None:
    a, b, c, d = _closed(_performance_plant(p, error_weight, effort_weight, 1.0), k)
    nw, nz = p["n_w"], p["n_z"]
    _, nominal = _norm_bracket(
        (
            a,
            b.part(slice(None), slice(nw, None)),
            c.part(slice(nz, None), slice(None)),
            d.part(slice(nz, None), slice(nw, None)),
        ),
        gamma,
    )
    return nominal


def synthesize_uncertainty(
    plant: Any,
    topology: str,
    weight: Any,
    structure: str = "full",
    error_weight: Any = 1.0,
    effort_weight: Any = 0.1,
    gamma_target: float = 1.2,
    scaling_mode: str = "constant",
    *,
    integral_outputs: tuple[int, ...] = (),
    scaling_max_order: int = DEFAULT_D_ORDER,
) -> tuple[StateSpace | None, dict[str, Any]]:
    """Bounded D–K with an SDP K-step and an independent strict BRL check."""
    _validate_gamma(gamma_target)
    _validate_mode(scaling_mode)
    _validate_scaling_order(scaling_max_order)
    p = uncertainty_plant(plant, topology, weight)
    _validate_structure(p, structure)
    if (
        not isinstance(integral_outputs, (list, tuple))
        or any(type(i) is not int or not 0 <= i < p["n_y"] for i in integral_outputs)
        or len(set(integral_outputs)) != len(integral_outputs)
    ):
        raise ValidationError("Saídas integrais devem ser índices distintos entre 0 e p−1.")
    raw_plant = _performance_plant(p, error_weight, effort_weight, gamma_target)
    rows, cols = _performance_partition(p, structure)
    scale = identity_scale(rows, cols)
    best: StateSpace | None = None
    best_bound = math.inf
    best_scale = scale
    best_unscaled = None
    rounds: list[float | None] = []
    budget_limited = False
    max_tried = 0
    for iteration in range(3):
        gp = _scaled_plant(raw_plant, scale)
        sol = None
        # The looser fixed levels supply a seed for D–K if the original
        # normalized level fails. They never authorize a certificate.
        for level in (0.9999, 1.1, 1.4, 2.0, 4.0):
            try:
                sol = solve_hinf_target(gp, level, integral_outputs=integral_outputs)
            except ResourceLimitError:
                if iteration == 0:
                    raise
                # A more expensive scaled K-step is optional; it may not
                # erase a certificate already proved with the previous K.
                budget_limited = True
                break
            if sol is not None:
                break
        if sol is None:
            break
        k = sol["controller"]
        try:
            raw = _closed(raw_plant, k)
            checked = _closed(gp, k)
            _, seed_bound = _norm_bracket(checked)
            # The recovered LMI storage is an additional candidate in the
            # physical coordinates; BRL verification remains independent.
            storage = sol["storage"] * level**2
            if (seed_bound is None or level < seed_bound) and _verified_brl(
                checked, level, storage
            ):
                seed_bound = level
            bound, used_scale, unscaled, tried = _verify_performance(
                raw,
                rows,
                cols,
                scaling_mode,
                scale,
                seed_bound,
                max_order=scaling_max_order,
            )
            max_tried = max(max_tried, tried)
        except NumericalInconclusiveError:
            rounds.append(None)
            break
        rounds.append(bound)
        if bound is not None and bound < best_bound:
            best, best_bound, best_scale, best_unscaled = k, bound, used_scale, unscaled
        if bound is None or scale == used_scale:
            break
        scale = used_scale

    upper = best_bound if math.isfinite(best_bound) else None
    metrics = _performance_data(upper, best_scale, gamma_target)
    metrics.update(
        status=metrics["performance_status"],
        reason={
            "inconclusive": (
                "A busca H∞ por LMI não encontrou um candidato verificável."
                if not rounds
                else "A verificação BRL não validou uma cota para os candidatos."
            ),
            "not_certified": (
                "Os candidatos não passaram no teste conjunto; isso não prova inviabilidade."
            ),
        }.get(metrics["performance_status"]),
        iteration_bounds=rounds,
        structure=structure,
        scaling_mode=metrics["performance_scaling_mode"],
        unscaled_joint_upper_bound=best_unscaled,
        scaling_budget_limited=budget_limited,
        performance_scaling_order_tried=max_tried,
        integral_outputs=list(integral_outputs),
    )
    if best is None or best_bound >= 1.0:
        return None, metrics
    metrics["stability"] = analyze_uncertainty(
        plant, best, topology, weight, structure, scaling_mode, scaling_max_order=scaling_max_order
    )
    metrics["nominal_performance_upper_bound"] = _nominal_bound(
        p, best, error_weight, effort_weight, gamma_target
    )
    return best, metrics
