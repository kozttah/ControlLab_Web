"""Private JOINT04 capture and independent scientific replay.

Raw actual RPCs stay in the ephemeral runner; no synthetic Worker evidence.
"""

import argparse
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
import hashlib
from itertools import product
from uuid import uuid4
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

import numpy as np
import pytest

from scripts.browser_harness import BrowserHarness, browser_harness  # noqa: F401
from control_lab.core.meshless import MeshlessProblem
from tests.oracles.test_rust_cov15_joint_oracle import (
    PHYSICAL,
    physical_bounds,
    check_stage_counts,
    frozen_digest,
    portable_hash,
)
from tests.unit.f7 import rust_point_joint_browser as f7
from tests.unit.f7 import rust_point_joint_absent_browser as absent
from tests.unit.f7.rust_cov_route_browser import send

MODES = ("joint-actor", "joint-enum", "refit-enum")
COSTS = (
    "unit-zero",
    "quadratic-zero",
    "quadratic-quadratic",
    "symbolic-zero",
    "unit-quadratic",
    "symbolic-quadratic",
)
TERMS = ("R", "B", "RB", "C", "RBC", "D", "RBCD", "E", "RBCDE")
MATRIX = tuple(product(MODES, COSTS, TERMS))
EXTRAS = (
    "critic_only",
    "legacy_with_weights",
    "auto_python",
    "unsupported_de",
    "unsupported_cde",
    "missing_marker",
    "missing_domain",
    "missing_terminal",
    "missing_retained",
    "missing_mlp_vjp",
    "absent_wasm_http404",
    "joint_cancel_vi_retry",
    "joint_cancel_actor_retry",
    "refit_cancel_retry",
    "enum_diagnostic",
    "wrong_stage_credit",
    "global_stage_sums",
)
CASES = {f"matrix-{'-'.join(x)}": x for x in MATRIX} | {x: None for x in EXTRAS}
DIST = Path("web/dist")
ATOL = RTOL = 1e-8


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def exact_wire(actual, expected):
    if isinstance(expected, dict):
        assert type(actual) is dict and set(actual) == set(expected)
        for k, v in expected.items():
            exact_wire(actual[k], v)
    elif isinstance(expected, (list, tuple)):
        assert isinstance(actual, (list, tuple)) and len(actual) == len(expected)
        for a, b in zip(actual, expected, strict=True):
            exact_wire(a, b)
    elif type(expected) in (float, int):
        assert (
            type(actual) in (float, int)
            and math.isfinite(actual)
            and math.isfinite(expected)
            and actual == expected
        )
    else:
        assert type(actual) is type(expected) and actual == expected


def identity():
    pin = Path(os.environ["CONTROLLAB_COV15_JOINT_PIN"])
    directory = Path(os.environ["CONTROLLAB_COV15_JOINT_EVIDENCE"])
    assert not pin.is_symlink() and not directory.is_symlink()
    assert not pin.resolve().is_relative_to(directory.resolve())
    expected = json.loads(pin.read_bytes())
    raw = (DIST / "release-manifest.json").read_bytes()
    assets = json.loads(raw)["assets"]
    expected_paths = {x["path"] for x in assets}
    # Verify the current release inventory, including the separately bundled EPI Worker.
    assert len(assets) == len(expected_paths) == 49
    assert "worker/epi_worker.js" in expected_paths
    actual_paths = {p.relative_to(DIST).as_posix() for p in DIST.rglob("*") if p.is_file()} - {
        "release-manifest.json"
    }
    assert expected_paths == actual_paths
    for a in assets:
        p = Path(a["path"])
        f = DIST / p
        assert not p.is_absolute() and ".." not in p.parts and f.is_file() and not f.is_symlink()
        assert f.resolve().is_relative_to(DIST.resolve())
        assert f.stat().st_size == a["size"] and sha(f.read_bytes()) == a["sha256"]
    actual = {
        "source_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "source_tree": subprocess.check_output(["git", "write-tree"], text=True).strip(),
        "manifest_sha256": sha(raw),
    }
    assert expected == actual
    subprocess.run(["git", "diff", "--exit-code", "HEAD"], check=True, capture_output=True)
    subprocess.run(
        [
            "git",
            "ls-files",
            "--error-unmatch",
            "tests/wasm/test_rust_cov15_joint.py",
            "tests/performance/test_rust_cov15_joint_evidence.py",
            "tests/oracles/test_rust_cov15_joint_oracle.py",
        ],
        check=True,
        capture_output=True,
    )
    return actual


def typed_problem(observed, expected):
    p = MeshlessProblem.from_dict(expected)
    normalized = p.to_dict()
    exact_wire(observed, normalized)
    assert canonical(MeshlessProblem.from_dict(observed).to_dict()) == canonical(normalized)
    return p


def normalize_network(net):
    assert set(net) == {"weights", "biases"}
    out = {}
    for k in ("weights", "biases"):

        def numbers(xs):
            if isinstance(xs, list):
                return [numbers(x) for x in xs]
            assert type(xs) in (int, float) and math.isfinite(xs)
            return float(xs)

        out[k] = numbers(net[k])
    return out


def hashes(out, p, frozen=None):
    weights = out["weights"]
    actor, critic = normalize_network(weights["actor"]), normalize_network(weights["critic"])
    assert out["weights_hash"] == weights["weights_hash"] == portable_hash([actor, critic])
    cfg = p.to_dict()
    battery = cfg.pop("test_battery")
    use_local = cfg["target"].pop("use_local_lqr")
    synthesis = portable_hash(cfg)
    assert weights["synthesis_hash"] == synthesis
    for k in ("actor_loss", "actor_hidden_layers"):
        cfg.pop(k, None)
    assert weights["critic_config_hash"] == portable_hash(cfg)
    assert weights["critic_weights_hash"] == portable_hash(critic)
    digest = frozen_digest(critic)
    assert out["validation"]["critic_hash"] == digest
    assert out["history"] and all(h["critic_hash"] == digest for h in out["history"])
    if frozen is not None:
        assert out["vi_history"] == [{"stop_reason": "reused_critic", "critic_hash": digest}]
        exact_wire(weights["critic"], frozen["critic"])
        assert weights["critic_weights_hash"] == frozen["critic_weights_hash"]
        assert weights["critic_config_hash"] == frozen["critic_config_hash"]
    else:
        last = out["vi_history"][-1]
        assert last["stop_reason"] == "epoch_limit" and last["final_critic_hash"] == digest
        assert [x["epoch"] for x in out["vi_history"]] == list(range(1, p.training.updates + 1))
        assert last["final_teacher_evaluations"] > 0
    battery["use_local_lqr"] = use_local
    expected_battery = portable_hash([synthesis, weights["weights_hash"], battery])
    assert (
        out["diagnostic_hash"]
        == out["diagnostic"]["battery_hash"]
        == out["workspace_snapshot"]["diagnostic"]["battery_hash"]
        == expected_battery
    )
    exact_wire(out["workspace_snapshot"]["snapshot"], weights)


