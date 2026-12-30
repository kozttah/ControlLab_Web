"""Receipt-only independent RVC07 closure checker (no native execution)."""

from __future__ import annotations
import json
import math
import os
from pathlib import Path
import re

from source_gate import ROOT, need, verify

ROSTER = [(s, p, m) for s in (0, 9) for p in ("C", "RBC") for m in ("lean", "audit")]
FAULTS = [(0, "C", m) for m in ("cancel", "device_loss", "bad_pack")]
SOURCE = json.loads(
    (ROOT / "tests/performance/webgpu_rva_actor_quality/SOURCE_ROSTER.json").read_text()
)
BLOCK = 1661728
PACK = 9688


def hex64(x):
    return type(x) is str and re.fullmatch("[0-9a-f]{64}", x) is not None


def finite(x):
    return type(x) in (int, float) and math.isfinite(x) and x >= 0


def pair(lean, audit):
    need(
        lean["seed"] == audit["seed"]
        and lean["profile"] == audit["profile"]
        and lean["mode"] == "lean"
        and audit["mode"] == "audit",
        "pair_identity",
    )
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


def check_epoch(e, rows, profile, audit, epoch, clock):
    need(
        e["epoch"] == epoch
        and type(e["updates"]) is int
        and type(e["skipped"]) is int
        and min(e["updates"], e["skipped"]) >= 0
        and e["updates"] + e["skipped"] == 24
        and e["clock"] == clock + e["updates"] <= 48,
        "updates_clock",
    )
    need(
        all(hex64(e[k]) for k in ("pack_sha256", "network_sha256", "checkpoint_digest")),
        "epoch_hashes",
    )
    need(finite(e["loss"]) and e["loss"] <= (1.00001 if profile == "C" else 6.00003), "loss")
    p = e["native"]
    d = (2113 if profile == "C" else 2233) + (60 if audit else 0)
    n = 13 if audit else 1
    need(
        p["dispatches"] == d
        and p["copies"] == p["maps"] == p["submits"] == n
        and p["uploaded"] == 4 * rows + 416
        and p["downloaded"] == PACK + (12 * BLOCK if audit else 0)
        and p["pack_sha"] == e["pack_sha256"]
        and p["phase0Dispatches"] == (24 if profile == "RBC" else 0)
        and p["phase1Dispatches"] == 384,
        "epoch_native",
    )
    need(
        (
            audit
            and type(p["audit_hashes"]) is list
            and len(p["audit_hashes"]) == 12
            and all(hex64(s) for s in p["audit_hashes"])
        )
        or (not audit and p["audit_hashes"] is None),
        "audit_hashes",
    )
    need((e["science"] is not None) == audit, "audit_science_presence")
    terms = e["terms"]
    need(
        set(terms) == {"R", "B", "C"}
        and all(finite(v) for v in terms.values())
        and terms["R"] <= 4.00001
        and terms["B"] <= 1.00001
        and terms["C"] <= 1.00001
        and (profile == "RBC" or terms["R"] == terms["B"] == 0)
        and abs(e["loss"] - sum(terms.values())) <= 1e-5 + 1e-4 * sum(terms.values()),
        "term_values",
    )
    v = e["visits"]
    lo, hi = e["visit_min"], e["visit_max"]
    st = e["stops"]
    need(
        all(type(z) is int and z >= 0 for z in (v, lo, hi, *st))
        and len(st) == 4
        and sum(st) == rows
        and 0 < lo <= hi <= 1024
        and 24 * lo <= v <= 24 * hi
        and rows - st[0] + 15 * st[3] <= v <= 16 * (rows - st[0]),
        "visits",
    )
    if audit:
        sc = e["science"]
        need(
            set(sc)
            == {
                "metrics",
                "audit_sha256",
                "audit_hashes",
                "batches",
                "guards",
                "rb_guards",
                "nonzero_c",
                "verified_updates",
                "near_kinks",
                "minimum_margin",
                "rb_counts",
                "visits",
                "visit_counts",
                "stops",
            },
            "science_fields",
        )
        vc = sc["visit_counts"]
        need(
            sc["batches"] == 24
            and len(vc) == 24
            and all(type(q) is int and 0 < q <= 1024 for q in vc)
            and vc[-1] <= 16 * (rows % 64)
            and sum(vc) == v == sc["visits"]
            and min(vc) == lo
            and max(vc) == hi
            and sc["stops"] == st
            and sc["verified_updates"] == e["updates"],
            "science_visits",
        )
        need(sc["audit_hashes"] == p["audit_hashes"] and hex64(sc["audit_sha256"]), "science_audit")
        need(
            type(sc["nonzero_c"]) is int
            and 0 <= sc["nonzero_c"] <= 24
            and type(sc["guards"]) is int
            and 0 <= sc["guards"] <= v
            and type(sc["rb_guards"]) is int
            and 0 <= sc["rb_guards"] <= rows
            and type(sc["near_kinks"]) is int
            and 0 <= sc["near_kinks"] <= 28 * (v + rows)
            and finite(sc["minimum_margin"]),
            "science_counters",
        )
        rc = sc["rb_counts"]
        need(
            len(rc) == 9
            and all(type(q) is int and 0 <= q <= rows for q in rc)
            and (profile == "RBC" or not any(rc) and sc["rb_guards"] == 0),
            "science_rb",
        )
        ms = sc["metrics"]
        need(
            type(ms) is dict
            and bool(ms)
            and all(
                type(z) is dict
                and set(z) == {"max_abs", "rel95"}
                and all(finite(q) for q in z.values())
                for z in ms.values()
            )
            and all(
                any(k.startswith(t + "_") for k in ms)
                for t in ("raw64", "represented64", "ordered32")
            )
            and "actual_adam_replay" in ms,
            "science_metrics",
        )

    return e["clock"]


