"""F9 ADAPT-02 real Worker witnesses, no timing or Auto promotion."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess

import numpy as np
import pytest

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.diagnostics import ValidationError
from scripts.browser_harness import browser_harness  # noqa: F401
from tests.performance.rust_cov_python_baseline import adaptive_case, uniform_case
from tests.unit.f7.rust_cov_route_browser import send

DIST = Path("web/dist")
ENGINES = ("python", "rust_wasm")
PROFILES = tuple((g, n) for g in ("local2", "tensor1", "tensor3") for n in (0, 2))
CASES = {"mobile_null_budget", "point_tensor3"} | {f"{g}-level{n}" for g, n in PROFILES}
SOLVE_FIELDS = (
    "problem",
    "config_hash",
    "nodes",
    "actions",
    "policy_status",
    "adaptive_status",
    "status",
    "stop_reason",
    "iterations",
    "residual",
    "history",
    "history_total",
    "history_decimated",
    "adaptive_history",
    "adaptive_resource_reason",
    "adaptive_resource_usage",
    "plot",
    "target_lqr",
    "engine_provenance",
)
ROLLOUT_FIELDS = (
    "times",
    "states",
    "actions",
    "action_indices",
    "accumulated_cost",
    "initial_value",
    "stop_reason",
    "method",
    "step",
    "hold_period",
    "warnings",
    "arrival_time",
    "terminal_cost",
    "switches",
    "target_exits",
    "target_returns",
    "engine_provenance",
)
STAGE_SET = {"adaptive_refinement", "terminal_evaluation", "rollout"}
COUNTS = {
    "rust_advance_calls",
    "rust_howard_solves",
    "python_transport_tables",
    "python_stencil_transport_tables",
    "python_howard_solves",
    "rust_terminal_rows",
    "rust_terminal_batches",
    "python_terminal_setup",
    "python_terminal_reference_rechecks",
    "rust_sim_ok_rows",
    "rust_sim_rows",
    "rust_sim_batches",
    "python_rollout_actions",
    "python_rollout_trajectories",
    "python_sim_replays",
}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity():
    pin = Path(os.environ["CONTROLLAB_COV15_ADAPT_PIN"])
    directory = Path(os.environ["CONTROLLAB_COV15_ADAPT_EVIDENCE"])
    assert not pin.is_symlink() and not directory.is_symlink()
    assert not pin.resolve().is_relative_to(directory.resolve())
    expected = json.loads(pin.read_bytes())
    manifest = (DIST / "release-manifest.json").read_bytes()
    assets = json.loads(manifest)["assets"]
    expected_paths = {a["path"] for a in assets}
    # Verify the current release inventory, including the separately bundled EPI Worker.
    assert len(assets) == len(expected_paths) == 49
    assert "worker/epi_worker.js" in expected_paths
    actual_paths = {p.relative_to(DIST).as_posix() for p in DIST.rglob("*") if p.is_file()} - {
        "release-manifest.json"
    }
    assert expected_paths == actual_paths
    for a in assets:
        relative = Path(a["path"])
        assert not relative.is_absolute() and ".." not in relative.parts
        path = DIST / relative
        assert (
            path.is_file()
            and not path.is_symlink()
            and path.resolve().is_relative_to(DIST.resolve())
        )
        raw = path.read_bytes()
        assert len(raw) == a["size"] and sha(raw) == a["sha256"]
    subprocess.run(["git", "diff", "--exit-code", "HEAD"], check=True, capture_output=True)
    actual = {
        "source_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "source_tree": subprocess.check_output(["git", "write-tree"], text=True).strip(),
        "manifest_sha256": sha(manifest),
    }
    assert actual == expected
    subprocess.run(
        [
            "git",
            "ls-files",
            "--error-unmatch",
            "tests/wasm/test_rust_cov15_adapt.py",
            "tests/performance/test_rust_cov15_adapt_evidence.py",
        ],
        check=True,
        capture_output=True,
    )
    return actual


def problem_for(case):
    if case == "mobile_null_budget":
        p = uniform_case(3)
        p["grid"].update(kind="adaptive", points=[11] * 3, action_points=[7, 7], profile="mobile")
        p["options"] = {"max_refinements": None, "adaptive_tolerance": 1e-8}
        return {"null": p, "cap": capped(p, 2)}, [
            [0.71, 0.63, 0.52],
            [-0.71, -0.63, -0.52],
        ]
    if case == "point_tensor3":
        p = uniform_case(3)
        p["grid"].update(kind="adaptive", points=[3] * 3)
        p["cost"] = {
            "constant": 1.0,
            "state_weights": [1.0] * 3,
            "action_matrix": [[1.0, 0.0], [0.0, 1.0]],
        }
        p["target"] = {
            "kind": "point_lqr",
            "point": [0.0] * 3,
            "terminal_value": "quadratic",
        }
        p["options"] = {"max_refinements": 2, "adaptive_tolerance": 1e-6}
        return {"solve": p}, [[0.8 - 0.02 * i for i in range(3)], [0.001] * 3]
    mode, level = case.split("-level")
    assert (mode, int(level)) in PROFILES
    if mode == "local2":
        p = adaptive_case()
    else:
        p = uniform_case(int(mode[-1]))
        p["grid"]["kind"] = "adaptive"
        p["options"] = {"max_refinements": 2, "adaptive_tolerance": 1e-6}
    p = capped(p, int(level))
    return {"solve": p}, [
        [sign * (0.34 + 0.02 * i) for i in range(len(p["states"]))] for sign in (-1, 1)
    ]


def capped(problem, level):
    p = deepcopy(problem)
    p["options"]["max_refinements"] = level
    return p


def clean(value):
    if isinstance(value, dict):
        return {
            k: clean(v)
            for k, v in value.items()
            if k not in {"task_id", "request_id", "project_id"}
        }
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def reduced(response, solve):
    assert (
        response["status"] in {"success", "warning", "inconclusive"} and response["error"] is None
    )
    result = response["result"]
    fields = SOLVE_FIELDS if solve else ROLLOUT_FIELDS
    out = {k: result[k] for k in fields if k in result}
    if solve:
        assert isinstance(result["solution_token"], str) and result["solution_token"]
        out["policy_token_present"] = True
    return {
        "status": response["status"],
        "warnings": response["warnings"],
        "result": clean(out),
    }


def strict_provenance(out, engine, operation, point=False):
    p = out["engine_provenance"]
    assert p["engine_requested"] == engine and p["execution_verified"] is True
    assert p["engine_effective"] == ("hybrid" if engine == "rust_wasm" else "python")
    assert p["executed_in_rust"] is (engine == "rust_wasm")
    assert type(p["wasm_available"]) is bool
    expected = "adaptive_refinement" if operation == "solve" else "rollout"
    stages = p["stages"]
    assert set(stages) == (
        {expected, "terminal_evaluation"} if point and engine == "rust_wasm" else {expected}
    )
    totals = Counter()
    for name, s in stages.items():
        assert name in STAGE_SET and s["stage"] == name
        assert s["engine_requested"] == engine and type(s["wasm_available"]) is bool
        counts = s["operation_counts"]
        assert all(type(v) is int and 0 <= v <= 2**53 - 1 for v in counts.values())
        totals.update(counts)
        rust = any(k.startswith(("rust_", "wasm_")) and v > 0 for k, v in counts.items())
        host = any(k.startswith("python_") and v > 0 for k, v in counts.items())
        assert s["executed_in_rust"] is rust and s["mixed_path"] is (rust and host)
        assert s["engine_effective"] == (
            "hybrid" if rust and host else "rust_wasm" if rust else "python"
        )
        if engine == "python":
            assert not rust
        if rust:
            assert s["wasm_available"] is True
    assert dict(totals) == p["operation_counts"]
    assert all(type(v) is int and 0 <= v <= 2**53 - 1 for v in p["operation_counts"].values())
    assert p["mixed_path"] is (engine == "rust_wasm")
    if engine == "rust_wasm":
        assert p["wasm_available"] is True
        principal = stages[expected]
        assert principal["executed_in_rust"] is True and principal["wasm_available"] is True
        required = (
            (
                "rust_advance_calls",
                "rust_howard_solves",
                "python_stencil_transport_tables",
            )
            if operation == "solve"
            else ("rust_sim_ok_rows",)
        )
        assert all(principal["operation_counts"].get(k, 0) > 0 for k in required)
        if point and operation == "solve":
            terminal = stages["terminal_evaluation"]
            assert terminal["executed_in_rust"] is True and terminal["wasm_available"] is True
            assert terminal["operation_counts"]["rust_terminal_rows"] > 0


def compare_rollout(a, b, *, point=False):
    assert a["status"] == b["status"]
    a, b = a["result"], b["result"]
    for key in (
        "action_indices",
        "stop_reason",
        "method",
        "step",
        "hold_period",
    ):
        assert a[key] == b[key], key
    if point:
        np.testing.assert_allclose(a["actions"], b["actions"], atol=1e-8, rtol=1e-7)
    else:
        assert a["actions"] == b["actions"]
    np.testing.assert_allclose(a["initial_value"], b["initial_value"], atol=1e-8, rtol=0)
    for key in ("states", "times", "accumulated_cost"):
        np.testing.assert_allclose(a[key], b[key], atol=1e-8, rtol=1e-7)
    for key in ("switches", "target_exits", "target_returns"):
        assert (key in a) == (key in b)
        if key in a:
            assert a[key] == b[key]
    for key in ("arrival_time", "terminal_cost"):
        assert (key in a) == (key in b)
        if key in a and a[key] is not None:
            np.testing.assert_allclose(a[key], b[key], atol=1e-8, rtol=1e-7)
        elif key in a:
            assert b[key] is None


def number(value, *, lower=0, upper=math.inf):
    assert type(value) in (int, float) and math.isfinite(value) and lower <= value <= upper
    return value


def policy_history(out):
    assert all(
        type(out[k]) is int and out[k] > 0
        for k in ("nodes", "actions", "iterations", "history_total")
    )
    history = out["history"]
    assert (
        out["history_decimated"] is False
        and len(history) == out["iterations"] == out["history_total"]
    )
    for row in history:
        for k in ("iteration", "value_iterations", "changed_actions", "level"):
            assert type(row[k]) is int and row[k] >= 0
        for k in (
            "fixed_residual",
            "value_span",
            "bellman_residual",
            "elapsed_seconds",
        ):
            number(row[k])
        for k in ("mean_value", "saturated_fraction"):
            number(row[k], upper=1 + 1e-12)
    assert history[-1]["level"] == out["adaptive_history"][-1]["level"]
    assert history[-1]["bellman_residual"] == out["residual"]


def solve_contract(solve):
    out = solve["result"]
    adaptive = out["adaptive_status"]
    assert isinstance(solve["warnings"], list) and all(
        isinstance(w, str) for w in solve["warnings"]
    )
    assert out["policy_token_present"] is True and out["policy_status"] == "converged"
    if adaptive == "indicator_tolerance":
        assert out["status"] == "converged"
        assert solve["status"] == ("warning" if solve["warnings"] else "success")
    else:
        assert adaptive in {"refinement_limit", "resource_limit"}
        assert out["status"] == "partial" and solve["status"] == "inconclusive"
        assert "adaptive_indicator_not_met" in solve["warnings"]
    assert out["stop_reason"] == adaptive
    policy_history(out)


def trajectory_contract(trace, payload, action_count, start, point):
    tr = trace["result"]
    assert trace["status"] == "success" and tr["stop_reason"] in {
        "target_reached",
        "simulation_horizon",
    }
    assert tr["method"] == "rk4" and tr["step"] == 0.0625 and tr["hold_period"] == payload["dt"]
    t = tr["times"]
    states = tr["states"]
    actions = tr["actions"]
    idx = tr["action_indices"]
    assert len(t) == len(states) == len(actions) + 1 == len(idx) + 1 and len(actions) > 0
    assert t[0] == 0
    for x in t:
        number(x, upper=0.75 + 1e-12)
    assert all(0 < b - a <= tr["step"] + 1e-12 for a, b in zip(t, t[1:]))
    if tr["stop_reason"] == "simulation_horizon":
        assert t[-1] == 0.75
    for sample in states:
        assert len(sample) == len(payload["states"])
        for x, dim in zip(sample, payload["states"], strict=True):
            number(x, lower=dim["lower"] - 1e-10, upper=dim["upper"] + 1e-10)
    for sample, index in zip(actions, idx, strict=True):
        assert len(sample) == len(payload["actions"])
        assert type(index) is int and (-1 if point else 0) <= index < action_count
        for u, dim in zip(sample, payload["actions"], strict=True):
            number(u, lower=dim["lower"] - 1e-10, upper=dim["upper"] + 1e-10)
    number(tr["initial_value"], upper=1)
    cost = number(tr["accumulated_cost"])
    np.testing.assert_allclose(states[0], start, atol=1e-12, rtol=0)
    if point:
        for k in ("target_exits", "target_returns"):
            assert type(tr[k]) is int and tr[k] >= 0
        assert tr["target_returns"] <= tr["target_exits"] <= len(actions)
        for switch in tr["switches"]:
            assert len(switch) == 2 and switch[1] in {"local", "external"}
            number(switch[0], upper=t[-1])
        assert all(a[0] < b[0] for a, b in zip(tr["switches"], tr["switches"][1:]))
        if tr["arrival_time"] is not None:
            number(tr["arrival_time"], upper=t[-1])
            number(tr["terminal_cost"])
        else:
            assert tr["terminal_cost"] is None
        # Zero cost is legitimate iff arrival was immediate (local LQR replay).
        assert cost > 0 or tr["arrival_time"] == 0
    else:
        assert cost > 0
        assert all(
            k not in tr
            for k in (
                "arrival_time",
                "terminal_cost",
                "switches",
                "target_exits",
                "target_returns",
            )
        )


def compare_grid(a, b, *, same_policy=False):
    assert a["status"] == b["status"] or same_policy
    a, b = a["result"], b["result"]
    for k in ("nodes", "actions", "policy_status", "iterations"):
        assert a[k] == b[k], k
    if not same_policy:
        assert a["stop_reason"] == b["stop_reason"]
        assert a["adaptive_status"] == b["adaptive_status"]
    else:
        assert a["stop_reason"] == "resource_limit" and b["stop_reason"] == "refinement_limit"
    if not same_policy:
        assert a["config_hash"] == b["config_hash"]
    np.testing.assert_allclose(a["residual"], b["residual"], atol=1e-8, rtol=0)
    for x, y in zip(a["adaptive_history"], b["adaptive_history"], strict=True):
        for k in ("level", "nodes", "cells"):
            assert x[k] == y[k], k
        np.testing.assert_allclose(x["sampled_defect"], y["sampled_defect"], atol=1e-8, rtol=0)
    for x, y in zip(a["history"], b["history"], strict=True):
        for k in ("iteration", "value_iterations", "changed_actions", "level"):
            assert x[k] == y[k], k
        for k in (
            "fixed_residual",
            "value_span",
            "bellman_residual",
            "mean_value",
            "saturated_fraction",
        ):
            np.testing.assert_allclose(x[k], y[k], atol=1e-8, rtol=0)
    plots = a["plot"], b["plot"]
    if plots[0] is None:
        assert plots[1] is None
    else:
        x, y = plots
        for key in ("x", "y", "interpolation"):
            assert x[key] == y[key]
        np.testing.assert_allclose(x["values"], y["values"], atol=1e-8, rtol=0)
        if x.get("mesh") is not None:
            for key in ("nodes", "triangles"):
                assert x["mesh"][key] == y["mesh"][key]
            np.testing.assert_allclose(x["mesh"]["values"], y["mesh"]["values"], atol=1e-8, rtol=0)


def point_check(result, traces, probes):
    lqr = result["target_lqr"]
    x, u, P, K = map(np.asarray, [lqr[k] for k in ("x", "u", "p", "k")])
    assert lqr["active"] == [0, 1, 2]
    np.testing.assert_allclose(x, np.zeros(3), atol=1e-10)
    np.testing.assert_allclose(u, np.zeros(2), atol=1e-10)
    assert np.linalg.eigvalsh(P).min() > 0 and lqr["rho"] > 0
    assert max(abs(np.linalg.eigvals(np.asarray(lqr["a"]) - np.asarray(lqr["b"]) @ K))) < 1
    far, near = (np.asarray(v) - x for v in probes)
    v = float(near @ P @ near)
    assert v < lqr["rho"] < far @ P @ far
    assert traces[0]["result"]["actions"] and traces[1]["result"]["actions"]
    assert traces[1]["result"]["initial_value"] == pytest.approx(v / (1 + v), abs=1e-10)
    np.testing.assert_allclose(traces[1]["result"]["actions"][0], u - K @ near, atol=1e-10, rtol=0)


def assert_exact_wire_semantics(actual, expected):
    """The JS transport has one number type; nothing else may change."""
    if isinstance(expected, dict):
        assert type(actual) is dict and actual.keys() == expected.keys()
        for key, value in expected.items():
            assert_exact_wire_semantics(actual[key], value)
    elif isinstance(expected, (list, tuple)):
        assert isinstance(actual, (list, tuple)) and len(actual) == len(expected)
        for a, b in zip(actual, expected, strict=True):
            assert_exact_wire_semantics(a, b)
    elif type(expected) in (int, float):
        # Do not mistake bool for integer or accept string coercions.
        assert type(actual) in (int, float)
        assert math.isfinite(actual) and math.isfinite(expected) and actual == expected
    else:
        assert type(actual) is type(expected) and actual == expected


def assert_observed_problem(actual, payload):
    expected = OptimalControlProblem.from_dict(payload).to_dict()
    # Before the parser supplies defaults, reject absent/extra fields at every
    # depth, wrong types, changed numbers, strings or boolean flags. Numeric
    # equality is exact: only JS integer/float representation is immaterial.
    assert_exact_wire_semantics(actual, expected)
    try:
        observed = OptimalControlProblem.from_dict(actual).to_dict()
    except ValidationError:
        raise AssertionError("Observed problem violates its typed DTO contract") from None
    assert canonical(observed) == canonical(expected)


def validate(row):
    case = row["case"]
    payloads, probes = problem_for(case)
    assert row["payloads"] == payloads and row["probes"] == probes
    assert row["payload_sha256"] == sha(canonical(payloads))
    assert list(row["engine_order"]) == list(ENGINES) and set(row["arms"]) == set(ENGINES)
    point = case == "point_tensor3"
    for engine, arm in row["arms"].items():
        assert set(arm) == set(payloads)
        for label, payload in payloads.items():
            solve = arm[label]["solve"]
            out = solve["result"]
            solve_contract(solve)
            assert out["policy_token_present"] is True and out["policy_status"] == "converged"
            assert_observed_problem(out["problem"], payload)
            strict_provenance(out, engine, "solve", point)
            levels = [h["level"] for h in out["adaptive_history"]]
            assert levels == list(range(len(levels))) and len(levels) >= 1
            assert out["nodes"] == out["adaptive_history"][-1]["nodes"]
            assert out["stop_reason"] == out["adaptive_status"]
            if case == "mobile_null_budget":
                assert [h["nodes"] for h in out["adaptive_history"]] == [
                    1331,
                    2535,
                    4080,
                ]
                assert out["actions"] == 49 and out["nodes"] * out["actions"] <= 200000
                assert out["adaptive_status"] == (
                    "resource_limit" if label == "null" else "refinement_limit"
                )
                if label == "null":
                    assert out["adaptive_resource_reason"] == "pair_limit"
                    assert out["adaptive_resource_usage"]["pairs"] == 213248
            else:
                limit = payload["options"]["max_refinements"]
                assert levels[-1] <= limit
                if out["adaptive_status"] == "refinement_limit":
                    assert levels[-1] == limit
                else:
                    assert out["adaptive_status"] == "indicator_tolerance"
            traces = arm[label]["rollouts"]
            assert len(traces) == len(probes)
            for trace, start in zip(traces, probes, strict=True):
                trajectory_contract(trace, payload, out["actions"], start, point)
                strict_provenance(trace["result"], engine, "rollout", point)
            if point:
                point_check(out, traces, probes)
        if case == "mobile_null_budget":
            compare_grid(arm["null"]["solve"], arm["cap"]["solve"], same_policy=True)
            for a, b in zip(arm["null"]["rollouts"], arm["cap"]["rollouts"], strict=True):
                compare_rollout(a, b)
    py, rs = (row["arms"][m] for m in ENGINES)
    for label in payloads:
        compare_grid(py[label]["solve"], rs[label]["solve"])
        for a, b in zip(py[label]["rollouts"], rs[label]["rollouts"], strict=True):
            compare_rollout(a, b, point=point)
        if point:
            a, b = (out[label]["solve"]["result"]["target_lqr"] for out in (py, rs))
            for k in ("x", "u", "p", "k", "rho"):
                np.testing.assert_allclose(a[k], b[k], atol=1e-8, rtol=1e-7)


def observe(h, case):
    payloads, probes = problem_for(case)
    arms = {}
    for engine in ENGINES:
        arms[engine] = {}
        for label, p in payloads.items():
            r = send(h, "solve", p, engine)
            observed = reduced(r, True)
            token = r["result"]["solution_token"]
            traces = [
                reduced(
                    send(
                        h,
                        "rollout",
                        p,
                        engine,
                        solution_token=token,
                        initial_state=x,
                        horizon=0.75,
                        step=0.0625,
                    ),
                    False,
                )
                for x in probes
            ]
            arms[engine][label] = {"solve": observed, "rollouts": traces}
    return {
        "case": case,
        "payloads": payloads,
        "payload_sha256": sha(canonical(payloads)),
        "probes": probes,
        "engine_order": list(ENGINES),
        "arms": arms,
    }


def run_case(h, case, artifact):
    row = {
        **observe(h, case),
        "identity": artifact,
        "browser": h.version,
        "browser_kind": os.getenv("CONTROLLAB_BROWSER", "chromium"),
    }
    validate(row)
    assert row["browser_kind"] == "chromium" and re.fullmatch(
        r"[0-9]+(?:\.[0-9]+){1,3}", row["browser"]
    )
    directory = Path(os.environ["CONTROLLAB_COV15_ADAPT_EVIDENCE"])
    raw = canonical(row) + b"\n"
    path = directory / (case + ".json")
    with path.open("xb") as f:
        f.write(raw)
    with path.with_suffix(".sha256").open("x") as f:
        f.write(sha(raw) + "\n")


@pytest.fixture(scope="module")
def artifact():
    value = identity()
    Path(os.environ["CONTROLLAB_COV15_ADAPT_EVIDENCE"]).mkdir(parents=True, exist_ok=False)
    return value


def test_rust_cov15_adapt_mobile_null_budget(browser_harness, artifact):  # noqa: F811
    run_case(browser_harness, "mobile_null_budget", artifact)


@pytest.mark.parametrize("mode,level", PROFILES, ids=[f"{g}-level{n}" for g, n in PROFILES])
def test_rust_cov15_adapt_coarse_refined(browser_harness, artifact, mode, level):  # noqa: F811
    run_case(browser_harness, f"{mode}-level{level}", artifact)


def test_rust_cov15_adapt_point_tensor3(browser_harness, artifact):  # noqa: F811
    run_case(browser_harness, "point_tensor3", artifact)
