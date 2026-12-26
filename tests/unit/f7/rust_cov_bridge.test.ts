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

// Independent JS reference for ReLU MLP + linear raw logit + stable expit.
function refCriticMlp(
  widths: number[],
  params: number[],
  x: number[],
  stateLo?: number[],
  stateHi?: number[],
): { w: number; logit: number } {
  let act = stateLo && stateHi
    ? x.map((v, j) => (v - (0.5 * stateLo[j] + 0.5 * stateHi[j])) / (0.5 * stateHi[j] - 0.5 * stateLo[j]))
    : [...x];
  let cursor = 0;
  for (let l = 0; l < widths.length - 1; l++) {
    const ins = widths[l], outs = widths[l + 1];
    const next = new Array<number>(outs).fill(0);
    for (let k = 0; k < ins; k++) {
      for (let j = 0; j < outs; j++) next[j] += act[k] * params[cursor + k * outs + j];
    }
    const biasBase = cursor + ins * outs;
    for (let j = 0; j < outs; j++) {
      const sum = next[j] + params[biasBase + j];
      next[j] = l === widths.length - 2 ? sum : Math.max(0, sum);
    }
    cursor = biasBase + outs;
    act = next;
  }
  const logit = act[0];
  const w = logit >= 0 ? 1 / (1 + Math.exp(-logit)) : Math.exp(logit) / (1 + Math.exp(logit));
  return { w, logit };
}

