"""Strict public receipt schema for the corrected full frozen component gate.

Only finite enum fields and bounded counters cross the public diagnostic
boundary. Exception text, stacks and arbitrary fields are never retained.
"""

from __future__ import annotations

import math
import re

ARMS = {"setup", "rb", "c", "shared", "comparison"}
GPU_ARMS = {"rb", "c", "shared"}
CASES = {
    "none",
    "rb_valid",
    "c_valid",
    "rb_revisit",
    "c_empty",
    "c_empty_late",
    "c_last_tile",
    "c_sticky",
    "c_bad_cursor",
    "c_bad_chunk",
    "c_bad_count",
    "c_nan_count",
    "wrong_phase",
    "rb_bad_0",
    "rb_bad_1",
    "rb_bad_2",
    "rb_bad_3",
    "rb_nan_input",
}
STAGES = set(
    "start secure_worker install fixture adapter device prepare_selective "
    "prepare_shader scope_push allocate phase_write module compile_info layout "
    "bind pipeline deadline model_write case_write encode dispatch copy submit "
    "map read unmap validate hash scope_pop uncaptured cleanup verify_trace "
    "phase_compare positive_compare reference_validator result_hash complete".split()
)
CLASSES = set(
    "Error TypeError RangeError ReferenceError DOMException OperationError AbortError "
    "InvalidStateError GPUValidationError GPUOutOfMemoryError GPUInternalError "
    "GPUPipelineError Unknown".split()
)
EVENTS = set(
    "device new destroy device_destroy module compile_info pipeline sync_pipeline "
    "bind write encoder dispatch indirect copy submit map range unmap".split()
)
CLEANUP = {"scope", "unmap", "buffer", "device"}
CATEGORIES = {"timeout", "validation", "memory", "device", "exception", "invariant"}
CODES = set(
    "unclassified secure_worker native_method software cell compile_info_timeout "
    "compile_info pipeline_timeout init_deadline map_timeout actual_map control "
    "no_write failed_sentinel tail gpu_validation gpu_uncaptured phase_immutable "
    "pipeline_identity dispatch_identity cleanup same_phase_positive trace_bound "
    "native_identity one_device pass bind_index dispatch cleanup_scope_timeout".split()
) | {"bitwise_" + c for c in CASES - {"none"}}
PY_CLASSES = {
    "ValueError",
    "TypeError",
    "KeyError",
    "IndexError",
    "RuntimeError",
    "TimeoutError",
    "AssertionError",
    "Error",
    "OSError",
    "CalledProcessError",
}
PY_CODES = (
    set(
        "fixture_pin fixture_roster bundle_pin receipt_bound overlay_collision shared_pin browser_pin "
        "secure_worker result_type worker_timeout worker_error worker_failure progress_schema "
        "progress_sequence incomplete_trace trace_counts complete_roster overlay_role overlay_old_pin overlay_new_pin receipt_result_schema "
        "cell_roster observer_readback_hash flags meta_reserved fixture_branch_raw_rep "
        "fixture_branch_fp32 uncertain_explicit_refusal uncertain_sentinel uncertain_state "
        "uncertain_command no_unresolved_success valid_branch terminal_branch terminal_origin "
        "invalid_status endpoint_status active_status bounded_score finite_branch valid_finite "
        "invalid_sentinel terminal_gradient invalid_state origin_state origin_meta_canonical "
        "invalid_meta_canonical actual_command mask_word raw_rep_mask conditional_fp32_gradient "
        "origin_mask_bits used_mask_exact metadata_margin guard_threshold metadata_actual_command "
        "metadata_score metadata_used_du ordinary_du ds_mask_exact ds_sign_accuracy far_mask "
        "far_du far_meta_reserved guard_witness_actual exact_zero_guard fd_branch fd_h_mask "
        "fd_k_mask fd_physical_du stock_fixture_name stock_fixture_states stock_fixture_actions "
        "stock_fixture_kind stock_reference_branch stock_reference_value stock_reference_du "
        "hybrid_branch hybrid_raw_rep_sign hybrid_raw_sign hybrid_ds_used_mask hybrid_ds_sign "
        "hybrid_ds_magnitude".split()
    )
    | {f"{p} {s}" for p in ("score", "meta", "shared_meta") for s in ("encoding", "size", "finite")}
    | {
        f"{p}_{s}"
        for p in ("raw64", "represented64", "ordered32")
        for s in ("score", "endpoint", "gradient")
    }
)


