"""RVI01 private CPU diagnostics, no GPU or closed-loop qualification."""

import copy
import json
from pathlib import Path
from dataclasses import replace

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.harmonic_vi import vi_targets
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.webgpu_rvi_reference import (
    SEEDS,
    _choose,
    _forward,
    evaluate,
    initial_parameters,
    reference_model,
    greedy_reference,
    train_reference,
    regression_gradient,
    adam_step,
)

# Exact DTO from existing MP17 VANT fixture, no changed dynamics or box.
VANT = json.loads(r"""{
    "version": "1.0",
    "mode": "meshless",
    "training_method": "harmonic_vi",
    "use_gauss_newton": false,
    "profile": "mobile",
    "states": [
        {
            "name": "ev",
            "lower": -1,
            "upper": 1
        },
        {
            "name": "a",
            "lower": -1,
            "upper": 1
        },
        {
            "name": "q",
            "lower": -1,
            "upper": 1
        },
        {
            "name": "pitch",
            "lower": -1,
            "upper": 1
        },
        {
            "name": "eh",
            "lower": -1,
            "upper": 1
        },
        {
            "name": "rv",
            "lower": -1,
            "upper": 1
        }
    ],
    "actions": [
        {
            "name": "de",
            "lower": -1,
            "upper": 1
        },
        {
            "name": "dp",
            "lower": -1,
            "upper": 1
        }
    ],
    "dynamics": [
        "-0.09*ev+0.65*a-0.039*q-0.981*pitch+0.00975*de+0.5656*dp",
        "-0.64*ev-11*a+5.915*q-1.3325*de+0.2352*dp",
        "-0.24615385*ev-16.769231*a-4.1*q-9.05*de+1.5593846*dp",
        "6.5*q",
        "(18+0.5*rv+ev)*sin(0.1*(pitch-a))/8",
        "0"
    ],
    "dt": 0.18,
    "substeps": 1,
    "cost": null,
    "nominal_action": [
        0,
        0
    ],
    "target": {
        "lower": [
            -0.18,
            -0.27,
            -0.36,
            -0.34,
            -0.14,
            -1
        ],
        "upper": [
            0.18,
            0.27,
            0.36,
            0.34,
            0.14,
            1
        ]
    },
    "critic_hidden_layers": [
        14,
        14
    ],
    "actor_hidden_layers": [
        14,
        14
    ],
    "training": {
        "points": 1536,
        "validation_points": 96,
        "batch_size": 64,
        "block_size": 5,
        "updates": 2,
        "warmup": 0,
        "seed": 0
    },
    "test_battery": {
        "arrival_timeout": 28,
        "post_contact_window": 3,
        "substeps": 3,
        "seed": 1,
        "initial_states": [
            [
                0.4,
                0,
                0,
                0,
                0.3,
                -0.8
            ],
            [
                -0.4,
                0,
                0,
                0,
                -0.3,
                0.8
            ],
            [
                0.35,
                0,
                0,
                0,
                -0.3,
                -0.6
            ],
            [
                -0.35,
                0,
                0,
                0,
                0.3,
                0.6
            ]
        ]
    }
}""")


def fixture(profile, seed):
    p = copy.deepcopy(VANT)
    p["training"]["seed"] = seed
    if profile == "ring":
        p["states"] = [dict(name=f"x{i}", lower=-1, upper=1) for i in range(6)]
        p["actions"] = [dict(name=f"u{i}", lower=-1, upper=1) for i in range(2)]
        p["dynamics"] = [
            f"-0.9*x{i}+0.25*x{(i - 1) % 6}-0.1*x{(i + 1) % 6}+0.05*sin(x{(i + 3) % 6})+0.32*u{i % 2}-0.08*u{(i + 1) % 2}"
            for i in range(6)
        ]
        p["target"] = dict(lower=[-0.3] * 6, upper=[0.3] * 6)
        p["test_battery"]["initial_states"] = [
            [round(0.46 * np.sin((i + 1) * (k + 1)), 8) for i in range(6)] for k in range(4)
        ]
    return MeshlessProblem.from_dict(p)


