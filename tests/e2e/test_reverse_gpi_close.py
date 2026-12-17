"""Real Pyodide direct-GPI profiles, with thresholds fixed before measurement."""

import copy
import math
import os
import platform
from itertools import pairwise

import pytest

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.performance.test_optimal_control_budget import _measure
from tests.wasm.test_meshless import meshless_problem, meshless_request


def _case(n, m, seed, method):
    p = meshless_problem(n, False, "desktop")
    p["actions"] = [{"name": f"u{j}", "lower": -1, "upper": 1} for j in range(m)]
    p["dynamics"] = [f"-3*x{i}+0.1*sin(x{(i + 1) % n})+0.06*u{i % m}" for i in range(n)]
    p["training"].update(points=256, updates=5, warmup=0, block_size=1, batch_size=32, seed=seed)
    p.update(
        actor_hidden_layers=[6],
        critic_hidden_layers=[6],
        cost="1+0.1*x0^2+0.05*u0^2",
        training_method=method,
    )
    p["test_battery"].update(arrival_timeout=1, post_contact_window=0.3)
    return p


@pytest.mark.parametrize(("n", "m"), [(6, 2), (12, 4), (20, 8)])
def test_direct_gpi_real_worker_profiles(browser_harness, n, m):  # noqa: F811
    h = browser_harness
    chromium_linux = (
        platform.system() == "Linux" and os.getenv("CONTROLLAB_BROWSER", "chromium") == "chromium"
    )
    metrics = []
    for seed in (3, 11):
        for method in ("direct_gpi", "gpi") if m <= 4 else ("direct_gpi",):
            p = _case(n, m, seed, method)
            prepared = h.rpc(meshless_request("prepare", p))
            assert prepared["status"] == "success", prepared
            budget = prepared["result"]["budget"]
            assert 0 < budget["estimated_bytes"] < 256 * 1024**2
            if method == "direct_gpi":
                assert budget["estimated_reverse_stage_evaluations"] > 0
            request = meshless_request("train", p)
            if chromium_linux and seed == 3 and method == "direct_gpi":
                timed, memory = _measure(h.page, request)
                response = timed["response"]
                assert 0 < timed["elapsed_ms"] < 120_000
                h.record(
                    f"direct-gpi-{n}x{m}-memory", {**memory, "elapsed_ms": timed["elapsed_ms"]}
                )
            else:
                response = h.rpc(request)
            assert response["status"] == "warning", response
            result = response["result"]
            diagnostic = result["diagnostic"]
            # At the 0.15 box boundary, worst derivative magnitude towards
            # the interior is at least 3*.15-.1-.06=.29; this smoke test
            # does not claim a learned advantage over zero action.
            assert diagnostic["arrived"] == diagnostic["uninterrupted"] == 2
            assert result["weights_hash"] == result["weights"]["weights_hash"]
            assert all(
                math.isfinite(u) and abs(u) <= 1
                for run in diagnostic["runs"]
                for action in run["actions"]
                for u in action
            )
            metrics.append(
                {
                    "seed": seed,
                    "method": method,
                    "arrived": diagnostic["arrived"],
                    "uninterrupted": diagnostic["uninterrupted"],
                    "arrival_times": [r["arrival_time"] for r in diagnostic["runs"]],
                    "command_reversals": [
                        sum(
                            a * b < 0
                            for first, second in pairwise(run["actions"])
                            for a, b in zip(first, second, strict=True)
                        )
                        for run in diagnostic["runs"]
                    ],
                }
            )
            if method == "direct_gpi" and m <= 4:
                enum = copy.deepcopy(result["problem"])
                enum["test_battery"].update(action_selection="enumeration", action_points=3)
                replay = meshless_request("diagnose", enum)
                replay["payload"]["weights"] = result["weights"]
                paired = h.rpc(replay)
                assert paired["status"] == "warning", paired
                e = paired["result"]
                assert e["weights_hash"] == result["weights_hash"]
                assert e["diagnostic"]["arrived"] == e["diagnostic"]["uninterrupted"] == 2
    h.record(f"direct-gpi-{n}x{m}-paired", metrics)
