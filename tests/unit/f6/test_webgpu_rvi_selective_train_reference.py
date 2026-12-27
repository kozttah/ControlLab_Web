"""RVT02 prospective CPU reference tests, no native execution claims."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.webgpu_rvi_reference import (
    regression_gradient,
    reference_model,
    train_reference,
)
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
    masked_evaluate,
)
from control_lab.optimization.optimal_control.webgpu_rvi_selective_train_reference import (
    C,
    FINAL_SEEDS,
    N,
    PILOT_SEEDS,
    canonical,
    digest,
    matched_oracles,
    production_reference,
    quality_reference,
    reference_inputs,
    replay_checkpoint,
    roster_identity,
    sha_bytes,
    teacher_oracles,
    train_selective_reference,
)


def fixture_module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


legacy = fixture_module("test_webgpu_rvi_reference")
quality = fixture_module("test_webgpu_rvi_quality_reference")

# Historical accepted production checkpoints; CPU same-runtime identity, not
# a bitwise requirement between CPU and independently trained FP32/GPU.
Q01_CHECKPOINTS = {
    0: "860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6",
    9: "b9d16f29d436c03e98fda29c2b1b5c59a52a4dd5be658c5c46dabc8458aae6eb",
    17: "953723a91a6c840d841d3369984c1b45e4ac8b9e4f834e5229f581f6213b667b",
    7: "03befea8af8a14a23b88ed3900b60ad691189f60827b7605117da7a7b251c441",
    23: "556be8499d54e5be08287eb79ff0a0bda6725596dce05b02d4126784d64ffe59",
    41: "367255ab882f1d94ef963901417ee84eecbe0d6fcca4b3a81bd03f15fda1e5b8",
}


def test_frozen_roster_identity_before_numerics():
    # Pure metadata gate only; no training/evaluation of heldout here.
    # Catch mistyped typed hash before consuming any expensive experiment.
    for profile in ("ring", "vant"):
        for seed in PILOT_SEEDS:
            rec = roster_identity(legacy.fixture(profile, seed))
            assert (rec["profile"], rec["seed"], rec["updates"]) == (profile, seed, 2)
            assert len(rec["typed_hash"]) == 64
    for seed in (*PILOT_SEEDS, *FINAL_SEEDS):
        problem, expected_raw_hash = quality.quality_fixture(seed, final=seed in FINAL_SEEDS)
        rec = roster_identity(problem)
        assert (rec["profile"], rec["seed"], rec["updates"], rec["graph_nodes"]) == (
            "q01",
            seed,
            40,
            90,
        )
        assert len(rec["typed_hash"]) == len(expected_raw_hash) == 64


def emit(report):
    print(json.dumps(report, allow_nan=False, separators=(",", ":")), flush=True)


def maxabs(a):
    return float(np.max(np.abs(a), initial=0))


def p95(a):
    a = np.sort(a)
    return float(a[int(np.ceil(len(a) * 0.95)) - 1]) if len(a) else 0.0


def check_pack(a, b, *, dtype):
    assert len(a) == len(b) == 6
    for x, y in zip(a, b, strict=True):
        assert x.dtype == y.dtype == dtype and np.isfinite(x).all() and np.isfinite(y).all()
        np.testing.assert_array_equal(x, y)


def metadata_cpu(problem, params, states, a):
    """Independent sign/threshold census of CPU-selected initial commands.

    No GPU DS values here. Natural ambiguity is a failure rather than a hidden
    substitution of a direction; exact-zero analytic witness tested in P01.
    """
    nominal = np.asarray(problem.nominal_action, dtype=np.float32)
    initial = np.asarray([nominal, [-1, 0], [1, 0], [0, -1], [0, 1]], np.float32)
    ordinals = a["initial_winners"]
    good = ordinals >= 0
    selected = initial[ordinals[good]]
    m = reference_model(problem, params, np.float32)
    raw = reference_model(problem, tuple(p.astype(np.float64) for p in params), np.float64)
    q = masked_evaluate(m, states[good], selected)
    true = masked_evaluate(raw, states[good].astype(np.float64), selected.astype(np.float64))
    assert q["valid"].all() and true["valid"].all()
    np.testing.assert_array_equal(q["terminal"], true["terminal"])
    nonterminal = ~q["terminal"]
    guard = nonterminal & (q["kink"] <= np.float32(1e-4))
    hi = np.column_stack((q["hidden_h"], q["hidden_k"]))
    ref = np.column_stack((true["hidden_h"], true["hidden_k"]))
    disagrees = ((hi > 0) != (ref > 0)).any(1) & nonterminal
    assert not disagrees[~guard].any(), "CPU natural sign false negative"
    # Do not label arbitrary near-zero preactivation analytically zero.
    assert np.all(np.abs(ref[guard]) > 1e-9), "CPU natural numerically_uncertain"
    assert int(guard.sum()) == a["diagnostics"]["guards"]
    assert int(disagrees.sum()) == a["diagnostics"]["sign_disagreement"]
    return dict(
        guard=int(guard.sum()), signs=int(disagrees.sum()), nonterminal=int(nonterminal.sum())
    )


def boundary(problem, params, states):
    oracles = teacher_oracles(problem, params, states)
    a = oracles["A"]
    v = a["admissible"]
    assert v.any()
    assert a["diagnostics"]["false_negative"] == 0
    assert np.max(np.abs(a["actions"][v])) <= 1
    matched = matched_oracles(problem, params, states[v], a["actions"][v])
    out = {
        "origins": len(states),
        "evaluations": a["evaluations"],
        **metadata_cpu(problem, params, states, a),
    }
    ordinary = matched["fp32"]
    for label in ("fp32", "raw64", "represented64"):
        ref, q = oracles[label], matched[label]
        np.testing.assert_array_equal(ref["admissible"], v)
        assert q["valid"].all()
        np.testing.assert_array_equal(q["terminal"], a["terminal"][v])
        err = maxabs(a["scores"][v] - q["value"])
        endpoint = maxabs(ordinary["y"] - q["y"])
        smooth = (
            np.minimum.reduce(
                [ordinary["dm"], ordinary["tm"], ordinary["kink"], q["dm"], q["tm"], q["kink"]]
            )
            > 1e-4
        )
        g = np.column_stack((q["dx"], q["du"]))[smooth]
        error = np.column_stack((ordinary["dx"], ordinary["du"]))[smooth] - g
        rel = p95(np.linalg.norm(error, axis=1) / np.maximum(1e-3, np.linalg.norm(g, axis=1)))
        regret = np.maximum(0, q["value"] - ref["scores"][v])  # all valid, no kink exclusion
        assert (
            max(err, endpoint, maxabs(error), rel, maxabs(regret)) <= 1e-4 and p95(regret) <= 1e-5
        )
        out[label] = dict(
            score=err,
            endpoint=endpoint,
            grad=maxabs(error),
            rel95=rel,
            regret=maxabs(regret),
            regret95=p95(regret),
        )
    return out


@pytest.mark.parametrize("profile", ["ring", "vant"])
@pytest.mark.parametrize("seed", PILOT_SEEDS)
def test_legacy_reference_exact(profile, seed):
    p = legacy.fixture(profile, seed)
    inputs = reference_inputs(p)
    assert inputs["identity"]["updates"] == 2
    # Independent actual production FP64, matched audit across all five teachers.
    prod = production_reference(p)
    assert prod["actual_updates"] == 2 and prod["clock"] == (48 if profile == "ring" else 26)
    for dt in (np.float32, np.float64):
        old = train_reference(p, dt)
        new = train_selective_reference(p, dt)
        assert new["actual_updates"] == 2 and new["clock"] == old["clock"] == prod["clock"]
        assert new["stop_reason"] == old["stop_reason"] == "epoch_limit"
        for name in ("params", "moments", "variances"):
            check_pack(new[name], old[name], dtype=dt)
        for a, b in zip(new["updates"], old["updates"], strict=True):
            np.testing.assert_array_equal(a["permutation"], b["permutation"])
            assert a["clock"] == b["clock"]
            for label in ("train", "validation"):
                for key in ("actions", "scores", "gradients", "admissible", "terminal"):
                    np.testing.assert_array_equal(a[label][key], b[label][key])
                assert a[label]["evaluations"] == b[label]["evaluations"]
            for key in ("frozen", "params", "moments", "variances"):
                check_pack(a[key], b[key], dtype=dt)
        for key in ("actions", "scores", "gradients", "admissible", "terminal"):
            np.testing.assert_array_equal(new["final"][key], old["final"][key])
        assert len(new["summaries"]) == 2
        assert new["final_validation"]["active"] > 0
        if dt is np.float32:
            f32 = new
    splits = inputs["split32"]
    # Original six cells, exact five boundaries; fresh final train.
    census = []
    for cp in f32["updates"]:
        census.extend(boundary(p, cp["frozen"], splits[k]) for k in ("train", "validation"))
        replay = replay_checkpoint(
            p,
            splits["train"],
            cp["frozen"],
            cp["prior_moments"],
            cp["prior_variances"],
            cp["prior_clock"],
            cp["train"]["scores"],
            cp["train"]["admissible"],
            cp["permutation"],
        )
        for name in ("params", "moments", "variances"):
            check_pack(replay[name], cp[name], dtype=np.float32)
        assert replay["clock"] == cp["clock"]
    census.append(boundary(p, f32["params"], splits["train"]))
    assert 2 * (N // C + 1) + N // C == 20
    q = quality_reference(p, {"fp64": prod["params"], "candidate": f32["params"]})
    assert q["status"] == "ND" and q["reason"] == (
        "trivial_zero" if profile == "ring" else "reference_ineligible"
    )
    assert all(len(rows) == 8 for rows in q["arms"].values())
    emit(
        dict(
            profile=profile,
            seed=seed,
            inputs=inputs["identity"],
            production_checkpoint=prod["checkpoint_sha"],
            clock=prod["clock"],
            evaluations=prod["evaluations"],
            census=census,
            quality=q,
        )
    )


def test_invalid_roster_and_replay():
    p = legacy.fixture("ring", 0)
    raw = p.to_dict()
    raw["training"]["updates"] = 40
    with pytest.raises(ValidationError, match="unfrozen typed roster"):
        roster_identity(MeshlessProblem.from_dict(raw))
    with pytest.raises(ValidationError, match="raw/typed identity"):
        reference_inputs(p, raw=raw)
    inp = reference_inputs(p)
    a = inp["initial32"]
    z = tuple(np.zeros_like(i) for i in a)
    x = inp["split32"]["train"]
    y = np.ones(N, np.float32)
    valid = np.arange(N) < 500
    for invalid in (np.zeros(500, np.int32), np.arange(499), np.arange(500, dtype=np.float32)):
        with pytest.raises(ValidationError, match="permutation"):
            replay_checkpoint(p, x, a, z, z, 0, y, valid, invalid)
    with pytest.raises(ValidationError, match="oracle mode"):
        train_selective_reference(p, np.float64, mode="A")


def test_q01_prospective_full_reference():
    # CPU base trajectories all six, stage order pilot before any heldout.
    # A sampled diagnostic boundaries are fixed prospectively: 0,39,final,
    # each first two train/validation, final train. Native F9 gate checks
    # every actual GPU boundary, never extrapolates from these samples.
    for seeds, final in ((PILOT_SEEDS, False), (FINAL_SEEDS, True)):
        for seed in seeds:
            p, raw_sha = quality.quality_fixture(seed, final=final)
            prod = production_reference(p)
            assert prod["actual_updates"] == 40 and prod["clock"] == 960
            assert len(prod["teacher_rows"]) == 81 and 40 * 7 + 6 == 286
            assert prod["checkpoint_sha"] == Q01_CHECKPOINTS[seed]
            a = train_selective_reference(p, np.float64)
            b = train_selective_reference(p, np.float32)
            assert all(
                r["actual_updates"] == 40
                and r["clock"] == 960
                and r["stop_reason"] == "epoch_limit"
                and len(r["summaries"]) == 40
                for r in (a, b)
            )
            inp = reference_inputs(p)
            census = []
            for ordinal in (0, 39):
                cp = b["updates"][ordinal]
                census.extend(
                    boundary(p, cp["frozen"], inp["split32"][k]) for k in ("train", "validation")
                )
                replay = replay_checkpoint(
                    p,
                    inp["split32"]["train"],
                    cp["frozen"],
                    cp["prior_moments"],
                    cp["prior_variances"],
                    cp["prior_clock"],
                    cp["train"]["scores"],
                    cp["train"]["admissible"],
                    cp["permutation"],
                )
                for name in ("params", "moments", "variances"):
                    check_pack(replay[name], cp[name], dtype=np.float32)
                assert replay["clock"] == cp["clock"]
            census.append(boundary(p, b["params"], inp["split32"]["train"]))
            # Actual production FP64 remains the primary already accepted ref.
            # Independent FP64 must recover its quality; FP32 is a diagnostic
            # full training arm (no threshold modified on a different trajectory).
            q = quality_reference(
                p, {"fp64": prod["params"], "candidate": a["params"], "fp32": b["params"]}
            )
            assert q["eligible"] and q["status"] == "accepted"
            assert all(r["reason"] == "domain_exit" and not r["reached"] for r in q["arms"]["zero"])
            assert all(len(rows) == (8 if final else 4) for rows in q["arms"].values())
            emit(
                dict(
                    profile="q01",
                    seed=seed,
                    phase="final" if final else "pilot",
                    raw_fixture_sha=raw_sha,
                    inputs=inp["identity"],
                    production_checkpoint=prod["checkpoint_sha"],
                    actual_updates=prod["actual_updates"],
                    clocks=prod["clock"],
                    teacher_evaluations=prod["evaluations"],
                    oracle_evaluations64=a["evaluations"],
                    oracle_evaluations32=b["evaluations"],
                    oracle_hashes={
                        name: digest(r["params"]) for name, r in (("fp64", a), ("fp32", b))
                    },
                    production_history_sha=sha_bytes(canonical(prod["history"])),
                    oracle_summary64=a["summaries"],
                    oracle_summary32=b["summaries"],
                    oracle_final_residual64=a["final_validation"],
                    oracle_final_residual32=b["final_validation"],
                    full_drift64=max(
                        maxabs(x - y) for x, y in zip(a["params"], prod["params"], strict=True)
                    ),
                    full_drift32=max(
                        maxabs(x - y) for x, y in zip(b["params"], prod["params"], strict=True)
                    ),
                    census=census,
                    quality=q,
                )
            )


def test_regression_relu_zero_and_fd():
    # Explicit adversarial ReLU-zero with nonzero downstream coefficients.
    params = tuple(
        np.zeros(s, np.float64) for s in ((6, 14), (14,), (14, 14), (14,), (14, 1), (1,))
    )
    params[2][0, 0] = 1
    params[4][0, 0] = 1
    x = np.zeros((2, 6), np.float64)
    target = np.array([0.1, 0.2], np.float64)
    g = regression_gradient(x, target, params)
    assert (
        np.count_nonzero(g[0])
        == np.count_nonzero(g[1])
        == np.count_nonzero(g[2])
        == np.count_nonzero(g[3])
        == 0
    )
    assert g[-1][0] > 0
    # Smooth deterministic minibatch finite differences, fixed tiny perturb.
    from control_lab.optimization.optimal_control.webgpu_rvi_reference import _forward

    params[1][:] = 0.5
    params[3][:] = 0.4
    h = 1e-6
    g = regression_gradient(x, target, params)
    for k, i in ((1, 0), (2, 0), (3, 0), (4, 0), (5, 0)):
        p = tuple(a.copy() for a in params)
        m = tuple(a.copy() for a in params)
        p[k].flat[i] += h
        m[k].flat[i] -= h
        fd = (
            np.mean((_forward(x, p)[0][:, 0] - target) ** 2)
            - np.mean((_forward(x, m)[0][:, 0] - target) ** 2)
        ) / (2 * h)
        assert abs(fd - g[k].flat[i]) <= 1e-5 + 1e-4 * abs(g[k].flat[i])
