"""Receipt-only independent RB short scope check. No new training."""

from __future__ import annotations
import json
import os
from pathlib import Path
import re
import math
import sys
from source_gate import verify, need
from derive_rb import (
    safe_compose_diagnostic,
    safe_callback,
    safe_host,
    enum_value,
    WORKER_STAGES,
    COMPOSE_REASONS,
    COMPOSE_CHECKS,
)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
ROSTER = [(s, p, m) for s in (0, 9) for p in ("B", "RB") for m in ("lean", "audit")]
FAULTS = [(0, "B", m) for m in ("cancel", "device_loss", "bad_pack")]
SOURCE = json.loads(
    (ROOT / "tests/performance/webgpu_rva_actor_quality/SOURCE_ROSTER.json").read_text()
)
FIXTURE = "020eef1c6e1535acb07fb661c247e7d8b637ff87810953d9395cf28ad1cb0ae3"


def hex64(x):
    return type(x) is str and re.fullmatch("[0-9a-f]{64}", x) is not None


def valid_metrics(m):
    return (
        type(m) is dict
        and bool(m)
        and all(
            type(v) is dict
            and set(v) == {"max_abs", "rel95"}
            and all(type(x) in (float, int) and math.isfinite(x) and x >= 0 for x in v.values())
            for v in m.values()
        )
    )


def pair(lean, audit):
    need(lean["seed"] == audit["seed"] and lean["profile"] == audit["profile"], "pair_identity")
    need(
        all(
            lean[k] == audit[k]
            for k in ("teacher_sha256", "witness_sha256", "network_sha256", "clock")
        ),
        "lean_audit_exact",
    )
    need(
        [e["pack_sha256"] for e in lean["epochs"]] == [e["pack_sha256"] for e in audit["epochs"]],
        "epoch_pairs_exact",
    )


def check_compile_preflight(record, pins):
    """Exact compact source-hash roster and no-compute native observation."""
    names = [
        "actor_rb_forward",
        "actor_rb_r_vjp",
        "actor_rb_b_vjp",
        "actor_rb_reduce",
        "actor_rb_decide",
        "actor_adam",
        "actor_advance",
        "actor_rb_pack",
    ]
    expected = [(False, n) for n in names] + [
        (True, n) for n in (*names, "actor_rb_audit_pre", "actor_rb_audit_post")
    ]
    pinned = pins["compile_preflight"]
    need(
        type(record) is dict
        and set(record)
        == {
            "software",
            "cleanup",
            "modules",
            "events",
            "buffers",
            "dispatches",
            "submits",
            "maps",
            "pipelines",
        }
        and record["software"] is record["cleanup"] is True
        and type(record["events"]) is int
        and record["events"] == 38
        and all(
            type(record[k]) is int and record[k] == 0
            for k in ("buffers", "dispatches", "submits", "maps", "pipelines")
        )
        and type(record["modules"]) is list
        and len(record["modules"]) == len(expected) == len(pinned) == 18,
        "compile_preflight_proof",
    )
    for row, pin, (audit, entry) in zip(record["modules"], pinned, expected, strict=True):
        need(
            type(row) is dict
            and set(row) == {"audit", "entry", "sha256", "errors"}
            and row["audit"] is audit
            and row["entry"] == entry
            and hex64(row["sha256"])
            and type(row["errors"]) is int
            and row["errors"] == 0
            and row == pin,
            "compile_preflight_proof",
        )


def check_canaries(c):
    pins = json.loads((HERE / "BUNDLE_PINS.json").read_text())
    need(
        c["software"] is True
        and c["hardware"] is False
        and c["fixture"] == FIXTURE
        and c["bundles"] == pins["canaries"],
        "canaries_source",
    )
    need(
        [(a["name"], a["profile"]) for a in c["records"]]
        == [("zero", "B"), ("nonunit_b", "B"), ("nonunit_rb", "RB")],
        "canaries_roster",
    )
    for a in c["records"]:
        check_canary_record(a)


