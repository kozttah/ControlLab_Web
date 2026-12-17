"""Direct training estimates, guardrails and real dispatcher smoke."""

from tests.unit.f1.test_meshless_rpc import PREFIX, problem, request


def test_direct_prepare_provides_epoch_and_adjoint_budget():
    p = problem()
    p["training_method"] = "direct_gpi"
    p["training"] = {"updates": 7, "block_size": 5}
    budget = request(PREFIX + "prepare", {"problem": p})["result"]["budget"]
    assert budget["critic_epochs"] == 7 and budget["actor_epochs"] == 14
    assert budget["estimated_reverse_stage_evaluations"] == 3072 * 14 * 4
    assert budget["estimated_reverse_tape_bytes"] > 0


def test_direct_adjoint_ceiling_refuses_before_training():
    p = {**problem(), "training_method": "direct_gpi", "profile": "mobile", "substeps": 64}
    result = request(PREFIX + "train", {"problem": p})
    assert result["error"]["code"] == "RESOURCE_LIMIT"


def test_eight_action_direct_training_real_rpc():
    p = problem()
    p.update(
        training_method="direct_gpi",
        actions=[dict(name=f"u{i}", lower=-1, upper=1) for i in range(8)],
        dynamics=["-x0+u7", *[f"-x{i}" for i in range(1, 6)]],
        actor_hidden_layers=[4],
        critic_hidden_layers=[4],
        training={"points": 128, "updates": 1, "validation_points": 8},
    )
    trained = request(PREFIX + "train", {"problem": p})
    assert trained["error"] is None
    result = trained["result"]
    assert len(result["weights"]["actor"]["biases"][-1]) == 8
    assert result["workspace_snapshot"]["problem"]["training_method"] == "direct_gpi"
    assert result["budget"]["actor_epochs"] == 2
