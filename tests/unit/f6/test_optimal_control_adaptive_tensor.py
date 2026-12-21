"""Regression tests for the bounded, nonuniform 1D/3D adaptive tensor grid."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.diagnostics import CancelledError, ResourceLimitError
from control_lab.optimization.optimal_control.adaptive import solve_adaptive
from control_lab.optimization.optimal_control import adaptive_tensor
from control_lab.optimization.optimal_control.adaptive_tensor import AdaptiveTensorMesh
from tests.unit.f6.test_optimal_control_transport import problem


def adaptive_problem(dimension):
    return replace(
        problem(
            dynamics=("u",) + ("0",) * (dimension - 1),
            points=(5,) + (3,) * (dimension - 1),
            state_bound=(0, 1),
            target={"lower": [0] * dimension, "upper": [0.125] + [1] * (dimension - 1)},
        ),
        grid_kind="adaptive",
        adaptive_tolerance=1e-6,
        max_refinements=2,
    )


@pytest.mark.parametrize("dimension", [1, 3])
def test_refined_knots_keep_bounds_support_and_positive_stencils(dimension):
    p = adaptive_problem(dimension)
    base = AdaptiveTensorMesh.from_problem(p)
    indicator = np.zeros(base.cell_count)
    indicator[0] = 0.5
    mesh = base.refine(p, indicator, p.adaptive_tolerance)
    assert set(map(tuple, base.nodes)) < set(map(tuple, mesh.nodes))
    assert len(base.nodes) < len(mesh.nodes) < len(base.nodes) * 2
    rng = np.random.default_rng(195)
    query = np.vstack((rng.random((60, dimension)), base.lower, base.upper))
    indices, weights, valid = mesh.stencils(query)
    assert valid.all() and np.all(weights >= 0)
    assert weights.shape[1] == dimension + 1
    np.testing.assert_allclose(weights.sum(axis=1), 1)
    np.testing.assert_allclose(
        np.sum(mesh.nodes[indices] * weights[:, :, None], axis=1), query, atol=2e-15
    )
    np.testing.assert_array_equal(mesh.upper, base.upper)
    np.testing.assert_array_equal(mesh.lower, base.lower)


@pytest.mark.parametrize("dimension", [1, 3])
def test_adaptive_solve_refines_and_matches_minimum_time_at_grid_aligned_node(dimension):
    p = adaptive_problem(dimension)
    result = solve_adaptive(p)
    assert result.solution.converged and result.status == "refinement_limit"
    assert len(result.history) == p.max_refinements + 1
    assert result.history[-1].nodes > result.history[0].nodes
    assert all(stage.cells > 0 and stage.sampled_defect > 0 for stage in result.history)
    mesh = result.transport.mesh
    # The added x=0.125 knot aligns the successor from x=0.25 with
    # the target boundary, so there is exactly one step of cost 0.125.
    exact = np.array([[0.25] + [0.5] * (dimension - 1)])
    assert mesh.interpolate(exact, result.solution.values)[0] == pytest.approx(1 / 9, abs=1e-7)
    assert all(len(axis) == 3 for axis in mesh.axes[1:])
    assert np.all(result.solution.values[mesh.target_mask] == 0)


def test_stop_on_next_mesh_budget_without_allocating_it(monkeypatch):
    p = adaptive_problem(3)
    cap = np.prod(p.points)
    original = adaptive_tensor._cartesian

    def refuse(problem, nodes):
        assert nodes > cap  # Cap checked before creating new nodes.
        raise ResourceLimitError("cap")

    monkeypatch.setattr(adaptive_tensor, "check_transport_budget", refuse)
    monkeypatch.setattr(adaptive_tensor, "_cartesian", lambda axes: pytest.fail("allocated"))
    result = solve_adaptive(p)
    assert result.status == "resource_limit" and len(result.history) == 1
    assert len(result.transport.mesh.nodes) == cap
    monkeypatch.setattr(adaptive_tensor, "_cartesian", original)


def test_cancel_after_coarse_stage():
    stages = []
    with pytest.raises(CancelledError):
        solve_adaptive(
            adaptive_problem(3), progress=stages.append, cancel_check=lambda: bool(stages)
        )
    assert len(stages) == 1


def test_unbounded_ninth_refinement_returns_before_estimated_peak(monkeypatch):
    from control_lab.optimization.optimal_control import adaptive

    base = adaptive_problem(1)
    explicit = solve_adaptive(replace(base, max_refinements=9))
    assert explicit.status == "refinement_limit"
    assert explicit.history[-1].level == 9
    # Fixture-specific numerical-storage ceiling: admits all observed growth
    # through level 9, refuses the next knot before allocating Cartesian nodes.
    profile = base.profile
    current = adaptive.GRID_LIMITS[profile]
    monkeypatch.setitem(adaptive.GRID_LIMITS, profile, (*current[:3], 2_155_000))
    allocated = []
    cartesian = adaptive_tensor._cartesian

    def traced(axes):
        allocated.append(int(np.prod([len(axis) for axis in axes])))
        return cartesian(axes)

    monkeypatch.setattr(adaptive_tensor, "_cartesian", traced)
    progress = []
    out = solve_adaptive(replace(base, max_refinements=None), progress=progress.append)
    assert out.status == "resource_limit"
    assert out.resource_reason == "adaptive_peak_memory"
    assert out.resource_usage["estimated_peak_bytes"] > out.resource_usage["memory_budget_bytes"]
    assert out.resource_usage["retained_bytes"] > 0
    assert out.history[-1].sampled_defect > base.adaptive_tolerance
    assert out.history[-1].level == 9
    assert [step.level for step in progress] == list(range(10))
    assert all(a.nodes < b.nodes for a, b in zip(progress[:-1], progress[1:], strict=True))
    assert allocated == [step.nodes for step in progress[1:]]
    np.testing.assert_array_equal(out.transport.mesh.nodes, explicit.transport.mesh.nodes)
    np.testing.assert_array_equal(out.solution.values, explicit.solution.values)
    np.testing.assert_array_equal(out.solution.policy, explicit.solution.policy)


def test_unbounded_can_make_ninth_refinement_with_real_profile_budget():
    base = replace(adaptive_problem(1), max_refinements=None)
    progress = []
    with pytest.raises(CancelledError):
        solve_adaptive(base, progress=progress.append, cancel_check=lambda: len(progress) >= 10)
    assert [stage.level for stage in progress] == list(range(10))
    assert progress[-1].nodes > progress[-2].nodes
