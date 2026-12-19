"""Compare harmonic training blocks against the original single-state path."""

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import CancelledError
from control_lab.optimization.optimal_control.actor_loss_bptt import pathwise_term
from control_lab.optimization.optimal_control.actor_loss_terms import one_step_terms, visited_states
from control_lab.optimization.optimal_control.harmonic_vi import vi_targets
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score


def setup_case(cost=None):
    raw = {
        "mode": "meshless",
        "training_method": "harmonic_vi",
        "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(6)],
        "actions": [{"name": "u", "lower": -1, "upper": 2}],
        "dynamics": ["u+0.2*x1^2", *[f"-x{i}" for i in range(1, 6)]],
        "target": {"lower": [-0.2] * 6, "upper": [0.2] * 6},
        "dt": 0.2,
        "substeps": 2,
        "test_battery": {
            "initial_states": [[0.3] * 6, [-0.3] * 6],
            "arrival_timeout": 1,
            "post_contact_window": 1,
        },
    }
    if cost is not None:
        raw["cost"] = cost
    p = MeshlessProblem.from_dict(raw)
    model = MeshlessModel.from_problem(p)
    rng = np.random.default_rng(35)
    actor = Network(6, 1, rng, True, hidden_layers=[5, 3])
    critic = Network(6, 1, rng, hidden_layers=[4, 3])
    scalar = adjoint_problem_score(p, model, critic)
    vector = adjoint_problem_score(p, model, critic, batched=True)
    vector.batch.width = 3
    x = np.zeros((8, 6))
    x[:, 0] = [0.21, 0.96, -0.65, 0.47, -0.58, 0.83, 0, 0.62]
    x[3:, 1] = 0.33
    return p, model, actor, critic, scalar, vector, x


@pytest.mark.parametrize(
    "cost",
    [
        None,
        "0.05+x0^2+u^2",
        "0.1+sqrt(x0)+u^2",
        {
            "constant": 0.05,
            "q": (np.eye(6) + 0.1).tolist(),
            "r": [[0.3]],
            "state_reference": [0.01] * 6,
            "action_reference": [0.2],
        },
    ],
)
def test_teacher_and_actor_match_scalar(cost):
    p, m, a, c, s, b, x = setup_case(cost)

    def targets(fn):
        return vi_targets(
            x,
            m.action_lower,
            m.action_upper,
            m.action_lower,
            c.params,
            lambda _: fn,
            evaluation_budget=80,
            gauss_newton=lambda state, u: np.array([0.25]),
        )

    first, second = targets(s), targets(b)
    assert first.evaluations == second.evaluations
    np.testing.assert_array_equal(first.admissible, second.admissible)
    for name in ("actions", "scores", "state_gradients"):
        np.testing.assert_allclose(
            getattr(first, name), getattr(second, name), atol=1e-12, rtol=1e-12
        )

    def terms(fn):
        t = one_step_terms(a, m, fn, x, None, first.scores, {"B", "C"})
        t["D"] = pathwise_term(p, m, a, c, fn, x, 4)
        return t

    old, new = terms(s), terms(b)
    for k in old:
        assert old[k].invalid == new[k].invalid
        assert old[k].value == pytest.approx(new[k].value, abs=1e-12)
        for ref, got in zip(old[k].gradients, new[k].gradients, strict=True):
            np.testing.assert_allclose(ref, got, atol=1e-12, rtol=1e-12)
    np.testing.assert_allclose(
        visited_states(p, m, a, x, 4), visited_states(p, m, a, x, 4, batch=b.batch), atol=1e-12
    )


def test_batch_early_contact_exit_terminal_and_cancel():
    p, m, a, c, _s, b, x = setup_case()
    u = np.array([[-1.0], [2.0], [0.5]])
    rows = b.batch.evaluate(b, x[:3], u)
    assert rows.valid.tolist() == [True, False, True]
    assert rows.value[0] == pytest.approx(0.2 / 1.2)
    assert rows.value[1] == 1 and not rows.du[1].any()
    assert b.batch.evaluate(b, np.zeros_like(x[:3]), u).value.tolist() == [0] * 3
    stop = adjoint_problem_score(p, m, c, batched=True, cancel=lambda: True)
    with pytest.raises(CancelledError):
        pathwise_term(p, m, a, c, stop, x, 4)


@pytest.mark.parametrize("cost", [None, "0.1+x0^2+0.02*u^2"])
def test_native_gauss_newton_matches_scalar_including_clips_and_crossings(cost):
    from control_lab.optimization.optimal_control.harmonic_gn import propose
    from control_lab.optimization.optimal_control.meshless_greedy import greedy_action

    _, m, _, c, _, b, x = setup_case(cost)
    commands = np.array([[-0.05], [2.0], [-1.0], [0.9], [2.0], [0.1], [0.0], [-0.7]])

    def reference(state, current):
        def step(u):
            tr = m.transition(state, u)
            return (tr.x_next, tr.cost) if tr.status == "ok" else None

        def value(y):
            return 0.0 if m.contains_target(y) else c.input_gradient(m.normalize_state(y))[0]

        out = greedy_action(
            m.action_lower, m.action_upper, current, (), step, value, use_gauss_newton=True
        )
        return current if out.action is None else out.action

    expected = np.array([reference(s, u) for s, u in zip(x, commands, strict=True)])
    actual = np.concatenate(
        [propose(b.batch, x[i : i + 3], commands[i : i + 3]) for i in range(0, len(x), 3)]
    )
    assert (expected != commands).any()
    np.testing.assert_array_equal(actual != commands, expected != commands)
    np.testing.assert_allclose(actual, expected, atol=1e-8, rtol=1e-8)


def test_native_gn_is_used_by_vi_and_can_fall_back(monkeypatch):
    from dataclasses import replace

    from control_lab.optimization.optimal_control import actor_loss_train, harmonic_gn

    p, *_ = setup_case()
    p = replace(
        p,
        use_gauss_newton=True,
        critic_hidden_layers=(4,),
        actor_hidden_layers=(4,),
        training=replace(p.training, updates=1, points=64, validation_points=8, batch_size=32),
    )
    scalar = actor_loss_train.greedy_action
    calls = []

    def trace(*args, **kwargs):
        calls.append(1)
        return scalar(*args, **kwargs)

    monkeypatch.setattr(actor_loss_train, "greedy_action", trace)
    fast = actor_loss_train.train_harmonic_vi(p, critic_only=True)
    assert not calls

    def singular(*args):
        raise np.linalg.LinAlgError

    monkeypatch.setattr(harmonic_gn, "propose", singular)
    fallback = actor_loss_train.train_harmonic_vi(p, critic_only=True)
    assert calls
    for key in ("weights", "biases"):
        for a, b in zip(fast["critic"][key], fallback["critic"][key], strict=True):
            np.testing.assert_allclose(a, b, atol=1e-8, rtol=1e-8)
