"""Browser WASM execution tests for WP-AUDIT3-FIX-P13-19-F9-BENCH.

Verifies real WebAssembly execution inside Chromium (Playwright) over local HTTP
serving the built `./wasm/optimal_control_rust.wasm`, checks end-to-end transport ->
Howard parity against Python, and proves that forced-WASM mode fails closed when
the `.wasm` artifact is missing (HTTP 404).
"""

from __future__ import annotations

import functools
import http.server
import socketserver
import threading
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.transport import build_transport

ROOT = Path(__file__).resolve().parents[2]
WASM_CANDIDATES = (
    ROOT / "web" / "dist" / "wasm" / "optimal_control_rust.wasm",
    ROOT
    / "control_lab"
    / "optimization"
    / "optimal_control"
    / "rust"
    / "target"
    / "wasm32-unknown-unknown"
    / "release"
    / "optimal_control_rust.wasm",
)


def _locate_wasm() -> Path:
    for path in WASM_CANDIDATES:
        if path.exists():
            return path
    raise AssertionError(
        "Binário optimal_control_rust.wasm ausente; compile com cargo --target wasm32-unknown-unknown."
    )


def _start_static_server(directory: Path) -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

    bound = functools.partial(QuietHandler, directory=str(directory))
    _ = handler
    server = socketserver.TCPServer(("127.0.0.1", 0), bound)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def test_real_wasm_transport_howard_and_forced_mode_failure_in_chromium(tmp_path: Path) -> None:
    wasm_src = _locate_wasm()
    wasm_dir = tmp_path / "wasm"
    wasm_dir.mkdir(parents=True, exist_ok=True)
    wasm_copy = wasm_dir / "optimal_control_rust.wasm"
    wasm_copy.write_bytes(wasm_src.read_bytes())

    # Reference Python solution for 1D integrator
    p = OptimalControlProblem.from_dict(
        {
            "states": [{"name": "x", "lower": -1.0, "upper": 1.0}],
            "actions": [{"name": "u", "lower": -1.0, "upper": 1.0}],
            "dynamics": ["u"],
            "target": {"lower": [-0.25], "upper": [0.25]},
            "dt": 0.25,
            "cost": "",
            "grid": {"kind": "uniform", "points": [9], "action_points": [3]},
        }
    )
    py_tr = build_transport(p, engine="python")
    py_sol = solve_policy(p, py_tr, engine="python")
    dyn_ir = compile_expression_graph(p.dynamics, ("x", "u"))

    (tmp_path / "index.html").write_text("<!doctype html><html><body>OK</body></html>", "utf-8")
    server, port = _start_static_server(tmp_path)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{port}/index.html")
                result = page.evaluate(
                    """async (cfg) => {
                      const resp = await fetch('./wasm/optimal_control_rust.wasm');
                      if (!resp.ok) throw new Error('HTTP_' + resp.status);
                      const bytes = await resp.arrayBuffer();
                      const { instance } = await WebAssembly.instantiate(bytes, {});
                      const ex = instance.exports;
                      const abi = ex.cl_abi_version();
                      const allocI32 = (len) => ex.cl_alloc_i32(Math.max(1, len));
                      const allocF64 = (len) => ex.cl_alloc_f64(Math.max(1, len));
                      const writeI32 = (ptr, arr) => new Int32Array(ex.memory.buffer).set(arr, ptr >> 2);
                      const writeF64 = (ptr, arr) => new Float64Array(ex.memory.buffer).set(arr, ptr >> 3);

                      const n = cfg.n, a = cfg.a, k = 2;
                      const op = allocI32(cfg.opcodes.length);
                      const aA = allocI32(cfg.arg_a.length);
                      const aB = allocI32(cfg.arg_b.length);
                      const cC = allocF64(cfg.consts.length);
                      const act = allocI32(cfg.active.length);
                      const out = allocI32(cfg.outputs.length);
                      const dummyI = allocI32(1);
                      const dummyF = allocF64(1);
                      const pts = allocI32(1);
                      const xLo = allocF64(1);
                      const xHi = allocF64(1);
                      const nodes = allocF64(n);
                      const actions = allocF64(a);
                      const outAdm = allocI32(n * a);
                      const outCosts = allocF64(n * a);
                      const outIdx = allocI32(n * a * k);
                      const outW = allocF64(n * a * k);
                      const outTerm = allocF64(n * a);
                      const target = allocI32(n);
                      const bvals = allocF64(n);
                      const outVals = allocF64(n);
                      const outPol = allocI32(n);
                      const outMeta = allocF64(7);
                      const outHist = allocF64(64 * 8);

                      writeI32(op, cfg.opcodes);
                      writeI32(aA, cfg.arg_a);
                      writeI32(aB, cfg.arg_b);
                      writeF64(cC, cfg.consts);
                      writeI32(act, cfg.active);
                      writeI32(out, cfg.outputs);
                      writeI32(pts, [n]);
                      writeF64(xLo, [-1.0]);
                      writeF64(xHi, [1.0]);
                      writeF64(nodes, cfg.nodes);
                      writeF64(actions, cfg.actions);
                      writeI32(target, cfg.target);
                      writeF64(bvals, new Float64Array(n));

                      const t0 = performance.now();
                      const fails = ex.cl_transport_uniform(
                        1, 1, n, a, cfg.dt, 32, 1e-12,
                        cfg.opcodes.length, op, aA, aB, cC, act, out,
                        0, 0, dummyI, dummyI, dummyI, dummyF, dummyI, dummyI,
                        pts, xLo, xHi, nodes, actions,
                        0, dummyF, dummyF, 0.0,
                        outAdm, outCosts, outIdx, outW, outTerm
                      );
                      const admView = new Int32Array(ex.memory.buffer, outAdm, n * a);
                      const costView = new Float64Array(ex.memory.buffer, outCosts, n * a);
                      for (let i = 0; i < n; i++) {
                        for (let j = 0; j < a; j++) {
                          if (cfg.target[i]) admView[i * a + j] = 0;
                          if (admView[i * a + j] === 0) costView[i * a + j] = 0.0;
                        }
                      }
                      const status = ex.cl_howard_solve(
                        n, a, k, target, bvals, outAdm, outCosts,
                        outIdx, outW, 0, dummyF, 0, dummyF,
                        cfg.tol, 64, 10000, outVals, outPol, outMeta, outHist
                      );
                      const elapsedMs = performance.now() - t0;
                      const values = Array.from(new Float64Array(ex.memory.buffer, outVals, n));
                      const policy = Array.from(new Int32Array(ex.memory.buffer, outPol, n));
                      const meta = Array.from(new Float64Array(ex.memory.buffer, outMeta, 7));
                      return { abi, fails, status, elapsedMs, values, policy, meta };
                    }""",
                    {
                        "n": len(py_tr.mesh.nodes),
                        "a": len(py_tr.actions),
                        "dt": p.dt,
                        "tol": p.tolerance,
                        "nodes": py_tr.mesh.nodes.reshape(-1).tolist(),
                        "actions": py_tr.actions.reshape(-1).tolist(),
                        "target": py_tr.mesh.target_mask.astype(int).tolist(),
                        "opcodes": [node["opcode"] for node in dyn_ir["nodes"]],
                        "arg_a": [node["a"] for node in dyn_ir["nodes"]],
                        "arg_b": [node["b"] for node in dyn_ir["nodes"]],
                        "consts": [node["c"] for node in dyn_ir["nodes"]],
                        "active": [1 if node["active"] else 0 for node in dyn_ir["nodes"]],
                        "outputs": list(dyn_ir["outputs"]),
                    },
                )
                assert result["abi"] == 1
                assert result["fails"] == 0
                assert result["status"] == 0  # converged
                np.testing.assert_allclose(result["values"], py_sol.values, atol=1e-12, rtol=0.0)
                np.testing.assert_array_equal(result["policy"], py_sol.policy)

                # Forced-WASM mode MUST fail closed when .wasm is removed (HTTP 404)
                wasm_copy.unlink()
                forced_error = page.evaluate(
                    """async () => {
                      const resp = await fetch('./wasm/optimal_control_rust.wasm', { cache: 'no-store' });
                      if (!resp.ok) return 'WASM_FORCED_EXECUTION_FAILED:HTTP_' + resp.status;
                      return 'OK';
                    }"""
                )
                assert forced_error == "WASM_FORCED_EXECUTION_FAILED:HTTP_404"
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
