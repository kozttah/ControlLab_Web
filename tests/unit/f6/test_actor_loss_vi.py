import numpy as np
import pytest

from control_lab.diagnostics import ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control.harmonic_vi import (
    frozen_critic,
    train_vi_critic,
    vi_targets,
)
from control_lab.optimization.optimal_control.reverse_gpi_rk4 import AdjointResult


def factory(params):
    target = float(params[0][0])

    def obj(x, u):
        q = u[0] - target
        return AdjointResult(x, q * q / 4, np.zeros_like(x), np.array([q / 2]), x[0] < 1, False)

    return obj


def teacher(x, params):
    return vi_targets(
        x,
        np.array([-1.0]),
        np.array([1.0]),
        np.array([0.0]),
        params,
        factory,
        evaluation_budget=6 * len(x),
    )


def test_projected_refinement_exact_oracle_and_invalid_exclusion():
    t = teacher(np.array([[0.5], [1.5]]), [np.array([0.5])])
    assert list(t.admissible) == [True, False]
    assert t.actions[0, 0] == 0.5 and t.scores[0] == 0
    assert np.isnan(t.actions[1, 0])
    assert t.evaluations <= t.evaluation_bound == 12


def test_ties_keep_nominal_and_budget_fails_before_factory():
    def tied(_):
        return lambda x, u: AdjointResult(x, 0.4, np.array([3.0]), np.zeros(1), True, False)

    args = (
        np.array([[0.5]]),
        np.array([-1.0]),
        np.array([1.0]),
        np.array([0.2]),
        [np.array([0.5])],
    )
    t = vi_targets(*args, tied, evaluation_budget=6)
    assert t.actions[0, 0] == 0.2 and t.state_gradients[0, 0] == 3
    with pytest.raises(ResourceLimitError):
        vi_targets(*args, lambda _: pytest.fail("work started"), evaluation_budget=5)
    with pytest.raises(ValidationError, match="sucessor"):
        teacher(np.array([[2.0]]), [np.array([0.5])])


def test_frozen_hash_provenance_and_recomputed_final_teacher():
    original = np.array([0.5])
    snapshot, digest = frozen_critic([original])
    original[0] = 0.75
    assert snapshot[0][0] == 0.5 and not snapshot[0].flags.writeable
    assert digest != frozen_critic([original])[1]
    x, v = np.array([[0.1]]), np.array([[0.2]])
    calls = []

    def regress(states, targets, frozen):
        assert not frozen[0].flags.writeable and len(states) == len(targets) == 1
        calls.append(float(frozen[0][0]))
        return [np.array([0.0])]

    params, log, t = train_vi_critic(x, v, [original], teacher, regress, epochs=1, tolerance=0)
    assert calls == [0.75] and t.actions[0, 0] == 0
    assert log[0]["critic_hash"] != log[0]["final_critic_hash"] == t.critic_hash
    assert t.critic_hash == frozen_critic(params)[1]
    with pytest.raises(ValidationError, match="disjuntos"):
        train_vi_critic(x, x, [original], teacher, regress, epochs=1, tolerance=0)


def test_teacher_with_physical_rk4_and_harmonic_target():
    from control_lab.fuzzy.symbolic_qlpv import parse_expression
    from control_lab.optimization.optimal_control.reverse_gpi_rk4 import harmonic_hold_vjp
    from control_lab.optimization.optimal_control.reverse_gpi_tape import ReverseTape

    tape = ReverseTape([parse_expression("u")], ["x", "u"])

    def physical(snapshot):
        penalty = snapshot[0][0]

        def critic(z):
            q = penalty * z[0] ** 2
            return q / (1 + q), 2 * penalty * z / (1 + q) ** 2

        def evaluate(x, u):
            return harmonic_hold_vjp(
                tape,
                x,
                u,
                duration=0.1,
                substeps=2,
                inside=lambda z: abs(z[0]) < 1,
                action_valid=lambda a: abs(a[0]) <= 1,
                terminal=lambda _: False,
                cost=lambda x, u: (1.0, np.zeros_like(x), np.zeros_like(u)),
                critic=critic,
            )

        return evaluate

    result = vi_targets(
        np.array([[0.05]]),
        np.array([-1.0]),
        np.array([1.0]),
        np.zeros(1),
        [np.array([1.0])],
        physical,
        evaluation_budget=6,
    )
    np.testing.assert_allclose(result.actions, [[-0.5]])
    np.testing.assert_allclose(result.scores, [0.1 / 1.1])
    np.testing.assert_allclose(result.state_gradients, [[0.0]], atol=1e-14)
