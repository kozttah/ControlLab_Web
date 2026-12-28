"""Independent receipt schema, exact native observation and fixed roster."""

from __future__ import annotations
import json
import os
from pathlib import Path
import re
import numpy as np
from fixtures import build, canonical, sha, frozen_summary, wire
from numeric import need, RAW, stock
from source_gate import verify

HERE = Path(__file__).resolve().parent
BROWSER = "151.0.7922.34"
ROLES = [
    "origins",
    "permutation",
    "network",
    "physics",
    "progress",
    "rollout",
    "rolloutControl",
    "rowGB",
    "rowStats",
    "cAccumulator",
    "reduced",
    "scoreInput",
    "scoreOut",
    "guardMeta",
    "model",
    "audit",
]
COPY = [
    "rollout",
    "rolloutControl",
    "progress",
    "reduced",
    "network",
    "audit",
    "scoreOut",
    "guardMeta",
]
BIND_ROLES = [
    ["origins", "permutation", "network", "physics", "progress", "rollout", "rolloutControl"],
    ["progress", "rolloutControl"],
    ["progress", "rolloutControl", "cAccumulator"],
    ["progress", "rolloutControl", "rollout", "network", "rowGB", "scoreInput", "model", "audit"],
    ["scoreInput", "model", "scoreOut", "progress", "physics", "guardMeta", "rolloutControl"],
    [
        "progress",
        "rolloutControl",
        "network",
        "rowGB",
        "rowStats",
        "scoreOut",
        "guardMeta",
        "audit",
    ],
    ["progress", "rolloutControl", "rowGB", "cAccumulator"],
    ["progress", "rolloutControl", "rowStats"],
    ["progress", "rolloutControl", "cAccumulator", "reduced"],
]
ENTRIES = [
    "actor_c_rollout",
    "actor_c_scan",
    "actor_c_init",
    "actor_c_forward",
    "actor_c_score",
    "actor_c_vjp",
    "actor_c_accumulate",
    "actor_c_stats",
    "actor_c_finish",
]


def pins():
    return json.loads((HERE / "PINS.json").read_text())


def model_bytes(c):
    m = c["model32"]
    return np.concatenate(
        (
            np.asarray(
                [float(n["c"]) if n["opcode"] == 0 else 0.0 for n in m["ir"]["nodes"]], "<f4"
            ),
            *(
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
            ),
            np.asarray([0.0, 0.0, m["dt"]], "<f4"),
            *(a.reshape(-1) for a in m["params"]),
        )
    ).tobytes()


def expected_native(c):
    n = len(c["x"])
    k = len(c["model32"]["ir"]["nodes"])
    sz = [
        36 * n,
        4 * n,
        4056,
        8 * (k + 46),
        224,
        86016,
        272,
        86528,
        3072,
        1352,
        5408,
        2052,
        6144,
        25600,
        4 * (k + 366),
        1661728,
    ]
    size = dict(zip(ROLES, sz, strict=True))
    footprint = sum(sz) + RAW

    def id(r):
        return ROLES.index(r) + 1

    bind = [[[j, id(r), 0, -1] for j, r in enumerate(rs)] for rs in BIND_ROLES]
    bind[1] = [[4, id("progress"), 0, -1], [6, id("rolloutControl"), 0, -1]]
    usage = [136, 136, 140, 136, 140, 132, 132, 128, 128, 128, 132, 128, 132, 132, 136, 132]
    pr = np.zeros(56, "<u4")
    pr[0] = n
    if c["name"] == "zero_moments":
        pr[2] = pr[3] = 3
    pr[38] = 4 if c["name"].endswith("RBC") else 3
    pr.view("<f4")[10] = 1e30
    writes = [
        ("origins", np.column_stack((c["x"].astype("<f4"), c["targets"], c["scores"])).tobytes()),
        ("permutation", c["order"].tobytes()),
        ("network", c["net"].tobytes()),
        ("physics", c["physics"].tobytes()),
        ("progress", pr.tobytes()),
        ("model", model_bytes(c)),
    ]
    ds = [
        ["dispatch", 1, ENTRIES[j], j + 1, 6 if j in (2, 6) else 1, 1, 1]
        for j in (0, 1, 2, *([3, 4, 5, 6, 7] * 16), 8)
    ]
    at = 0
    copy = []
    for r in COPY:
        copy.append(["copy", 1, id(r), 0, 17, at, size[r]])
        at += size[r]
    need(at == RAW, "native_map_size")
    calls = [
        *[["write", id(r), 0, len(v), 0] for r, v in writes],
        *ds,
        *copy,
        ["submit", 1],
        ["map", 17, 1, 0, RAW],
        ["range", 17, 0, RAW],
        ["unmap", 17],
    ]
    return dict(
        roles=ROLES,
        sizes=sz,
        usage=usage,
        footprint=footprint,
        modelled=6 * footprint + 2097152,
        bindings=bind,
        pipelines=ENTRIES,
        shader_hashes=pins()["shaders"][c["name"]],
        dispatches=84,
        writes=6,
        write_bytes=sum(len(v) for _, v in writes),
        copies=8,
        maps=1,
        submits=1,
        encoders=2 if c["name"] in ("empty_C", "empty_RBC", "mixed") else 1,
        allocations=17,
        map_bytes=RAW,
        trace_sha256=sha(json.dumps(calls, separators=(",", ":")).encode()),
        write_sha256=[sha(v) for _, v in writes],
        errors=0,
        destroyed=17,
        device_destroy=1,
    )


