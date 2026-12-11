"""Independent analytic rollouts around a frozen harmonic test problem."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.diagnostics import NumericalInconclusiveError, ValidationError
from control_lab.optimization.optimal_control import build_transport, solve_policy
from control_lab.optimization.optimal_control import rollout as implementation
from control_lab.optimization.optimal_control.rollout import rollout_policy
from tests.unit.f6.test_optimal_control_transport import F, problem


@pytest.fixture
def integrator():
    p = problem()
    tr = build_transport(p)
    return p, tr, solve_policy(p, tr)


def test_same_stationary_solution_supports_short_and_long_observations(integrator, monkeypatch):
    # Once synthesized, observing the policy must never run HJB again.
    def unexpected(*args, **kwargs):
        pytest.fail("observation must not recompute the HJB")

    monkeypatch.setattr("control_lab.optimization.optimal_control.policy.solve_policy", unexpected)
    p, tr, sol = integrator
    oracle = F["integrator_1d"]
    for case in oracle["rollouts"]:
        r = rollout_policy(p, tr, sol, oracle["x0"], case["horizon"])
        assert r.stop_reason == case["stop"]
        assert r.times[-1] == case["time"]
        np.testing.assert_array_equal(r.states[-1], case["state"])
        assert r.accumulated_cost == pytest.approx(case["time"])
        assert r.initial_value == pytest.approx(oracle["harmonic_value"], abs=1e-8)
        assert len(r.times) == len(r.states) == len(r.actions) + 1
        assert np.all(r.actions == oracle["feedback_action"])
        np.testing.assert_array_equal(tr.actions[r.action_indices], r.actions)
        assert r.step == p.dt / 4 and r.hold_period == p.dt and r.method == "rk4"
        assert np.all(np.diff(r.times) > 0)
        assert all(not a.flags.writeable for a in (r.times, r.states, r.actions, r.action_indices))


def test_actions_recomputed_only_per_synthesis_period_and_final_interval_clipped(
    integrator, monkeypatch
):
    p, tr, sol = integrator
    events = []
    choose = implementation._choose

    def tracked(*args, **kwargs):
        events.append(float(args[3][0]))
        return choose(*args, **kwargs)

    monkeypatch.setattr(implementation, "_choose", tracked)
    r = rollout_policy(p, tr, sol, [0.5], 0.28125, step=0.0625)
    assert events == [0.5, 0.375, 0.25]
    np.testing.assert_array_equal(r.times, [0, 0.0625, 0.125, 0.1875, 0.25, 0.28125])
    assert r.stop_reason == "simulation_horizon"
    assert r.states[-1, 0] == 0.21875


def test_target_start_invalid_and_external_initial_state(integrator):
    p, tr, sol = integrator
    r = rollout_policy(p, tr, sol, [0], 10)
    assert r.stop_reason == "target_reached" and r.initial_value == 0
    assert r.times.tolist() == [0] and r.actions.shape == (0, 1)
    r = rollout_policy(p, tr, sol, [1.01], 10)
    assert r.stop_reason == "initial_state_outside_domain" and r.initial_value is None
    with pytest.raises(ValidationError):
        rollout_policy(p, tr, sol, [np.nan], 1)
    with pytest.raises(ValidationError):
        rollout_policy(p, tr, sol, [True], 1)
    with pytest.raises(ValidationError):
        rollout_policy(p, tr, sol, [0], np.inf)
    with pytest.raises(ValidationError):
        rollout_policy(p, tr, sol, [0], 1, step=0)


def test_distinct_saturation_no_action_and_sampled_point_goal():
    p = problem(dynamics=("-1",))
    tr = build_transport(p)
    sol = solve_policy(p, tr)
    r = rollout_policy(p, tr, sol, [-1], 0.125)
    assert r.stop_reason == "saturated" and r.initial_value == 1
    vals = sol.values.copy()
    vals[0] = 0.5
    r = rollout_policy(p, tr, replace(sol, values=vals), [-1], 1)
    assert r.stop_reason == "no_admissible_action" and not len(r.actions)

    # Trapezoidal transitions/sampled RK4 do not replace a between-samples
    # crossing with a fabricated target state (crosses zero at t=0.02).
    r = rollout_policy(p, tr, sol, [0.02], p.dt, step=p.dt)
    assert r.stop_reason == "simulation_horizon"
    assert r.states[-1, 0] < 0
    assert "sampled_target_detection" in r.warnings


def test_conservative_domain_exit_does_not_evaluate_dynamics_outside(monkeypatch):
    # Implicit trapezoid can keep this stiff linear state inside although
    # the deliberately coarse independent explicit RK4 stage leaves the box.
    p = problem(dynamics=("-20*x1",), dt=0.25)
    tr = build_transport(p)
    sol = solve_policy(p, tr)
    dyn = type(p).dynamics_at
    in_rk = False
    rk = implementation._rk4

    def tracked_rk(*args, **kwargs):
        nonlocal in_rk
        in_rk = True
        try:
            return rk(*args, **kwargs)
        finally:
            in_rk = False

    def checked(problem, x, u):
        if in_rk:
            assert -1 <= x[0] <= 1
        return dyn(problem, x, u)

    monkeypatch.setattr(type(p), "dynamics_at", checked)
    monkeypatch.setattr(implementation, "_rk4", tracked_rk)
    r = rollout_policy(p, tr, sol, [0.8], 0.5, step=0.25)
    assert r.stop_reason == "domain_exit"
    assert r.times.tolist() == [0]
    assert r.accumulated_cost == 0 and not len(r.actions)


def test_numerical_cost_and_bounded_cancellation(integrator, monkeypatch):
    p, tr, sol = integrator

    def bad(*args, **kwargs):
        raise NumericalInconclusiveError("test failure")

    monkeypatch.setattr(implementation, "_rk4", bad)
    r = rollout_policy(p, tr, sol, [0.5], 0.125)
    assert r.stop_reason == "numerical_failure" and "test failure" in r.detail
    assert r.accumulated_cost == 0 and not len(r.actions)
    assert rollout_policy(p, tr, sol, [0.5], 10, step=1e-6).stop_reason == "step_limit"
    assert (
        rollout_policy(p, tr, sol, [0.5], 10, cancel_check=lambda: True).stop_reason == "cancelled"
    )


def test_nonconstant_rate_and_partial_warning_use_rk4_integral():
    p = problem(cost="1+x1^2+u^2")
    tr = build_transport(p)
    sol = solve_policy(p, tr)
    r = rollout_policy(p, tr, replace(sol, status="policy_iteration_limit"), [0.5], 0.25)
    assert r.stop_reason == "simulation_horizon"
    assert "partial_policy" in r.warnings
    assert r.accumulated_cost == pytest.approx(2 * 0.25 + (0.5**3 - 0.25**3) / 3)


def test_rk4_observation_is_not_the_synthesis_trapezoid_at_an_off_grid_point():
    p = problem(dynamics=("-x1",), dt=0.25)
    tr = build_transport(p)
    sol = solve_policy(p, tr)
    x0, h = 0.53, 0.125
    r = rollout_policy(p, tr, sol, [x0], h, step=h)
    assert r.stop_reason == "simulation_horizon"
    rk4_ratio = 1 - h + h**2 / 2 - h**3 / 6 + h**4 / 24
    assert r.states[-1, 0] == pytest.approx(x0 * rk4_ratio, abs=1e-12, rel=0)
    assert abs(r.states[-1, 0] - x0 * (1 - h / 2) / (1 + h / 2)) > 1e-5
    np.testing.assert_array_equal(tr.actions[r.action_indices], r.actions)


def test_cancellation_preserves_only_the_accepted_prefix(integrator, monkeypatch):
    p, tr, sol = integrator
    integrate = implementation._rk4
    steps = []

    def tracked(*args, **kwargs):
        result = integrate(*args, **kwargs)
        steps.append(result)
        return result

    monkeypatch.setattr(implementation, "_rk4", tracked)
    r = rollout_policy(p, tr, sol, [0.5], 0.25, cancel_check=lambda: bool(steps))
    assert r.stop_reason == "cancelled"
    assert r.times.tolist() == [0.0, p.dt / 4]
    assert len(r.actions) == 1 and r.accumulated_cost == pytest.approx(p.dt / 4)