def _production_targets(problem, model, params, states):
    def obj(frozen):
        net = Network(6, 1, np.random.default_rng(0), hidden_layers=(14, 14))
        net.params = [p.copy() for p in frozen]
        return adjoint_problem_score(problem, model, net, batched=True)

    targets = vi_targets(
        states,
        model.action_lower,
        model.action_upper,
        np.zeros(2),
        params,
        obj,
        evaluation_budget=len(states) * 9,
    )
    return targets, obj(params)


def _audit_stages(problem, params, result):
    # Matched physical origins, candidates and frozen critic; FP64 raw model
    # geometry; no incumbent for the stage-local regret.
    model = reference_model(problem, tuple(p.astype(np.float64) for p in params), np.float64)

    def p95(a):
        a = np.sort(a)
        return a[int(np.ceil(0.95 * len(a))) - 1] if len(a) else 0.0

    for x, u, rows, r in result["traces"]:
        q = evaluate(model, x.astype(np.float64), u.astype(np.float64))
        np.testing.assert_array_equal(r["valid"], q["valid"])
        np.testing.assert_array_equal(r["terminal"], q["terminal"])
        valid = r["valid"]
        assert valid.any()
        score = np.max(np.abs(r["value"][valid] - q["value"][valid]))
        endpoint = np.max(np.abs(r["y"][valid] - q["y"][valid]))
        smooth = valid & (np.minimum(np.minimum(r["dm"], r["tm"]), r["kink"]) > 1e-4)
        assert smooth.any()
        g = np.column_stack((r["dx"], r["du"]))[smooth]
        g64 = np.column_stack((q["dx"], q["du"]))[smooth]
        error = g - g64
        maxgrad = np.max(np.abs(error))
        relative = p95(
            np.linalg.norm(error, axis=1) / np.maximum(1e-3, np.linalg.norm(g64, axis=1))
        )
        regrets = []
        order_changes = 0
        for row in np.unique(rows[valid]):
            idx = np.flatnonzero((rows == row) & valid)
            i = idx[_choose(r["value"][idx], np.ones(len(idx), bool))]
            j = idx[_choose(q["value"][idx], np.ones(len(idx), bool))]
            regrets.append(max(0.0, q["value"][i] - q["value"][j]))
            order_changes += int(i != j)
        assert len(regrets) > 0
        print(
            "stage",
            len(rows),
            int(valid.sum()),
            int(valid.sum() - smooth.sum()),
            "score",
            score,
            "endpoint",
            endpoint,
            "grad",
            maxgrad,
            "relative95",
            relative,
            "regret",
            max(regrets),
            p95(regrets),
            "order_changes",
            order_changes,
        )
        assert max(score, endpoint, maxgrad, relative, max(regrets)) <= 1e-4
        assert p95(regrets) <= 1e-5


