"""Opt-in COV15 fresh-process pairs; timing and sampled memory are separate runs.

Run from a built, frozen repository with PYTHONPATH=. and a Linux Chromium.
No browser is reused between arms. OS page caches are not flushed.
"""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.browser_harness import browser_harness
from tests.performance.test_rust_cov_profiles import ORDER, first_difference, matrix, trial

CACHE_POLICY = "fresh Playwright browser/context and unique localhost origin; HTTP no-store; OS cache uncontrolled"
INTERVAL = 0.025
SMAPS_READ_WORKERS = 4
MEMORY_OBSERVER = "up to four concurrent smaps_rollup reads; full pre/post ancestry and per-process identity checks; non-atomic sampled memory, observer contention possible"


def save(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, allow_nan=False, sort_keys=True) + "\n")
    temp.replace(path)


def read_identity(path):
    stat = (path / "stat").read_text().rsplit(")", 1)[1].split()
    return int(stat[1]), stat[19]


def ownership(root_pid, root_start, proc=Path("/proc"), *, prior_seen=None, departures=None):
    """Fail closed if any extant PID has unreadable ancestry.

    Cold-only callers may supply a prior identity set and departure journal.
    Both must be supplied; resource sampling stays strict and unchanged.
    """
    if (prior_seen is None) != (departures is None):
        raise ValueError("prior identity set and departure journal must be paired")
    departed = []
    if root_start is None:
        return {}, {}, ["supervisor identity unavailable"]
    processes = {}
    errors = []
    for path in proc.iterdir():
        if not path.name.isdecimal():
            continue
        try:
            processes[int(path.name)] = read_identity(path)
        except (FileNotFoundError, ProcessLookupError):
            if path.exists():
                errors.append(f"{path.name}: identity disappeared while PID exists")
        except (OSError, ValueError, IndexError) as exc:
            errors.append(f"{path.name}: identity unavailable: {type(exc).__name__}")
    if root_pid not in processes or processes[root_pid][1] != root_start:
        errors.append("supervisor identity missing or changed")
        return {}, {}, errors
    owned = {root_pid}
    while True:
        expanded = owned | {pid for pid, (parent, _) in processes.items() if parent in owned}
        if expanded == owned:
            break
        owned = expanded
    identities = {pid: processes[pid][1] for pid in owned}
    browser = {}
    for pid in sorted(owned - {root_pid}):
        try:
            exe = (proc / str(pid) / "exe").readlink().name
            if exe in (
                "chrome",
                "chromium",
                "chromium-browser",
                "chrome-headless-shell",
                "headless_shell",
            ):
                browser[pid] = processes[pid][1]
        except OSError as exc:
            path = proc / str(pid)
            confirmed = False
            # Missing executable is not itself disappearance (zombie, denied read, reboot,
            # reparent or PID reuse). Require a previously observed matching identity and
            # two independent absence observations on procfs: stat file and PID directory.
            if (
                departures is not None
                and isinstance(exc, (FileNotFoundError, ProcessLookupError))
                and (pid, processes[pid][1]) in prior_seen
            ):
                try:
                    read_identity(path)
                except (FileNotFoundError, ProcessLookupError):
                    try:
                        path.stat()
                    except (FileNotFoundError, ProcessLookupError):
                        confirmed = True
                    except OSError:
                        pass
                except (OSError, ValueError, IndexError):
                    pass
            if confirmed:
                departed.append(pid)
                departures.append(
                    {
                        "pid": pid,
                        "starttime": processes[pid][1],
                        "parent": processes[pid][0],
                        "observed_monotonic": time.monotonic(),
                        "observation": "prior owned identity; executable, stat and PID directory absent",
                    }
                )
            else:
                errors.append(f"{pid}: executable unavailable: {type(exc).__name__}")
    if departed:
        # If a member disappeared during the scan, an extant descendant from the
        # same initial ancestry graph could have been reparented. Do not excuse it.
        for ancestor in departed:
            descendants = {ancestor}
            while True:
                expanded = descendants | {
                    pid for pid, (parent, _) in processes.items() if parent in descendants
                }
                if expanded == descendants:
                    break
                descendants = expanded
            for pid in descendants - set(departed):
                try:
                    (proc / str(pid)).stat()
                except (FileNotFoundError, ProcessLookupError):
                    continue
                except OSError:
                    pass
                errors.append(f"{pid}: extant or unknown descendant of departed {ancestor}")
        try:
            if read_identity(proc / str(root_pid)) != processes[root_pid]:
                raise ValueError("root identity or parent changed")
        except (OSError, ValueError, IndexError) as exc:
            errors.append(f"supervisor identity unavailable after departure: {type(exc).__name__}")
    return identities, browser, errors


