import importlib.util
import itertools
import time
import json
import hashlib
from pathlib import Path
from unittest.mock import patch
import math

import numpy as np
from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.meshless_gpi import Network, _diagnose_meshless
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic

s = importlib.util.spec_from_file_location(
    "fix", Path(__file__).with_name("test_webgpu_rvi_reference.py")
)
f = importlib.util.module_from_spec(s)
s.loader.exec_module(f)
raw = json.loads(json.dumps(f.VANT))
raw["states"] = [dict(name=f"x{i}", lower=-1, upper=1) for i in range(6)]
raw["actions"] = [dict(name=f"u{i}", lower=-1, upper=1) for i in range(2)]
raw["dynamics"] = [
    f"-0.9*x{i}+0.65*x{(i + 2) % 6}+0.65*x{(i - 2) % 6}+0.10*x{(i + 1) % 6}+0.10*x{(i - 1) % 6}+0.05*sin(x{(i + 3) % 6})+0.8*u{i % 2}-0.1*u{(i + 1) % 2}"
    for i in range(6)
]
raw["target"] = dict(lower=[-0.3] * 6, upper=[0.3] * 6)
raw["training"].update(
    points=1536, validation_points=96, batch_size=64, block_size=5, warmup=0, updates=40
)
perturb = np.array([-0.03, 0.02, 0.01, -0.04, 0.02, 0.02])
pilot = [
    tuple(np.tile([0.5 * s, 0.5 * t], 3) + perturb) for s, t in itertools.product([-1, 1], repeat=2)
]
raw["test_battery"].update(initial_states=pilot, action_selection="enumeration", action_points=3)


PILOT_SEEDS = (0, 9, 17)
FINAL_SEEDS = (7, 23, 41)
DTO_HASHES = {
    0: "2566f71505635c5e0f4eee43a3f7c7b847e89ee7c6206c42711754a8f349f41c",
    9: "03e6daa9848291f874581ba98919368180aa6bea563fed724b328e08b02c8319",
    17: "4682c884f55ac98b57f20f219ffdfa6dfafea0ea14ccc4229c4f03c5faa8f506",
    7: "b46fd6ddf77000fb3f3fc0b4d30c08f62bc4f3249a23ebf76a9c592b8a8fec46",
    23: "d4b0129ab8e439ed7985a220d35f21b944f539f15cbcd7960a633ebedfda98ce",
    41: "edf8a86a27da023e212e06fa5e17bed8d0e1dcfb180785aed13465c9c9cb6899",
}


