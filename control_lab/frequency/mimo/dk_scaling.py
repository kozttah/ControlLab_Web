"""Structured complex D-scales: heuristic fitting, exact paired realizations.

One real-rational stable biproper scalar per independent full complex block
(or diagonal scalar block). The same gain/pole/zero triple scales both sides
of a rectangular block, with dimensions from the two port partitions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias

import numpy as np

from .certified_interconnection import MatrixBound, block, hstack, vstack

BoundSystem: TypeAlias = tuple[MatrixBound, MatrixBound, MatrixBound, MatrixBound]
EXACT = MatrixBound.exact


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

    @property
    def dynamic(self) -> bool:
        return self.pole != self.zero

    def bounds(self, inverse: bool = False) -> BoundSystem:
        g = EXACT(np.array([[self.gain]]))
        wd = EXACT(np.ones((1, 1))).divide_exact(self.gain) if inverse else g
        if not self.dynamic:
            return zeros(0, 0), zeros(0, 1), zeros(1, 0), wd
        pole, zero = (self.zero, self.pole) if inverse else (self.pole, self.zero)
        a = EXACT(np.array([[-pole]]))
        b = EXACT(np.ones((1, 1)))
        c = wd.elementwise(EXACT(np.array([[zero]])) - EXACT(np.array([[pole]])))
        return a, b, c, wd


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
    def state_cost(self) -> int:
        return sum(
            (r + c) for g, r, c in zip(self.blocks, self.rows, self.cols, strict=True) if g.dynamic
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
    dynamic: bool,
) -> list[PairedScale]:
    """Fit bounded constant and first-order scales. No approximation is a certificate."""
    from scipy.optimize import least_squares, minimize, minimize_scalar

    if len(rows) <= 1:
        return []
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
        return []
    if not np.all(np.isfinite(samples)):
        return []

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
        result = [constant]
        if not dynamic:
            return result

        # Solve individual minimax scaling problems and fit LOG magnitude.
        # A broad log-frequency domain prevents exact interpolation from
        # creating arbitrary gain as s tends to 0 or infinity.
        pointwise = np.stack([improve(matrix, base) for matrix in samples])
        lo, hi = np.log([1e-3, 1e3])
        w2: np.ndarray = omega**2

        def fitted(param: np.ndarray) -> np.ndarray:
            gain, zero, pole = param
            values = np.full_like(omega, gain)
            finite = np.isfinite(omega)
            values[finite] += 0.5 * (
                np.log(w2[finite] + np.exp(2.0 * zero)) - np.log(w2[finite] + np.exp(2.0 * pole))
            )
            return values

        # Starting from the DC/HF difference avoids a zero/pole pair whose
        # equal initial values are redundant. The alternate starts are cheap.
        filters: list[DScale] = []
        for j in range(width):
            g0 = float(np.clip(pointwise[-1, j], -3.0, 3.0))
            delta = float(pointwise[0, j] - g0)
            guesses = [
                np.array([g0, center + 0.5 * delta, center - 0.5 * delta])
                for center in (-2.0, 0.0, 2.0)
            ]
            costs = []
            for start in guesses:
                ls = least_squares(
                    lambda p: fitted(p) - pointwise[:, j],
                    np.clip(start, [-3.0, lo, lo], [3.0, hi, hi]),
                    bounds=([-3.0, lo, lo], [3.0, hi, hi]),
                    max_nfev=50,
                )
                costs.append((float(ls.cost), ls.x))
            best = min(costs, key=lambda v: v[0])[1]
            if abs(best[1] - best[2]) < 1e-3:
                filters.append(DScale(float(np.exp(best[0]))))
            else:
                gain, zero, pole = map(float, np.exp(best))
                filters.append(DScale(gain, zero, pole))
        scaled = PairedScale(tuple([*filters, DScale(1.0)]), rows, cols)
        if scaled.dynamic:
            result.append(scaled)
        return result
    except (ValueError, OverflowError, FloatingPointError, np.linalg.LinAlgError):
        return []
