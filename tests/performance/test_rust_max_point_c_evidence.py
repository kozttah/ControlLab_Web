"""Refuse missing/incomplete C-point real Worker corpus; replay F9 scientific assertions."""

import hashlib
import json
import os
from pathlib import Path

from tests.wasm.test_rust_max_point_c import artifact_identity, PROFILES, validate

CASES = {f"positive-{terminal}-{terms}" for terminal, terms in PROFILES} | {
    "negative-missing_domain",
    "negative-missing_terminal",
    "negative-404",
    "cancel-retry",
    "unsupported",
}


def test_rust_max_point_c_corpus():
    directory = Path(os.getenv("CONTROLLAB_MAX11D_EVIDENCE", "reports/max11d-point-c"))
    assert {p.stem for p in directory.glob("*.json")} == CASES, (
        "Missing or unexpected real Worker evidence"
    )
    assert {p.stem for p in directory.glob("*.sha256")} == CASES
    identity = artifact_identity()
    browsers = set()
    for case in sorted(CASES):
        raw = (directory / (case + ".json")).read_bytes()
        assert (
            hashlib.sha256(raw).hexdigest() == (directory / (case + ".sha256")).read_text().strip()
        )
        row = json.loads(raw)
        assert row["case"] == case and row["identity"] == identity
        browsers.add((row["browser_kind"], row["browser"]))
        validate(row)
    assert len(browsers) == 1 and next(iter(browsers))[0] == "chromium"


def _synthetic_provenance(requested="rust_wasm"):
    # Structural falsifiers only. Never written as real evidence.
    from control_lab.core.optimal_rust_contract import (
        build_execution_provenance,
        build_stage_execution_provenance,
    )
    from tests.wasm.test_rust_max_point_c import ACTOR_NATIVE, C_NATIVE, clean

    actor = dict.fromkeys(ACTOR_NATIVE | C_NATIVE, 1)
    actor["c_visited_completed_rk4_rows"] = 1
    actor["python_actor_reported_epochs"] = 1
    physical = dict.fromkeys(
        ("rust_domain_rk4_rows", "rust_saved_rk4_rows", "rust_terminal_rows"), 1
    )
    physical["python_frozen_teacher_validation_points"] = 1
    rows = [
        ("critic_teacher", physical),
        ("actor_refine", actor),
        ("diagnose", {"python_diagnose_runs": 1}),
    ]
    if requested != "rust_wasm":
        rows = [
            (name, {k: v for k, v in counts.items() if k.startswith("python_")})
            for name, counts in rows
        ]
    stages = [
        build_stage_execution_provenance(
            stage=name,
            capability="test-only",
            task_id="test-only",
            engine_requested=requested,
            operation_counts=counts,
            wasm_available=True,
        )
        for name, counts in rows
    ]
    return {
        "engine_provenance": clean(
            build_execution_provenance(
                task_id="test-only", engine_requested=requested, wasm_available=True, stages=stages
            )
        )
    }


def test_point_c_counter_mutants_refused():
    from copy import deepcopy
    import pytest
    from tests.wasm.test_rust_max_point_c import assert_rust

    valid = _synthetic_provenance()
    assert_rust(valid)
    for key in (
        "rust_c_objective_saved_rk4_rows",
        "rust_c_actor_mlp_vjp_rows",
        "rust_c_visited_domain_rk4_rows",
        "rust_c_terminal_rows",
        "rust_c_objective_terminal_rows",
        "rust_gn_unknown_solve",
    ):
        bad = deepcopy(valid)
        p = bad["engine_provenance"]
        p["stages"]["actor_refine"]["operation_counts"][key] = 999999
        p["operation_counts"][key] = 999999
        with pytest.raises(AssertionError):
            assert_rust(bad)
    bad = deepcopy(valid)
    bad["engine_provenance"]["operation_counts"] = {}
    with pytest.raises(AssertionError):
        assert_rust(bad)


def test_point_c_native_free_missing_and_wrong_provenance_refused():
    import pytest
    from tests.wasm.test_rust_max_point_c import no_native

    no_native(_synthetic_provenance("python"), "python")
    no_native(_synthetic_provenance("auto"), "auto")
    with pytest.raises((AssertionError, KeyError)):
        no_native({}, "python")
    with pytest.raises(AssertionError):
        no_native(_synthetic_provenance("python"), "auto")
    with pytest.raises(AssertionError):
        no_native(_synthetic_provenance("rust_wasm"), "rust_wasm")


