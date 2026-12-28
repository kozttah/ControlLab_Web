"""Offline F9 opening receipt validator. Does not train or access GPU."""

from __future__ import annotations
import json
import math
import os
import statistics
import re
from pathlib import Path

N = 1536
S = 1632
P = 323
C = 256
K = 90
MODES = [
    x for i in range(5) for x in (("serial", "width2") if i % 2 == 0 else ("width2", "serial"))
]
NEG = ["default", "cap", "soft", "badmode", "info_error", "cancel"]
PIPE = [
    "score_lanes",
    "reduce_initial",
    "reduce_final",
    "selected_vjp",
    "pack_witness",
    "validate_meta_rows",
    "scan",
    "regression",
    "adam",
    "pack",
]
MARKS = (
    ["start"]
    + [
        f"{x}_{y}"
        for x in (
            "adapter",
            "device",
            "source",
            "descriptor",
            "bytes",
            "buffers",
            "kernel",
            "trainer",
        )
        for y in ("start", "end")
    ]
    + ["end"]
)
SIZES = [
    4 + 32 * C,
    4 * (K + 366),
    112 * C,
    512 * C,
    180 * C,
    8 * (K + 46),
    400 * C,
    6 * S * 4,
    28 * S * 4,
    28 * S * 4,
    N * 4,
    N * 4,
    (3 * P + 64) * 4,
    64 * P * 4,
    P * 4,
    128,
    128,
    16936,
    16936,
    400 * S,
    36 * S,
]
USAGES = [
    136,
    136,
    132,
    9,
    128,
    136,
    132,
    140,
    140,
    140,
    140,
    140,
    140,
    140,
    140,
    140,
    9,
    140,
    9,
    140,
    140,
]
BINDS = [
    [0, 1, 2, 4, 5, 6],
    [0, 1, 2, 4, 6, 15, 20],
    [8, 7, 1, 19, 20, 15, 13],
    [8, 9, 10, 15, 7, 1, 19, 13],
    [7, 8, 10, 11, 12, 1, 13, 15],
    [12, 13, 14, 15],
    [12, 8, 17, 15],
]


def need(ok, label):
    if not ok:
        raise ValueError(label)


def count(events, key):
    return sum(e[0] == key for e in events)


def ordered_comp(comp):
    sequence = []
    for c in comp:
        need(
            c["outcome"] in ("resolved", "rejected")
            and math.isfinite(c["start"])
            and math.isfinite(c["end"])
            and 0 <= c["start"] <= c["end"]
            and type(c["start_seq"]) is int
            and type(c["end_seq"]) is int
            and c["start_seq"] < c["end_seq"],
            "compile_timeline",
        )
        sequence.extend([(c["start_seq"], 1), (c["end_seq"], -1)])
    ordered = sorted(sequence)
    need([i for i, _ in ordered] == list(range(1, len(ordered) + 1)), "compile_sequence")
    current = peak = 0
    for _, d in ordered:
        current += d
        need(current >= 0, "occupancy_underflow")
        peak = max(peak, current)
    need(current == 0, "occupancy_leak")
    return peak


