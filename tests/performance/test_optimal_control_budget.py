"""Measure a modest 5D case in a real browser/Worker, not just the JS heap."""

import json
import os
import platform
import time
from pathlib import Path
from threading import Event, Thread

import pytest

ROOT = Path(__file__).resolve().parents[2]
CASE = json.loads((ROOT / "contracts/fixtures/optimal_control/oracles_v1.json").read_text())[
    "budget_5d"
]
BASELINE_PERIOD = 0.075
SOLVE_PERIOD = 0.025


def _process_tree():
    """Chromium + its descendants, isolated to this pytest's Playwright launch."""
    parents, commands = {}, {}
    for d in Path("/proc").iterdir():
        if not d.name.isdecimal():
            continue
        try:
            values = (d / "stat").read_text().rsplit(")", 1)[1].split()
            pid = int(d.name)
            parents[pid] = int(values[1])
            commands[pid] = (d / "cmdline").read_bytes().split(b"\0")
        except (OSError, IndexError, ValueError):
            continue

    def descend(roots):
        result = set(roots)
        while True:
            new = {pid for pid, parent in parents.items() if parent in result}
            if new <= result:
                return result
            result.update(new)

    family = descend({os.getpid()})
    roots = [
        pid
        for pid in family
        if b"--remote-debugging-pipe" in commands.get(pid, ())
        and not any(arg.startswith(b"--type=") for arg in commands[pid])
    ]
    assert len(roots) == 1, f"Expected one Chromium process of this test, got {roots}"
    return descend(roots)


def _sample():
    rss = pss = n = 0
    for pid in _process_tree():
        proc = Path("/proc") / str(pid)
        try:
            rows = (proc / "smaps_rollup").read_text().splitlines()
            fields = {
                row.split(":", 1)[0]: int(row.split()[1]) * 1024
                for row in rows
                if row.startswith(("Pss:", "Rss:"))
            }
            rss += fields["Rss"]
            pss += fields["Pss"]
            n += 1
        except (FileNotFoundError, ProcessLookupError):
            # A browser child may finish between discovery/read. Live processes
            # remain included, and the next poll refreshes the tree.
            continue
    assert n > 0 and 0 < pss <= rss
    return {"rss_bytes": rss, "pss_bytes": pss, "processes": n}


def _measure(page, request):
    baseline_samples = []
    for _ in range(6):
        baseline_samples.append(_sample())
        time.sleep(BASELINE_PERIOD)
    samples, errors = [], []
    done = Event()

    def poll():
        while not done.is_set():
            started = time.monotonic()
            try:
                samples.append(_sample())
            except Exception as exc:  # reported on the test thread
                errors.append(repr(exc))
                return
            # Include time spent reading /proc in the sampling period.
            done.wait(max(0.0, SOLVE_PERIOD - (time.monotonic() - started)))

    sampler = Thread(target=poll, daemon=True)
    sampler.start()
    try:
        result = page.evaluate(
            """async request => {
            let ticks=0;
            const timer=setInterval(()=>ticks++,10);
            const start=performance.now();
            try {
              const response=await app.client.execute(request,{commitOnSuccess:false});
              return {response,ticks,elapsed_ms:performance.now()-start};
            } finally { clearInterval(timer); }
        }""",
            request,
        )
    finally:
        done.set()
        sampler.join(timeout=5)
    assert not sampler.is_alive()
    assert not errors and len(samples) >= 3, (errors, len(samples), result["elapsed_ms"])
    baseline = {m: max(row[m] for row in baseline_samples) for m in ("rss_bytes", "pss_bytes")}
    peak = {m: max(row[m] for row in samples) for m in ("rss_bytes", "pss_bytes")}
    assert max(peak.values()) < CASE["memory_goal_bytes"], peak
    assert result["ticks"] > 0
    return result, {
        "baseline_browser_max": baseline,
        "during_solve_browser_peak": peak,
        "peak_delta_from_baseline": {m: max(0, peak[m] - baseline[m]) for m in peak},
        "samples": len(samples),
        "peak_process_count": max(row["processes"] for row in samples),
    }


