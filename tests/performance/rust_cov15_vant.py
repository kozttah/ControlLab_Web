"""Check historical VANT workload replay on the COV15 execution contract.

The pinned F9 collector saves full measured RPC data. This recheck expects
the current forced-Rust standalone diagnosis to run RK4, unlike old PERF.
"""

import json
import sys
from statistics import median, quantiles

from tests.performance.test_rust_cov_profiles import compare

STAGES = ("prepare", "critic", "actor_with_automatic_diagnostic", "standalone_diagnostic")
TIMED_STAGES = STAGES[1:3]


def checked_pair(python, rust, gn):
    for stage in STAGES:
        a, b = [x["stages"][stage] for x in (python, rust)]
        assert a["status"] in {"success", "warning"} and a["status"] == b["status"]
        x, y = [dict(x["request"]["payload"]) for x in (a, b)]
        assert x.pop("engine", "python") == "python"
        assert y.pop("engine") == "rust_wasm"
        x.pop("weights", None)
        y.pop("weights", None)
        assert x == y
        cfg = x["problem"]
        assert cfg["training"]["points"] == 1536 and cfg["training"]["validation_points"] == 96
        assert cfg["training"]["updates"] == 40 and cfg["training"]["seed"] == 0
        assert cfg["use_gauss_newton"] is gn
        if stage in STAGES[2:]:
            assert cfg["actor_loss"]["horizon"] == 16
            assert [cfg["actor_loss"][p]["epochs"] for p in ("pretrain", "refinement")] == [80, 100]
        if stage == "prepare":
            continue
        a, b = a["result"], b["result"]
        p, r = (row["engine_provenance"] for row in (a, b))
        assert p["engine_effective"] == "python" and not p["executed_in_rust"]
        assert (
            r["execution_verified"] and r["executed_in_rust"] and r["engine_effective"] == "hybrid"
        )
        if stage == "critic":
            op = r["stages"]["critic_vi"]["operation_counts"]
            assert op["rust_greedy_calls"] == op["bridge_greedy_calls"] > 0
            assert bool(op.get("rust_gn_proposal_calls")) == gn
            compare(a["critic_snapshot"]["critic"], b["critic_snapshot"]["critic"], stage)
            keys = (
                "epoch",
                "train_evaluations",
                "validation_evaluations",
                "train_unsupported",
                "validation_unsupported",
                "stop_reason",
            )
            assert [[x.get(k) for k in keys] for x in a["vi_history"]] == [
                [x.get(k) for k in keys] for x in b["vi_history"]
            ]
        elif stage == "actor_with_automatic_diagnostic":
            op = r["stages"]["actor_refine"]["operation_counts"]
            assert op["rust_actor_mlp_vjp_rows"] > 0 and op["rust_actor_trajectory_rows"] > 0
            for name in ("actor", "critic"):
                compare(a["weights"][name], b["weights"][name], name)
        else:
            assert r["stages"]["diagnose"]["operation_counts"]["rust_sim_ok_rows"] > 0
        if stage != "critic":
            compare(a["diagnostic"]["runs"], b["diagnostic"]["runs"], stage)
            assert a["diagnostic"]["arrived"] == b["diagnostic"]["arrived"] == 4
            assert a["diagnostic"]["uninterrupted"] == b["diagnostic"]["uninterrupted"] == 4


def summarize(records):
    pairs = {}
    for row in records:
        key = (row["gn"], row["pair"])
        arms = pairs.setdefault(key, {})
        assert row["engine"] not in arms, (key, row["engine"])
        arms[row["engine"]] = row
    report = {}
    for gn in (False, True):
        data = []
        for (setting, i), arms in sorted(pairs.items()):
            if setting != gn:
                continue
            info = {"pair": i, "errors": []}
            try:
                checked_pair(arms["python"], arms["rust_wasm"], gn)
                for mode, row in arms.items():
                    info[mode] = sum(row["stages"][stage]["seconds"] for stage in TIMED_STAGES)
                info["ratio"] = info["python"] / info["rust_wasm"]
            except (AssertionError, KeyError, TypeError, ValueError) as exc:
                info["errors"].append(f"{type(exc).__name__}: {exc}")
            data.append(info)
        ratios = [row["ratio"] for row in data if not row["errors"]]
        report[str(gn)] = {
            "pairs": data,
            "valid": len(ratios),
            "median": median(ratios) if ratios and len(ratios) == len(data) else None,
            "iqr": None,
        }
        if len(ratios) >= 2 and len(ratios) == len(data):
            q1, _, q3 = quantiles(ratios, n=4, method="inclusive")
            report[str(gn)]["iqr"] = q3 - q1
    return report


if __name__ == "__main__":
    rows = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
    results = summarize(rows[1:])
    print(json.dumps({"build": rows[0], "observed": results}, indent=2))
    if not all(len(v["pairs"]) and v["valid"] == len(v["pairs"]) for v in results.values()):
        raise SystemExit(1)
