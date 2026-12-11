"""Product transport checked against predeclared independent F9 references."""

import json
from pathlib import Path

import numpy as np
import pytest

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.diagnostics import (
    CancelledError,
    NumericalInconclusiveError,
    ResourceLimitError,
    ValidationError,
)
from control_lab.optimization.optimal_control import (
    CartesianMesh,
    build_transport,
    check_transport_budget,
    held_transition,
    implicit_trapezoidal_step,
)

F = json.loads(
    (
        Path(__file__).resolve().parents[3] / "contracts/fixtures/optimal_control/oracles_v1.json"
    ).read_text(encoding="utf-8")
)


def problem(
    *,
    dynamics=("u",),
    points=(17,),
    dt=0.125,
    state_bound=(-1, 1),
    cost=None,
    action_points=2,
    profile="mobile",
    target=None,
):
    n = len(dynamics)
    return OptimalControlProblem.from_dict(
        {
            "states": [
                {"name": f"x{i + 1}", "lower": state_bound[0], "upper": state_bound[1]}
                for i in range(n)
            ],
            "actions": [{"name": "u", "lower": -1, "upper": 1}],
            "dynamics": list(dynamics),
            "target": target or {"lower": [0] * n, "upper": [0] * n},
            "dt": dt,
            "cost": cost if cost is not None else "",
            "grid": {
                "kind": "uniform",
                "points": list(points),
                "action_points": [action_points],
                "profile": profile,
            },
        }
    )


def test_coupled_held_action_uses_both_trapezoids():
    case = F["coupled_trapezoid_2d"]
    p = problem(
        dynamics=case["f"],
        cost=case["stage_cost"],
        dt=case["dt"],
        points=(9, 9),
        state_bound=(-2, 2),
        action_points=5,
    )
    tolerance = F["absolute_tolerances"]["single_step"]
    step = held_transition(p, case["x"], case["u"])
    assert step is not None
    np.testing.assert_allclose(step[0], case["successor"], atol=tolerance, rtol=0)
    assert step[1] == pytest.approx(case["integrated_cost"], abs=tolerance, rel=0)
    table = build_transport(p)
    i, j = np.flatnonzero(np.all(table.mesh.nodes == case["x"], axis=1))[0], 3
    assert table.admissible[i, j]
    endpoint = table.weights[i, j] @ table.mesh.nodes[table.indices[i, j]]
    np.testing.assert_allclose(endpoint, case["successor"], atol=tolerance, rtol=0)
    assert table.costs[i, j] == pytest.approx(case["integrated_cost"], abs=tolerance, rel=0)


@pytest.mark.parametrize("d", range(1, 6))
def test_positive_simplex_stencils_reproduce_affine_functions(d):
    p = problem(dynamics=("0",) * d, points=(3,) * d)
    mesh = CartesianMesh.from_problem(p)
    rng = np.random.default_rng(173)
    interior = rng.uniform(-1, 1, size=(70, d))
    at_upper = np.ones((1, d))
    outside = np.full((1, d), np.nextafter(1.0, np.inf))
    queries = np.vstack([interior, at_upper, outside])
    indices, weights, valid = mesh.stencils(queries)
    assert indices.shape == weights.shape == (72, d + 1)
    np.testing.assert_array_equal(valid, [True] * 71 + [False])
    assert np.all(weights >= 0)
    np.testing.assert_allclose(weights[valid].sum(axis=1), 1, atol=1e-15, rtol=0)
    beta = np.arange(1, d + 1)
    v = 0.35 + mesh.nodes @ beta
    np.testing.assert_allclose(
        np.sum(weights[valid] * v[indices[valid]], axis=1),
        0.35 + queries[valid] @ beta,
        atol=1e-14,
        rtol=0,
    )
    assert not np.any(weights[~valid])


def test_boundary_exit_is_not_projected_and_nodal_target_is_absorbing():
    table = build_transport(problem())
    np.testing.assert_array_equal(table.mesh.nodes[:, 0], np.linspace(-1, 1, 17))
    np.testing.assert_array_equal(table.actions[:, 0], [-1, 1])
    bounds = F["boundary_1d"]
    np.testing.assert_array_equal(table.admissible[-1], bounds["mixed"]["admissible"])
    assert not table.admissible[0, 0] and not table.admissible[8].any()
    assert table.mesh.target_mask.sum() == 1 and table.mesh.target_mask[8]
    assert not table.admissible[0:1, 0].any() and table.costs[0, 0] == 0
    assert np.all(table.costs[table.admissible] == F["integrator_1d"]["dt"])
    assert held_transition(problem(), [1], [1]) is None
    assert held_transition(problem(), [0], [1]) is None
    np.testing.assert_array_equal(implicit_trapezoidal_step(problem(), [1], [1]), [1.125])
    for array in (
        table.mesh.nodes,
        table.actions,
        table.indices,
        table.weights,
        table.costs,
        table.admissible,
    ):
        assert not array.flags.writeable


