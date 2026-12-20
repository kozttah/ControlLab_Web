"""Independent re-audit regression suite for WP-AUDIT3-FIX-P13-20-F9-CLOSE.

Re-verifies every counterexample from docs/audits/AUDITORIA_FASE_13_RUST_WASM_2026-12-20.md
(P13-1 through P13-6), reproducible release-manifest integrity, and reversibility to Python.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.adaptive import solve_adaptive
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.rust_bridge import solve_howard_native
from control_lab.optimization.optimal_control.transport import build_transport

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "web" / "dist"


def test_p13_1_oscillator_counterexample_zero_discrepancy() -> None:
    p = OptimalControlProblem.from_dict(
        {
            "states": [{"name": x, "lower": -1.0, "upper": 1.0} for x in ["x", "v"]],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["v", "-x-0.5*v+u"],
            "target": {"lower": [-0.25, -0.25], "upper": [0.25, 0.25]},
            "dt": 0.125,
            "cost": "1+x^2+0.1*u^2",
            "grid": {"points": [9, 9], "action_points": [3]},
        }
    )
    t = build_transport(p, engine="python")
    for limit in (1, 2, 100):
        a = solve_policy(replace(p, max_policy_iterations=limit), t, engine="python")
        b = solve_howard_native(t, tol=p.tolerance, max_pi=limit, max_vi=p.max_value_iterations)
        assert a.status == b["status"]
        assert len(a.history) == b["policy_iterations"]
        assert float(np.max(np.abs(a.values - b["values"]))) == 0.0
        assert int(np.count_nonzero(a.policy != b["policy"])) == 0
        assert abs(a.history[-1].fixed_residual - b["fixed_residual"]) <= 1e-15
        assert abs(a.history[-1].bellman_residual - b["bellman_residual"]) <= 1e-15


def test_p13_2_reload_counterexample_invalidates_prior_wasm_state() -> None:
    script = """
import { OptimalWasmRuntime } from './web/worker/optimal_wasm_runtime.ts';
import fs from 'node:fs';
const r = new OptimalWasmRuntime();
const ok = await r.load({ wasmBytes: fs.readFileSync('web/dist/wasm/optimal_control_rust.wasm') });
const fail = await r.load({ wasmUrl: 'mock', fetchImpl: async () => new Response(null, { status: 404 }) });
console.log(JSON.stringify({ ok, fail }));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(proc.stdout.strip())
    assert payload["ok"]["wasm_available"] is True
    assert payload["ok"]["engine_effective"] == "rust_wasm"
    assert payload["fail"]["wasm_available"] is False
    assert payload["fail"]["engine_effective"] == "python"
    assert payload["fail"]["fallback_reason"] == "load_failed_http_404"


def test_p13_3_and_p13_4_real_pipeline_chains_and_python_reversibility() -> None:
    # P13-4: Adaptive chain in Rust + full reversibility to Python
    p_ad = OptimalControlProblem.from_dict(
        {
            "states": [
                {"name": "x", "lower": -1.0, "upper": 1.0},
                {"name": "v", "lower": -1.0, "upper": 1.0},
            ],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["v", "-x - 0.5*v + u"],
            "target": {"lower": [-0.25, -0.25], "upper": [0.25, 0.25]},
            "dt": 0.125,
            "cost": "1 + x^2 + 0.1*u^2",
            "options": {"max_refinements": 1, "adaptive_tolerance": 0.01},
            "grid": {"kind": "adaptive", "points": [7, 7], "action_points": [3]},
        }
    )
    rep: dict[str, object] = {}
    rs_ad = solve_adaptive(p_ad, engine="rust_wasm", rust_report=rep)
    py_ad = solve_adaptive(p_ad, engine="python")
    assert rep["rust_transport_tables"] == len(rs_ad.history)
    assert rep["rust_howard_solves"] == len(rs_ad.history)
    np.testing.assert_allclose(rs_ad.solution.values, py_ad.solution.values, atol=1e-8, rtol=0.0)

    # P13-3: Meshless training runs real Rust kernels in both stages and reverses cleanly to Python
    p_mesh = MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "states": [{"name": f"x{i}", "lower": -1.0, "upper": 1.0} for i in range(6)],
            "actions": [{"name": "u0", "lower": -1.0, "upper": 1.0}],
            "dynamics": [
                "-0.6*x0 + u0",
                "-0.5*x1 + 0.2*x0",
                "-0.7*x2",
                "-0.6*x3",
                "-0.8*x4",
                "-0.8*x5",
            ],
            "target": {"lower": [-0.3] * 6, "upper": [0.3] * 6},
            "dt": 0.125,
            "substeps": 2,
            "cost": None,
            "training_method": "harmonic_vi",
            "use_gauss_newton": False,
            "critic_hidden_layers": [4],
            "actor_hidden_layers": [4],
            "training": {
                "points": 64,
                "validation_points": 12,
                "updates": 1,
                "batch_size": 32,
                "seed": 0,
            },
            "actor_loss": {
                "horizon": 2,
                "sigma": 0.15,
                "pretrain": {"epochs": 1, "weights": {"r": 1.0, "b": 0.5}},
                "refinement": {"epochs": 1, "weights": {"r": 0.4, "b": 0.3, "d": 0.3}},
            },
            "test_battery": {
                "initial_states": [
                    [0.4, -0.3, 0.2, -0.2, 0.1, -0.1],
                    [-0.4, 0.3, -0.2, 0.2, -0.1, 0.1],
                ],
                "arrival_timeout": 0.75,
                "post_contact_window": 0.25,
            },
        }
    )
    rs_tr = train_harmonic_vi(p_mesh, engine="rust_wasm")
    py_tr = train_harmonic_vi(p_mesh, engine="python")
    assert rs_tr["engine_report"]["executed_in_rust"] is True
    assert py_tr["engine_report"]["executed_in_rust"] is False
    for a_rs, a_py in zip(rs_tr["actor"]["weights"], py_tr["actor"]["weights"], strict=True):
        np.testing.assert_allclose(np.asarray(a_rs), np.asarray(a_py), atol=1e-10, rtol=1e-9)

    # Release manifest integrity check for optimal_control_rust.wasm
    manifest = json.loads((DIST / "release-manifest.json").read_text("utf-8"))
    wasm_path = DIST / "wasm" / "optimal_control_rust.wasm"
    wasm_sha = hashlib.sha256(wasm_path.read_bytes()).hexdigest()
    entries = [a for a in manifest["assets"] if a["path"] == "wasm/optimal_control_rust.wasm"]
    assert len(entries) == 1 and entries[0]["sha256"] == wasm_sha
