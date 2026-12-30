"""Strict public receipt schema for the isolated Q01 corrected C/shared finite-guard diagnostic.

Only finite enum fields and bounded counters cross the public diagnostic
boundary. Exception text, stacks and arbitrary fields are never retained.
"""

from __future__ import annotations

import re

ARMS = {"setup", "c", "shared", "comparison"}
GPU_ARMS = {"c", "shared"}
CASES = {"none", "c_nan_count"}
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
        "progress_sequence incomplete_trace trace_counts complete_roster guard_input guard_inconsistent guard_identity overlay_role overlay_old_pin overlay_new_pin "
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


GUARD_BOOLS = set(
    "pr4_matches_expected other_pr_unchanged ctl_unchanged score_unchanged "
    "guard_unchanged score_failed_sentinel_all64 guard_zero_all64 "
    "host_count_is_nan uploaded_count_is_nan host_count_is_canonical_nan "
    "uploaded_count_is_canonical_nan upload_count_bits_match input_upload_matches "
    "progress_upload_matches ctl_upload_matches actual_map_equal control_ok "
    "native_identity".split()
)


def sanitize_guard(value):
    if value is None:
        return None
    object_keys(value, GUARD_BOOLS | {"pr4_class", "other_pr_mismatch_count", "ctl_mismatch_count"})
    require_schema(all(type(value[k]) is bool for k in GUARD_BOOLS))
    out = {k: value[k] for k in sorted(GUARD_BOOLS)}
    out.update(
        pr4_class=enum(value["pr4_class"], {"zero", "one", "other"}),
        other_pr_mismatch_count=count(value["other_pr_mismatch_count"]),
        ctl_mismatch_count=count(value["ctl_mismatch_count"]),
    )
    require_schema(out["other_pr_mismatch_count"] <= 55 and out["ctl_mismatch_count"] <= 68)
    require_schema(out["pr4_matches_expected"] == (out["pr4_class"] == "one"))
    require_schema(out["other_pr_unchanged"] == (out["other_pr_mismatch_count"] == 0))
    require_schema(out["ctl_unchanged"] == (out["ctl_mismatch_count"] == 0))
    require_schema(
        out["control_ok"]
        == (out["pr4_matches_expected"] and out["other_pr_unchanged"] and out["ctl_unchanged"])
    )
    require_schema(not (out["score_unchanged"] and out["score_failed_sentinel_all64"]))
    require_schema(not (out["guard_unchanged"] and out["guard_zero_all64"]))
    require_schema(not out["host_count_is_canonical_nan"] or out["host_count_is_nan"])
    require_schema(not out["uploaded_count_is_canonical_nan"] or out["uploaded_count_is_nan"])
    if out["upload_count_bits_match"]:
        for k in ("is_nan", "is_canonical_nan"):
            require_schema(out[f"host_count_{k}"] == out[f"uploaded_count_{k}"])
    require_schema(not out["input_upload_matches"] or out["upload_count_bits_match"])
    return out


def sanitize_finished(value):
    object_keys(value, {"counts", "uncaptured", "cleanup", "guard"})
    return {
        **sanitize_arm({k: value[k] for k in ("counts", "uncaptured", "cleanup")}),
        "guard": sanitize_guard(value["guard"]),
    }


def sanitize_comparison(value):
    if value is None:
        return None
    object_keys(value, {"bitwise_equal", "c_sha256", "shared_sha256"})
    require_schema(type(value["bitwise_equal"]) is bool)
    for key in ("c_sha256", "shared_sha256"):
        require_schema(
            type(value[key]) is str and re.fullmatch(r"[0-9a-f]{64}", value[key]) is not None
        )
    require_schema(value["bitwise_equal"] == (value["c_sha256"] == value["shared_sha256"]))
    return {k: value[k] for k in ("bitwise_equal", "c_sha256", "shared_sha256")}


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
            "guard",
            "comparison",
            "cleanup",
            "finished",
        },
    )
    require_schema(value["schema"] == "rvc-finite-guard-progress/1")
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
        "schema": "rvc-finite-guard-progress/1",
        "sequence": count(value["sequence"]),
        "arm": enum(value["arm"], ARMS),
        "stage": enum(value["stage"], STAGES),
        "case": enum(value["case"], CASES),
        "last_event": enum(value["last_event"], EVENTS | {"none"}),
        **sanitize_arm({k: value[k] for k in ("counts", "uncaptured", "cleanup")}),
        "primary": prim,
        "guard": sanitize_guard(value["guard"]),
        "comparison": sanitize_comparison(value["comparison"]),
        "finished": {k: sanitize_finished(v) for k, v in sorted(arms.items())},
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


