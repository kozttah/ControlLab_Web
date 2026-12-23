"""MAX06A prospective paired cold diagnostic; no RAM or release qualification."""

from pathlib import Path
from statistics import median, quantiles
import json
import math
import os
import re

from tests.performance import rust_max_gpi_lqr_cold as cold
from tests.performance.rust_max_gpi_lqr_metadata import native, verify_sources
from tests.performance.rust_max_gpi_incremental import attest

PROFILES = {
    "point-zero-gn-1": "48beb1fd41c8cfb155918cf8fa6b0abc28bfaa40acc72eb9865b696f809e1eb4",
    "point-quadratic-gn-1": "53e8801b95065d35fe065a47f52e6a5147f619f7f812a7167481174549bb0322",
}
ORDER = (("A", "B"), ("B", "A"), ("A", "B"), ("B", "A"), ("A", "B"))
POSTIMAGES = {
    "control_lab/optimization/optimal_control/ellipsoid_gpi.py": "20d19bfb261e4a6e5a568a7b7b38a7142550b9dd5367ba08e5e267ca7b306744",
    "control_lab/optimization/optimal_control/meshless_gpi.py": "990e0d0e26df7ceb8e07fda5433062b0f225263ebd21c56a50dad09d1d54e729",
    "control_lab/optimization/optimal_control/terminal_runtime.py": "2bb2b0290bd7948e0c437fd59eb0893dff446e51f54342b61d7d8a535baaee9d",
    "tests/unit/f6/test_rust_cov_gpi.py": "841e65b0027d4b2c6a09c98952d8788db63bf06b27e8111c0dc54c0d05bcc9b9",
}
ISOLATION = {
    "boundary": "cgroup_v2",
    "browser_witness": True,
    "verified_empty": True,
    "forced_cleanup": False,
    "observed_scans_with_ownership_errors": 0,
}
COUNTERS = (
    "rust_rk4_rows",
    "rust_domain_rk4_rows",
    "rust_rk4_batches",
    "rust_terminal_rows",
    "rust_terminal_batches",
    "rust_actor_mlp_forward_rows",
    "rust_actor_mlp_vjp_rows",
    "gn_batched_rk4_rows",
    "gn_batched_rk4_batches",
    "gn_stencil_requests",
    "gn_trial_requests",
    "gn_accepted_rows",
    "python_critic_completed_fits",
    "python_validation_completed_passes",
    "python_rk4_classification_rows",
    "gn_scalar_recheck_rows",
    "gn_terminal_metadata_rows",
    "gn_terminal_metadata_hit",
    "gn_terminal_metadata_miss",
    "gn_terminal_metadata_capacity_fallbacks",
)
TIMES = (
    "preparation_s",
    "browser_launch_s",
    "context_mount_worker_init_s",
    "boot_s",
    "train_seconds",
    "separate_replay_seconds",
    "cold_pipeline_s",
    "through_teardown_s",
    "supervisor_wall_s",
)


def measures(arm):
    row = {k: arm[k] for k in TIMES if k in arm}
    row["boot_s"] = arm["browser_launch_s"] + arm["context_mount_worker_init_s"]
    row["train_seconds"] = arm["stages"]["train"]["seconds"]
    row["separate_replay_seconds"] = arm["stages"]["diagnose"]["seconds"]
    assert set(row) == set(TIMES)
    assert all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in row.values())
    return row


def metrics(pairs):
    answer = {}
    for k in TIMES:
        ratios = [p["arms"]["A"]["times"][k] / p["arms"]["B"]["times"][k] for p in pairs]
        differences = [p["arms"]["B"]["times"][k] - p["arms"]["A"]["times"][k] for p in pairs]
        q1, _, q3 = quantiles(ratios, n=4, method="inclusive")
        lo, _, hi = quantiles(differences, n=4, method="inclusive")
        assert all(math.isfinite(v) and v > 0 for v in ratios)
        answer[k] = {
            "ratios_A_over_B": ratios,
            "median_ratio": median(ratios),
            "iqr_ratio": q3 - q1,
            "min_ratio": min(ratios),
            "differences_B_minus_A_s": differences,
            "median_difference_s": median(differences),
            "iqr_difference_s": hi - lo,
        }
    return answer


