"""Small native/Worker parity workloads, not platform defaults or quality claims."""

import platform
import os

import numpy as np
import pytest

from control_lab.core.rpc import dispatch_rpc
from tests.e2e.test_reverse_gpi_close import _case
from tests.performance.test_optimal_control_budget import _measure
from tests.wasm.test_meshless import meshless_request


@pytest.mark.parametrize(("n", "m"), [(6, 2), (12, 4), (20, 8)])
def test_actor_loss_d16_native_worker_parity(browser_harness, n, m):
    p = _case(n, m, 3, "harmonic_vi")
    p.update(
        actor_hidden_layers=[3],
        critic_hidden_layers=[3],
        training={"points": 128, "validation_points": 8, "updates": 1, "batch_size": 16, "seed": 3},
        actor_loss={
            "pretrain": {"epochs": 1, "weights": {"r": 1.0}},
            "refinement": {"epochs": 1, "weights": {"r": 1.0, "b": 0.5, "d": 0.5}},
            "horizon": 16,
        },
    )
    h = browser_harness
    request = meshless_request("prepare", p)
    ref = dispatch_rpc(request)
    prepared = h.rpc(request)
    assert ref["status"] == prepared["status"] == "success"
    assert ref["result"]["budget"] == prepared["result"]["budget"]
    budget = prepared["result"]["budget"]
    assert budget["critic_epochs"] == 1 and budget["actor_epochs"] == 2
    assert budget["estimated_actor_transitions"] == 128 * (1 + 2 * 16)
    assert 0 < budget["estimated_bytes"] < 256 * 1024**2

    request = meshless_request("train", p)
    core = dispatch_rpc(request)
    if platform.system() == "Linux" and os.getenv("CONTROLLAB_BROWSER", "chromium") == "chromium":
        measured, memory = _measure(h.page, request)
        worker = measured["response"]
        assert 0 < measured["elapsed_ms"] < 120_000
        h.record(
            f"actor-loss-d16-{n}x{m}-parity",
            {**memory, "elapsed_ms": measured["elapsed_ms"], "budget": budget},
        )
    else:
        worker = h.rpc(request)
    assert core["status"] == worker["status"] == "warning", (core["error"], worker["error"])
    a, b = core["result"], worker["result"]
    assert a["config_hash"] == b["config_hash"]
    assert b["problem"]["actor_loss"]["horizon"] == 16
    assert a["diagnostic"]["arrived"] == b["diagnostic"]["arrived"] == 2
    assert a["diagnostic"]["uninterrupted"] == b["diagnostic"]["uninterrupted"] == 2
    for native, wasm in zip(a["diagnostic"]["runs"], b["diagnostic"]["runs"], strict=True):
        assert native["arrival_time"] == wasm["arrival_time"]
        np.testing.assert_allclose(native["states"], wasm["states"], rtol=1e-7, atol=1e-8)
        np.testing.assert_allclose(native["actions"], wasm["actions"], rtol=1e-7, atol=1e-8)