def observed_survivors(seen, proc=Path("/proc")):
    survivors = []
    for pid, identity in seen:
        path = proc / str(pid)
        try:
            if read_identity(path)[1] == identity:
                survivors.append({"pid": pid, "starttime": identity, "status": "live"})
        except (FileNotFoundError, ProcessLookupError):
            if path.exists():
                survivors.append({"pid": pid, "starttime": identity, "status": "unknown"})
        except (OSError, ValueError, IndexError):
            survivors.append({"pid": pid, "starttime": identity, "status": "unknown"})
    return survivors


def read_memory_member(proc, pid, identity):
    """Only a preverified Chromium member is eligible for a read."""
    start = time.monotonic()
    row = {"pid": pid, "starttime": identity, "started_monotonic": start}
    try:
        path = proc / str(pid)
        before = read_identity(path)
        if before[1] != identity:
            raise ValueError("member identity changed before read")
        read_start = time.monotonic()
        row["smaps_started_monotonic"] = read_start
        try:
            lines = (path / "smaps_rollup").read_text().splitlines()
        finally:
            row["smaps_completed_monotonic"] = time.monotonic()
        values = {
            line.split(":")[0]: int(line.split()[1])
            for line in lines
            if line.startswith(("Rss:", "Pss:")) and line.split()[-1] == "kB"
        }
        if set(values) != {"Rss", "Pss"}:
            raise ValueError("missing kB RSS/PSS")
        if read_identity(path) != before:
            raise ValueError("member identity or parent changed during read")
        row["values_kib"] = values
    except (OSError, ValueError, IndexError) as exc:
        row["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        row["completed_monotonic"] = time.monotonic()
    return row


def sample(session, root_start, proc=Path("/proc"), executor=None):
    # Standalone calls use the same bounded worker count; collect() keeps one pool per arm.
    if executor is None:
        with ThreadPoolExecutor(max_workers=SMAPS_READ_WORKERS) as pool:
            return sample(session, root_start, proc, pool)
    start = time.monotonic()
    owned, members, errors = ownership(session, root_start, proc)
    pre_done = time.monotonic()
    futures = {
        pid: executor.submit(read_memory_member, proc, pid, identity)
        for pid, identity in members.items()
    }
    reads = [futures[pid].result() for pid in sorted(futures)]
    reads_done = time.monotonic()
    rows = {}
    for read in reads:
        if "error" in read:
            errors.append(f"{read['pid']}: {read['error']}")
        else:
            rows[str(read["pid"])] = read["values_kib"]
    after_owned, after, trailing = ownership(session, root_start, proc)
    errors.extend(trailing)
    if members != after or owned != after_owned:
        errors.append("browser membership/identity changed during non-atomic snapshot")
    valid = bool(rows) and len(rows) == len(members) and not errors
    completed = time.monotonic()
    return {
        "started_monotonic": start,
        "completed_monotonic": completed,
        "pre_ownership_seconds": pre_done - start,
        "parallel_reads_wall_seconds": reads_done - pre_done,
        "post_ownership_and_validation_seconds": completed - reads_done,
        "member_reads": reads,
        "rows_kib": rows,
        "browser_pid_starttimes": members,
        "owned_pid_starttimes": owned,
        "owned_after_pid_starttimes": after_owned,
        "errors": errors,
        "valid": valid,
        "rss_kib": sum(row["Rss"] for row in rows.values()) if valid else None,
        "pss_kib": sum(row["Pss"] for row in rows.values()) if valid else None,
    }


def verify_source(source, manifest_sha):
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"], text=True
    ).strip()
    actual_manifest = hashlib.sha256(
        Path("web/dist/release-manifest.json").read_bytes()
    ).hexdigest()
    if actual != source or dirty or actual_manifest != manifest_sha:
        raise RuntimeError("source/clean tracked checkout/manifest identity mismatch")
    return actual