def opening(record, fixture):
    mode = record["mode"]
    events = record["events"]
    route = mode in ("serial", "width2", "default")
    need(
        record["success"] is True
        and record["cleanup"] is True
        and record["liveProxy"] == 0
        and all(math.isfinite(record[k]) and record[k] >= 0 for k in ("boot_ms", "opening_ms")),
        "opening_receipt",
    )
    need(
        not any(e[0] in ("prohibited", "sync_pipeline") for e in events),
        "no_opening_compute",
    )
    need(record["peak"] == ordered_comp(record["comp"]), "actual_occupancy")
    if mode == "badmode":
        need(
            not events
            and record["reason"] == "unsupported_profile"
            and record["checkpoint"] is None,
            "badmode",
        )
        return
    need(
        record["software"] is True and count(events, "adapter") == 1,
        "software_actual_adapter",
    )
    if mode == "soft":
        need(
            events == [["adapter"]] and record["reason"] == "software_refused",
            "software_refusal",
        )
        return
    need(
        count(events, "device") == count(events, "device_destroy") == 1,
        "device_owner_cleanup",
    )
    if mode == "cap":
        need(
            record["reason"] in ("resource_limit", "RESOURCE_LIMIT")
            and count(events, "new") == count(events, "module") == count(events, "pipeline") == 0,
            "cap_refusal",
        )
        return
    created = [e for e in events if e[0] == "new"]
    dest = [e[1] for e in events if e[0] == "destroy"]
    need(
        created
        == [["new", i, n, u, False] for i, (n, u) in enumerate(zip(SIZES, USAGES, strict=True), 1)]
        and sorted(dest) == list(range(1, 22)),
        "exact_inventory_cleanup",
    )
    need(
        [e for e in events if e[0] == "write"]
        == [
            ["write", i, 0, n, 0]
            for i, n in (
                (2, SIZES[1]),
                (6, SIZES[5]),
                (8, SIZES[7]),
                (13, SIZES[12]),
                (16, 128),
            )
        ],
        "exact_upload_roster",
    )
    need(record["hashes"] == fixture["upload_hashes"], "actual_upload_identity")
    if not route:
        need(
            record["hit"] is True
            and record["checkpoint"] is None
            and record["profile"] is None
            and record["identity"] is None
            and record["peak"] == 2,
            "fault_no_publication",
        )
        if mode == "info_error":
            need(
                record["reason"] == "compute_failed"
                and count(events, "info") == 2
                and count(events, "module") == 2
                and count(events, "pipeline") == 0
                and record["errors"] == 0,
                "info_failure",
            )
        else:
            need(
                mode == "cancel"
                and record["reason"] == "cancelled"
                and count(events, "info") == 3
                and count(events, "pipeline") == 2,
                "cancel_no_next_wave",
            )
        return
    need(
        record["reason"] is None
        and record["errors"] == 0
        and record["software"]
        and record["checkpoint"] == {"generation": 0, "committed": 0, "clock": 0, "state": "ready"},
        "no_training",
    )
    identity = record["identity"]
    need(
        identity["typed_hash"] == fixture["typed_hash"]
        and identity["raw_hash"] == fixture["raw_hash"]
        and identity["profile"] == "q01"
        and identity["seed"] == 0
        and identity["updates"] == 40,
        "source_identity",
    )
    need(
        count(events, "module") == count(events, "info") == 9 and count(events, "pipeline") == 10,
        "compilation_roster",
    )
    need(
        [e[1] for e in events if e[0] == "module"] == list(range(1, 10))
        and [e[1] for e in events if e[0] == "info"] == list(range(1, 10)),
        "module_info_roster",
    )
    # Trainer jobs may issue pipeline/bind calls in either completion order within a wave.
    pipe_events = [e[1:] for e in events if e[0] == "pipeline"]
    expect = [[n, i] for n, i in zip(PIPE, [2, 3, 3, 1, 4, 5, 6, 7, 8, 9], strict=True)]
    binds = [e[1] for e in events if e[0] == "bind"]
    expect_bind = [[[i, k + 1, 0, -1] for i, k in enumerate(b)] for b in BINDS]
    need(pipe_events[:4] == expect[:4] and binds[0] == expect_bind[0], "kernel_roster")
    for j in range(0, 6, 2 if mode == "width2" else 1):
        n = 2 if mode == "width2" else 1
        need(
            sorted(pipe_events[4 + j : 4 + j + n]) == sorted(expect[4 + j : 4 + j + n])
            and sorted(binds[1 + j : 1 + j + n]) == sorted(expect_bind[1 + j : 1 + j + n]),
            "trainer_wave_roster",
        )
    need(
        len(binds) == 7
        and len(record["module_hashes"]) == 9
        and all(re.fullmatch("[0-9a-f]{64}", h) for h in record["module_hashes"])
        and all(c["outcome"] == "resolved" for c in record["comp"]),
        "compiled_complete",
    )
    need(record["peak"] == (2 if mode == "width2" else 1), "mode_width")
    # Verify every full wave settles before a later wave starts; one global scope.
    c = record["comp"]
    groups = []
    for kind, ids in [("info", [1, 2, 3]), ("pipeline", PIPE[:4])]:
        width = 2 if mode == "width2" else 1
        groups.extend(
            [[(kind, id_) for id_ in ids[i : i + width]] for i in range(0, len(ids), width)]
        )
    width = 2 if mode == "width2" else 1
    for i in range(0, 6, width):
        groups.append(
            [("info", 4 + j) for j in range(i, i + width)]
            + [("pipeline", PIPE[4 + j]) for j in range(i, i + width)]
        )
    last = 0
    for group in groups:
        found = [x for x in c if (x["kind"], x["id"]) in group]
        need(
            len(found) == len(group) and min(x["start_seq"] for x in found) > last,
            "wave_barrier",
        )
        last = max(x["end_seq"] for x in found)
    need(len(c) == 19, "compile_total")
    if mode == "default":
        need(record["profile"] is None, "default_profile_absent")
    else:
        p = record["profile"]
        need(p["mode"] == mode and set(p["marks"]) == set(MARKS), "profile_marks")
        marks = [p["marks"][k] for k in MARKS]
        need(
            marks[0] == 0
            and all(math.isfinite(x) and 0 <= x <= record["opening_ms"] for x in marks)
            and marks == sorted(marks),
            "profile_monotonic",
        )
    counter = record["counters"]
    need(
        counter["kernel"]["pipelineCreates"] == 4
        and counter["trainer"]["pipelineCreates"] == 6
        and counter["kernel"]["dispatches"]
        == counter["trainer"]["dispatches"]
        == counter["trainer"]["minibatches"]
        == 0,
        "opening_counters",
    )