def main():
    workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    raw = Path(os.environ["RUNNER_TEMP"]).resolve() / "max06a-paired-cold-raw"
    summary = workspace / "reports/max06a-paired-cold/summary.json"
    assert os.getuid() > 0 and os.environ["CONTROLLAB_MAX06A_CGROUP"] == "1"
    builds = {
        s: {
            "root": workspace / f"max06a-boundary-{s}",
            "source": os.environ[s + "_SOURCE"],
            "manifest": os.environ[s + "_MANIFEST"],
        }
        for s in ("A", "B")
    }
    assert builds["A"]["source"] == "9095d3e4110110f97b302d8e79c1005ffb4108a1"
    assert builds["B"]["source"] == "2ed0022a366c17e9b69237d659946f0c1a20e2fe"
    assert (
        builds["A"]["manifest"]
        == "712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361"
    )
    assert (
        builds["B"]["manifest"]
        == "af9164cf2225bf4354c0dda6e4e90cb14c6bfbb03e86ce46b144eabdc930d65a"
    )
    assert Path(cold.__file__).resolve().is_relative_to(builds["A"]["root"])
    verify_sources(
        builds["A"]["root"],
        builds["B"]["root"],
        builds["A"]["source"],
        builds["B"]["source"],
        expected_postimages=POSTIMAGES,
    )
    identities = {s: attest(v["root"], v["source"], v["manifest"])[1] for s, v in builds.items()}
    for side, tree in (
        ("A", "e918f7618fb084b14bc7f5507c34caef9cba42ff"),
        ("B", "1fa1d59ef0aeece7615b9459c6d3fca1a034361f"),
    ):
        assert identities[side]["tree"] == tree and len(identities[side]["assets"]) == 48
    assert identities["A"]["assets"].keys() == identities["B"]["assets"].keys()
    for name in ("wasm/optimal_control_rust.wasm", "app/main.js"):
        assert identities["A"]["assets"][name] == identities["B"]["assets"][name]
    assert tuple(cold.ORDER) == ORDER
    assert {k: cold.digest_json(v) for k, v in cold.point_profiles()} == PROFILES
    raw.mkdir(exist_ok=False)
    summary.parent.mkdir(parents=True, exist_ok=True)
    origins, environment = set(), []
    results = []
    ordinal = 0

    def arm(profile, side, engine, label):
        nonlocal ordinal
        ordinal += 1
        print(f"cold_arm={ordinal} profile={profile} side={side} engine={engine}", flush=True)
        result = cold.collect(builds[side], profile, engine, raw / profile / label, 300)
        cold.checked_arm(result, identities[side], origins, environment, PROFILES[profile])
        assert result["isolation"] == ISOLATION
        assert type(result["isolation"]["observed_scans_with_ownership_errors"]) is int
        assert result["browser"] == "151.0.7922.34" and result["viewport"] == {
            "width": 1100,
            "height": 800,
        }
        digest = cold.science_digest(result["stages"])
        assert re.fullmatch("[0-9a-f]{64}", digest)
        record = {
            "ordinal": ordinal,
            "side": side,
            "engine": engine,
            "isolation": dict(ISOLATION),
            "science_json_roundtrip_sha256": digest,
            "times": measures(result),
        }
        if engine == "python":
            cold.oracle(result["stages"])
            record["native_execution"] = False
        else:
            counts = native(result["stages"], side)
            selected = {k: counts.get(k, 0) for k in COUNTERS}
            assert all(type(v) is int and 0 <= v < 2**53 for v in selected.values())
            record["native_execution"] = True
            record["gpi_counts"] = selected
        return result, record

    for profile in PROFILES:
        (raw / profile).mkdir()
        pa, sa = arm(profile, "A", "python", "python-A")
        _, sb = arm(profile, "B", "python", "python-B")
        assert sa["science_json_roundtrip_sha256"] == sb["science_json_roundtrip_sha256"]
        pairs = []
        for i, order in enumerate(ORDER, 1):
            full, sanitized = {}, {}
            for side in order:
                full[side], sanitized[side] = arm(profile, side, "rust_wasm", f"pair-{i}-{side}")
            comparison = cold.compare_cold(full["A"], full["B"], pa["stages"])
            assert (
                comparison["science_json_roundtrip_sha256"]
                == sanitized["A"]["science_json_roundtrip_sha256"]
                == sanitized["B"]["science_json_roundtrip_sha256"]
            )
            assert comparison["browser_bitwise_witness"] == "not_measured"
            assert (
                comparison["terminal_rows_saved"] > 0 and comparison["terminal_batches_saved"] > 0
            )
            pairs.append(
                {
                    "pair": i,
                    "order": list(order),
                    "arms": sanitized,
                    "parity": "pass",
                    "terminal_rows_saved": comparison["terminal_rows_saved"],
                    "terminal_batches_saved": comparison["terminal_batches_saved"],
                }
            )
        results.append(
            {
                "profile": profile,
                "payload_sha256": PROFILES[profile],
                "python": {"A": sa, "B": sb},
                "pairs": pairs,
                "metrics": metrics(pairs),
            }
        )
    assert ordinal == len(origins) == 24 and len(environment) == 1
    out = {
        "scope": "paired_cold_diagnostic_not_qualification",
        "workflow_source": os.environ["GITHUB_SHA"],
        "builds": {
            s: {k: identities[s][k] for k in ("source", "tree", "manifest_sha256")}
            for s in ("A", "B")
        },
        "build_witness_run": 51138498381,
        "build_witness_artifact": 17582315963,
        "build_witness_zip_sha256": "3f59077eef55e902363412140a108c1f7af5da6cd761925f71a427b2a1213e84",
        "build_witness_json_sha256": "71a7c4018279bfa7c0dfc0dad01b0329b31d20e6596fc30af5dd36771b3d6669",
        "boundary_probe_run": 51141391580,
        "browser_version": "151.0.7922.34",
        "viewport": {"width": 1100, "height": 800},
        "cache_policy": "fresh_browser_and_cgroup_per_arm_os_cache_uncontrolled",
        "arms": ordinal,
        "pair_count": 10,
        "warmup_count": 0,
        "profiles": results,
        "browser_bitwise_witness": "not_measured",
        "memory": "not_measured",
        "acceptance_evidence": False,
        "authorizes_auto": False,
    }
    with summary.open("x") as f:
        json.dump(out, f, sort_keys=True, allow_nan=False)


if __name__ == "__main__":
    main()
