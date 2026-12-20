"""Real VI dispatcher smoke with independent frozen-critic actor refit."""

from dataclasses import replace

import pytest

from control_lab.core.meshless import MeshlessProblem, harmonic_batch_size
from control_lab.core.rpc_meshless import budget
from control_lab.diagnostics import ResourceLimitError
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


def test_harmonic_tape_blocks_are_independent_of_adam_and_bounded():
    p = MeshlessProblem.from_dict(sample())
    assert harmonic_batch_size(p) == 512
    deep = replace(p, substeps=64)
    slots = sum(len(expr.source) for expr in deep.dynamics) + 6 + 1 + 1
    width = harmonic_batch_size(deep)
    assert width == (8 * 1024**2) // (slots * 8 * (32 * 64 + 8))
    assert harmonic_batch_size(replace(deep, training=replace(p.training, batch_size=1))) == width


def test_harmonic_budget_counts_active_rollout_buffers_only_for_actor():
    raw = sample()
    raw["actor_loss"]["horizon"] = 1
    base = MeshlessProblem.from_dict(raw)
    scalar = MeshlessProblem.from_dict({**raw, "target": {"kind": "point_lqr", "point": [0] * 6}})
    assert harmonic_batch_size(scalar) == 1
    delta = budget(base)["estimated_bytes"] - budget(scalar)["estimated_bytes"]
    slots = sum(len(expr.source) for expr in base.dynamics) + 6 + 1 + 1
    assert delta == (128 - 1) * slots * 8 * (32 * base.substeps + 8)
    for term in ("c", "d"):
        raw["actor_loss"]["pretrain"]["weights"] = {term: 1}
        active = MeshlessProblem.from_dict(raw)
        assert budget(active)["estimated_bytes"] > budget(base)["estimated_bytes"]
        assert budget(active, critic_only=True) == budget(base, critic_only=True)


def test_zero_weight_disables_rollout_work():
    p = sample()
    budget = request(PREFIX + "prepare", {"problem": p})["result"]["budget"]
    assert budget["estimated_actor_transitions"] == 0
    p["actor_loss"]["pretrain"]["weights"]["d"] = 1
    budget = request(PREFIX + "prepare", {"problem": p})["result"]["budget"]
    assert budget["estimated_actor_transitions"] == 128 * 2 * 2


def _desktop_vi():
    # Match the thermal example's dimensions and tape block width.
    p = problem()
    p["actions"].append({"name": "v", "lower": -1, "upper": 1})
    p["dynamics"] = [f"x{i}" + "+0" * 29 for i in range(6)]
    p["dynamics"][0] += "+u+v"
    p.update(
        training_method="harmonic_vi",
        use_gauss_newton=True,
        training={"points": 3072, "validation_points": 512, "updates": 64},
    )
    return MeshlessProblem.from_dict(p)


@pytest.mark.parametrize("refit", [True, False])
def test_desktop_vi_charges_separate_blocks_and_keeps_raw_counts(refit):
    p = _desktop_vi()
    assert harmonic_batch_size(p) == 70
    info = budget(p, refit=refit)
    assert info["actor_epochs"] == 180
    # GN and base proposals total 25. Width 70 costs 18 units. The respective
    # tails of 62, 22 and 58 rows each cost 16, even at the Adam boundary.
    teacher = (1 if refit else 65) * 25 * 2 * (43 * 18 + 16 + 7 * 18 + 16)
    actor = 24 * (18 + 16) * (180 * 2 + 100 * 16 * 3)
    verification = 2 * 31 * 4 * 4
    assert info["estimated_work_units"] == (teacher + actor) * 4 + verification
    raw = info["estimated_dynamics_evaluations"] + info["estimated_reverse_stage_evaluations"]
    assert raw == ((1 if refit else 65) * 25 * 2 * 3584 + 3072 * 5160) * 4 + verification
    assert raw // 4 <= info["estimated_work_units"] <= 32_000_000 < raw


def test_desktop_vi_does_not_discount_scalar_rollouts_or_override_caps():
    p = _desktop_vi()
    loss = p.actor_loss
    stage = loss.refinement
    with_e = replace(stage, weights=replace(stage.weights, e=1))
    e = replace(p, actor_loss=replace(loss, refinement=with_e))
    with pytest.raises(ResourceLimitError) as error:
        budget(e, refit=True)
    delta = (
        error.value.parameters["estimated_work_units"]
        - budget(p, refit=True)["estimated_work_units"]
    )
    assert delta == 100 * 3072 * 16 * 4
    for case in (
        replace(p, training=replace(p.training, updates=256)),
        replace(p, training=replace(p.training, batch_size=1)),
        replace(
            p,
            terminal_lqr=MeshlessProblem.from_dict(
                {**sample(), "target": {"kind": "point_lqr", "point": [0] * 6}}
            ).terminal_lqr,
        ),
        replace(p, profile="mobile"),
    ):
        with pytest.raises(ResourceLimitError):
            budget(case)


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


