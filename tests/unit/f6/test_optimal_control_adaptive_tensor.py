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


def test_tensor_rank_roundoff_ties_are_anchored_and_do_not_change_scores():
    rank = adaptive_tensor._rank_candidates
    eps = np.finfo(float).eps
    # Anchor and intermediate are tied; the bottom score cannot chain into
    # the top group through the intermediate even though it is pairwise close.
    top = (1.0, 2, 0.5)
    middle = (1.0 - 100 * eps, 1, 0.5)
    bottom = (1.0 - 200 * eps, 0, -0.5)
    items = [bottom, middle, top]
    assert rank(items) == sum(x[0] for x in (top, middle, bottom))
    assert items == [middle, top, bottom]
    # Same axis, reversed exact ordering at the observed ~15 ULP scale.
    left = (1.7721318132634322e-6, 2, -0.5)
    right = (1.7721318132634353e-6, 2, 0.5)
    items = [right, left]
    rank(items)
    assert items == [left, right]
    # Genuine differences take precedence over axis/knot.
    higher = (1.0, 2, 0.5)
    lower = (1.0 - 512 * eps, 0, -0.5)
    items = [lower, higher]
    rank(items)
    assert items == [higher, lower]


def test_mobile_budget_symmetry_retains_same_geometry_and_policy_across_engines():
    from control_lab.core.optimal_control import OptimalControlProblem
    from control_lab.optimization.optimal_control.rust_bridge import (
        advance_transport_native,
        solve_howard_native,
    )
    from tests.performance.rust_cov_python_baseline import uniform_case

    raw = uniform_case(3)
    raw["grid"].update(kind="adaptive", points=[11] * 3, action_points=[7, 7], profile="mobile")
    raw["options"] = {"max_refinements": None, "adaptive_tolerance": 1e-8}
    p = OptimalControlProblem.from_dict(raw)
    outputs = []
    for engine in ("python", "rust_wasm"):
        opts = (
            dict(advance_kernel=advance_transport_native, howard_kernel=solve_howard_native)
            if engine == "rust_wasm"
            else {}
        )
        result = solve_adaptive(p, engine=engine, **opts)
        assert result.status == "resource_limit" and result.solution.converged
        assert [row.nodes for row in result.history] == [1331, 2535, 4080]
        assert tuple(map(len, result.transport.mesh.axes)) == (17, 15, 16)
        assert np.any(np.isclose(result.transport.mesh.axes[2], -0.5, rtol=0, atol=1e-15))
        explicit = solve_adaptive(replace(p, max_refinements=2), engine=engine, **opts)
        assert explicit.status == "refinement_limit" and explicit.solution.converged
        # Arrays and knot ordering are exact within the same engine.
        for aa, bb in zip(result.transport.mesh.axes, explicit.transport.mesh.axes, strict=True):
            np.testing.assert_array_equal(aa, bb)
        np.testing.assert_array_equal(result.transport.mesh.nodes, explicit.transport.mesh.nodes)
        np.testing.assert_array_equal(result.solution.values, explicit.solution.values)
        np.testing.assert_array_equal(result.solution.policy, explicit.solution.policy)
        outputs.append(result)
    py, rust = outputs
    np.testing.assert_array_equal(py.transport.mesh.nodes, rust.transport.mesh.nodes)
    np.testing.assert_array_equal(py.solution.policy, rust.solution.policy)
    np.testing.assert_allclose(py.solution.values, rust.solution.values, atol=1e-8, rtol=0)
    probes = np.array([[0.71, 0.63, 0.52], [-0.71, -0.63, -0.52]])
    np.testing.assert_allclose(
        py.transport.mesh.interpolate(probes, py.solution.values),
        rust.transport.mesh.interpolate(probes, rust.solution.values),
        atol=1e-8,
        rtol=0,
    )