def scientific_compare(a, b, path=()):
    # Explicitly remove only validated independent hashes / runtime timing in
    # their documented history/diagnostic paths. No recursive generic key drop.
    if isinstance(a, dict):
        assert isinstance(b, dict) and set(a) == set(b)
        for k, v in a.items():
            if (
                path
                and path[0] in {"history", "vi_history", "validation"}
                and k in {"critic_hash", "final_critic_hash"}
            ):
                assert isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
                assert isinstance(b[k], str) and re.fullmatch("[0-9a-f]{64}", b[k])
                continue
            if path == ("diagnostic",) and k in {
                "battery_hash",
                "mean_decision_latency_seconds",
                "mean_actor_latency_seconds",
            }:
                continue
            scientific_compare(v, b[k], (*path, k))
    elif isinstance(a, list):
        assert isinstance(b, list) and len(a) == len(b)
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            scientific_compare(x, y, (*path, i))
    elif type(a) in (int, float):
        assert type(b) in (int, float) and math.isfinite(a) and math.isfinite(b)
        if (
            type(a) is int
            and type(b) is int
            and path
            and path[0] not in {"actor", "critic", "target_lqr"}
        ):
            assert a == b
        else:
            np.testing.assert_allclose(a, b, atol=ATOL, rtol=RTOL)
    else:
        assert type(a) is type(b) and a == b


def request_response(record, payload, operation, engine, *, phase=None, weights=None, extra=None):
    req, r = record["request"], record["response"]
    assert set(req) == {
        "api_version",
        "request_id",
        "project_id",
        "project_revision",
        "operation",
        "payload",
        "options",
        "timeout_policy",
    }
    assert req["operation"] == "optimal_control." + operation
    assert req["api_version"] == r["api_version"] == "1.0"
    assert type(req["request_id"]) is str and req["request_id"]
    assert req["request_id"] == r["request_id"]
    assert req["project_id"] == r["project_id"] == "cov13-route"
    assert type(req["project_revision"]) is int and type(r["project_revision"]) is int
    assert req["project_revision"] == r["project_revision"] == 0
    exact_wire(req["options"], {})
    exact_wire(req["timeout_policy"], {"hard_timeout_ms": 120000})
    expected = {"problem": payload}
    if engine is not None:
        expected["engine"] = engine
    if phase is not None:
        expected["phase"] = phase
    if weights is not None:
        expected["weights"] = weights
    if extra:
        assert not set(extra) & set(expected)
        expected.update(extra)
    exact_wire(req["payload"], expected)
    return r


def success(r, operation="meshless_train"):
    assert r["status"] in {"success", "warning"} and r["error"] is None
    assert r["provenance"]["algorithm"] == "optimal_control." + operation
    out = r["result"]
    assert type(out) is dict
    if operation == "meshless_train":
        assert out["engine_provenance"]["task_id"] == r["request_id"]
    if "diagnostic" in out:
        status = out["diagnostic"]["status"]
        assert status in {"completed_with_issues", "completed_without_issues"}
        assert out["workspace_snapshot"]["diagnostic"]["status"] == status
    return out


def check_rpc(record, payload, engine, *, phase=None, weights=None, invalid=False):
    r = request_response(record, payload, "meshless_train", engine, phase=phase, weights=weights)
    if invalid:
        assert (
            r["status"] == "failure"
            and r["result"] is None
            and r["error"]["code"] == "VALIDATION_ERROR"
        )
        assert "quadrático" in r["error"]["message"]
        return None
    out = success(r)
    if "workspace_snapshot" in out:
        workspace = out["workspace_snapshot"]
        typed_problem(workspace["problem"], payload)
        if engine is None:
            assert "engine_selection" not in workspace and "engine_provenance" not in workspace
        else:
            assert workspace["engine_selection"] == engine
            before, after = workspace["engine_provenance"], out["engine_provenance"]
            for key in (
                "task_id",
                "engine_requested",
                "engine_effective",
                "execution_verified",
                "executed_in_rust",
                "wasm_available",
                "mixed_path",
                "fallback_reason",
            ):
                exact_wire(before[key], after[key])
            assert set(before["stages"]) == set(after["stages"])

            # Physical bridge timing/transport may be attached to the immediate
            # Worker response; portable snapshot must retain exact science counts.
            def science(counts):
                return {
                    key: value for key, value in counts.items() if not key.startswith("bridge_")
                }

            exact_wire(science(before["operation_counts"]), science(after["operation_counts"]))
            for key in before["stages"]:
                a, b = before["stages"][key], after["stages"][key]
                for field in (
                    "stage",
                    "task_id",
                    "engine_requested",
                    "engine_effective",
                    "executed_in_rust",
                    "wasm_available",
                    "mixed_path",
                    "fallback_reason",
                ):
                    exact_wire(a[field], b[field])
                exact_wire(science(a["operation_counts"]), science(b["operation_counts"]))
    return out


def envelope_pair(a, b):
    for key in ("status", "warnings", "assumptions", "diagnostics"):
        exact_wire(a[key], b[key])
    assert a["provenance"]["algorithm"] == b["provenance"]["algorithm"]
    if a["result"] is not None:
        assert a["result"].get("status") == b["result"].get("status")
        if "diagnostic" in a["result"]:
            assert a["result"]["diagnostic"]["status"] == b["result"]["diagnostic"]["status"]


