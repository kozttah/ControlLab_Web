"""Opt-in diagnostic; never run by default CI. Requires F9 review and real browser.

Use the unmodified product Worker/RPC, with only the experimental Wasm bytes
substituted in a separately verified, private copy of the release. This is not
a product build or release, and timings cannot qualify Automatic.
"""

import argparse
import copy
import hashlib
import json
import platform
import subprocess
import tempfile
from pathlib import Path
from statistics import median, quantiles

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.rpc_meshless import budget
from scripts import browser_harness as bh
from tests.performance import test_rust_cov_profiles as cov

WASM = "wasm/optimal_control_rust.wasm"
MANIFEST = "release-manifest.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def validate(dist):
    raw = (dist / MANIFEST).read_bytes()
    manifest = json.loads(raw)
    entries = {x["path"]: x for x in manifest["assets"]}
    assert len(entries) == len(manifest["assets"])
    assert WASM in entries
    for path, entry in entries.items():
        data = (dist / path).read_bytes()
        assert len(data) == entry["size"] and sha(data) == entry["sha256"], path
    return manifest, sha(raw), entries[WASM]["sha256"]


def experimental_copy(source, target, candidate):
    import shutil

    manifest, _, _ = validate(source)
    shutil.copytree(source, target)
    payload = candidate.read_bytes()
    (target / WASM).write_bytes(payload)
    for entry in manifest["assets"]:
        if entry["path"] == WASM:
            entry.update(size=len(payload), sha256=sha(payload))
    (target / MANIFEST).write_text(json.dumps(manifest) + "\n")
    return validate(target)


def run_arm(dist, key, payload, mode):
    """Fresh browser/page/Worker per arm; one untimed profile warmup."""
    _, manifest_sha, wasm_sha = validate(dist)
    old_dist, old_handler = bh.DIST, bh.ReleaseHandler
    requests = []

    class Handler(old_handler):
        def send_response(self, code, message=None):
            if self.path.split("?", 1)[0] == "/" + WASM:
                requests.append(code)
            super().send_response(code, message)

    bh.DIST, bh.ReleaseHandler = dist, Handler
    fixture = bh.browser_harness.__wrapped__()
    result = {"manifest_sha256": manifest_sha, "wasm_sha256": wasm_sha, "wasm_http": requests}
    try:
        h = next(fixture)
        result.update(browser=h.version, worker_init_ms=h.page.evaluate("() => f9InitMs"))
        for stage in ("warmup", "measured"):
            result[stage] = cov.trial(h, mode, copy.deepcopy(payload), "meshless_train", True)
            for name, entry in result[stage].items():
                assert "transport_failure" not in entry, (name, entry)
                assert entry["rpc"].get("error") is None, (name, entry["rpc"].get("error"))
            cov.provenance_check(key, mode, result[stage])
        try:
            next(fixture)
        except StopIteration:
            pass
        else:
            raise AssertionError("unexpected second browser fixture yield")
        if mode == "rust_wasm":
            assert 200 in requests and all(code == 200 for code in requests), requests
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            fixture.close()
        except Exception as exc:
            result["cleanup_error"] = f"{type(exc).__name__}: {exc}"
            result.setdefault("error", result["cleanup_error"])
        finally:
            bh.DIST, bh.ReleaseHandler = old_dist, old_handler
    return result


def check_operation_counts(a, b):
    """All work counters match; measured bridge latency is not work volume."""

    def check_group(left, right, path):
        assert left.keys() == right.keys(), path
        for key in left:
            if key != "bridge_measured_us":
                assert left[key] == right[key], (path, key, left[key], right[key])

    check_group(a["operation_counts"], b["operation_counts"], "aggregate")
    assert a["stages"].keys() == b["stages"].keys(), "stage keys"
    for stage in a["stages"]:
        check_group(
            a["stages"][stage]["operation_counts"],
            b["stages"][stage]["operation_counts"],
            stage,
        )


