"""Opt-in MAX06A cold A/B diagnostic; no resource measurement or Auto qualification."""

import argparse
import json
import math
import os
from pathlib import Path
from statistics import median, quantiles
import subprocess
import sys
from time import monotonic, sleep

from playwright.sync_api import sync_playwright

from tests.performance.rust_cov15_resource_pairs import (
    CACHE_POLICY,
    observed_survivors,
    ownership,
    read_identity,
    terminate_group,
)
from tests.performance.rust_max_gpi_baseline import digest_json
from tests.performance.rust_max_gpi_incremental import attest, capture, mount, safe_dump, serve
from tests.performance.rust_max_gpi_lqr_metadata import (
    ORDER,
    compare_pair,
    oracle,
    point_profiles,
    science_digest,
    verify_sources,
)

VIEWPORT = {"width": 1100, "height": 800}


def child(args):
    started = monotonic()
    result = {"started_monotonic": started}
    try:
        dist, identity = attest(args.root, args.source, args.manifest)
        payload = dict(point_profiles())[args.profile]
        result["build"] = identity
        result["payload_sha256"] = digest_json(payload)
        with serve(dist) as origin, sync_playwright() as pw:
            result["preparation_s"] = monotonic() - started
            launch = monotonic()
            with pw.chromium.launch(executable_path=os.environ["CONTROLLAB_CHROMIUM"]) as browser:
                result["browser_launch_s"] = monotonic() - launch
                mounting = monotonic()
                with mount(browser, origin) as h:
                    result.update(
                        context_mount_worker_init_s=monotonic() - mounting,
                        origin=origin,
                        browser=browser.version,
                        viewport=h.page.viewport_size,
                    )
                    result["before_rpc_monotonic"] = monotonic()
                    result["stages"] = capture(h, args.engine, payload)
                    result["after_rpc_monotonic"] = monotonic()
                    result["cold_pipeline_s"] = result["after_rpc_monotonic"] - started
        result["through_teardown_s"] = monotonic() - started
        if "failure" in result["stages"]:
            raise RuntimeError("Worker capture failed")
        assert attest(args.root, args.source, args.manifest)[1] == identity
    except Exception as exc:
        result["failure"] = f"{type(exc).__name__}: {exc}"
    finally:
        safe_dump(args.output / "child-result.json", result)
    return "failure" not in result


def collect(build, profile, engine, directory, timeout):
    directory.mkdir()
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--child",
        "--root",
        str(build["root"]),
        "--source",
        build["source"],
        "--manifest",
        build["manifest"],
        "--profile",
        profile,
        "--engine",
        engine,
        "--output",
        str(directory),
    ]
    result = {}
    history, seen, browser_seen = [], set(), set()
    started = monotonic()
    worker = None
    root_start = None
    try:
        with (directory / "child.log").open("wb") as log:
            worker = subprocess.Popen(
                cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
            )
            _, root_start = read_identity(Path("/proc") / str(worker.pid))
            if root_start is None:
                raise RuntimeError("supervisor identity unavailable")
            while worker.poll() is None:
                if monotonic() - started > timeout:
                    raise TimeoutError("cold arm deadline")
                departures = []
                owned, browser, errors = ownership(
                    worker.pid, root_start, prior_seen=seen, departures=departures
                )
                seen.update(owned.items())
                browser_seen.update(browser.items())
                history.append(
                    {
                        "monotonic": monotonic(),
                        "owned": owned,
                        "browser": browser,
                        "errors": errors,
                        "confirmed_departures": departures,
                    }
                )
                sleep(0.05)
        with (directory / "child-result.json").open() as stream:
            result.update(json.load(stream))
    except Exception as exc:
        result["failure"] = f"{type(exc).__name__}: {exc}"
        if worker is not None:
            result["bounded_group_cleanup"] = terminate_group(worker)
    finally:
        if worker is not None:
            result["child_returncode"] = worker.poll()
        result["supervisor_wall_s"] = monotonic() - started
        try:
            survivors = observed_survivors(seen)
        except Exception as exc:
            survivors = [{"status": "unknown", "error": f"{type(exc).__name__}: {exc}"}]
        result["isolation"] = {
            "seen_pid_starttimes": sorted(seen),
            "browser_seen_pid_starttimes": sorted(browser_seen),
            "survivors": survivors,
            "observed_scans_with_ownership_errors": sum(bool(x["errors"]) for x in history),
            "confirmed_departure_count": sum(len(x["confirmed_departures"]) for x in history),
            "limitation": "periodic ancestry observation only; unobserved exits/reparenting cannot be certified",
        }
        if (
            root_start is None
            or not browser_seen
            or survivors
            or result.get("child_returncode") != 0
            or "failure" in result
        ):
            result.setdefault(
                "failure", "fresh-process isolation or child completion not established"
            )
        safe_dump(directory / "ownership.json", history)
        safe_dump(directory / "result.json", result)
    return result