def arm_child(args):
    _, payload, operation, phases = next(row for row in matrix() if row[0] == args.profile)
    directory = args.directory
    started = time.monotonic()
    fixture = browser_harness.__wrapped__()
    result = {"started_monotonic": started}
    try:
        verify_source(args.source, args.manifest_sha)
        h = next(fixture)
        result.update(
            browser=h.version,
            viewport=h.page.viewport_size,
            init_including_manifest_and_browser_s=time.monotonic() - started,
            worker_init_ms=h.page.evaluate("() => f9InitMs"),
        )
        if args.mode == "memory":
            save(directory / "baseline.json", {"ready": time.monotonic()})
            deadline = time.monotonic() + 60
            while not (directory / "baseline-ack.json").exists():
                if time.monotonic() > deadline:
                    raise TimeoutError("baseline handshake")
                time.sleep(0.005)
        result["before_rpc_monotonic"] = time.monotonic()
        result["stages"] = trial(h, args.engine, payload, operation, phases)
        result["after_rpc_monotonic"] = time.monotonic()
        result["pipeline_s"] = result["after_rpc_monotonic"] - started
        # Advance generator normally: executes fixture's external-request and teardown checks.
        try:
            next(fixture)
            raise RuntimeError("unexpected extra fixture yield")
        except StopIteration:
            pass
        verify_source(args.source, args.manifest_sha)
    except Exception as exc:
        result["failure"] = repr(exc)
    finally:
        try:
            fixture.close()
        except Exception as exc:
            result["cleanup_failure"] = repr(exc)
            result.setdefault("failure", "fixture cleanup failed")
        finally:
            save(directory / "result.json", result)


def terminate_group(worker):
    import signal

    outcome = {}
    try:
        if worker.poll() is None:
            os.killpg(worker.pid, signal.SIGTERM)
            try:
                worker.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(worker.pid, signal.SIGKILL)
                worker.wait(timeout=5)
        outcome["returncode"] = worker.poll()
    except (OSError, subprocess.TimeoutExpired) as exc:
        outcome["error"] = repr(exc)
    return outcome


