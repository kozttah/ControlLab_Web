import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { openScientificWasmBridge,type ScientificExports } from "../../../web/worker/scientific_wasm.ts";
const binary = fileURLToPath(new URL("../../../control_lab/optimization/optimal_control/rust/target/wasm32-unknown-unknown/release/optimal_control_rust.wasm",import.meta.url));
test("scientific ABI: row masks, stage values, growth, cancellation and independent symbols",async()=>{
  const ex=(await WebAssembly.instantiate(new Uint8Array(readFileSync(binary)),{})).instance.exports as unknown as ScientificExports;
  let cancelled=false, released=0;
  const bridge=openScientificWasmBridge(ex,()=>{if(cancelled)throw Error("CANCELLED");});
  const p=(data:Float64Array|Int32Array)=>({getBuffer:()=>({data,offset:0,release(){released++;}})});
  const wire=(action:boolean)=>JSON.stringify({version:"optimal-rust-ir/1.0",symbols:["x","u"],
    nodes:[{op:action?"symbol":"const",opcode:action?1:0,a:action?1:-1,b:-1,c:0,active:true}],outputs:[0]});
  const y=new Float64Array(2), stage=new Float64Array(8), status=new Int32Array(2);
  const args=[Float64Array.of(-1,1,-1,1),Float64Array.of(.25,.99),Float64Array.of(-.5,.5),
    Float64Array.of(.5,.5),y,stage,status].map(p);
  bridge.sim(wire(true),0,1,1,2,1,...args);
  assert.deepEqual([...status],[0,1]);
  assert.equal(y[0],0);
  assert.deepEqual([...stage.slice(0,4)],[.25,.125,.125,0]);
  ex.memory.grow(1);
  bridge.sim(wire(false),0,1,1,2,1,...args);
  assert.deepEqual([...status],[0,0]);
  assert.deepEqual([...y],[.25,.99]);
  assert.equal(released,14);
  assert.equal(bridge.counts().sim.rows,4);
  assert.equal(bridge.counts().sim.ok_rows,3);
  assert.equal(bridge.counts().sim.bytes_out,176);
  const beforeReject = bridge.counts();
  assert.throws(()=>bridge.sim(JSON.stringify({nodes:[],symbols:["x","u"],outputs:[0]}),0,1,1,2,1,...args),
    /WASM_SCIENTIFIC_GEOMETRY/);
  assert.deepEqual(bridge.counts(),beforeReject);
  assert.equal(released,14);
  bridge.sim(wire(false),0,1,1,2,1,...args);
  assert.deepEqual([...y],[.25,.99]);
  cancelled=true;
  assert.throws(()=>bridge.sim(wire(true),0,1,1,2,1,...args),/CANCELLED/);
  assert.equal(bridge.counts().sim.calls,3);
  bridge.close();
  const onlyTerminal=openScientificWasmBridge({...ex,cl_sim_rk4_batch_v1:undefined},()=>{});
  assert.equal(onlyTerminal.available("sim"),false);
  assert.equal(onlyTerminal.available("terminal"),true);
  const meta=new Float64Array(8),actions=new Float64Array(2),dx=new Float64Array(2);
  onlyTerminal.terminal(1,1,1,2,true,.25,...[Float64Array.of(.25,.5),Float64Array.of(0),
    Float64Array.of(0),Int32Array.of(0),Float64Array.of(1),Float64Array.of(2),
    Float64Array.of(-1),Float64Array.of(1),meta,actions,dx].map(p));
  assert.deepEqual([...actions],[-.5,-1]);
  assert.equal(onlyTerminal.counts().terminal.calls,1);
  assert.equal(onlyTerminal.counts().sim.calls,0);
  onlyTerminal.close();
  const onlySim=openScientificWasmBridge({...ex,cl_terminal_lqr_batch:undefined},()=>{});
  assert.equal(onlySim.available("sim"),true);
  assert.equal(onlySim.available("terminal"),false);
  assert.equal(onlySim.counts().sim.calls,0);
  onlySim.close();
});

test("missing actor adjoint keeps private forward batches without changing legacy admission",async()=>{
  const {OptimalWasmRuntime}=await import("../../../web/worker/optimal_wasm_runtime.ts");
  const {openMeshlessWasmBridge}=await import("../../../web/worker/meshless_wasm.ts");
  const runtime=new OptimalWasmRuntime();
  assert.ok((await runtime.load({wasmBytes:new Uint8Array(readFileSync(binary)),instantiateImpl:async bytes=>{
    const instance=await WebAssembly.instantiate(bytes,{});
    return {...instance,instance:{exports:{...instance.instance.exports,cl_actor_rk4_vjp_batch:undefined}}} as unknown as typeof instance;
  }})).wasm_available);
  const opts={taskId:"partial-test"};
  runtime.beginTask(opts.taskId);
  try {
    assert.equal(runtime.hasMeshlessBatch(),false);
    assert.throws(()=>openMeshlessWasmBridge(runtime,opts),/WASM_ACTOR_BATCH_UNAVAILABLE/);
    const forward=openMeshlessWasmBridge(runtime,opts,false);
    try {
      assert.equal(forward.available("vjp"),false);
      assert.equal(forward.available("forward"),true);
    } finally { forward.close(); }
  } finally { runtime.endTask(opts.taskId); runtime.dispose(); }
});
