"""Synthetic receipt-contract checks only; no native execution."""

import copy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_receipt import (  # noqa: E402
    BINDS,
    MARKS,
    PIPE,
    SIZES,
    USAGES,
    opening,
    ordered_comp,
    summarize,
)
from source_gate import sha, reverse, verify  # noqa: E402


def fixture_record(mode):
    fixture = {
        "typed_hash": "1" * 64,
        "raw_hash": "2" * 64,
        "upload_hashes": [[i, SIZES[i - 1], str(i) * 64] for i in (2, 6, 8, 13, 16)],
    }
    events = (
        [["adapter"], ["device"]]
        + [["new", i, n, u, False] for i, (n, u) in enumerate(zip(SIZES, USAGES, strict=True), 1)]
        + [["write", i, 0, SIZES[i - 1], 0] for i in (2, 6, 8, 13, 16)]
    )
    comp = []
    seq = 0

    def wave(kind, names):
        nonlocal seq
        for name in names:
            seq += 1
            comp.append(
                dict(
                    kind=kind,
                    id=name,
                    start=seq,
                    start_seq=seq,
                    end=0,
                    end_seq=0,
                    outcome="resolved",
                )
            )
        for item in comp[-len(names) :]:
            seq += 1
            item.update(end=seq, end_seq=seq)

    width = 2 if mode == "width2" else 1
    for kind, names in [("info", [1, 2, 3]), ("pipeline", PIPE[:4])]:
        for i in range(0, len(names), width):
            wave(kind, names[i : i + width])
    for i in range(0, 6, width):
        wave("info", list(range(4 + i, 4 + min(i + width, 6))))
        wave("pipeline", PIPE[4 + i : 4 + min(i + width, 6)])
    events += (
        [["module", i] for i in range(1, 10)]
        + [["info", i] for i in range(1, 10)]
        + [["pipeline", n, i] for n, i in zip(PIPE, [2, 3, 3, 1, 4, 5, 6, 7, 8, 9], strict=True)]
        + [["bind", [[j, k + 1, 0, -1] for j, k in enumerate(b)]] for b in BINDS]
        + [["destroy", i] for i in range(1, 22)]
        + [["device_destroy"]]
    )
    record = dict(
        success=True,
        mode=mode,
        software=True,
        cleanup=True,
        liveProxy=0,
        boot_ms=10,
        opening_ms=100,
        profile=None
        if mode == "default"
        else {"mode": mode, "marks": dict(zip(MARKS, range(18), strict=True))},
        identity={
            "typed_hash": fixture["typed_hash"],
            "raw_hash": fixture["raw_hash"],
            "profile": "q01",
            "seed": 0,
            "updates": 40,
        },
        checkpoint={"generation": 0, "committed": 0, "clock": 0, "state": "ready"},
        events=events,
        comp=comp,
        peak=width,
        hashes=fixture["upload_hashes"],
        module_hashes=["a" * 64] * 9,
        reason=None,
        errors=0,
        counters={
            "kernel": {"pipelineCreates": 4, "dispatches": 0},
            "trainer": {"pipelineCreates": 6, "dispatches": 0, "minibatches": 0},
        },
    )
    return fixture, record


@pytest.mark.parametrize("mode", ["serial", "width2", "default"])
def test_positive_receipt(mode):
    fx, r = fixture_record(mode)
    opening(r, fx)


@pytest.mark.parametrize(
    "field",
    ["occupancy", "compute", "upload", "clock", "marks", "bind", "destroy", "mode"],
)
def test_reject_spoofed_opening(field):
    fx, r = fixture_record("width2")
    r = copy.deepcopy(r)
    if field == "occupancy":
        r["peak"] = 1
    elif field == "compute":
        r["events"].append(["prohibited", "submit"])
    elif field == "upload":
        r["hashes"][0][2] = "f" * 64
    elif field == "clock":
        r["checkpoint"]["clock"] = 1
    elif field == "marks":
        r["profile"]["marks"]["kernel_end"] = -1
    elif field == "bind":
        next(e for e in r["events"] if e[0] == "bind")[1][0][1] = 22
    elif field == "destroy":
        r["events"].append(["destroy", 21])
    else:
        r["mode"] = "serial"
    with pytest.raises(ValueError):
        opening(r, fx)


def test_pair_summary_and_sequence():
    a = fixture_record("serial")[1]
    b = fixture_record("width2")[1]
    b["opening_ms"] = 50
    summary = summarize([a, b] * 5)
    assert {k: summary[k] for k in ("ratios", "median", "iqr")} == {
        "ratios": [2.0] * 5,
        "median": 2.0,
        "iqr": 0.0,
    }
    assert summary["stages_ms"]["opening"]["paired_serial_minus_width2_ms"]["median"] == 50
    bad = copy.deepcopy(b["comp"])
    bad[0]["end_seq"] = 1
    with pytest.raises(ValueError):
        ordered_comp(bad)


def test_reverse_exact_minimal():
    a = b"old"
    b = b"new"
    row = {
        "path": "x",
        "oldSHA": sha(a),
        "revisedSHA": sha(b),
        "edits": [{"start": 0, "newLength": 3, "newSHA": sha(b), "oldBase64": "b2xk"}],
    }
    assert reverse(b, row) == a
    with pytest.raises(ValueError):
        reverse(b + b"x", row)


def test_manifest_exact():
    v = verify(environment=False)
    assert (
        len(v["setup_reverse"]) == 7
        and len(v["fusion_reverse"]) == 4
        and len(v["nested"]) == 13
        and v["paths"] >= 200
    )
    assert len(json.loads((Path(__file__).parent / "SETUP_REVERSE.json").read_text())) == 7
