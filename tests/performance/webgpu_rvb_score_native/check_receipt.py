"""Independent sanitized receipt and native input/trace checks (no rerun GPU)."""

from __future__ import annotations
import json
import os
from pathlib import Path
import re
import sys
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from rvb_score_fixtures import build_cases, canonical, expected, wire, sha  # noqa: E402
from rvb_score_numeric import require  # noqa: E402
from source_gate import verify  # noqa: E402

FIXTURE_SHA = "6584e40f0364da79c24cd209d91617b7469b52718cb594267205cb3e9f75fdb5"
BROWSER = "151.0.7922.34"
BUNDLES = {
    "score": "245c3c6bba451d289646366ae626b835ef8d1d887c4a204bb14611b91eb859ef",
    "selective": "509c14fac0c31e4a5e20fc86acfddb509d71fd0e83738700c3af3a9585e540c0",
    "observer": "c2a8e98b7e8cdf8a12f757f1a1e80903e9708d237852299728e9b63986327bd2",
    "worker": "b8ee94fccc3cbd33198b795587c0cc2fd6cfe0a235897b5590bbbb1f107f8658",
}
USAGES = [136, 136, 136, 132, 132, 9]
BINDINGS = [[0, 3, 0, -1], [1, 1, 0, -1], [2, 4, 0, -1], [4, 2, 0, -1], [5, 5, 0, -1]]


def hex64(v):
    return type(v) is str and re.fullmatch("[0-9a-f]{64}", v) is not None


def model_bytes(c):
    m = c["model32"]
    data = np.asarray(
        [float(n["c"]) if n["opcode"] == 0 else 0.0 for n in m["ir"]["nodes"]],
        dtype="<f4",
    )
    geom = [
        m[k]
        for k in (
            "state_lower",
            "state_upper",
            "target_lower",
            "target_upper",
            "center",
            "scale",
            "action_lower",
            "action_upper",
        )
    ]
    tail = [np.asarray([0, 0, m["dt"]], dtype="<f4")]
    full = np.concatenate((data, *geom, *tail, *(p.reshape(-1) for p in m["params"])))
    require(
        full.dtype == np.dtype("<f4") and len(full) == len(m["ir"]["nodes"]) + 366,
        "independent_model_layout",
    )
    return full.tobytes()


def expected_native(c):
    n = len(c["x"])
    k = len(c["model32"]["ir"]["nodes"])
    sizes = [4 * (k + 366), 8 * (k + 46), 2052, 6144, 25600, 31744]
    calls = [
        *[["new", i + 1, v, USAGES[i], False] for i, v in enumerate(sizes)],
        ["write", 1, 0, sizes[0], 0],
        ["write", 2, 0, sizes[1], 0],
        ["write", 3, 0, 4 + 32 * n, 0],
        ["dispatch", 1, "actor_vi_score", 1, 1, 1, 1],
        ["copy", 1, 4, 0, 6, 0, 96 * n],
        ["copy", 1, 5, 0, 6, 96 * n, 400 * n],
        ["submit", 1],
        ["map", 6, 1, 0, 496 * n],
        ["range", 6, 0, 496 * n],
        ["unmap", 6],
    ]
    packed = np.concatenate(
        (
            np.asarray([n], dtype="<f4"),
            np.column_stack((c["x32"], c["u32"])).reshape(-1),
        )
    )
    return dict(
        buffers=sizes,
        usage=USAGES,
        bindings=BINDINGS,
        pipeline="actor_vi_score",
        pipelines=1,
        modules=1,
        compile_infos=1,
        dispatches=1,
        workgroups=[1, 1, 1],
        writes=3,
        write_bytes=sizes[0] + sizes[1] + 4 + 32 * n,
        copies=2,
        copy_bytes=496 * n,
        maps=1,
        map_bytes=496 * n,
        submits=1,
        source_model_sha256=sha(model_bytes(c)),
        source_physics_sha256=sha(c["physics"].tobytes()),
        source_input_sha256=sha(packed.tobytes()),
        trace_sha256=sha(json.dumps(calls, separators=(",", ":")).encode()),
        destroyed=6,
        device_destroy=1,
        errors=0,
    )


