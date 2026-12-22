"""Adaptive knots on 1D/3D Cartesian meshes with positive simplex interpolation."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from math import prod

import numpy as np

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.diagnostics import ResourceLimitError, ValidationError

from .policy import _scores
from .transport import CartesianMesh, _cartesian, _readonly, _target, check_transport_budget

_BATCH = 1024
# Same binary64 roundoff factor used for the tensor probe contrast tie
# (adaptive._STENCIL_TOL), scaled here by the candidate score rather than by
# unit-scale values. This is a rank tie only, not an indicator tolerance.
_RANK_RTOL = 128 * np.finfo(float).eps


def _rank_candidates(candidates: list[tuple[float, int, float]]) -> float:
    """Use axis/knot order for scores indistinguishable at binary64 precision."""
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    total = sum(item[0] for item in candidates)
    # Numerically indistinguishable scores can straddle a hard resource
    # boundary. Rank anchored groups by the existing axis/knot tie-break;
    # retain the original scores for the covered-mass stopping criterion.
    # An anchor (instead of a pairwise tolerant comparator) makes the
    # ordering transitive and does not chain neighboring near-ties.
    begin = 0
    while begin < len(candidates):
        anchor = candidates[begin][0]
        end = begin + 1
        while end < len(candidates) and anchor - candidates[end][0] <= _RANK_RTOL * anchor:
            end += 1
        candidates[begin:end] = sorted(candidates[begin:end], key=lambda item: (item[1], item[2]))
        begin = end
    return total


@dataclass(frozen=True)
class AdaptiveTensorMesh(CartesianMesh):
    """Conforming nonuniform tensor grid, without global retriangulation.

    Refine selected coordinate intervals, not every interval. In 3D each added
    knot extends across its full coordinate plane; this is not octree refinement.
    """

    @property
    def cell_shape(self) -> tuple[int, ...]:
        return tuple(len(axis) - 1 for axis in self.axes)

    @property
    def cell_count(self) -> int:
        return prod(self.cell_shape)

    def _cell_batches(self) -> Iterator[tuple[slice, tuple[np.ndarray, ...]]]:
        shape = self.cell_shape
        for start in range(0, self.cell_count, _BATCH):
            stop = min(start + _BATCH, self.cell_count)
            yield slice(start, stop), np.unravel_index(np.arange(start, stop), shape)

    def samples(self) -> Iterator[tuple[slice, np.ndarray]]:
        """Probe the box midpoint and two off-centre points per state axis."""
        d = len(self.axes)
        offsets = np.full((1 + 2 * d, d), 0.5)
        for j in range(d):
            offsets[1 + 2 * j, j] = 0.25
            offsets[2 + 2 * j, j] = 0.75
        for rows, coordinates in self._cell_batches():
            lo = np.column_stack([axis[k] for axis, k in zip(self.axes, coordinates, strict=True)])
            hi = np.column_stack(
                [axis[k + 1] for axis, k in zip(self.axes, coordinates, strict=True)]
            )
            points = lo[:, None, :] + offsets[None, :, :] * (hi - lo)[:, None, :]
            yield rows, points.reshape(-1, d)

    def interpolate(self, points: np.ndarray, values: np.ndarray) -> np.ndarray:
        indices, weights, valid = self.stencils(points)
        if not np.all(valid):
            raise ValidationError("Ponto fora do domínio.", parameters={"field": "x"})
        return _scores(values, indices, weights, np.zeros(len(indices)))

    def refine(
        self,
        problem: OptimalControlProblem,
        defects: np.ndarray,
        tolerance: float,
        preferred_axis: np.ndarray | None = None,
        *,
        refinement_budget: Callable[[int], None] | None = None,
    ) -> AdaptiveTensorMesh:
        """Rank knots by projected volume-weighted defect, per added node."""
        scores = [np.zeros(len(axis) - 1) for axis in self.axes]
        widths = [np.diff(axis) / (axis[-1] - axis[0]) for axis in self.axes]
        for rows, coordinates in self._cell_batches():
            indicator = defects[rows]
            mass = np.where(indicator > tolerance, indicator, 0.0)
            for k, width in zip(coordinates, widths, strict=True):
                mass *= width[k]
            for j, (axis_score, k) in enumerate(zip(scores, coordinates, strict=True)):
                weight = mass if preferred_axis is None else mass * (preferred_axis[rows] == j)
                np.add.at(axis_score, k, weight)

        current_shape = tuple(map(len, self.axes))
        candidates = []
        for j, (axis, axis_scores) in enumerate(zip(self.axes, scores, strict=True)):
            marginal_nodes = len(self.nodes) // current_shape[j]
            for k in np.flatnonzero(axis_scores):
                middle = axis[k] / 2 + axis[k + 1] / 2
                if axis[k] < middle < axis[k + 1]:
                    candidates.append((float(axis_scores[k]) / marginal_nodes, j, float(middle)))
        if not candidates:
            return self
        total = _rank_candidates(candidates)
        pending: list[list[float]] = [[] for _ in self.axes]
        shape = list(current_shape)
        covered = 0.0
        refusal = None
        for score, j, middle in candidates:
            shape[j] += 1
            try:
                check_transport_budget(problem, prod(shape))
                if refinement_budget is not None:
                    refinement_budget(prod(shape))
            except ResourceLimitError as exc:
                shape[j] -= 1
                refusal = exc
                continue
            pending[j].append(middle)
            covered += score
            if covered >= total * 0.6:
                break
        if not any(pending):
            if refusal is not None:
                raise refusal
            return self
        axes = tuple(
            _readonly(np.sort(np.concatenate((axis, added)))) if added else axis
            for axis, added in zip(self.axes, pending, strict=True)
        )
        nodes = _cartesian(axes)
        return AdaptiveTensorMesh(
            axes,
            _readonly(nodes),
            _readonly(_target(problem, nodes, self.terminal)),
            self.lower,
            self.upper,
            self.terminal,
        )