def refusal(record, payload, engine, code, *, phase=None, weights=None, extra=None, params=None):
    r = request_response(
        record, payload, "meshless_train", engine, phase=phase, weights=weights, extra=extra
    )
    assert r["status"] == "failure" and r["result"] is None
    assert r["error"]["code"] == code and type(r["error"]["message"]) is str
    if params is not None:
        for k, v in params.items():
            exact_wire(r["error"]["parameters"][k], v)
    return r


def strict_python(out, *, refit=False, critic=False, engine="python"):
    p = out["engine_provenance"]
    assert p["engine_requested"] == engine and p["engine_effective"] == "python"
    assert (
        p["execution_verified"] is True
        and p["executed_in_rust"] is False
        and p["wasm_available"] is False
        and p["mixed_path"] is False
    )
    fallback = None if engine == "python" else "auto_profile_not_promoted"
    assert p["fallback_reason"] == fallback
    expected = {"critic_teacher" if refit else "critic_vi"}
    if not critic:
        expected.add("actor_refine")
    assert set(p["stages"]) == expected
    sums = Counter()
    for key, stage in p["stages"].items():
        assert (
            stage["stage"] == key
            and stage["task_id"] == p["task_id"]
            and stage["engine_requested"] == engine
        )
        assert (
            stage["engine_effective"] == "python"
            and stage["executed_in_rust"] is False
            and stage["wasm_available"] is False
            and stage["mixed_path"] is False
            and stage["fallback_reason"] == fallback
        )
        counts = stage["operation_counts"]
        assert all(
            not k.startswith(("rust_", "wasm_", "bridge_")) and type(v) is int and v >= 0
            for k, v in counts.items()
        )
        sums.update(counts)
    assert all(type(v) is int and v >= 0 for v in p["operation_counts"].values())
    assert dict(sums) == p["operation_counts"]


def bridge_counts(p, refit):
    a = p["stages"]["actor_refine"]["operation_counts"]
    t = p["stages"]["critic_teacher" if refit else "critic_vi"]["operation_counts"]
    for stage in (a, t):
        assert stage["bridge_copy_bytes"] > 0 and stage["bridge_measured_us"] >= 0
        for k in (
            "rk4",
            "retained_rk4",
            "vjp",
            "retained_vjp",
            "greedy",
            "gn",
            "greedy_callback",
            "gn_callback",
            "compose",
            "forward",
            "networkVjp",
            "trajectory",
        ):
            c = stage.get("bridge_" + k + "_calls", 0)
            n = stage.get("bridge_" + k + "_rows", 0)
            assert (c == 0) == (n == 0) and c <= n

    def total(k):
        return a.get(k, 0) + t.get(k, 0)

    assert (
        0
        < total("rust_domain_rk4_rows")
        <= total("bridge_rk4_rows") + total("bridge_retained_rk4_rows")
    )
    assert (
        0
        < total("rust_actor_vjp_rows")
        <= total("bridge_vjp_rows") + total("bridge_retained_vjp_rows")
    )
    assert 0 < total("rust_saved_rk4_rows") <= total("bridge_retained_vjp_rows")
    assert t["bridge_retained_rk4_rows"] > 0 and t["bridge_retained_vjp_rows"] > 0
    assert not t.get("bridge_forward_rows") and not t.get("bridge_networkVjp_rows")
    assert a["bridge_forward_rows"] >= a["rust_actor_mlp_forward_rows"] > 0
    assert a["bridge_networkVjp_rows"] >= a["rust_actor_mlp_vjp_rows"] > 0
    assert total("bridge_greedy_calls") == total("rust_greedy_calls") == 0


def precursor(record, payload):
    out = check_rpc(record, payload, "python", phase="critic")
    strict_python(out, critic=True)
    assert "weights" not in out and "diagnostic" not in out
    frozen = out["critic_snapshot"]
    p = typed_problem(out["problem"], payload)
    cfg = p.to_dict()
    for k in ("test_battery", "actor_loss", "actor_hidden_layers"):
        cfg.pop(k, None)
    del cfg["target"]["use_local_lqr"]
    assert frozen["critic_config_hash"] == portable_hash(cfg)
    assert frozen["critic_weights_hash"] == portable_hash(normalize_network(frozen["critic"]))
    return frozen


def check_diagnostic(out, payload, mode):
    diag, target = out["diagnostic"], out["target_lqr"]
    assert diag["decisions"] > 0 and diag["executed"] == diag["requested"] == len(
        payload["test_battery"]["initial_states"]
    )
    assert len(diag["runs"]) == diag["executed"]
    assert "rows" not in diag  # RPC exposes only the canonical runs list.
    for key in (
        "requested",
        "executed",
        "decisions",
        "arrived",
        "windows_completed",
        "uninterrupted",
    ):
        assert type(diag[key]) is int and diag[key] >= 0
    assert diag["arrived"] == sum(r["reached"] for r in diag["runs"])
    assert diag["windows_completed"] == sum(r["window_completed"] for r in diag["runs"])
    assert diag["uninterrupted"] == sum(r["stayed"] for r in diag["runs"])
    assert diag["status"] == (
        "completed_without_issues"
        if all(r["stayed"] for r in diag["runs"])
        else "completed_with_issues"
    )
    active = target["active"]
    pm = np.asarray(target["p"])
    spec = MeshlessProblem.from_dict(payload).test_battery
    for run, initial in zip(diag["runs"], payload["test_battery"]["initial_states"], strict=True):
        exact_wire(run["initial_state"], initial)
        exact_wire(run["states"][0], initial)
        exact_wire(run["times"][0], 0.0)
        error = np.asarray(initial)[active] - np.asarray(target["x"])[active]
        assert error @ pm @ error > target["rho"]
        assert run["control_modes"][0] == "external" and run["actions"]
        assert len(run["states"]) == len(run["times"]) == len(run["actions"]) + 1
        assert len(run["control_modes"]) == len(run["actions"])
        assert set(run["control_modes"]) <= {"external", "lqr"}
        assert run["switches"] == sum(
            a != b for a, b in zip(run["control_modes"][:-1], run["control_modes"][1:], strict=True)
        )
        assert run["reason"] == run["stop_reason"]
        assert run["stop_reason"] in {
            "arrival_timeout",
            "observation_complete",
            "domain_exit",
            "invalid_action",
            "no_admissible_action",
            "numerical_failure",
        }
        assert all(
            type(run[key]) is bool
            for key in ("reached", "window_completed", "stayed", "final_in_target")
        )
        assert all(type(run[key]) is int and run[key] >= 0 for key in ("exits", "returns"))
        assert run["reached"] is (run["arrival_time"] is not None)
        assert run["window_completed"] is (
            run["reached"] and run["stop_reason"] == "observation_complete"
        )
        assert run["stayed"] is (run["window_completed"] and run["exits"] == 0)
        if run["reached"]:
            assert run["arrival_time"] in run["times"]
            assert 0 <= run["arrival_time"] <= spec.arrival_timeout + ATOL
            assert run["arrival_cost"] is not None and run["arrival_cost"] >= 0
            assert run["times"][-1] <= run["arrival_time"] + spec.post_contact_window + ATOL
        else:
            assert run["arrival_cost"] is None and run["times"][-1] <= spec.arrival_timeout + ATOL
        assert 0 <= run["outside_time"] <= run["times"][-1] + ATOL
        times = np.asarray(run["times"], dtype=float)
        assert np.isfinite(times).all() and np.all(np.diff(times) > 0)
        assert np.all(np.diff(times) <= payload["dt"] + ATOL)
        states, actions = np.asarray(run["states"]), np.asarray(run["actions"])
        assert states.shape == (len(times), len(initial)) and np.isfinite(states).all()
        for i, state_spec in enumerate(payload["states"]):
            assert np.all(states[:, i] >= state_spec["lower"] - ATOL)
            assert np.all(states[:, i] <= state_spec["upper"] + ATOL)
        assert (
            actions.shape == (len(times) - 1, len(payload["actions"]))
            and np.isfinite(actions).all()
        )
        for i, action_spec in enumerate(payload["actions"]):
            assert np.all(actions[:, i] >= action_spec["lower"] - ATOL)
            assert np.all(actions[:, i] <= action_spec["upper"] + ATOL)
            if mode.endswith("enum"):
                assert any(
                    abs(actions[0, i] - q) <= 1e-12
                    for q in np.linspace(
                        action_spec["lower"], action_spec["upper"], diag["action_points"]
                    )
                )
    if mode.endswith("enum"):
        assert diag["action_selection"] == "enumeration" and diag["candidate_evaluations"] > 0
    else:
        assert "candidate_evaluations" not in diag


