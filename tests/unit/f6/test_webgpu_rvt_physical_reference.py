"""Strict private Q01 CPU comparator; Rust hardware/Worker is F9's gate."""

import copy
import importlib.util
from pathlib import Path

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.rpc_meshless import budget
from control_lab.diagnostics import ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control.webgpu_rvt_physical_reference import (
    Q01_BYTES,
    Q01_WORK,
    RAW_HASH,
    TYPED_HASH,
    _engine_evidence,
    evaluate_cpu_benchmark_quality,
    prepare_cpu_benchmark,
    run_cpu_benchmark,
)


def _bridge_numbers(value):
    # Locked Pyodide conversion (not a change to the frozen DTO).
    if type(value) is float and value.is_integer():
        return int(value)
    if type(value) is dict:
        return {k: _bridge_numbers(v) for k, v in value.items()}
    if type(value) in (list, tuple):
        return [_bridge_numbers(v) for v in value]
    return value


@pytest.fixture(scope="module")
def raw():
    spec = importlib.util.spec_from_file_location(
        "q01_physical_fixture",
        Path(__file__).with_name("test_webgpu_rvi_quality_reference.py"),
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    problem, expected = mod.quality_fixture(0, final=False)
    assert expected == mod.DTO_HASHES[0]
    return _bridge_numbers(problem.to_dict())


def test_only_exact_q01_and_unchanged_public_refusal(raw):
    prep = prepare_cpu_benchmark(raw, expected_raw_hash=RAW_HASH)
    assert prep["inputs"]["typed_hash"] == TYPED_HASH
    assert prep["inputs"]["raw_hash"] == RAW_HASH
    assert prep["admission"]["public_status"] == "resource_limit"
    assert prep["admission"]["estimated_bytes"] == Q01_BYTES
    assert prep["admission"]["estimated_work_units"] == Q01_WORK
    with pytest.raises(ResourceLimitError):
        budget(MeshlessProblem.from_dict(raw), critic_only=True)
    changed = copy.deepcopy(raw)
    changed["training"]["seed"] = 9
    with pytest.raises(ValidationError, match="raw fixture"):
        prepare_cpu_benchmark(changed, expected_raw_hash=RAW_HASH)
    with pytest.raises(ValidationError, match="unfrozen raw"):
        prepare_cpu_benchmark(raw, expected_raw_hash="a" * 64)


@pytest.mark.parametrize(
    "engine,kernels",
    [("auto", None), ("python", {}), ("rust_wasm", None), ("rust_wasm", {})],
)
def test_invalid_selection_refused_before_preparation(raw, engine, kernels):
    with pytest.raises(ValidationError):
        run_cpu_benchmark(raw, RAW_HASH, engine=engine, rust_kernels=kernels)


def test_rust_effective_provenance_rejects_empty_or_partial():
    good = {
        "engine_requested": "rust_wasm",
        "engine_effective": "hybrid",
        "executed_in_rust": True,
        "fallback_reason": None,
        "stages": {
            "critic_vi": {
                "rust_greedy_calls": 286,
                "rust_greedy_candidates": 469422,
                "rust_vi_rows": 469422,
                "rust_vi_compose_rows": 469422,
                "rust_actor_vjp_rows": 450000,
                "rust_saved_rk4_rows": 450000,
            }
        },
    }
    # Structural receipt validation only. This is not native runtime evidence.
    _engine_evidence("rust_wasm", good, 469422)
    for key in (
        "rust_greedy_calls",
        "rust_greedy_candidates",
        "rust_vi_rows",
        "rust_vi_compose_rows",
        "rust_actor_vjp_rows",
        "rust_saved_rk4_rows",
    ):
        altered = copy.deepcopy(good)
        altered["stages"]["critic_vi"][key] = 0
        with pytest.raises(ValidationError):
            _engine_evidence("rust_wasm", altered, 469422)
    for key in ("python_scalar_fallbacks", "python_scalar_boundary_rows"):
        altered = copy.deepcopy(good)
        altered["stages"]["critic_vi"][key] = 1
        with pytest.raises(ValidationError):
            _engine_evidence("rust_wasm", altered, 469422)


def test_actual_python_complete_critic_and_post_timer_quality(raw):
    got = run_cpu_benchmark(raw, RAW_HASH, engine="python")
    r = got["receipt"]
    assert (
        r["actual_updates"],
        r["actual_teachers"],
        r["clock"],
        r["origins"],
        r["candidates"],
    ) == (40, 81, 960, 66816, 469422)
    assert r["engine_report"]["engine_effective"] == "python"
    assert not r["engine_report"]["executed_in_rust"]
    assert sum(r["teacher_counts"]) == 469422
    assert r["train_wall_seconds"] >= r["stock_training_seconds"] > 0
    path = Path(__file__).with_name("test_webgpu_rvi_selective_train_reference.py")
    spec = importlib.util.spec_from_file_location("q01_historical_pack", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (
        module.Q01_CHECKPOINTS[0]
        == "860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6"
    )
    params = tuple(np.asarray(a, dtype="<f8", order="C") for a in got["params"])
    module.assert_fresh_q01_critic(0, params, r["checkpoint_sha"])
    assert "params" not in r and len(got["params"]) == 6
    # Independent external battery evaluated *after* timed training. This
    # identical-parameter witness is not a Rust or GPU execution.
    q = evaluate_cpu_benchmark_quality(
        raw,
        RAW_HASH,
        {"python": got["params"], "webgpu": got["params"]},
        candidate_name="webgpu",
    )
    assert q["eligible"] and q["status"] == "accepted"
    assert all(x["reached"] and x["stayed"] and x["admissible"] for x in q["arms"]["python"])
    assert all(
        x["trajectory_hash"] == y["trajectory_hash"]
        for x, y in zip(q["arms"]["python"], q["arms"]["webgpu"], strict=True)
    )
    assert not any(x["reached"] for x in q["arms"]["zero"])
