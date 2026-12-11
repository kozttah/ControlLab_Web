"""Policy iteration checked on an analytic chain and an independent table."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control import (
    Transport,
    build_transport,
    evaluate_policy,
    harmonic_update,
    solve_policy,
)
from control_lab.optimization.optimal_control import policy as implementation
from tests.unit.f6.test_optimal_control_transport import F, problem


def test_stationary_integrator_oracle_from_all_saturated_seed():
    case = F["integrator_1d"]
    p = problem(dt=case["dt"], points=(case["nodes"],))
    table = build_transport(p)
    seed = np.ones(len(table.mesh.nodes))
    seen = []
    result = solve_policy(p, table, initial_values=seed, progress=seen.append)
    x = table.mesh.nodes[:, 0]
    i = int(np.where(x == case["x0"][0])[0][0])
    tol = F["absolute_tolerances"]["integrator_value"]
    expected = abs(x) / (1 + abs(x))
    np.testing.assert_allclose(result.values, expected, atol=tol, rtol=0)
    np.testing.assert_allclose(result.values[i], case["harmonic_value"], atol=tol, rtol=0)
    np.testing.assert_equal(table.actions[result.policy[i]], case["feedback_action"])
    assert result.policy[x == 0].item() == -1
    assert result.converged and result.policy_stable and result.cycle_period is None
    assert result.history[-1].fixed_residual <= p.tolerance
    assert result.history[-1].bellman_residual <= p.tolerance
    assert result.history[-1].mean_value == pytest.approx(expected.mean())
    assert result.history[-1].saturated_fraction == 0
    assert result.history[-1].elapsed_seconds >= 0 and tuple(seen) == result.history
    assert not result.values.flags.writeable and not result.policy.flags.writeable
    assert np.all(seed == 1)


def make_table():
    """Goal at slot 0; witness takes expensive path at slot 1; slot 3 is trapped."""
    p = problem(points=(7,), state_bound=(0, 6), action_points=2)
    base = build_transport(p)
    succ = np.array([[0, 0], [0, 2], [0, 0], [3, 3], [0, 0], [6, 5], [0, 0]])
    costs = np.array([[0, 0], [4, 1], [1, 1], [1, 1], [0, 0], [1, 1], [1, 1]])
    admissible = np.ones_like(succ, dtype=bool)
    admissible[[0, 4]] = False
    weights = np.zeros((7, 2, 2))
    weights[..., 0] = admissible
    return p, Transport(
        base.mesh, base.actions, np.stack((succ, succ), axis=-1), weights, costs, admissible
    )


def test_residuals_saturation_and_incumbent_ties():
    p, table = make_table()
    fav = np.array([-1, 1, 1, 1, -1, 0, 1])
    fixed = evaluate_policy(p, table, fav, initial_values=np.full(7, 0.999999999))
    np.testing.assert_allclose(fixed.values, [0, 2 / 3, 1 / 2, 1, 1, 2 / 3, 1 / 2])
    assert fixed.converged
    tied, _ = implementation._greedy(table, fixed.values, fav, None)
    np.testing.assert_array_equal(tied, fav)

    result = solve_policy(p, table)
    np.testing.assert_allclose(result.values, fixed.values)
    assert result.status == "converged"
    assert result.history[0].fixed_residual == 0
    assert result.history[0].bellman_residual == pytest.approx(4 / 5 - 2 / 3)
    assert result.history[0].changed_actions == 1
    assert result.history[-1].saturated_fraction == pytest.approx(2 / 7)
    np.testing.assert_equal(result.policy, [-1, 1, 0, 0, -1, 0, 0])


def test_limits_are_distinct_and_neither_claims_convergence():
    p, table = make_table()
    value_limited = solve_policy(replace(p, max_value_iterations=1), table)
    assert value_limited.status == "value_iteration_limit"
    assert not value_limited.converged and value_limited.history[-1].fixed_residual > p.tolerance
    outer_limited = solve_policy(replace(p, max_policy_iterations=1), table)
    assert outer_limited.status == "policy_iteration_limit"
    assert not outer_limited.converged
    assert outer_limited.history[-1].fixed_residual == 0
    assert outer_limited.history[-1].bellman_residual > p.tolerance
    assert outer_limited.policy[1] == 0 and outer_limited.values[1] == 4 / 5


def test_repeat_policy_is_a_cycle_not_a_limit_or_acceptance(monkeypatch):
    p, table = make_table()

    def alternate(table, values, incumbent, check):
        other = incumbent.copy()
        other[1] = 1 - other[1]
        return other, 0.04

    monkeypatch.setattr(implementation, "_greedy", alternate)
    result = solve_policy(p, table)
    assert result.status == "policy_cycle" and result.cycle_period == 2
    assert len(result.history) == 2 and not result.converged and not result.policy_stable


def test_validation_and_cooperative_cancellation():
    p, table = make_table()
    with pytest.raises(ValidationError):
        evaluate_policy(p, table, np.zeros(7, dtype=np.int32))
    with pytest.raises(ValidationError):
        solve_policy(p, table, initial_values=np.array([0, 0, 1, 0, np.nan, 0, 0]))
    observed = []
    with pytest.raises(CancelledError):
        solve_policy(p, table, progress=observed.append, cancel_check=lambda: bool(observed))
    assert len(observed) == 1
    with pytest.raises(CancelledError):
        evaluate_policy(p, table, np.zeros(7, dtype=np.int32), cancel_check=lambda: True)


def test_harmonic_update_handles_tiny_cost_and_saturation():
    g = 2.0**-55
    assert harmonic_update(0.0, g) == g
    assert harmonic_update(1.0, 1e100) == 1.0
    z, delta = 0.125, 3.0
    ordinary_cost = z / (1 - z) + delta
    assert harmonic_update(z, delta) == pytest.approx(ordinary_cost / (1 + ordinary_cost))


def test_small_residual_on_nearly_closed_support_is_not_enough():
    p = replace(problem(points=(2,), state_bound=(0, 1), action_points=2), max_value_iterations=4)
    base = build_transport(p)
    chance, cost = 1e-12, 1e-10
    table = Transport(
        base.mesh,
        base.actions,
        np.broadcast_to([1, 0], (2, 2, 2)).copy(),
        np.broadcast_to([1 - chance, chance], (2, 2, 2)).copy(),
        np.full((2, 2), cost),
        np.array([[False, False], [True, True]]),
    )
    a, b = cost * (1 - chance), chance * (1 + cost)
    reference = 1 - 2 * chance / (b + np.sqrt(b * b + 4 * a * chance))
    assert reference == pytest.approx(0.904875078, abs=1e-8)
    out = solve_policy(p, table)
    assert out.history[-1].fixed_residual < p.tolerance
    assert out.history[-1].bellman_residual < p.tolerance
    assert out.history[-1].value_span > 0.99
    assert out.status == "value_iteration_limit" and not out.converged