def compare_outputs(py, rs, payload, mode, frozen=None):
    for out in (py, rs):
        p = typed_problem(out["problem"], payload)
        hashes(out, p, frozen)
        check_diagnostic(out, payload, mode)
    for part in ("actor", "critic"):
        scientific_compare(py["weights"][part], rs["weights"][part], (part,))
    for k in ("history", "vi_history", "validation", "diagnostic", "target_lqr"):
        scientific_compare(py[k], rs[k], (k,))


def validate_pair(
    records, payload, mode, terms, *, frozen=None, legacy=False, engines=("python", "rust_wasm")
):
    assert len(records) == 2
    refit = mode == "refit-enum"
    assert refit is (frozen is not None)
    outs = [
        check_rpc(
            record,
            payload,
            engine,
            phase="actor" if refit and not (legacy and i == 1) else None,
            weights=frozen,
        )
        for i, (record, engine) in enumerate(zip(records, engines, strict=True))
    ]
    envelope_pair(records[0]["response"], records[1]["response"])
    py, rs = outs
    strict_python(py, refit=refit, engine=engines[0] or "python")
    if engines[1] == "rust_wasm":
        check_stage_counts(rs["engine_provenance"], terms, refit=refit)
        bridge_counts(rs["engine_provenance"], refit)
    else:
        strict_python(rs, refit=refit, engine=engines[1] or "python")
    compare_outputs(py, rs, payload, mode, frozen)
    return py, rs


def validate_matrix(row):
    mode, cost, terms = CASES[row["case"]]
    payload = f7.joint_problem(mode, cost, terms)
    refit = mode == "refit-enum"
    invalid = cost in {"unit-quadratic", "symbolic-quadratic"}
    records = row["rpc"]
    assert len(records) == 2 + int(refit) and not row["faults"] and row["cancel"] is None
    frozen = None
    if refit:
        precursor_payload = deepcopy(payload)
        if invalid:
            precursor_payload["target"]["terminal_value"] = "zero"
        frozen = precursor(records[0], precursor_payload)
    pair = records[-2:]
    if invalid:
        for record, engine in zip(pair, ("python", "rust_wasm"), strict=True):
            check_rpc(
                record,
                payload,
                engine,
                phase="actor" if refit else None,
                weights=frozen,
                invalid=True,
            )
        envelope_pair(pair[0]["response"], pair[1]["response"])
    else:
        validate_pair(pair, payload, mode, terms, frozen=frozen)


def strict_auxiliary(out, *, refit):
    p = out["engine_provenance"]
    reason = "main_method_uses_python_for_point_target"
    assert p["engine_requested"] == "rust_wasm" and p["engine_effective"] == "hybrid"
    assert p["execution_verified"] is True and p["executed_in_rust"] is True
    assert p["wasm_available"] is True and p["mixed_path"] is True
    assert p["fallback_reason"] == reason
    principal = "critic_teacher" if refit else "critic_vi"
    stages = p["stages"]
    assert set(stages) == {principal, "actor_refine", "terminal_evaluation", "diagnose"}
    totals = Counter()
    for name, stage in stages.items():
        assert stage["stage"] == name and stage["task_id"] == p["task_id"]
        assert stage["engine_requested"] == "rust_wasm"
        counts = stage["operation_counts"]
        assert all(type(v) is int and v >= 0 for v in counts.values())
        totals.update(counts)
        native = {k for k in counts if k.startswith(("rust_", "wasm_"))}
        if name in (principal, "actor_refine"):
            assert not native and not any(k.startswith("bridge_") and v for k, v in counts.items())
            assert stage["engine_effective"] == "python" and stage["executed_in_rust"] is False
            assert stage["wasm_available"] is True
            assert stage["mixed_path"] is False and stage["fallback_reason"] == reason
        else:
            allowed = (
                {"rust_terminal_rows", "rust_terminal_batches"}
                if name == "terminal_evaluation"
                else {"rust_sim_rows", "rust_sim_ok_rows", "rust_sim_batches"}
            )
            assert native <= allowed and all(counts[k] > 0 for k in allowed)
            assert stage["wasm_available"] is True and stage["executed_in_rust"] is True
            has_host = any(k.startswith("python_") and v > 0 for k, v in counts.items())
            assert stage["mixed_path"] is has_host
            assert stage["engine_effective"] == ("hybrid" if has_host else "rust_wasm")
            assert stage["fallback_reason"] is None
            if name == "terminal_evaluation":
                physical_bounds(counts)
            else:
                assert counts["rust_sim_batches"] <= counts["rust_sim_rows"]
                assert counts["rust_sim_ok_rows"] <= counts["rust_sim_rows"]
    assert all(type(v) is int and v >= 0 for v in p["operation_counts"].values())
    assert dict(totals) == p["operation_counts"]