def require_schema(ok):
    if not ok:
        raise ValueError("progress_schema")


def object_keys(value, keys):
    require_schema(type(value) is dict and set(value) == set(keys))
    return value


def enum(value, allowed):
    require_schema(type(value) is str and value in allowed)
    return value


def count(value):
    require_schema(type(value) is int and 0 <= value <= 4096)
    return value


def sanitize_counts(value):
    object_keys(value, EVENTS)
    return {key: count(value[key]) for key in sorted(EVENTS)}


def sanitize_cleanup(value):
    object_keys(value, CLEANUP)
    out = {}
    for key in sorted(CLEANUP):
        item = object_keys(value[key], {"attempt", "success", "failed"})
        out[key] = {k: count(item[k]) for k in ("attempt", "success", "failed")}
        require_schema(out[key]["success"] + out[key]["failed"] <= out[key]["attempt"])
    return out


def sanitize_arm(value):
    object_keys(value, {"counts", "uncaptured", "cleanup"})
    return {
        "counts": sanitize_counts(value["counts"]),
        "uncaptured": count(value["uncaptured"]),
        "cleanup": sanitize_cleanup(value["cleanup"]),
    }


def sanitize_progress(value):
    object_keys(
        value,
        {
            "schema",
            "sequence",
            "arm",
            "stage",
            "case",
            "last_event",
            "counts",
            "uncaptured",
            "primary",
            "cleanup",
            "finished",
        },
    )
    require_schema(value["schema"] == "rvc-full-component-progress/1")
    prim = value["primary"]
    if prim is not None:
        object_keys(prim, {"arm", "stage", "case", "class", "category", "code"})
        prim = {
            "arm": enum(prim["arm"], ARMS),
            "stage": enum(prim["stage"], STAGES),
            "case": enum(prim["case"], CASES),
            "class": enum(prim["class"], CLASSES),
            "category": enum(prim["category"], CATEGORIES),
            "code": enum(prim["code"], CODES),
        }
    arms = value["finished"]
    require_schema(type(arms) is dict and set(arms) <= GPU_ARMS)
    return {
        "schema": "rvc-full-component-progress/1",
        "sequence": count(value["sequence"]),
        "arm": enum(value["arm"], ARMS),
        "stage": enum(value["stage"], STAGES),
        "case": enum(value["case"], CASES),
        "last_event": enum(value["last_event"], EVENTS | {"none"}),
        **sanitize_arm({k: value[k] for k in ("counts", "uncaptured", "cleanup")}),
        "primary": prim,
        "finished": {k: sanitize_arm(v) for k, v in sorted(arms.items())},
    }


def public_exception(exc, *, stage):
    """Python comparator or preflight failure: exact allowlist, no raw text."""
    name = type(exc).__name__
    raw = str(exc)
    return {
        "stage": stage,
        "class": name if name in PY_CLASSES else "Unknown",
        "code": raw if raw in PY_CODES else "unclassified",
    }


def verify_success(progress, index):
    """Exact original per-profile roster and cleanup evidence."""
    require_schema(type(index) is int and 0 <= index < 8)
    require_schema(progress["arm"] == "comparison" and progress["stage"] == "complete")
    require_schema(progress["primary"] is None and set(progress["finished"]) == GPU_ARMS)
    # Comparison is host-side only: Diagnostic.begin("comparison") resets the
    # active trace and cleanup counters. Native evidence lives in finished.
    require_schema(progress["case"] == "none" and progress["last_event"] == "none")
    if any(progress["counts"].values()) or progress["uncaptured"] != 0:
        raise ValueError("trace_counts")
    if any(any(c.values()) for c in progress["cleanup"].values()):
        raise ValueError("incomplete_trace")
    for arm, dispatches, buffers, bindings, writes in (
        (("rb", 7, 8, 1, 37), ("c", 9, 8, 1, 47), ("shared", 17, 11, 3, 90))
        if index == 0
        else (("rb", 2, 8, 1, 12), ("c", 1, 8, 1, 7), ("shared", 3, 11, 3, 20))
    ):
        row = progress["finished"][arm]
        counts = row["counts"]
        expected = {
            "device": 1,
            "device_destroy": 1,
            "new": buffers,
            "destroy": buffers,
            "module": 1,
            "compile_info": 1,
            "pipeline": 1,
            "sync_pipeline": 0,
            "bind": bindings,
            "dispatch": dispatches,
            "indirect": 0,
            "encoder": dispatches,
            "write": writes,
            "copy": 4 * dispatches,
            "submit": dispatches,
            "map": dispatches,
            "range": dispatches,
            "unmap": dispatches,
        }
        if any(counts[k] != n for k, n in expected.items()) or row["uncaptured"] != 0:
            raise ValueError("trace_counts")
        for key, n in (("scope", 1), ("unmap", 0), ("buffer", buffers), ("device", 1)):
            if row["cleanup"][key] != {"attempt": n, "success": n, "failed": 0}:
                raise ValueError("incomplete_trace")


