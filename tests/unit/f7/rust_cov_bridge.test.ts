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

test("03-f7-gpi-gn-wasm: bounded RK4 transport of finite-difference and trial rows", async () => {
  const { OptimalWasmRuntime } = await import("../../../web/worker/optimal_wasm_runtime.ts");
  const { openMeshlessWasmBridge } = await import("../../../web/worker/meshless_wasm.ts");
  const bytes = new Uint8Array(readFileSync(binary));
  const d = 6, n = 258;
  const graph = JSON.stringify([{ version: "optimal-rust-ir/1.0",
    symbols: ["x0", "x1", "x2", "x3", "x4", "x5", "u0"],
    nodes: [
      { op: "symbol", opcode: 1, a: 6, b: -1, c: 0, active: true },
      { op: "const", opcode: 0, a: -1, b: -1, c: 0, active: true },
    ], outputs: [0, 1, 1, 1, 1, 1] }, null]);
  const x = new Float64Array(n*d), u = new Float64Array(n);
  // Explicit stencil (-h,+h), nominal, and a line-search trial, repeated across boundary.
  const commands = [-1/128, 1/128, 0, -1/4];
  for (let row = 0; row < n; ++row) {
    x[row*d] = .125;
    u[row] = commands[row % commands.length];
  }
  const lo = new Float64Array(d).fill(-1), hi = new Float64Array(d).fill(1);
  const y = new Float64Array(x.length), cost = new Float64Array(n);
  const valid = new Float64Array(n), terminalBox = new Float64Array(n);
  const retained = new Float64Array(n * 4 * d);
  let released = 0, nativeCalls = 0;
  const borrow = (data: Float64Array) => ({
    getBuffer: () => ({ data, offset: 0, release() { ++released; } }),
  });
  const arrays = [x, u, lo, hi, lo, hi, y, cost, valid, terminalBox, retained];
  const args = arrays.map(borrow);
  const signal = { aborted: false };
  const runtime = new OptimalWasmRuntime();
  assert.ok((await runtime.load({ wasmBytes: bytes, instantiateImpl: async input => {
    const loaded = await WebAssembly.instantiate(input, {});
    const ex = loaded.instance.exports;
    return { ...loaded, instance: { exports: {
      ...ex, cl_vi_rk4_domain_retain_batch: (...params: number[]) => {
        const call = ex.cl_vi_rk4_domain_retain_batch as (...p: number[]) => number;
        const result = call(...params);
        ++nativeCalls;
        if (nativeCalls === 1) {
          const memory = ex.memory as WebAssembly.Memory;
          const old = memory.buffer;
          memory.grow(1);
          assert.equal(old.byteLength, 0);
        }
        return result;
      },
    } } } as unknown as typeof loaded;
  } })).wasm_available);
  const opts = { taskId: "max03-stencil", signal };
  runtime.beginTask(opts.taskId);
  const bridge = openMeshlessWasmBridge(runtime, opts, false, true);
  try {
    assert.equal(bridge.available("domainRetained"), true);
    bridge.configure(graph, d, 1);
    bridge.runDomain(.5, 1, ...args);
    assert.equal(nativeCalls, 2, "bounded 256+2 row chunks");
    assert.equal(released, 11);
    for (let row = 0; row < n; ++row) {
      assert.ok(Math.abs(y[row*d] - (.125 + .5*u[row])) < 2e-16);
      assert.equal(retained[row*4*d], .125);
      assert.equal(cost[row], .5);
      assert.equal(valid[row], 1);
      assert.equal(terminalBox[row], 0, "domain transport does not classify LQR from box bounds");
    }
    const done = bridge.counts("critic");
    assert.equal(done.bridge_retained_rk4_rows, n);
    assert.equal(done.bridge_retained_rk4_calls, 2);
    assert.equal(done.bridge_copy_bytes, 8*(n*(d+1+d+1+4*d)+4*d) + 8*n);
    signal.aborted = true;
    assert.throws(() => bridge.runDomain(.5, 1, ...args), /CANCELLED/);
    assert.equal(nativeCalls, 2);
    assert.equal(released, 22);
    assert.deepEqual(bridge.counts("critic"), done);
  } finally {
    bridge.close();
    runtime.endTask(opts.taskId);
    runtime.dispose();
  }
  const oldRuntime = new OptimalWasmRuntime();
  assert.ok((await oldRuntime.load({ wasmBytes: bytes, instantiateImpl: async input => {
    const loaded = await WebAssembly.instantiate(input, {});
    return { ...loaded, instance: { exports: {
      ...loaded.instance.exports, cl_vi_rk4_domain_retain_batch: undefined,
    } } } as unknown as typeof loaded;
  } })).wasm_available);
  const old = openMeshlessWasmBridge(oldRuntime, { taskId: "max03-missing" }, false, true);
  try {
    assert.equal(old.available("domainRetained"), false);
    old.configure(graph, d, 1);
    assert.throws(() => old.runDomain(.5, 1, ...args), /WASM_DOMAIN_RETAINED_BATCH_UNAVAILABLE/);
    assert.deepEqual(old.counts("critic"), {});
    old.run(false, .5, 1, ...args.slice(0, -1));
    assert.equal(old.counts("critic").bridge_rk4_rows, n, "ordinary box path still available");
  } finally {
    old.close();
    oldRuntime.dispose();
  }
});

