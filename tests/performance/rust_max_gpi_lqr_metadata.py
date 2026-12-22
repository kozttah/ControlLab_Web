"""Opt-in MAX06A paired warm Worker diagnostic, not full acceptance evidence."""

import argparse
from contextlib import ExitStack
import hashlib
import math
import os
from pathlib import Path
import platform
import subprocess

from playwright.sync_api import sync_playwright

from tests.performance.rust_max_gpi_baseline import digest_json, matrix
from tests.performance.rust_max_gpi_incremental import (
    attest,
    capture,
    equal_output,
    gpi_counts,
    mount,
    result_of,
    safe_dump,
    series,
    serve,
)
from tests.performance.test_rust_cov_profiles import TIMING_FIELDS, first_difference

ORDER = (("A", "B"), ("B", "A"), ("A", "B"), ("B", "A"), ("A", "B"))
SCIENCE = ("weights", "weights_hash", "diagnostic_hash", "history", "diagnostic", "target_lqr")
TERMINAL_VARIATIONS = {
    "rust_terminal_rows",
    "rust_terminal_batches",
    "terminal_reference_rechecks",
    "gn_terminal_metadata_rows",
    "gn_terminal_metadata_hit",
    "gn_terminal_metadata_miss",
    "gn_terminal_metadata_capacity_fallbacks",
}
POSTIMAGES = {
    "control_lab/optimization/optimal_control/ellipsoid_gpi.py": "3d635419d15adec86ffa227d044e4a9593c433fa4062b51298470c7a42bc8a23",
    "control_lab/optimization/optimal_control/meshless_gpi.py": "990e0d0e26df7ceb8e07fda5433062b0f225263ebd21c56a50dad09d1d54e729",
    "control_lab/optimization/optimal_control/terminal_runtime.py": "2bb2b0290bd7948e0c437fd59eb0893dff446e51f54342b61d7d8a535baaee9d",
    "tests/unit/f6/test_rust_cov_gpi.py": "8fbc64f6f164ac1af2fd4d1a92e7039ca6bf2b88e603c1b308ca1007f9558693",
}


def clean(obj):
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items() if k not in TIMING_FIELDS}
    if isinstance(obj, list):
        return [clean(v) for v in obj]
    return obj


def science_digest(arm):
    """Diagnostic exact identity of the public JSON round-trip projection.

    Preserves signed zero only if the transport delivered it. This is not
    the browser-before-serialization IEEE754 witness required for full acceptance,
    nor identity of hidden intermediate gradients or Wasm memory bytes.
    """
    assert arm.keys() == {"train", "diagnose"}
    projection = {}
    for stage in ("train", "diagnose"):
        result = result_of(arm, stage)
        fields = SCIENCE + (
            ("validation", "transition_failures", "seed") if stage == "train" else ()
        )
        assert result["weights"]["actor"] and result["weights"]["critic"]
        assert result["diagnostic"]["runs"] and result["target_lqr"]["rho"] > 0
        projection[stage] = {key: clean(result[key]) for key in fields}
    return digest_json(projection)


