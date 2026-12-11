"""Frozen mathematical expectations, independent of the product implementation."""

import json
from fractions import Fraction as Q
from math import prod
from pathlib import Path

import pytest

FIXTURE_PATH = (
    Path(__file__).resolve().parents[2] / "contracts/fixtures/optimal_control/oracles_v1.json"
)
F = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
T = F["absolute_tolerances"]


def _harmonic(cost):
    return cost / (1 + cost)


def _continuation(value, cost):
    if value == 1:
        return 1.0
    # Add the current step in ordinary cost coordinates, then transform back.
    return _harmonic(cost + value / (1 - value))


def test_integrator_exact_value_and_rollout_horizon():
    c = F["integrator_1d"]
    x = Q(str(c["x0"][0]))
    step = Q(str(c["dt"]))
    assert x % step == 0
    assert 2 / step + 1 == c["nodes"]
    assert c["feedback_action"] == [-1]
    assert float(x) == c["time_cost"]
    assert float(_harmonic(x)) == pytest.approx(
        c["harmonic_value"], abs=T["integrator_value"], rel=0
    )
    for run in c["rollouts"]:
        horizon = Q(str(run["horizon"]))
        assert float(min(x, horizon)) == run["time"]
        assert float(max(0, x - horizon)) == run["state"][0]
        assert run["stop"] == ("target_reached" if x <= horizon else "simulation_horizon")


def test_coupled_implicit_trapezoidal_step_and_nonconstant_quadrature():
    c = F["coupled_trapezoid_2d"]
    d, u = Q(1, 5), Q(1, 2)
    x1, x2 = (Q(k) for k in c["x"])
    # Exact triangular linear solve of (I - dA/2) x+ = (I + dA/2) x + dBu.
    x2_next = ((1 - d) * x2 + d * u) / (1 + d)
    x1_next = ((1 - d / 2) * x1 + d / 2 * (x2 + x2_next)) / (1 + d / 2)

    def rate(a, b):
        return 1 + a**2 + b**2 + u**2

    left = d * rate(x1, x2)
    right = d * rate(x1_next, x2_next)
    midpoint = d * rate((x1 + x1_next) / 2, (x2 + x2_next) / 2)
    quadrature = (left + right) / 2
    assert tuple(map(float, (x1_next, x2_next))) == pytest.approx(
        c["successor"], abs=T["single_step"], rel=0
    )
    assert float(quadrature) == pytest.approx(c["integrated_cost"], abs=T["single_step"], rel=0)
    assert all(abs(quadrature - other) > Q(1, 1000) for other in (left, right, midpoint))


def _interpolate(axis, values, point):
    if point <= axis[0]:
        return values[0]
    for i in range(1, len(axis)):
        if point <= axis[i]:
            weight = (point - axis[i - 1]) / (axis[i] - axis[i - 1])
            return (1 - weight) * values[i - 1] + weight * values[i]
    raise ValueError("point outside reference grid")


def _reference_sweep(axis, dt):
    # Symmetry makes all y columns identical, so bilinear interpolation reduces
    # to one linear interpolation and does not depend on y coordinate.
    values = [0.0] + [1.0] * (len(axis) - 1)
    for _ in range(10000):
        new = [0.0] + [_continuation(_interpolate(axis, values, x - dt), dt) for x in axis[1:]]
        if max(abs(a - b) for a, b in zip(values, new, strict=True)) < T["reference_fixed_point"]:
            return new
        values = new
    raise AssertionError("independent reference did not reach its fixed point")


def test_uniform_refinement_with_independent_fixed_off_node_probes():
    c = F["refinement_2d"]
    coarse_n = c["coarse_points_per_axis"][0]
    fine_n = c["reference_points_per_axis"][0]
    coarse = [i / (coarse_n - 1) for i in range(coarse_n)]
    fine = [i / (fine_n - 1) for i in range(fine_n)]
    coarse_v = _reference_sweep(coarse, c["dt"])
    fine_v = _reference_sweep(fine, c["dt"])
    assert fine_v == pytest.approx(list(map(_harmonic, fine)), abs=1e-10, rel=0)
    assert all(x not in fine and y not in fine for x, y in c["probes"])
    for x, _ in c["probes"]:
        exact = _harmonic(x)
        fine_error = abs(_interpolate(fine, fine_v, x) - exact)
        coarse_error = abs(_interpolate(coarse, coarse_v, x) - exact)
        assert fine_error < c["maximum_reference_probe_error"]
        assert fine_error < coarse_error


def test_boundary_and_invalid_fixture_expectations():
    c = F["boundary_1d"]
    admissible = [all(-1 <= x <= 1 for x in row) for row in c["mixed"]["steps"]]
    assert admissible == c["mixed"]["admissible"]
    assert all(row[0] < -1 for row in c["saturated_only"]["steps"])
    assert c["saturated_only"]["value"] == 1
    assert c["absorbing"]["action"] is None and c["absorbing"]["value"] == 0
    bad = {case["id"]: case for case in F["invalid_case_catalogue"]}
    assert bad["outside_initial_state"]["point"][0] > 1
    goal = Q(str(bad["target_not_on_grid"]["target_bounds"][0][0]))
    assert (goal + 1) % Q(1, 8) != 0
    assert bad["nonpositive_stage_cost"]["value"] <= 0
    low, high = bad["inverted_state_limits"]["state_bounds"][0]
    assert low > high


def test_memory_fixture_exercises_node_product_before_allocation():
    c = F["budget_5d"]
    n = len(c["state_bounds"])
    assert n == 5
    assert 2**n == c["max_multilinear_vertices"]
    assert prod(c["feasible_points_per_axis"]) * len(c["actions"]) == 9375
    assert 4 * prod(c["refusal_points_per_axis"]) > c["memory_goal_bytes"]
