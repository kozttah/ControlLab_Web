"""Check complementary one-profile receipt, never the historical full gate."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path


def need(condition):
    if not condition:
        raise ValueError("a7_receipt")


def validate(receipt, v, historical_check_lane):
    need(
        set(receipt)
        == {
            "schema",
            "stage",
            "success",
            "complementary",
            "hardware",
            "qualified",
            "full_r80",
            "profile",
            "results",
            "faults",
            "envelope",
            "source",
            "paths",
            "component",
            "historical_short",
            "finite_component",
        }
    )
    need(
        receipt["schema"] == "rvc07-a7-complement/1"
        and receipt["stage"] == "complete"
        and receipt["success"] is receipt["complementary"] is True
        and receipt["hardware"] is receipt["qualified"] is receipt["full_r80"] is False
        and receipt["profile"] == "0-C-audit"
        and receipt["faults"] == []
        and receipt["source"] == v["source"]
        and receipt["paths"] == v["paths"] == 397
        and receipt["component"] == v["a2_component"]
        and receipt["historical_short"] == v["historical_short"]
        and receipt["finite_component"] == v["finite_component"]
    )
    lanes = receipt["results"]
    need(type(lanes) is list and len(lanes) == 1)
    lane = lanes[0]
    need((lane["seed"], lane["profile"], lane["mode"]) == (0, "C", "audit"))
    historical_check_lane(lane)
    need(sum(e["updates"] + e["skipped"] for e in lane["epochs"]) == 48)
    env = receipt["envelope"]
    names = {"A_B", "A_T", "A_O"}
    pairs = {"A_B", "A_T"}
    need(
        set(env)
        == {
            "batches_verified",
            "counts",
            "certified",
            "max_width",
            "max_observed_margin",
            "first",
            "failure",
        }
        and env["batches_verified"] == 48
        and env["failure"] is None
        and set(env["counts"]) == set(env["max_observed_margin"]) == names
        and set(env["certified"]) == set(env["max_width"]) == pairs
    )
    cap = 28 * sum(e["visits"] for e in lane["epochs"])
    need(all(type(n) is int and 0 <= n <= cap for n in env["counts"].values()))
    need(set(env["first"]) == {n for n, count in env["counts"].items() if count})
    for name, first in env["first"].items():
        need(set(first) == {"epoch", "batch", "origin", "step", "layer", "unit"})
        need(all(type(q) is int for q in first.values()))
        need(
            first["epoch"] in (1, 2)
            and 0 <= first["batch"] < 24
            and 0 <= first["origin"] < 64
            and 0 <= first["step"] < 16
            and first["layer"] in (0, 1)
            and 0 <= first["unit"] < 14
        )
        need(name in names)
    for group in ("max_width", "max_observed_margin"):
        need(
            all(
                type(z) in (int, float) and math.isfinite(z) and z >= 0 for z in env[group].values()
            )
        )
    for name in pairs:
        need(
            type(env["certified"][name]) is int
            and env["certified"][name] == env["counts"][name]
            and 0 <= env["max_width"][name] <= 1e-4
            and 0 <= env["max_observed_margin"][name] <= 1e-4
        )
        if env["counts"][name] == 0:
            need(env["max_width"][name] == env["max_observed_margin"][name] == 0)
    return "PASS-COMPLEMENTAR"


def main():
    import gate

    bg = gate.load(Path.cwd().resolve())
    p = Path(os.environ["RVC_SHORT_RECEIPT"])
    need(p.is_file() and p.stat().st_size <= 1024 * 1024)
    print(validate(json.loads(p.read_text()), bg.verify(), bg.check_lane))


if __name__ == "__main__":
    main()