def expected_faults(name):
    if name == "empty_C":
        return dict(
            cap_rollout="resource_limit",
            cap_term="resource_limit",
            alias_rollout="resource_limit",
            alias_term="resource_limit",
            cancel_open="cancelled",
            bad_padding="invalid_readback",
            bad_size="invalid_readback",
            cancel_encode="cancelled",
        )
    if name == "empty_RBC":
        return dict(loss_encode="device_lost")
    if name == "mixed":
        return dict(closed_encode="closed", bad_nan="invalid_readback")
    return {}


def verify_native(c, r):
    e = expected_native(c)
    need(r["native"] == e, "native_exact")
    need(r["faults"] == expected_faults(c["name"]), "native_faults")
    need(e["modelled"] <= 96 * 1024**2, "native_cap")


def roster():
    c = build()
    p = pins()
    need(sha(canonical(wire(c))) == p["fixture"], "fixture_pin")
    need([frozen_summary(a) for a in c] == p["roster"], "roster_pin")
    return c


def check(r, source):
    need(
        type(r) is dict
        and set(r)
        == {
            "schema",
            "source",
            "success",
            "stage",
            "hardware",
            "training",
            "qualified",
            "browser",
            "fixture",
            "bundles",
            "records",
        },
        "receipt_keys",
    )
    need(
        r["schema"] == "rvc-component-native/1"
        and r["success"] is True
        and r["stage"] == "complete"
        and r["hardware"] is r["training"] is r["qualified"] is False,
        "receipt_scope",
    )
    need(
        r["source"] == source
        and r["browser"] == BROWSER
        and r["fixture"] == pins()["fixture"]
        and r["bundles"] == pins()["bundles"],
        "receipt_identity",
    )
    cells = roster()
    need(type(r["records"]) is list and len(r["records"]) == len(cells), "receipt_roster")
    flip = None
    flip_writes = None
    for c, row in zip(cells, r["records"], strict=True):
        need(
            set(row) == {"name", "summary", "native", "faults", "readback_sha256", "stock"}
            and row["name"] == c["name"],
            "receipt_record",
        )
        need(bool(re.fullmatch("[a-f0-9]{64}", row["readback_sha256"])), "receipt_readback")
        verify_native(c, row)
        st = stock(c)
        need(
            row["stock"]["fd_components"] == st["fd_components"]
            and row["stock"]["nonhinge"] is st["nonhinge"]
            and row["stock"]["rb_terms"] is st["rb_terms"]
            and 0 <= row["stock"]["fd_max_error"] <= 1e-8,
            "receipt_stock",
        )
        s = row["summary"]
        need(
            set(s) == {"name", "visits", "errors", "reason", "guard", "ds_error", "gradient_error"}
            and s["name"] == c["name"],
            "receipt_summary",
        )
        exp = frozen_summary(c)
        need(s["visits"] == exp["visits"], "receipt_visit_count")
        why = (
            "empty"
            if c["kind"] == "empty"
            else "numerically_uncertain"
            if c["kind"] == "uncertain"
            else None
        )
        need(
            s["reason"] == why
            and type(s["guard"]) is int
            and 0 <= s["guard"] <= s["visits"]
            and 0 <= s["ds_error"] <= 1e-9
            and 0 <= s["gradient_error"] <= 2e-4,
            "receipt_numeric_bounds",
        )
        need(
            set(s["errors"]) == {"raw64", "represented64", "ordered32"}
            and all(type(x) in (int, float) and 0 <= x <= 2e-4 for x in s["errors"].values()),
            "receipt_trajectory",
        )
        if c["kind"] == "guard":
            need(s["guard"] > 0, "receipt_guard")
        if c["name"] == "asymmetric_RBC":
            flip = row["readback_sha256"]
            flip_writes = row["native"]["write_sha256"]
        if c["name"] == "asymmetric_flip_RBC":
            need(flip == row["readback_sha256"], "receipt_nonhinge_native")
            current = row["native"]["write_sha256"]
            need(
                current[0] != flip_writes[0] and current[1:] == flip_writes[1:],
                "receipt_flip_origins_only",
            )
    return True


if __name__ == "__main__":
    p = Path(os.environ["RVC_COMPONENT_RECEIPT"])
    need(p.is_file() and p.stat().st_size <= 1048576, "receipt_bound")
    check(json.loads(p.read_text()), verify())
