from types import SimpleNamespace

import numpy as np

from control_lab.optimization.optimal_control.actor_loss_terms import combine, one_step_terms
from control_lab.optimization.optimal_control.meshless_gpi import Network


def test_hinge_and_supervision_weighted_directional_derivative():
    actor = Network(2, 1, np.random.default_rng(8), actor=True, hidden_layers=(4,))
    model = SimpleNamespace(
        normalize_state=lambda x: x,
        denormalize_action=lambda y: 2 * y,
        action_upper=np.array([2.0]),
        action_lower=np.array([-2.0]),
    )
    states = np.asarray([[1.0, 0.2], [-0.5, 0.6]])

    def objective(x, u):
        return SimpleNamespace(value=float(u[0] ** 2 + 0.05), valid=True, du=2 * u)

    def compute():
        return one_step_terms(
            actor, model, objective, states, np.zeros((2, 1)), np.array([0.0, 2.0]), {"R", "B", "C"}
        )

    weights = {"R": 1, "B": 0.7, "C": 0.3}
    terms = compute()
    gradients, log = combine(terms, weights, actor)
    assert log["B"]["weighted"] == 0.7 * terms["B"].value
    p = actor.params[-1]
    eps = 1e-6
    p += eps
    plus = sum(weights[k] * v.value for k, v in compute().items())
    p -= 2 * eps
    minus = sum(weights[k] * v.value for k, v in compute().items())
    p += eps
    np.testing.assert_allclose(gradients[-1][0], (plus - minus) / (2 * eps), atol=1e-7)
