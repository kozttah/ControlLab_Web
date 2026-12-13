"""Binary64 product/solve bounds for independent MIMO BRL evaluation.

Errors enclose matrix entries relative to the supplied realized binary64 data.
Finite nonnegative envelopes follow standard dot-product counts, with slack
for rounding in the envelope itself and for underflow. Verification fails
closed on nonfinite arithmetic or if an approximate inverse cannot be proven.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np

from control_lab.diagnostics import NumericalInconclusiveError

_EPS = np.finfo(float).eps
_TINY = np.finfo(float).tiny


def _guard(n: int) -> float:
    return 16.0 * (n + 1) * _EPS


@dataclass(frozen=True)
class MatrixBound:
    x: np.ndarray
    e: np.ndarray

    @classmethod
    def exact(cls, x: np.ndarray) -> MatrixBound:
        return cls(x, np.zeros_like(x))

    @staticmethod
    def _pad(x: np.ndarray, n: int = 1) -> np.ndarray:
        return x * (1.0 + _guard(n)) + _TINY * (n + 1)

    def __neg__(self) -> MatrixBound:
        return MatrixBound(-self.x, self.e)

    def __add__(self, other: MatrixBound) -> MatrixBound:
        e = self.e + other.e + _guard(1) * (np.abs(self.x) + np.abs(other.x))
        return MatrixBound(self.x + other.x, self._pad(e))

    def __sub__(self, other: MatrixBound) -> MatrixBound:
        return self + (-other)

    def __matmul__(self, other: MatrixBound) -> MatrixBound:
        n = self.x.shape[1]
        ax, bx = np.abs(self.x), np.abs(other.x)
        e = self.e @ bx + ax @ other.e + self.e @ other.e + _guard(n) * (ax @ bx)
        return MatrixBound(self.x @ other.x, self._pad(e, n))

    def elementwise(self, other: MatrixBound) -> MatrixBound:
        ax, bx = np.abs(self.x), np.abs(other.x)
        e = self.e * bx + ax * other.e + self.e * other.e + _guard(1) * (ax * bx)
        return MatrixBound(self.x * other.x, self._pad(e))

    def divide_exact(self, divisor: np.ndarray | float) -> MatrixBound:
        val = self.x / divisor
        return MatrixBound(val, self._pad(self.e / np.abs(divisor) + _guard(1) * np.abs(val)))

    def part(self, row: slice, col: slice) -> MatrixBound:
        return MatrixBound(self.x[row, col], self.e[row, col])

    def solve(self, rhs: MatrixBound) -> MatrixBound:
        # For true S, approximate inverse Z and ||I-SZ||∞<1,
        # ||S^-1||∞ <= ||Z||∞/(1-||I-SZ||∞). Residual is evaluated
        # against the input intervals. Treat each RHS column separately.
        n = self.x.shape[0]
        eye = MatrixBound.exact(np.eye(n))
        try:
            with np.errstate(over="raise", invalid="raise", divide="raise"):
                z = np.linalg.solve(self.x, eye.x)
                residual = eye - self @ MatrixBound.exact(z)
                rn = float(np.max(np.sum(np.abs(residual.x) + residual.e, axis=1)))
                rn = (rn + _TINY) * (1 + _guard(n))
                if not math.isfinite(rn) or rn >= 0.5:
                    raise np.linalg.LinAlgError("unverified inverse")
                zn = float(np.linalg.norm(z, np.inf)) * (1 + _guard(n))
                val = np.linalg.solve(self.x, rhs.x)
                err = rhs - self @ MatrixBound.exact(val)
                per_col = (zn / (1 - rn)) * np.max(np.abs(err.x) + err.e, axis=0)
                env = np.broadcast_to(self._pad(per_col, n), val.shape)
                if not np.all(np.isfinite(env)):
                    raise np.linalg.LinAlgError("nonfinite enclosure")
                return MatrixBound(val, env)
        except (np.linalg.LinAlgError, FloatingPointError, ValueError) as exc:
            raise NumericalInconclusiveError(
                "Não foi possível verificar a boa formulação numérica da interconexão LFT.",
                parameters={"reason": "unverified_algebraic_closure"},
            ) from exc


def block(rows: Sequence[Sequence[MatrixBound]]) -> MatrixBound:
    return MatrixBound(
        np.block([[p.x for p in row] for row in rows]),
        np.block([[p.e for p in row] for row in rows]),
    )


def hstack(*parts: MatrixBound) -> MatrixBound:
    return block([parts])


def vstack(*parts: MatrixBound) -> MatrixBound:
    return block([[part] for part in parts])


def closeloop(
    p: dict[str, MatrixBound], k: Sequence[np.ndarray]
) -> tuple[MatrixBound, MatrixBound, MatrixBound, MatrixBound]:
    a, b1, b2, c1, c2, d11, d12, d21, d22 = (
        p[key] for key in ("A", "B1", "B2", "C1", "C2", "D11", "D12", "D21", "D22")
    )
    ka, kb, kc, kd = map(MatrixBound.exact, k)
    s = MatrixBound.exact(np.eye(d22.x.shape[1])) - kd @ d22
    # Retain the basic singular/near-singular guard and also bound the solve.
    sv = np.linalg.svd(s.x, compute_uv=False)
    if not sv.size or float(sv[-1]) <= 1e-12 * max(1.0, float(sv[0])):
        raise NumericalInconclusiveError(
            "Interconexão LFT algebricamente mal posta ou numericamente singular."
        )
    cl_c = s.solve(kc)
    cl_d = s.solve(kd)
    return (
        block(
            [[a + b2 @ cl_d @ c2, b2 @ cl_c], [kb @ (c2 + d22 @ cl_d @ c2), ka + kb @ d22 @ cl_c]]
        ),
        vstack(b1 + b2 @ cl_d @ d21, kb @ (d21 + d22 @ cl_d @ d21)),
        hstack(c1 + d12 @ cl_d @ c2, d12 @ cl_c),
        d11 + d12 @ cl_d @ d21,
    )