test("point C capability requires the live v1 meshless and terminal exports", async () => {
  const { OptimalWasmRuntime } = await import("../../../web/worker/optimal_wasm_runtime.ts");
  const { openMeshlessWasmBridge } = await import("../../../web/worker/meshless_wasm.ts");
  const { pointCRefitCapability } = await import("../../../web/worker/scientific_wasm.ts");
  const runtime = new OptimalWasmRuntime();
  assert.ok((await runtime.load({wasmBytes: new Uint8Array(readFileSync(binary))})).wasm_available);
  const ctx = {taskId: "point-c-capability"};
  runtime.beginTask(ctx.taskId);
  try {
    const meshless = openMeshlessWasmBridge(runtime, ctx, false, true);
    const scientific = runtime.openScientificBridge(ctx);
    assert.equal(pointCRefitCapability(meshless, scientific), 1);
    assert.equal(pointCRefitCapability(undefined, scientific), undefined);
    assert.equal(pointCRefitCapability(meshless, undefined), undefined);
    for (const missing of ["retained", "domainRetained", "vjp", "forward", "networkVjp"] as const) {
      assert.equal(pointCRefitCapability({available: n => n !== missing && meshless.available(n)}, scientific), undefined);
    }
    assert.equal(pointCRefitCapability(meshless, {available: () => false}), undefined);
    meshless.close();
    scientific?.close();
  } finally {
    runtime.endTask(ctx.taskId);
    runtime.dispose();
  }
});

test("point D capability uses the live mandatory ABI, optional fusion remains optional", async () => {
  const { OptimalWasmRuntime } = await import("../../../web/worker/optimal_wasm_runtime.ts");
  const { openMeshlessWasmBridge } = await import("../../../web/worker/meshless_wasm.ts");
  const { pointDRefitCapability } = await import("../../../web/worker/scientific_wasm.ts");
  for (const missing of [undefined, "cl_actor_trajectory_adjoint_batch", "cl_vi_rk4_domain_retain_batch",
    "cl_vi_rk4_retained_vjp_batch", "cl_actor_rk4_vjp_batch", "cl_actor_mlp_forward_batch",
    "cl_actor_mlp_vjp_batch", "cl_terminal_lqr_batch"] as const) {
    const runtime = new OptimalWasmRuntime();
    const report = await runtime.load({wasmBytes: new Uint8Array(readFileSync(binary)),
      instantiateImpl: async bytes => {
        const instance = await WebAssembly.instantiate(bytes,{});
        if (missing === undefined) return instance;
        return {...instance,instance:{exports:{...instance.instance.exports,[missing]:undefined}}} as unknown as typeof instance;
      }});
    assert.ok(report.wasm_available);
    const ctx = {taskId: "point-d-capability"};
    runtime.beginTask(ctx.taskId);
    try {
      const meshless = openMeshlessWasmBridge(runtime, ctx, false, true);
      const scientific = runtime.openScientificBridge(ctx);
      try {
        assert.equal(pointDRefitCapability(meshless, scientific),
          missing === undefined || missing === "cl_actor_trajectory_adjoint_batch" ? 1 : undefined, missing);
        assert.equal(meshless.available("trajectory"), missing !== "cl_actor_trajectory_adjoint_batch");
        assert.equal(pointDRefitCapability(undefined, scientific), undefined);
        assert.equal(pointDRefitCapability(meshless, undefined), undefined);
      } finally { meshless.close(); scientific?.close(); }
    } finally { runtime.endTask(ctx.taskId); runtime.dispose(); }
  }
});