def sha(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def heldout():
    perturb = np.array([0.04, -0.03, -0.02, 0.01, -0.02, 0.02])
    return [
        tuple(np.tile([0.65 * s, 0.4 * t], 3) + perturb)
        for s, t in itertools.product([-1, 1], repeat=2)
    ]


def quality_fixture(seed, *, final):
    if final and seed not in FINAL_SEEDS or not final and seed not in PILOT_SEEDS:
        raise ValueError("unfrozen Q01 seed")
    dto = json.loads(json.dumps(raw))
    dto["training"]["seed"] = seed
    dto["test_battery"]["initial_states"] = pilot + heldout() if final else pilot
    assert sha(dto) == DTO_HASHES[seed]
    return MeshlessProblem.from_dict(dto), sha(dto)


def split_hash(splits):
    return {
        k: hashlib.sha256(np.asarray(v, dtype="<f8", order="C").tobytes()).hexdigest()
        for k, v in splits.items()
    }


def evaluate_cell(seed, *, final):
    problem, dto_sha = quality_fixture(seed, final=final)
    model = MeshlessModel.from_problem(problem)
    points = model.sample_splits(1536, 96, 1, seed)
    hashes = split_hash(points)
    starts = problem.test_battery.initial_states
    assert len(set(starts)) == len(starts)
    assert not set(starts).intersection(
        map(tuple, np.concatenate([points["train"], points["validation"]]))
    )
    assert problem.dt == 0.18 and problem.substeps == 1 and not problem.use_gauss_newton
    assert problem.cost is None and tuple(problem.nominal_action) == (0, 0)
    assert problem.training_method == "harmonic_vi" and problem.critic_hidden_layers == (14, 14)
    spec = problem.training
    assert (
        spec.points,
        spec.validation_points,
        spec.updates,
        spec.batch_size,
        spec.block_size,
        spec.warmup,
    ) == (1536, 96, 40, 64, 5, 0)
    assert getattr(spec, "vi_tolerance", 0) == 0
    battery = problem.test_battery
    assert (
        battery.action_selection,
        battery.action_points,
        battery.substeps,
        battery.arrival_timeout,
        battery.post_contact_window,
    ) == ("enumeration", 3, 3, 28, 3)
    # Test-only pass-through observation: do not replace the RNG, data, math,
    # return values, operation order or optimizers. Not a production hook.
    adam = Network.apply_gradients
    sample = MeshlessModel.sample_splits
    clocks = []
    actual_splits = []
    model_ids = set()

    def observe_adam(net, grads):
        assert all(a.dtype == np.float64 for a in (*net.params, *net.m, *net.v, *grads))
        prior = net.t
        result = adam(net, grads)
        assert net.t == prior + 1
        assert all(np.isfinite(a).all() for a in (*net.params, *net.m, *net.v))
        clocks.append(net.t)
        model_ids.add(id(net))
        return result

    def observe_sample(obj, *args, **kwargs):
        result = sample(obj, *args, **kwargs)
        actual_splits.append(split_hash(result))
        return result

    start = time.monotonic()
    with (
        patch.object(Network, "apply_gradients", observe_adam),
        patch.object(MeshlessModel, "sample_splits", observe_sample),
    ):
        result = train_harmonic_vi(problem, critic_only=True, engine="python")
    seconds = time.monotonic() - start
    history = result["vi_history"]
    stop = history[-1]["stop_reason"]
    assert stop in ("epoch_limit", "validation_target_tolerance")
    assert 1 <= len(history) <= 40
    actual_updates = len(history) - int(stop == "validation_target_tolerance")
    assert actual_updates > 0
    assert stop != "epoch_limit" or actual_updates == 40
    assert len(model_ids) == 1 and clocks == list(range(1, len(clocks) + 1))
    expected_clock = sum(
        math.ceil((1536 - r["train_unsupported"]) / 64) for r in history[:actual_updates]
    )
    assert len(clocks) == expected_clock
    assert actual_splits == [hashes]
    assert result["engine_report"]["engine_effective"] == "python"
    assert not result["engine_report"]["executed_in_rust"]
    w = result["critic"]
    n = Network(6, 1, np.random.default_rng(0), hidden_layers=(14, 14))
    n.params = [
        np.asarray(a, dtype=np.float64)
        for pair in zip(w["weights"], w["biases"], strict=True)
        for a in pair
    ]
    assert all(np.isfinite(a).all() for a in n.params)
    _, checkpoint = frozen_critic(n.params)
    if stop == "epoch_limit":
        assert checkpoint == history[-1]["final_critic_hash"]
    arms = {}
    for label, actor, critic in (("fp64", None, n), ("zero", lambda _: np.zeros(2), None)):
        diag = _diagnose_meshless(problem, actor, problem.test_battery, critic=critic, model=model)
        rows = []
        assert len(diag["rows"]) == len(starts)
        for i, row in enumerate(diag["rows"]):
            xx, uu = np.array(row["states"]), np.array(row["actions"])
            times = np.asarray(row["times"])
            assert len(xx) == len(times) == len(uu) + 1 and np.isfinite(times).all()
            finite = bool(np.isfinite(xx).all() and np.isfinite(uu).all())
            admissible = (
                finite
                and np.max(abs(xx), initial=0) <= 1
                and np.max(abs(uu), initial=0) <= 1
                and row["stop_reason"] in ("observation_complete", "arrival_timeout")
            )
            rows.append(
                dict(
                    index=i,
                    kind="pilot" if i < 4 else "heldout",
                    reached=bool(row["reached"]),
                    stayed=bool(row["stayed"]),
                    admissible=bool(admissible),
                    finite=finite,
                    arrival=row["arrival_time"],
                    cost=row["arrival_cost"],
                    reason=row["stop_reason"],
                    outside=row["outside_time"],
                    exits=row["exits"],
                    max_distance=row["max_distance"],
                    trajectory_hash=sha({k: row[k] for k in ("states", "actions", "times")}),
                )
            )
        arms[label] = rows

    def good(rows):
        return all(x["reached"] and x["stayed"] and x["admissible"] for x in rows)

    zero = arms["zero"]
    counterfactual = zero[4:] if final else zero
    zero_valid = all(
        x["finite"] and x["reason"] in ("observation_complete", "arrival_timeout", "domain_exit")
        for x in zero
    )
    eligible = good(arms["fp64"]) and zero_valid and not good(counterfactual)
    report = dict(
        seed=seed,
        final=final,
        dto_sha=dto_sha,
        split_sha=hashes,
        checkpoint_sha=checkpoint,
        updates=actual_updates,
        stop=stop,
        adam_clock_observed=len(clocks),
        adam_clock_expected=expected_clock,
        history=history,
        teacher_evaluations=result["validation"]["vi_evaluations"],
        seconds=seconds,
        arms=arms,
        eligible=bool(eligible),
        numpy=np.__version__,
    )
    print(json.dumps(report, allow_nan=False, separators=(",", ":")), flush=True)
    return report


def test_reference_quality_pilot_then_heldout():
    # Fixed order. Do not run any final seed if any prereg pilot is ineligible.
    # All pilot seeds are evaluated even if a preceding trajectory fails.
    first = [evaluate_cell(seed, final=False) for seed in PILOT_SEEDS]
    assert all(r["eligible"] for r in first), "Q01 pilot ineligible; final ND"
    last = [evaluate_cell(seed, final=True) for seed in FINAL_SEEDS]
    assert all(r["eligible"] for r in last), "Q01 final ineligible; no GPU qualification"
