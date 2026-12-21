"""Conformity, strict boundaries, reproducible defects and adaptive stop reasons."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control import build_transport
from control_lab.optimization.optimal_control import adaptive as implementation
from control_lab.optimization.optimal_control.adaptive import (
    AdaptiveMesh,
    sampled_bellman_defects,
    solve_adaptive,
)
from tests.oracles.test_optimal_control_oracles import _interpolate, _reference_sweep
from tests.unit.f6.test_optimal_control_transport import F, problem


def fixture_problem():
    c = F["refinement_2d"]
    return replace(
        problem(
            dynamics=c["f"],
            points=c["coarse_points_per_axis"],
            dt=c["dt"],
            state_bound=(0, 1),
            target={"lower": [0, 0], "upper": [0, 1]},
        ),
        grid_kind="adaptive",
        # F1 uses one action with equal control bounds in the frozen example.
        actions=(replace(problem().actions[0], lower=0.0, upper=0.0),),
        action_points=(1,),
    )


def test_frozen_probes_improve_locally_over_coarse_and_compare_fine_reference():
    c = F["refinement_2d"]
    p = fixture_problem()
    before = solve_adaptive(replace(p, max_refinements=0))
    stages = []
    after = solve_adaptive(replace(p, max_refinements=3), progress=stages.append)
    xy = np.array(c["probes"])
    coarse = before.transport.mesh.interpolate(xy, before.solution.values)
    adapted = after.transport.mesh.interpolate(xy, after.solution.values)
    axis = np.linspace(0.0, 1.0, c["reference_points_per_axis"][0]).tolist()
    fine_vals = _reference_sweep(axis, c["dt"])
    fine = np.array([_interpolate(axis, fine_vals, x) for x in xy[:, 0]])
    exact = xy[:, 0] / (1 + xy[:, 0])
    assert np.max(abs(fine - exact)) < c["maximum_reference_probe_error"]
    assert np.abs(adapted - exact).mean() < 0.5 * np.abs(coarse - exact).mean()
    assert np.abs(adapted - fine).mean() < 0.5 * np.abs(coarse - fine).mean()
    assert len(after.history) == 4 and tuple(stages) == after.history
    assert len(after.transport.mesh.nodes) < len(axis) ** 2
    assert after.status == "refinement_limit" and after.solution.converged
    assert stages[-1].sampled_defect >= 0.8  # raw strip defect isn't filtered away
    assert all(0 <= s.mean_value <= 1 and s.elapsed_seconds >= 0 for s in stages)
    assert stages[-1].nodes > stages[0].nodes
    assert np.all(after.solution.values[after.transport.mesh.target_mask] == 0)


def test_refine_one_cell_is_conforming_local_and_prolongs_affine_data():
    p = fixture_problem()
    mesh = AdaptiveMesh.from_problem(p)
    refined = mesh.refine(p, np.array([0]))
    old = set(map(tuple, mesh.nodes.tolist()))
    new = set(map(tuple, refined.nodes.tolist()))
    assert old < new and len(new - old) == 3
    tri = mesh.nodes[mesh.triangles[0]]
    assert new - old == {tuple((tri[i] + tri[(i + 1) % 3]) / 2) for i in range(3)}
    existing_cells = {tuple(sorted(x)) for x in mesh.triangles}
    recovered = [
        tuple(
            sorted(np.where(np.all(mesh.nodes == v, axis=1))[0][0] for v in refined.nodes[indices])
        )
        for indices in refined.triangles
        if all(tuple(v) in old for v in refined.nodes[indices])
    ]
    assert existing_cells.intersection(recovered)  # untouched coarse-cell region
    assert np.array_equal(refined.triangles, mesh.refine(p, np.array([0])).triangles)

    cells = refined.nodes[refined.triangles]
    a, b = cells[:, 1] - cells[:, 0], cells[:, 2] - cells[:, 0]
    area = abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / 2
    assert np.all(area > 0) and area.sum() == pytest.approx(1)
    edges = np.concatenate([refined.triangles[:, [i, (i + 1) % 3]] for i in range(3)])
    edges.sort(axis=1)
    distinct, incidence = np.unique(edges, axis=0, return_counts=True)
    boundary = refined.nodes[distinct[incidence == 1]]
    lies_on_bbox = ((boundary[:, 0] == boundary[:, 1]) & np.isin(boundary[:, 0], [0, 1])).any(
        axis=1
    )
    assert np.all(lies_on_bbox) and np.max(incidence) == 2

    def affine(x):
        return 0.1 + x[:, 0] / 5 + x[:, 1] / 3

    np.testing.assert_allclose(
        mesh.interpolate(refined.nodes, affine(mesh.nodes)),
        affine(refined.nodes),
        atol=2e-15,
        rtol=0,
    )
    rng = np.random.default_rng(83)
    xy = np.vstack((rng.uniform(0, 1, (200, 2)), [[0, 0], [1, 1], [np.nextafter(1.0, 2.0), 0.5]]))
    ids, weights, valid = refined.stencils(xy)
    assert np.all(valid[:-1]) and not valid[-1] and np.all(weights >= 0)
    np.testing.assert_allclose(
        np.sum(refined.nodes[ids[:-1]] * weights[:-1, :, None], axis=1), xy[:-1], atol=2e-15, rtol=0
    )
    np.testing.assert_allclose(weights[:-1].sum(axis=1), 1.0)


def test_sampled_defect_matches_independent_optimal_scores_and_strict_strip():
    # Artificial affine field sampled before solving any policy: compare the
    # actual minimum of both controls to independently calculated ordinary costs.
    p = replace(
        fixture_problem(),
        dynamics=problem(dynamics=("u", "0"), points=(3, 3)).dynamics,
        actions=problem().actions,
        action_points=(2,),
        points=(5, 3),
    )
    mesh = AdaptiveMesh.from_problem(p)
    table = build_transport(p, mesh)
    field = mesh.nodes[:, 0] / 2
    defects = sampled_bellman_defects(p, table, field)
    independent = []
    strict_left = []
    for tri in mesh.nodes[mesh.triangles]:
        local = []
        for p0, p1, p2 in [
            (1 / 3.0, 1 / 3.0, 1 / 3.0),
            (0.6, 0.2, 0.2),
            (0.2, 0.6, 0.2),
            (0.2, 0.2, 0.6),
        ]:
            x = (p0 * tri[0] + p1 * tri[1] + p2 * tri[2])[0]
            if x < p.dt:
                strict_left.append(x)
            scores = []
            for delta in (-p.dt, p.dt):
                y = x + delta
                if 0 <= y <= 1:
                    z = y / 2
                    v = z / (1 - z) + p.dt
                    scores.append(v / (1 + v))
            local.append(abs(x / 2 - min(scores, default=1)))
        independent.append(max(local))
    assert strict_left
    np.testing.assert_allclose(defects, independent, atol=3e-15, rtol=0)

    fixed = fixture_problem()
    base = AdaptiveMesh.from_problem(fixed)
    level = solve_adaptive(replace(fixed, max_refinements=0))
    defect = sampled_bellman_defects(fixed, level.transport, level.solution.values)
    assert np.any(defect[base.nodes[base.triangles, 0].min(axis=1) == 0] > 0.9)


def test_distinct_limits_and_cancellation(monkeypatch):
    p = fixture_problem()
    triv = replace(
        p,
        dynamics=problem(dynamics=("0", "0"), points=(3, 3)).dynamics,
        target_lower=(0.0, 0.0),
        target_upper=(1.0, 1.0),
    )
    assert solve_adaptive(triv).status == "indicator_tolerance"
    limited = solve_adaptive(replace(p, max_value_iterations=1))
    assert limited.status == "policy_partial" and limited.history[-1].sampled_defect is None
    with pytest.raises(ValidationError):
        AdaptiveMesh.from_problem(problem())
    submitted = []
    with pytest.raises(CancelledError):
        solve_adaptive(p, progress=submitted.append, cancel_check=lambda: bool(submitted))
    assert len(submitted) == 1

    check = implementation.check_transport_budget
    calls = []

    def resource_limit(problem, n):
        calls.append(n)
        if n > 9:
            raise ResourceLimitError("teste")
        return check(problem, n)

    monkeypatch.setattr(implementation, "check_transport_budget", resource_limit)
    original = implementation.Delaunay
    allocations = []

    def track(pts):
        allocations.append(len(pts))
        return original(pts)

    monkeypatch.setattr(implementation, "Delaunay", track)
    limited = solve_adaptive(p)
    assert limited.status == "resource_limit" and len(limited.history) == 1
    assert calls[-1] > 9 and allocations == [9]


def test_actual_mobile_pair_budget_rejects_before_new_geometry(monkeypatch):
    p = replace(
        fixture_problem(),
        points=(101, 40),
        actions=problem().actions,
        action_points=(49,),
    )
    mesh = AdaptiveMesh.from_problem(p)
    assert len(mesh.nodes) * 49 == 197960

    def allocation_forbidden(points):
        pytest.fail("Delaunay allocated geometry past the actual mobile pair budget")

    monkeypatch.setattr(implementation, "Delaunay", allocation_forbidden)
    with pytest.raises(ResourceLimitError):
        mesh.refine(p, np.arange(15))


def test_late_partial_retains_last_stationary_policy_for_contour():
    from dataclasses import replace

    from control_lab.core.optimal_control import OptimalControlProblem
    from control_lab.optimization.optimal_control.rollout import rollout_policy

    p = OptimalControlProblem.from_dict(
        {
            "states": [
                {"name": "x", "lower": -1, "upper": 1},
                {"name": "v", "lower": -1, "upper": 1},
            ],
            "actions": [{"name": "u", "lower": -1, "upper": 1}],
            "dynamics": ["u", "0"],
            "target": {"lower": [0, -0.25], "upper": [0, 0.25]},
            "dt": 0.125,
            "grid": {"kind": "adaptive", "points": [17, 9], "action_points": [3]},
            "options": {"max_refinements": None, "adaptive_tolerance": 0.02},
        }
    )
    capped = solve_adaptive(replace(p, max_refinements=4))
    uncapped = solve_adaptive(p)
    assert uncapped.status == "policy_partial" and uncapped.solution.converged
    assert uncapped.history[-1].level == 5
    assert uncapped.history[-1].policy_stop_reason == "value_iteration_limit"
    assert uncapped.history[-1].sampled_defect is None
    assert uncapped.history[-1].nodes > len(uncapped.transport.mesh.nodes)
    assert uncapped.history[-2].nodes == len(uncapped.transport.mesh.nodes)
    np.testing.assert_array_equal(uncapped.transport.mesh.nodes, capped.transport.mesh.nodes)
    np.testing.assert_array_equal(uncapped.solution.values, capped.solution.values)
    np.testing.assert_array_equal(uncapped.solution.policy, capped.solution.policy)
    r = rollout_policy(p, uncapped.transport, uncapped.solution, [0.5, 0.0], 4.0)
    assert r.stop_reason == "target_reached" and r.times[-1] == 0.5
    np.testing.assert_array_equal(r.states[-1], [0.0, 0.0])

    initial_partial = solve_adaptive(replace(p, max_value_iterations=1))
    assert initial_partial.status == "policy_partial"
    assert not initial_partial.solution.converged
    assert len(initial_partial.history) == 1
    assert initial_partial.history[0].policy_stop_reason == "value_iteration_limit"
