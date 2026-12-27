"""RVSP01 CPU-only prospective selective precision reference; no GPU claim."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from control_lab.optimization.optimal_control import webgpu_rvi_reference as q
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
    GUARD_THRESHOLD,
    masked_evaluate,
    represented64,
    selective_greedy,
)

spec = importlib.util.spec_from_file_location(
    "rvi_fixture", Path(__file__).with_name("test_webgpu_rvi_reference.py")
)
fixture_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture_mod)


def p95(x):
    x = np.sort(x)
    return float(x[int(np.ceil(0.95 * len(x))) - 1]) if len(x) else 0.0


def stage_metrics(trace, reference):
    x, u, rows, r = trace
    t = q.evaluate(reference, x.astype(np.float64), u.astype(np.float64))
    np.testing.assert_array_equal(t["valid"], r["valid"])
    np.testing.assert_array_equal(t["terminal"], r["terminal"])
    v = r["valid"]
    sm = v & (np.minimum(np.minimum(r["dm"], r["tm"]), r["kink"]) > 1e-4)
    assert v.any() and sm.any()
    g = np.column_stack((r["dx"], r["du"]))[sm]
    g64 = np.column_stack((t["dx"], t["du"]))[sm]
    err = g - g64
    rel = np.linalg.norm(err, axis=1) / np.maximum(1e-3, np.linalg.norm(g64, axis=1))
    regrets = []
    for i in np.unique(rows[v]):
        ids = np.flatnonzero((rows == i) & v)
        j = ids[np.argmin(r["value"][ids])]
        k = ids[np.argmin(t["value"][ids])]
        regrets.append(max(0.0, t["value"][j] - t["value"][k]))
    return dict(
        score=float(np.max(abs(r["value"][v] - t["value"][v]), initial=0)),
        endpoint=float(np.max(abs(r["y"][v] - t["y"][v]), initial=0)),
        grad=float(np.max(abs(err), initial=0)),
        rel95=p95(rel),
        regret=float(max(regrets, default=0)),
        regret95=p95(regrets),
        valid=int(v.sum()),
        excluded=int(v.sum() - sm.sum()),
    )


def assert_stage(metrics):
    assert max(metrics[k] for k in ("score", "endpoint", "grad", "rel95", "regret")) <= 1e-4
    assert metrics["regret95"] <= 1e-5


def verify_case(problem, params, states):
    m32 = q.reference_model(problem, params, np.float32)
    m64 = q.reference_model(problem, tuple(a.astype(np.float64) for a in params), np.float64)
    r64 = represented64(m32)
    actual = q.greedy_reference(m32, states, np.zeros(2, np.float32), trace=True)
    independent = q.greedy_reference(m64, states.astype(np.float64), np.zeros(2, np.float64))
    represented = q.greedy_reference(r64, states.astype(np.float64), np.zeros(2, np.float64))
    baseline = selective_greedy(m32, m64, states, np.zeros(2, np.float32), "base", trace=True)
    for key in (
        "actions",
        "scores",
        "gradients",
        "admissible",
        "terminal",
        "initial_winners",
        "descent_winners",
    ):
        np.testing.assert_array_equal(actual[key], baseline[key])
    assert actual["evaluations"] == baseline["evaluations"]
    for ta, tb in zip(actual["traces"], baseline["traces"], strict=True):
        for i in range(3):
            np.testing.assert_array_equal(ta[i], tb[i])
        for key in ta[3]:
            np.testing.assert_array_equal(ta[3][key], tb[3][key])
    reports = {}
    for mode in ("base", "A", "B"):
        result = (
            baseline
            if mode == "base"
            else selective_greedy(m32, m64, states, np.zeros(2, np.float32), mode, trace=True)
        )
        assert result["diagnostics"]["false_negative"] == 0
        d = result["diagnostics"]
        assert d["initial_valid"] + d["no_initial"] == len(states)
        assert d["guards"] <= d["initial_valid"] - d["initial_terminal"]
        np.testing.assert_array_equal(result["initial_winners"], actual["initial_winners"])
        np.testing.assert_array_equal(result["admissible"], actual["admissible"])
        np.testing.assert_array_equal(result["admissible"], independent["admissible"])
        np.testing.assert_array_equal(result["admissible"], represented["admissible"])
        active = result["admissible"]
        assert np.max(np.abs(result["actions"][active]), initial=0) <= 1
        assert result["evaluations"] <= result["evaluation_bound"]
        # Final-teacher regret is never excluded by kink or final margins.
        vals = q.evaluate(
            m64, states[active].astype(np.float64), result["actions"][active].astype(np.float64)
        )
        rv = q.evaluate(
            r64, states[active].astype(np.float64), result["actions"][active].astype(np.float64)
        )
        assert vals["valid"].all() and rv["valid"].all()
        np.testing.assert_array_equal(result["terminal"][active], vals["terminal"])
        np.testing.assert_array_equal(result["terminal"][active], rv["terminal"])
        rr32 = np.maximum(0, result["scores"][active] - actual["scores"][active])
        rr64 = np.maximum(0, vals["value"] - independent["scores"][active])
        reprreg = np.maximum(0, rv["value"] - represented["scores"][active])
        stage = [stage_metrics(trace, m64) for trace in result["traces"]]
        secondary = [stage_metrics(trace, r64) for trace in result["traces"]]
        passes = (
            max(np.max(rr32, initial=0), np.max(rr64, initial=0)) <= 1e-4
            and max(p95(rr32), p95(rr64)) <= 1e-5
            and all(
                max(s[k] for k in ("score", "endpoint", "grad", "rel95", "regret")) <= 1e-4
                and s["regret95"] <= 1e-5
                for s in stage
            )
        )
        reports[mode] = dict(
            passed=bool(passes),
            diagnostics=d,
            evaluations=result["evaluations"],
            changed=int(
                np.any(result["actions"][active] != actual["actions"][active], axis=1).sum()
            ),
            final_raw=[
                float(np.max(rr32, initial=0)),
                p95(rr32),
                float(np.max(rr64, initial=0)),
                p95(rr64),
            ],
            final_represented=[float(np.max(reprreg, initial=0)), p95(reprreg)],
            raw_stage=stage,
            represented_stage=secondary,
        )
    return reports


def test_frozen_precision_roster():
    all_reports = []
    failures = []

    def audited(profile, seed, update, split, p, params, states):
        try:
            report = verify_case(p, params, states)
            print(
                json.dumps(
                    dict(profile=profile, seed=seed, update=update, split=split, report=report),
                    allow_nan=False,
                ),
                flush=True,
            )
            all_reports.append(report)
        except (AssertionError, FloatingPointError, ValidationError) as exc:
            failure = dict(
                profile=profile, seed=seed, update=update, split=split, error=type(exc).__name__
            )
            print(json.dumps(failure), flush=True)
            failures.append(failure)

    for profile in ("ring", "vant"):
        for seed in (0, 9, 17):
            p = fixture_mod.fixture(profile, seed)
            pt = MeshlessModel.from_problem(p).sample_splits(1536, 96, 1, seed)
            r = q.train_reference(p, np.float32)
            assert len(r["updates"]) == 2
            for i, st in enumerate(r["updates"]):
                for split in ("train", "validation"):
                    audited(
                        profile, seed, i + 1, split, p, st["frozen"], pt[split].astype(np.float32)
                    )
            audited(profile, seed, 2, "final", p, r["params"], pt["train"].astype(np.float32))
    assert len(all_reports) + len(failures) == 30
    assert not failures
    # Preserve both candidate outcomes. Never loosen prior limits.
    modes = {mode: all(r[mode]["passed"] for r in all_reports) for mode in ("base", "A", "B")}
    chosen = "A" if modes["A"] else ("B" if modes["B"] else "blocked")
    print(json.dumps(dict(modes=modes, chosen=chosen)), flush=True)
    assert chosen != "blocked"


def zero_flow(model):
    model["ir"] = dict(nodes=[dict(opcode=0, a=0, b=0, c=0)], outputs=[0] * 6)
    return model


@pytest.mark.parametrize("layer", ["h", "k"])
@pytest.mark.parametrize("case", ["positive", "negative", "zero"])
def test_exact_cancellation_sign_and_refusal(layer, case):
    F = np.float32
    p = fixture_mod.fixture("ring", 0)
    x = np.full((1, 6), F(0.5), F)
    u = np.zeros((1, 2), F)
    params = tuple(np.zeros(s, F) for s in q.SHAPES)
    coeff = {
        "positive": [2**-24, -2],
        "negative": [-(2**-24), -(2**-24), -(2**-24), -2 * (1 - 2**-24)],
        "zero": [-2],
    }[case]
    if layer == "h":
        params[0][: len(coeff), 0] = coeff
        params[1][0] = 1
        params[2][0, 0] = params[3][0] = params[4][0, 0] = 1
    else:
        for i in range(6):
            params[0][i, i] = 1
        params[2][: len(coeff), 0] = coeff
        params[3][0] = params[4][0, 0] = 1
    m = zero_flow(q.reference_model(p, params, F))
    m64 = zero_flow(q.reference_model(p, tuple(a.astype(np.float64) for a in params), np.float64))
    a = masked_evaluate(m, x, u)
    b = masked_evaluate(m64, x.astype(np.float64), u.astype(np.float64))
    h = b["hidden_h"] > 0
    k = b["hidden_k"] > 0
    repaired = masked_evaluate(m, x, u, masks=(h, k))
    assert a["kink"][0] <= GUARD_THRESHOLD
    assert a["valid"][0] and b["valid"][0] and repaired["valid"][0]
    np.testing.assert_array_equal(a["value"], repaired["value"])
    np.testing.assert_allclose(repaired["dx"], b["dx"], atol=1e-4, rtol=1e-4)
    low = a["hidden_" + layer][0, 0]
    high = b["hidden_" + layer][0, 0]
    if case == "positive":
        assert low == 0 and high == 2**-25
    elif case == "negative":
        assert low == 2**-24 and high == -(2**-25)
    else:
        assert low == high == 0 and not np.any(repaired["dx"])
    # Same selected physical state and nominal action, but introduce an
    # independently observable control VJP: xdot_0=u0 with u0=0.
    # This changes neither endpoint nor the analytic cancellation.
    flow = dict(
        nodes=[dict(opcode=1, a=6, b=0, c=0), dict(opcode=0, a=0, b=0, c=0)],
        outputs=[0, 1, 1, 1, 1, 1],
    )
    controlled32 = dict(m, ir=flow)
    controlled64 = dict(m64, ir=flow)
    ca = masked_evaluate(controlled32, x, u)
    cb = masked_evaluate(controlled64, x.astype(np.float64), u.astype(np.float64))
    cr = masked_evaluate(controlled32, x, u, masks=(cb["hidden_h"] > 0, cb["hidden_k"] > 0))
    np.testing.assert_array_equal(ca["y"], a["y"])
    np.testing.assert_array_equal(ca["value"], cr["value"])
    np.testing.assert_allclose(cr["du"], cb["du"], atol=1e-15, rtol=1e-4)
    if case == "positive":
        assert ca["du"][0, 0] == 0 and cr["du"][0, 0] != 0 and cb["du"][0, 0] != 0
    elif case == "negative":
        assert ca["du"][0, 0] != 0 and cr["du"][0, 0] == 0 and cb["du"][0, 0] == 0
    else:
        assert ca["du"][0, 0] == cr["du"][0, 0] == cb["du"][0, 0] == 0
    r = selective_greedy(m, m64, x, np.zeros(2, F), "A")
    assert r["diagnostics"]["guards"] == 1 and r["diagnostics"]["false_negative"] == 0
    assert r["diagnostics"]["sign_disagreement"] == int(case != "zero")
    assert r["evaluations"] == 5 and r["initial_winners"][0] == 0
    r = selective_greedy(m, m64, np.zeros_like(x), np.zeros(2, F), "A")
    assert not r["admissible"][0] and r["diagnostics"]["guards"] == 0
    assert r["diagnostics"]["no_initial"] == 1 and r["evaluations"] == 5
    with pytest.raises(ValidationError, match="invalid derivative masks"):
        masked_evaluate(m, x, u, masks=(np.ones((1, 13), bool), np.ones((1, 14), bool)))


def test_historical_initial_kink_witness_and_both_modes():
    F = np.float32
    p = fixture_mod.fixture("vant", 0)
    pt = MeshlessModel.from_problem(p).sample_splits(1536, 96, 1, 0)
    params = q.train_reference(p, F)["updates"][0]["params"]
    x = pt["train"][1141:1142].astype(F)
    u = np.asarray([[-1, 0]], F)
    m = q.reference_model(p, params, F)
    m64 = q.reference_model(p, tuple(a.astype(np.float64) for a in params), np.float64)
    a = masked_evaluate(m, x, u)
    b = masked_evaluate(m64, x.astype(np.float64), u.astype(np.float64))
    h = a["hidden_h"] > 0
    k = a["hidden_k"] > 0
    h[0, 7] = ~h[0, 7]
    wrong = masked_evaluate(m, x, u, masks=(h, k))
    correct = masked_evaluate(m, x, u, masks=(b["hidden_h"] > 0, b["hidden_k"] > 0))
    assert a["kink"][0] <= GUARD_THRESHOLD
    for du, wanted in (
        (wrong["du"], 0.520315408706665),
        (correct["du"], 0.5193885564804077),
        (b["du"].astype(F), 0.5193885564804077),
    ):
        direction = -du / np.max(abs(du))
        commands = np.clip(u + np.array([0.25, 0.5, 1], F)[:, None] * direction, -1, 1)
        score = q.evaluate(m, np.repeat(x, 3, 0), commands)["value"]
        assert float(np.min(score)) == wanted
    for mode in ("A", "B"):
        r = selective_greedy(m, m64, x, np.zeros(2, F), mode)
        assert r["diagnostics"]["guards"] == 1 and r["initial_winners"][0] == 1
        assert float(r["scores"][0]) == 0.5193885564804077


def test_terminal_exact_ties_overflow_and_adjacent_ulp():
    F = np.float32
    p = fixture_mod.fixture("ring", 0)
    params = tuple(np.zeros(s, F) for s in q.SHAPES)
    m = q.reference_model(p, params, F)
    m64 = q.reference_model(p, tuple(a.astype(np.float64) for a in params), np.float64)
    for v in (m, m64):
        v["ir"] = dict(nodes=[dict(opcode=0, a=0, b=0, c=-1)], outputs=[0] * 6)
    x = np.full((1, 6), F(0.4), F)
    r = selective_greedy(m, m64, x, np.zeros(2, F), "A")
    assert r["terminal"][0] and r["initial_winners"][0] == 0
    assert r["diagnostics"]["guards"] == 0 and r["diagnostics"]["initial_terminal"] == 1
    assert r["evaluations"] == 5
    scores = np.full(4, F(0.5), F)
    scores[1:3] = np.nextafter(F(0.5), F(0))
    assert q._choose(scores, np.ones(4, bool)) == 1
    assert q._choose(scores, np.ones(4, bool), incumbent=2) == 2
    for bias in (np.nextafter(F(0), F(-1)), F(0), np.nextafter(F(0), F(1))):
        params = tuple(np.zeros(s, F) for s in q.SHAPES)
        params[1][0] = bias
        m = zero_flow(q.reference_model(p, params, F))
        m64 = zero_flow(
            q.reference_model(p, tuple(a.astype(np.float64) for a in params), np.float64)
        )
        x = np.full((1, 6), F(0.5), F)
        a = masked_evaluate(m, x, np.zeros((1, 2), F))
        b = masked_evaluate(m64, x.astype(np.float64), np.zeros((1, 2), np.float64))
        assert a["hidden_h"][0, 0] == bias and b["hidden_h"][0, 0] == float(bias)
        assert selective_greedy(m, m64, x, np.zeros(2, F), "A")["diagnostics"]["guards"] == 1
    params = tuple(np.zeros(s, F) for s in q.SHAPES)
    params[0][0, 0] = F(1e38)
    params[1][0] = params[2][0, 0] = params[4][0, 0] = 1
    m = zero_flow(q.reference_model(p, params, F))
    x = np.array([[0.5, 0, 0, 0, 0, 0]], F)
    m["center"] = x[0].copy()
    m["scale"] = np.array([1e-10, 1, 1, 1, 1, 1], F)
    m64 = represented64(m)
    for mode in ("base", "A", "B"):
        with pytest.raises(FloatingPointError, match="selected initial VJP invalid"):
            selective_greedy(m, m64, x, np.zeros(2, F), mode)


def test_reject_stale_precision_oracle():
    F = np.float32
    p = fixture_mod.fixture("ring", 0)
    params = q.initial_parameters(np.random.default_rng(0), F)
    m = q.reference_model(p, params, F)
    m64 = q.reference_model(p, tuple(a.astype(np.float64) for a in params), np.float64)
    stale = list(m64["params"])
    stale[0] = stale[0].copy()
    stale[0][0, 0] += 1.0
    m64["params"] = tuple(stale)
    with pytest.raises(ValidationError, match="stale checkpoint"):
        selective_greedy(m, m64, np.full((1, 6), 0.5, F), np.zeros(2, F), "A")
