"""Receipt-only F9 check; no new numerical training."""

from __future__ import annotations

import json
import os
from pathlib import Path

from source_gate import verify, need

ROSTER = [(s, v, m) for s in (0, 9) for v in ("modular", "fused") for m in ("lean", "audit")]


def compare(lanes):
    need(len(lanes) == 4, "four_short_cells")
    first = lanes[0]
    digests = [x["source_digest"] for x in lanes]
    need(
        len(set(digests)) == 4
        and all(
            type(x) is str and len(x) == 64 and all(c in "0123456789abcdef" for c in x)
            for x in digests
        ),
        "own_source_session_digests",
    )
    for x in lanes[1:]:
        need(
            all(
                x[k] == first[k]
                for k in (
                    "teacher_sha256",
                    "witness_sha256",
                    "network_sha256",
                    "clock",
                )
            )
            and [e["pack_sha256"] for e in x["epochs"]]
            == [e["pack_sha256"] for e in first["epochs"]],
            "exact_variant",
        )
    need(lanes[1]["audit_sha256"] == lanes[3]["audit_sha256"], "exact_audit")


def validate(r, v):
    need(
        r["source"] == v["source"]
        and r["fused_reverse"] == v["fused_reverse"]
        and r["reverse"] == v["reverse"]
        and r["setup_reverse"] == v["setup_reverse"],
        "source_receipt",
    )
    need(r["hardware"] is r["qualified"] is r["full_r80"] is False, "scope")
    if r["stage"] != "complete" or r["success"] is not True:
        return "ND"
    c = r["canaries"]
    need(
        c["software"] and c["cleanup"] and set(c["results"]) == {"zero", "positive", "flag"},
        "canaries",
    )
    for x in c["results"].values():
        need(
            x["actual"]
            and x["bitwise"]
            and x["modular"]["dispatches"] == 6
            and x["fused"]["dispatches"] == 3,
            "canary_roster",
        )
        for q in ("modular", "fused"):
            need(x[q]["buffers"] == x[q]["destroyed"] == 10 and x[q]["maps"] == 1, "canary_cleanup")
    lanes = r["results"]
    need([(x["seed"], x["variant"], x["mode"]) for x in lanes] == ROSTER, "eight_exact_cells")
    for x in lanes:
        seed, variant, mode = (x["seed"], x["variant"], x["mode"])
        audit = mode == "audit"
        fused = variant == "fused"
        n = x["native_actor"]
        c = x["counters"]
        h = x["handoff"]
        need(
            x["cleanup"] is True
            and x["fault"]
            == {
                "reason": "cancelled",
                "retained_epoch": 2,
                "epochs": 2,
                "clock": x["clock"],
                "actual": True,
            },
            "cancel_atomic",
        )
        need(
            x["clock"] == 48
            and c["batches"] == c["updates"] == 48
            and c["skipped"] == 0
            and len(x["epochs"]) == 2,
            "48_attempts",
        )
        need(
            [e["epoch"] for e in x["epochs"]] == [1, 2]
            and [e["clock"] for e in x["epochs"]] == [24, 48]
            and all(e["updates"] == 24 and e["skipped"] == 0 for e in x["epochs"]),
            "actual_epochs",
        )
        dispatch = 2 * (73 if audit else 49) if fused else 2 * (169 if audit else 121)
        need(
            c["dispatches"] == n["actorDispatches"] == dispatch
            and c["pipelineCreates"] == ((4 if audit else 3) if fused else (8 if audit else 6))
            and c["maps"] == n["actorMaps"] == (4 if audit else 2),
            "native_roster",
        )
        need(
            c["teacherUploads"] == n["teacherUploads"] == h["uploadBytes"] == 0
            and c["teacherTransferred"] is True
            and h["teacherTransfers"] == n["transferredTeacher"] == 1
            and h["seals"] == 1
            and n["deviceDestroyed"] == 1,
            "residence",
        )
        need(
            len(x["audit_sha256"]) == (2 if audit else 0)
            and bool(x["metrics"]) == audit
            and all(q["sign_far_disagreements"] == 0 for q in x["mask_counts"].values()),
            "audit",
        )
        expect = 84513696 + 2208 * (seed == 9) if audit else 79128096 + 480 * (seed == 9)
        need(x["reserve"] == expect, "reservation")
    compare(lanes[:4])
    compare(lanes[4:])
    return "accepted"


def main():
    v = verify()
    r = json.loads(Path(os.environ["RVA_FUSED_SHORT_RECEIPT"]).read_text())
    verdict = validate(r, v)
    print("Fused short F9 disposition:", verdict, flush=True)
    raise SystemExit(0 if verdict == "accepted" else 1)


if __name__ == "__main__":
    main()