def strict_native_critic(out):
    p = out["engine_provenance"]
    assert p["engine_requested"] == "rust_wasm" and p["engine_effective"] == "hybrid"
    assert p["execution_verified"] is True and p["executed_in_rust"] is True
    assert p["wasm_available"] is True and p["mixed_path"] is True and p["fallback_reason"] is None
    assert set(p["stages"]) == {"critic_vi"}
    stage = p["stages"]["critic_vi"]
    assert stage["stage"] == "critic_vi" and stage["task_id"] == p["task_id"]
    assert stage["engine_requested"] == "rust_wasm" and stage["engine_effective"] == "hybrid"
    assert stage["executed_in_rust"] is True and stage["wasm_available"] is True
    assert stage["mixed_path"] is True and stage["fallback_reason"] is None
    counts = stage["operation_counts"]
    assert all(type(v) is int and v >= 0 for v in counts.values())
    assert {k for k in counts if k.startswith(("rust_", "wasm_"))} <= PHYSICAL
    assert all(type(v) is int and v >= 0 for v in p["operation_counts"].values())
    assert dict(counts) == p["operation_counts"]
    physical_bounds(counts)
    for key in (
        "rust_domain_rk4_rows",
        "rust_saved_rk4_rows",
        "rust_actor_vjp_rows",
        "rust_terminal_rows",
    ):
        assert counts[key] > 0
    assert counts["bridge_retained_rk4_rows"] > 0 and counts["bridge_retained_vjp_rows"] > 0


def check_snapshot(out, payload):
    assert "weights" not in out and "diagnostic" not in out
    frozen = out["critic_snapshot"]
    p = typed_problem(out["problem"], payload)
    cfg = p.to_dict()
    for k in ("test_battery", "actor_loss", "actor_hidden_layers"):
        cfg.pop(k, None)
    del cfg["target"]["use_local_lqr"]
    assert frozen["critic_config_hash"] == portable_hash(cfg)
    assert frozen["critic_weights_hash"] == portable_hash(normalize_network(frozen["critic"]))
    last = out["vi_history"][-1]
    assert last["final_critic_hash"] == frozen_digest(normalize_network(frozen["critic"]))
    assert [h["epoch"] for h in out["vi_history"]] == list(range(1, p.training.updates + 1))
    return frozen


def normal_extra(row):
    case, records = row["case"], row["rpc"]
    assert not row["faults"] and row["cancel"] is None
    if case == "critic_only":
        assert len(records) == 3
        payload = f7.joint_problem("joint-enum", "quadratic-quadratic", "RBCDE")
        prepared = success(
            request_response(records[0], payload, "meshless_prepare", "rust_wasm"),
            "meshless_prepare",
        )
        assert "weights" not in prepared and "critic_snapshot" not in prepared
        assert not set(prepared["engine_capabilities"]["supported_stages"]) & {
            "vi",
            "actor",
            "critic_vi",
            "actor_refine",
        }
        frozen = precursor(records[1], payload)
        py = check_rpc(records[1], payload, "python", phase="critic")
        rs = check_rpc(records[2], payload, "rust_wasm", phase="critic")
        strict_native_critic(rs)
        native = check_snapshot(rs, payload)
        envelope_pair(records[1]["response"], records[2]["response"])
        scientific_compare(frozen["critic"], native["critic"], ("critic",))
        scientific_compare(py["vi_history"], rs["vi_history"], ("vi_history",))
    elif case == "legacy_with_weights":
        assert len(records) == 3
        payload = f7.joint_problem("refit-enum", "quadratic-quadratic", "RBCDE")
        frozen = precursor(records[0], payload)
        validate_pair(records[1:], payload, "refit-enum", "RBCDE", frozen=frozen, legacy=True)
    elif case == "auto_python":
        assert len(records) == 11
        forged = f7.joint_problem("joint-actor", "quadratic-zero", "RBCDE")
        refusal(
            records[0],
            forged,
            "rust_wasm",
            "VALIDATION_ERROR",
            extra={"point_joint_vi_attempted": True, "point_joint_vi_version": 1},
            params={"field": "payload"},
        )
        offset = 1
        for mode in MODES:
            payload = f7.joint_problem(mode, "quadratic-quadratic", "RBCDE")
            frozen = None
            if mode == "refit-enum":
                frozen = precursor(records[offset], payload)
                offset += 1
            for i, engine in ((1, "auto"), (2, None)):
                validate_pair(
                    [records[offset], records[offset + i]],
                    payload,
                    mode,
                    "RBCDE",
                    frozen=frozen,
                    engines=("python", engine),
                )
            offset += 3
        assert offset == len(records)
    elif case in {"unsupported_de", "unsupported_cde"}:
        assert len(records) == 7
        terms = "DE" if case == "unsupported_de" else "CDE"
        offset = 0
        for mode in MODES:
            payload = f7.joint_problem(mode, "quadratic-quadratic", terms)
            frozen = None
            if mode == "refit-enum":
                frozen = precursor(records[offset], payload)
                offset += 1
            pair = records[offset : offset + 2]
            py, rs = [
                check_rpc(
                    record,
                    payload,
                    engine,
                    phase="actor" if frozen is not None else None,
                    weights=frozen,
                )
                for record, engine in zip(pair, ("python", "rust_wasm"), strict=True)
            ]
            envelope_pair(pair[0]["response"], pair[1]["response"])
            strict_python(py, refit=frozen is not None)
            strict_auxiliary(rs, refit=frozen is not None)
            compare_outputs(py, rs, payload, mode, frozen)
            offset += 2
        assert offset == len(records)
    elif case == "enum_diagnostic":
        assert len(records) == 4
        outputs = []
        for i, mode in enumerate(("joint-actor", "joint-enum")):
            payload = f7.joint_problem(mode, "quadratic-zero", "RBCDE")
            outputs.append(validate_pair(records[i * 2 : i * 2 + 2], payload, mode, "RBCDE"))
        for actor, enum in zip(*outputs, strict=True):
            for k in ("actor", "critic"):
                scientific_compare(actor["weights"][k], enum["weights"][k], (k,))
            for k in ("history", "vi_history", "validation"):
                scientific_compare(actor[k], enum[k], (k,))
            assert "candidate_evaluations" not in actor["diagnostic"]
            assert enum["diagnostic"]["candidate_evaluations"] > 0
    elif case in {"wrong_stage_credit", "global_stage_sums"}:
        assert len(records) == 2
        payload = f7.joint_problem("joint-enum", "quadratic-zero", "RBCDE")
        _, rs = validate_pair(records, payload, "joint-enum", "RBCDE")
        prov = rs["engine_provenance"]
        mutants = []
        if case == "wrong_stage_credit":
            a = deepcopy(prov)
            k = "rust_actor_mlp_forward_rows"
            a["stages"]["critic_vi"]["operation_counts"][k] = a["stages"]["actor_refine"][
                "operation_counts"
            ].pop(k)
            mutants.append(a)
            a = deepcopy(prov)
            a["stages"]["critic_vi"]["executed_in_rust"] = False
            mutants.append(a)
            a = deepcopy(prov)
            a["stages"]["diagnose"]["operation_counts"]["rust_terminal_rows"] = 1
            a["operation_counts"]["rust_terminal_rows"] += 1
            mutants.append(a)
        else:
            key = "rust_actor_mlp_forward_rows"
            a = deepcopy(prov)
            del a["operation_counts"][key]
            mutants.append(a)
            a = deepcopy(prov)
            a["operation_counts"][key] += 1
            mutants.append(a)
            a = deepcopy(prov)
            a["operation_counts"][key] = True
            mutants.append(a)
            a = deepcopy(prov)
            a["stages"]["actor_refine"]["stage"] = "critic_vi"
            mutants.append(a)
        for mutant in mutants:
            with pytest.raises(AssertionError):
                check_stage_counts(mutant, "RBCDE")
    else:
        raise AssertionError("JOINT04 extra replay validator not yet implemented")


