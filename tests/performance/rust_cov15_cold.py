"""True cold-start proof: independent browser, Pyodide, and Worker per arm."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from scripts.browser_harness import browser_harness
from tests.performance.test_rust_cov_profiles import ENGINES, matrix, trial


def capture(arm, payload, operation, phases):
    fixture = browser_harness.__wrapped__()
    t0 = perf_counter()
    try:
        h = next(fixture)
        init_with_manifest_checks = perf_counter() - t0
        result = trial(h, arm, payload, operation, phases)
        return {
            "browser": h.version,
            "manifest_checks_plus_startup_seconds": init_with_manifest_checks,
            "worker_init_ms": h.page.evaluate("() => f9InitMs"),
            "pipeline_from_start_seconds": perf_counter() - t0,
            "stages": result,
        }
    except Exception as exc:
        return {"pipeline_from_start_seconds": perf_counter() - t0, "failure": repr(exc)}
    finally:
        fixture.close()


def main():
    args = ArgumentParser()
    args.add_argument("--directory", type=Path, required=True)
    args.add_argument("--source", required=True)
    args.add_argument("--profiles", nargs="*")
    p = args.parse_args()
    p.directory.mkdir(parents=True, exist_ok=True)
    manifest = sha256(Path("web/dist/release-manifest.json").read_bytes()).hexdigest()
    for profile, payload, operation, phases in matrix():
        if p.profiles and profile not in p.profiles:
            continue
        record = {"profile": profile, "source": p.source, "manifest": manifest, "arms": {}}
        for arm in ENGINES:
            record["arms"][arm] = capture(arm, payload, operation, phases)
            target = p.directory / (profile + ".json")
            target.write_text(
                json.dumps(record, allow_nan=False, ensure_ascii=False, indent=2) + "\n"
            )
            print(profile, arm, record["arms"][arm].get("pipeline_from_start_seconds"), flush=True)


if __name__ == "__main__":
    main()
