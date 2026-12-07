"""Independent scalar oracle of CL-ENS-DIR-001; the producer is not an oracle.

Fraction arithmetic is exact for this small suite. The first three vectors
are additionally frozen as explicit hand-worked values.
"""

from __future__ import annotations

import json
import math
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ABS_TOL = 1e-10


def simulate(problem):
    """Direct scalar recurrence on a rational grid, no production imports."""

    def f(value):
        return Fraction(str(value))

    plant = problem["plant"]
    k_p, k_i = map(f, problem["gains"])
    t_s = f(problem["sample_time"])
    x = f(plant["x0"])
    z = f(0)
    a, b, c = (f(plant[n]) for n in ("a", "b", "c"))
    reference = problem["reference"]
    disturbance = problem["disturbance"]
    bounds = problem["bounds"]
    series = {key: [] for key in ("t", "r", "y", "v", "u", "d")}
    for k in range(problem["samples"]):
        r = f(reference["after"] if k >= reference["index"] else reference["before"])
        d = f(disturbance["after"] if k >= disturbance["index"] else disturbance["before"])
        y = c * x
        e = r - y
        v = k_p * e + k_i * z
        u = min(max(v, f(bounds[0])), f(bounds[1])) if bounds is not None else v
        for key, value in zip(series, (t_s * k, r, y, v, u, d), strict=True):
            series[key].append(value)
        x, z = a * x + b * (u + d), z + t_s * e
    return series


def reference_metrics(problem, series):
    """Independent sampled definitions, including the terminal-point exception."""

    def f(value):
        return Fraction(str(value))

    r, y, u, v, t = (series[k] for k in ("r", "y", "u", "v", "t"))
    errors = [abs(ref - out) for ref, out in zip(r, y, strict=True)]
    rdef = problem["reference"]
    amplitude = f(rdef["after"]) - f(rdef["before"])
    degrau = rdef["index"]
    total = f(problem["sample_time"]) * sum(errors[:-1])
    overshoot = None
    if amplitude:
        polarity = 1 if amplitude > 0 else -1
        overshoot = (
            max(0, max(polarity * (out - r[-1]) for out in y[degrau:])) * 100 / abs(amplitude)
        )
    settling = problem["settling"]
    band = (
        f(settling["width"]) * abs(amplitude) / 100
        if settling["mode"] == "percent"
        else f(settling["width"])
    )

    def final_run(start):
        index = len(y) - 1
        while index >= start and abs(y[index] - r[-1]) <= band:
            index -= 1
        first = index + 1
        return t[first] - t[start] if len(y) - first >= settling["min_samples"] else None

    disturbance = problem["disturbance"]
    return {
        "iae": total,
        "peak_u": max(map(abs, u)),
        "peak_v": max(map(abs, v)),
        "overshoot_pct": overshoot,
        "settling_s": final_run(degrau),
        "load_return_s": final_run(disturbance["index"])
        if disturbance["before"] != disturbance["after"]
        else None,
    }


def test_rational_reference_fixture_and_hand_worked_minimum():
    import hashlib

    file = ROOT / "contracts" / "fixtures" / "phase16" / "scalar-cases.json"
    expected = (file.parent / "checksums.sha256").read_text(encoding="utf-8").split()
    assert expected[1] == file.name
    assert hashlib.sha256(file.read_bytes()).hexdigest() == expected[0]
    fixture = json.loads(file.read_bytes())
    assert fixture["absolute_tolerance"] == ABS_TOL
    assert fixture["schema_version"] == "1.0.0"
    rows = fixture["cases"]
    assert [row["series"]["y"] for row in rows[:3]] == [
        [0, 0.25, 0.3125, 0.328125],
        [0, 0.5, 0.5, 0.5],
        [0, 0.25, 0.375, 0.4375],
    ]
    for row in rows:
        series = simulate(row["problem"])
        for key, values in row["series"].items():
            assert all(math.isfinite(item) for item in values)
            assert series[key] == pytest.approx(values, abs=ABS_TOL, rel=0), row["id"]
        metrics = reference_metrics(row["problem"], series)
        for key, value in row["metrics"].items():
            if value is None:
                assert metrics[key] is None, (row["id"], key)
            else:
                assert metrics[key] == pytest.approx(value, abs=ABS_TOL, rel=0), (row["id"], key)
    by_id = {item["id"]: item for item in rows}
    loaded = by_id["PI-postlimiter-load-variant"]["series"]
    # At k=2 the actual plant receives 0.5 + (-0.25), not clip(v + d).
    assert loaded["y"][3] == 0.46875
    assert by_id["PI-postlimiter-load-variant"]["metrics"]["peak_v"] > 0.5
    assert by_id["P05"]["metrics"]["settling_s"] is None
    assert by_id["PI-settles-with-final-window"]["metrics"]["settling_s"] == 0.5
    assert by_id["negative-step-terminal-overshoot"]["metrics"]["overshoot_pct"] == 25


def test_independent_thresholds_share_trajectory_but_not_outcome():
    metrics = {"iae": Fraction("2"), "peak_u": Fraction("0.5"), "settling_s": None}
    criteria = [
        ("iae", "upper", Fraction("1.99"), Fraction("0.01"), True),
        ("peak_u", "lower", Fraction("0.52"), Fraction("0.01"), False),
        ("settling_s", "upper", Fraction("3"), Fraction("0"), False),
    ]
    results = []
    for key, sense, limit, tolerance, expected in criteria:
        value = metrics[key]
        passed = value is not None and (
            value <= limit + tolerance if sense == "upper" else value >= limit - tolerance
        )
        assert passed is expected
        results.append(passed)
    assert results == [True, False, False]