test("point E capability requires live domain, terminal, retained and raw MLP VJP exports, not fusion", async () => {
  const { OptimalWasmRuntime } = await import("../../../web/worker/optimal_wasm_runtime.ts");
  const { openMeshlessWasmBridge } = await import("../../../web/worker/meshless_wasm.ts");
  const { pointERefitCapability } = await import("../../../web/worker/scientific_wasm.ts");
  for (const missing of [undefined, "cl_actor_trajectory_adjoint_batch", "cl_vi_rk4_domain_retain_batch",
    "cl_vi_rk4_retained_vjp_batch", "cl_actor_rk4_vjp_batch", "cl_actor_mlp_forward_batch",
    "cl_actor_mlp_vjp_batch", "cl_terminal_lqr_batch"] as const) {
    const runtime = new OptimalWasmRuntime();
    const report = await runtime.load({wasmBytes: new Uint8Array(readFileSync(binary)),
      instantiateImpl: async bytes => {
        const instance = await WebAssembly.instantiate(bytes,{});
        if (missing === undefined) return instance;
        return {...instance,instance:{exports:{...instance.instance.exports,[missing]:undefined}}} as unknown as typeof instance;
      }});
    assert.ok(report.wasm_available);
    const ctx = {taskId: "point-e-capability"};
    runtime.beginTask(ctx.taskId);
    try {
      const meshless = openMeshlessWasmBridge(runtime, ctx, false, true);
      const scientific = runtime.openScientificBridge(ctx);
      try {
        assert.equal(pointERefitCapability(meshless, scientific),
          missing === undefined || missing === "cl_actor_trajectory_adjoint_batch" ? 1 : undefined, missing);
        assert.equal(meshless.available("trajectory"), missing !== "cl_actor_trajectory_adjoint_batch");
        assert.equal(pointERefitCapability(undefined, scientific), undefined);
        assert.equal(pointERefitCapability(meshless, undefined), undefined);
      } finally { meshless.close(); scientific?.close(); }
    } finally { runtime.endTask(ctx.taskId); runtime.dispose(); }
  }
});

test("point joint VI capability requires the live complete ABI and ignores optional fusion", async () => {
  const { OptimalWasmRuntime } = await import("../../../web/worker/optimal_wasm_runtime.ts");
  const { openMeshlessWasmBridge } = await import("../../../web/worker/meshless_wasm.ts");
  const { pointJointViCapability } = await import("../../../web/worker/scientific_wasm.ts");
  for (const missing of [undefined, "cl_actor_trajectory_adjoint_batch", "cl_vi_rk4_domain_retain_batch",
    "cl_vi_rk4_retained_vjp_batch", "cl_actor_rk4_vjp_batch", "cl_actor_mlp_forward_batch",
    "cl_actor_mlp_vjp_batch", "cl_terminal_lqr_batch"] as const) {
    const runtime = new OptimalWasmRuntime();
    assert.ok((await runtime.load({wasmBytes: new Uint8Array(readFileSync(binary)),
      instantiateImpl: async bytes => {
        const instance = await WebAssembly.instantiate(bytes,{});
        if (missing === undefined) return instance;
        return {...instance,instance:{exports:{...instance.instance.exports,[missing]:undefined}}} as unknown as typeof instance;
      }})).wasm_available);
    const ctx = {taskId: "point-joint-capability"};
    runtime.beginTask(ctx.taskId);
    try {
      const meshless = openMeshlessWasmBridge(runtime, ctx, false, true);
      const scientific = runtime.openScientificBridge(ctx);
      try {
        assert.equal(pointJointViCapability(meshless, scientific),
          missing === undefined || missing === "cl_actor_trajectory_adjoint_batch" ? 1 : undefined, missing);
        assert.equal(pointJointViCapability(undefined, scientific), undefined);
        assert.equal(pointJointViCapability(meshless, undefined), undefined);
      } finally { meshless.close(); scientific?.close(); }
    } finally { runtime.endTask(ctx.taskId); runtime.dispose(); }
  }
});

test("point VI train intent distinguishes missing phase and legacy signed refit", async () => {
  const { pointViTrainIntent } = await import("../../../web/worker/scientific_wasm.ts");
  assert.equal(pointViTrainIntent({}), "joint");
  assert.equal(pointViTrainIntent({point_joint_vi_attempted: true,point_joint_vi_version:1}), "joint");
  assert.equal(pointViTrainIntent({weights:{}}), "refit");
  assert.equal(pointViTrainIntent({phase:"actor",weights:{}}), "refit");
  assert.equal(pointViTrainIntent({phase:"critic"}), "critic");
  for (const payload of [{phase:"critic",weights:{}},{phase:"actor"},{phase:"full"},{phase:undefined}]) {
    assert.equal(pointViTrainIntent(payload), undefined);
  }
});