def check_native(c, native):
    e = expected_native(c)
    require(
        type(native) is dict and set(native) == set(e) | {"readback_sha256", "limits"},
        "native_keys",
    )
    require(
        all(type(native[k]) is type(v) and native[k] == v for k, v in e.items()),
        "native_exact_roster",
    )
    require(hex64(native["readback_sha256"]), "native_readback_hash")
    limits = native["limits"]
    require(
        type(limits) is list
        and len(limits) == 6
        and all(type(v) is int and v > 0 for v in limits)
        and limits[0] >= max(e["buffers"])
        and limits[1] >= max(e["buffers"][:-1])
        and limits[2] >= 1
        and limits[3] >= 64
        and limits[4] >= 64
        and limits[5] >= 5,
        "native_limits",
    )


def check_faults(name, f):
    if name == "q01":
        want = {
            "cap_minus_one": {"resource_limit"},
            "bad_buffer": {"resource_limit"},
            "pre_cancelled": {"cancelled"},
            "count_0": {"unsupported_profile"},
            "count_65": {"unsupported_profile"},
            "count_1.5": {"unsupported_profile"},
            "nonfinite_readback": {"invalid_readback"},
            "truncated_readback": {"invalid_readback"},
            "malformed_guard": {"invalid_readback"},
            "cancelled": {"cancelled"},
        }
    elif name == "asymmetric":
        want = {"device_lost": {"device_lost"}}
    elif name == "guard_h_+1":
        want = {"closed": {"closed"}}
    else:
        want = {}
    require(
        type(f) is dict and set(f) == set(want) and all(f[k] in a for k, a in want.items()),
        "fault_roster",
    )


def check_native_faults(c, records):
    if c["name"] != "q01":
        require(records == [], "no_extra_native_faults")
        return
    require(type(records) is list and len(records) == 2, "native_fault_roster")
    sentinel = np.zeros(124, dtype="<f4")
    sentinel[0] = sentinel[23] = 1
    for i, (kind, r) in enumerate(
        zip(("malformed_count", "nonfinite_input"), records, strict=True), 2
    ):
        x = np.concatenate((np.array([1.0], dtype="<f4"), c["x32"][0], c["u32"][0]))
        bits = x.view("<u4")
        bits[0 if kind == "malformed_count" else 1] = 0x7FC00000
        events = [
            ["write", 3, 0, 36, 0],
            ["encoder", i],
            ["dispatch", i, "actor_vi_score", 1, 1, 1, 1],
            ["copy", i, 4, 0, 6, 0, 96],
            ["copy", i, 5, 0, 6, 96, 400],
            ["submit", i],
            ["map", 6, 1, 0, 496],
            ["range", 6, 0, 496],
            ["unmap", 6],
        ]
        need = dict(
            kind=kind,
            dispatches=1,
            copies=2,
            maps=1,
            write_bytes=36,
            map_bytes=496,
            input_sha256=sha(x.tobytes()),
            readback_sha256=sha(sentinel.tobytes()),
            trace_sha256=sha(json.dumps(events, separators=(",", ":")).encode()),
        )
        require(r == need, "native_fault_exact_sentinel")