PROFILE_ROSTER = (
    ("q01", 64, "regular"),
    ("asymmetric", 4, "regular"),
    ("guard_h_+1", 1, "guard"),
    ("guard_h_-1", 1, "guard"),
    ("guard_k_+1", 1, "guard"),
    ("guard_k_-1", 1, "guard"),
    ("guard_zero_+0", 1, "guard"),
    ("guard_uncertain_+0", 1, "uncertain"),
)
COMMON_CASES = (("rb_valid", 0), ("c_valid", 1), ("rb_revisit", 0))
Q01_CASES = COMMON_CASES + (
    ("c_empty", 1),
    ("c_empty_late", 1),
    ("c_last_tile", 1),
    ("c_sticky", 1),
    ("c_bad_cursor", 1),
    ("c_bad_chunk", 1),
    ("c_bad_count", 1),
    ("c_nan_count", 1),
    ("wrong_phase", 2),
    ("rb_bad_0", 0),
    ("rb_bad_1", 0),
    ("rb_bad_2", 0),
    ("rb_bad_3", 0),
    ("rb_nan_input", 0),
)
NAN_READBACK_SHA256 = "96ab79d234327272f0f7c2cdad9482236d1c46f912722d46991c052f5267ada8"


def result_schema(ok):
    if not ok:
        raise ValueError("receipt_result_schema")


def digest(value):
    result_schema(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None)
    return value


def finite_nonnegative(value):
    result_schema(type(value) in {float, int} and math.isfinite(value) and value >= 0)
    return value


def bounded_int(value, maximum):
    result_schema(type(value) is int and 0 <= value <= maximum)
    return value


def profile_cases(index):
    result_schema(type(index) is int and 0 <= index < len(PROFILE_ROSTER))
    return Q01_CASES if index == 0 else COMMON_CASES