def check_canary_record(a):
    z = a["name"] == "zero"
    n = a["native"]
    need(
        a["clock"] == (3 if z else 4)
        and a["nonzero"] == (0 if z else 1)
        and a["exact_skip"] is z
        and a["cleanup"] is True,
        "canary_clock_skip",
    )
    need(
        a["counts"] == ([2, 2, 2, 0, 1, 2, 1, 0, 0] if z else [4, 0, 0, 0, 2, 0, 2, 0, 0]),
        "canary_branches",
    )
    need(
        a["fd_count"] == (0 if z else 2)
        and 0 <= a["fd_error"] <= 1e-8
        and valid_metrics(a["metrics"]),
        "canary_numeric",
    )
    need(
        hex64(a["pack_sha256"]) and hex64(a["audit_sha256"]) and hex64(n["trace_sha"]),
        "canary_native_hash",
    )
    from canaries import build, upload_hashes

    c0 = next(zc for zc in build() if zc["name"] == a["name"])
    need(n["upload_sha"] == upload_hashes(c0), "canary_upload_hashes")
    need(
        n["buffers"] == 18
        and n["dispatches"] == 11
        and n["copies"] == n["maps"] == n["submits"] == 2
        and n["pipelines"] == 11
        and n["writes"] == 7,
        "canary_native_roster",
    )


def check_epoch(e, rows, epoch, clock):
    need(
        e["epoch"] == epoch
        and e["clock"] == clock + e["updates"]
        and e["updates"] + e["skipped"] == 24,
        "epoch_clock",
    )
    c = e["counts"]
    need(
        type(c) is list
        and len(c) == 10
        and all(type(v) is int and v >= 0 for v in c)
        and c[0] + c[1] == rows
        and sum(c[4:7]) == rows
        and c[2] + c[3] <= c[0]
        and c[8] == 0,
        "epoch_branches",
    )
    need(
        hex64(e["pack_sha256"])
        and hex64(e["network_sha256"])
        and e["native"]["pack_sha"] == e["pack_sha256"],
        "epoch_hash",
    )
    need(
        set(e["terms"]) == {"R", "B"}
        and all(
            type(v) in (float, int) and math.isfinite(v) and v >= 0
            for v in [*e["terms"].values(), e["loss"], e["fp64_loss"], e["fp64_drift"]]
        ),
        "epoch_loss",
    )
    return e["clock"]


