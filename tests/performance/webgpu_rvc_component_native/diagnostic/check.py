"""Independent bounded diagnostic receipt checker; never accepts RVC05 WP."""

from __future__ import annotations
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from check_receipt import expected_native, roster, pins as parent_pins  # noqa:E402
from source_gate_diag import verify  # noqa:E402

ROOT = HERE.parents[3]
CELL = "guard_h_+1"
INDEX = 9
CATEGORIES = {
    "shape",
    "count_stop",
    "tail_control",
    "padding",
    "identity_flags",
    "nonfinite_state",
    "nonfinite_successor",
    "nonfinite_action",
    "nonfinite_margin",
    "negative_margin",
    "invalid_sentinel",
    "continuity",
    "total",
}
TANH = {"nonfinite", "minus_one", "zero", "one", "below", "above", "interior"}
FAULTS = {
    "probe_timeout",
    "probe_compile",
    "probe_readback",
    "probe_chronology",
    "probe_error",
    "probe_cap",
}


def pins():
    return json.loads((HERE / "PINS.json").read_text())


def need(ok, label):
    if not ok:
        raise ValueError(label)


def hash_ok(v):
    return type(v) is str and bool(re.fullmatch("[a-f0-9]{64}", v))


def bounded(v, maxv):
    return v == "out_of_range" or type(v) is int and 0 <= v <= maxv


def check_primary(r, *, complete):
    keys = {"name", "validator", "diagnostic", "raw_sha256", "native", "faults"} | (
        {"probe"} if complete else set()
    )
    need(
        set(r) == keys and r["name"] == CELL,
        "diagnostic_result_keys",
    )
    c = roster()[INDEX]
    need(c["name"] == CELL, "diagnostic_roster")
    exp = expected_native(c)
    if not complete:
        exp.pop("destroyed")
        exp.pop("device_destroy")
    need(
        r["native"] == exp and r["faults"] == {} and hash_ok(r["raw_sha256"]),
        "primary_native_exact",
    )
    d = r["diagnostic"]
    need(
        set(d)
        == {
            "first",
            "sticky",
            "ctl0",
            "count0",
            "stop0",
            "total",
            "tile",
            "lossClass",
            "lossValue",
            "processed",
            "nonzero",
            "visits",
            "stops",
            "flagCounts",
            "finiteActions",
            "nonfiniteActions",
            "physicalOutside",
            "margins",
            "marginRanges",
            "progressRows",
            "progressConsumed",
            "progressBatches",
            "mode",
            "networkMatches",
        },
        "diagnostic_keys",
    )
    first = d["first"]
    need(
        r["validator"] in ("accepted", "invalid_readback")
        and (first is None) == (r["validator"] == "accepted"),
        "validator_consistency",
    )
    if first is not None:
        need(
            set(first) == {"label", "origin", "step"}
            and first["label"] in CATEGORIES
            and (
                first["origin"] is None
                or type(first["origin"]) is int
                and 0 <= first["origin"] < 64
            )
            and (first["step"] is None or type(first["step"]) is int and 0 <= first["step"] < 16),
            "first_conjunct",
        )
    need(
        (d["sticky"] == "other" or type(d["sticky"]) is int and d["sticky"] in (0, 1, 128, 256))
        and d["lossClass"] in ("nonfinite", "out_of_range", "finite_in_range"),
        "progress_class",
    )
    need(
        type(d["networkMatches"]) is bool
        and (
            (type(d["lossValue"]) in (int, float) and 0 <= d["lossValue"] <= 16)
            if d["lossClass"] == "finite_in_range"
            else d["lossValue"] is None
        ),
        "loss_network_class",
    )
    need(
        type(d["flagCounts"]) is list
        and len(d["flagCounts"]) == 5
        and all(type(v) is int and 0 <= v <= 1024 for v in d["flagCounts"])
        and sum(d["flagCounts"]) <= 1024,
        "bounded_flags",
    )
    for k, m in {
        "ctl0": 1040,
        "count0": 16,
        "stop0": 4,
        "total": 1024,
        "tile": 16,
        "processed": 1024,
        "visits": 16,
        "progressRows": 64,
        "progressConsumed": 64,
        "progressBatches": 24,
        "mode": 4,
    }.items():
        need(bounded(d[k], m), "bounded_progress")
    for k in ("nonzero", "finiteActions", "nonfiniteActions", "physicalOutside"):
        need(type(d[k]) is int and 0 <= d[k] <= 1024, "bounded_counts")
    need(
        type(d["stops"]) is list
        and len(d["stops"]) == 5
        and all(type(v) is int and 0 <= v <= 1 for v in d["stops"])
        and sum(d["stops"]) <= 1,
        "bounded_stops",
    )
    m = d["margins"]
    need(
        set(m) == {"finite", "negative", "nonfinite"}
        and all(type(v) is int and 0 <= v <= 3072 for v in m.values())
        and sum(m.values()) <= 3072,
        "bounded_margins",
    )
    need(type(d["marginRanges"]) is list and len(d["marginRanges"]) == 3, "margin_range_shape")
    for x in d["marginRanges"]:
        need(
            set(x) == {"min", "max"}
            and all(v is None or type(v) in (int, float) and 0 <= v <= 1e30 for v in x.values())
            and (x["max"] is None or x["min"] is None or x["min"] <= x["max"]),
            "margin_range",
        )
    return True