def typed_equal(actual, expected):
    """Reject bool-as-int and nonexact native tuple shapes in public metadata."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is list:
        return len(actual) == len(expected) and all(
            typed_equal(a, b) for a, b in zip(actual, expected, strict=True)
        )
    return actual == expected


def validate_record_metadata(value, index):
    """Reconcile exact public metadata; raw score/meta stay private to comparator.

    This is receipt hygiene and native identity checking, not a new numerical
    tolerance or fixture. All science checks remain in the frozen comparator.
    """
    roster = profile_cases(index)
    name, n, kind = PROFILE_ROSTER[index]
    result_schema(
        type(value) is dict
        and set(value)
        == {
            "name",
            "n",
            "reason",
            "score",
            "meta",
            "score_sha256",
            "meta_sha256",
            "comparison",
            "native",
        }
    )
    result_schema(value["name"] == name and type(value["n"]) is int and value["n"] == n)
    result_schema(value["reason"] == ("numerically_uncertain" if kind == "uncertain" else None))
    # Exactly bounded encoded payload lengths, never copied into the receipt.
    for field, width in (("score", 24), ("meta", 100)):
        raw = value[field]
        result_schema(type(raw) is str and len(raw) == 4 * ((4 * n * width + 2) // 3))
    digest(value["score_sha256"])
    digest(value["meta_sha256"])
    comparison = value["comparison"]
    result_schema(type(comparison) is list and len(comparison) == len(roster))
    for rec, (case, phase) in zip(comparison, roster, strict=True):
        result_schema(
            type(rec) is dict and set(rec) == {"id", "sha", "stock_sha"} and rec["id"] == case
        )
        dig = digest(rec["sha"])
        if phase == 2:
            result_schema(rec["stock_sha"] is None and case == "wrong_phase")
        else:
            result_schema(dig == digest(rec["stock_sha"]))
        # This raw refusal packet is fully prescribed by the original no-write
        # and control invariants; also reconcile the already accepted isolated hash.
        if case == "c_nan_count":
            result_schema(dig == NAN_READBACK_SHA256)
    arms = value["native"]
    result_schema(type(arms) is list and len(arms) == 3)
    for arm, rec in zip(("rb", "c", "shared"), arms, strict=True):
        result_schema(
            type(rec) is dict
            and set(rec)
            == {
                "kind",
                "entry",
                "elapsed",
                "phaseWrites",
                "shader",
                "created",
                "binds",
                "dispatches",
                "buffers",
                "destroyed",
                "device_destroy",
                "errors",
            }
            and rec["kind"] == arm
        )
        shared = arm == "shared"
        entry = (
            "actor_shared_score" if shared else "actor_vi_score" if arm == "rb" else "actor_c_score"
        )
        buffers = 11 if shared else 8
        result_schema(rec["entry"] == entry and finite_nonnegative(rec["elapsed"]) <= 75000)
        digest(rec["shader"])
        for key, expected in (
            ("created", 1),
            ("buffers", buffers),
            ("destroyed", buffers),
            ("device_destroy", 1),
            ("errors", 0),
        ):
            result_schema(type(rec[key]) is int and rec[key] == expected)
        phases = [0, 1, 2] if shared else [0 if arm == "rb" else 1]
        phase_writes = [["write", 8 + i, 0, 4, 0] for i in range(3)] if shared else []
        result_schema(typed_equal(rec["phaseWrites"], phase_writes))
        base = [[i, i + 1, 0, -1] for i in range(7) if arm != "rb" or i not in (3, 6)]
        expected_binds = [
            ["bind", j + 1, base + ([[7, 8 + phase, 0, -1]] if shared else [])]
            for j, phase in enumerate(phases)
        ]
        result_schema(typed_equal(rec["binds"], expected_binds))
        used_phases = [phase for _, phase in roster if shared or phase == phases[0]]
        expected_dispatches = [
            ["dispatch", j + 1, entry, phases.index(phase) + 1, 1, 1, 1]
            for j, phase in enumerate(used_phases)
        ]
        result_schema(typed_equal(rec["dispatches"], expected_dispatches))
    return {"comparison": comparison, "native": arms}


def sanitize_summary(summary, index):
    """Bound only aggregate typed outputs of the untouched scientific comparator."""
    name, n, kind = PROFILE_ROSTER[index]
    common = {
        "n",
        "sha256_score",
        "sha256_meta",
        "reason",
        "status_counts",
        "valid",
        "stock_value_error",
        "stock_du_error",
        "hybrid_ds_checked",
        "hybrid_ds_error",
    }
    ordinary = {
        "terminal",
        "origin",
        "invalid",
        "score_error",
        "endpoint_error",
        "gradient_error",
        "conditional_fp32_error",
        "ds_error",
        "ordinary_mask_disagreement",
        "corrected",
        "fd_count",
        "fd_max_error",
    }
    result_schema(
        type(summary) is dict
        and set(summary) == (common if kind == "uncertain" else common | ordinary)
    )
    result_schema(type(summary["n"]) is int and summary["n"] == n)
    result_schema(summary["reason"] == ("numerically_uncertain" if kind == "uncertain" else None))
    digest(summary["sha256_score"])
    digest(summary["sha256_meta"])
    status = summary["status_counts"]
    result_schema(
        type(status) is list and len(status) == 6 and sum(bounded_int(k, n) for k in status) == n
    )
    for key in ("valid", "hybrid_ds_checked"):
        bounded_int(summary[key], n)
    for key in ("stock_value_error", "stock_du_error", "hybrid_ds_error"):
        finite_nonnegative(summary[key])
    if kind != "uncertain":
        for key in ("terminal", "origin", "invalid", "ordinary_mask_disagreement", "corrected"):
            bounded_int(summary[key], n)
        bounded_int(summary["fd_count"], 2 * n)
        for key in ("conditional_fp32_error", "ds_error", "fd_max_error"):
            finite_nonnegative(summary[key])
        for key in ("score_error", "endpoint_error", "gradient_error"):
            errors = summary[key]
            result_schema(
                type(errors) is dict and set(errors) == {"raw64", "represented64", "ordered32"}
            )
            for error in errors.values():
                finite_nonnegative(error)
    return summary