@pytest.mark.parametrize(("profile", "width"), [("desktop", 1180), ("mobile", 390)])
def test_5d_worker_profile_process_memory(browser_harness, profile, width):
    assert platform.system() == "Linux", "Memory proof uses Linux /proc RSS/PSS"
    assert os.environ.get("CONTROLLAB_BROWSER", "chromium") == "chromium"
    h = browser_harness
    h.page.set_viewport_size({"width": width, "height": 850})
    p = {
        "states": [
            {"name": f"x{i}", "lower": lo, "upper": hi}
            for i, (lo, hi) in enumerate(CASE["state_bounds"], 1)
        ],
        "actions": [{"name": "u", "lower": -1, "upper": 1}],
        "target": {
            "lower": [lo for lo, _ in CASE["target_bounds"]],
            "upper": [hi for _, hi in CASE["target_bounds"]],
        },
        "dynamics": CASE["f"],
        "dt": CASE["dt"],
        "grid": {
            "kind": "uniform",
            "points": CASE["feasible_points_per_axis"],
            "action_points": [3],
            "profile": profile,
        },
    }

    def request(operation, *, points=None):
        problem = {**p, "grid": {**p["grid"]}}
        if points is not None:
            problem["grid"]["points"] = points
        return {
            "api_version": "1.0",
            "request_id": f"f9-5d-{profile}-{operation}-{points}",
            "project_id": f"f9-5d-{profile}",
            "project_revision": 1,
            "operation": f"optimal_control.{operation}",
            "payload": {"problem": problem},
            "options": {},
            "timeout_policy": {"hard_timeout_ms": 120_000},
        }

    refused = h.rpc(request("prepare", points=CASE["refusal_points_per_axis"]))
    assert refused["error"]["code"] == "RESOURCE_LIMIT"
    assert refused["error"]["parameters"]["nodes"] == 101**5
    # Same configuration fits desktop but not mobile; prepare never allocates transport.
    intermediate = h.rpc(request("prepare", points=[9] * 5))
    if profile == "mobile":
        assert intermediate["error"]["code"] == "RESOURCE_LIMIT"
    else:
        assert intermediate["result"]["budget"]["nodes"] == 9**5
    proposal = h.rpc(request("prepare"))
    budget = proposal["result"]["budget"]
    assert (budget["nodes"], budget["actions"], budget["pairs"]) == (3125, 3, 9375)
    # The implemented simplex stencil uses d+1, below the 2^d tensor comparison bound.
    assert budget["stencil_width"] == 6 <= CASE["max_multilinear_vertices"]
    assert budget["estimated_bytes"] > 0
    result, memory = _measure(h.page, request("solve"))
    response = result["response"]
    assert response["status"] == "success", response
    assert response["result"]["nodes"] == 3125 and response["result"]["actions"] == 3
    assert response["result"]["policy_status"] == "converged"
    assert response["result"]["residual"] < 1e-8
    h.record(
        f"optimal-control-5d-memory-{profile}",
        {
            "profile": profile,
            "viewport_width_css_px": width,
            "platform": platform.platform(),
            "memory_method": "sum of Linux smaps_rollup RSS/PSS over pytest's Chromium and descendants, 25 ms target cadence during solve",
            "hardware_scope": "same Linux host, viewport/profile simulation, not an Android browser or all feasible 5D resolutions",
            "conservative_total_includes_browser_overhead": True,
            "memory_goal_decimal_bytes": CASE["memory_goal_bytes"],
            "budget": proposal["result"]["budget"],
            "optimization_residual": response["result"]["residual"],
            "elapsed_ms": result["elapsed_ms"],
            "main_thread_ticks": result["ticks"],
            **memory,
        },
    )