def native(arm, side):
    train = result_of(arm, "train")
    p = train["engine_provenance"]
    assert p["engine_requested"] == "rust_wasm" and p["engine_effective"] == "hybrid"
    assert p["execution_verified"] and p["executed_in_rust"]
    stage = p["stages"]["gpi"]
    assert stage["executed_in_rust"] and stage["fallback_reason"] is None
    c = gpi_counts(train)
    required = (
        "rust_rk4_rows",
        "rust_rk4_batches",
        "rust_domain_rk4_rows",
        "rust_terminal_rows",
        "rust_terminal_batches",
        "rust_actor_mlp_forward_rows",
        "rust_actor_mlp_forward_batches",
        "rust_actor_mlp_vjp_rows",
        "rust_actor_mlp_vjp_batches",
        "gn_batched_rk4_rows",
        "gn_batched_rk4_batches",
        "gn_stencil_requests",
        "gn_trial_requests",
        "gn_accepted_rows",
        "python_critic_completed_fits",
        "python_validation_completed_passes",
    )
    assert all(type(n) is int and n >= 0 for n in c.values()), c
    assert all(c.get(k, 0) > 0 for k in required), c
    assert c["rust_rk4_rows"] == c["rust_domain_rk4_rows"]
    assert 0 < c["gn_batched_rk4_rows"] <= c["rust_rk4_rows"]
    assert 0 < c["gn_batched_rk4_batches"] <= c["rust_rk4_batches"]
    assert c["gn_batched_rk4_batches"] <= c["gn_batched_rk4_rows"]
    assert c["gn_batched_rk4_rows"] <= c["gn_stencil_requests"] + c["gn_trial_requests"]
    assert 0 < c["gn_accepted_rows"] <= c["gn_trial_requests"]
    assert 0 <= c.get("gn_scalar_recheck_rows", 0) <= c.get("python_rk4_classification_rows", 0)
    for stem in ("rust_actor_mlp_forward", "rust_actor_mlp_vjp", "rust_rk4"):
        assert 0 < c[stem + "_batches"] <= c[stem + "_rows"]
    assert not c.get("python_gn_rk4_rows")
    for counters in (c, p["operation_counts"]):
        assert not any(n for k, n in counters.items() if k.startswith("rust_gn_")), counters
    assert not p["stages"]["diagnose"]["executed_in_rust"]
    replay = result_of(arm, "diagnose")["engine_provenance"]
    assert replay["engine_requested"] == "rust_wasm" and replay["executed_in_rust"]
    assert replay["stages"]["diagnose"]["operation_counts"]["rust_sim_ok_rows"] > 0
    for counters in (replay["operation_counts"], replay["stages"]["diagnose"]["operation_counts"]):
        assert not any(n for k, n in counters.items() if k.startswith("rust_gn_")), counters
    if side == "A":
        assert not any(c[k] for k in c if k.startswith("gn_terminal_metadata"))
    else:
        assert c.get("gn_terminal_metadata_hit", 0) > 0
        assert c.get("gn_terminal_metadata_rows", 0) > 0
        assert not c.get("gn_terminal_metadata_capacity_fallbacks")
    return c


def oracle(arm):
    assert arm.keys() == {"train", "diagnose"}
    for stage in arm:
        p = result_of(arm, stage)["engine_provenance"]
        assert p["engine_requested"] == "python" and p["engine_effective"] == "python"
        assert not p["executed_in_rust"]
        assert not any(v for k, v in p["operation_counts"].items() if k.startswith("rust_"))
    science_digest(arm)


def compare_pair(a, b, python):
    oracle(python)
    ca, cb = native(a, "A"), native(b, "B")
    for rust in (a, b):
        error = first_difference(python, rust, grid=False, adaptive=False)
        assert error is None, error
        equal_output(python, rust)
    da, db = science_digest(a), science_digest(b)
    assert da == db, "Nonidentical scientific projection"
    # Every nonterminal counter must match, including optional absent=zero
    # work counts; a new unknown nonterminal counter cannot be hidden.
    for key in (ca.keys() | cb.keys()) - TERMINAL_VARIATIONS:
        assert ca.get(key, 0) == cb.get(key, 0), key
    assert cb["rust_terminal_rows"] < ca["rust_terminal_rows"]
    assert cb["rust_terminal_batches"] < ca["rust_terminal_batches"]
    times = [arm["train"]["seconds"] for arm in (a, b)]
    assert all(math.isfinite(x) and x > 0 for x in times)
    return {
        "science_json_roundtrip_sha256": da,
        "python_science_json_roundtrip_sha256": science_digest(python),
        "browser_bitwise_witness": "not_measured",
        "ratio": times[0] / times[1],
        "train_seconds": {"A": times[0], "B": times[1]},
        "replay_seconds": {side: arm["diagnose"]["seconds"] for side, arm in (("A", a), ("B", b))},
        "terminal_rows_saved": ca["rust_terminal_rows"] - cb["rust_terminal_rows"],
        "terminal_batches_saved": ca["rust_terminal_batches"] - cb["rust_terminal_batches"],
    }


def analyze(rows):
    assert len(rows) == len(ORDER)
    assert [tuple(row["order"]) for row in rows] == list(ORDER)
    assert all(row["parity_error"] is None for row in rows)
    s = series([row["comparison"]["ratio"] for row in rows])
    s["warm_threshold_only"] = s["min"] > 1 and s["median"] - 1 > s["iqr"]
    # Even threshold + parity cannot qualify 06A without external cold,
    # memory, refusal/cancel witness and formal independent corpus audit.
    s["acceptance_evidence"] = False
    s["authorizes_auto"] = False
    return s


def point_profiles():
    rows = []
    for name, dto in matrix():
        if name not in ("point-zero-gn-1", "point-quadratic-gn-1"):
            continue
        # Serialization elides default GPI and actor selectors. State them explicitly.
        dto["training_method"] = "gpi"
        dto["test_battery"]["action_selection"] = "actor"
        rows.append((name, dto))
    assert len(rows) == 2
    return rows


