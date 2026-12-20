import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  OPTIMAL_WASM_ABI_VERSION,
  OptimalWasmRuntime,
  type ExpressionGraphIr,
} from "../../../web/worker/optimal_wasm_runtime.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WASM_PATH = path.resolve(
  __dirname,
  "../../../control_lab/optimization/optimal_control/rust/target/wasm32-unknown-unknown/release/optimal_control_rust.wasm",
);

// 1D dynamics: x' = -x + u  (symbols: x, u)
const LINEAR_1D_IR: ExpressionGraphIr = {
  version: "optimal-rust-ir/1.0",
  symbols: ["x", "u"],
  nodes: [
    { op: "symbol", opcode: 1, a: 0, b: -1, c: 0, active: true },
    { op: "symbol", opcode: 1, a: 1, b: -1, c: 0, active: true },
    { op: "neg", opcode: 3, a: 0, b: -1, c: 0, active: true },
    { op: "+", opcode: 4, a: 2, b: 1, c: 0, active: true },
  ],
  outputs: [3],
};

// 1D integrator dynamics: x' = u (symbols: x, u)
const INTEGRATOR_1D_IR: ExpressionGraphIr = {
  version: "optimal-rust-ir/1.0",
  symbols: ["x", "u"],
  nodes: [
    { op: "symbol", opcode: 1, a: 0, b: -1, c: 0, active: true },
    { op: "symbol", opcode: 1, a: 1, b: -1, c: 0, active: true },
  ],
  outputs: [1],
};