def check_lane(x):
    need(
        set(x)
        == {
            "seed",
            "profile",
            "mode",
            "source_digest",
            "source_native",
            "source_final",
            "source_quality",
            "teacher_sha256",
            "witness_sha256",
            "network_sha256",
            "clock",
            "epochs",
            "admission",
            "native_refusals",
            "source_closed",
            "native_actor",
            "counters",
            "handoff",
            "reserve",
            "spool",
            "cleanup",
        },
        "lane_fields",
    )
    need(
        type(x["source_final"]) is dict
        and type(x["source_quality"]) is dict
        and x["source_quality"]["status"] == "accepted",
        "source_quality",
    )
    seed, profile, mode = x["seed"], x["profile"], x["mode"]
    audit = mode == "audit"
    shared = profile == "RBC"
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
        clock = check_epoch(e, rows, profile, audit, i, clock)
    need(clock == x["clock"] and x["network_sha256"] == es[-1]["network_sha256"], "final_clock")
    a, n, h = x["counters"], x["native_actor"], x["handoff"]
    dispatch = 2 * ((2113 if profile == "C" else 2233) + (60 if audit else 0))
    maps = 26 if audit else 2
    need(
        a["batches"] == 48
        and a["epochs"] == 2
        and a["updates"] == clock
        and a["skipped"] + clock == 48
        and a["dispatches"] == n["actorDispatches"] == dispatch
        and a["maps"] == n["actorMaps"] == maps
        and a["pipelineCreates"] == (22 if audit else 19),
        "actor_counters",
    )
    need(
        a["writes"] == 7 + 2 * shared
        and a["uploadBytes"] == n["actorUploads"] == 4056 + 2 * (4 * rows + 416) + 8 * shared
        and a["copies"] == n["actorCopies"] == maps
        and a["submits"] == n["actorSubmits"] == maps,
        "actor_transfer",
    )
    need(
        a["checkpointReads"] == 2
        and a["checkpointBytes"] == 2 * PACK
        and a["auditReads"] == (24 if audit else 0)
        and a["auditBytes"] == x["spool"] == (24 * BLOCK if audit else 0)
        and n["actorDownloaded"] == 2 * PACK + (24 * BLOCK if audit else 0),
        "actor_readback",
    )
    need(
        a["teacherTransferred"] is True
        and a["teacherUploads"] == n["teacherUploads"] == h["uploadBytes"] == 0
        and h["teacherTransfers"] == n["transferredTeacher"] == 1
        and h["seals"] == 2
        and n["deviceDestroyed"] == 1
        and n["phaseBuffers"] == n["phaseWrites"] == 2 * shared
        and n["sharedPipeline"] is shared
        and n["phase0Dispatches"] == 48 * shared
        and n["phase1Dispatches"] == 768,
        "same_device_handoff",
    )
    need(
        a["buffersCreated"] == (18 if audit else 16) + 2 * shared
        and a["buffersDestroyed"] == (19 if audit else 17) + 2 * shared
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
    need(
        n["allocations"] == (22 if audit else 20) + 2 * shared
        and a["allocatedBytes"]
        == 332956 + 4 * (seed == 9) + (2 * BLOCK if audit else 0) + 8 * shared
        and a["copyBytes"] == n["actorDownloaded"]
        and h["allocatedBytes"] == 36 * rows + 32 + 1292 + (40 * rows + 5200)
        and h["writes"] == h["uploadBytes"] == 0,
        "allocation_bytes",
    )
    reserve = (100406328 if audit else 80465592) + 480 * (seed == 9) + 48 * shared
    need(x["reserve"] == reserve <= 96 * 1024**2, "modeled_cap")


def check_fault(f, positive):
    mode = f["mode"]
    need(
        f["seed"] == 0
        and f["profile"] == "C"
        and f["cleanup"] is True
        and f["source_native"] == positive["source_native"]
        and f["teacher_sha256"] == positive["teacher_sha256"]
        and f["witness_sha256"] == positive["witness_sha256"]
        and f["network_sha256"] == positive["epochs"][0]["network_sha256"]
        and f["clock"] == positive["epochs"][0]["clock"]
        and f["epoch"] == positive["epochs"][0]["pack_sha256"],
        "fault_retained",
    )
    p = f["fault"]
    need(
        p["mode"] == mode
        and p["reason"]
        == {"cancel": "cancelled", "device_loss": "device_lost", "bad_pack": "invalid_readback"}[
            mode
        ]
        and p["actual"] is True
        and p["retained_epoch"] == 1
        and p["clock"] == f["clock"]
        and p["cleanup"] is True,
        "fault_actual",
    )
    v = p["proof"]
    need(
        v["priorDispatches"] == 2113
        and v["attemptedNextDispatches"] == (0 if mode == "cancel" else 2113)
        and v["nextReadbacks"] == (1 if mode == "bad_pack" else 0)
        and v["actualNaN"] == (mode == "bad_pack")
        and v["deviceDestroys"] == (2 if mode == "device_loss" else 1)
        and v["sourceFrozen"] is v["cleanup"] is True,
        "fault_native",
    )


def validate(r, v):
    need(
        r["schema"] == "rvc-short-shared/1"
        and r["success"] is True
        and r["stage"] == "complete"
        and r["hardware"] is r["qualified"] is r["full_r80"] is False
        and r["source"] == v["source"]
        and r["paths"] == v["paths"]
        and r["component"] == v["a2_component"]
        and r["historical_short"] == v["historical_short"]
        and r["finite_component"] == v["finite_component"]
        and "failure" not in r,
        "receipt_identity",
    )
    lanes = r["results"]
    faults = r["faults"]
    need(
        [(x["seed"], x["profile"], x["mode"]) for x in lanes] == ROSTER
        and [(x["seed"], x["profile"], x["mode"]) for x in faults] == FAULTS,
        "roster",
    )
    for x in lanes:
        check_lane(x)
    for i in range(0, 8, 2):
        pair(lanes[i], lanes[i + 1])
    for f in faults:
        check_fault(f, lanes[0])
    all_lanes = lanes + faults
    need(
        all(hex64(x["source_digest"]) for x in all_lanes)
        and len({x["source_digest"] for x in all_lanes}) == 11,
        "fresh_sources",
    )
    for seed in (0, 9):
        same = [x for x in all_lanes if x["seed"] == seed]
        need(
            len({x["teacher_sha256"] for x in same})
            == len({x["witness_sha256"] for x in same})
            == 1,
            "fixed_source",
        )
    need(
        sum(e["updates"] + e["skipped"] for x in lanes for e in x["epochs"]) == 384
        and sum(
            e["updates"] + e["skipped"] for x in lanes if x["mode"] == "audit" for e in x["epochs"]
        )
        == 192,
        "attempts_total",
    )
    return "accepted"


def main():
    p = Path(os.environ["RVC_SHORT_RECEIPT"])
    need(p.is_file() and p.stat().st_size <= 1024 * 1024, "receipt_bound")
    r = json.loads(p.read_text())
    print(validate(r, verify()))


if __name__ == "__main__":
    main()
