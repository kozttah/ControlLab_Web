"""Opt-in GPI GN baseline. Real Worker, serial, no automatic promotion."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
from pathlib import Path
from time import perf_counter

from scripts.browser_harness import browser_harness
from tests.performance.test_rust_cov_profiles import (
    ORDER,
    compare,
    first_difference,
    profile_fixture,
    seconds,
    summary,
    trial,
)
from tests.unit.f6.test_ellipsoid_gpi_native import problem as point_problem


SOURCE = "05311c667c6530a8749365913ca269b869257b47"
MODES = ("python", "rust_wasm")


def matrix():
    for n in (6, 12, 20):
        for gn in (False, True):
            yield f"box-{n}d-gn-{int(gn)}", profile_fixture(n, "gpi", gn=gn)
    for terminal in ("zero", "quadratic"):
        for gn in (False, True):
            p, _ = point_problem(terminal, gn, "actor")
            yield f"point-{terminal}-gn-{int(gn)}", p.to_dict()


def digest_json(obj):
    return hashlib.sha256(
        json.dumps(
            obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def difference(profile, expected_gn, pair):
    a, b = (pair[mode] for mode in MODES)
    mismatch = first_difference(
        a,
        b,
        grid=False,
        adaptive=False,
        profile=None if profile.startswith("point-") else f"{profile}-gpi",
    )
    if mismatch is not None:
        return mismatch
    try:
        p, r = [arm["train"]["rpc"]["result"] for arm in (a, b)]
        assert r["history"] and len(p["history"]) == len(r["history"])
        compare(p["history"], r["history"], "GPI teacher/acceptance/history")
        compare(p.get("validation"), r.get("validation"), "GPI validation")
        counters = r["engine_provenance"]["stages"]["gpi"]["operation_counts"]
        assert bool(counters.get("python_gn_rk4_rows")) == expected_gn
        assert not any(k.startswith("rust_") and "_gn_" in k and v for k, v in counters.items())
        assert any(row.get("gn_accepted", 0) for row in r["history"]) == expected_gn
        if profile.startswith("point-"):
            # In this frozen route the automatic diagnostic is host-only,
            # even when the GPI training and separate replay really use Rust.
            for mode, arm in zip(MODES, (a, b), strict=True):
                for stage, record in arm.items():
                    prov = record["rpc"]["result"]["engine_provenance"]
                    assert prov["engine_requested"] == mode, prov
                    assert prov["engine_effective"] == (
                        "hybrid" if mode == "rust_wasm" else "python"
                    ), prov
                    assert prov["executed_in_rust"] == (mode == "rust_wasm"), prov
            inline = r["engine_provenance"]["stages"]["diagnose"]
            assert inline["engine_effective"] == "python" and not inline["executed_in_rust"]
            assert inline["fallback_reason"] == "not_dispatched_to_wasm"
            replay = b["diagnose"]["rpc"]["result"]["engine_provenance"]["stages"]["diagnose"]
            assert replay["operation_counts"]["rust_sim_ok_rows"] > 0
            for key in (
                "rust_domain_rk4_rows",
                "rust_terminal_rows",
                "rust_actor_mlp_forward_rows",
                "rust_actor_mlp_vjp_rows",
            ):
                assert counters.get(key, 0) > 0, f"missing point GPI stage counter: {key}"
            assert p["target_lqr"]["rho"] > 0
            compare(p["target_lqr"], r["target_lqr"], "terminal LQR")
    except (AssertionError, KeyError, ValueError, TypeError) as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def run_arm(h, mode, payload):
    return trial(h, mode, payload, "meshless_train", False)


def cold(mode, payload):
    started = perf_counter()
    iterator = browser_harness.__wrapped__()
    try:
        h = next(iterator)
        start_rpc = perf_counter()
        arm = run_arm(h, mode, payload)
        return {
            "browser": h.version,
            "startup_s": start_rpc - started,
            "total_s": perf_counter() - started,
            "arm": arm,
        }
    finally:
        iterator.close()


def protect(record):
    # Timed errors are kept; remove the local absolute benchmark/venv roots.
    raw = json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False)
    raw = raw.replace(str(Path.cwd()), "<checkout>")
    venv = os.environ.get("VIRTUAL_ENV")
    if venv:
        raw = raw.replace(venv, "<venv>")
    return raw + "\n"


def dump(path, record):
    temp = path.with_suffix(".tmp")
    temp.write_text(protect(record))
    temp.replace(path)


def run(source, dest, *, prelim=False):
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if source != actual or source != SOURCE:
        raise ValueError("checkout does not match registered baseline source")
    if dest.exists() and any(dest.iterdir()):
        raise ValueError("output must be new or empty; keep prior observations")
    dest.mkdir(parents=True, exist_ok=True)
    release = Path("web/dist/release-manifest.json")
    meta = {
        "source": source,
        "tree": subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], text=True).strip(),
        "manifest_sha256": hashlib.sha256(release.read_bytes()).hexdigest(),
        "platform": platform.platform(),
        "cpu": next(
            (
                line.split(":", 1)[1].strip()
                for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")
            ),
            platform.processor(),
        ),
        "cpu_count": os.cpu_count(),
    }
    selected = list(matrix())
    if prelim:
        selected = [selected[1], selected[7], selected[9]]
    for profile, dto in selected:
        path = dest / (profile + ".json")
        row = {
            "profile": profile,
            "input": dto,
            "input_sha256": digest_json(dto),
            "cold": {},
            "warm_pairs": [],
            **meta,
        }
        dump(path, row)
        for mode in MODES:
            try:
                row["cold"][mode] = cold(mode, dto)
            except Exception as exc:
                row["cold"][mode] = {"error": repr(exc)}
            dump(path, row)
        iterator = browser_harness.__wrapped__()
        try:
            h = next(iterator)
            row["browser"] = h.version
            row["viewport"] = h.page.viewport_size
            row["unmeasured_warmup"] = {mode: run_arm(h, mode, dto) for mode in MODES}
            dump(path, row)
            for index, order in enumerate(ORDER[:1] if prelim else ORDER, 1):
                pair = {mode: run_arm(h, mode, dto) for mode in order}
                entry = {
                    "ordinal": index,
                    "order": order,
                    "arms": pair,
                    "parity_error": "pending",
                    **{f"{mode}_s": seconds(arm) for mode, arm in pair.items()},
                }
                row["warm_pairs"].append(entry)
                dump(path, row)
                entry["parity_error"] = difference(profile, dto["use_gauss_newton"], pair)
                dump(path, row)
                print(
                    profile,
                    index,
                    entry["python_s"],
                    entry["rust_wasm_s"],
                    entry["parity_error"],
                    flush=True,
                )
            if not prelim:
                row["summary"] = summary(row["warm_pairs"])
        except Exception as exc:
            row["harness_error"] = repr(exc)
        finally:
            iterator.close()
            dump(path, row)
    expected = sorted(dest.glob("*.json"))
    (dest / "SHA256SUMS").write_text(
        "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in expected)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--preflight", action="store_true", help="partial debug; never acceptance evidence"
    )
    args = parser.parse_args()
    run(args.source, args.output, prelim=args.preflight)
