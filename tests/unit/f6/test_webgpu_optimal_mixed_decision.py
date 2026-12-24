"""Private scalar VI certificate; no GPU execution or performance assertion."""

import numpy as np
import pytest

from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control.harmonic_vi import vi_targets
from control_lab.optimization.optimal_control.reverse_gpi_rk4 import (
    AdjointResult,
    CompositionInputs,
)
from control_lab.optimization.optimal_control.webgpu_mixed_decision import (
    certify_group,
    composition_interval,
)
from tests.unit.f6.test_harmonic_batch import setup_case


def f64_score(g, w):
    return (w + g * (1 - w)) * (1 / (1 + g * (1 - w)))


def proposal(pairs, incumbent):
    stage, tail = pairs.T
    z = stage * (1 - tail)
    scores = (tail + z) / (1 + z)
    i = int(np.argmin(scores))
    return -1 if incumbent is not None and incumbent <= scores[i] else i


def test_binary64_enclosure_extremes_and_random():
    rng = np.random.default_rng(641)
    stages = [np.nextafter(0.0, 1.0), 2.0**-150, 2.0**-126, 1.0, np.nextafter(1.0, 0.0)]
    tails = [0.0, np.nextafter(0.0, 1.0), 2.0**-150, 0.5, np.nextafter(1.0, 0.0), 1.0]
    pairs = [(g, w) for g in stages for w in tails]
    pairs += list(zip(np.exp2(rng.uniform(-1074, 0, 4096)), rng.random(4096), strict=True))
    pairs += list(zip(rng.random(4096), rng.random(4096), strict=True))
    for g, w in pairs:
        lo, hi = composition_interval(g, w)
        assert lo <= f64_score(g, w) <= hi


@pytest.mark.parametrize("g,w", [(0, 0.5), (2, 0.5), (np.nan, 0), (1, np.inf), (0.2, -1)])
def test_unsupported_inputs(g, w):
    assert composition_interval(g, w) is None


def synthetic(pairs, *, invalid=()):
    calls = []

    def score(state, command):
        i = int(command[0])
        calls.append(i)
        g, w = pairs[i]
        return AdjointResult(
            state, f64_score(g, w), state.copy(), command.copy(), i not in invalid, False
        )

    score.composition = lambda _, command: CompositionInputs(*pairs[int(command[0])])
    return score, calls


def test_clear_winner_and_loser_adjoint_not_required():
    score, calls = synthetic([(0.1, 0.9), (0.2, 0.1), (0.5, 0.6)], invalid=(0, 2))
    choice = certify_group(
        score, np.zeros(1), list(np.arange(3.0)[:, None]), None, proposal, lambda: None
    )
    assert choice.index == 1 and calls == [1]


@pytest.mark.parametrize("hint", [0, 1, 2, -2, True, np.int64(0), None])
def test_near_tie_and_malformed_index_cannot_certify(hint):
    score, _ = synthetic([(0.2, 0.4), (0.2, np.nextafter(0.4, 1.0))])
    assert (
        certify_group(
            score,
            np.zeros(1),
            [np.array([0.0]), np.array([1.0])],
            None,
            lambda *_: hint,
            lambda: None,
        )
        is None
    )


def test_incumbent_strict_and_invalid_winner():
    score, calls = synthetic([(0.1, 0.1), (0.3, 0.8)], invalid=(0,))
    commands = [np.array([0.0]), np.array([1.0])]
    x = np.zeros(1)
    assert certify_group(score, x, commands, None, proposal, lambda: None) is None
    incumbent = AdjointResult(x, 0.01, x, x, True, False)
    choice = certify_group(score, x, commands, incumbent, proposal, lambda: None)
    assert choice.index == -1 and calls == [0]


