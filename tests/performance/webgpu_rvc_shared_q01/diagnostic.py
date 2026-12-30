"""Strict public receipt schema for the isolated Q01 diagnostic.

Only finite enum fields and bounded counters cross the public diagnostic
boundary. Exception text, stacks and arbitrary fields are never retained.
"""

from __future__ import annotations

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
        "progress_sequence incomplete_trace trace_counts complete_roster "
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
    require_schema(value["schema"] == "rvc-q01-progress/1")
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
        "schema": "rvc-q01-progress/1",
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


def verify_success(progress):
    """Exact Q01 roster and cleanup evidence, not a full component acceptance."""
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
        ("rb", 7, 8, 1, 37),
        ("c", 9, 8, 1, 47),
        ("shared", 17, 11, 3, 90),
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
