"""Unit tests for WP-AUDIT3-FIX-P13-13-F1-CONTRACT (per-stage engine selection & provenance)."""

from __future__ import annotations

import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_rust_contract import (
    CONTRACT_VERSION,
    ENGINE_ABI_VERSION,
    build_execution_provenance,
    build_stage_execution_provenance,
    validate_engine_selection,
    validate_execution_provenance,
)
from control_lab.core.rpc_optimal_control import handle as handle_grid_rpc
from control_lab.core.rpc_meshless import handle as handle_meshless_rpc
from control_lab.diagnostics import ValidationError
from control_lab.io.meshless import (
    build_critic_snapshot,
    export_meshless_ctrlab,
    load_meshless_ctrlab,
    validate_refit_critic,
)
from control_lab.io.optimal_control import (
    export_optimal_control_ctrlab,
    load_optimal_control_ctrlab,
)
from tests.unit.f1.test_meshless_contract import example as meshless_example
from tests.unit.f1.test_optimal_control_contract import problem as grid_problem


def _rpc_req(operation: str, payload: dict, *, request_id: str = "req-p13-13") -> dict:
    return {
        "request_id": request_id,
        "project_id": "proj-p13-13",
        "project_revision": 1,
        "operation": operation,
        "payload": payload,
    }


def test_engine_selection_defaults_and_validation() -> None:
    assert validate_engine_selection(None) == "python"
    for mode in ("python", "rust_wasm", "auto"):
        assert validate_engine_selection(mode) == mode
    with pytest.raises(ValidationError):
        validate_engine_selection("gpu_cuda")


def test_provenance_separates_availability_from_execution_and_detects_hybrid() -> None:
    # Module loaded (wasm_available=True) but 0 Rust ops executed -> effective MUST be python
    stage_not_used = build_stage_execution_provenance(
        stage="howard",
        capability="howard",
        task_id="task-1",
        engine_requested="rust_wasm",
        wasm_available=True,
        operation_counts={"python_howard_solves": 1},
    )
    assert stage_not_used["wasm_available"] is True
    assert stage_not_used["executed_in_rust"] is False
    assert stage_not_used["engine_effective"] == "python"
    assert stage_not_used["fallback_reason"] == "not_dispatched_to_wasm"

    # Mixed path across stages (Rust transport + Python Howard -> hybrid)
    st_tr = build_stage_execution_provenance(
        stage="transport",
        capability="transport",
        task_id="task-2",
        engine_requested="rust_wasm",
        wasm_available=True,
        operation_counts={"rust_transport_tables": 1},
    )
    st_hw = build_stage_execution_provenance(
        stage="howard",
        capability="howard",
        task_id="task-2",
        engine_requested="rust_wasm",
        wasm_available=True,
        operation_counts={"python_howard_solves": 1},
        fallback_reason="howard_fallback_python",
    )
    hybrid = build_execution_provenance(
        task_id="task-2",
        engine_requested="rust_wasm",
        wasm_available=True,
        stages=[st_tr, st_hw],
    )
    assert hybrid["engine_effective"] == "hybrid"
    assert hybrid["mixed_path"] is True
    assert hybrid["executed_in_rust"] is True
    assert hybrid["fallback_reason"] == "howard_fallback_python"
    assert hybrid["operation_counts"] == {
        "rust_transport_tables": 1,
        "python_howard_solves": 1,
    }
    assert validate_execution_provenance(hybrid) == hybrid

    # Forged provenance claiming rust_wasm with 0 Rust operations must fail validation
    forged = {
        "contract_version": CONTRACT_VERSION,
        "engine_abi_version": ENGINE_ABI_VERSION,
        "task_id": "task-forged",
        "engine_requested": "rust_wasm",
        "engine_effective": "rust_wasm",
        "wasm_available": True,
        "execution_verified": True,
        "executed_in_rust": False,
        "mixed_path": False,
        "fallback_reason": None,
        "operation_counts": {"python_howard_solves": 1},
        "stages": {},
    }
    with pytest.raises(ValidationError):
        validate_execution_provenance(forged)


