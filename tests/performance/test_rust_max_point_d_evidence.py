"""Refuse missing/incomplete D-point real Worker corpus; replay F9 scientific assertions."""

import hashlib
import json
import os
from pathlib import Path

from tests.wasm.test_rust_max_point_d import artifact_identity, PROFILES, validate

CASES = {
    f"{'matrix-refused' if (cost, terminal) == ('unit', 'quadratic') else 'positive'}-{cost}-{terminal}-{terms}"
    for cost, terminal, terms in PROFILES
} | {
    "negative-missing_domain",
    "negative-missing_terminal",
    "negative-missing_retained_vjp",
    "negative-404",
    "cancel-retry",
    "optional-unfused",
    "unsupported",
}


def test_rust_max_point_d_corpus():
    directory = Path(os.getenv("CONTROLLAB_MAX11H_EVIDENCE", "reports/max11h-point-d"))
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
    assert isinstance(next(iter(browsers))[1], str) and next(iter(browsers))[1]


def _synthetic_provenance():
    # Structural falsifier only, never serialized as real evidence.
    from control_lab.core.optimal_rust_contract import (
        build_execution_provenance,
        build_stage_execution_provenance,
    )
    from tests.wasm.test_rust_max_point_c import clean, C_NATIVE
    from tests.wasm.test_rust_max_point_d import D_BOUNDS, D_FUSED

    actor = {
        "rust_domain_rk4_rows": 4,
        "rust_saved_rk4_rows": 4,
        "rust_terminal_rows": 4,
        "rust_actor_mlp_forward_rows": 4,
        "rust_actor_mlp_input_vjp_rows": 1,
        "rust_actor_mlp_param_vjp_rows": 1,
        "rust_actor_mlp_vjp_rows": 4,
        "rust_actor_trajectory_rows": 1,
        "c_visited_completed_rk4_rows": 1,
        "python_actor_reported_epochs": 1,
        **dict.fromkeys(D_BOUNDS, 1),
        D_FUSED: 1,
        **dict.fromkeys(C_NATIVE, 1),
    }
    physical = dict.fromkeys(
        ("rust_domain_rk4_rows", "rust_saved_rk4_rows", "rust_terminal_rows"), 1
    )
    physical["python_frozen_teacher_validation_points"] = 1
    rows = [
        ("critic_teacher", physical),
        ("actor_refine", actor),
        ("diagnose", {"python_diagnose_runs": 1}),
    ]
    stages = [
        build_stage_execution_provenance(
            stage=name,
            capability="test-only",
            task_id="test-only",
            engine_requested="rust_wasm",
            operation_counts=counts,
            wasm_available=True,
        )
        for name, counts in rows
    ]
    return {
        "engine_provenance": clean(
            build_execution_provenance(
                task_id="test-only",
                engine_requested="rust_wasm",
                wasm_available=True,
                stages=stages,
            )
        )
    }


def test_point_d_counter_mutants_refused():
    from copy import deepcopy
    import pytest
    from tests.wasm.test_rust_max_point_d import assert_d, D_FUSED

    valid = _synthetic_provenance()
    assert_d(valid, "RBCD")

    def altered(key, count):
        bad = deepcopy(valid)
        p = bad["engine_provenance"]
        p["stages"]["actor_refine"]["operation_counts"][key] = count
        p["operation_counts"][key] = sum(
            s["operation_counts"].get(key, 0) for s in p["stages"].values()
        )
        return bad

    for key, count in (
        ("rust_d_retained_vjp_rows", 999999),
        ("rust_d_rollout_rows", 4),
        ("rust_actor_mlp_vjp_rows", 2),
        ("rust_d_unknown_solve", 1),
        ("rust_e_unknown_solve", 1),
        ("rust_gn_unknown_solve", 1),
    ):
        with pytest.raises(AssertionError):
            assert_d(altered(key, count), "RBCD")
    with pytest.raises(AssertionError):
        assert_d(valid, "D")
    with pytest.raises(AssertionError):
        assert_d(valid, "RBCD", fused=False)
    bad = deepcopy(valid)
    p = bad["engine_provenance"]
    p["stages"]["actor_refine"]["operation_counts"].pop(D_FUSED)
    p["stages"]["critic_teacher"]["operation_counts"][D_FUSED] = 1
    p["operation_counts"][D_FUSED] = sum(
        s["operation_counts"].get(D_FUSED, 0) for s in p["stages"].values()
    )
    with pytest.raises(AssertionError):
        assert_d(bad, "RBCD")
    bad = deepcopy(valid)
    bad["engine_provenance"]["operation_counts"] = {}
    with pytest.raises(AssertionError):
        assert_d(bad, "RBCD")
    with pytest.raises((AssertionError, KeyError)):
        assert_d({}, "RBCD")


