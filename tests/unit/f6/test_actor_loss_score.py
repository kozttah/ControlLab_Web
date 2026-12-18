import math

import numpy as np
import pytest

from control_lab.diagnostics import CancelledError, ResourceLimitError
from control_lab.optimization.optimal_control.harmonic_score import (
    harmonic_return,
    reinforce_rollout,
    score_terms,
)


def test_score_expectation_matches_harmonic_return_gradient():
    nodes, weights = np.polynomial.hermite.hermgauss(64)
    xi = nodes * math.sqrt(2)
    weights /= math.sqrt(math.pi)
    mu, sigma = 0.25, 0.2

    def expected(m):
        u = np.tanh(m + sigma * xi)
        cost = 1 + u * u
        return weights @ (cost / (1 + cost))

    fd = (expected(mu + 1e-5) - expected(mu - 1e-5)) / 2e-5
    est = []
    for baseline in (0.0, 0.4, 0.95):
        terms = []
        for e in xi:
            u = math.tanh(mu + sigma * e)
            ret = harmonic_return(1 + u * u, 0.0)
            _, grad = score_terms(np.array([e]), -e * e / 2, sigma, ret, baseline)
            terms.append(grad[0])
        est.append(weights @ terms)
    np.testing.assert_allclose(est, np.full(3, fd), atol=1e-9)


def _actor(_):
    return np.array([0.2]), lambda g: [g.copy(), 2 * g]


def test_two_steps_prefix_baseline_and_independent_seed():
    states = np.array([[0.1], [0.2]])
    commands = []

    def step(x, u):
        commands.append(float(u[0]))
        return x + 0.1, float(1 + u[0] ** 2), True, False

    params = dict(
        lower=np.array([-1.0]),
        upper=np.array([1.0]),
        horizon=2,
        sigma=0.12,
        seed=17,
        stream=(4, 1),
        evaluation_budget=4,
    )
    result = reinforce_rollout(states, _actor, step, lambda _: 0.3, **params)
    grads = []
    expected_surrogates = []
    for u0, u1 in np.asarray(commands).reshape(2, 2):
        c0, c1 = 1 + u0 * u0, 1 + u1 * u1
        j = harmonic_return(c0 + c1, 0.3)
        xi = (np.arctanh([u0, u1]) - 0.2) / 0.12
        advantages = j - np.array([0.3, harmonic_return(c0, 0.3)])
        grads.append(advantages @ xi / 0.12)
        logp = -(xi**2) / 2 - np.log(0.12 * np.sqrt(2 * np.pi))
        expected_surrogates.append(advantages @ logp)
    assert result.surrogate == pytest.approx(np.mean(expected_surrogates))
    np.testing.assert_allclose([g[0] for g in result.gradients], np.mean(grads) * np.array([1, 2]))
    assert result.transition_calls == 4 and result.truncations == 2
    replay = reinforce_rollout(states, _actor, step, lambda _: 0.3, **params)
    assert result.surrogate == replay.surrogate
    other = reinforce_rollout(states, _actor, step, lambda _: 0.3, **{**params, "stream": (4, 2)})
    assert other.surrogate != result.surrogate
    with pytest.raises(ResourceLimitError):
        reinforce_rollout(states, _actor, step, lambda _: 0.3, **{**params, "evaluation_budget": 3})
    with pytest.raises(CancelledError):
        reinforce_rollout(states, _actor, step, lambda _: 0.3, cancel_check=lambda: True, **params)


def test_terminal_and_invalid_branches():
    def step(x, u):
        return x, 2.0, x[0] > 0, True

    r = reinforce_rollout(
        np.array([[0.0], [0.5], [-0.5]]),
        _actor,
        step,
        lambda _: 0.3,
        lower=np.array([-1.0]),
        upper=np.array([1.0]),
        horizon=2,
        sigma=0.12,
        seed=2,
        evaluation_budget=6,
        is_terminal=lambda x: x[0] == 0,
        terminal_value=lambda _: 0.25,
    )
    np.testing.assert_allclose(r.returns, [0.25, harmonic_return(2.0, 0.25), 1.0])
    assert (r.contacts, r.violations, r.truncations, r.transition_calls) == (2, 1, 0, 2)