def check_partial(r):
    return check_primary(r, complete=False)


def check_result(r):
    need(check_primary(r, complete=True), "diagnostic_result_keys")
    p = r["probe"]
    need(
        type(p["errors"]) is int
        and 0 <= p["errors"] <= 16
        and p["cleanupAllocations"] in (0, 1, 2),
        "probe_cleanup",
    )
    if "failed" in p:
        need(
            set(p) == {"failed", "errors", "cleanupAllocations"} and p["failed"] in FAULTS,
            "probe_fault",
        )
    else:
        need(
            set(p)
            == {
                "rawMatches",
                "y",
                "u",
                "sha256",
                "shaderSha256",
                "dispatches",
                "maps",
                "copies",
                "submits",
                "bytes",
                "cleanupAllocations",
                "errors",
            }
            and type(p["rawMatches"]) is bool,
            "probe_keys",
        )
        need(
            all(
                type(p[k]) is list and len(p[k]) == 2 and all(x in TANH for x in p[k])
                for k in ("y", "u")
            )
            and hash_ok(p["sha256"])
            and p["shaderSha256"] == pins()["probe_shader"],
            "probe_value",
        )
        need(
            all(p[k] == 1 for k in ("dispatches", "maps", "copies", "submits"))
            and p["bytes"] == 24
            and p["cleanupAllocations"] == 2
            and p["errors"] == 0,
            "probe_native_exact",
        )
    return True


def check(r, source):
    need(
        set(r)
        == {
            "schema",
            "success",
            "stage",
            "source",
            "browser",
            "fixture",
            "bundles",
            "derived_worker",
            "classifier",
            "record",
            "scope",
        }
        and r["schema"] == "rvc-component-diagnostic/1"
        and r["success"] is True
        and r["stage"] == "diagnostic_complete"
        and r["scope"] == "single_cell_diagnostic_not_acceptance",
        "diagnostic_receipt",
    )
    p = pins()
    need(
        r["source"] == source
        and r["browser"] == "151.0.7922.34"
        and r["fixture"] == parent_pins()["fixture"]
        and r["bundles"] == parent_pins()["bundles"]
        and r["derived_worker"] == p["derived_worker"]
        and r["classifier"] == p["classifier"],
        "diagnostic_identity",
    )
    return check_result(r["record"])


if __name__ == "__main__":
    p = Path(os.environ["RVC_DIAG_RECEIPT"])
    need(p.is_file() and p.stat().st_size <= 64 * 1024, "receipt_bound")
    check(json.loads(p.read_text()), verify())