def collect(args, profile, engine, directory):
    directory.mkdir()
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--child",
        "--directory",
        str(directory),
        "--profile",
        profile,
        "--engine",
        engine,
        "--mode",
        args.mode,
        "--source",
        args.source,
        "--manifest-sha",
        args.manifest_sha,
    ]
    ticks = []
    baseline = None
    seen = set()
    browser_seen = set()
    observed_scans_with_ownership_errors = 0
    history = []
    pool = None
    with (directory / "child.log").open("wb") as log:
        worker = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + args.timeout
        try:
            _, root_start = read_identity(Path("/proc") / str(worker.pid))
        except (OSError, ValueError, IndexError):
            root_start = None
        try:
            if root_start is None:
                raise RuntimeError("supervisor identity unavailable")
            if args.mode == "memory":
                pool = ThreadPoolExecutor(max_workers=SMAPS_READ_WORKERS)
            while worker.poll() is None:
                if time.monotonic() > deadline:
                    raise TimeoutError("arm deadline")
                if args.mode == "memory":
                    snapshot = sample(worker.pid, root_start, executor=pool)
                    ticks.append(snapshot)
                    seen.update(snapshot["owned_pid_starttimes"].items())
                    seen.update(snapshot["owned_after_pid_starttimes"].items())
                    browser_seen.update(snapshot["browser_pid_starttimes"].items())
                    if snapshot["errors"]:
                        observed_scans_with_ownership_errors += 1
                    if baseline is None and (directory / "baseline.json").exists():
                        # Baseline sample begins after the child's request, before acknowledgment.
                        baseline = sample(worker.pid, root_start, executor=pool)
                        seen.update(baseline["owned_pid_starttimes"].items())
                        seen.update(baseline["owned_after_pid_starttimes"].items())
                        browser_seen.update(baseline["browser_pid_starttimes"].items())
                        if baseline["errors"]:
                            observed_scans_with_ownership_errors += 1
                        save(directory / "baseline-ack.json", baseline)
                    time.sleep(
                        max(0, INTERVAL - (time.monotonic() - snapshot["started_monotonic"]))
                    )
                else:
                    # Cold latency: no smaps sampling or baseline barrier; coarse ancestry only.
                    owned, browser, errors = ownership(worker.pid, root_start)
                    seen.update(owned.items())
                    browser_seen.update(browser.items())
                    if errors:
                        observed_scans_with_ownership_errors += 1
                    history.append(
                        {
                            "monotonic": time.monotonic(),
                            "owned": owned,
                            "browser": browser,
                            "errors": errors,
                        }
                    )
                    time.sleep(0.05)
        except Exception as exc:
            # On monitor failure or deadline, terminate only the dedicated process group.
            # Detached children may survive: always stop the corpus, never claim cleanup.
            cleanup = terminate_group(worker)
            save(
                directory / "supervisor_failure.json",
                {"failure": repr(exc), "bounded_group_cleanup": cleanup},
            )
        finally:
            if args.mode == "memory":
                if pool is not None:
                    pool.shutdown(wait=True)
                save(
                    directory / "samples.json",
                    {
                        "interval_target_s": INTERVAL,
                        "baseline": baseline,
                        "samples": ticks,
                        "observer": MEMORY_OBSERVER,
                        "smaps_max_workers": SMAPS_READ_WORKERS,
                    },
                )
    path = directory / "result.json"
    result = json.loads(path.read_text()) if path.exists() else {"failure": "missing child result"}
    result["child_returncode"] = worker.returncode
    if worker.returncode or (directory / "supervisor_failure.json").exists():
        result["failure"] = result.get("failure", "supervisor or child failure")
    survivors = observed_survivors(seen)
    result["isolation"] = {
        "seen_pid_starttimes": sorted(seen),
        "browser_seen_pid_starttimes": sorted(browser_seen),
        "survivors": survivors,
        "observed_scans_with_ownership_errors": observed_scans_with_ownership_errors,
        "limitation": "periodic observed scans only (baseline included); unobserved reparenting cannot be certified; cold mode has coarse ancestry observation",
    }
    if args.mode == "cold":
        save(directory / "ownership.json", history)
    if survivors or root_start is None or not browser_seen:
        result.setdefault("failure", "fresh-process isolation not established")
        result["isolation_stop"] = True
    if "failure" in result:
        result["isolation_stop"] = True
    if args.mode == "memory":
        result["resource"] = resource_summary(result, baseline, ticks)
    save(directory / "supervised-result.json", result)
    return result


def resource_summary(result, baseline, samples):
    a, b = result.get("before_rpc_monotonic"), result.get("after_rpc_monotonic")
    if a is None or b is None:
        return {"status": "ND", "reason": "missing request boundaries"}
    relevant = [s for s in samples if s["started_monotonic"] >= a and s["completed_monotonic"] <= b]
    valid = [s for s in relevant if s["valid"]]
    gaps = (
        (
            [valid[0]["started_monotonic"] - a]
            + [y["started_monotonic"] - x["started_monotonic"] for x, y in zip(valid, valid[1:])]
            + [b - valid[-1]["started_monotonic"]]
        )
        if valid
        else [b - a]
    )
    # Conservative cadence bound: twice target; sampled peak is not continuous peak.
    coverage = (
        baseline is not None
        and baseline["valid"]
        and bool(valid)
        and len(valid) == len(relevant)
        and max(gaps) <= 2 * INTERVAL
        and all(s["completed_monotonic"] - s["started_monotonic"] <= INTERVAL for s in valid)
    )
    out = {
        "status": "sampled" if coverage else "partial_ND",
        "valid_sample_count": len(valid),
        "attempted_sample_count": len(relevant),
        "max_valid_start_gap_s": max(gaps),
        "baseline_valid": bool(baseline and baseline["valid"]),
    }
    for m in ("rss_kib", "pss_kib"):
        out["observed_max_" + m] = max(s[m] for s in valid) if valid else None
        out["observed_delta_" + m] = out["observed_max_" + m] - baseline[m] if coverage else None
    return out


