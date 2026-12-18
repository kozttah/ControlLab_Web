import numpy as np

from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.actor_loss_bptt import pathwise_term
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import (
    MeshlessModel,
    harmonic_transport,
)
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score


def test_pathwise_differentiation_matches_accumulated_return():
    p = MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "states": [dict(name=f"x{i}", lower=-2, upper=2) for i in range(6)],
            "actions": [dict(name="u", lower=-0.7, upper=1.2)],
            "dynamics": ["u + 0.2*sin(x0)", *["0"] * 5],
            "target": {"lower": [-0.1] * 6, "upper": [0.1] * 6},
            "dt": 0.13,
            "substeps": 2,
            "cost": "1 + x0^2 + u^2",
            "test_battery": dict(
                initial_states=[[0.3] * 6, [-0.3] * 6], arrival_timeout=1, post_contact_window=0.5
            ),
        }
    )
    m = MeshlessModel.from_problem(p)
    rng = np.random.default_rng(8)
    actor = Network(6, 1, rng, True, hidden_layers=(4,))
    critic = Network(6, 1, rng, hidden_layers=(5,))
    obj = adjoint_problem_score(p, m, critic)
    x = np.asarray([0.4] * 6)

    def direct():
        z = x.copy()
        s = 0.0
        for _ in range(4):
            u = m.denormalize_action(actor.forward(m.normalize_state(z)[None, :])[0][0])
            transition = m.transition(z, u)
            assert transition.status == "ok" and not transition.terminal
            s += transition.cost
            z = transition.x_next
        w = critic.forward(m.normalize_state(z)[None, :])[0][0, 0]
        return harmonic_transport(w, s)

    r = pathwise_term(p, m, actor, critic, obj, x[None, :], 4)
    assert r.invalid == 0
    np.testing.assert_allclose(r.value, direct(), atol=1e-12)
    h = 1e-6
    actor.params[-1][0] += h
    plus = direct()
    actor.params[-1][0] -= 2 * h
    minus = direct()
    actor.params[-1][0] += h
    np.testing.assert_allclose(r.gradients[-1][0], (plus - minus) / (2 * h), atol=1e-8)