@pytest.mark.parametrize("profile", ["ring", "vant"])
@pytest.mark.parametrize("seed", SEEDS)
def test_complete_cpu_reference(profile, seed):
    p = fixture(profile, seed)
    model = MeshlessModel.from_problem(p)
    points = model.sample_splits(1536, 96, 1, seed)
    rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(2)[0])
    network = Network(6, 1, rng, hidden_layers=(14, 14))
    rng32 = np.random.default_rng(np.random.SeedSequence(seed).spawn(2)[0])
    network32 = Network(6, 1, rng32, hidden_layers=(14, 14))
    network32.params = [p.astype(np.float32) for p in network32.params]
    network32.m = [np.zeros_like(p) for p in network32.params]
    network32.v = [np.zeros_like(p) for p in network32.params]
    a = train_reference(p, np.float64)
    b = train_reference(p, np.float32, trace=True)
    assert a["stop_reason"] == b["stop_reason"] == "epoch_limit"
    assert len(a["updates"]) == len(b["updates"]) == 2
    assert a["clock"] == b["clock"] > 0
    for i, (ra, rb) in enumerate(zip(a["updates"], b["updates"], strict=True)):
        for key, states in (("train", points["train"]), ("validation", points["validation"])):
            original, objective = _production_targets(p, model, ra["frozen"], states)
            np.testing.assert_array_equal(ra[key]["admissible"], original.admissible)
            np.testing.assert_allclose(ra[key]["scores"], original.scores, rtol=0, atol=1e-12)
            active64 = original.admissible
            reference64 = reference_model(p, ra["frozen"], np.float64)
            rr = evaluate(reference64, states[active64], original.actions[active64])
            assert rr["valid"].all()
            np.testing.assert_allclose(rr["value"], ra[key]["scores"][active64], atol=1e-12, rtol=0)
            np.testing.assert_allclose(
                rr["dx"], original.state_gradients[active64], atol=1e-10, rtol=1e-8
            )
            endpoint, _, valid_prod, _ = objective.batch.hold(
                states[active64], original.actions[active64]
            )
            assert valid_prod.all()
            np.testing.assert_array_equal(rr["terminal"], objective.batch.target(endpoint))
            np.testing.assert_allclose(rr["y"], endpoint, atol=1e-12, rtol=0)
            diff = np.any(original.actions[active64] != ra[key]["actions"][active64], axis=1)
            equal = ~diff
            np.testing.assert_allclose(
                ra[key]["gradients"][active64][equal],
                original.state_gradients[active64][equal],
                atol=1e-10,
                rtol=1e-8,
            )
            assert original.evaluations == ra[key]["evaluations"]
            print(
                profile,
                seed,
                i,
                key,
                "f64_command_diff",
                int(diff.sum()),
                "fp64_evals",
                original.evaluations,
                "fp32_evals",
                rb[key]["evaluations"],
            )
            np.testing.assert_array_equal(ra[key]["admissible"], rb[key]["admissible"])
            _audit_stages(p, rb["frozen"], rb[key])
            assert np.isfinite(rb[key]["scores"]).all()
            assert np.max(np.abs(ra[key]["scores"] - rb[key]["scores"])) <= 1e-4
            for r in (ra, rb):
                active = r[key]["admissible"]
                assert np.isfinite(r[key]["actions"][active]).all()
                assert np.max(np.abs(r[key]["actions"][active])) <= 1
                assert r[key]["evaluations"] <= r[key]["evaluation_bound"]
        np.testing.assert_array_equal(ra["permutation"], rb["permutation"])
        for k in ("params", "moments", "variances"):
            for f, d in zip(ra[k], rb[k], strict=True):
                assert f.dtype == np.float64 and d.dtype == np.float32
                assert np.isfinite(d).all()
                assert not f.flags.writeable and not d.flags.writeable
        np.testing.assert_allclose(
            np.concatenate([x.ravel() for x in network.params]),
            np.concatenate([x.ravel() for x in ra["frozen"]]),
            atol=1e-10,
            rtol=1e-9,
        )
        mask = ra["train"]["admissible"]
        network.epoch(
            model.normalize_state(points["train"][mask]),
            ra["train"]["scores"][mask, None],
            64,
            rng,
            lambda: False,
        )
        assert network.t == ra["clock"]
        for prod, ref in zip(
            (network.params, network.m, network.v),
            (ra["params"], ra["moments"], ra["variances"]),
            strict=True,
        ):
            for p1, p2 in zip(prod, ref, strict=True):
                np.testing.assert_allclose(p1, p2, atol=1e-10, rtol=1e-8)
        # Independent NumPy Network FP32 regression comparator, given the SAME
        # frozen FP32 teacher targets/indices (do not compare divergent policy
        # targets by pretending that they were independently identical).
        mask32 = rb["train"]["admissible"]
        xx32 = points["train"].astype(np.float32)[mask32]
        fmodel = reference_model(p, rb["frozen"], np.float32)
        xx32 = (xx32 - fmodel["center"]) / fmodel["scale"]
        targets32 = rb["train"]["scores"][mask32]
        order32 = rng32.permutation(len(xx32))
        np.testing.assert_array_equal(order32, rb["permutation"])
        for start in range(0, len(xx32), 64):
            indices = order32[start : start + 64]
            z = xx32[indices]
            target = targets32[indices, None]
            y, act, _ = network32.forward(z)
            reference_y, _ = _forward(z, tuple(network32.params))
            np.testing.assert_allclose(
                np.mean((y - target) ** 2),
                np.mean((reference_y - target) ** 2),
                atol=1e-5,
                rtol=1e-4,
            )
            ref = regression_gradient(z, target[:, 0], tuple(network32.params))
            grad = network32.parameter_gradients(y, act, 2 * (y - target) / y.size)
            for g1, g2 in zip(grad, ref, strict=True):
                np.testing.assert_allclose(g1, g2, atol=1e-5, rtol=1e-4)
            network32.apply_gradients(grad)
        assert network32.t == rb["clock"]
        for prod, ref in zip(
            (network32.params, network32.m, network32.v),
            (rb["params"], rb["moments"], rb["variances"]),
            strict=True,
        ):
            for p1, p2 in zip(prod, ref, strict=True):
                np.testing.assert_allclose(p1, p2, atol=1e-5, rtol=1e-4)
    np.testing.assert_array_equal(a["final"]["admissible"], b["final"]["admissible"])
    assert np.max(np.abs(a["final"]["scores"] - b["final"]["scores"])) <= 1e-4
    _audit_stages(p, b["params"], b["final"])


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_adam_independent_gradient_and_zero_relu(dtype):
    F = np.dtype(dtype).type
    params = tuple(np.zeros(s, dtype=F) for s in ((6, 14), (14,), (14, 14), (14,), (14, 1), (1,)))
    x = np.zeros((3, 6), dtype=F)
    target = np.full(3, F(0.8), dtype=F)
    g = regression_gradient(x, target, params)
    # sigmoid(0)=.5; gradient of mean MSE = 2*(.5-.8)*.25=-.15
    assert all(np.count_nonzero(t) == 0 for t in g[:-1])
    np.testing.assert_allclose(g[-1], [-0.15], rtol=0, atol=1e-7)
    result, m, v, t = adam_step(params, params, params, g, 0)
    assert t == 1
    np.testing.assert_allclose(m[-1], [-0.015], atol=1e-8)
    np.testing.assert_allclose(v[-1], [0.0000225], atol=1e-10)
    assert result[-1][0] == pytest.approx(0.001, abs=1e-9)
    assert params[-1][0] == 0
    r2, m2, v2, t2 = adam_step(result, m, v, g, t)
    assert t2 == 2
    assert r2[-1][0] == pytest.approx(0.002, abs=1e-8)
    assert m2[-1][0] == pytest.approx(-0.0285, abs=1e-8)
    assert v2[-1][0] == pytest.approx(0.0000449775, abs=1e-10)


