import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { OptimalWasmRuntime, type ExpressionGraphIr } from "../../../web/worker/optimal_wasm_runtime.ts";
import { openMeshlessWasmBridge } from "../../../web/worker/meshless_wasm.ts";

const bytes = readFileSync(new URL("../../../control_lab/optimization/optimal_control/rust/target/wasm32-unknown-unknown/release/optimal_control_rust.wasm", import.meta.url).pathname);
const graph: ExpressionGraphIr = {
  version: "optimal-rust-ir/1.0",
  symbols: ["a", "b", "c", "d", "e", "f", "u"],
  nodes: [{ op: "symbol", opcode: 1, a: 6, b: -1, c: 0, active: true }],
  outputs: [0, 0, 0, 0, 0, 0],
};
const fill = (n: number, v: number) => new Float64Array(n).fill(v);

test("actual Wasm meshless chunks, VI and VJP, reused graph and buffer releases", async () => {
  const runtime = new OptimalWasmRuntime();
  assert.equal((await runtime.load({ wasmBytes: bytes })).wasm_available, true);
  const signal = { aborted: false };
  const bridge = openMeshlessWasmBridge(runtime, { signal });
  let borrowed = 0, released = 0;
  const proxy = (data: Float64Array) => ({ getBuffer() {
    borrowed++;
    return { data, offset: 0, release() { released++; } };
  } });
  try {
    assert.throws(() => bridge.configure(JSON.stringify([graph, null]), 7, 1), /VALIDATION_ERROR/);
    bridge.configure(JSON.stringify([graph, null]), 6, 1);
    assert.throws(() => bridge.configure(JSON.stringify([graph, null]), 6, 1), /VALIDATION_ERROR/);
    const n = 257;
    const x = fill(n * 6, 0.25), u = fill(n, 0.5);
    const y = fill(n * 6, NaN), g = fill(n, NaN), ok = fill(n, NaN);
    const t = fill(n, NaN);
    bridge.run(false, 0.125, 2, ...[x,u,fill(6,-1),fill(6,1),fill(6,-0.1),fill(6,0.1),y,g,ok,t].map(proxy));
    assert.deepEqual(y, fill(n * 6, 0.3125));
    assert.deepEqual(g, fill(n, 0.125));
    assert.deepEqual(ok, fill(n, 1));
    assert.deepEqual(t, fill(n, 0));
    const dx = fill(n * 6, NaN), du = fill(n, NaN);
    bridge.run(true, 0.125, 2, ...[x,u,fill(n*6,1),fill(n,1),y,g,dx,du,ok].map(proxy));
    assert.deepEqual(dx, fill(n * 6, 1));
    assert.ok(du.every(v => Math.abs(v - 0.75) < 1e-14));
    assert.equal(runtime.getOperationCounts().wasm_vi_batches, 2);
    assert.equal(runtime.getOperationCounts().wasm_actor_vjp_calls, 2);
    signal.aborted = true;
    assert.throws(() => bridge.run(true, 0.125, 2, ...[x,u,fill(n*6,1),fill(n,1),y,g,dx,du,ok].map(proxy)), /CANCELLED/);
    assert.equal(borrowed, released);
  } finally { bridge.close(); bridge.close(); runtime.dispose(); }
});