def summarize(rows):
    def stat(a):
        q = statistics.quantiles(a, n=4, method="inclusive")
        return {"median": statistics.median(a), "iqr": q[2] - q[0]}

    pairs = []
    durations = {k: {"serial": [], "width2": []} for k in ["opening", "boot", *MARKS[1:-1:2]]}
    for i in range(0, 10, 2):
        pair = {r["mode"]: r for r in rows[i : i + 2]}
        a, b = pair["serial"], pair["width2"]
        for r in (a, b):
            need(
                all(r[k] == rows[0][k] for k in ("identity", "module_hashes", "hashes")),
                "all_openings_same_input",
            )
            d = r["profile"]["marks"]
            mode = r["mode"]
            for stage, by_mode in durations.items():
                value = (
                    r[stage + "_ms"]
                    if stage in ("opening", "boot")
                    else d[stage.replace("_start", "_end")] - d[stage]
                )
                by_mode[mode].append(value)
        need(b["opening_ms"] > 0, "positive_opening")
        pairs.append(a["opening_ms"] / b["opening_ms"])
    summary = {
        k: {
            "serial": stat(v["serial"]),
            "width2": stat(v["width2"]),
            "paired_serial_minus_width2_ms": stat(
                [a - b for a, b in zip(v["serial"], v["width2"], strict=True)]
            ),
        }
        for k, v in durations.items()
    }
    return {"ratios": pairs, **stat(pairs), "stages_ms": summary}


def validate(receipt):
    need(
        receipt["stage"] == "complete"
        and receipt["success"] is True
        and receipt["hardware"] is receipt["qualified"] is False,
        "scope",
    )
    expected = {
        "typed_hash": "a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e",
        "raw_hash": "e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e",
        "upload_hashes": [
            [2, 1824, "e1448febe7e9f503cc01b232155447d3a891797ab2506e57fa233ec0b353ab38"],
            [6, 1088, "43aeff9eb9eb27690ae6df19ca820399035a3e5b4cd3c633f4dc9f14f02e5cbb"],
            [8, 39168, "f2c343b477424da988d6c2f28b523205452508dc29dee12becc27fec776c7c58"],
            [13, 4132, "3be36095298c025691778a4f5d7f382455c7afd05e57228ad7d97742f51ce6e8"],
            [16, 128, "38723a2e5e8a17aa7950dc008209944e898f69a7bd10a23c839d341e935fd5ca"],
        ],
    }
    need(receipt["fixture"] == expected, "independent_fixture_pin")
    rows = receipt["rows"]
    need([x["mode"] for x in rows] == MODES + NEG, "fixed_roster")
    for row in rows:
        opening(row, receipt["fixture"])
    need(receipt["summary"] == summarize(rows[:10]), "paired_summary")
    return True


if __name__ == "__main__":
    from source_gate import verify

    r = json.loads(Path(os.environ["RVA_SETUP_RECEIPT"]).read_text())
    need(r["source"] == verify()["source"], "source_pin")
    validate(r)