@pytest.mark.parametrize("cost", [None, "0.05+x0^2+u^2", "0.1+sqrt(x0)+u^2"])
@pytest.mark.parametrize("hint", [proposal, lambda *_: 0, lambda *_: 999])
def test_actual_box_vi_reference_and_fallback(cost, hint):
    _, model, _, critic, scalar, vector, x = setup_case(cost)

    def target(fn, mixed=None):
        return vi_targets(
            x,
            model.action_lower,
            model.action_upper,
            np.array([0.17]),
            critic.params,
            lambda _: fn,
            evaluation_budget=100,
            _mixed_proposal=mixed,
        )

    reference = target(scalar)
    actual = target(scalar, hint)
    for name in ("actions", "scores", "state_gradients", "admissible"):
        np.testing.assert_array_equal(getattr(actual, name), getattr(reference, name))
    assert actual.evaluations == reference.evaluations
    assert actual.critic_hash == reference.critic_hash
    batched = target(vector)
    np.testing.assert_array_equal(batched.admissible, reference.admissible)
    np.testing.assert_allclose(batched.scores, reference.scores, atol=1e-12, rtol=1e-12)
    # This is an observational tolerance, not a proof of batch equivalence.
    with pytest.raises(ValidationError):
        target(vector, hint)


def test_actual_use_of_certificate_and_cancellation():
    _, model, _, critic, scalar, _, x = setup_case()
    replay, proposed = [], []

    def wrapped(state, command):
        replay.append(command.copy())
        return scalar(state, command)

    wrapped.composition = scalar.composition

    def submit(pairs, incumbent):
        proposed.append(len(pairs))
        return proposal(pairs, incumbent)

    actual = vi_targets(
        x[3:5],
        model.action_lower,
        model.action_upper,
        np.array([0.17]),
        critic.params,
        lambda _: wrapped,
        evaluation_budget=100,
        _mixed_proposal=submit,
    )
    assert proposed and len(replay) < actual.evaluations

    def cancel(*_):
        raise CancelledError("test")

    with pytest.raises(CancelledError):
        vi_targets(
            x[3:5],
            model.action_lower,
            model.action_upper,
            np.array([0.17]),
            critic.params,
            lambda _: wrapped,
            evaluation_budget=100,
            _mixed_proposal=cancel,
        )


def test_actual_closed_loop_diagnostics_exact_scalar_reference():
    _, model, _, critic, scalar, _, _ = setup_case()

    def rollout(mixed):
        state = np.array([0.55, 0.01, 0.01, 0.01, 0.01, 0.01])
        history = []
        for step in range(8):
            if model.contains_target(state):
                break
            target = vi_targets(
                state[None],
                model.action_lower,
                model.action_upper,
                np.array([0.17]),
                critic.params,
                lambda _: scalar,
                evaluation_budget=16,
                _mixed_proposal=mixed,
            )
            transition = model.transition(state, target.actions[0])
            history.append(
                (
                    state.copy(),
                    target.actions[0].copy(),
                    transition.cost,
                    transition.terminal,
                    transition.status,
                )
            )
            assert transition.status == "ok"
            state = transition.x_next
        return history, state

    ref, xr = rollout(None)
    got, xg = rollout(proposal)
    assert len(ref) == len(got) and len(ref) > 0
    for a, b in zip(ref, got, strict=True):
        np.testing.assert_array_equal(a[0], b[0])
        np.testing.assert_array_equal(a[1], b[1])
        assert a[2:] == b[2:]
    np.testing.assert_array_equal(xr, xg)
    assert model.contains_target(xr) == model.contains_target(xg)


def test_terminal_invalid_and_forward_fallback():
    _, model, _, critic, scalar, _, x = setup_case()
    submitted = []

    def submit(*args):
        submitted.append(args)
        return proposal(*args)

    target = vi_targets(
        np.zeros_like(x[:1]),
        model.action_lower,
        model.action_upper,
        np.array([0.17]),
        critic.params,
        lambda _: scalar,
        evaluation_budget=16,
        _mixed_proposal=submit,
    )
    assert target.scores[0] == 0 and not submitted
    score, _ = synthetic([(0.1, 0.2), (0.2, 0.1)], invalid=(0, 1))
    with pytest.raises(ValidationError, match="nenhum ponto"):
        vi_targets(
            np.zeros((1, 1)),
            np.array([0.0]),
            np.array([1.0]),
            np.array([0.0]),
            (np.zeros(1),),
            lambda _: score,
            evaluation_budget=8,
            _mixed_proposal=proposal,
        )