@pytest.fixture()
def contract_examples():
    """Schema validation is independent of the engine and storage implementation."""
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    schemas = {
        k: json.loads((ROOT / "contracts" / "schemas" / f"experiment_{k}.schema.json").read_bytes())
        for k in ("definition", "result")
    }
    registry = Registry().with_resources(
        (s["$id"], Resource.from_contents(s)) for s in schemas.values()
    )
    validator = {k: Draft202012Validator(s, registry=registry) for k, s in schemas.items()}
    examples = {
        k: json.loads(
            (ROOT / "contracts" / "examples" / f"experiment_{k}_example.json").read_bytes()
        )
        for k in ("definition", "result")
    }
    return validator, examples


def test_versioned_examples_and_result_identity(contract_examples):
    validators, examples = contract_examples
    d, r = examples["definition"], examples["result"]
    for k in validators:
        validators[k].validate(examples[k])
        assert examples[k]["schema_version"] == examples[k]["metrics_version"] == "1.0.0"
        assert not validators[k].is_valid({**examples[k], "schema_version": "1.0.1"})
    assert r["definition_ref"] == {k: d[k] for k in ("kind", "id", "revision")}
    assert [(c["controller_ref"], c["scenario_id"]) for c in r["cells"]] == [
        (ctrl, sc["id"]) for ctrl in d["controller_refs"] for sc in d["scenarios"]
    ]
    assert all(
        c["series"]["t"] == [i * d["dt"] for i in range(d["n_steps"] + 1)] for c in r["cells"]
    )
    assert r["cells"][2]["requirements"][0]["status"] == "met"
    assert r["cells"][2]["requirements"][1]["status"] == "not_met"
    assert r["cells"][2]["requirements"][2]["status"] == "not_met"


@pytest.mark.parametrize(
    "key,value",
    [
        ("n_steps", 10001),
        ("n_steps", 1),
        ("dt", 0),
        ("plant_ref", {"kind": "TSStateSpace", "id": "x", "revision": 1}),
        ("metrics_version", "0.1.0"),
        ("code", "not interpreted"),
    ],
)
def test_invalid_contract_values_reject(key, value, contract_examples):
    validators, examples = contract_examples
    patched = {**examples["definition"], key: value}
    assert not validators["definition"].is_valid(patched)


def test_failure_cannot_be_mistaken_for_evidence(contract_examples):
    validators, examples = contract_examples
    cell = examples["result"]["cells"][0]
    cell["status"] = "failure"
    assert not validators["result"].is_valid(examples["result"])
    cell["series"] = cell["metrics"] = None
    cell["diagnostics"] = [{"code": "NON_FINITE", "message": "A série deixou de ser finita."}]
    assert not validators["result"].is_valid(examples["result"])
    for item in cell["requirements"]:
        item.update(status="no_result", value=None, reason="Falha na trajetória.")
    assert validators["result"].is_valid(examples["result"])


def test_non_finite_input_not_json():
    # JSON Schema is evaluated on parsed JSON, not Python float specials.
    # The interoperable decoder must refuse JavaScript/Python numeric specials.
    def fail(token):
        raise ValueError(f"not a JSON number: {token}")

    for special in ("NaN", "Infinity", "-Infinity"):
        with pytest.raises(ValueError, match="not a JSON number"):
            json.loads(f'{{"dt": {special}}}', parse_constant=fail)


def test_definition_and_result_limits_at_exact_boundary(contract_examples):
    from copy import deepcopy

    validators, examples = contract_examples
    good = deepcopy(examples["definition"])
    good["n_steps"] = 10000
    good["scenarios"].append({**good["scenarios"][-1], "id": "third"})
    scenario = good["scenarios"][0]
    scenario["x0"] = [0] * 128
    scenario["requirements"] = [scenario["requirements"][0]] * 32
    scenario.update(settling_fraction=1, settling_window=10001)
    validators["definition"].validate(good)
    for key, invalid in (
        ("x0", [0] * 129),
        ("x0", []),
        ("requirements", scenario["requirements"] + [scenario["requirements"][0]]),
        ("settling_fraction", 0),
        ("settling_fraction", 1.01),
        ("settling_window", 1),
        ("settling_window", 10002),
    ):
        changed = deepcopy(good)
        changed["scenarios"][0][key] = invalid
        assert not validators["definition"].is_valid(changed), key
    for candidates in [
        good["controller_refs"][:1],
        good["controller_refs"] + good["controller_refs"][:1],
        [good["controller_refs"][0]] * 2,
    ]:
        assert not validators["definition"].is_valid({**good, "controller_refs": candidates})
    assert not validators["definition"].is_valid(
        {**good, "scenarios": good["scenarios"] + [scenario]}
    )

    output = deepcopy(examples["result"])
    output["cells"] += output["cells"][:2]
    cell = output["cells"][0]
    cell["series"]["t"] = [0] * 10001
    cell["diagnostics"] = [{"code": "example", "message": "Bounded diagnostic"}] * 64
    cell["requirements"] = [cell["requirements"][0]] * 32
    validators["result"].validate(output)
    for field, item in (
        ("diagnostics", cell["diagnostics"][0]),
        ("requirements", cell["requirements"][0]),
    ):
        cell[field].append(item)
        assert not validators["result"].is_valid(output), field
        cell[field].pop()
    cell["series"]["t"].append(0)
    assert not validators["result"].is_valid(output)
    cell["series"]["t"].pop()
    assert not validators["result"].is_valid({**output, "cells": output["cells"] + [cell]})
