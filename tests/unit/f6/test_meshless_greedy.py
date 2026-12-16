import numpy as np
import pytest

from control_lab.optimization.optimal_control.meshless_greedy import (
    greedy_action,
    quadratic_stage_factors,
    quadratic_stage_residual,
)


def test_harmonic_candidate_and_actor_tie_without_derivative():
    def step(u):
        return np.array([u[0]]), 2.0

    def unused(_):
        pytest.fail("disabled GN must not touch logits or residuals")

    result = greedy_action(
        [-1],
        [1],
        [0.2],
        [[0.5], [0.1]],
        step,
        lambda _: 0.25,
        logit=unused,
        stage_residual=lambda *_: unused(None),
    )
    assert result.action == pytest.approx([0.2])
    assert result.score == pytest.approx(0.7)  # (1/3 + 2)/(1 + 1/3 + 2)
    assert result.evaluations == 3 and not result.gn_attempted


def test_gn_improves_strict_exact_score_under_projection():
    result = greedy_action(
        [0],
        [1],
        [0],
        [],
        lambda u: (np.zeros(1), 0.1 + (u[0] - 0.8) ** 2, True),
        lambda _: 1.0,
        use_gauss_newton=True,
    )
    assert result.gn_accepted
    assert 0 < result.action[0] <= 0.5
    g = 0.1 + (result.action[0] - 0.8) ** 2
    assert result.score == pytest.approx(g / (1 + g))
    assert result.gn_gain > 0


def test_rejected_backtracking_retains_admissible_base_and_reports_reason():
    result = greedy_action(
        [0],
        [1],
        [0],
        [],
        lambda u: (np.zeros(1), 0.1 + (u[0] - 0.8) ** 2, True) if u[0] < 3e-5 else None,
        lambda _: 0.0,
        use_gauss_newton=True,
    )
    assert result.action == pytest.approx([0])
    assert result.gn_reason == "backtracking_rejected"
    assert result.rejections["inadmissible_transition"] > 0


def test_failures_do_not_create_actor_labels():
    result = greedy_action(
        [0],
        [1],
        [0],
        [[0.2], [2]],
        lambda u: (np.zeros(1), float("nan")) if u[0] == 0 else None,
        lambda _: 0,
        use_gauss_newton=True,
    )
    assert result.action is None and result.score == 1 and not result.gn_attempted
    assert result.rejections == {
        "invalid_cost": 1,
        "inadmissible_transition": 1,
        "invalid_action": 1,
    }


def test_quadratic_residual_equals_trapezoidal_cost():
    q = np.array([[2.0, 1.0], [1.0, 2.0]])
    r = np.array([[3.0]])
    lx, lu = quadratic_stage_factors(q, r)
    x, y, u = np.array([1.0, 2.0]), np.array([2.0, -1.0]), np.array([0.4])
    result = quadratic_stage_residual(
        x,
        u,
        y,
        dt=0.3,
        floor=0.02,
        lx=lx,
        lu=lu,
        x_ref=np.zeros(2),
        u_ref=np.zeros(1),
    )
    assert result @ result == pytest.approx(0.3 * (0.02 + (x @ q @ x + y @ q @ y) / 2 + u @ r @ u))