def test_point_c_run_and_history_mutants_refused():
    import pytest
    from tests.wasm.test_rust_max_point_c import check_history, check_runs

    # Shape-only falsifier, not a purported real rollout.
    p = {
        "states": [{"lower": -1, "upper": 1}],
        "actions": [{"lower": -1, "upper": 1}],
        "test_battery": {"initial_states": [[0.5]], "post_contact_window": 0.25},
    }
    r = {
        "initial_state": [0.5],
        "states": [[0.5], [0.4]],
        "times": [0, 0.125],
        "actions": [[-1]],
        "transition_status": None,
        "reached": False,
        "window_completed": False,
        "stayed": False,
        "final_in_target": False,
        "uninterrupted": False,
        "stop_reason": "arrival_timeout",
        "reason": "arrival_timeout",
        "exits": 0,
        "returns": 0,
        "outside_time": 0,
        "arrival_time": None,
        "arrival_cost": None,
        "terminal_cost": None,
        "final_target_value": 0.16,
        "max_distance": 0.5,
        "control_modes": ["external"],
        "switches": 0,
    }
    diag = {
        "executed": 1,
        "requested": 1,
        "runs": [r],
        "arrived": 0,
        "windows_completed": 0,
        "uninterrupted": 0,
    }
    check_runs(p, diag)
    r["stayed"] = True
    with pytest.raises(AssertionError):
        check_runs(p, diag)
    r["stayed"] = False
    r.pop("outside_time")
    with pytest.raises((KeyError, AssertionError)):
        check_runs(p, diag)
    with pytest.raises((KeyError, AssertionError)):
        check_history({}, {})
    synthetic_dto = {
        "actor_loss": {"refinement": {"epochs": 1, "weights": {"c": 1.1}}},
        "training": {"validation_points": 12},
    }
    hist = {
        "weights": {},
        "diagnostic": {},
        "target_lqr": {},
        "vi_history": [{"stop_reason": "reused_critic", "critic_hash": "test"}],
        "history": [
            {
                "phase": "refinement",
                "iteration": 1,
                "critic_hash": "test",
                "terms": {"C": {"value": 1.0, "weighted": 1.1, "gradient_norm": 0.5, "invalid": 0}},
            }
        ],
        "validation": {"admissible": 12, "points": 12, "critic_hash": "test", "vi_evaluations": 1},
    }
    check_history(synthetic_dto, hist)
    hist["history"][0]["terms"]["C"].pop("gradient_norm")
    with pytest.raises(AssertionError):
        check_history(synthetic_dto, hist)


def test_point_c_artifact_pin_and_asset_mutants_refused(tmp_path, monkeypatch):
    import pytest
    from tests.wasm import test_rust_max_point_c as producer

    files = [
        "app/main.js",
        "worker/pyodide_worker.js",
        "wasm/optimal_control_rust.wasm",
        "wheels/control_lab-test.whl",
    ]
    assets = []
    for name in files:
        f = tmp_path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"TEST")
        assets.append({"path": name, "size": 4, "sha256": hashlib.sha256(b"TEST").hexdigest()})
    manifest = tmp_path / "release-manifest.json"
    manifest.write_text(json.dumps({"assets": assets}))
    pin = tmp_path / "expected.json"
    pin.write_text(
        json.dumps(
            {
                "source_sha": "source",
                "source_tree": "tree",
                "manifest_sha256": producer.sha(manifest),
            }
        )
    )
    monkeypatch.setenv("CONTROLLAB_MAX11D_PIN", str(pin))
    monkeypatch.setattr(producer, "DIST", tmp_path)
    monkeypatch.setattr(producer.subprocess, "run", lambda *_a, **_k: None)
    monkeypatch.setattr(
        producer.subprocess,
        "check_output",
        lambda cmd, **_k: "tree" if cmd[-1] == "write-tree" else "source",
    )
    assert producer.artifact_identity()["asset_count"] == 4
    (tmp_path / files[-1]).write_bytes(b"FAIL")
    with pytest.raises(AssertionError):
        producer.artifact_identity()
    (tmp_path / files[-1]).write_bytes(b"TEST")
    pin.write_text(
        json.dumps(
            {
                "source_sha": "wrong",
                "source_tree": "tree",
                "manifest_sha256": producer.sha(manifest),
            }
        )
    )
    with pytest.raises(AssertionError):
        producer.artifact_identity()


def test_point_c_auxiliary_fallback_mutants_refused():
    from copy import deepcopy
    import pytest
    from control_lab.core.optimal_rust_contract import (
        build_execution_provenance,
        build_stage_execution_provenance,
    )
    from tests.wasm.test_rust_max_point_c import assert_auxiliary_only, clean

    reason = "main_method_uses_python_for_point_target"
    counts = {
        "critic_teacher": {"python_frozen_teacher_validation_points": 12},
        "actor_refine": {"python_actor_reported_epochs": 1},
        "terminal_evaluation": {
            "python_terminal_setup": 1,
            "rust_terminal_rows": 5,
            "rust_terminal_batches": 3,
        },
        "diagnose": {
            "python_diagnose_runs": 2,
            "rust_sim_rows": 2,
            "rust_sim_batches": 1,
            "rust_sim_ok_rows": 2,
        },
    }
    stages = [
        build_stage_execution_provenance(
            stage=name,
            capability="test-only",
            task_id="test-only",
            engine_requested="rust_wasm",
            wasm_available=True,
            operation_counts=counter,
            fallback_reason=reason if name in ("critic_teacher", "actor_refine") else None,
        )
        for name, counter in counts.items()
    ]
    valid = {
        "engine_provenance": clean(
            build_execution_provenance(
                task_id="test-only",
                engine_requested="rust_wasm",
                wasm_available=True,
                stages=stages,
                fallback_reason=reason,
            )
        )
    }
    assert_auxiliary_only(valid)
    for stage, key in (
        ("actor_refine", "rust_actor_mlp_vjp_rows"),
        ("critic_teacher", "rust_c_objective_saved_rk4_rows"),
        ("terminal_evaluation", "rust_c_terminal_rows"),
        ("diagnose", "rust_gn_unknown_solve"),
    ):
        bad = deepcopy(valid)
        p = bad["engine_provenance"]
        s = p["stages"][stage]
        s["operation_counts"][key] = 1
        s["executed_in_rust"] = True
        s["engine_effective"] = "hybrid"
        p["operation_counts"][key] = 1
        with pytest.raises(AssertionError):
            assert_auxiliary_only(bad)