NORMAL_EXTRAS = {
    "critic_only",
    "legacy_with_weights",
    "auto_python",
    "unsupported_de",
    "unsupported_cde",
    "enum_diagnostic",
    "wrong_stage_credit",
    "global_stage_sums",
}


FAULT_MODES = {
    "missing_marker": ("marker_missing", "version_bool", "version_string", "version_float"),
    "missing_domain": ("missing_domain",),
    "missing_terminal": ("missing_terminal",),
    "missing_retained": ("missing_retained",),
    "missing_mlp_vjp": ("missing_mlp_vjp",),
    "absent_wasm_http404": ("404",),
}
CANCEL_MODES = {
    "joint_cancel_vi_retry": ("joint-actor", 2),
    "joint_cancel_actor_retry": ("joint-enum", 3),
    "refit_cancel_retry": ("refit-enum", 3),
}
MARKER_REPLACEMENTS = {
    "marker_missing": (b", point_joint_vi_attempted=True", b""),
    "version_bool": (b", point_joint_vi_version=1", b", point_joint_vi_version=True"),
    "version_string": (b", point_joint_vi_version=1", b", point_joint_vi_version='1'"),
    "version_float": (b", point_joint_vi_version=1", b", point_joint_vi_version=1.0"),
}
ABI_EXPORTS = {
    "missing_domain": b"cl_vi_rk4_domain_retain_batch",
    "missing_terminal": b"cl_terminal_lqr_batch",
    "missing_retained": b"cl_vi_rk4_retained_vjp_batch",
    "missing_mlp_vjp": b"cl_actor_mlp_vjp_batch",
}


def expected_fault(mode):
    worker_fault = mode in MARKER_REPLACEMENTS
    asset = "/worker/pyodide_worker.js" if worker_fault else "/wasm/optimal_control_rust.wasm"
    raw = (DIST / asset.lstrip("/")).read_bytes()
    if mode == "404":
        return {"asset": asset, "before": sha(raw), "status": 404}
    if worker_fault:
        old, new = MARKER_REPLACEMENTS[mode]
        assert raw.count(old) == 1
    else:
        old = ABI_EXPORTS[mode]
        new = b"x" + old[1:]
        assert len(old) == len(new) and old in raw
    faulted = raw.replace(old, new)
    assert faulted != raw
    return {
        "asset": asset,
        "before": sha(raw),
        "after": sha(faulted),
        "before_bytes": len(raw),
        "after_bytes": len(faulted),
        "replacements": raw.count(old),
        "status": 200,
        "fault": mode,
    }


def validate_fault_group(mode, records, hits):
    assert hits and isinstance(hits, list)
    expected = expected_fault(mode)
    for hit in hits:
        exact_wire(hit, expected)
    marker = mode in MARKER_REPLACEMENTS
    assert len(records) == (6 if marker else 5)
    payload = f7.joint_problem("joint-actor", "quadratic-quadratic", "RBCDE")
    refusal(
        records[0], payload, "rust_wasm", "UNSUPPORTED_MODEL", params={"reason": "wasm_unavailable"}
    )
    refusal(
        records[1],
        payload,
        "rust_wasm",
        "VALIDATION_ERROR",
        extra={"point_joint_vi_attempted": True, "point_joint_vi_version": 1},
        params={"field": "payload"},
    )
    py = check_rpc(records[2], payload, "python")
    strict_python(py)
    problem = typed_problem(py["problem"], payload)
    hashes(py, problem)
    check_diagnostic(py, payload, "joint-actor")
    refit = f7.joint_problem("refit-enum", "quadratic-quadratic", "RBCDE")
    frozen = precursor(records[3], refit)
    if marker:
        # Actual order is Rust first then Python, but the scientific reference
        # comparison is independent and keeps request order already checked.
        validate_pair([records[5], records[4]], refit, "refit-enum", "RBCDE", frozen=frozen)
    else:
        refusal(
            records[4],
            refit,
            "rust_wasm",
            "UNSUPPORTED_MODEL",
            phase="actor",
            weights=frozen,
            params={"reason": "wasm_unavailable"},
        )


