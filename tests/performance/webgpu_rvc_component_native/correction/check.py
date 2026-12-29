"""Independent D2 receipt verification: one corrected native cell, not RVC05."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import sys
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from fixtures import sha, frozen_summary  # noqa: E402
from numeric import compare, stock, need, RAW, P, BLOCK  # noqa: E402
from check_receipt import (  # noqa: E402
    BROWSER,
    expected_native,
    expected_faults,
    roster,
    pins as a1_pins,
)
from source_gate_d2 import verify  # noqa: E402

INDEX = 9
NAME = "guard_h_+1"
SCOPE = "single_cell_correction_not_rvc05_acceptance"


def pins():
    return json.loads((HERE / "PINS.json").read_text())


def fixture():
    c = roster()[INDEX]
    need(c["name"] == NAME and c["kind"] == "guard" and len(c["x"]) == 1, "fixed_cell")
    need(frozen_summary(c)["visits"] == 16, "fixed_cell")
    return c


def verify_native(c, o):
    original = expected_native(c)
    original["shader_hashes"] = pins()["shaders"][NAME]
    need(o["native"] == original, "native_exact")
    need(o["faults"] == expected_faults(NAME) == {}, "native_faults")
    need(original["modelled"] <= 96 * 1024**2, "native_cap")


def compare_native(c, o):
    # Original A1 comparator is untouched. It checks full raw native packet
    # against independent trajectories and local same-snapshot oracles.
    verify_native(c, o)
    summary = compare(c, o)
    raw = base64.b64decode(o["raw"], validate=True)
    need(len(raw) == RAW and sha(raw) == o["raw_sha256"], "readback_hash")
    w = np.frombuffer(raw, dtype="<u4")
    vis = w[:21504].reshape(64, 16, 21)[0]
    vf = vis.view("<f4")
    ctl = w[21504 : 21504 + 68]
    pr = w[21504 + 68 : 21504 + 68 + 56]
    # Stricter diagnostic of the exact endpoint: all 16 actual native
    # commands and the term re-evaluation's y/raw match the fixed witness.
    # Distinct from relaxed numerical tolerances for general interior data.
    start = 21504 + 68 + 56 + 4 * P + 3 * P
    audit = w[start : start + BLOCK]
    term = audit[64 * 168 : 64 * 168 + 16 * 189].reshape(16, 189).view("<f4")
    need(
        int(ctl[0]) == 1040
        and int(ctl[64]) == int(ctl[67]) == 16
        and int(pr[4]) == 0
        and np.all(vf[:, 12:14] == np.asarray([-1.0, 0.0], dtype="<f4"))
        and np.all(term[:, 22:24] == np.asarray([-1.0, 0.0], dtype="<f4"))
        and np.all(term[:, 24:26] == np.asarray([-100.0, 0.0], dtype="<f4")),
        "endpoint_exact",
    )
    return dict(
        name=NAME,
        summary=summary,
        native=o["native"],
        faults=o["faults"],
        readback_sha256=o["raw_sha256"],
        stock=stock(c),
        saturation=dict(commands=16, reevaluations=16, ctl0=1040, sticky=0),
    )


def check(r, source):
    need(
        type(r) is dict
        and set(r)
        == {
            "schema",
            "source",
            "success",
            "stage",
            "scope",
            "hardware",
            "training",
            "qualified",
            "browser",
            "fixture",
            "bundles",
            "record",
        },
        "receipt_keys",
    )
    need(
        r["schema"] == "rvc-component-d2/1"
        and r["success"] is True
        and r["stage"] == "correction_complete"
        and r["scope"] == SCOPE
        and r["hardware"] is r["training"] is r["qualified"] is False,
        "receipt_scope",
    )
    need(
        r["source"] == source
        and r["browser"] == BROWSER
        and r["fixture"] == a1_pins()["fixture"]
        and r["bundles"] == pins()["bundles"],
        "receipt_identity",
    )
    c = fixture()
    row = r["record"]
    need(
        type(row) is dict
        and set(row)
        == {"name", "summary", "native", "faults", "readback_sha256", "stock", "saturation"}
        and row["name"] == NAME
        and type(row["readback_sha256"]) is str
        and bool(re.fullmatch("[a-f0-9]{64}", row["readback_sha256"])),
        "receipt_record",
    )
    verify_native(c, row)
    st = stock(c)
    need(
        set(row["stock"]) == set(st)
        and row["stock"]["fd_components"] == st["fd_components"]
        and row["stock"]["nonhinge"] is st["nonhinge"]
        and row["stock"]["rb_terms"] is st["rb_terms"]
        and 0 <= row["stock"]["fd_max_error"] <= 1e-8,
        "receipt_stock",
    )
    s = row["summary"]
    need(
        set(s) == {"name", "visits", "errors", "reason", "guard", "ds_error", "gradient_error"}
        and s["name"] == NAME
        and type(s["visits"]) is int
        and s["visits"] == 16
        and s["reason"] is None
        and type(s["guard"]) is int
        and s["guard"] == 16
        and 0 <= s["ds_error"] <= 1e-9
        and 0 <= s["gradient_error"] <= 2e-4,
        "receipt_numeric_bounds",
    )
    need(
        set(s["errors"]) == {"raw64", "represented64", "ordered32"}
        and all(type(x) in (int, float) and 0 <= x <= 2e-4 for x in s["errors"].values()),
        "receipt_trajectory",
    )
    need(
        row["saturation"] == {"commands": 16, "reevaluations": 16, "ctl0": 1040, "sticky": 0}
        and all(type(x) is int for x in row["saturation"].values()),
        "endpoint_exact",
    )
    return True


if __name__ == "__main__":
    p = Path(os.environ["RVC_D2_RECEIPT"])
    need(p.is_file() and p.stat().st_size <= 65536, "receipt_bound")
    check(json.loads(p.read_text()), verify())
