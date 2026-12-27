"""Receipt-only independent disposition check; never executes train/rollout."""

from __future__ import annotations

import json
import os
from pathlib import Path

from source_gate import verify, need

PILOTS = (0, 9, 17)
HELDOUTS = (7, 23, 41)


def quality_disposition(q, seed):
    import numpy as np

    n = 4 if seed in PILOTS else 8
    need(set(q["arms"]) == {"fp64", "candidate", "zero"}, "actor_quality_arms")
    for rows in q["arms"].values():
        need(len(rows) == n and [r["index"] for r in rows] == list(range(n)), "actor_start_roster")

    def good(r):
        return (
            all(
                r[k] is True
                for k in (
                    "finite",
                    "complete",
                    "reached",
                    "stayed",
                    "window_completed",
                    "admissible",
                )
            )
            and r["exits"] == 0
            and r["outside"] == 0
            and r["cost"] is not None
            and r["arrival"] is not None
            and np.isfinite(r["cost"])
            and np.isfinite(r["arrival"])
            and r["state_max"] <= 1
            and r["action_max"] <= 1
        )

    ref, cand, zero = (q["arms"][k] for k in ("fp64", "candidate", "zero"))
    zero_valid = all(
        r["finite"]
        and r["complete"]
        and r["reason"] in ("observation_complete", "domain_exit", "arrival_timeout")
        for r in zero
    )
    relevant = zero if n == 4 else zero[4:]
    nontrivial = any(
        r["reason"] in ("domain_exit", "arrival_timeout") and not good(r) for r in relevant
    )
    eligible = q["disjoint"] and all(good(r) for r in ref) and zero_valid and nontrivial
    need(q["eligible"] == bool(eligible), "actor_reference_eligibility")
    if not eligible:
        return "ND"
    if not all(good(r) for r in cand):
        return "rejected"
    a, b = (np.array([r["cost"] for r in arm]) for arm in (cand, ref))
    return (
        "accepted"
        if np.median(a) <= 1.05 * np.median(b) + 0.18 and np.max(a) <= 1.05 * np.max(b) + 0.18
        else "rejected"
    )


def validate(state, v):
    need(
        state["source"] == v["source"]
        and state["reverse"] == v["reverse"]
        and state["a3_reverse"] == v["a3_reverse"],
        "receipt_source",
    )
    need(state["hardware"] is False and state["qualified"] is False, "no_hardware_or_qualification")
    completed = state["completed_seeds"]
    need(
        type(completed) is list
        and completed == list((PILOTS + HELDOUTS)[: len(completed)])
        and len(set(completed)) == len(completed),
        "ordered_roster",
    )
    need(set(state["results"]) == {str(s) for s in completed}, "no_omission")
    if len(completed) > 3:
        need(
            all(state["results"][str(s)]["quality"]["status"] == "accepted" for s in PILOTS),
            "heldout_admission",
        )
    need(
        state["old_regression"]["legacy_success"] and state["old_regression"]["r2_lean_audit"],
        "old_path",
    )
    need(set(state["negatives"]) == {"bad_pre", "cancel", "bad_post"}, "negative_roster")
    for mode, (reason, epoch) in {
        "bad_pre": ("invalid_readback", 0),
        "cancel": ("cancelled", 1),
        "bad_post": ("invalid_readback", 79),
    }.items():
        f = state["negatives"][mode]["fault"]
        need(
            f["reason"] == reason and f["retained_epoch"] == epoch and f["actual"] and f["cleanup"],
            "fault_atomicity",
        )
    for seed in completed:
        a = state["results"][str(seed)]
        count = 1534 if seed in (0, 17, 7) else 1535
        for mode in ("lean", "audit"):
            r = a[mode]
            need(
                r["seed"] == seed
                and r["mode"] == mode
                and r["cleanup"]
                and len(r["epochs"]) == 80
                and r["counters"]["batches"] == 1920,
                "native_roster",
            )
            prev = 0
            for i, e in enumerate(r["epochs"], 1):
                need(
                    e["epoch"] == i
                    and e["updates"] + e["skipped"] == 24
                    and e["clock"] == prev + e["updates"],
                    "actual_clock_chain",
                )
                prev = e["clock"]
            need(
                prev == r["clock"]
                and r["native_actor"]["teacherUploads"] == 0
                and r["native_actor"]["transferredTeacher"] == 1
                and r["native_actor"]["actorMaps"] == (160 if mode == "audit" else 80),
                "native_residence",
            )
            need(
                r["reserve"]
                == (
                    84513696 + 2208 * (count - 1534)
                    if mode == "audit"
                    else 79128096 + 480 * (count - 1534)
                ),
                "reserved_exact",
            )
            need((bool(r["metrics"])) == (mode == "audit"), "audit_mode")
            need(len(r["audit_sha256"]) == (80 if mode == "audit" else 0), "audit_epoch_roster")
            need(
                all(m["sign_far_disagreements"] == 0 for m in r["mask_counts"].values()),
                "audit_mask_guard",
            )
        need(
            a["lean"]["network_sha256"] == a["audit"]["network_sha256"]
            and [e["pack_sha256"] for e in a["lean"]["epochs"]]
            == [e["pack_sha256"] for e in a["audit"]["epochs"]],
            "lean_audit_identity",
        )
        q = a["quality"]
        need(quality_disposition(q, seed) == q["status"], "independent_actor_quality")
        need(q["status"] in ("accepted", "ND", "rejected"), "quality_status")
        need(seed == completed[-1] or q["status"] == "accepted", "failed_seed_cannot_continue")
    if state["stage"] == "complete":
        need(
            state["success"] is True
            and completed == list(PILOTS + HELDOUTS)
            and all(x["quality"]["status"] == "accepted" for x in state["results"].values()),
            "full_quality",
        )
        return "accepted"
    if state["stage"] == "quality_stop":
        need(
            state["success"] is False
            and completed
            and state["results"][str(completed[-1])]["quality"]["status"] == state["quality"],
            "quality_stop",
        )
        return "ND" if state["quality"] == "ND" else "changes_requested"
    return "ND"


def main():
    v = verify()
    r = json.loads(Path(os.environ["RVA_QUALITY_RECEIPT"]).read_text())
    disposition = validate(r, v)
    print("R80 F9 disposition:", disposition, flush=True)
    raise SystemExit(0 if disposition == "accepted" else 1)


if __name__ == "__main__":
    main()