@pytest.mark.parametrize("profile", ["ring", "vant"])
@pytest.mark.parametrize("stage", ["initial", "descent"])
def test_frozen_score_reference(profile, stage):
    # Frozen independent F9 fixture identities unchanged; do not regenerate.
    path = (
        Path(__file__).resolve().parents[2]
        / "performance"
        / "webgpu_resident_modular"
        / "fixtures"
        / f"wgsl-{profile}-{stage}.json"
    )
    raw = json.loads(path.read_text())
    d = raw["descriptor"]
    model = dict(d["model"])
    for k in (
        "state_lower",
        "state_upper",
        "target_lower",
        "target_upper",
        "scale",
        "center",
        "action_lower",
        "action_upper",
    ):
        model[k] = np.asarray(model[k], dtype=np.float32)
    model["params"] = tuple(np.asarray(a, dtype=np.float32) for a in model["params"])
    got = evaluate(
        model,
        np.asarray(d["states"], dtype=np.float32),
        np.asarray(d["commands"], dtype=np.float32),
    )
    for k in ("value", "dx", "du", "valid", "terminal", "finite", "y"):
        np.testing.assert_array_equal(got[k], np.asarray(raw["reference32"][k], dtype=got[k].dtype))
    # Small analytic finite-difference witness, exclude boundaries and kinks.
    x = np.asarray(d["states"], dtype=np.float64)
    u = np.asarray(d["commands"], dtype=np.float64)
    model = {
        k: (v.astype(np.float64) if isinstance(v, np.ndarray) else v) for k, v in model.items()
    }
    model["params"] = tuple(a.astype(np.float64) for a in model["params"])
    r = evaluate(model, x, u)
    eligible = np.flatnonzero(
        r["valid"]
        & ~r["terminal"]
        & (r["dm"] > 1e-3)
        & (r["tm"] > 1e-3)
        & (r["kink"] > 1e-3)
        & (np.max(np.abs(u), axis=1) < 0.99)
    )
    if stage == "descent":
        return  # derivative FD witness is on initial fixture; descent scores compared exactly above
    idx = eligible[0]
    h = 1e-5
    for j in range(6):
        a = x[idx : idx + 1].copy()
        b = a.copy()
        a[0, j] += h
        b[0, j] -= h
        derivative = (
            evaluate(model, a, u[idx : idx + 1])["value"]
            - evaluate(model, b, u[idx : idx + 1])["value"]
        ) / (2 * h)
        np.testing.assert_allclose(derivative, r["dx"][idx, j], atol=1e-7, rtol=1e-5)
    for j in range(2):
        a = u[idx : idx + 1].copy()
        b = a.copy()
        a[0, j] += h
        b[0, j] -= h
        derivative = (
            evaluate(model, x[idx : idx + 1], a)["value"]
            - evaluate(model, x[idx : idx + 1], b)["value"]
        ) / (2 * h)
        np.testing.assert_allclose(derivative, r["du"][idx, j], atol=1e-7, rtol=1e-5)


