"""Real VI dispatcher smoke with independent frozen-critic actor refit."""

from tests.unit.f1.test_meshless_rpc import PREFIX, problem, request


def sample():
    p = problem()
    p.update(
        training_method="harmonic_vi",
        dynamics=["-x0+u", *[f"-x{i}" for i in range(1, 6)]],
        actor_hidden_layers=[4],
        critic_hidden_layers=[4],
        training={"points": 128, "updates": 1, "validation_points": 8},
        actor_loss={
            "pretrain": {"epochs": 1, "weights": {"r": 1}},
            "refinement": {"epochs": 0},
            "horizon": 2,
        },
    )
    return p


def test_zero_weight_disables_rollout_work():
    p = sample()
    budget = request(PREFIX + "prepare", {"problem": p})["result"]["budget"]
    assert budget["estimated_actor_transitions"] == 0
    p["actor_loss"]["pretrain"]["weights"]["d"] = 1
    budget = request(PREFIX + "prepare", {"problem": p})["result"]["budget"]
    assert budget["estimated_actor_transitions"] == 128 * 2 * 2


def test_real_actor_refit_keeps_the_critic_hash_and_can_change_actor_topology():
    p = sample()
    response = request(PREFIX + "train", {"problem": p})
    assert response["error"] is None, response["error"]
    first = response["result"]
    p["actor_hidden_layers"] = [5]
    response = request(PREFIX + "train", {"problem": p, "weights": first["weights"]})
    assert response["error"] is None, response["error"]
    second = response["result"]
    assert second["budget"]["critic_epochs"] == 0 and second["budget"]["refit"]
    assert first["weights"]["critic_weights_hash"] == second["weights"]["critic_weights_hash"]
    assert first["weights"]["critic_config_hash"] == second["weights"]["critic_config_hash"]
    assert first["weights_hash"] != second["weights_hash"]
    assert first["diagnostic_hash"] != second["diagnostic_hash"]
    assert len(second["weights"]["actor"]["biases"][0]) == 5
    assert (
        second["workspace_snapshot"]["snapshot"]["vi_history"][0]["stop_reason"] == "reused_critic"
    )
    p["dt"] *= 2
    stale = request(PREFIX + "train", {"problem": p, "weights": first["weights"]})
    assert stale["error"]["code"] == "VALIDATION_ERROR"
