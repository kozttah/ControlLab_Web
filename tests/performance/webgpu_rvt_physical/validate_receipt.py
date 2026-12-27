"""Independent structural validator of first-triplet physical observations.

A receipt is not cryptographic attestation. Full paired campaign and same-device
audit/lean replay are separate PH04 work; this validator cannot qualify speed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
from pathlib import Path

CANDIDATES = 469422
ORIGINS = 66816
RAW = "e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e"
TYPED = "a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e"
HARDWARE = {
    "apple",
    "amd",
    "intel",
    "nvidia",
    "qualcomm",
    "arm",
    "imagination",
    "samsung",
    "broadcom",
}
LEAN = {
    "buffers": 21,
    "allocatedBytes": 1570148,
    "pipelines": 10,
    "submits": 1649,
    "dispatch": 4126,
    "copies": 1547,
    "copyBytes": 43891244,
    "maps": 322,
    "downloadBytes": 713536,
    "writes": 1700,
    "uploadBytes": 319172,
    "teacherChunks": 286,
    "teacherDispatches": 1716,
    "witnessDispatches": 286,
    "validatorDispatches": 82,
    "minibatches": 960,
    "progressPackets": 282,
    "progressBytes": 36096,
    "checkpointReads": 40,
    "checkpointBytes": 677440,
    "diagnosticReads": 0,
    "diagnosticBytes": 0,
    "witnessDiagnosticReads": 0,
    "witnessDiagnosticBytes": 0,
    "teacherRetentions": 40,
    "frozenCopies": 41,
}


def need(test, label):
    if not test:
        raise ValueError(label)


def digest(text, length=64):
    return type(text) is str and re.fullmatch(r"[0-9a-f]{" + str(length) + r"}", text) is not None


def positive(x, zero=False):
    return type(x) in (int, float) and math.isfinite(x) and (x >= 0 if zero else x > 0)


def count(x, exact=None):
    return type(x) is int and (x >= 0 if exact is None else x == exact)


def same_identity(i):
    need(i["raw_hash"] == RAW and i["typed_hash"] == TYPED, "frozen Q01 identity")


def adapter(a):
    need(
        set(a) == {"classification", "fallbackFlag", "vendorFamily", "physicalAttestationRequired"}
        and a["classification"] == "hardware_candidate"
        and a["fallbackFlag"] in ("info", "adapter", "both")
        and a["vendorFamily"] in HARDWARE
        and a["physicalAttestationRequired"] is True,
        "hardware candidate",
    )


def validate_quality(q):
    need(
        q["cleanup"] is True and q["status"] == "complete" and positive(q["wall_ms"]),
        "quality completed",
    )
    r = q["result"]
    need(set(r) == {"rust_wasm", "webgpu", "fp64_parity"}, "quality roster")
    need(
        r["fp64_parity"]["allclose"] is True and positive(r["fp64_parity"]["max_abs"], True),
        "FP64 parity",
    )
    cpu = None
    for name in ("rust_wasm", "webgpu"):
        a = r[name]
        need(a["eligible"] is True and a["status"] == "accepted", "quality gate")
        arms = a["arms"]
        need(set(arms) == {"python", name, "zero"}, "quality arm roster")
        for key, rows in arms.items():
            need(type(rows) is list and len(rows) == 4, "quality starts")
            for i, row in enumerate(rows):
                need(
                    count(row["index"], i)
                    and row["kind"] == "pilot"
                    and row["finite"] is True
                    and row["complete"] is True
                    and digest(row["trajectory_hash"]),
                    "quality trajectory ",
                )
                need(
                    row["reason"] in ("observation_complete", "arrival_timeout", "domain_exit"),
                    "quality reason",
                )
                if key != "zero":
                    need(
                        all(
                            row[k] is True
                            for k in ("reached", "stayed", "window_completed", "admissible")
                        )
                        and count(row["exits"], 0)
                        and row["outside"] == 0
                        and positive(row["cost"], True)
                        and positive(row["arrival"], True)
                        and row["arrival"] <= 28
                        and positive(row["state_max"], True)
                        and row["state_max"] <= 1
                        and positive(row["action_max"], True)
                        and row["action_max"] <= 1,
                        "quality control",
                    )
            if key == "zero":
                need(
                    not all(row["reached"] and row["stayed"] and row["admissible"] for row in rows),
                    "trivial zero",
                )
        if cpu is not None:
            need(arms["python"] == cpu, "independent reference consistency")
        cpu = arms["python"]
        c = [x["cost"] for x in arms[name]]
        d = [x["cost"] for x in cpu]
        need(
            statistics.median(c) <= 1.05 * statistics.median(d) + 0.18
            and max(c) <= 1.05 * max(d) + 0.18,
            "quality cost",
        )


def validate_arm(arm, engine):
    need(
        arm["engine"] == engine and arm["status"] == "complete" and positive(arm["wall_ms"]), "arm"
    )
    r = arm["result"]
    need(
        r["stage"] == "trained"
        and r["success"] is True
        and r["software"] is False
        and r["cleanup"] is True,
        "actual completion",
    )
    need(positive(r["bootstrap_ms"]), "bootstrap time")
    t = r["times"]
    need(
        all(
            positive(t[k], k == "observer_verify_ms" or k == "cleanup_ms")
            for k in ("setup_ms", "train_ms", "observer_verify_ms", "cleanup_ms", "core_ms")
        ),
        "elapsed",
    )
    need(
        t["observer_verify_ms"] <= t["train_ms"]
        and t["core_ms"] + 5 >= t["setup_ms"] + t["train_ms"] + t["cleanup_ms"]
        and arm["wall_ms"] + 5 >= r["bootstrap_ms"] + t["core_ms"],
        "clock chronology",
    )
    a = r["train"]
    need(
        all(
            count(a[k], v)
            for k, v in {
                "actual_updates": 40,
                "clock": 960,
                "origins": ORIGINS,
                "candidates": CANDIDATES,
            }.items()
        ),
        "exact full work",
    )
    if engine == "webgpu":
        same_identity(r["identity"])
        adapter(r["adapter"])
        need(
            a["native"] == LEAN and all(type(x) is int for x in a["native"].values()),
            "native clean totals",
        )
        need(
            a["stops"] == "updates"
            and len(a["teacher_counts"]) == 41
            and sum(a["teacher_counts"]) == CANDIDATES
            and a["teacher_active"] == [1534] * 41,
            "fresh teacher",
        )
        need(
            len(a["blocks"]) == 20
            and all(
                b == dict(ordinal=i, completed=2 * (i + 1), clock=48 * (i + 1))
                for i, b in enumerate(a["blocks"])
            ),
            "block chronology",
        )
        need(
            set(a["numeric_hashes"]) == {"params", "moments", "variances", "history"}
            and all(digest(v) for v in a["numeric_hashes"].values()),
            "numeric hash",
        )
    else:
        need(
            r["engine"] == engine
            and count(a["actual_teachers"], 81)
            and a["stop_reason"] == "epoch_limit",
            "CPU teacher",
        )
        same_identity(a["inputs"])
        need(
            len(a["teacher_counts"]) == 81
            and sum(a["teacher_counts"]) == CANDIDATES
            and a["teacher_active"] == ([1534, 96] * 40 + [1534]),
            "CPU teacher counters",
        )
        need(
            all(
                digest(a[k])
                for k in (
                    "checkpoint_sha",
                    "params_hash",
                    "moments_hash",
                    "variances_hash",
                    "history_hash",
                )
            ),
            "CPU checkpoint",
        )
        admission = a["admission"]
        need(
            admission["public_status"] == "resource_limit"
            and count(admission["public_work_cap"], 4000000)
            and admission["private_research"] is True
            and count(admission["work_cap"], 4817664),
            "private resource envelope",
        )
        need(
            positive(a["train_wall_seconds"])
            and positive(a["stock_training_seconds"])
            and a["stock_training_seconds"] <= a["train_wall_seconds"]
            and a["train_wall_seconds"] <= t["train_ms"] / 1000 + 0.005,
            "CPU timer",
        )
        p = a["engine_report"]
        need(
            p["engine_requested"] == ("rust_wasm" if engine == "rust" else engine)
            and p["fallback_reason"] is None
            and set(p["stages"]) == {"critic_vi"},
            "CPU provenance",
        )
        c = p["stages"]["critic_vi"]
        if engine == "python":
            need(
                p["engine_effective"] == "python"
                and p["executed_in_rust"] is False
                and not c
                and r["bridge_trace"] is None
                and r["runtime_counts"] is None,
                "Python only",
            )
        else:
            need(
                p["engine_effective"] == "hybrid"
                and p["executed_in_rust"] is True
                and count(c["rust_greedy_candidates"], CANDIDATES)
                and count(c["rust_vi_rows"], CANDIDATES)
                and count(c["rust_vi_compose_rows"], CANDIDATES)
                and c["rust_greedy_calls"] > 0
                and c["rust_actor_vjp_rows"] == c["rust_saved_rk4_rows"] > 0
                and c.get("python_scalar_fallbacks", 0) == 0
                and c.get("python_scalar_boundary_rows", 0) == 0,
                "Rust main teacher",
            )
            b = r["bridge_trace"]
            n = r["runtime_counts"]
            need(
                all(
                    count(b[k]) and b[k] > 0
                    for k in (
                        "bridge_greedy_calls",
                        "bridge_retained_rk4_rows",
                        "bridge_retained_vjp_rows",
                    )
                )
                and n["wasm_vi_batches"] > 0
                and n["wasm_actor_vjp_calls"] > 0,
                "actual Rust trace",
            )
    return t["core_ms"]


def validate_receipt(r, bundle_manifest, *, device_confirmed=False):
    need(
        type(r) is dict
        and r["schema"] == "rvtphys-observation/1"
        and r["scope"] == "first_triplet_observation_not_qualification",
        "receipt schema",
    )
    need(r["bundle_sha256"] == hashlib.sha256(bundle_manifest).hexdigest(), "bundle pin")
    m = json.loads(bundle_manifest)
    need(
        r["source"] == m["source"]
        and r["fixture_sha256"]
        == next(a["sha256"] for a in m["assets"] if a["path"] == "fixture.json"),
        "source/fixture pin",
    )
    need(
        type(r["browser"]) is str
        and re.fullmatch(r"(?:Edg|Chrome)/[0-9.]{1,40}", r["browser"])
        and r["secure_context"] is True
        and r["isolated"] is True,
        "browser identity",
    )
    need(
        r["hardware_confirmation"] is True and device_confirmed is True,
        "external device confirmation required",
    )
    opening = r["opening"]
    need(
        opening["engine"] == "opening"
        and opening["status"] == "complete"
        and positive(opening["wall_ms"]),
        "opening observed",
    )
    a = opening["result"]
    adapter(a["adapter"])
    same_identity(a["identity"])
    need(
        a["stage"] == "opening_only"
        and a["success"] is True
        and a["closed"] is True
        and count(a["buffers"], 21),
        "opening cleanup",
    )
    arms = r["arms"]
    need(
        type(arms) is list
        and len(arms) <= 3
        and [x["engine"] for x in arms] == ["python", "rust", "webgpu"][: len(arms)],
        "arm order",
    )
    if (
        r["status"] != "first_triplet_observed"
        or len(arms) != 3
        or any(x["status"] != "complete" for x in arms)
    ):
        return {"status": "incomplete_observation", "qualification": False}
    times = {k: validate_arm(a, k) for a, k in zip(arms, ("python", "rust", "webgpu"), strict=True)}
    need(arms[2]["result"]["adapter"] == opening["result"]["adapter"], "adapter class consistency")
    validate_quality(r["quality"])
    return {
        "status": "pilot_observation",
        "qualification": False,
        "core_ms": times,
        "ratios_observed": {
            "python_over_webgpu": times["python"] / times["webgpu"],
            "rust_over_webgpu": times["rust"] / times["webgpu"],
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--device-confirmed", action="store_true")
    parser.add_argument(
        "--pilot", action="store_true", help="Validate first-triplet observations only."
    )
    args = parser.parse_args()
    if args.receipt.stat().st_size > 256 * 1024 or args.manifest.stat().st_size > 1024 * 1024:
        raise SystemExit("Receipt too large")
    try:
        verdict = validate_receipt(
            json.loads(args.receipt.read_text()),
            args.manifest.read_bytes(),
            device_confirmed=args.device_confirmed,
        )
    except (KeyError, TypeError, ValueError, StopIteration, IndexError):
        raise SystemExit("Receipt rejected: schema/identity/quality or physical confirmation")
    print(json.dumps(verdict, allow_nan=False))
    # PH04 qualification cannot be closed by first triplet, even with a valid receipt.
    if not args.pilot or verdict["status"] != "pilot_observation":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