def checked_arm(result, identity, origins, environment, payload_sha256):
    assert "failure" not in result, result.get("failure")
    assert result["build"] == identity
    assert result["payload_sha256"] == payload_sha256, "Canonical DTO mismatch"
    assert result["child_returncode"] == 0
    assert result["isolation"]["browser_seen_pid_starttimes"]
    assert not result["isolation"]["survivors"]
    assert result["isolation"]["observed_scans_with_ownership_errors"] == 0, (
        "Incomplete process ownership observation"
    )
    assert result["origin"] not in origins, "Repeated localhost origin"
    origins.add(result["origin"])
    current = (result["browser"], result["viewport"])
    assert current[1] == VIEWPORT
    if environment:
        assert current == environment[0], "Browser or viewport mismatch"
    else:
        environment.append(current)
    for field in (
        "preparation_s",
        "browser_launch_s",
        "context_mount_worker_init_s",
        "cold_pipeline_s",
        "through_teardown_s",
        "supervisor_wall_s",
    ):
        assert math.isfinite(result[field]) and result[field] > 0, field
    check_timing(result)
    return result["stages"]


def check_timing(v):
    started, before, after = (
        v["started_monotonic"],
        v["before_rpc_monotonic"],
        v["after_rpc_monotonic"],
    )
    assert all(math.isfinite(t) for t in (started, before, after))
    assert 0 <= started < before < after
    # Ceiling only on binary64 arithmetic error, not measurement tolerance.
    slack = 8 * max(math.ulp(t) for t in (started, before, after))
    tr, replay = (v["stages"][k]["seconds"] for k in ("train", "diagnose"))
    prep = v["preparation_s"]
    boot = v["browser_launch_s"] + v["context_mount_worker_init_s"]
    assert all(
        math.isfinite(x) and x > 0
        for x in (
            tr,
            replay,
            prep,
            v["browser_launch_s"],
            v["context_mount_worker_init_s"],
            v["cold_pipeline_s"],
            v["through_teardown_s"],
            v["supervisor_wall_s"],
        )
    )
    assert prep + boot <= before - started + slack, "Preparation/boot outside measured interval"
    assert tr + replay <= after - before + slack, "RPC duration exceeds measured interval"
    assert abs(v["cold_pipeline_s"] - (after - started)) <= slack, "Pipeline timestamp mismatch"
    assert prep + boot + tr + replay <= v["cold_pipeline_s"] + slack
    assert v["cold_pipeline_s"] <= v["through_teardown_s"] <= v["supervisor_wall_s"]


def compare_cold(a, b, python):
    warm_shape = compare_pair(a["stages"], b["stages"], python)
    measures = {}
    for k, v in (("A", a), ("B", b)):
        check_timing(v)
        tr = warm_shape["train_seconds"][k]
        replay = warm_shape["replay_seconds"][k]
        assert math.isfinite(replay) and replay > 0
        measures[k] = {
            "preparation_s": v["preparation_s"],
            "browser_launch_s": v["browser_launch_s"],
            "context_mount_worker_init_s": v["context_mount_worker_init_s"],
            "boot_s": v["browser_launch_s"] + v["context_mount_worker_init_s"],
            "train_seconds": tr,
            "separate_replay_seconds": replay,
            "cold_pipeline_s": v["cold_pipeline_s"],
            "through_teardown_s": v["through_teardown_s"],
        }
    return {
        "measures": measures,
        "science_json_roundtrip_sha256": warm_shape["science_json_roundtrip_sha256"],
        "browser_bitwise_witness": "not_measured",
        "terminal_rows_saved": warm_shape["terminal_rows_saved"],
        "terminal_batches_saved": warm_shape["terminal_batches_saved"],
    }