def test_explicit_critic_then_actor_without_dummy_fit(monkeypatch):
    from control_lab.optimization.optimal_control.meshless_gpi import Network

    p = sample()
    full = request(PREFIX + "train", {"problem": p})["result"]["weights"]
    original = Network.__init__

    def no_actor(self, *args, **kwargs):
        assert not kwargs.get("actor") and (len(args) < 4 or not args[3])
        original(self, *args, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(Network, "__init__", no_actor)
        response = request(PREFIX + "train", {"problem": p, "phase": "critic"})
    assert response["error"] is None, response
    trained = response["result"]
    snapshot = trained["critic_snapshot"]
    assert snapshot["critic"] == full["critic"]
    assert snapshot["critic_weights_hash"] == full["critic_weights_hash"]
    assert "diagnostic" not in trained and "weights" not in trained
    assert trained["budget"]["actor_epochs"] == trained["budget"]["trace_points"] == 0
    p["actor_hidden_layers"] = [5]
    p["actor_loss"]["pretrain"]["weights"]["b"] = 0.2
    result = request(PREFIX + "train", {"problem": p, "phase": "actor", "weights": snapshot})
    assert result["error"] is None, result
    assert result["result"]["weights"]["critic_weights_hash"] == snapshot["critic_weights_hash"]
    assert result["result"]["budget"]["critic_epochs"] == 0


def test_phase12_stage_prepare_rejections_and_ctrlab_roundtrip():
    from control_lab.io.meshless import export_meshless_ctrlab, load_meshless_ctrlab

    p = sample()
    prep_critic = request(PREFIX + "prepare", {"problem": p, "phase": "critic"})
    assert prep_critic["error"] is None, prep_critic
    assert prep_critic["result"]["budget"]["actor_epochs"] == 0
    assert prep_critic["result"]["budget"]["trace_points"] == 0
    assert prep_critic["result"]["budget"]["critic_epochs"] == p["training"]["updates"]

    prep_actor = request(PREFIX + "prepare", {"problem": p, "phase": "actor"})
    assert prep_actor["error"] is None, prep_actor
    assert prep_actor["result"]["budget"]["critic_epochs"] == 0
    assert prep_actor["result"]["budget"]["refit"] is True
    assert prep_actor["result"]["budget"]["actor_epochs"] == 1

    # Invalid phase combinations fail closed.
    assert (
        request(PREFIX + "train", {"problem": p, "phase": "actor"})["error"]["code"]
        == "VALIDATION_ERROR"
    )
    critic_snap = request(PREFIX + "train", {"problem": p, "phase": "critic"})["result"][
        "critic_snapshot"
    ]
    assert (
        request(PREFIX + "train", {"problem": p, "phase": "critic", "weights": critic_snap})[
            "error"
        ]["code"]
        == "VALIDATION_ERROR"
    )
    legacy_prob = problem()
    assert (
        request(PREFIX + "prepare", {"problem": legacy_prob, "phase": "critic"})["error"]["code"]
        == "VALIDATION_ERROR"
    )

    # Complete two-stage assay roundtrips through .ctrlab without inventing weights or retraining.
    complete = request(
        PREFIX + "train", {"problem": p, "phase": "actor", "weights": critic_snap}
    )["result"]
    archive = export_meshless_ctrlab(complete["workspace_snapshot"])
    reopened = load_meshless_ctrlab(archive)
    assert reopened["snapshot"]["critic_weights_hash"] == critic_snap["critic_weights_hash"]
    assert reopened["snapshot"]["weights_hash"] == complete["weights_hash"]
    assert reopened["diagnostic"]["status"] == complete["diagnostic"]["status"]

    # Legacy config-only archive does not invent actor weights.
    legacy_archive = export_meshless_ctrlab({"problem": legacy_prob})
    reopened_legacy = load_meshless_ctrlab(legacy_archive)
    assert reopened_legacy["snapshot"] is None
    assert reopened_legacy["diagnostic"]["status"] == "pending"

