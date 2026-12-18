"""Contract tests for Phase 10 actor objective, defaults and critic identity."""

from dataclasses import asdict

import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.io.meshless import export_meshless_ctrlab, load_meshless_ctrlab
from tests.unit.f1.test_meshless_contract import example


def vi(**changes):
    return {**example(), "training_method": "harmonic_vi", **changes}


def test_profile_defaults_and_native_archive():
    p = MeshlessProblem.from_dict(vi())
    assert p.training.updates == 160 and p.training.warmup == 0
    a = p.actor_loss
    assert (a.pretrain.epochs, a.refinement.epochs, a.horizon, a.sigma) == (80, 100, 16, 0.12)
    assert asdict(a.pretrain.weights) == dict(r=1, b=0.5, c=0, d=0, e=0)
    assert asdict(a.refinement.weights) == dict(r=1, b=0.5, c=0, d=0.5, e=0)
    saved = load_meshless_ctrlab(export_meshless_ctrlab({"problem": p.to_dict()}))
    restored = MeshlessProblem.from_dict(saved["problem"])
    assert restored == p
    assert restored.synthesis_hash == p.synthesis_hash


def test_suggestions_follow_cost_but_preserve_explicit_weights_and_refit_identity():
    custom = vi(actor_loss={"pretrain": {"epochs": 9, "weights": {"e": 0.4}}})
    p = MeshlessProblem.from_dict(custom)
    assert p.actor_loss.pretrain.weights.e == 0.4
    assert p.actor_loss.pretrain.weights.r == 0
    q = MeshlessProblem.from_dict(
        vi(actor_hidden_layers=[7], actor_loss={"refinement": {"epochs": 7}})
    )
    assert p.synthesis_hash != q.synthesis_hash
    assert p.critic_config_hash == q.critic_config_hash
    qcost = {
        "constant": 1,
        "q": [[float(i == j) for j in range(6)] for i in range(6)],
        "r": [[1]],
        "state_reference": [0] * 6,
        "action_reference": [0],
    }
    quadratic = MeshlessProblem.from_dict(vi(cost=qcost))
    assert quadratic.critic_config_hash != p.critic_config_hash
    assert quadratic.actor_loss.refinement.weights.d == 50
    changed_to_quad = MeshlessProblem.from_dict({**p.to_dict(), "cost": qcost})
    assert changed_to_quad.actor_loss == p.actor_loss


@pytest.mark.parametrize(
    "bad",
    [
        {"pretrain": {"epochs": 0}, "refinement": {"epochs": 0}},
        {"pretrain": {"weights": {}}},
        {"pretrain": {"weights": {"r": -1}}},
        {"pretrain": {"weights": {"r": float("nan")}}},
        {"refinement": {"epochs": 257}},
        {"refinement": {"weights": {"x": 1}}},
        {"horizon": 0},
        {"horizon": 65},
        {"horizon": False},
        {"sigma": 0},
    ],
)
def test_validation_rejects_invalid_loss(bad):
    with pytest.raises(ValidationError):
        MeshlessProblem.from_dict(vi(actor_loss=bad))


def test_legacy_does_not_acquire_vi_fields():
    p = MeshlessProblem.from_dict(example())
    assert p.actor_loss is None and p.critic_config_hash is None
    assert "actor_loss" not in p.to_dict()
    with pytest.raises(ValidationError):
        MeshlessProblem.from_dict({**example(), "actor_loss": {}})
