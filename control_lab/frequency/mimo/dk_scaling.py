"""Structured complex D-scales: heuristic fitting, exact paired realizations.

One real-rational stable biproper scalar per independent full complex block
(or diagonal scalar block). The same gain and sections scale both sides
of a rectangular block, with dimensions from the two port partitions.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import TypeAlias

import numpy as np

from .certified_interconnection import MatrixBound, block, hstack, vstack

BoundSystem: TypeAlias = tuple[MatrixBound, MatrixBound, MatrixBound, MatrixBound]
EXACT = MatrixBound.exact
DEFAULT_D_ORDER = 3
MAX_D_ORDER = 4
FIT_EXCESS_LIMIT = 0.10


def zeros(r: int, c: int) -> MatrixBound:
    return EXACT(np.zeros((r, c)))


def _block_diag(parts: list[MatrixBound]) -> MatrixBound:
    return block(
        [
            [
                part if i == j else zeros(part.x.shape[0], other.x.shape[1])
                for j, other in enumerate(parts)
            ]
            for i, part in enumerate(parts)
        ]
    )


@dataclass(frozen=True)
class DScale:
    """gain * (s + zero)/(s + pole), with all three numbers positive."""

    gain: float
    zero: float = 1.0
    pole: float = 1.0

    sections: tuple[tuple[float, float], ...] = ()

    @property
    def factors(self) -> tuple[tuple[float, float], ...]:
        return tuple((z, p) for z, p in ((self.zero, self.pole), *self.sections) if z != p)

    @property
    def order(self) -> int:
        return len(self.factors)

    @property
    def dynamic(self) -> bool:
        return bool(self.factors)

    def bounds(self, inverse: bool = False) -> BoundSystem:
        g = EXACT(np.array([[self.gain]]))
        wd = EXACT(np.ones((1, 1))).divide_exact(self.gain) if inverse else g
        sys = (zeros(0, 0), zeros(0, 1), zeros(1, 0), wd)
        for zero, pole in self.factors:
            if inverse:
                zero, pole = pole, zero
            a, b, c, d = sys
            diff = EXACT(np.array([[zero]])) - EXACT(np.array([[pole]]))
            sys = (
                block([[a, zeros(a.x.shape[0], 1)], [c, EXACT(np.array([[-pole]]))]]),
                vstack(b, d),
                hstack(c, diff),
                d,
            )
        return sys


def diagonal_system(channels: list[BoundSystem]) -> BoundSystem:
    """Compose SISO or block-diagonal MIMO weights without interpolation."""
    a, b, c, d = (_block_diag([channel[i] for channel in channels]) for i in range(4))
    return a, b, c, d


@dataclass(frozen=True)
class PairedScale:
    blocks: tuple[DScale, ...]
    rows: tuple[int, ...]
    cols: tuple[int, ...]

    @property
    def dynamic(self) -> bool:
        return any(d.dynamic for d in self.blocks)

    @property
    def order(self) -> int:
        return max((d.order for d in self.blocks), default=0)

    @property
    def state_cost(self) -> int:
        return sum(
            g.order * (r + c) for g, r, c in zip(self.blocks, self.rows, self.cols, strict=True)
        )

    def output_filter(self) -> BoundSystem:
        return diagonal_system(
            [
                d.bounds()
                for d, width in zip(self.blocks, self.rows, strict=True)
                for _ in range(width)
            ]
        )

    def inverse_input_filter(self) -> BoundSystem:
        return diagonal_system(
            [
                d.bounds(inverse=True)
                for d, width in zip(self.blocks, self.cols, strict=True)
                for _ in range(width)
            ]
        )


def identity_scale(rows: tuple[int, ...], cols: tuple[int, ...]) -> PairedScale:
    return PairedScale((DScale(1.0),) * len(rows), rows, cols)


def left_filter(p: dict[str, MatrixBound], filter_: BoundSystem) -> dict[str, MatrixBound]:
    """Augment [w;u] -> [z;y] by z' = Fz, leaving y untouched."""
    a, b, c, d = filter_
    n, nf = p["A"].x.shape[0], a.x.shape[0]
    return dict(
        A=block([[p["A"], zeros(n, nf)], [b @ p["C1"], a]]),
        B1=vstack(p["B1"], b @ p["D11"]),
        B2=vstack(p["B2"], b @ p["D12"]),
        C1=hstack(d @ p["C1"], c),
        C2=hstack(p["C2"], zeros(p["C2"].x.shape[0], nf)),
        D11=d @ p["D11"],
        D12=d @ p["D12"],
        D21=p["D21"],
        D22=p["D22"],
    )


