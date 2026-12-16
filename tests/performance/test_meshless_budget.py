"""Measure browser-tree memory against the existing 2 GB total-process goal."""

import os
import platform

import pytest

from tests.performance.test_optimal_control_budget import _measure
from tests.wasm.test_meshless import meshless_problem, meshless_request


@pytest.mark.parametrize(("profile", "width"), [("desktop", 1180), ("mobile", 390)])
def test_20d_meshless_worker_memory(browser_harness, profile, width):
    assert platform.system() == "Linux", "Uses Linux /proc RSS/PSS"
    assert os.environ.get("CONTROLLAB_BROWSER", "chromium") == "chromium"
    h = browser_harness
    h.page.set_viewport_size({"width": width, "height": 850})
    p = meshless_problem(20, True, profile)
    prepared = h.rpc(meshless_request("prepare", p))
    assert prepared["status"] == "success", prepared
    plan = prepared["result"]["budget"]
    profile_cap = (64 if profile == "mobile" else 256) * 1024**2
    assert 0 < plan["estimated_bytes"] < profile_cap
    reply, memory = _measure(h.page, meshless_request("train", p))
    assert reply["response"]["status"] == "warning", reply
    assert reply["response"]["result"]["diagnostic"]["status"].startswith("completed_")
    assert 0 < reply["elapsed_ms"] < 120_000
    h.record(
        f"meshless-20d-memory-{profile}",
        {
            "profile": profile,
            "viewport_width_css_px": width,
            "platform": platform.platform(),
            "scope": "GN enabled, 20D coupled ring, two updates; not a physical phone",
            "method": "sum of Linux smaps_rollup RSS/PSS for Chromium plus descendants",
            "profile_estimate_scope": "workspace allocation estimate, not total browser RSS",
            "profile_estimate_cap_bytes": profile_cap,
            "budget": plan,
            "elapsed_ms": reply["elapsed_ms"],
            "main_thread_ticks": reply["ticks"],
            **memory,
        },
    )
