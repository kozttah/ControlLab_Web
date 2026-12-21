import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { openGridWasmBridge } from "../../../web/worker/grid_wasm.ts";
import { OptimalWasmRuntime } from "../../../web/worker/optimal_wasm_runtime.ts";

const wasm = fileURLToPath(new URL("../../../control_lab/optimization/optimal_control/rust/target/wasm32-unknown-unknown/release/optimal_control_rust.wasm", import.meta.url));
const node = (op: string, opcode: number, a: number, b = -1, c = 0) => ({ op,opcode,a,b,c,active:true });
const ir = (nodes: ReturnType<typeof node>[], output: number) => JSON.stringify([{
  version:"optimal-rust-ir/1.0", symbols:["x","u"], nodes, outputs:[output],
},null]);

test("adaptive advance real Wasm: endpoints, copy bytes, Picard, -2 and release", async () => {
  const runtime = new OptimalWasmRuntime();
  assert.ok((await runtime.load({wasmBytes:new Uint8Array(readFileSync(wasm))})).wasm_available);
  assert.ok(runtime.hasAdaptiveAdvance());
  let released = 0;
  const borrow = (data: Float64Array | Int32Array) => ({
    getBuffer: () => ({data,offset:0,release() { released++; }}),
  });
  const signal = {aborted:false};
  runtime.beginTask("adaptive");
  try {
    const bridge = openGridWasmBridge(runtime,{taskId:"adaptive",signal});
    const adm = new Int32Array(2), costs = new Float64Array(2), next = new Float64Array(2);
    const args = [new Float64Array([-1]),new Float64Array([1]),new Float64Array([.05,-.05]),
      new Float64Array([.5]),adm,costs,next].map(borrow);
    const linear = ir([node("symbol",1,1)],0);
    assert.equal(bridge.advance(linear,1,1,.2,...args),0);
    assert.deepEqual(Array.from(adm),[1,1]);
    assert.ok(Math.abs(next[0]-.15)<1e-12 && Math.abs(next[1]-.05)<1e-12);
    const oscillatory = ir([node("symbol",1,0),node("const",0,-1,-1,-2),node("*",6,0,1)],2);
    assert.equal(bridge.advance(oscillatory,1,1,1,...args),2);
    const invalid = ir([node("symbol",1,0),node("log",19,0)],1);
    assert.throws(() => bridge.advance(invalid,1,1,.2,...args),/WASM_TRANSPORT_ERROR_-2/);
    assert.deepEqual(JSON.parse(bridge.adaptiveCopyCounts()),{
      advance_input_bytes:80,advance_output_bytes:80,howard_warm_starts:0,howard_input_bytes:0,howard_output_bytes:0,
    });
    signal.aborted=true;
    assert.throws(() => bridge.advance(linear,1,1,.2,...args),/CANCELLED/);
    assert.equal(released,28);
  } finally {
    runtime.endTask("adaptive");
    runtime.dispose();
  }
});

test("adaptive progress preserves only safe named observed counters", async () => {
  const { parseOptimalControlProgress } = await import("../../../web/bridge/protocol/optimal_control.ts");
  const row = parseOptimalControlProgress({
    kind:"adaptive",level:1,nodes:64,cells:102,sampled_defect:.1,mean_value:.5,elapsed_seconds:1,
    wasm_copies:{advance_input_bytes:85,howard_warm_starts:1,howard_output_bytes:-2,untrusted:999},
    operation_counts:{rust_advance_calls:14,rust_howard_solves:1,python_howard_solves:Infinity},
  });
  assert.equal(row?.kind,"adaptive");
  if (!row || row.kind!=="adaptive") assert.fail("adaptive report was dropped");
  assert.deepEqual(row.wasm_copies,{advance_input_bytes:85,howard_warm_starts:1});
  assert.deepEqual(row.operation_counts,{rust_advance_calls:14,rust_howard_solves:1});
});