def right_filter(p: dict[str, MatrixBound], filter_: BoundSystem) -> dict[str, MatrixBound]:
    """Augment [w;u] -> [z;y] by w=F w', leaving u untouched."""
    a, b, c, d = filter_
    n, nf = p["A"].x.shape[0], a.x.shape[0]
    return dict(
        A=block([[p["A"], p["B1"] @ c], [zeros(nf, n), a]]),
        B1=vstack(p["B1"] @ d, b),
        B2=vstack(p["B2"], zeros(nf, p["B2"].x.shape[1])),
        C1=hstack(p["C1"], p["D11"] @ c),
        C2=hstack(p["C2"], p["D21"] @ c),
        D11=p["D11"] @ d,
        D12=p["D12"],
        D21=p["D21"] @ d,
        D22=p["D22"],
    )


def scale_system(sys: BoundSystem, scale: PairedScale) -> BoundSystem:
    """Apply D_out*M*D_in^-1 using the same bounded arithmetic as the LFT."""
    if not any(d.dynamic or d.gain != 1.0 for d in scale.blocks):
        return sys
    a, b, c, d = sys
    p = dict(
        A=a,
        B1=b,
        B2=zeros(a.x.shape[0], 0),
        C1=c,
        C2=zeros(0, a.x.shape[0]),
        D11=d,
        D12=zeros(c.x.shape[0], 0),
        D21=zeros(0, b.x.shape[1]),
        D22=zeros(0, 0),
    )
    q = left_filter(right_filter(p, scale.inverse_input_filter()), scale.output_filter())
    return q["A"], q["B1"], q["C1"], q["D11"]


