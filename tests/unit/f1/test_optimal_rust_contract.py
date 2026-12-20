"""Unit tests for WP-V2-P13-02-F1-CONTRACT versioned Rust/WASM IR and capabilities."""

from __future__ import annotations

import copy

import pytest

from control_lab.core.optimal_rust_contract import (
    CONTRACT_VERSION,
    ENGINE_ABI_VERSION,
    MAX_NODES,
    MAX_OUTPUTS,
    MAX_SYMBOLS,
    compile_expression_graph,
    engine_capabilities,
    validate_expression_graph,
)
from control_lab.diagnostics import ResourceLimitError, ValidationError
from control_lab.fuzzy.symbolic_qlpv import parse_expression
from control_lab.io.meshless import export_meshless_ctrlab, load_meshless_ctrlab
from tests.unit.f1.test_meshless_contract import example


def test_compile_and_validate_expression_graph_preserves_topology_and_digest():
    exprs = [
        parse_expression("sin(x0*x1) + exp(u)"),
        parse_expression("cos(x0*x1) + abs(u) - 0.5*x1"),
    ]
    ir = compile_expression_graph(exprs, ("x0", "x1", "u"))
    assert ir["version"] == CONTRACT_VERSION
    assert ir["symbols"] == ["x0", "x1", "u"]
    assert len(ir["outputs"]) == 2
    assert validate_expression_graph(ir) == ir

    # Shared subexpression x0*x1 must be deduplicated in the DAG.
    mul_nodes = [n for n in ir["nodes"] if n["op"] == "*"]
    assert len(mul_nodes) == 2  # x0*x1 and 0.5*x1


def test_validate_rejects_invalid_opcode_cycles_nan_tampering_and_size_overflow():
    ir = compile_expression_graph([parse_expression("x0 + u")], ("x0", "u"))

    bad_version = {**ir, "version": "optimal-rust-ir/9.9"}
    with pytest.raises(ValidationError):
        validate_expression_graph(bad_version)

    bad_opcode = copy.deepcopy(ir)
    bad_opcode["nodes"][0]["op"] = "eval_shell"
    with pytest.raises(ValidationError):
        validate_expression_graph(bad_opcode)

    # Cycle / forward reference (node 2 referencing itself)
    cyclic = copy.deepcopy(ir)
    cyclic["nodes"][2]["a"] = 2
    cyclic.pop("ir_sha256")
    with pytest.raises(ValidationError):
        validate_expression_graph(cyclic)

    # NaN constant
    nan_ir = copy.deepcopy(ir)
    nan_ir["nodes"][0]["c"] = float("nan")
    nan_ir.pop("ir_sha256")
    with pytest.raises(ValidationError):
        validate_expression_graph(nan_ir)

    # Digest mismatch
    tampered = copy.deepcopy(ir)
    tampered["ir_sha256"] = "0" * 64
    with pytest.raises(ValidationError):
        validate_expression_graph(tampered)

    # Size overflows rejected before allocation
    with pytest.raises(ResourceLimitError):
        validate_expression_graph(
            {
                "version": CONTRACT_VERSION,
                "symbols": [f"s{i}" for i in range(MAX_SYMBOLS + 1)],
                "nodes": ir["nodes"],
                "outputs": ir["outputs"],
            }
        )
    with pytest.raises(ResourceLimitError):
        validate_expression_graph(
            {
                "version": CONTRACT_VERSION,
                "symbols": ["x0"],
                "nodes": [{"op": "const", "opcode": 0, "a": -1, "b": -1, "c": 1.0, "active": False}]
                * (MAX_NODES + 1),
                "outputs": [0],
            }
        )
    with pytest.raises(ResourceLimitError):
        validate_expression_graph(
            {
                "version": CONTRACT_VERSION,
                "symbols": ["x0"],
                "nodes": [
                    {"op": "const", "opcode": 0, "a": -1, "b": -1, "c": 1.0, "active": False}
                ],
                "outputs": [0] * (MAX_OUTPUTS + 1),
            }
        )


def test_engine_capabilities_and_legacy_ctrlab_roundtrip():
    py_default = engine_capabilities()
    assert py_default["engine_requested"] == "python"
    assert py_default["engine_effective"] == "python"
    assert py_default["engine_abi_version"] == ENGINE_ABI_VERSION

    fallback = engine_capabilities(requested="rust_wasm", wasm_available=False)
    assert fallback["engine_effective"] == "python"
    assert fallback["fallback_reason"] == "wasm_unavailable"

    active = engine_capabilities(requested="rust_wasm", wasm_available=True)
    assert active["engine_effective"] == "rust_wasm"
    assert active["fallback_reason"] is None

    with pytest.raises(ValidationError):
        engine_capabilities(requested="unknown_engine")

    # Legacy .ctrlab project roundtrips without any WASM artifacts.
    legacy = example()
    restored = load_meshless_ctrlab(export_meshless_ctrlab({"problem": legacy}))
    assert restored["snapshot"] is None
    assert restored["diagnostic"]["status"] == "pending"