test("WP-14 ABI: exercises all 5 real WASM exports (tape, vi, actor, transport, howard)", async () => {
  const bytes = new Uint8Array(readFileSync(WASM_PATH));
  const rt = new OptimalWasmRuntime();
  const rep = await rt.load({ wasmBytes: bytes });

  assert.equal(rep.wasm_available, true);
  assert.equal(rep.abi_version, OPTIMAL_WASM_ABI_VERSION);
  assert.equal(rep.engine_effective, "rust_wasm");
  assert.equal(rep.fallback_reason, null);
  assert.deepEqual(rep.supported_stages, ["tape", "vi", "actor", "howard", "transport"]);
  assert.equal(rt.hasCapability("tape"), true);
  assert.equal(rt.hasCapability("vi"), true);
  assert.equal(rt.hasCapability("actor"), true);
  assert.equal(rt.hasCapability("howard"), true);
  assert.equal(rt.hasCapability("transport"), true);

  // 1. Tape VJP: f(x, u) = -x + u -> df/dx = -1, df/du = +1
  const tape = rt.evalTapeVjp(
    LINEAR_1D_IR,
    new Float64Array([0.4, 0.9, -0.2, 0.5]),
    new Float64Array([2.0, -3.0]),
  );
  assert.ok(Math.abs(tape.values[0] - 0.5) < 1e-14);
  assert.ok(Math.abs(tape.vjp[0] - -2.0) < 1e-14);
  assert.ok(Math.abs(tape.vjp[1] - 2.0) < 1e-14);
  assert.ok(Math.abs(tape.vjp[2] - 3.0) < 1e-14);
  assert.ok(Math.abs(tape.vjp[3] - -3.0) < 1e-14);

  // 2. VI RK4 batch: x' = -x + u, x0=0.5, u=0 -> x(dt) = 0.5 * exp(-dt)
  const dt = 0.1;
  const vi = rt.evalViRk4Batch({
    dynIr: LINEAR_1D_IR,
    xBatch: new Float64Array([0.5, 0.05]),
    uBatch: new Float64Array([0.0, 0.0]),
    d: 1,
    m: 1,
    dt,
    substeps: 4,
    xLo: new Float64Array([-1.0]),
    xHi: new Float64Array([1.0]),
    tLo: new Float64Array([-0.1]),
    tHi: new Float64Array([0.1]),
  });
  assert.ok(Math.abs(vi.nextStates[0] - 0.5 * Math.exp(-dt)) < 1e-8);
  assert.ok(Math.abs(vi.costs[0] - dt) < 1e-12);
  assert.equal(vi.admissible[0], 1);
  assert.equal(vi.terminalHit[0], 0);
  assert.equal(vi.terminalHit[1], 1);

  // 3. Actor RK4 VJP: verify dx0 = exp(-dt), du = 1 - exp(-dt)
  const act = rt.evalActorRk4Vjp({
    dynIr: LINEAR_1D_IR,
    x0: new Float64Array([0.5]),
    u: new Float64Array([0.2]),
    cotX: new Float64Array([1.0]),
    cotCost: 0.0,
    dt,
    substeps: 4,
  });
  assert.ok(Math.abs(act.dx0[0] - Math.exp(-dt)) < 1e-8);
  assert.ok(Math.abs(act.du[0] - (1.0 - Math.exp(-dt))) < 1e-8);

  // 4. Uniform transport -> 5. Howard solve chained directly in WASM
  const n = 11;
  const nodes = new Float64Array(n);
  const targetMask = new Int32Array(n);
  const bvals = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    nodes[i] = -1.0 + (2.0 * i) / (n - 1);
    targetMask[i] = Math.abs(nodes[i]) <= 0.15 ? 1 : 0;
    bvals[i] = 0.0;
  }
  const actions = new Float64Array([-1.0, 0.0, 1.0]);
  const tr = rt.buildUniformTransport({
    dynIr: INTEGRATOR_1D_IR,
    points: new Int32Array([n]),
    xLo: new Float64Array([-1.0]),
    xHi: new Float64Array([1.0]),
    nodes,
    actions,
    d: 1,
    m: 1,
    dt: 0.2,
  });
  assert.equal(tr.picardFailures, 0);

  const admI32 = new Int32Array(tr.admissible.length);
  for (let i = 0; i < tr.admissible.length; i++) {
    admI32[i] = tr.admissible[i];
  }
  const hw = rt.solveHoward({
    n,
    a: 3,
    k: 2,
    targetMask,
    boundaryValues: bvals,
    admissible: admI32,
    costs: tr.costs,
    indices: tr.indices,
    weights: tr.weights,
    tol: 1e-10,
    maxPi: 40,
    maxVi: 500,
  });
  assert.equal(hw.status, "converged");
  assert.ok(hw.fixed_residual <= 1e-10);
  assert.ok(hw.bellman_residual <= 1e-10);
  assert.equal(hw.history.length, hw.policy_iterations);
  // Left of target moves right (+1 => action 2), right of target moves left (-1 => action 0)
  assert.equal(hw.policy[0], 2);
  assert.equal(hw.policy[n - 1], 0);
  assert.equal(hw.values[5], 0.0);

  // Verify observed operation counters incremented for every export
  const counts = rt.getOperationCounts();
  assert.equal(counts.wasm_tape_calls, 1);
  assert.equal(counts.wasm_vi_batches, 1);
  assert.equal(counts.wasm_actor_vjp_calls, 1);
  assert.equal(counts.wasm_transport_tables, 1);
  assert.equal(counts.wasm_howard_solves, 1);

  rt.dispose();
});