def test_point_d_fallback_mutants_refused():
    from copy import deepcopy
    import pytest
    from tests.wasm.test_rust_max_point_d import assert_d

    valid = _synthetic_provenance()
    assert_d(valid, "RBCD")
    for reason in (None, "wasm_unavailable"):
        bad = deepcopy(valid)
        bad["engine_provenance"]["fallback_reason"] = reason
        with pytest.raises(AssertionError):
            assert_d(bad, "RBCD")
    for stage in ("actor_refine", "critic_teacher"):
        bad = deepcopy(valid)
        bad["engine_provenance"]["stages"][stage]["fallback_reason"] = "not_dispatched_to_wasm"
        with pytest.raises(AssertionError):
            assert_d(bad, "RBCD")
    bad = deepcopy(valid)
    bad["engine_provenance"]["stages"]["diagnose"]["fallback_reason"] = None
    with pytest.raises(AssertionError):
        assert_d(bad, "RBCD")


def test_point_d_actual_integrity_mutants_refused():
    from copy import deepcopy

    import pytest
    from control_lab.core.rpc import dispatch
    from tests.unit.f1.test_rust_cov_point_vi_c_refit import run
    from tests.unit.f1.test_rust_cov_point_vi_d_refit import private
    from tests.unit.f1.test_rust_cov_rpc import req
    from tests.wasm.test_rust_max_point_d import (
        accepted,
        digest,
        problem_for,
        reduced,
        validate,
    )

    p = problem_for("unit", "zero", "D")
    critic = reduced(run(p, "python", "critic"))
    frozen = deepcopy(accepted(critic)["critic_snapshot"])
    arms = {
        engine: reduced(
            run(p, engine, "actor", private() if engine == "rust_wasm" else None, frozen)
        )
        for engine in ("python", "rust_wasm", "auto")
    }
    arms["legacy"] = reduced(
        dispatch(
            req("meshless_train", problem=p, phase="actor", weights=frozen),
            meshless_rust_kernels=private(),
        )
    )
    row = {
        "case": "positive-unit-zero-D",
        "payload": p,
        "payload_sha256": digest(p),
        "critic": critic,
        "frozen_snapshot_sha256": digest(frozen),
        "frozen_after": frozen,
        "order": ["python", "rust_wasm", "auto", "legacy"],
        **arms,
    }
    validate(row)

    bad = deepcopy(row)
    bad["rust_wasm"]["status"] = "failure"
    with pytest.raises((AssertionError, KeyError)):
        validate(bad)

    for path in (
        ("weights_hash",),
        ("weights", "weights_hash"),
        ("diagnostic_hash",),
        ("diagnostic", "battery_hash"),
        ("weights", "critic_config_hash"),
    ):
        bad = deepcopy(row)
        current = bad["rust_wasm"]["result"]
        for key in path[:-1]:
            current = current[key]
        current[path[-1]] = "f" * 64
        with pytest.raises((AssertionError, KeyError)):
            validate(bad)

    bad = deepcopy(row)
    for engine in row["order"]:
        del bad[engine]["result"]["seed"]
    with pytest.raises((AssertionError, KeyError)):
        validate(bad)

    bad = deepcopy(row)
    for engine in row["order"]:
        out = bad[engine]["result"]
        for holder in (out, out["weights"]):
            for entry in (*holder["history"], *holder["vi_history"]):
                entry["critic_hash"] = "f" * 64
        out["validation"]["critic_hash"] = "f" * 64
    with pytest.raises((AssertionError, KeyError)):
        validate(bad)

    for stage in ("critic_teacher", "actor_refine"):
        for absent in (False, True):
            bad = deepcopy(row)
            report = bad["rust_wasm"]["result"]["engine_provenance"]["stages"][stage]
            if absent:
                del report["wasm_available"]
            else:
                report["wasm_available"] = False
            with pytest.raises((AssertionError, KeyError)):
                validate(bad)

    invalid = problem_for("unit", "quadratic", "D")
    refusal = {
        "case": "matrix-refused-unit-quadratic-D",
        "payload": invalid,
        "payload_sha256": digest(invalid),
        "order": ["python", "rust_wasm"],
        "python": reduced(run(invalid, "python", "critic")),
        "rust_wasm": reduced(run(invalid, "rust_wasm", "critic", private())),
    }
    validate(refusal)
    refusal["rust_wasm"]["status"] = "warning"
    with pytest.raises((AssertionError, KeyError)):
        validate(refusal)