def check_lane(x):
    seed, profile, mode = x["seed"], x["profile"], x["mode"]
    audit = mode == "audit"
    rows = SOURCE[str(seed)]["final_progress"]["active"]
    need(
        x["cleanup"] is True
        and x["source_closed"] is True
        and x["source_native"] == SOURCE[str(seed)]["native"],
        "source_actual",
    )
    need(
        set(x["native_refusals"]) == {"foreign", "duplicate", "stale", "unchanged"}
        and all(v is True for v in x["native_refusals"].values()),
        "native_refusals",
    )
    need(
        x["admission"]
        == (
            {
                "soft": "software_refused",
                "zero": "resource_limit",
                "lean_cap": "resource_limit",
                "audit_cap": "resource_limit",
            }
            if mode == "lean"
            else None
        ),
        "native_admissions",
    )
    need(
        all(
            hex64(x[k])
            for k in ("source_digest", "teacher_sha256", "witness_sha256", "network_sha256")
        ),
        "lane_hashes",
    )
    es = x["epochs"]
    need(len(es) == 2, "two_epochs")
    clock = 0
    for i, e in enumerate(es, 1):
        clock = check_epoch(e, rows, i, clock)
        need((profile != "B" or e["terms"]["R"] == 0), "B_absent_R")
        need(
            e["native"]["dispatches"] == (241 if audit else 193)
            and e["native"]["maps"] == (2 if audit else 1),
            "epoch_native_roster",
        )
        need(
            e["native"]["audit_sha"] == (x["audit_sha256"][i - 1] if audit else None),
            "epoch_audit_hash",
        )
    need(
        x["clock"] == clock
        and es[-1]["network_sha256"] == x["network_sha256"]
        and sum(e["counts"][4] for e in es) > 0
        and sum(e["counts"][6] for e in es) > 0
        and all(e["terms"]["B"] > 0 for e in es),
        "B_actual_nontrivial_hinge",
    )
    a = x["counters"]
    n = x["native_actor"]
    h = x["handoff"]
    dispatch = 2 * (241 if audit else 193)
    maps = 4 if audit else 2
    need(
        a["batches"] == 48
        and a["updates"] == x["clock"]
        and a["updates"] + a["skipped"] == 48
        and a["dispatches"] == n["actorDispatches"] == dispatch
        and a["maps"] == n["actorMaps"] == maps
        and a["pipelineCreates"] == (11 if audit else 9),
        "actor_counters",
    )
    need(
        a["writes"] == 7
        and a["uploadBytes"] == n["actorUploads"] == 4056 + 2 * (4 * rows + 352)
        and a["copies"] == n["actorCopies"] == maps
        and a["submits"] == n["actorSubmits"] == maps,
        "actor_transfer",
    )
    audit_bytes = 4 * (168 * rows + 24 * (24 + 9 * 338))
    need(
        a["checkpointReads"] == 2
        and a["checkpointBytes"] == 2 * 8272
        and a["auditReads"] == (2 if audit else 0)
        and a["auditBytes"] == (2 * audit_bytes if audit else 0)
        and n["actorDownloaded"] == 2 * 8272 + (2 * audit_bytes if audit else 0),
        "actor_readback",
    )
    need(
        a["teacherTransferred"] is True
        and a["teacherUploads"] == n["teacherUploads"] == h["uploadBytes"] == 0
        and h["teacherTransfers"] == n["transferredTeacher"] == 1
        and h["seals"] == 2
        and n["deviceDestroyed"] == 1,
        "same_device_handoff",
    )
    need(
        a["buffersCreated"] == (15 if audit else 13)
        and a["buffersDestroyed"] == (16 if audit else 14)
        and h["buffersCreated"] == 4
        and h["buffersDestroyed"] == 3,
        "cleanup_roster",
    )
    need(
        h["pipelineCreates"] == 2
        and h["dispatches"] == 3
        and h["copies"] == 10
        and h["maps"] == 2
        and h["submits"] == 2
        and h["copyBytes"] == h["downloadBytes"] == 2 * (40 * rows + 5200),
        "handoff_seal_roster",
    )
    reserve = (95816472 + 8544 * (seed == 9)) if audit else (79914264 + 480 * (seed == 9))
    need(x["reserve"] == reserve, "modeled_cap")
    need(
        len(x["audit_sha256"]) == (2 if audit else 0) and all(hex64(s) for s in x["audit_sha256"]),
        "audit_roster",
    )
    representation = x["terminal_representation"]
    terminal_count = sum(e["counts"][3] for e in es)
    need(
        set(representation) == {"raw64", "represented64", "ordered32"}
        and all(type(v) is int and 0 <= v <= terminal_count for v in representation.values())
        and representation["ordered32"] == 0,
        "terminal_representation",
    )
    if audit:
        need(
            len(x["audited_term_norms"]) == 2
            and all(
                t["b_norm"] > 0 and t["r_norm"] >= 0 and (profile != "B" or t["r_norm"] == 0)
                for t in x["audited_term_norms"]
            ),
            "per_term_norms",
        )
        need(
            x["audited_nontrivial_B"] > 0
            and valid_metrics(x["metrics"])
            and set(x["mask_counts"]) == {"raw64", "represented64", "ordered32"}
            and all(all(v == 0 for v in m.values()) for m in x["mask_counts"].values()),
            "audit_science",
        )
    else:
        need(
            x["audited_nontrivial_B"] == 0
            and x["audited_guards"] == 0
            and not any(representation.values())
            and x["audited_term_norms"] == []
            and x["metrics"] == x["mask_counts"] == {},
            "lean_no_audit",
        )