def propose_scales(
    system: BoundSystem,
    rows: tuple[int, ...],
    cols: tuple[int, ...],
    omega: np.ndarray,
    max_order: int,
) -> Iterator[tuple[int, PairedScale, float | None]]:
    """Yield constant and lazy increasing-order fits with sampled peak excess."""
    from scipy.optimize import least_squares, minimize, minimize_scalar

    if len(rows) <= 1:
        return
    a, b, c, d = (v.x for v in system)
    ident = np.eye(a.shape[0])
    try:
        samples = np.stack(
            [
                c @ np.linalg.solve(1j * w * ident - a, b) + d if np.isfinite(w) and a.size else d
                for w in omega
            ]
        )
    except np.linalg.LinAlgError:
        return
    if not np.all(np.isfinite(samples)):
        return

    # Last block is a reference gauge. For performance this is the
    # fictitious full block, with different input/output widths allowed.
    row_group: np.ndarray = np.repeat(np.arange(len(rows)), rows)
    col_group: np.ndarray = np.repeat(np.arange(len(cols)), cols)
    width = len(rows) - 1

    def max_sig(v: np.ndarray, matrices: np.ndarray) -> float:
        vals = np.exp(np.r_[v, 0.0])
        return float(
            np.max(
                np.linalg.svd(
                    matrices * vals[row_group][..., None] / vals[col_group],
                    compute_uv=False,
                )[..., 0]
            )
        )

    def improve(matrices: np.ndarray, start: np.ndarray) -> np.ndarray:
        if width == 1:
            fit = minimize_scalar(
                lambda x: max_sig(np.array([x]), matrices),
                bounds=(-3.0, 3.0),
                method="bounded",
                options={"maxiter": 24},
            )
            candidate = np.array([fit.x])
        else:
            fit = minimize(
                max_sig,
                start,
                args=(matrices,),
                method="Powell",
                bounds=[(-3.0, 3.0)] * width,
                options={"maxiter": 7, "maxfev": 100},
            )
            candidate = np.asarray(fit.x)
        return candidate if max_sig(candidate, matrices) < max_sig(start, matrices) else start

    try:
        base = improve(samples, np.zeros(width))
        constant = PairedScale(
            tuple(DScale(float(np.exp(v))) for v in np.r_[base, 0.0]), rows, cols
        )
        yield 0, constant, None
        if not max_order:
            return

        # Each log magnitude is a sum of first-order log magnitudes.
        pointwise = np.stack([improve(matrix, base) for matrix in samples])
        guide = max(max_sig(v, matrix) for v, matrix in zip(pointwise, samples, strict=True))
        lo, hi = np.log([1e-3, 1e3])
        finite = np.isfinite(omega)
        w2 = omega[finite] ** 2

        def fitted(param: np.ndarray) -> np.ndarray:
            values = np.full_like(omega, param[0])
            for z, p in param[1:].reshape(-1, 2):
                values[finite] += 0.5 * (
                    np.log(w2 + np.exp(2.0 * z)) - np.log(w2 + np.exp(2.0 * p))
                )
            return values

        prev = [np.array([float(np.clip(pointwise[-1, j], -3.0, 3.0))]) for j in range(width)]
        for order in range(1, max_order + 1):
            low, high = [-3.0, *([lo] * (2 * order))], [3.0, *([hi] * (2 * order))]
            filters: list[DScale] = []
            traces = []
            for j in range(width):
                target = pointwise[:, j]
                residual = target - fitted(prev[j])
                delta = float(residual[0])
                if order > 1 and abs(delta) < 0.05:
                    delta = float(residual[np.argmax(np.abs(residual))])
                    if abs(delta) < 0.05:
                        delta = 0.05
                guesses = [
                    np.r_[prev[j], center + 0.5 * delta, center - 0.5 * delta]
                    for center in (-2.0, 0.0, 2.0)
                ]
                costs = []
                for start in guesses:
                    ls = least_squares(
                        lambda p: fitted(p) - target,
                        np.clip(start, low, high),
                        bounds=(low, high),
                        max_nfev=50,
                    )
                    costs.append((float(ls.cost), ls.x))
                best = min(costs, key=lambda v: v[0])[1]
                # Keep the nested smaller fit if the nonconvex fit did worse.
                nested = np.r_[prev[j], 0.0, 0.0]
                if np.linalg.norm(fitted(nested) - target) < np.linalg.norm(fitted(best) - target):
                    best = nested
                prev[j] = best
                factors = tuple(
                    (float(np.exp(z)), float(np.exp(p)))
                    for z, p in best[1:].reshape(-1, 2)
                    if abs(z - p) >= 1e-3
                )
                zero, pole = factors[0] if factors else (1.0, 1.0)
                entry = DScale(float(np.exp(best[0])), zero, pole, factors[1:])
                filters.append(entry)
                actual = np.log([entry.gain, *(q for factor in factors for q in factor)])
                traces.append(fitted(actual))
            scale = PairedScale(tuple([*filters, DScale(1.0)]), rows, cols)
            peak = max(
                max_sig(v, m) for v, m in zip(np.stack(traces, axis=1), samples, strict=True)
            )
            excess = max(0.0, (peak - guide) / max(guide, np.finfo(float).tiny))
            yield order, scale, excess
    except (ValueError, OverflowError, FloatingPointError, np.linalg.LinAlgError):
        return
