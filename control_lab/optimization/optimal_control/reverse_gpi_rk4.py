"""Held-command RK4 and the harmonic objective's physical adjoints."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

import numpy as np

from control_lab.diagnostics import CancelledError, ValidationError

from .reverse_gpi_tape import ReverseTape


@dataclass(frozen=True)
class AdjointResult:
    successor: np.ndarray
    value: float
    dx: np.ndarray
    du: np.ndarray
    valid: bool
    terminal: bool


@dataclass(frozen=True)
class CompositionInputs:
    """Exact scalar forward quantities; backward validity is not certified."""

    stage: float
    tail: float


def harmonic_hold_vjp(
    tape: ReverseTape,
    x: np.ndarray,
    u: np.ndarray,
    *,
    duration: float,
    substeps: int,
    inside: Callable[[np.ndarray], bool],
    action_valid: Callable[[np.ndarray], bool],
    terminal: Callable[[np.ndarray], bool],
    cost: Callable[[np.ndarray, np.ndarray], tuple[float, np.ndarray, np.ndarray]],
    critic: Callable[[np.ndarray], tuple[float, np.ndarray]],
    boundary: Callable[[np.ndarray], tuple[float, np.ndarray]] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> AdjointResult:
    return cast(
        AdjointResult,
        _harmonic_hold(
            tape,
            x,
            u,
            duration=duration,
            substeps=substeps,
            inside=inside,
            action_valid=action_valid,
            terminal=terminal,
            cost=cost,
            critic=critic,
            boundary=boundary,
            cancel_check=cancel_check,
            preview=False,
        ),
    )


def harmonic_hold_composition(tape, x, u, **kwargs) -> CompositionInputs | None:
    """Private preview from the identical scalar forward path.

    A terminal origin or invalid forward path has no supported preview.
    """
    result = _harmonic_hold(tape, x, u, **kwargs, preview=True)
    return result if isinstance(result, CompositionInputs) else None


def _harmonic_hold(
    tape: ReverseTape,
    x: np.ndarray,
    u: np.ndarray,
    *,
    duration: float,
    substeps: int,
    inside: Callable[[np.ndarray], bool],
    action_valid: Callable[[np.ndarray], bool],
    terminal: Callable[[np.ndarray], bool],
    cost: Callable[[np.ndarray, np.ndarray], tuple[float, np.ndarray, np.ndarray]],
    critic: Callable[[np.ndarray], tuple[float, np.ndarray]],
    boundary: Callable[[np.ndarray], tuple[float, np.ndarray]] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    preview: bool,
) -> AdjointResult | CompositionInputs:
    """Differentiate the active branch, without differentiating event tests.

    The callbacks return physical derivatives. `boundary=None` denotes zero
    terminal value; an ellipsoidal quadratic extension supplies value and VJP.
    Numerical rejection is sentinel 1 with zero local gradient, not a proof.
    """
    x, u = np.asarray(x, dtype=float), np.asarray(u, dtype=float)
    if x.ndim != 1 or u.ndim != 1 or len(x) + len(u) != len(tape.symbols):
        raise ValidationError("Dimensão da retenção incompatível com a fita reversa.")
    if type(substeps) is not int or substeps < 1 or not np.isfinite(duration) or duration <= 0:
        raise ValidationError("Duração ou número de subpassos RK4 inválido.")
    h = duration / substeps
    y = x.copy()

    def invalid() -> AdjointResult:
        return AdjointResult(y, 1.0, np.zeros_like(x), np.zeros_like(u), False, False)

    def check_cancel() -> None:
        if cancel_check is not None and cancel_check():
            raise CancelledError("Adjunto de RK4 cancelado.")

    def f(z: np.ndarray) -> tuple[np.ndarray, list[np.ndarray]]:
        if not np.isfinite(z).all() or not inside(z):
            raise ArithmeticError("Estágio RK4 fora do domínio.")
        rate, saved = tape.forward(np.r_[z, u])
        if rate.shape != z.shape:
            raise ValidationError("A fita deve produzir uma taxa por estado.")
        return rate, saved

    def terminal_value(z: np.ndarray) -> tuple[float, np.ndarray]:
        return boundary(z) if boundary is not None else (0.0, np.zeros_like(z))

    def valid_value(val: float, g: np.ndarray) -> bool:
        return 0 <= val <= 1 and g.shape == x.shape and bool(np.isfinite(g).all())

    check_cancel()
    if not np.isfinite(x).all() or not np.isfinite(u).all() or not inside(x) or not action_valid(u):
        return invalid()
    try:
        if terminal(x):
            w, dw = terminal_value(x)
            return (
                AdjointResult(y, w, dw, np.zeros_like(u), True, True)
                if valid_value(w, dw)
                else invalid()
            )
        saved_holds = []
        for _ in range(substeps):
            check_cancel()
            k1, s1 = f(y)
            k2, s2 = f(y + h / 2 * k1)
            k3, s3 = f(y + h / 2 * k2)
            k4, s4 = f(y + h * k3)
            y = y + h * (k1 / 6 + k2 / 3 + k3 / 3 + k4 / 6)
            if not np.isfinite(y).all() or not inside(y):
                return invalid()
            saved_holds.append((s1, s2, s3, s4))
        hit = terminal(y)
        w, dw = terminal_value(y) if hit else critic(y)
        l0, x0, u0 = cost(x, u)
        l1, x1, u1 = cost(y, u)
        if (
            not valid_value(w, dw)
            or not np.isfinite([l0, l1]).all()
            or l0 <= 0
            or l1 < 0
            or (not hit and l1 <= 0)
            or x0.shape != x.shape
            or x1.shape != x.shape
            or u0.shape != u.shape
            or u1.shape != u.shape
        ):
            return invalid()
        g = duration * (l0 / 2 + l1 / 2)
        den = 1 + g * (1 - w)
        if not np.isfinite(g) or g <= 0 or not np.isfinite(den):
            return invalid()
        if preview:
            return CompositionInputs(float(g), float(w))
        inv = 1 / den
        weight = ((1 - w) * inv) ** 2 * (duration / 2)
        lam = dw * inv**2 + weight * x1
        du = weight * (u0 + u1)
        for s1, s2, s3, s4 in reversed(saved_holds):
            check_cancel()
            q4 = tape.backward(s4, h / 6 * lam)
            q3 = tape.backward(s3, h / 3 * lam + h * q4[: len(x)])
            q2 = tape.backward(s2, h / 3 * lam + h / 2 * q3[: len(x)])
            q1 = tape.backward(s1, h / 6 * lam + h / 2 * q2[: len(x)])
            total = q1 + q2 + q3 + q4
            lam = lam + total[: len(x)]
            du = du + total[len(x) :]
        dx = lam + weight * x0
        if not np.isfinite(dx).all() or not np.isfinite(du).all():
            return invalid()
        return AdjointResult(y, (w + g * (1 - w)) * inv, dx, du, True, hit)
    except CancelledError:
        raise
    except (ValidationError, ArithmeticError, ValueError):
        return invalid()