def validate(r, v):
    need(
        r["schema"] == "rva-rb-short/1"
        and r["source"] == v["source"]
        and r["prior_manifest"] == v["prior_manifest"]
        and r["reverse"] == v["reverse"]
        and r["a1_reverse"] == v["a1_reverse"]
        and r["a2_reverse"] == v["a2_reverse"]
        and r["a3_reverse"] == v["a3_reverse"]
        and r["a4_reverse"] == v["a4_reverse"]
        and r["paths"] == v["paths"],
        "receipt_source",
    )
    need(r["hardware"] is r["qualified"] is r["full_r80"] is False, "scope")
    preflight = r.get("compile_preflight")
    pins = json.loads((HERE / "BUNDLE_PINS.json").read_text())
    if preflight is not None:
        check_compile_preflight(preflight, pins)
    if r["stage"] != "complete" or r["success"] is not True:
        partial = r.get("canary_partial", [])
        need(type(partial) is list and len(partial) <= 3, "partial_length")
        need(
            preflight is not None
            or not (partial or r.get("canaries") or r.get("results") or r.get("faults")),
            "compile_preflight_proof",
        )
        need(
            [(a["name"], a["profile"]) for a in partial]
            == [("zero", "B"), ("nonunit_b", "B"), ("nonunit_rb", "RB")][: len(partial)],
            "partial_prefix",
        )
        for record in partial:
            check_canary_record(record)
        if r.get("failure", {}).get("label") == "canary_diagnostic":
            from canaries import safe_diagnostic

            diagnostic = r["failure"].get("diagnostic")
            need(diagnostic == safe_diagnostic(diagnostic), "diagnostic_enums")
        failure = r.get("failure", {})
        allowed_failure = {
            "disposition",
            "label",
            "stage",
            "reason",
            "check",
            "numeric",
            "eligibility",
            "diagnostic",
            "compose_diagnostic",
            "observer_callback",
            "host_persist",
        }
        need(
            type(failure) is dict
            and set(failure) <= allowed_failure
            and (
                "disposition" not in failure
                or failure["disposition"] in ("ND", "changes_requested")
            ),
            "compose_diagnostic_enums",
        )
        for k, choices in (
            ("label", COMPOSE_CHECKS),
            ("stage", WORKER_STAGES),
            ("reason", COMPOSE_REASONS),
            ("check", COMPOSE_CHECKS),
            ("numeric", COMPOSE_CHECKS),
            ("eligibility", COMPOSE_CHECKS),
        ):
            if k in failure:
                need(
                    type(failure[k]) is str and failure[k] == enum_value(failure[k], choices),
                    "compose_diagnostic_enums",
                )
        for k, sanitizer in (
            ("compose_diagnostic", safe_compose_diagnostic),
            ("observer_callback", safe_callback),
            ("host_persist", safe_host),
        ):
            if k in failure:
                need(
                    type(failure[k]) is dict and failure[k] == sanitizer(failure[k]),
                    "compose_diagnostic_enums",
                )
        return "ND"
    need(preflight is not None, "compile_preflight_proof")
    check_canaries(r["canaries"])
    ls = r["results"]
    fs = r["faults"]
    need(
        [(x["seed"], x["profile"], x["mode"]) for x in ls] == ROSTER
        and [(x["seed"], x["profile"], x["mode"]) for x in fs] == FAULTS,
        "fixed_positive_negative_roster",
    )
    for x in ls:
        check_lane(x)
    for i in range(0, 8, 2):
        pair(ls[i], ls[i + 1])
    for j in (0, 4):
        first = ls[j]
        need(
            all(
                x["teacher_sha256"] == first["teacher_sha256"]
                and x["witness_sha256"] == first["witness_sha256"]
                for x in ls[j : j + 4]
            ),
            "source_same_seed",
        )
    need(
        len({x["source_digest"] for x in [*ls, *fs]}) == 11
        and all(hex64(x["source_digest"]) for x in [*ls, *fs]),
        "fresh_own_source",
    )
    for x in fs:
        f = x["fault"]
        m = x["mode"]
        p = f["proof"]
        need(
            x["cleanup"] is True
            and x["source_native"] == SOURCE["0"]["native"]
            and x["teacher_sha256"] == ls[0]["teacher_sha256"]
            and x["witness_sha256"] == ls[0]["witness_sha256"]
            and x["network_sha256"] == ls[0]["epochs"][0]["network_sha256"]
            and x["epoch"] == ls[0]["epochs"][0]["pack_sha256"]
            and x["clock"] == ls[0]["epochs"][0]["clock"],
            "negative_prior_epoch",
        )
        needs = {
            "cancel": ("cancelled", 0, 0, False, 1),
            "device_loss": ("device_lost", 193, 0, False, 2),
            "bad_pack": ("invalid_readback", 193, 1, True, 1),
        }[m]
        need(
            f["mode"] == m
            and f["actual"] is f["cleanup"] is True
            and f["retained_epoch"] == 1
            and f["clock"] == x["clock"]
            and p["sourceFrozen"] is p["cleanup"] is True
            and p["priorDispatches"] == 193,
            "negative_native_retention",
        )
        need(
            (
                f["reason"],
                p["attemptedNextDispatches"],
                p["nextReadbacks"],
                p["actualNaN"],
                p["deviceDestroys"],
            )
            == needs,
            "negative_exact_fault",
        )
    return "accepted"


def main():
    v = verify()
    p = Path(os.environ["RVA_RB_SHORT_RECEIPT"])
    need(p.stat().st_size <= 1024 * 1024, "receipt_size")
    r = json.loads(p.read_text())
    verdict = validate(r, v)
    print("RB short independent F9 disposition", verdict)
    raise SystemExit(0 if verdict == "accepted" else 1)


if __name__ == "__main__":
    main()