def test_nonlinear_step_satisfies_implicit_equation_and_refuses_no_real_root():
    p = problem(dynamics=("-x1^2",), dt=0.2)
    actual = implicit_trapezoidal_step(p, [1], [0])
    exact = 1.8 / (1 + np.sqrt(1.36))
    assert actual[0] == pytest.approx(exact, abs=1e-12, rel=0)
    # x+=x+dt/2*(f(x)+f(x+)) with x=0 gives z=1+z²/2.
    p2 = problem(dynamics=("x1^2+1",), dt=1)
    with pytest.raises(NumericalInconclusiveError, match="trapezoidal") as exc:
        implicit_trapezoidal_step(p2, [0], [0])
    assert exc.value.parameters["state"] == [0.0]


def test_implicit_solver_does_not_use_explicit_fallback_for_stiff_dynamics():
    p = problem(dynamics=("-40*x1",), dt=0.25)
    result = implicit_trapezoidal_step(p, [0.25], [0])
    # Exact A-stable trapezoid ratio; a Picard-only iteration is divergent.
    np.testing.assert_allclose(result, [-1 / 6], atol=1e-12, rtol=0)


def test_trapezoid_cost_must_be_positive_even_on_target_arrival():
    p = problem(cost="2-3*exp(-4000*x1^2)")
    # At x=1/8 ell is nearly 2; at the target ell=-1. The mean is positive.
    step = held_transition(p, [0.125], [-1])
    assert step is not None
    assert step[1] == pytest.approx(0.0625)
    # From x=1/8, ell is nearly 1 except near the target. The negative
    # target rate must not be erased or floored during integration.
    p = problem(cost="1-4*exp(-4000*x1^2)", dt=0.125)
    with pytest.raises(ValidationError, match="trapezoidal integrado"):
        held_transition(p, [0.125], [-1])


def test_five_dimensional_budget_and_chunked_cancellation():
    g = F["budget_5d"]
    p = problem(dynamics=g["f"], points=g["feasible_points_per_axis"], dt=g["dt"], action_points=3)
    b = check_transport_budget(p, 3125)
    assert b["pairs"] == 9375 and b["stencil_width"] == 6
    assert b == p.grid_budget()
    with pytest.raises(ResourceLimitError):
        check_transport_budget(p, 101**5)
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= 2

    with pytest.raises(CancelledError):
        build_transport(p, cancel_check=stop)
    t = build_transport(p)
    assert t.indices.shape == t.weights.shape == (3125, 3, 6)
    assert t.admissible.sum() > 6000
    assert t.indices.nbytes + t.weights.nbytes + t.costs.nbytes < b["estimated_bytes"]


def test_budget_rejection_precedes_axis_allocation(monkeypatch):
    from dataclasses import replace

    p = replace(problem(dynamics=("0",) * 5, points=(3,) * 5), points=(101,) * 5)

    def no_axes(self):
        pytest.fail("axes allocated before budget rejection")

    monkeypatch.setattr(OptimalControlProblem, "state_axes", no_axes)
    with pytest.raises(ResourceLimitError):
        build_transport(p)


def test_node_not_seen_in_preflight_still_checks_positive_cost():
    p = problem(cost="(x1-0.125)^2")
    with pytest.raises(ValidationError, match="positivo fora do alvo") as exc:
        build_transport(p)
    assert exc.value.parameters["state"] == [0.125]


def test_representable_tiny_step_is_not_collapsed_by_an_absolute_tolerance():
    p = problem(dynamics=("1",), dt=1e-16)
    np.testing.assert_array_equal(implicit_trapezoidal_step(p, [0], [0]), [1e-16])


def test_representable_single_ulp_move_at_nonzero_state():
    x = 0.5
    y = float(np.nextafter(x, np.inf))
    p = problem(dynamics=("1",), dt=y - x)
    np.testing.assert_array_equal(implicit_trapezoidal_step(p, [x], [0]), [y])
