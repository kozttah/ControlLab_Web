import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { openGridWasmBridge } from "../../../web/worker/grid_wasm.ts";
import { OptimalWasmRuntime } from "../../../web/worker/optimal_wasm_runtime.ts";

const path = new URL("../../../control_lab/optimization/optimal_control/rust/target/wasm32-unknown-unknown/release/optimal_control_rust.wasm", import.meta.url);
const graph = { version: "optimal-rust-ir/1.0", symbols: ["x","u"], nodes: [
  { op:"symbol", opcode:1, a:1, b:-1, c:0, active:true },
], outputs:[0] };
const dims = [1,1,0.5] as const;

test("WP04 active-only uniform transport and Howard call real ABI with global stencil ids", async () => {
  const rt = new OptimalWasmRuntime();
  const report = await rt.load({ wasmBytes: new Uint8Array(readFileSync(fileURLToPath(path))) });
  assert.ok(report.wasm_available);
  let released = 0;
  const p = (data: Int32Array | Float64Array) => ({
    getBuffer: () => ({ data, offset:0, release() { released++; } }),
  });
  const signal = { aborted:false };
  const bridge = openGridWasmBridge(rt, { taskId:"uniform", signal });
  rt.beginTask("uniform");
  const adm = new Int32Array(12), cost = new Float64Array(12),
    ids = new Int32Array(24), w = new Float64Array(24);
  const args = [new Int32Array([5]), new Float64Array([-1]), new Float64Array([1]),
    new Float64Array([-1,-.5,.5,1]), new Float64Array([-1,0,1]), adm,cost,ids,w].map(p);
  assert.equal(bridge.transport(JSON.stringify([graph,null]), ...dims, ...args), 0);
  assert.equal(released, 9);
  assert.ok(ids.includes(4), "active-only rows must preserve global indices");
  const expand = <T extends Int32Array | Float64Array>(compact:T, full:T, stride:number):T => {
    full.set(compact.subarray(0, 2*stride));
    full.set(compact.subarray(2*stride), 3*stride);
    return full;
  };
  const values = new Float64Array(5), policy = new Int32Array(5);
  const meta = JSON.parse(bridge.howard(5,3,2,1e-8,64,2000,false,...[
    new Int32Array([0,0,1,0,0]), new Float64Array(5), expand(adm,new Int32Array(15),3),
    expand(cost,new Float64Array(15),3), expand(ids,new Int32Array(30),6),
    expand(w,new Float64Array(30),6), new Float64Array(1), values,policy,
  ].map(p)));
  assert.equal(meta.status, "converged");
  [0.5,1/3,0,1/3,0.5].forEach((expected,i) => assert.ok(Math.abs(values[i]-expected)<1e-8));
  assert.deepEqual([policy[0],policy[1],policy[3],policy[4]],[2,2,0,0]);
  assert.equal(released, 18);
  assert.equal(rt.getOperationCounts().wasm_transport_tables, 1);
  assert.equal(rt.getOperationCounts().wasm_howard_solves, 1);
  assert.deepEqual(bridge.copyCounts(), {
    transportInputBytes: 76, transportOutputBytes: 432,
    howardInputBytes: 600, howardOutputBytes: 60,
  });
  const invalid = { ...graph, nodes: [
    { op:"symbol", opcode:1, a:0, b:-1, c:0, active:true },
    { op:"log", opcode:19, a:0, b:-1, c:0, active:true },
  ], outputs:[1] };
  assert.throws(() => bridge.transport(JSON.stringify([invalid,null]), ...dims, ...args), /WASM_TRANSPORT_ERROR_-2/);
  assert.equal(rt.getOperationCounts().wasm_transport_tables, 1);
  assert.equal(released, 27);
  signal.aborted = true;
  assert.throws(() => bridge.transport(JSON.stringify([graph,null]), ...dims, ...args), /CANCELLED/);
  assert.equal(released, 36);
  rt.endTask("uniform");
  rt.dispose();
});

test("Howard receives quadratic LQR successor values, including NaN sentinels", async () => {
  const rt = new OptimalWasmRuntime();
  assert.ok((await rt.load({ wasmBytes: new Uint8Array(readFileSync(fileURLToPath(path))) })).wasm_available);
  rt.beginTask("point-successor");
  const bridge = openGridWasmBridge(rt, { taskId: "point-successor" });
  const p = (data: Int32Array | Float64Array) => ({
    getBuffer: () => ({ data, offset: 0, release() {} }),
  });
  try {
    const value = new Float64Array(2), policy = new Int32Array(2);
    const meta = JSON.parse(bridge.howard(2, 1, 1, 1e-8, 64, 2000, false, ...[
      new Int32Array([1, 0]), new Float64Array([0, 0]), new Int32Array([0, 1]),
      new Float64Array([0, .25]), new Int32Array([0, 0]), new Float64Array([0, 0]),
      new Float64Array(1), value, policy, new Float64Array([NaN, .2]),
    ].map(p)));
    assert.equal(meta.status, "converged");
    assert.deepEqual([...policy], [-1, 0]);
    assert.ok(Math.abs(value[1] - 1/3) < 1e-8);
    assert.deepEqual(bridge.copyCounts(), {
      transportInputBytes: 0, transportOutputBytes: 0, howardInputBytes: 88, howardOutputBytes: 24,
    });
  } finally {
    rt.endTask("point-successor");
    rt.dispose();
  }
});