def complete_diagnostic(result):
    pairs = result["pairs"]
    if len(pairs) != 5 or any(
        pair["parity_error"] is not None or set(pair["arms"]) != {"python", "rust_wasm"}
        for pair in pairs
    ):
        return False
    for pair in pairs:
        for arm in pair["arms"].values():
            if arm.get("failure") or arm["isolation"]["survivors"]:
                return False
            if result["mode"] == "memory" and arm["resource"]["status"] != "sampled":
                return False
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--directory", type=Path, required=True)
    p.add_argument("--mode", choices=["memory", "cold"], required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--source")
    p.add_argument("--manifest-sha")
    p.add_argument("--timeout", type=float, default=2400)
    p.add_argument("--child", action="store_true")
    p.add_argument("--engine", choices=["python", "rust_wasm"])
    args = p.parse_args()
    if args.child:
        return arm_child(args)
    if not args.source or not args.manifest_sha:
        p.error("--source and --manifest-sha are required")
    if platform.system() != "Linux" or os.getenv("CONTROLLAB_BROWSER", "chromium") != "chromium":
        p.error("Linux Chromium required")
    try:
        actual = verify_source(args.source, args.manifest_sha)
    except RuntimeError as exc:
        p.error(str(exc))
    profile, payload, operation, phases = next(row for row in matrix() if row[0] == args.profile)
    args.directory = args.directory.resolve()
    args.directory.mkdir(parents=True, exist_ok=False)
    result = {
        "source_sha": actual,
        "manifest_sha256": hashlib.sha256(
            Path("web/dist/release-manifest.json").read_bytes()
        ).hexdigest(),
        "mode": args.mode,
        "cache_policy": CACHE_POLICY,
        "host": platform.platform(),
        "profile": profile,
        "input": payload,
        "operation": operation,
        "phases": phases,
        "pairs": [],
    }
    path = args.directory / "pairs.json"
    reference_browser = None
    for n, order in enumerate(ORDER, 1):
        pair = {"ordinal": n, "order": order, "arms": {}, "parity_error": "incomplete"}
        result["pairs"].append(pair)
        save(path, result)
        for engine in order:
            pair["arms"][engine] = collect(args, profile, engine, args.directory / f"{n}-{engine}")
            save(path, result)
            arm = pair["arms"][engine]
            ident = (arm.get("browser"), arm.get("viewport"))
            if reference_browser is None:
                reference_browser = ident
            if ident != reference_browser or not all(ident):
                arm.setdefault("failure", "browser/viewport mismatch or missing")
                arm["isolation_stop"] = True
            if (
                arm.get("isolation_stop")
                or (args.directory / f"{n}-{engine}" / "supervisor_failure.json").exists()
            ):
                # Chromium may have created a detached process group; do not run
                # another arm on a potentially contaminated host after timeout.
                result["stopped_reason"] = (
                    "arm failed/isolation uncertain; verify cleanup before restart"
                )
                result["status"] = "failed_or_incomplete"
                save(path, result)
                raise SystemExit(1)
        py, rs = (pair["arms"][engine] for engine in ("python", "rust_wasm"))
        if not py.get("failure") and not rs.get("failure"):
            pair["parity_error"] = first_difference(
                py["stages"],
                rs["stages"],
                grid=operation == "solve",
                adaptive=profile.startswith("adaptive"),
                profile=profile,
            )
        else:
            pair["parity_error"] = "arm failure"
        # Memory observer timings are explicitly not used as natural cold measurements.
        if pair["parity_error"] is None and args.mode == "cold":
            pair["cold_pipeline_ratio"] = py["pipeline_s"] / rs["pipeline_s"]
        save(path, result)
    complete = complete_diagnostic(result)
    result["status"] = "diagnostic_complete" if complete else "failed_or_incomplete"
    result["promotion_evidence"] = False
    save(path, result)
    if not complete:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