def check_summary(c, summary):
    n = len(c["x"])
    r = expected(c)
    q = r["raw64"]
    valid = q["valid"]
    endpoint = q["terminal"] & ~q["terminal_origin"]
    require(
        summary["n"] == n and hex64(summary["sha256_score"]) and hex64(summary["sha256_meta"]),
        "numeric_summary_identity",
    )
    if c["kind"] == "uncertain":
        require(
            summary["reason"] == "numerically_uncertain"
            and summary["status_counts"] == [0, 0, 0, 0, 1, 0]
            and summary["valid"] == 0,
            "uncertain_summary",
        )
        return
    count = [
        int((~valid).sum()),
        int(endpoint.sum()),
        0,
        0,
        0,
        int(q["terminal_origin"].sum()),
    ]
    count[3 if c["kind"] == "guard" else 2] = int(r["active"].sum())
    require(
        summary["reason"] is None
        and summary["status_counts"] == count
        and summary["valid"] == int(valid.sum())
        and summary["terminal"] == int(q["terminal"].sum())
        and summary["origin"] == count[5]
        and summary["invalid"] == count[0],
        "numeric_summary_branches",
    )
    # Independent aggregate bounds implied by the per-component tolerance.
    # The full elementwise check still runs on actual mapped bytes.
    for metric, field in (
        ("score_error", "value"),
        ("endpoint_error", "y"),
        ("gradient_error", None),
    ):
        v = summary[metric]
        require(
            type(v) is dict and set(v) == {"raw64", "represented64", "ordered32"},
            "metric_keys",
        )
        for name, max_error in v.items():
            ref = r[name]
            array = ref[field] if field else np.column_stack((ref["dx"], ref["du"]))
            bound = 1e-5 + 1e-4 * float(np.max(np.abs(array), initial=0))
            require(
                type(max_error) in (int, float)
                and np.isfinite(max_error)
                and 0 <= max_error <= bound,
                "metric_error_bound",
            )
    conditional = r["masked32"]
    bound = (
        1e-5
        + 1e-4
        * float(
            np.max(
                np.abs(np.column_stack((conditional["dx"], conditional["du"]))),
                initial=0,
            )
        )
        if conditional is not None
        else 1e-5
    )
    require(
        type(summary["conditional_fp32_error"]) in (float, int)
        and 0 <= summary["conditional_fp32_error"] <= bound
        and 0 <= summary["ds_error"] <= 1e-9,
        "guard_metrics",
    )
    require(
        type(summary["corrected"]) is int
        and type(summary["ordinary_mask_disagreement"]) is int
        and 0 <= summary["corrected"] == summary["ordinary_mask_disagreement"] <= count[3],
        "guard_counts",
    )
    require(
        type(summary["fd_count"]) is int
        and summary["fd_count"]
        == (60 if c["name"] == "q01" else 6 if c["name"] == "asymmetric" else 0)
        and 0 <= summary["fd_max_error"] <= 1e-8,
        "fd_summary",
    )


def check(receipt, source):
    cells = build_cases()
    require(sha(canonical(wire(cells))) == FIXTURE_SHA, "fixture_pin")
    require(
        receipt["schema"] == "rvb-score-native/1"
        and receipt["stage"] == "complete"
        and receipt["success"] is True
        and receipt["software"] is True
        and receipt["hardware"] is receipt["qualified"] is receipt["training"] is False
        and receipt["source"] == source
        and receipt["browser"] == BROWSER
        and receipt["fixture_sha256"] == FIXTURE_SHA,
        "receipt_scope",
    )
    require(
        receipt["bundles"] == BUNDLES,
        "bundle_hashes",
    )
    records = receipt["records"]
    require(
        type(records) is list
        and len(records) == 8
        and sum(e["summary"]["n"] for e in records) == 74,
        "receipt_roster",
    )
    for c, a in zip(cells, records, strict=True):
        require(a["name"] == c["name"], "receipt_order")
        check_native(c, a["native"])
        check_faults(c["name"], a["faults"])
        check_native_faults(c, a["native_faults"])
        check_summary(c, a["summary"])
    require(
        receipt["totals"]
        == {
            "devices": 8,
            "dispatches": 8,
            "rows": 74,
            "maps": 8,
            "copies": 16,
            "unresolved": 1,
            "fd_components": 66,
            "native_fault_dispatches": 2,
            "native_fault_maps": 2,
            "native_fault_copies": 4,
        },
        "receipt_totals",
    )
    return True


def main():
    path = Path(os.environ["RVB_SCORE_RECEIPT"])
    require(path.is_file() and path.stat().st_size <= 128 * 1024, "receipt_size")
    require(check(json.loads(path.read_text()), verify()), "receipt_check")
    print("RVB04 independent sanitized receipt passed (software component only)")


if __name__ == "__main__":
    main()