def test_refusal_and_strict_tie():
    p = fixture("ring", 0)
    params = initial_parameters(np.random.default_rng(0), np.float32)
    m = reference_model(p, params, np.float32)
    m["params"] = tuple(np.zeros_like(a) for a in params)
    x = np.asarray([[0.9, 0, 0, 0, 0, 0]], dtype=np.float32)
    r = greedy_reference(m, x, np.zeros(2, dtype=np.float32))
    assert r["initial_winners"][0] == 0
    np.testing.assert_array_equal(r["actions"][0], np.zeros(2, dtype=np.float32))
    with pytest.raises(ValidationError):
        reference_model(replace(p, use_gauss_newton=True), params, np.float32)
    with pytest.raises(ValidationError):
        greedy_reference(m, np.full((1, 6), np.nan, np.float32), np.zeros(2))


def test_invalid_selected_vjp_and_one_ulp_order():
    F = np.float32
    scores = np.array([0.5] * 4, dtype=F)
    scores[1:3] = np.nextafter(F(0.5), F(0))
    assert _choose(scores, np.ones(4, bool)) == 1
    assert _choose(scores, np.zeros(4, bool)) is None
    assert _choose(scores, np.ones(4, bool), incumbent=2) == 2
    # Analytic zero-flow, finite tied score, selected VJP overflow as RVS00.
    p = fixture("ring", 0)
    zero = tuple(np.zeros(s, F) for s in ((6, 14), (14,), (14, 14), (14,), (14, 1), (1,)))
    m = reference_model(p, zero, F)
    x = np.array([[0.5, 0, 0, 0, 0, 0]], F)
    m["center"] = x[0].copy()
    m["scale"] = np.array([1e-10, 1, 1, 1, 1, 1], F)
    zero[0][0, 0] = F(1e38)
    zero[1][0] = zero[2][0, 0] = zero[4][0, 0] = F(1)
    m["params"] = zero
    m["ir"] = dict(nodes=[dict(opcode=0, a=0, b=0, c=0)], outputs=[0] * 6)
    r = evaluate(m, x, np.zeros((1, 2), F))
    assert r["score_valid"].all() and not r["valid"].any()
    with pytest.raises(FloatingPointError, match="selected initial VJP"):
        greedy_reference(m, x, np.zeros(2, F))
    r = greedy_reference(m, np.zeros((1, 6), F), np.zeros(2, F))
    assert not r["admissible"].any() and np.isnan(r["actions"]).all()
    assert r["scores"][0] == 1
    with pytest.raises(ValidationError):
        evaluate(m, x, np.zeros((1, 3), F))
    with pytest.raises(ValidationError):
        train_reference(replace(p, training=replace(p.training, warmup=1)), F)
    with pytest.raises(ValidationError):
        reference_model(replace(p, training_method="gpi"), zero, F)