def validate_faults(row):
    assert row["cancel"] is None
    modes = FAULT_MODES[row["case"]]
    assert len(row["faults"]) == len(modes)
    offset = 0
    for mode, group in zip(modes, row["faults"], strict=True):
        assert set(group) == {"mode", "hits"} and group["mode"] == mode
        n = 6 if mode in MARKER_REPLACEMENTS else 5
        validate_fault_group(mode, row["rpc"][offset : offset + n], group["hits"])
        offset += n
    assert offset == len(row["rpc"])


def validate_cancel(row):
    assert not row["faults"]
    mode, total = CANCEL_MODES[row["case"]]
    payload = f7.joint_problem(mode, "quadratic-quadratic", "RBCDE")
    payload["actor_loss"]["refinement"]["epochs"] = 3
    assert payload["training"]["updates"] == 2
    refit = mode == "refit-enum"
    records = row["rpc"]
    assert len(records) == 3 + int(refit)
    frozen = precursor(records[0], payload) if refit else None
    stopped = row["cancel"]
    assert set(stopped) == {"accepted", "completed", "total"}
    assert stopped["accepted"] is True and type(stopped["completed"]) is int
    assert type(stopped["total"]) is int and stopped["total"] == total
    assert 1 <= stopped["completed"] <= total
    offset = int(refit)
    rejected = refusal(
        records[offset],
        payload,
        "rust_wasm",
        "CANCELLED",
        phase="actor" if refit else None,
        weights=frozen,
    )
    assert rejected["provenance"]["algorithm"] == "optimal_control.meshless_train"
    parameters = rejected["error"]["parameters"]
    assert set(parameters) == {"reason", "worker_generation"}
    assert parameters["reason"] == "forced_cancel_terminate"
    assert type(parameters["worker_generation"]) is int and parameters["worker_generation"] >= 0
    # Retry order Rust then Python on same external snapshot, no policy from
    # the cancelled request; IDs checked per actual pair and across case.
    validate_pair([records[offset + 2], records[offset + 1]], payload, mode, "RBCDE", frozen=frozen)


def validate_row(row):
    assert set(row) == {"case", "identity", "browser", "browser_kind", "rpc", "faults", "cancel"}
    assert row["case"] in CASES and row["browser_kind"] == "chromium"
    assert re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", row["browser"])
    assert row["rpc"] and isinstance(row["faults"], list)
    for record in row["rpc"]:
        assert (
            set(record) == {"request", "response"}
            and isinstance(record["request"], dict)
            and isinstance(record["response"], dict)
        )
    if CASES[row["case"]] is not None:
        validate_matrix(row)
    elif row["case"] in NORMAL_EXTRAS:
        normal_extra(row)
    elif row["case"] in FAULT_MODES:
        validate_faults(row)
    elif row["case"] in CANCEL_MODES:
        validate_cancel(row)
    else:
        raise AssertionError("JOINT04 unknown extra")
    assert len({r["request"]["request_id"] for r in row["rpc"]}) == len(row["rpc"])


@contextmanager
def capture(versions=None):
    original = BrowserHarness.rpc
    records = []

    def observed(self, request, commit=False):
        if versions is not None:
            versions.add(self.version)
        before = deepcopy(request)
        response = original(self, request, commit=commit)
        records.append({"request": before, "response": deepcopy(response)})
        return response

    BrowserHarness.rpc = observed
    try:
        yield records
    finally:
        BrowserHarness.rpc = original


@pytest.fixture(scope="module")
def artifact():
    actual = identity()
    Path(os.environ["CONTROLLAB_COV15_JOINT_EVIDENCE"]).mkdir(parents=True, exist_ok=False)
    return actual


def emit(case, artifact, h, records, fault_rows=None, cancel=None):
    row = {
        "case": case,
        "identity": artifact,
        "browser": h if isinstance(h, str) else h.version,
        "browser_kind": "chromium",
        "rpc": records,
        "faults": fault_rows or [],
        "cancel": cancel,
    }
    validate_row(row)
    path = Path(os.environ["CONTROLLAB_COV15_JOINT_EVIDENCE"]) / (case + ".json")
    raw = canonical(row) + b"\n"
    with path.open("xb") as f:
        f.write(raw)
    with path.with_suffix(".sha256").open("x") as f:
        f.write(sha(raw) + "\n")


@pytest.mark.parametrize("mode,cost_mode,terms", MATRIX, ids=["-".join(x) for x in MATRIX])
def test_rust_cov15_joint_matrix(browser_harness, artifact, mode, cost_mode, terms):  # noqa: F811
    with capture() as records:
        f7.matrix_case(browser_harness, mode, cost_mode, terms)
    emit(f"matrix-{mode}-{cost_mode}-{terms}", artifact, browser_harness, records)


def test_rust_cov15_joint_critic_only(browser_harness, artifact):  # noqa: F811
    with capture() as records:
        f7.test_rust_cov15_joint_critic_only(browser_harness)
    emit("critic_only", artifact, browser_harness, records)


def test_rust_cov15_joint_legacy_with_weights(browser_harness, artifact):  # noqa: F811
    with capture() as records:
        f7.test_rust_cov15_joint_legacy_with_weights(browser_harness)
    emit("legacy_with_weights", artifact, browser_harness, records)


def test_rust_cov15_joint_auto_python(browser_harness, artifact):  # noqa: F811
    with capture() as records:
        f7.test_rust_cov15_joint_auto_python(browser_harness)
    emit("auto_python", artifact, browser_harness, records)


def test_rust_cov15_joint_unsupported_de(browser_harness, artifact):  # noqa: F811
    with capture() as records:
        f7.test_rust_cov15_joint_unsupported_de(browser_harness)
    emit("unsupported_de", artifact, browser_harness, records)


def test_rust_cov15_joint_unsupported_cde(browser_harness, artifact):  # noqa: F811
    with capture() as records:
        f7.test_rust_cov15_joint_unsupported_cde(browser_harness)
    emit("unsupported_cde", artifact, browser_harness, records)


