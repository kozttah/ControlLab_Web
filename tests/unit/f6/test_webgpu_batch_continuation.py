"""Production Python VI continuation: no GPU certificate or performance claim."""

from dataclasses import replace

import numpy as np
import pytest

from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control import actor_loss_train as training
from control_lab.optimization.optimal_control.harmonic_vi import vi_batch_steps, vi_targets
from control_lab.optimization.optimal_control.webgpu_batch_continuation import drive_steps
from tests.unit.f6.test_harmonic_batch import setup_case


def fixture(nominal):
    p, model, _, critic, _, vector, x = setup_case()
    x[6] = 0.0
    args = (x, model.action_lower, model.action_upper, np.array([nominal]), critic.params)
    return args, vector, p


def assert_targets(a, b):
    for name in ("actions", "scores", "state_gradients", "admissible"):
        assert getattr(a, name).tobytes() == getattr(b, name).tobytes()
    assert (a.critic_hash, a.evaluations, a.evaluation_bound) == (
        b.critic_hash,
        b.evaluations,
        b.evaluation_bound,
    )


@pytest.mark.parametrize("nominal", [-1.0, 0.17, 2.0])
@pytest.mark.parametrize("force_fallback", [False, True])
def test_exact_slots_and_values(nominal, force_fallback, monkeypatch):
    args, vector, _ = fixture(nominal)
    batch = vector.batch
    calls, scalar_calls = [], []
    original = batch.evaluate
    original_score = batch.score

    def score(states, commands):
        if force_fallback and np.any(states[:, 0] > 0.8):
            raise ArithmeticError("row forces entire slot fallback")
        return original_score(states, commands)

    def evaluate(scalar, states, commands):
        calls.append((states.shape, states.tobytes(), commands.tobytes()))

        def counted(x, u):
            scalar_calls.append((x.tobytes(), u.tobytes()))
            return scalar(x, u)

        return original(counted, states, commands)

    monkeypatch.setattr(batch, "evaluate", evaluate)
    monkeypatch.setattr(batch, "score", score)
    ref = vi_targets(*args, lambda _: vector, evaluation_budget=100)
    expected, fallback = calls[:], scalar_calls[:]
    calls.clear()
    scalar_calls.clear()
    iterator = vi_batch_steps(*args, lambda _: vector, evaluation_budget=100)
    group = next(iterator)
    seen = []
    try:
        while True:
            seen.append(group.stage)
            for slot in group.slots:
                with pytest.raises(ValueError):
                    slot.commands.flags.writeable = True
                commands = slot.commands
                shape = commands.shape
                commands.shape = (commands.size,)
                assert slot.commands.shape == shape
            replay = group.replay(group.slots[-1])
            replay2 = group.replay(group.slots[-1])
            assert replay.value.tobytes() == replay2.value.tobytes()
            replay.dx.shape = (replay.dx.size,)
            assert group.replay(group.slots[-1]).dx.shape == replay2.dx.shape
            previous = group
            group = iterator.send(group)
            with pytest.raises(ValidationError):
                previous.replay(previous.slots[0])
    except StopIteration as done:
        result = done.value
    assert seen.count("initial") == 3
    assert calls == expected and scalar_calls == fallback
    assert fallback  # mixed terminal origin invokes original whole-slot fallback
    assert_targets(result, ref)


def test_invalid_reply_cancel_discard():
    args, vector, _ = fixture(0.17)
    stop = False

    def make():
        return vi_batch_steps(
            *args, lambda _: vector, evaluation_budget=100, cancel_check=lambda: stop
        )

    a, b = make(), make()
    group, other = next(a), next(b)
    with pytest.raises(ValidationError):
        a.send(other)
    with pytest.raises(ValidationError):
        group.replay(group.slots[0])
    stop = True
    with pytest.raises(CancelledError):
        b.send(other)
    with pytest.raises(ValidationError):
        other.replay(other.slots[0])
    stop = False
    c = make()
    g = next(c)
    c.close()
    with pytest.raises(ValidationError):
        g.replay(g.slots[0])


def test_production_critic_training_exact_adam_and_history():
    _, _, p = fixture(0.17)
    p = replace(
        p,
        use_gauss_newton=False,
        critic_hidden_layers=(3,),
        training=replace(
            p.training,
            updates=3,
            points=96,
            validation_points=12,
            batch_size=32,
        ),
    )
    progress_ref, progress_actual = [], []
    expected = training.train_harmonic_vi(p, critic_only=True, progress=progress_ref.append)
    actual = drive_steps(training.harmonic_vi_batch_training(p, progress=progress_actual.append))
    for result in (actual, expected):
        del result["training_seconds"]
    for role in ("weights", "biases"):
        for a, b in zip(actual["critic"][role], expected["critic"][role], strict=True):
            np.testing.assert_array_equal(a, b)
    del actual["critic"], expected["critic"]
    assert actual == expected
    assert progress_actual == progress_ref


def test_production_cancel_before_any_regression():
    _, _, p = fixture(0.17)
    p = replace(
        p,
        use_gauss_newton=False,
        critic_hidden_layers=(3,),
        training=replace(p.training, updates=2, points=96, validation_points=12),
    )
    cancelled = False
    events = []
    iterator = training.harmonic_vi_batch_training(
        p, cancelled=lambda: cancelled, progress=events.append
    )
    first = next(iterator)
    cancelled = True
    with pytest.raises(CancelledError):
        iterator.send(first)
    assert events == []
    p = replace(p, use_gauss_newton=True)
    with pytest.raises(ValidationError):
        next(training.harmonic_vi_batch_training(p))