def run_profile(pw, executable, origins, name, payload, metadata, output):
    row = {
        "profile": name,
        "payload": payload,
        "payload_sha256": digest_json(payload),
        **metadata,
        "cold": "not_measured",
        "resources": "not_measured",
        "warm_pairs": [],
        "acceptance_evidence": False,
        "authorizes_auto": False,
    }
    safe_dump(output, row)
    try:
        with pw.chromium.launch(executable_path=executable) as browser, ExitStack() as stack:
            h = {
                side: stack.enter_context(mount(browser, origin))
                for side, origin in origins.items()
            }
            row["browser"] = browser.version
            row["python"] = {}
            for side in ("A", "B"):
                row["python"][side] = capture(h[side], "python", payload)
                safe_dump(output, row)
                oracle(row["python"][side])
            assert science_digest(row["python"]["A"]) == science_digest(row["python"]["B"])
            row["warmup"] = {}
            for side in ("A", "B"):
                row["warmup"][side] = capture(h[side], "rust_wasm", payload)
                safe_dump(output, row)
            compare_pair(row["warmup"]["A"], row["warmup"]["B"], row["python"]["A"])
            for i, order in enumerate(ORDER, 1):
                pair = {"ordinal": i, "order": order, "arms": {}, "parity_error": "pending"}
                row["warm_pairs"].append(pair)
                for side in order:
                    pair["arms"][side] = capture(h[side], "rust_wasm", payload)
                    safe_dump(output, row)
                try:
                    pair["comparison"] = compare_pair(
                        pair["arms"]["A"], pair["arms"]["B"], row["python"]["A"]
                    )
                    pair["parity_error"] = None
                except (AssertionError, KeyError, TypeError, ValueError) as exc:
                    pair["parity_error"] = f"{type(exc).__name__}: {exc}"
                safe_dump(output, row)
            row["summary"] = analyze(row["warm_pairs"])
    except Exception as exc:
        row["failure"] = {"exception_type": type(exc).__name__, "diagnostic": str(exc)}
    safe_dump(output, row)
    return "failure" not in row


def verify_sources(a, b, source_a, source_b):
    # Candidate private commit must be an exact child of the frozen stock.
    # Run from B's git repo (must contain both commits).
    def git(*args):
        return subprocess.check_output(["git", "-C", str(b), *args], text=True).strip()

    assert git("rev-parse", "HEAD^") == source_a
    assert git("rev-parse", "HEAD") == source_b
    assert set(git("diff", "--name-only", source_a, source_b).splitlines()) == set(POSTIMAGES)
    for path, expected in POSTIMAGES.items():
        assert hashlib.sha256((b / path).read_bytes()).hexdigest() == expected, path
    for root in (a, b):
        assert not subprocess.check_output(
            ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
            text=True,
        ).strip(), "Dirty tracked source"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for side in ("baseline", "candidate"):
        p.add_argument(f"--{side}-root", required=True, type=Path)
        p.add_argument(f"--{side}-source", required=True)
        p.add_argument(f"--{side}-manifest", required=True)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    verify_sources(
        args.baseline_root, args.candidate_root, args.baseline_source, args.candidate_source
    )
    a, ma = attest(args.baseline_root, args.baseline_source, args.baseline_manifest)
    b, mb = attest(args.candidate_root, args.candidate_source, args.candidate_manifest)
    assert ma["assets"].keys() == mb["assets"].keys()
    for path in ("wasm/optimal_control_rust.wasm", "app/main.js"):
        assert ma["assets"][path] == mb["assets"][path], path
    assert ma["manifest_sha256"] != mb["manifest_sha256"]
    executable = os.environ["CONTROLLAB_CHROMIUM"]
    args.output.mkdir(parents=True, exist_ok=False)
    metadata = {
        "builds": {"A": ma, "B": mb},
        "platform": platform.platform(),
        "timing": "train RPC including inline diagnosis; replay separately; warm contexts",
    }
    success = []
    with sync_playwright() as pw, serve(a) as origin_a, serve(b) as origin_b:
        for name, dto in point_profiles():
            success.append(
                run_profile(
                    pw,
                    executable,
                    {"A": origin_a, "B": origin_b},
                    name,
                    dto,
                    metadata,
                    args.output / f"{name}.json",
                )
            )
    files = sorted(args.output.glob("*.json"))
    (args.output / "SHA256SUMS").write_text(
        "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in files)
    )
    if len(success) != 2 or not all(success):
        raise SystemExit("Inconclusive/failed warm diagnostic; see retained raw evidence")


if __name__ == "__main__":
    main()
