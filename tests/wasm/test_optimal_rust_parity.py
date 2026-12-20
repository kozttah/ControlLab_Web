"""Phase 13 F9 real-browser WebAssembly parity & corrupted-payload audit."""

from __future__ import annotations

import base64
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from control_lab.core.optimal_rust_contract import (
    compile_expression_graph,
    validate_expression_graph,
)
from control_lab.diagnostics import ValidationError
from control_lab.fuzzy.symbolic_qlpv import parse_expression
from control_lab.optimization.optimal_control.reverse_gpi_tape import ReverseTape
from tests.oracles.test_optimal_rust_reference import RUST_PARITY_TOLERANCES

ROOT = Path(__file__).resolve().parents[2]
RUST_MANIFEST = ROOT / "control_lab" / "optimization" / "optimal_control" / "rust" / "Cargo.toml"
WASM_PATH = (
    ROOT
    / "control_lab"
    / "optimization"
    / "optimal_control"
    / "rust"
    / "target"
    / "wasm32-unknown-unknown"
    / "release"
    / "optimal_control_rust.wasm"
)


DIST_WASM_PATH = ROOT / "web" / "dist" / "wasm" / "optimal_control_rust.wasm"


def _ensure_wasm_bytes() -> bytes:
    if DIST_WASM_PATH.is_file():
        return DIST_WASM_PATH.read_bytes()
    if not WASM_PATH.exists() and shutil.which("cargo"):
        subprocess.run(
            [
                "cargo",
                "build",
                "--locked",
                "--release",
                "--target",
                "wasm32-unknown-unknown",
                "--manifest-path",
                str(RUST_MANIFEST),
            ],
            check=True,
        )
    assert WASM_PATH.is_file(), f"Missing compiled WASM artifact at {DIST_WASM_PATH} or {WASM_PATH}"
    return WASM_PATH.read_bytes()


def test_browser_wasm_matches_python_on_unseen_runtime_plant_and_rejects_corrupt_ir():
    # Unseen runtime plant outside gallery presets: coupled nonlinear 3-state, 2-input ODE.
    symbols = ("x0", "x1", "x2", "u0", "u1")
    exprs = [
        parse_expression("-0.7*x0 + sin(x1*x2) + 0.5*u0"),
        parse_expression("-0.4*x1 + cos(x0) - 0.3*x2 + u1"),
        parse_expression("0.25*tanh(x0 - x1) + sinc_rad(x2) + 0.2*u0*u1"),
    ]
    ir = compile_expression_graph(exprs, symbols)
    py_tape = ReverseTape(exprs, symbols)

    # Corrupted payload must fail closed before WASM invocation.
    corrupt = {**ir, "ir_sha256": "f" * 64}
    with pytest.raises(ValidationError):
        validate_expression_graph(corrupt)

    wasm_bytes = _ensure_wasm_bytes()

    rng = np.random.default_rng(13)
    pts = rng.uniform(-0.8, 0.8, size=(6, 5))
    cot = rng.uniform(-1.0, 1.0, size=(6, 3))
    py_val, py_vjp = py_tape.value_and_vjp(pts, cot)

    from playwright.sync_api import sync_playwright

    wasm_b64 = base64.b64encode(wasm_bytes).decode("ascii")
    payload = {
        "wasm_b64": wasm_b64,
        "num_symbols": len(symbols),
        "opcodes": [n["opcode"] for n in ir["nodes"]],
        "a": [n["a"] for n in ir["nodes"]],
        "b": [n["b"] for n in ir["nodes"]],
        "c": [n["c"] for n in ir["nodes"]],
        "active": [1 if n["active"] else 0 for n in ir["nodes"]],
        "outputs": ir["outputs"],
        "xy": pts.ravel().tolist(),
        "cot": cot.ravel().tolist(),
        "n_rows": len(pts),
    }

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            res = page.evaluate(
                """async (p) => {
                    const bin = Uint8Array.from(atob(p.wasm_b64), c => c.charCodeAt(0));
                    const { instance } = await WebAssembly.instantiate(bin, {});
                    const ex = instance.exports;
                    const abi = ex.cl_abi_version();
                    const nNodes = p.opcodes.length;
                    const nOut = p.outputs.length;
                    const opPtr = ex.cl_alloc_i32(nNodes);
                    const aPtr = ex.cl_alloc_i32(nNodes);
                    const bPtr = ex.cl_alloc_i32(nNodes);
                    const cPtr = ex.cl_alloc_f64(nNodes);
                    const actPtr = ex.cl_alloc_i32(nNodes);
                    const outIdxPtr = ex.cl_alloc_i32(nOut);
                    const xyPtr = ex.cl_alloc_f64(p.xy.length);
                    const cotPtr = ex.cl_alloc_f64(p.cot.length);
                    const resPtr = ex.cl_alloc_f64(p.n_rows * nOut);
                    const dxPtr = ex.cl_alloc_f64(p.xy.length);
                    try {
                        const i32 = () => new Int32Array(ex.memory.buffer);
                        const f64 = () => new Float64Array(ex.memory.buffer);
                        i32().set(p.opcodes, opPtr >> 2);
                        i32().set(p.a, aPtr >> 2);
                        i32().set(p.b, bPtr >> 2);
                        f64().set(p.c, cPtr >> 3);
                        i32().set(p.active, actPtr >> 2);
                        i32().set(p.outputs, outIdxPtr >> 2);
                        f64().set(p.xy, xyPtr >> 3);
                        f64().set(p.cot, cotPtr >> 3);
                        const rc = ex.cl_tape_eval_vjp(
                            p.num_symbols, nNodes, nOut, p.n_rows,
                            opPtr, aPtr, bPtr, cPtr, actPtr, outIdxPtr,
                            xyPtr, cotPtr, resPtr, dxPtr
                        );
                        const mem = f64();
                        return {
                            abi,
                            rc,
                            values: Array.from(mem.subarray(resPtr >> 3, (resPtr >> 3) + p.n_rows * nOut)),
                            vjp: Array.from(mem.subarray(dxPtr >> 3, (dxPtr >> 3) + p.xy.length)),
                        };
                    } finally {
                        ex.cl_free_f64(dxPtr, p.xy.length);
                        ex.cl_free_f64(resPtr, p.n_rows * nOut);
                        ex.cl_free_f64(cotPtr, p.cot.length);
                        ex.cl_free_f64(xyPtr, p.xy.length);
                        ex.cl_free_i32(outIdxPtr, nOut);
                        ex.cl_free_i32(actPtr, nNodes);
                        ex.cl_free_f64(cPtr, nNodes);
                        ex.cl_free_i32(bPtr, nNodes);
                        ex.cl_free_i32(aPtr, nNodes);
                        ex.cl_free_i32(opPtr, nNodes);
                    }
                }""",
                payload,
            )
        finally:
            browser.close()

    assert res["abi"] == 1
    assert res["rc"] == 0
    wasm_val = np.asarray(res["values"], dtype=float).reshape(py_val.shape)
    wasm_vjp = np.asarray(res["vjp"], dtype=float).reshape(py_vjp.shape)
    np.testing.assert_allclose(
        wasm_val, py_val, atol=RUST_PARITY_TOLERANCES["tape_value_abs"], rtol=0
    )
    np.testing.assert_allclose(
        wasm_vjp,
        py_vjp,
        atol=RUST_PARITY_TOLERANCES["tape_vjp_abs"],
        rtol=RUST_PARITY_TOLERANCES["tape_vjp_rel"],
    )