def check_pair(key, oracle, stock, candidate):
    for arm in (oracle, stock, candidate):
        assert not arm.get("error"), arm.get("error")
        assert arm["browser"] == stock["browser"]
    for arm in (stock, candidate):
        error = cov.first_difference(
            oracle["measured"], arm["measured"], grid=False, adaptive=False, profile=key
        )
        assert error is None, error
    for stage in stock["measured"]:
        a = cov.live.result(stock["measured"][stage]["rpc"])
        b = cov.live.result(candidate["measured"][stage]["rpc"])
        cov.compare(a, b, stage)
        check_operation_counts(a["engine_provenance"], b["engine_provenance"])

    def elapsed(arm):
        return sum(arm["measured"][stage]["seconds"] for stage in ("critic", "actor", "diagnose"))

    a, b = elapsed(stock), elapsed(candidate)
    assert a > 0 and b > 0
    return {
        "stock_s": a,
        "simd_s": b,
        "ratio": a / b,
        "actor_ratio": stock["measured"]["actor"]["seconds"]
        / candidate["measured"]["actor"]["seconds"],
    }


def pilot_profile(dimension):
    payload = cov.profile_fixture(dimension, "harmonic_vi")
    # Match the isolated SIMD pilot widths. The original short profile is
    # inadmissible at 137 points, and effective admitted rows must also exceed
    # actor parameter count. Increase points identically for every arm.
    width = 32 if dimension == 6 else 64
    payload["actor_hidden_layers"] = [width, width]
    payload["training"]["points"] = 3072 if dimension == 6 else 12288
    problem = MeshlessProblem.from_dict(payload)
    budget(problem, critic_only=True)
    budget(problem, refit=True)
    return payload


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dist", type=Path, required=True)
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--stock-sha", required=True)
    p.add_argument("--candidate-sha", required=True)
    p.add_argument("--source-sha", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--dimension", type=int, choices=(6, 12, 20), default=6)
    p.add_argument("--pairs", type=int, choices=(1, 5), default=1)
    args = p.parse_args()
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=bh.ROOT, text=True).strip()
    assert source == args.source_sha, (source, args.source_sha)
    stock, dest = args.dist.resolve(), args.output.resolve()
    assert not dest.exists(), "refuse overwrite of prior evidence"
    _, manifest_sha, wasm_sha = validate(stock)
    assert wasm_sha == args.stock_sha
    assert sha(args.candidate.read_bytes()) == args.candidate_sha != args.stock_sha
    key = f"{args.dimension}d-harmonic_vi"
    payload = pilot_profile(args.dimension)
    data = {
        "kind": "experimental_actor_simd_worker_diagnostic",
        "source_sha": args.source_sha,
        "stock_manifest_sha256": manifest_sha,
        "stock_wasm_sha256": wasm_sha,
        "candidate_wasm_sha256": args.candidate_sha,
        "profile": key,
        "payload": payload,
        "profile_note": "Wider MLPs require sufficient admitted samples; "
        "increased points from 137 for all arms. No timing of rejected profile.",
        "host": platform.platform(),
        "warm_pairs": [],
        "promotion_evidence": False,
    }

    def save():
        tmp = dest.with_suffix(dest.suffix + ".part")
        tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        tmp.replace(dest)

    save()
    with tempfile.TemporaryDirectory(prefix="simd-worker-pilot-") as tmp:
        simd = Path(tmp) / "experimental-dist"
        _, experimental_manifest_sha, experimental_sha = experimental_copy(
            stock, simd, args.candidate
        )
        assert experimental_sha == args.candidate_sha
        data["experimental_manifest_sha256"] = experimental_manifest_sha
        data["python_oracle"] = run_arm(stock, key, payload, "python")
        save()
        assert not data["python_oracle"].get("error"), data["python_oracle"].get("error")
        for i in range(args.pairs):
            order = ("stock", "simd") if i % 2 == 0 else ("simd", "stock")
            arms = {}
            row = {"ordinal": i + 1, "order": order, "arms": arms, "parity_error": "pending"}
            data["warm_pairs"].append(row)
            for name in order:
                arms[name] = run_arm(stock if name == "stock" else simd, key, payload, "rust_wasm")
                save()
            try:
                row.update(check_pair(key, data["python_oracle"], arms["stock"], arms["simd"]))
                row["parity_error"] = None
            except Exception as exc:
                row["parity_error"] = f"{type(exc).__name__}: {exc}"
            save()
        assert validate(stock)[1:] == (manifest_sha, wasm_sha), "stock dist changed"
    assert all(row["parity_error"] is None for row in data["warm_pairs"]), "see raw evidence"
    ratios = [row["ratio"] for row in data["warm_pairs"]]
    data["median_paired_ratio"] = median(ratios)
    if len(ratios) == 5:
        q1, _, q3 = quantiles(ratios, n=4, method="inclusive")
        data["iqr"] = q3 - q1
    save()


if __name__ == "__main__":
    main()