def fault_capture(case, artifact):
    versions = set()
    collected = []
    for mode in FAULT_MODES[case]:
        # Actual F7 helper opens separate faulted origin, and captures observed
        # served asset hashes. Independent validator recomputes from pinned bytes.
        collected.append({"mode": mode, "hits": None})
    with capture(versions) as records:
        for group in collected:
            observed = absent.failure_case(group["mode"])
            group["hits"] = deepcopy(observed["faults"])
    assert len(versions) == 1
    emit(case, artifact, next(iter(versions)), records, collected)


def fault_output_pair(case):
    assert case in FAULT_MODES
    directory = Path(os.environ["CONTROLLAB_COV15_JOINT_EVIDENCE"])
    assert directory.is_dir() and not directory.is_symlink()
    return directory, directory / (case + ".json"), directory / (case + ".sha256")


def fault_capture_process(case, artifact):
    # The module-scoped healthy BrowserHarness is still active when these
    # tests run. Playwright sync cannot open a nested manager on that
    # thread. A new Python process isolates the REAL faulted origin,
    # with the exact same pinned product, workload and F7 assertions.
    directory, raw_path, side_path = fault_output_pair(case)
    before = {p.name for p in directory.iterdir()}
    assert not {raw_path.name, side_path.name} & before
    child = subprocess.run(
        [sys.executable, "-m", "tests.wasm.test_rust_cov15_joint", "--private-fault-case", case],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    assert child.returncode == 0, "isolated real fault case failed"
    assert {p.name for p in directory.iterdir()} == before | {raw_path.name, side_path.name}
    assert all(p.is_file() and not p.is_symlink() for p in (raw_path, side_path))
    raw = raw_path.read_bytes()
    row = json.loads(raw)
    assert raw == canonical(row) + b"\n" and side_path.read_bytes() == sha(raw).encode() + b"\n"
    assert row["case"] == case and row["identity"] == artifact
    validate_row(row)


def cancel_capture(case, artifact, h):
    mode, total = CANCEL_MODES[case]
    p = f7.joint_problem(mode, "quadratic-quadratic", "RBCDE")
    p["actor_loss"]["refinement"]["epochs"] = 3
    assert p["training"]["updates"] == 2
    with capture() as records:
        frozen = f7.frozen_critic(h, p) if mode == "refit-enum" else None
        original = deepcopy(frozen)
        args = {"phase": "actor", "weights": frozen} if frozen else {}
        req = {
            "api_version": "1.0",
            "request_id": str(uuid4()),
            "project_id": "cov13-route",
            "project_revision": 0,
            "operation": "optimal_control.meshless_train",
            "payload": {"problem": p, "engine": "rust_wasm", **args},
            "options": {},
            "timeout_policy": {"hard_timeout_ms": 120000},
        }
        before = deepcopy(req)
        stopped = h.page.evaluate(
            """async ({req,total}) => {
                let completed=null, stop;
                const done=new Promise(resolve=>stop=resolve);
                const unsubscribe=app.client.subscribeMeshlessProgress(e=>{
                  if (e.request_id!==req.request_id || e.progress.kind!=='meshless_train' ||
                      e.progress.total!==total || e.progress.completed<1 || completed!==null) return;
                  completed=e.progress.completed;
                  stop(app.client.cancel(req.request_id,{forceTerminate:true}));
                });
                try {
                  const response=await app.client.execute(req,{commitOnSuccess:false});
                  return {completed,total,response,accepted:completed!==null&&await done};
                } finally {unsubscribe();}
            }""",
            {"req": req, "total": total},
        )
        records.append({"request": before, "response": deepcopy(stopped["response"])})
        send(h, "meshless_train", p, "rust_wasm", **args)
        send(h, "meshless_train", p, "python", **args)
        assert frozen == original
    summary = {k: stopped[k] for k in ("accepted", "completed", "total")}
    emit(case, artifact, h, records, cancel=summary)


def test_rust_cov15_joint_missing_marker(artifact):
    fault_capture_process("missing_marker", artifact)


def test_rust_cov15_joint_missing_domain(artifact):
    fault_capture_process("missing_domain", artifact)


def test_rust_cov15_joint_missing_terminal(artifact):
    fault_capture_process("missing_terminal", artifact)


def test_rust_cov15_joint_missing_retained(artifact):
    fault_capture_process("missing_retained", artifact)


def test_rust_cov15_joint_missing_mlp_vjp(artifact):
    fault_capture_process("missing_mlp_vjp", artifact)


def test_rust_cov15_joint_absent_wasm_http404(artifact):
    fault_capture_process("absent_wasm_http404", artifact)


def test_rust_cov15_joint_joint_cancel_vi_retry(browser_harness, artifact):  # noqa: F811
    cancel_capture("joint_cancel_vi_retry", artifact, browser_harness)


def test_rust_cov15_joint_joint_cancel_actor_retry(browser_harness, artifact):  # noqa: F811
    cancel_capture("joint_cancel_actor_retry", artifact, browser_harness)


def test_rust_cov15_joint_refit_cancel_retry(browser_harness, artifact):  # noqa: F811
    cancel_capture("refit_cancel_retry", artifact, browser_harness)


def test_rust_cov15_joint_enum_diagnostic(browser_harness, artifact):  # noqa: F811
    with capture() as records:
        f7.test_rust_cov15_joint_enum_diagnostic(browser_harness)
    emit("enum_diagnostic", artifact, browser_harness, records)


def test_rust_cov15_joint_wrong_stage_credit(browser_harness, artifact):  # noqa: F811
    with capture() as records:
        f7.matrix_case(browser_harness, "joint-enum", "quadratic-zero", "RBCDE")
    emit("wrong_stage_credit", artifact, browser_harness, records)


def test_rust_cov15_joint_global_stage_sums(browser_harness, artifact):  # noqa: F811
    with capture() as records:
        f7.matrix_case(browser_harness, "joint-enum", "quadratic-zero", "RBCDE")
    emit("global_stage_sums", artifact, browser_harness, records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-fault-case", required=True, choices=tuple(FAULT_MODES))
    arguments = parser.parse_args()
    actual_identity = identity()
    _, raw_path, side_path = fault_output_pair(arguments.private_fault_case)
    assert all(not p.exists() and not p.is_symlink() for p in (raw_path, side_path))
    fault_capture(arguments.private_fault_case, actual_identity)