// Independent JS reference for one row of meshless_greedy.py Gauss-Newton proposal.
function refGpiGnProposeRow(opts: {
  x: number[];
  lo: number[];
  hi: number[];
  incAction: number[];
  hasLogit: boolean;
  quad?: { dt: number; floor: number; lq: number[]; lr: number[]; xRef: number[]; uRef: number[] };
  evalStep: (u: number[]) => { y: number[]; g: number; term: boolean; w: number; logit: number };
}): { action: number[]; score: number; gain: number; reason: number; evals: number } {
  const tol = 64 * Number.EPSILON;
  const scoreOf = (g: number, w: number) => {
    const z = g * (1 - w);
    return (w + z) / (1 + z);
  };
  const inc = opts.evalStep(opts.incAction);
  const incW = inc.term ? 0 : inc.w;
  const original = scoreOf(inc.g, incW);
  const m = opts.lo.length;
  const free: number[] = [];
  const center: number[] = [];
  const half: number[] = [];
  for (let j = 0; j < m; j++) {
    center.push(0.5 * opts.lo[j] + 0.5 * opts.hi[j]);
    half.push(0.5 * opts.hi[j] - 0.5 * opts.lo[j]);
    if (opts.hi[j] > opts.lo[j]) free.push(j);
  }
  const nf = free.length;
  const v = free.map(j => (opts.incAction[j] - center[j]) / half[j]);
  const physical = (z: number[]) => {
    const u = [...opts.incAction];
    for (let c = 0; c < nf; c++) {
      const j = free[c];
      const zc = Math.max(-1, Math.min(1, z[c]));
      u[j] = Math.max(opts.lo[j], Math.min(opts.hi[j], center[j] + half[j] * zc));
    }
    return u;
  };
  const reference = inc.term ? 0 : Math.max(0, 0.5 * inc.logit);
  const stageScale = Math.exp(-reference);
  const residual = (u: number[], st: { y: number[]; g: number; term: boolean; w: number; logit: number }) => {
    const out: number[] = [];
    if (opts.quad) {
      const q = opts.quad;
      const d = opts.x.length;
      out.push(stageScale * Math.sqrt(q.dt * q.floor));
      const dx = opts.x.map((xi, i) => xi - q.xRef[i]);
      const dy = st.y.map((yi, i) => yi - q.xRef[i]);
      const du = u.map((ui, i) => ui - q.uRef[i]);
      const sx = Math.sqrt(q.dt / 2);
      const su = Math.sqrt(q.dt);
      for (let i = 0; i < d; i++) {
        let ax = 0, ay = 0;
        for (let k = 0; k < d; k++) {
          ax += q.lq[i * d + k] * dx[k];
          ay += q.lq[i * d + k] * dy[k];
        }
        out.push(stageScale * sx * ax);
      }
      for (let i = 0; i < d; i++) {
        let ay = 0;
        for (let k = 0; k < d; k++) ay += q.lq[i * d + k] * dy[k];
        out.push(stageScale * sx * ay);
      }
      for (let i = 0; i < m; i++) {
        let au = 0;
        for (let k = 0; k < m; k++) au += q.lr[i * m + k] * du[k];
        out.push(stageScale * su * au);
      }
    } else {
      out.push(stageScale * Math.sqrt(st.g));
    }
    const tail = inc.term ? 0 : Math.exp(0.5 * st.logit - reference);
    out.push(tail);
    return out;
  };

  let evals = 0;
  const r0 = residual(opts.incAction, inc);
  const nr = r0.length;
  const J: number[][] = Array.from({ length: nr }, () => new Array<number>(nf).fill(0));
  for (let c = 0; c < nf; c++) {
    const va = [...v], vb = [...v];
    va[c] = Math.max(-1, Math.min(1, v[c] - 2e-5));
    vb[c] = Math.max(-1, Math.min(1, v[c] + 2e-5));
    const ua = physical(va), ub = physical(vb);
    let ra = va[c] === v[c] ? inc : (evals++, opts.evalStep(ua));
    let rb = vb[c] === v[c] ? inc : (evals++, opts.evalStep(ub));
    if (!opts.hasLogit && ra.term !== inc.term) { va[c] = v[c]; ra = inc; }
    if (!opts.hasLogit && rb.term !== inc.term) { vb[c] = v[c]; rb = inc; }
    const width = vb[c] - va[c];
    const rA = residual(va[c] === v[c] ? opts.incAction : ua, ra);
    const rB = residual(vb[c] === v[c] ? opts.incAction : ub, rb);
    for (let i = 0; i < nr; i++) J[i][c] = (rB[i] - rA[i]) / width;
  }

  let scale = 0;
  const normal: number[][] = Array.from({ length: nf }, () => new Array<number>(nf).fill(0));
  const grad = new Array<number>(nf).fill(0);
  for (let i = 0; i < nr; i++) {
    for (let a = 0; a < nf; a++) {
      scale += J[i][a] * J[i][a];
      grad[a] += J[i][a] * r0[i];
      for (let b = 0; b < nf; b++) normal[a][b] += J[i][a] * J[i][b];
    }
  }
  const gradInf = Math.max(...grad.map(Math.abs));
  if (gradInf <= tol * Math.max(1, scale)) {
    return { action: [...opts.incAction], score: original, gain: 0, reason: 5, evals };
  }
  const damp = Math.max(1e-12, 1e-6 * scale);
  const A = normal.map((row, i) => row.map((val, j) => val + (i === j ? damp : 0)));
  const rhs = grad.map(g => -g);
  // Gaussian elimination with partial pivoting.
  for (let col = 0; col < nf; col++) {
    let piv = col;
    for (let row = col + 1; row < nf; row++) {
      if (Math.abs(A[row][col]) > Math.abs(A[piv][col])) piv = row;
    }
    [A[col], A[piv]] = [A[piv], A[col]];
    [rhs[col], rhs[piv]] = [rhs[piv], rhs[col]];
    for (let row = col + 1; row < nf; row++) {
      const f = A[row][col] / A[col][col];
      for (let k = col; k < nf; k++) A[row][k] -= f * A[col][k];
      rhs[row] -= f * rhs[col];
    }
  }
  const dStep = new Array<number>(nf).fill(0);
  for (let row = nf - 1; row >= 0; row--) {
    let s = rhs[row];
    for (let k = row + 1; k < nf; k++) s -= A[row][k] * dStep[k];
    dStep[row] = s / A[row][row];
  }
  const dInf = Math.max(...dStep.map(Math.abs));
  const trust = Math.min(1, 0.5 / Math.max(0.5, dInf));
  const step = dStep.map(val => val * trust);
  for (let k = 0; k < 8; k++) {
    const alpha = 0.5 ** k;
    const u = physical(v.map((vc, c) => vc + alpha * step[c]));
    if (u.every((val, j) => val === opts.incAction[j])) continue;
    evals++;
    const trial = opts.evalStep(u);
    const sc = scoreOf(trial.g, trial.term ? 0 : trial.w);
    if (sc < original - tol) {
      return { action: u, score: sc, gain: original - sc, reason: 0, evals };
    }
  }
  return { action: [...opts.incAction], score: original, gain: 0, reason: 8, evals };
}

