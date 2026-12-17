from types import SimpleNamespace

import numpy as np

from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control import meshless_gpi as g


def test_direct_gpi_updates_without_teacher(monkeypatch):
    n = 6
    raw = {
        "mode": "meshless",
        "states": [dict(name=f"x{i}", lower=-1, upper=1) for i in range(n)],
        "actions": [dict(name="u", lower=-1, upper=1)],
        "dynamics": ["u", *["0"] * (n - 1)],
        "target": {"lower": [-0.2] * n, "upper": [0.2] * n},
        "dt": 0.1,
        "actor_hidden_layers": [3],
        "critic_hidden_layers": [3],
        "training": dict(
            points=64, validation_points=8, updates=3, warmup=0, block_size=2, batch_size=16
        ),
        "test_battery": dict(
            initial_states=[[0.3] * n, [-0.3] * n], arrival_timeout=0.2, post_contact_window=0.1
        ),
    }
    dto = MeshlessProblem.from_dict(raw)

    class DirectProblem(SimpleNamespace):
        training_method = "direct_gpi"

        def __getattr__(self, name):
            return getattr(dto, name)

    def reject(*_, **__):
        raise AssertionError("direct GPI cannot train against a greedy teacher")

    monkeypatch.setattr(g, "greedy_action", reject)
    res = g.train_meshless_gpi(DirectProblem())
    assert res["status"] == "completed"
    assert [h["actor_updates"] for h in res["history"] if "actor_updates" in h] == [4, 6]
    assert all(h["gn_accepted"] == 0 for h in res["history"])


def test_critic_state_derivative():
    rng = np.random.default_rng(17)
    critic = g.Network(6, 1, rng, hidden_layers=(8, 4))
    z = rng.normal(size=6)
    _, gradient = critic.input_gradient(z)
    h = 1e-6
    ref = [
        (critic.forward((z + e)[None, :])[0][0, 0] - critic.forward((z - e)[None, :])[0][0, 0])
        / (2 * h)
        for e in np.eye(6) * h
    ]
    np.testing.assert_allclose(gradient, ref, atol=1e-8)