def test_exact_frozen_descent_dedup_and_tie(monkeypatch):
    from control_lab.optimization.optimal_control.harmonic_batch import Scores
    from control_lab.optimization.optimal_control.reverse_gpi_rk4 import AdjointResult

    args, vector, _ = fixture(0.17)

    # Deterministic nonconvex score with interior incumbent, strict tie and
    # gradient reversal after the first descent (the later base must not move).
    def score(x, u):
        value = 0.2 + 0.1 * (u[0] - 0.17) ** 2
        if 0.17 < u[0] < 1.8:
            value = 0.1
        return AdjointResult(
            x, value, x.copy(), np.array([-1.0 if u[0] <= 0.17 else 1.0]), True, False
        )

    def batched(s, u):
        rows = [score(x, a) for x, a in zip(s, u, strict=True)]
        return Scores(*(np.array([getattr(row, name) for row in rows]) for name in Scores._fields))

    score.batch = vector.batch
    monkeypatch.setattr(score.batch, "score", batched)
    expected = vi_targets(*args, lambda _: score, evaluation_budget=100)
    iterator = vi_batch_steps(*args, lambda _: score, evaluation_budget=100)
    g = next(iterator)
    descent = []
    try:
        while True:
            if g.stage == "descent":
                descent.extend(s.commands.copy() for s in g.slots)
            g = iterator.send(g)
    except StopIteration as done:
        actual = done.value
    assert len(descent) >= 2
    np.testing.assert_allclose(descent[0], 0.17 + 0.25 * 1.5)
    np.testing.assert_allclose(descent[1], 0.17 + 0.5 * 1.5)
    assert_targets(actual, expected)


@pytest.mark.parametrize("n,m", [(6, 2), (12, 4), (20, 8)])
def test_coupled_profiles_exact_slots(n, m):
    from control_lab.core.meshless import MeshlessProblem
    from control_lab.optimization.optimal_control.meshless_gpi import Network
    from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
    from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score

    p = MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "training_method": "harmonic_vi",
            "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(n)],
            "actions": [{"name": f"u{i}", "lower": -1, "upper": 1} for i in range(m)],
            "dynamics": [
                f"-0.4*x{i}+0.3*x{(i + 1) % n}-0.1*x{(i - 1) % n}^2+u{i % m}" for i in range(n)
            ],
            "target": {"lower": [-0.1] * n, "upper": [0.1] * n},
            "dt": 0.15,
            "substeps": 2,
            "test_battery": {
                "initial_states": [[0.3] * n, [-0.3] * n],
                "arrival_timeout": 1,
                "post_contact_window": 1,
            },
        }
    )
    model = MeshlessModel.from_problem(p)
    rng = np.random.default_rng(62)
    critic = Network(n, 1, rng, hidden_layers=[6, 4])
    score = adjoint_problem_score(p, model, critic, batched=True)
    score.batch.width = 4
    x = rng.uniform(-0.85, 0.85, (11, n))
    x[4] = 0
    args = (x, model.action_lower, model.action_upper, np.zeros(m), critic.params, lambda _: score)
    bound = len(x) * (4 + 2 * m)
    expected = vi_targets(*args, evaluation_budget=bound)
    actual = drive_steps(vi_batch_steps(*args, evaluation_budget=bound))
    assert_targets(actual, expected)


def test_shared_training_early_stop():
    from control_lab.optimization.optimal_control.harmonic_vi import (
        train_vi_critic,
        train_vi_batch_steps,
    )

    args, vector, _ = fixture(0.17)
    x, lower, upper, nominal, params = args
    calls = []

    def regress(states, targets, frozen):
        calls.append((states.tobytes(), targets.tobytes()))
        return frozen

    def teacher(method):
        return lambda states, frozen: method(
            states, lower, upper, nominal, frozen, lambda _: vector, evaluation_budget=100
        )

    expected = train_vi_critic(
        x[:4], x[4:], params, teacher(vi_targets), regress, epochs=4, tolerance=0.0
    )
    reference_calls = calls[:]
    calls.clear()
    actual = drive_steps(
        train_vi_batch_steps(
            x[:4], x[4:], params, teacher(vi_batch_steps), regress, epochs=4, tolerance=0.0
        )
    )
    assert actual[1] == expected[1]
    assert actual[1][-1]["stop_reason"] == "validation_target_tolerance"
    assert calls == reference_calls and len(calls) == 1
    assert_targets(actual[2], expected[2])
    for a, b in zip(actual[0], expected[0], strict=True):
        assert a.tobytes() == b.tobytes()


def test_replay_closes_after_base_exception(monkeypatch):
    args, vector, _ = fixture(0.17)
    iterator = vi_batch_steps(*args, lambda _: vector, evaluation_budget=100)
    group = next(iterator)
    slot = group.slots[0]

    def fail(*_args):
        raise KeyboardInterrupt

    monkeypatch.setattr(group._batch, "evaluate", fail)
    with pytest.raises(KeyboardInterrupt):
        group.replay(slot)
    with pytest.raises(ValidationError):
        group.replay(slot)
    iterator.close()