test("07-f7-trace: calibrated bridge trace separates packing/parse/copy/grow/validation and GPI GN stages", async () => {
  const { OptimalWasmRuntime } = await import("../../../web/worker/optimal_wasm_runtime.ts");
  const { openMeshlessWasmBridge } = await import("../../../web/worker/meshless_wasm.ts");
  const bytes = new Uint8Array(readFileSync(binary));
  let acquired = 0, released = 0;
  const f64p = (data: Float64Array) => ({
    getBuffer: () => { acquired += 1; return { data, offset: 0, release() { released += 1; } }; },
  });
  const i32p = (data: Int32Array) => ({
    getBuffer: () => { acquired += 1; return { data, offset: 0, release() { released += 1; } }; },
  });

  let memoryRef: WebAssembly.Memory | undefined;
  const signal = { aborted: false };
  const runtime = new OptimalWasmRuntime();
  assert.ok((await runtime.load({
    wasmBytes: bytes,
    instantiateImpl: async input => {
      const loaded = await WebAssembly.instantiate(input, {});
      memoryRef = loaded.instance.exports.memory as WebAssembly.Memory;
      return loaded;
    },
  })).wasm_available);

  const opts = { taskId: "max07-trace", signal };
  runtime.beginTask(opts.taskId);
  const bridge = openMeshlessWasmBridge(runtime, opts, false, true);
  try {
    assert.equal(bridge.available("criticForward"), true);
    assert.equal(bridge.available("gpiGnPropose"), true);

    // 0) Activate actor stage first via MLP forward to prove criticForward & gpiGnPropose
    //    strictly attribute to "critic" and restore "actor" afterwards.
    const aWidths = Float64Array.of(2, 1);
    const aParams = Float64Array.of(0.5, -0.5, 0.1);
    const aIn = Float64Array.of(1.0, 2.0);
    const aSaved = new Float64Array(3), aOut = new Float64Array(1);
    bridge.extra("forward", null, JSON.stringify([1, 2, 3, 3]), 3,
      f64p(aWidths), f64p(aParams), f64p(aIn), f64p(aSaved), f64p(aOut));
    const actorBefore = bridge.counts("actor");
    assert.equal(actorBefore.bridge_forward_calls, 1);

    // 1) Critic MLP forward parity & calibrated trace.
    const widths = Int32Array.of(2, 2, 1);
    const params = Float64Array.of(0.6, -0.4, 0.3, 0.8, 0.1, -0.2, 0.7, -0.5, 0.25);
    const stateLo = Float64Array.of(-2.0, -1.0);
    const stateHi = Float64Array.of(2.0, 3.0);
    const states = Float64Array.of(-0.5, 1.5, 1.25, -0.25, 0.0, 1.0);
    const outW = new Float64Array(3);
    const outLogit = new Float64Array(3);
    bridge.criticForward(
      JSON.stringify({ n: 3, d: 2 }),
      i32p(widths), f64p(params), f64p(states), f64p(stateLo), f64p(stateHi), f64p(outW), f64p(outLogit),
    );
    assert.equal(released, acquired, "criticForward releases all borrowed views");
    for (let i = 0; i < 3; i++) {
      const ref = refCriticMlp([2, 2, 1], [...params], [states[2 * i], states[2 * i + 1]], [...stateLo], [...stateHi]);
      assert.ok(Math.abs(outW[i] - ref.w) < 1e-14);
      assert.ok(Math.abs(outLogit[i] - ref.logit) < 1e-14);
    }
    const cAfterCritic = bridge.counts("critic");
    assert.equal(cAfterCritic.bridge_criticForward_calls, 1);
    assert.equal(cAfterCritic.bridge_criticForward_rows, 3);
    assert.equal(cAfterCritic.bridge_critic_forward_calls, 1);
    assert.equal(cAfterCritic.bridge_critic_forward_rows, 3);
    assert.equal(cAfterCritic.bridge_critic_forward_js_to_wasm_bytes, 3 * 4 + (9 + 6 + 4) * 8);
    assert.equal(cAfterCritic.bridge_critic_forward_wasm_to_host_bytes, 2 * 3 * 8);
    for (const k of ["parse_us", "packing_us", "copy_us", "kernel_us", "validation_us", "grow_events"]) {
      assert.ok(Number.isFinite(cAfterCritic[`bridge_critic_forward_${k}`]) && cAfterCritic[`bridge_critic_forward_${k}`] >= 0, k);
    }

    // 2) Full GPI GN proposal with mid-callback memory.grow(1), independent numerical parity & stage attribution.
    const n = 2, d = 1, m = 1;
    const lo = Float64Array.of(-2.0), hi = Float64Array.of(2.0);
    const origins = Float64Array.of(0.0, 0.0);
    const incAct = Float64Array.of(1.0, -1.5);
    const incY = Float64Array.of(0.0, 0.0);
    const incG = Float64Array.of((1.0 - 0.25) ** 2 + 0.2, (-1.5 - 0.25) ** 2 + 0.2);
    const incW = Float64Array.of(0.0, 0.0);
    const incL = Float64Array.of(0.0, 0.0);
    const incTerm = Int32Array.of(1, 1);
    const incValid = Int32Array.of(1, 1);
    const resAct = new Float64Array(n * m);
    const resSc = new Float64Array(n);
    const resGn = new Float64Array(n);
    const resRsn = new Int32Array(n);
    const resEv = new Int32Array(n);
    const resRej = new Int32Array(n * 7);
    const resTel = new Int32Array(8);
    const meta = JSON.stringify({
      n, d, m, hasLogit: false, hasQuad: false, hasCritic: false, hasCriticBounds: false,
    });
    let grewOnce = false;
    const runPropose = (mode: "ok" | "throw" | "cancel_mid" | "reentry") => {
      bridge.gpiGnPropose(
        meta,
        (_phase, ids, cmds, emit) => {
          if (mode === "throw") throw new Error("HOST_CB_BOOM");
          if (mode === "cancel_mid") {
            signal.aborted = true;
            throw new Error("CANCELLED");
          }
          if (mode === "reentry") {
            // Reentrant invocation on the active gpiGnPropose callback slot must fail closed.
            runPropose("ok");
          }
          if (!grewOnce && memoryRef) {
            const old = memoryRef.buffer;
            memoryRef.grow(1);
            assert.equal(old.byteLength, 0);
            grewOnce = true;
          }
          const k = ids.length;
          const y = new Float64Array(k * d);
          const g = new Float64Array(k);
          const term = new Int32Array(k).fill(1);
          const w = new Float64Array(k);
          const logit = new Float64Array(k);
          const status = new Int32Array(k);
          for (let i = 0; i < k; i++) g[i] = (cmds[i] - 0.25) ** 2 + 0.2;
          emit(f64p(y), f64p(g), i32p(term), f64p(w), f64p(logit), i32p(status));
        },
        [lo, hi, origins, incAct, incY, incG, incW, incL].map(f64p),
        [incTerm, incValid].map(i32p),
        [resAct, resSc, resGn].map(f64p),
        [resRsn, resEv, resRej, resTel].map(i32p),
      );
    };

    runPropose("ok");
    assert.equal(released, acquired, "gpiGnPropose releases all borrowed views");
    assert.equal(grewOnce, true);
    for (let r = 0; r < n; r++) {
      const ref = refGpiGnProposeRow({
        x: [origins[r]], lo: [...lo], hi: [...hi], incAction: [incAct[r]], hasLogit: false,
        evalStep: u => ({ y: [0], g: (u[0] - 0.25) ** 2 + 0.2, term: true, w: 0, logit: 0 }),
      });
      assert.equal(resRsn[r], ref.reason, `row ${r} reason parity`);
      assert.equal(resEv[r], ref.evals, `row ${r} eval count parity`);
      assert.ok(Math.abs(resAct[r] - ref.action[0]) <= 1e-12, `row ${r} action parity`);
      assert.ok(Math.abs(resSc[r] - ref.score) <= 1e-12, `row ${r} score parity`);
      assert.ok(Math.abs(resGn[r] - ref.gain) <= 1e-12, `row ${r} gain parity`);
    }
    const cAfterGn = bridge.counts("critic");
    assert.equal(cAfterGn.bridge_gpiGnPropose_calls, 1);
    assert.equal(cAfterGn.bridge_gpiGnPropose_rows, n);
    assert.equal(cAfterGn.bridge_gpi_gn_calls, 1);
    assert.equal(cAfterGn.bridge_gpi_gn_rows, n);
    assert.ok(cAfterGn.bridge_gpi_gn_grow_events >= 1, "tracked memory.grow inside callback");
    assert.equal(cAfterGn.bridge_gpi_gn_transitions_calls, resTel[7]);
    assert.equal(cAfterGn.bridge_gpi_gn_transitions_rows, resTel[1] + resTel[3]);
    assert.equal(cAfterGn.bridge_gpi_gn_stencil_batches, resTel[0]);
    assert.equal(cAfterGn.bridge_gpi_gn_stencil_evals, resTel[1]);
    assert.equal(cAfterGn.bridge_gpi_gn_trial_batches, resTel[2]);
    assert.equal(cAfterGn.bridge_gpi_gn_trial_evals, resTel[3]);
    assert.equal(cAfterGn.bridge_gpi_gn_j_logits_rows, resTel[1]);
    assert.equal(cAfterGn.bridge_gpi_gn_solve_damping_rows, resTel[4]);
    assert.equal(cAfterGn.bridge_gpi_gn_decision_trial_rows, resTel[3]);
    assert.equal(cAfterGn.bridge_gpi_gn_decision_accept_rows, resTel[5]);
    assert.equal(cAfterGn.bridge_gpi_gn_callback_batches, resTel[7]);
    assert.ok(cAfterGn.bridge_gpi_gn_callback_copy_bytes > 0);
    assert.ok(cAfterGn.bridge_gpi_gn_js_to_wasm_bytes > 0);
    assert.ok(cAfterGn.bridge_gpi_gn_wasm_to_host_bytes > 0);
    for (const k of ["parse_us", "packing_us", "copy_us", "kernel_us", "validation_us", "transitions_us"]) {
      assert.ok(Number.isFinite(cAfterGn[`bridge_gpi_gn_${k}`]) && cAfterGn[`bridge_gpi_gn_${k}`] >= 0, k);
    }
    assert.deepEqual(bridge.counts("actor"), actorBefore, "criticForward and gpiGnPropose never leak into actor stage");

    // 3) Pre-Wasm fail-closed output buffer length checks (undersized & oversized), reentry, failure & cancellation.
    assert.throws(() => bridge.criticForward(
      JSON.stringify({ n: 3, d: 2 }), i32p(widths), f64p(params), f64p(states), null, null,
      f64p(new Float64Array(2)), f64p(outLogit),
    ), /WASM_EXTRA_CRITIC_GEOMETRY/);
    assert.throws(() => bridge.criticForward(
      JSON.stringify({ n: 3, d: 2 }), i32p(widths), f64p(params), f64p(states), null, null,
      f64p(outW), f64p(new Float64Array(5)),
    ), /WASM_EXTRA_CRITIC_GEOMETRY/);
    assert.throws(() => bridge.gpiGnPropose(
      meta, () => { throw new Error("MUST_NOT_RUN_CALLBACK"); },
      [lo, hi, origins, incAct, incY, incG, incW, incL].map(f64p),
      [incTerm, incValid].map(i32p),
      [new Float64Array(1), resSc, resGn].map(f64p),
      [resRsn, resEv, resRej, resTel].map(i32p),
    ), /WASM_EXTRA_GPI_GN_GEOMETRY/);
    assert.throws(() => bridge.gpiGnPropose(
      meta, () => { throw new Error("MUST_NOT_RUN_CALLBACK"); },
      [lo, hi, origins, incAct, incY, incG, incW, incL].map(f64p),
      [incTerm, incValid].map(i32p),
      [resAct, resSc, resGn].map(f64p),
      [resRsn, resEv, resRej, new Int32Array(12)].map(i32p),
    ), /WASM_EXTRA_GPI_GN_GEOMETRY/);

    assert.throws(() => bridge.criticForward("{bad", i32p(widths), f64p(params), f64p(states), null, null, f64p(outW), f64p(outLogit)),
      /WASM_EXTRA_CRITIC_GEOMETRY/);
    assert.throws(() => bridge.gpiGnPropose("{bad", () => {}, [], [], [], []), /WASM_EXTRA_GPI_GN_GEOMETRY/);
    assert.throws(() => runPropose("reentry"), /WASM_CALLBACK_REENTRY/);
    assert.throws(() => runPropose("throw"), /HOST_CB_BOOM/);
    assert.equal(released, acquired, "failed/reentrant/invalid-output calls release all borrowed views");
    assert.deepEqual(bridge.counts("critic"), cAfterGn, "failed/reentrant/invalid-output calls credit zero counters");

    // Mid-callback cancellation.
    assert.throws(() => runPropose("cancel_mid"), /CANCELLED/);
    assert.equal(released, acquired);
    assert.deepEqual(bridge.counts("critic"), cAfterGn, "mid-callback cancel credits zero counters");

    // Pre-call cancellation on both criticForward and gpiGnPropose.
    assert.throws(() => bridge.criticForward(
      JSON.stringify({ n: 3, d: 2 }), i32p(widths), f64p(params), f64p(states), null, null, f64p(outW), f64p(outLogit),
    ), /CANCELLED/);
    assert.throws(() => runPropose("ok"), /CANCELLED/);
    assert.equal(released, acquired);
    assert.deepEqual(bridge.counts("critic"), cAfterGn, "cancelled calls credit zero counters");

    // Use-after-close must fail closed without allocating or crediting counters.
    signal.aborted = false;
    bridge.close();
    assert.equal(bridge.available("criticForward"), false);
    assert.equal(bridge.available("gpiGnPropose"), false);
    assert.throws(() => bridge.criticForward(
      JSON.stringify({ n: 3, d: 2 }), i32p(widths), f64p(params), f64p(states), null, null, f64p(outW), f64p(outLogit),
    ), /WASM_EXTRA_CLOSED/);
    assert.throws(() => runPropose("ok"), /WASM_EXTRA_CLOSED/);
    assert.equal(released, acquired, "use-after-close releases all borrowed views");
    assert.deepEqual(bridge.counts("critic"), cAfterGn, "use-after-close credits zero counters");
  } finally {
    bridge.close();
    runtime.endTask(opts.taskId);
    runtime.dispose();
  }
});