test("WP-14 reload invalidation: success followed by HTTP 404 / bad ABI / missing exports clears prior state", async () => {
  const bytes = new Uint8Array(readFileSync(WASM_PATH));
  const rt = new OptimalWasmRuntime();

  // First load succeeds
  const ok = await rt.load({ wasmBytes: bytes });
  assert.equal(ok.wasm_available, true);
  assert.equal(ok.engine_effective, "rust_wasm");
  assert.equal(ok.fallback_reason, null);

  // Second load on SAME instance fails with HTTP 404 (P13-2 counterexample)
  const fail404 = await rt.load({
    wasmUrl: "./missing.wasm",
    fetchImpl: async () => new Response(null, { status: 404 }),
  });
  assert.equal(fail404.wasm_available, false);
  assert.equal(fail404.engine_effective, "python");
  assert.equal(fail404.fallback_reason, "load_failed_http_404");
  assert.deepEqual(fail404.supported_stages, []);
  assert.throws(
    () => rt.evalTapeVjp(LINEAR_1D_IR, new Float64Array([0.1, 0.2]), new Float64Array([1.0])),
    /unavailable/,
  );

  // Reload succeeds again, then fails with incompatible ABI on SAME instance
  const ok2 = await rt.load({ wasmBytes: bytes });
  assert.equal(ok2.wasm_available, true);
  const badAbi = await rt.load({
    wasmBytes: new Uint8Array([0, 97, 115, 109]),
    instantiateImpl: async () =>
      ({
        instance: {
          exports: {
            memory: new WebAssembly.Memory({ initial: 1 }),
            cl_abi_version: () => 42,
            cl_alloc_f64: () => 0,
            cl_free_f64: () => {},
            cl_alloc_i32: () => 0,
            cl_free_i32: () => {},
            cl_tape_eval_vjp: () => 0,
          },
        },
        module: {} as WebAssembly.Module,
      }) as WebAssembly.WebAssemblyInstantiatedSource,
  });
  assert.equal(badAbi.wasm_available, false);
  assert.equal(badAbi.engine_effective, "python");
  assert.equal(badAbi.fallback_reason, "incompatible_abi");
  assert.equal(badAbi.abi_version, 42);

  // Reload succeeds again, then fails with missing exports on SAME instance
  await rt.load({ wasmBytes: bytes });
  const missing = await rt.load({
    wasmBytes: new Uint8Array([0, 97, 115, 109]),
    instantiateImpl: async () =>
      ({
        instance: { exports: { memory: new WebAssembly.Memory({ initial: 1 }) } },
        module: {} as WebAssembly.Module,
      }) as WebAssembly.WebAssemblyInstantiatedSource,
  });
  assert.equal(missing.wasm_available, false);
  assert.equal(missing.engine_effective, "python");
  assert.equal(missing.fallback_reason, "missing_exports");
});

test("WP-14 cancellation, late-result suppression, and size validation", async () => {
  const bytes = new Uint8Array(readFileSync(WASM_PATH));
  const rt = new OptimalWasmRuntime();
  await rt.load({ wasmBytes: bytes });

  // Size mismatch rejected before calling WASM
  assert.throws(
    () => rt.evalTapeVjp(LINEAR_1D_IR, new Float64Array([0.1]), new Float64Array([1.0])),
    /VALIDATION_ERROR/,
  );

  // Superseded task cannot deliver late results
  rt.beginTask("task-1");
  rt.beginTask("task-2");
  assert.throws(
    () =>
      rt.evalTapeVjp(LINEAR_1D_IR, new Float64Array([0.1, 0.2]), new Float64Array([1.0]), {
        taskId: "task-1",
      }),
    /CANCELLED/,
  );

  // Cancelled mid-chunk via onProgress suppresses completion
  rt.beginTask("task-3");
  const signal = { aborted: false };
  assert.throws(
    () =>
      rt.evalViRk4Batch(
        {
          dynIr: LINEAR_1D_IR,
          xBatch: new Float64Array([0.1, 0.2, 0.3]),
          uBatch: new Float64Array([0.0, 0.0, 0.0]),
          d: 1,
          m: 1,
          dt: 0.1,
          substeps: 2,
          xLo: new Float64Array([-1.0]),
          xHi: new Float64Array([1.0]),
          tLo: new Float64Array([-0.1]),
          tHi: new Float64Array([0.1]),
        },
        {
          taskId: "task-3",
          chunkRows: 1,
          signal,
          onProgress: () => {
            signal.aborted = true;
          },
        },
      ),
    /CANCELLED/,
  );
  rt.dispose();
});
