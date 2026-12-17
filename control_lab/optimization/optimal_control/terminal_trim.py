"""Numerical trim and held-map linearization for a fixed local target."""

from dataclasses import dataclass
from itertools import product

import numpy as np
from scipy.optimize import least_squares

from control_lab.diagnostics import CancelledError, ValidationError


@dataclass(frozen=True)
class TerminalTrim:
    x: np.ndarray
    u: np.ndarray
    active: tuple[int, ...]
    A: np.ndarray
    B: np.ndarray
    dynamics_residual: float
    map_residual: float


def solve_terminal_trim(
    dynamics,
    transition,
    *,
    target,
    state_lower,
    state_upper,
    action_lower,
    action_upper,
    nominal_action=None,
    frozen_indices=(),
    dt=1.0,
    cancelled=None,
) -> TerminalTrim:
    """Find a trim without moving target; linearize the supplied held transition.

    Transition returns the state after one complete hold, rejecting invalid steps.
    Coordinates listed in frozen_indices are kept at target throughout.
    """
    x, xl, xu, ul, uu = (
        np.asarray(a, dtype=float)
        for a in (target, state_lower, state_upper, action_lower, action_upper)
    )
    if (
        x.ndim != 1
        or not x.size
        or xl.shape != x.shape
        or xu.shape != x.shape
        or ul.ndim != 1
        or not 1 <= ul.size <= 4
        or uu.shape != ul.shape
        or not all(np.isfinite(a).all() for a in (x, xl, xu, ul, uu))
        or not np.isfinite(dt)
        or dt <= 0
        or np.any(xl >= xu)
        or np.any(ul >= uu)
        or np.any(x < xl)
        or np.any(x > xu)
    ):
        raise ValidationError("Limites ou ponto inválidos para a trimagem local.")
    sx = (xu - xl) / 2
    su = (uu - ul) / 2
    midpoint = ul + su
    nominal = midpoint if nominal_action is None else np.asarray(nominal_action, dtype=float)
    if (
        nominal.shape != ul.shape
        or not np.isfinite(nominal).all()
        or np.any(nominal < ul)
        or np.any(nominal > uu)
        or not np.isfinite(sx).all()
        or not np.isfinite(su).all()
        or np.any(sx <= 0)
        or np.any(su <= 0)
    ):
        raise ValidationError("Escalas ou ação nominal inválidas para a trimagem.")
    frozen = tuple(frozen_indices)
    if len(set(frozen)) != len(frozen) or any(not 0 <= i < len(x) for i in frozen):
        raise ValidationError("Índices inválidos para as referências constantes.")
    active = tuple(i for i in range(len(x)) if i not in frozen)
    if not active:
        raise ValidationError("A trimagem exige estados físicos.")
    ac = list(active)
    fixed = list(frozen)

    def check():
        if cancelled is not None and cancelled():
            raise CancelledError("Trimagem local cancelada.")

    def rate(z):
        check()
        u = np.clip(midpoint + su * z, ul, uu)
        f = np.asarray(dynamics(x, u), dtype=float)
        if f.shape != x.shape or not np.isfinite(f).all():
            raise ValidationError("Dinâmica inválida na trimagem.")
        return f / sx * dt

    zn = np.clip((nominal - midpoint) / su, -1, 1)
    tol = 1e-8
    candidates = []

    def consider(z):
        value = np.linalg.norm(rate(z), ord=np.inf)
        if value <= tol:
            candidates.append((float(np.linalg.norm(z - zn)), tuple(z), float(value)))

    consider(zn)
    if not candidates:
        for z in (zn, *product((-0.8, 0.8), repeat=len(ul)), np.zeros_like(zn)):
            out = least_squares(
                rate, z, bounds=(-1.0, 1.0), max_nfev=128, gtol=1e-12, ftol=1e-12, xtol=1e-12
            )
            consider(out.x)
    if not candidates:
        raise ValidationError(
            "Nenhum equilíbrio válido encontrado no ponto e na caixa de comandos."
        )
    _, z, f_res = min(candidates)
    u = np.clip(midpoint + su * z, ul, uu)

    def mapped(state, action):
        check()
        y = np.asarray(transition(state, action), dtype=float)
        if (
            y.shape != x.shape
            or not np.isfinite(y).all()
            or np.any(y < xl)
            or np.any(y > xu)
            or (fixed and np.max(np.abs((y[fixed] - x[fixed]) / sx[fixed])) > tol)
        ):
            raise ValidationError("Transição inválida ou referência não constante na trimagem.")
        return y

    map_res = float(np.linalg.norm((mapped(x, u) - x) / sx, ord=np.inf))
    if map_res > tol:
        raise ValidationError("O mapa integrado não preserva o equilíbrio calculado.")

    def jacobian(w, lo, hi, scale, indices, fn):
        columns = []
        for i in indices:
            h = min(1e-5 * scale[i], (w[i] - lo[i]) / 2, (hi[i] - w[i]) / 2)
            if h <= 0:
                raise ValidationError("Equilíbrio na fronteira não admite região local bilateral.")
            plus, minus = w.copy(), w.copy()
            plus[i] += h
            minus[i] -= h
            if plus[i] <= w[i] or minus[i] >= w[i]:
                raise ValidationError("Escala insuficiente para linearização discreta.")
            columns.append((fn(plus)[ac] - fn(minus)[ac]) / (plus[i] - minus[i]))
        return np.column_stack(columns)

    A = jacobian(x, xl, xu, sx, ac, lambda w: mapped(w, u))
    B = jacobian(u, ul, uu, su, range(u.size), lambda w: mapped(x, w))
    As = A * sx[ac][None, :] / sx[ac][:, None]
    Bs = B * su[None, :] / sx[ac][:, None]
    if not np.isfinite(As).all() or not np.isfinite(Bs).all():
        raise ValidationError("Linearização discreta não finita.")
    for lam in np.linalg.eigvals(As):
        if abs(lam) >= 1 and np.linalg.matrix_rank(
            np.column_stack((lam * np.eye(len(ac)) - As, Bs)), tol=1e-8
        ) < len(ac):
            raise ValidationError("Modo discreto não estabilizável no espaço de erro físico.")
    return TerminalTrim(x.copy(), u, active, A, B, f_res, map_res)