test("07-f7-gpi-gn-full: full GPI GN ABI parity, execution order, terminal crossing, and fail-closed negative ABI", async () => {
  const { OptimalWasmRuntime } = await import("../../../web/worker/optimal_wasm_runtime.ts");
  const { openMeshlessWasmBridge, MESHLESS_WASM_PYTHON_ADAPTER } = await import("../../../web/worker/meshless_wasm.ts");
  const bytes = new Uint8Array(readFileSync(binary));
  const f64p = (data: Float64Array) => ({ getBuffer: () => ({ data, offset: 0, release() {} }) });
  const i32p = (data: Int32Array) => ({ getBuffer: () => ({ data, offset: 0, release() {} }) });

  // RPC contractual activation belongs strictly to F1 in MAX-10, not F7 bridge test.
  assert.ok(!MESHLESS_WASM_PYTHON_ADAPTER.includes("gpi_gn_propose_fn"));
  assert.ok(!MESHLESS_WASM_PYTHON_ADAPTER.includes("conventional_gn_full_proposal"));

  const runtime = new OptimalWasmRuntime();
  assert.ok((await runtime.load({ wasmBytes: bytes })).wasm_available);
  const ctx = { taskId: "max07-full" };
  runtime.beginTask(ctx.taskId);
  const bridge = openMeshlessWasmBridge(runtime, ctx, false, true);
  try {
    // Scenario A: 2D state, 2D action, frozen critic MLP evaluated natively in Rust,
    // quadratic trapezoidal stage residual, clipped boundary stencil, rank-1 singular Jacobian
    // (row 1 depends only on u0 + u1), terminal crossing with hasLogit=true (row 2), and
    // incumbent tie-break / flat derivative (row 3 already optimal).
    const n = 4, d = 2, m = 2;
    const lo = Float64Array.of(-1.0, -1.0);
    const hi = Float64Array.of(1.0, 1.0);
    const origins = Float64Array.of(
      0.2, -0.1,   // row 0: boundary u_inc = [1, -1] (one-sided clipped stencil)
      0.1, 0.2,    // row 1: rank-1 singular Jacobian in (u0 + u1)
      0.06, 0.0,   // row 2: y0 = 0.06 - 0.3*0.13333 = 0.020001 -> +h stencil crosses |y0| <= 0.02!
      0.0, 0.0,    // row 3: incumbent already at exact optimum -> flat derivative (reason=5)
    );
    const incAct = Float64Array.of(
      1.0, -1.0,
      0.4, 0.4,
      0.13333, 0.0,
      0.0, 0.0,
    );

    const cWidths = Int32Array.of(2, 2, 1);
    const cParams = Float64Array.of(
      1.0, -1.0, 0.5, 0.5,  // W1 (2x2)
      0.2, 0.2,             // b1 (2)
      0.8, 0.6,             // W2 (2x1)
      -0.3,                 // b2 (1)
    );
    const cLo = Float64Array.of(-2.0, -2.0);
    const cHi = Float64Array.of(2.0, 2.0);

    // Quadratic stage matrices: Lq = I_2, Lr = 0.5 * I_2, x_ref = 0, u_ref = 0, dt = 0.5.
    // Exact trapezoidal stage cost matching QuadStage: dt * (0.5*||Lq*x||^2 + 0.5*||Lq*y||^2 + ||Lr*u||^2).
    const dt = 0.5, costFloor = 0.0;
    const lq = Float64Array.of(1, 0, 0, 1);
    const lr = Float64Array.of(0.5, 0, 0, 0.5);
    const xRef = Float64Array.of(0, 0);
    const uRef = Float64Array.of(0, 0);

    const stepRow = (r: number, u0: number, u1: number) => {
      const x0 = origins[2 * r], x1 = origins[2 * r + 1];
      let y0: number, y1: number;
      if (r === 1) {
        const s = u0 + u1;
        y0 = x0 + 0.5 * s;
        y1 = x1 + 0.25 * s;
      } else {
        y0 = x0 - 0.3 * u0;
        y1 = x1 - 0.3 * u1;
      }
      const qx = x0 * x0 + x1 * x1;
      const qy = y0 * y0 + y1 * y1;
      const ru = 0.25 * (u0 * u0 + u1 * u1);
      const g = dt * (0.5 * (qx + qy) + ru);
      const term = r === 2 && Math.abs(y0) <= 0.02 ? 1 : (r === 3 && Math.abs(u0) < 1e-12 && Math.abs(u1) < 1e-12 ? 1 : 0);
      return { y0, y1, g, term };
    };

    // Compute incumbent critic values using the INDEPENDENT JS reference (never bridge.criticForward).
    const incY = new Float64Array(n * d);
    const incG = new Float64Array(n);
    const incW = new Float64Array(n);
    const incL = new Float64Array(n);
    const incTerm = new Int32Array(n);
    const incValid = new Int32Array(n).fill(1);
    for (let r = 0; r < n; r++) {
      const st = stepRow(r, incAct[2 * r], incAct[2 * r + 1]);
      incY[2 * r] = st.y0;
      incY[2 * r + 1] = st.y1;
      incG[r] = st.g;
      incTerm[r] = st.term;
      const cRef = refCriticMlp([...cWidths], [...cParams], [st.y0, st.y1], [...cLo], [...cHi]);
      incW[r] = st.term ? 0.0 : cRef.w;
      incL[r] = cRef.logit;
    }
    assert.equal(incTerm[2], 0, "row 2 incumbent starts non-terminal right outside |y0| <= 0.02");

    const phases: number[] = [];
    let sawTerminalCrossOnStencil = false;
    const outAct = new Float64Array(n * m);
    const outSc = new Float64Array(n);
    const outGn = new Float64Array(n);
    const outRsn = new Int32Array(n);
    const outEv = new Int32Array(n);
    const outRej = new Int32Array(n * 7);
    const outTel = new Int32Array(8);

    bridge.gpiGnPropose(
      JSON.stringify({
        n, d, m, hasLogit: true, hasQuad: true, dt, costFloor, hasCritic: true, hasCriticBounds: true,
      }),
      (phase, ids, cmds, emit) => {
        phases.push(phase);
        const k = ids.length;
        const y = new Float64Array(k * d);
        const g = new Float64Array(k);
        const term = new Int32Array(k);
        // Leave w and logit as NaN so Rust evaluates frozen critic MLP natively!
        const w = new Float64Array(k).fill(Number.NaN);
        const logit = new Float64Array(k).fill(Number.NaN);
        const status = new Int32Array(k);
        for (let i = 0; i < k; i++) {
          const r = ids[i];
          const st = stepRow(r, cmds[2 * i], cmds[2 * i + 1]);
          y[2 * i] = st.y0;
          y[2 * i + 1] = st.y1;
          g[i] = st.g;
          term[i] = st.term;
          if (phase === 0 && r === 2 && st.term === 1) sawTerminalCrossOnStencil = true;
        }
        emit(f64p(y), f64p(g), i32p(term), f64p(w), f64p(logit), i32p(status));
      },
      [lo, hi, origins, incAct, incY, incG, incW, incL, lq, lr, xRef, uRef, cParams, cLo, cHi].map(f64p),
      [incTerm, incValid, cWidths].map(i32p),
      [outAct, outSc, outGn].map(f64p),
      [outRsn, outEv, outRej, outTel].map(i32p),
    );

    // Verify strict execution order: all phase=0 (stencil) precede any phase=1 (trial).
    assert.ok(phases.length >= 2);
    const firstTrialIdx = phases.indexOf(1);
    assert.ok(firstTrialIdx > 0, "stencil batches run before trial batches");
    for (let i = 0; i < firstTrialIdx; i++) assert.equal(phases[i], 0);
    for (let i = firstTrialIdx; i < phases.length; i++) assert.equal(phases[i], 1);

    // Strict numerical parity against independent JS oracle across all 4 rows.
    assert.equal(sawTerminalCrossOnStencil, true, "row 2 stencil genuinely crossed into terminal target");
    assert.ok(outTel[6] > 0, "native critic MLP rows evaluated inside Rust");
    for (let r = 0; r < n; r++) {
      const ref = refGpiGnProposeRow({
        x: [origins[2 * r], origins[2 * r + 1]],
        lo: [...lo],
        hi: [...hi],
        incAction: [incAct[2 * r], incAct[2 * r + 1]],
        hasLogit: true,
        quad: { dt, floor: costFloor, lq: [...lq], lr: [...lr], xRef: [...xRef], uRef: [...uRef] },
        evalStep: u => {
          const st = stepRow(r, u[0], u[1]);
          const cRef = refCriticMlp([...cWidths], [...cParams], [st.y0, st.y1], [...cLo], [...cHi]);
          return { y: [st.y0, st.y1], g: st.g, term: st.term !== 0, w: st.term ? 0 : cRef.w, logit: cRef.logit };
        },
      });
      assert.equal(outRsn[r], ref.reason, `row ${r} exact reason parity`);
      assert.equal(outEv[r], ref.evals, `row ${r} exact evals parity`);
      assert.ok(Math.abs(outAct[2 * r] - ref.action[0]) <= 1e-12, `row ${r} u0 parity`);
      assert.ok(Math.abs(outAct[2 * r + 1] - ref.action[1]) <= 1e-12, `row ${r} u1 parity`);
      assert.ok(Math.abs(outSc[r] - ref.score) <= 1e-12, `row ${r} score parity`);
      assert.ok(Math.abs(outGn[r] - ref.gain) <= 1e-12, `row ${r} gain parity`);
    }
    assert.equal(outRsn[0], 0, "clipped one-sided boundary row accepted (REASON_ACCEPTED=0)");
    assert.equal(outRsn[1], 0, "rank-1 singular Jacobian row solved with LM damping and accepted");
    assert.notEqual(outRsn[2], 3, "terminal crossing with hasLogit=true never fails with REASON_NONFINITE_RESIDUAL");
    assert.equal(outRsn[3], 5, "optimal incumbent stops at REASON_FLAT_DERIVATIVE=5");
    assert.equal(outAct[6], 0.0);
    assert.equal(outAct[7], 0.0);
    assert.equal(outGn[3], 0.0);

    // Typed-only ops must fail closed if dispatched via generic extra().
    assert.throws(() => bridge.extra("gpiGnPropose", null, "[1,1,1]", 0), /WASM_EXTRA_USE_TYPED_INVOKE/);
    assert.throws(() => bridge.extra("criticForward", null, "[1,1]", 0), /WASM_EXTRA_USE_TYPED_INVOKE/);
  } finally {
    bridge.close();
    runtime.endTask(ctx.taskId);
    runtime.dispose();
  }

  // Scenario B: Negative ABI fail-closed checks (missing export or missing indirect table).
  for (const missing of ["cl_gpi_gn_propose_batch", "__indirect_function_table", "cl_critic_mlp_forward_batch"] as const) {
    const negRuntime = new OptimalWasmRuntime();
    assert.ok((await negRuntime.load({
      wasmBytes: bytes,
      instantiateImpl: async input => {
        const loaded = await WebAssembly.instantiate(input, {});
        return {
          ...loaded,
          instance: { exports: { ...loaded.instance.exports, [missing]: undefined } },
        } as unknown as typeof loaded;
      },
    })).wasm_available);
    const negBridge = openMeshlessWasmBridge(negRuntime, { taskId: `max07-neg-${missing}` }, false, true);
    try {
      if (missing === "cl_critic_mlp_forward_batch") {
        assert.equal(negBridge.available("criticForward"), false);
        assert.equal(negBridge.available("gpiGnPropose"), true);
        assert.throws(() => negBridge.criticForward(
          JSON.stringify({ n: 1, d: 1 }),
          i32p(Int32Array.of(1, 1)), f64p(Float64Array.of(1, 0)), f64p(Float64Array.of(0)),
          null, null, f64p(new Float64Array(1)), f64p(new Float64Array(1)),
        ), /WASM_EXTRA_UNAVAILABLE/);
      } else {
        assert.equal(negBridge.available("gpiGnPropose"), false);
        assert.equal(negBridge.available("criticForward"), true, "criticForward unaffected by missing GPI GN / table");
        assert.throws(() => negBridge.gpiGnPropose(
          JSON.stringify({ n: 1, d: 1, m: 1, hasLogit: false, hasQuad: false, hasCritic: false, hasCriticBounds: false }),
          () => {},
          Array.from({ length: 8 }, () => f64p(Float64Array.of(0))),
          [i32p(Int32Array.of(1)), i32p(Int32Array.of(1))],
          Array.from({ length: 3 }, () => f64p(new Float64Array(1))),
          [i32p(new Int32Array(1)), i32p(new Int32Array(1)), i32p(new Int32Array(7)), i32p(new Int32Array(8))],
        ), /WASM_EXTRA_GPI_GN_UNAVAILABLE/);
      }
      assert.deepEqual(negBridge.counts("critic"), {}, "negative ABI call credits zero counters");
    } finally {
      negBridge.close();
      negRuntime.dispose();
    }
  }
});

