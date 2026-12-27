"""RVT02 prospective CPU reference tests, no native execution claims."""

import base64
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic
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
    TOL64,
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

# Accepted historical FP64 coefficient packs for nonzero seeds only.
# Recovered from canonical CPU and verified against pre-existing SHA above.
_Q01_PACKED = {
    9: (
        "1xJNlpaz2r9xTOjhkZrSv3PeScBtN8k/XS10yHojpD8r7bYnocKUv/q49z8yLrk/efHsv+CCsz+y14zIzl3Rv9D0Rv6YisK/"
        "/yDwGOawwb+tta7qh6PFv6qRLK5HheE/vndiCdJPyr+G/LV0Y0bVP0gW8+NkL7a/11ueHKEz3r89/c4039ewvzPgPirH2eI/"
        "wdOjWX9yqD9wuQh54BbDv8vtgLdCVNO/tzOkTRk9yj+zPY4CqanIvx6DhWyrfbc/3eZj1SyWu79FL0JUmrvKP89gD6wx/eQ/"
        "qbavqX0Syb8Vpiyk8HjPv5xQi52+drw/Qo81H0Zyxj8SlwlHq9PQP6vuTjOyVcY/QVMft67psb8bXiu7z8DfP+b4C62Iaba/"
        "epWAZ1bC4j/Fx3QIxdKqvyzcyPWNqN2/+Kc1UIZ80T8cMO0XaBHXP6ZdyToh262/ppt1g0Qlzj8cyEzrnkflP9L+DJGNiqY/"
        "TXu+Qg2Kyb9qjvSj8v+4P5yI0jsh+MS/OD00/pPVzz/Mamg5gv3hvx0HlfQjZOG/cDkYYgRCyj9BpAprjoDmv/YfbBFSksM/"
        "r9U17QIflD+2/gf0jMGzP36w5aABhOO/qSaFWw8V2j9ptwHcCEusv8gxdC7Lnti/1NRDwm80sj+LLq1OJ/XhP5505enPVKw/"
        "0xsYGk9+v7/8PA+JLj7QPzmNClWy2uE/UFCIVTSdyr/u5bsXpDm7vzEqaxHghMC/wVG+3y5q0z/95/9rEybbv7Hy1V2GHM+/"
        "C01ibcUfxr9bxZPs9zbbP2wzeGtq9MG/GshjWbtiyL/NtVsVThnYP7IJ7ryVwMg/AU9fV9pM4L8MzmXV7IrHP7c6Tq4L9sY/"
        "qQoFstaEcj+LM2BROFN2v3DDj5M/eNq/8iKMS1bAv7+p2Is/YGC+P19U2kw9OdI/CjbzQad11D+lmcufP7TRP5zyV6vtdsk/"
        "2pUncPEvs7/e/sUuEPHGP9QWsB5gfrS/WG2Znn7dvL9eFZxdg/y6v6SiaEBIw3Q/RotNxXxVp78OIRQuBoW0vzCX4TlIutO/"
        "qJOy/BQotL9NBwFWGQu5P6VRINJ+XK6/He2TrMT7wr9CoxjH1mOTvx1QvUzikra/Vzdgqekg3D9P+Wxf6J21v8u2zMiGHMa/"
        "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"
    ),
    17: (
        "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"
    ),
    7: (
        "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"
    ),
    23: (
        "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"
    ),
    41: (
        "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"
    ),
}

_Q01_EVALUATIONS = {0: 469422, 9: 470658, 17: 470781, 7: 469887, 23: 469926, 41: 470658}


def historical_q01_critic(seed):
    if seed == 0:
        path = Path(__file__).resolve().parents[1] / "f1" / "rva_historical_fixture.py"
        spec = importlib.util.spec_from_file_location("q01_critic_historical", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _, data, _ = module.historical()
    else:
        data = base64.b64decode(_Q01_PACKED[seed], validate=True)
    flat = np.frombuffer(data, dtype="<f8")
    assert flat.size == 323 and np.isfinite(flat).all()
    shapes = ((6, 14), (14,), (14, 14), (14,), (14, 1), (1,))
    offset = 0
    params = []
    for shape in shapes:
        n = int(np.prod(shape))
        params.append(flat[offset : offset + n].reshape(shape))
        offset += n
    assert offset == flat.size
    # The original historical cryptographic equality is mandatory for the
    # fixture, not for the result of an arbitrary current CPU/BLAS kernel.
    assert frozen_critic(params)[1] == Q01_CHECKPOINTS[seed]
    return tuple(params)


def assert_fresh_q01_critic(seed, observed, observed_sha):
    pinned = historical_q01_critic(seed)
    assert frozen_critic(observed)[1] == observed_sha
    assert len(observed) == len(pinned)
    for actual, expected in zip(observed, pinned, strict=True):
        assert actual.dtype == expected.dtype == np.dtype("<f8")
        np.testing.assert_allclose(actual, expected, **TOL64)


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
            assert prod["stop_reason"] == "epoch_limit"
            assert prod["evaluations"] == _Q01_EVALUATIONS[seed]
            assert prod["teacher_rows"][-1]["frozen_hash"] == prod["checkpoint_sha"]
            assert_fresh_q01_critic(seed, prod["params"], prod["checkpoint_sha"])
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


def test_q01_historical_checkpoint_bytes():
    for seed in Q01_CHECKPOINTS:
        assert frozen_critic(historical_q01_critic(seed))[1] == Q01_CHECKPOINTS[seed]
