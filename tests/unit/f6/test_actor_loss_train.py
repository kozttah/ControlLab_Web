from types import SimpleNamespace

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.meshless_gpi import (
    diagnose_meshless_actor,
    meshless_actor,
    train_meshless_gpi,
)


def test_compound_harmonic_vi_stays_actor_only_at_inference():
    n = 6
    p = MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "states": [dict(name=f"x{i}", lower=-1, upper=1) for i in range(n)],
            "actions": [dict(name="u", lower=-1, upper=1)],
            "dynamics": ["u", *["0"] * (n - 1)],
            "target": {"lower": [-0.2] * n, "upper": [0.2] * n},
            "dt": 0.1,
            "actor_hidden_layers": [3],
            "critic_hidden_layers": [3],
            "training": dict(points=80, validation_points=8, updates=2, warmup=0, batch_size=32),
            "test_battery": dict(
                initial_states=[[0.3] * n, [-0.3] * n], arrival_timeout=0.2, post_contact_window=0.1
            ),
        }
    )

    class Composite:
        training_method = "harmonic_vi"
        actor_loss = SimpleNamespace(
            pretrain=SimpleNamespace(epochs=1, weights={"r": 1, "b": 0.5, "c": 0.5}),
            refinement=SimpleNamespace(epochs=1, weights={"r": 1, "b": 0.5, "d": 0.5, "e": 0.5}),
            horizon=2,
            sigma=0.12,
        )

        def __getattr__(self, name):
            return getattr(p, name)

    result = train_meshless_gpi(Composite())
    assert result["status"] == "completed"
    assert [row["phase"] for row in result["history"]] == ["pretrain", "refinement"]
    hashes = {row["critic_hash"] for row in result["history"]}
    assert hashes == {result["validation"]["critic_hash"]}
    assert np.isfinite(result["history"][-1]["e_return_mean"])
    assert set(result["history"][1]["terms"]) == {"R", "B", "D", "E"}
    replay = diagnose_meshless_actor(p, meshless_actor(p, result["actor"]))
    assert replay["runs"] == result["diagnostic"]["runs"]

    from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi

    refit = train_harmonic_vi(Composite(), critic_weights=result["critic"])
    assert refit["critic"] == result["critic"]
    assert refit["vi_history"][0]["stop_reason"] == "reused_critic"
    assert refit["validation"]["critic_hash"] == result["validation"]["critic_hash"]


@pytest.mark.parametrize("use_gn", [True, False])
def test_vi_gn_physical_action_roundtrip_on_asymmetric_box(monkeypatch, use_gn):
    from control_lab.optimization.optimal_control import actor_loss_train as train

    n = 6
    p = MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "states": [dict(name=f"x{i}", lower=-1, upper=1) for i in range(n)],
            "actions": [dict(name="u", lower=2, upper=6)],
            "dynamics": ["0"] * n,
            "target": {"lower": [-0.2] * n, "upper": [0.2] * n},
            "dt": 0.1,
            "actor_hidden_layers": [3],
            "critic_hidden_layers": [3],
            "use_gauss_newton": use_gn,
            "training": dict(points=80, validation_points=8, updates=1, warmup=0, batch_size=32),
            "test_battery": dict(
                initial_states=[[0.3] * n, [-0.3] * n], arrival_timeout=0.2, post_contact_window=0.1
            ),
        }
    )
    calls = []

    class Composite:
        actor_loss = SimpleNamespace(
            pretrain=SimpleNamespace(epochs=1, weights={"r": 1}),
            refinement=SimpleNamespace(epochs=0, weights={}),
            horizon=2,
            sigma=0.12,
        )

        def __getattr__(self, name):
            return getattr(p, name)

    def greedy(lo, hi, u, *args, **kwargs):
        assert use_gn
        assert lo[0] == 2 and hi[0] == 6 and lo[0] <= u[0] <= hi[0]
        calls.append(u[0])
        return SimpleNamespace(action=np.array([3.0]))

    original = train.vi_targets

    def trace(states, lo, hi, nominal, params, make_obj, **kwargs):
        seen = []

        def factory(snapshot):
            score = make_obj(snapshot)

            def record(x, u):
                seen.append(u[0])
                return score(x, u)

            return record

        targets = original(states, lo, hi, nominal, params, factory, **kwargs)
        assert 4.0 in seen
        assert (3.0 in seen) == use_gn
        return targets

    monkeypatch.setattr(train, "greedy_action", greedy)
    monkeypatch.setattr(train, "vi_targets", trace)
    result = train.train_harmonic_vi(Composite())
    assert result["status"] == "completed"
    assert bool(calls) == use_gn


def test_harmonic_vi_critic_only_and_frozen_actor_stage_match_combined():
    from control_lab.diagnostics import CancelledError
    from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi

    n = 6
    p = MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "training_method": "harmonic_vi",
            "states": [dict(name=f"x{i}", lower=-1, upper=1) for i in range(n)],
            "actions": [dict(name="u", lower=-1, upper=1)],
            "dynamics": ["-x0+u", *[f"-x{i}" for i in range(1, n)]],
            "target": {"lower": [-0.2] * n, "upper": [0.2] * n},
            "dt": 0.1,
            "actor_hidden_layers": [3],
            "critic_hidden_layers": [3],
            "training": dict(
                points=80, validation_points=8, updates=2, warmup=0, batch_size=32, seed=11
            ),
            "actor_loss": {
                "pretrain": {"epochs": 1, "weights": {"r": 1.0, "b": 0.5}},
                "refinement": {"epochs": 0},
                "horizon": 2,
            },
            "test_battery": dict(
                initial_states=[[0.3] * n, [-0.3] * n], arrival_timeout=0.3, post_contact_window=0.1
            ),
        }
    )

    combined = train_harmonic_vi(p)
    critic_only = train_harmonic_vi(p, critic_only=True)
    assert "actor" not in critic_only and "diagnostic" not in critic_only
    assert critic_only["critic"] == combined["critic"]
    assert critic_only["vi_history"] == combined["vi_history"]
    assert critic_only["validation"]["vi_evaluations"] > 0

    staged = train_harmonic_vi(p, critic_weights=critic_only["critic"])
    assert staged["status"] == "completed"
    assert staged["vi_history"][0]["stop_reason"] == "reused_critic"
    assert staged["critic"] == critic_only["critic"]
    assert staged["actor"] == combined["actor"]
    assert staged["diagnostic"]["runs"] == combined["diagnostic"]["runs"]

    with pytest.raises(CancelledError):
        train_harmonic_vi(p, critic_only=True, cancelled=lambda: True)
    cancelled_actor = train_harmonic_vi(
        p, critic_weights=critic_only["critic"], cancelled=lambda: True
    )
    assert cancelled_actor["status"] == "cancelled"
    assert cancelled_actor["diagnostic"]["status"] == "incomplete"
    assert cancelled_actor["diagnostic"]["executed"] == 0

