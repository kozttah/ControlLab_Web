"""Private package contracts, independent of claimed GPU speed."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


def local_module(name):
    spec = importlib.util.spec_from_file_location("_rvtphys_" + name, HERE / (name + ".py"))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


derive_observer = local_module("pack").derive_observer
verify = local_module("serve").verify
_validator = local_module("validate_receipt")
RAW, TYPED, LEAN = _validator.RAW, _validator.TYPED, _validator.LEAN
validate_receipt = _validator.validate_receipt


def sample():
    source = {"commit": "a" * 40, "tree": "b" * 40}
    manifest = json.dumps(
        {"source": source, "assets": [{"path": "fixture.json", "sha256": "c" * 64}]}
    ).encode()
    ident = {"raw_hash": RAW, "typed_hash": TYPED}
    ad = {
        "classification": "hardware_candidate",
        "fallbackFlag": "info",
        "vendorFamily": "apple",
        "physicalAttestationRequired": True,
    }
    time = {
        "setup_ms": 10,
        "train_ms": 2000,
        "observer_verify_ms": 1,
        "cleanup_ms": 3,
        "core_ms": 2015,
    }
    arm = {}
    for name in ("python", "rust"):
        counters = (
            {}
            if name == "python"
            else dict(
                rust_greedy_candidates=469422,
                rust_vi_rows=469422,
                rust_vi_compose_rows=469422,
                rust_greedy_calls=10,
                rust_actor_vjp_rows=4,
                rust_saved_rk4_rows=4,
            )
        )
        r = {
            "stage": "trained",
            "success": True,
            "software": False,
            "cleanup": True,
            "engine": name,
            "bootstrap_ms": 100,
            "times": time,
            "bridge_trace": None
            if name == "python"
            else dict(
                bridge_greedy_calls=1, bridge_retained_rk4_rows=2, bridge_retained_vjp_rows=3
            ),
            "runtime_counts": None
            if name == "python"
            else dict(wasm_vi_batches=1, wasm_actor_vjp_calls=2),
            "train": {
                "actual_updates": 40,
                "clock": 960,
                "origins": 66816,
                "candidates": 469422,
                "actual_teachers": 81,
                "stop_reason": "epoch_limit",
                "inputs": ident,
                "teacher_counts": [5795] * 80 + [5822],
                "teacher_active": [1534, 96] * 40 + [1534],
                **{
                    k: "d" * 64
                    for k in (
                        "checkpoint_sha",
                        "params_hash",
                        "moments_hash",
                        "variances_hash",
                        "history_hash",
                    )
                },
                "admission": {
                    "public_status": "resource_limit",
                    "public_work_cap": 4000000,
                    "private_research": True,
                    "work_cap": 4817664,
                },
                "train_wall_seconds": 1.9,
                "stock_training_seconds": 1.8,
                "engine_report": {
                    "engine_requested": name if name == "python" else "rust_wasm",
                    "engine_effective": "python" if name == "python" else "hybrid",
                    "executed_in_rust": name == "rust",
                    "fallback_reason": None,
                    "stages": {"critic_vi": counters},
                },
            },
        }
        arm[name] = {"engine": name, "status": "complete", "wall_ms": 2300, "result": r}
    arm["webgpu"] = {
        "engine": "webgpu",
        "status": "complete",
        "wall_ms": 2300,
        "result": {
            "stage": "trained",
            "success": True,
            "software": False,
            "cleanup": True,
            "bootstrap_ms": 100,
            "identity": ident,
            "adapter": ad,
            "times": time,
            "train": {
                "actual_updates": 40,
                "clock": 960,
                "origins": 66816,
                "candidates": 469422,
                "native": LEAN,
                "stops": "updates",
                "teacher_counts": [11450] * 40 + [11422],
                "teacher_active": [1534] * 41,
                "blocks": [
                    dict(ordinal=i, completed=2 * (i + 1), clock=48 * (i + 1)) for i in range(20)
                ],
                "numeric_hashes": {
                    k: "e" * 64 for k in ("params", "moments", "variances", "history")
                },
            },
        },
    }
    # Correct the intentionally simple synthetic counts to the frozen total.
    for a in arm.values():
        vals = a["result"]["train"]["teacher_counts"]
        vals[-1] += 469422 - sum(vals)
    rows = [
        {
            "index": i,
            "kind": "pilot",
            "finite": True,
            "complete": True,
            "trajectory_hash": "f" * 64,
            "reason": "observation_complete",
            "reached": True,
            "stayed": True,
            "window_completed": True,
            "admissible": True,
            "exits": 0,
            "outside": 0,
            "arrival": 0.36,
            "cost": 0.36,
            "state_max": 0.5,
            "action_max": 1,
        }
        for i in range(4)
    ]
    zero = [
        {
            **row,
            "reached": False,
            "stayed": False,
            "window_completed": False,
            "admissible": False,
            "reason": "domain_exit",
        }
        for row in rows
    ]
    q = {
        name: {
            "eligible": True,
            "status": "accepted",
            "arms": {"python": rows, name: rows, "zero": zero},
        }
        for name in ("rust_wasm", "webgpu")
    }
    q["fp64_parity"] = {"allclose": True, "max_abs": 0}
    r = {
        "schema": "rvtphys-observation/1",
        "scope": "first_triplet_observation_not_qualification",
        "bundle_sha256": hashlib.sha256(manifest).hexdigest(),
        "source": source,
        "fixture_sha256": "c" * 64,
        "browser": "Chrome/151.0.0.0",
        "secure_context": True,
        "isolated": True,
        "hardware_confirmation": True,
        "opening": {
            "engine": "opening",
            "status": "complete",
            "wall_ms": 300,
            "result": {
                "stage": "opening_only",
                "success": True,
                "closed": True,
                "buffers": 21,
                "adapter": ad,
                "identity": ident,
            },
        },
        "arms": list(arm.values()),
        "quality": {"status": "complete", "wall_ms": 20, "cleanup": True, "result": q},
        "status": "first_triplet_observed",
    }
    return copy.deepcopy(r), manifest


def test_complete_is_only_observation():
    r, m = sample()
    assert validate_receipt(r, m, device_confirmed=True)["qualification"] is False
    assert validate_receipt(r, m, device_confirmed=True)["status"] == "pilot_observation"


@pytest.mark.parametrize(
    "path,value",
    [
        (("bundle_sha256",), "0" * 64),
        (("hardware_confirmation",), False),
        (("browser",), "Firefox/151"),
        (("opening", "result", "adapter", "classification"), "software"),
        (("arms", 2, "result", "software"), True),
        (("arms", 2, "result", "train", "native", "maps"), 894),
        (("arms", 2, "result", "train", "clock"), 959),
        (("arms", 2, "result", "train", "candidates"), 469421),
        (("arms", 1, "result", "bridge_trace", "bridge_greedy_calls"), 0),
        (("arms", 1, "result", "train", "engine_report", "executed_in_rust"), False),
        (("arms", 0, "result", "times", "train_ms"), float("nan")),
        (("arms", 0, "result", "times", "core_ms"), 100),
        (("arms", 0, "engine"), "rust"),
        (("quality", "result", "fp64_parity", "allclose"), False),
        (("quality", "result", "webgpu", "arms", "webgpu", 0, "stayed"), False),
        (("quality", "result", "rust_wasm", "arms", "rust_wasm", 0, "cost"), 9),
        (("arms", 2, "result", "cleanup"), False),
    ],
)
def test_adversaries(path, value):
    r, m = sample()
    # Copy by serialization to break intentional shared synthetic references.
    r = json.loads(json.dumps(r))
    p = r
    for k in path[:-1]:
        p = p[k]
    p[path[-1]] = value
    with pytest.raises(ValueError):
        validate_receipt(r, m, device_confirmed=True)


def test_external_confirmation_required():
    r, m = sample()
    with pytest.raises(ValueError):
        validate_receipt(r, m)


def test_partial_no_qualification():
    r, m = sample()
    r["status"] = "incomplete"
    r["arms"] = r["arms"][:1]
    assert validate_receipt(r, m, device_confirmed=True)["status"] == "incomplete_observation"


def test_asset_tamper(tmp_path):
    path = tmp_path / "asset.js"
    path.write_bytes(b"hello")
    m = {
        "schema": "rvtphys-bundle/1",
        "assets": [{"path": "asset.js", "size": 5, "sha256": hashlib.sha256(b"hello").hexdigest()}],
    }
    (tmp_path / "bundle-manifest.json").write_text(json.dumps(m))
    assert verify(tmp_path) == m
    path.write_bytes(b"other")
    with pytest.raises(ValueError):
        verify(tmp_path)


def test_derivation_anchors():
    # Synthetic anchor integrity is not native runtime proof. Actual immutable
    # prior observer source is also hashed and checked by pack.py.
    stock = 'export function createVerifier(k,updates) {\n  for(let off=0;off<end;off+=C){\n   const n=Math.min(C,end-off);\n   add("boundary"\n'
    hooks, verifier = derive_observer(
        stock, "class GateError extends Error {}\nfunction verifyCall(){}"
    )
    assert "if(audit)for" in verifier and "audit=true" in verifier
    assert "export function setRegistry" in hooks
    with pytest.raises(ValueError):
        derive_observer(stock + stock, "class GateError extends Error {}\nfunction verifyCall(){}")


def test_cpu_cleanup_guards_optional_rust_globals():
    """Locked Pyodide .delete() raises KeyError for missing names."""
    source = (HERE / "worker.mjs").read_text()
    roster = 'for(const k of ["_rvt_raw","_rvt_hash","_rvt_answer","_rvt_cancelled","_rvt_progress","_cl_meshless_bridge","_cl_meshless_kernels"])'
    assert source.count(roster) == 1
    assert roster + "if(py.globals.has(k))py.globals.delete(k);" in source