def summarize(pairs):
    assert len(pairs) == 5
    assert [tuple(p["order"]) for p in pairs] == list(ORDER)
    assert all(p.get("parity") == "pass" for p in pairs)
    metrics = {}
    for name in ("boot_s", "cold_pipeline_s", "through_teardown_s"):
        values = [
            p["comparison"]["measures"]["B"][name] - p["comparison"]["measures"]["A"][name]
            for p in pairs
        ]
        q1, _, q3 = quantiles(values, n=4, method="inclusive")
        metrics[name] = {
            "differences_B_minus_A_s": values,
            "median_s": median(values),
            "iqr_s": q3 - q1,
        }
    return {"metrics": metrics, "acceptance_evidence": False, "authorizes_auto": False}


def profile_run(args, profile, builds, identities, directory, origins, environment):
    directory.mkdir()
    data = {
        "profile": profile,
        "payload_sha256": digest_json(dict(point_profiles())[profile]),
        "cache_policy": CACHE_POLICY,
        "memory": "not_measured",
        "browser_bitwise_witness": "not_measured",
        "python": {},
        "pairs": [],
        "acceptance_evidence": False,
        "authorizes_auto": False,
    }
    path = directory / "diagnostic.json"

    def run(side, engine, label):
        arm = collect(builds[side], profile, engine, directory / label, args.timeout)
        checked_arm(arm, identities[side], origins, environment, data["payload_sha256"])
        return arm

    safe_dump(path, data)
    try:
        for side in ("A", "B"):
            data["python"][side] = run(side, "python", "python-" + side)
            safe_dump(path, data)
            oracle(data["python"][side]["stages"])
        py = data["python"]["A"]["stages"]
        assert science_digest(py) == science_digest(data["python"]["B"]["stages"])
        for i, order in enumerate(ORDER, 1):
            pair = {"ordinal": i, "order": order, "arms": {}, "parity": "pending"}
            data["pairs"].append(pair)
            for side in order:
                pair["arms"][side] = run(side, "rust_wasm", f"pair-{i}-{side}")
                safe_dump(path, data)
            pair["comparison"] = compare_cold(pair["arms"]["A"], pair["arms"]["B"], py)
            pair["parity"] = "pass"
            safe_dump(path, data)
        data["summary"] = summarize(data["pairs"])
    except Exception as exc:
        data["failure"] = f"{type(exc).__name__}: {exc}"
    safe_dump(path, data)
    return "failure" not in data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--source")
    parser.add_argument("--manifest")
    parser.add_argument("--profile", choices=[k for k, _ in point_profiles()])
    parser.add_argument("--engine", choices=["python", "rust_wasm"])
    for side in ("baseline", "candidate"):
        parser.add_argument(f"--{side}-root", type=Path)
        parser.add_argument(f"--{side}-source")
        parser.add_argument(f"--{side}-manifest")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    if args.child:
        if not all((args.root, args.source, args.manifest, args.profile, args.engine)):
            parser.error("Incomplete child arguments")
        raise SystemExit(0 if child(args) else 1)
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("Positive finite timeout required")
    builds = {
        k: {field: getattr(args, f"{name}_{field}") for field in ("root", "source", "manifest")}
        for k, name in (("A", "baseline"), ("B", "candidate"))
    }
    if not all(all(build.values()) for build in builds.values()):
        parser.error("Both complete verified builds are required")
    for build in builds.values():
        build["root"] = build["root"].resolve()
    verify_sources(
        builds["A"]["root"], builds["B"]["root"], builds["A"]["source"], builds["B"]["source"]
    )
    identities = {k: attest(v["root"], v["source"], v["manifest"])[1] for k, v in builds.items()}
    a, b = identities["A"], identities["B"]
    assert a["manifest_sha256"] != b["manifest_sha256"]
    assert a["assets"].keys() == b["assets"].keys()
    for path in ("wasm/optimal_control_rust.wasm", "app/main.js"):
        assert a["assets"][path] == b["assets"][path]
    args.output.mkdir(parents=True, exist_ok=False)
    origins, environment = set(), []
    for profile, _ in point_profiles():
        if not profile_run(
            args, profile, builds, identities, args.output / profile, origins, environment
        ):
            raise SystemExit("Incomplete cold diagnostic; raw failure retained, no additional arms")


if __name__ == "__main__":
    main()