def test_grid_and_meshless_rpc_engine_selection_and_provenance() -> None:
    p_grid = grid_problem()
    # Legacy payload without `engine` defaults to python
    prep_legacy = handle_grid_rpc(_rpc_req("optimal_control.prepare", {"problem": p_grid}))
    assert prep_legacy["result"]["engine_capabilities"]["engine_requested"] == "python"

    # Explicit rust_wasm request on Python-only backend reports fallback explicitly
    solved = handle_grid_rpc(
        _rpc_req(
            "optimal_control.solve",
            {"problem": p_grid, "engine": "rust_wasm"},
            request_id="req-grid-rust",
        )
    )
    prov = solved["result"]["engine_provenance"]
    assert prov["task_id"] == "req-grid-rust"
    assert prov["engine_requested"] == "rust_wasm"
    assert prov["engine_effective"] == "python"
    assert prov["executed_in_rust"] is False
    assert prov["fallback_reason"] == "wasm_unavailable"
    assert "transport" in prov["stages"]
    assert "howard" in prov["stages"]
    assert solved["result"]["workspace_snapshot"]["engine_selection"] == "rust_wasm"
    assert solved["result"]["workspace_snapshot"]["engine_provenance"] == prov

    # Meshless prepare accepts engine and defaults legacy to python
    p_mesh = meshless_example()
    m_legacy = handle_meshless_rpc(
        _rpc_req("optimal_control.meshless_prepare", {"problem": p_mesh})
    )
    assert m_legacy["result"]["engine_capabilities"]["engine_requested"] == "python"
    m_auto = handle_meshless_rpc(
        _rpc_req("optimal_control.meshless_prepare", {"problem": p_mesh, "engine": "auto"})
    )
    assert m_auto["result"]["engine_capabilities"]["engine_requested"] == "auto"


def test_ctrlab_roundtrip_and_critic_identity_independence() -> None:
    # Grid .ctrlab roundtrip with engine_selection and engine_provenance
    p_grid = grid_problem()
    prov = build_execution_provenance(
        task_id="task-ctrlab-grid",
        engine_requested="auto",
        wasm_available=True,
        stages=[
            build_stage_execution_provenance(
                stage="transport",
                capability="transport",
                task_id="task-ctrlab-grid",
                engine_requested="auto",
                wasm_available=True,
                operation_counts={"rust_transport_tables": 1},
            ),
            build_stage_execution_provenance(
                stage="howard",
                capability="howard",
                task_id="task-ctrlab-grid",
                engine_requested="auto",
                wasm_available=True,
                operation_counts={"rust_howard_solves": 1},
            ),
        ],
    )
    raw_grid = export_optimal_control_ctrlab(
        {
            "version": "1.0",
            "problem": p_grid,
            "engine_selection": "auto",
            "engine_provenance": prov,
        }
    )
    restored_grid = load_optimal_control_ctrlab(raw_grid)
    assert restored_grid["engine_selection"] == "auto"
    assert restored_grid["engine_provenance"] == prov

    # config_only keeps engine_selection and omits engine_provenance
    raw_cfg = export_optimal_control_ctrlab(
        {
            "version": "1.0",
            "problem": p_grid,
            "engine_selection": "rust_wasm",
            "engine_provenance": prov,
        },
        config_only=True,
    )
    restored_cfg = load_optimal_control_ctrlab(raw_cfg)
    assert restored_cfg["engine_selection"] == "rust_wasm"
    assert "engine_provenance" not in restored_cfg

    # Meshless .ctrlab roundtrip and engine-independent critic identity
    p_mesh = meshless_example()
    p_mesh["training_method"] = "harmonic_vi"
    p_mesh["critic_hidden_layers"] = [4]
    p_mesh["actor_hidden_layers"] = [4]
    problem = MeshlessProblem.from_dict(p_mesh)
    critic_raw = {
        "weights": [
            [[0.1, -0.1, 0.2, -0.2] for _ in range(len(problem.states))],
            [[0.1], [-0.1], [0.2], [-0.2]],
        ],
        "biases": [[0.0, 0.0, 0.0, 0.0], [0.0]],
    }
    snap = build_critic_snapshot(problem, critic_raw)
    # Validating critic snapshot does not depend on engine_selection
    assert validate_refit_critic(problem, snap) == snap["critic"]

    raw_mesh = export_meshless_ctrlab(
        {
            "problem": p_mesh,
            "engine_selection": "rust_wasm",
            "engine_provenance": prov,
        }
    )
    restored_mesh = load_meshless_ctrlab(raw_mesh)
    assert restored_mesh["engine_selection"] == "rust_wasm"
    assert restored_mesh["engine_provenance"] == prov
    assert (
        validate_refit_critic(MeshlessProblem.from_dict(restored_mesh["problem"]), snap)
        == snap["critic"]
    )