def verify_arm(progress, arm):
    """Validate one finished arm, never infer unseen GPU work."""
    require_schema(arm in GPU_ARMS and arm in progress["finished"])
    row = progress["finished"][arm]
    if progress["arm"] == arm:
        if any(progress[k] != row[k] for k in ("counts", "uncaptured", "cleanup", "guard")):
            raise ValueError("incomplete_trace")
        require_schema(progress["last_event"] == "device_destroy")
    shared = arm == "shared"
    buffers, binds, writes = (11, 3, 10) if shared else (8, 1, 7)
    expected = {
        "device": 1,
        "device_destroy": 1,
        "new": buffers,
        "destroy": buffers,
        "module": 1,
        "compile_info": 1,
        "pipeline": 1,
        "sync_pipeline": 0,
        "bind": binds,
        "dispatch": 1,
        "indirect": 0,
        "encoder": 1,
        "write": writes,
        "copy": 4,
        "submit": 1,
        "map": 1,
        "range": 1,
        "unmap": 1,
    }
    if row["counts"] != expected or row["uncaptured"] != 0:
        raise ValueError("trace_counts")
    for key, n in (("scope", 1), ("unmap", 0), ("buffer", buffers), ("device", 1)):
        if row["cleanup"][key] != {"attempt": n, "success": n, "failed": 0}:
            raise ValueError("incomplete_trace")
    obs = row["guard"]
    if obs is None or not obs["actual_map_equal"] or not obs["native_identity"]:
        raise ValueError("guard_identity")
    if not all(
        obs[k]
        for k in (
            "host_count_is_nan",
            "uploaded_count_is_nan",
            "host_count_is_canonical_nan",
            "uploaded_count_is_canonical_nan",
            "upload_count_bits_match",
            "input_upload_matches",
            "progress_upload_matches",
            "ctl_upload_matches",
        )
    ):
        raise ValueError("guard_input")
    compliant = obs["control_ok"] and obs["score_unchanged"] and obs["guard_unchanged"]
    # Any primary failure belonging to this arm must match the original
    # invariants. An unexpected post-readback failure is not a successful arm.
    primary = progress["primary"]
    if compliant:
        require_schema(primary is None or primary["arm"] != arm)
        diagnosis = "corrected_refusal_compliant"
    else:
        expected_failure = "control" if not obs["control_ok"] else "no_write"
        require_schema(
            primary
            == {
                "arm": arm,
                "stage": "validate",
                "case": "c_nan_count",
                "class": "Error",
                "category": "invariant",
                "code": expected_failure,
            }
        )
        if obs["pr4_class"] == "zero" and obs["other_pr_unchanged"] and obs["ctl_unchanged"]:
            if obs["score_failed_sentinel_all64"] and obs["guard_zero_all64"]:
                diagnosis = "missing_progress_with_vi_sentinel"
            elif obs["score_unchanged"] and obs["guard_unchanged"]:
                diagnosis = "missing_progress_without_output_write"
            else:
                diagnosis = "missing_progress_with_other_output"
        elif not obs["control_ok"]:
            diagnosis = "unexpected_control_readback"
        else:
            diagnosis = "unexpected_output_write"
    return {
        "diagnostic_complete": True,
        "scientific_case_compliant": compliant,
        "diagnosis": diagnosis,
    }


def verify_observation(progress, *, worker_ok):
    """Gate requires both freshly observed compliant corrected arms and raw equality.

    A failed scientific invariant remains a failure; no full component claim.
    """
    require_schema(type(worker_ok) is bool)
    require_schema(progress["arm"] == "comparison" and set(progress["finished"]) == GPU_ARMS)
    require_schema(progress["case"] == "none" and progress["guard"] is None)
    require_schema(progress["last_event"] == "none")
    if any(progress["counts"].values()) or progress["uncaptured"] != 0:
        raise ValueError("trace_counts")
    if any(any(c.values()) for c in progress["cleanup"].values()):
        raise ValueError("incomplete_trace")
    arms = {arm: verify_arm(progress, arm) for arm in sorted(GPU_ARMS)}
    comparison = progress["comparison"]
    require_schema(comparison is not None)
    compliant = (
        all(row["scientific_case_compliant"] for row in arms.values())
        and comparison["bitwise_equal"]
    )
    if worker_ok != compliant:
        raise ValueError("guard_inconsistent")
    if compliant:
        require_schema(progress["stage"] == "complete" and progress["primary"] is None)
        diagnosis = "corrected_both_refusal_bitwise"
    else:
        require_schema(progress["stage"] == "phase_compare")
        require_schema(
            progress["primary"]
            == {
                "arm": "comparison",
                "case": "none",
                "stage": "phase_compare",
                "class": "Error",
                "category": "invariant",
                "code": "bitwise_c_nan_count",
            }
        )
        diagnosis = "corrected_readback_disagreement"
    return {
        "diagnostic_complete": True,
        "scientific_case_compliant": compliant,
        "diagnosis": diagnosis,
    }
