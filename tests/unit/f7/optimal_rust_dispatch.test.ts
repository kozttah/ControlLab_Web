import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  DEFAULT_PREVIEW_WASM_RELATIVE_PATH,
  OptimalRustDispatcher,
  resolvePreviewWasmUrl,
} from "../../../web/worker/optimal_rust_dispatch.ts";
import { PyodideWorkerRuntime } from "../../../web/worker/pyodide_worker.ts";
import type { ExpressionGraphIr } from "../../../web/worker/optimal_wasm_runtime.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WASM_PATH = path.resolve(
  __dirname,
  "../../../control_lab/optimization/optimal_control/rust/target/wasm32-unknown-unknown/release/optimal_control_rust.wasm",
);

const INTEGRATOR_1D_IR: ExpressionGraphIr = {
  version: "optimal-rust-ir/1.0",
  symbols: ["x", "u"],
  nodes: [
    { op: "symbol", opcode: 1, a: 0, b: -1, c: 0, active: true },
    { op: "symbol", opcode: 1, a: 1, b: -1, c: 0, active: true },
  ],
  outputs: [1],
};

const STIFF_1D_IR: ExpressionGraphIr = {
  version: "optimal-rust-ir/1.0",
  symbols: ["x", "u"],
  nodes: [
    { op: "symbol", opcode: 1, a: 0, b: -1, c: 0, active: true },
    { op: "symbol", opcode: 1, a: 1, b: -1, c: 0, active: true },
    { op: "const", opcode: 0, a: -1, b: -1, c: -30.0, active: false },
    { op: "*", opcode: 6, a: 2, b: 0, c: 0, active: true },
    { op: "+", opcode: 4, a: 3, b: 1, c: 0, active: true },
  ],
  outputs: [4],
};

function makeGridProblem(dynIr: ExpressionGraphIr, dt: number) {
  const n = 11;
  const nodes = new Float64Array(n);
  const targetMask = new Int32Array(n);
  const bvals = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    nodes[i] = -1.0 + (2.0 * i) / (n - 1);
    targetMask[i] = Math.abs(nodes[i]) <= 0.15 ? 1 : 0;
  }
  return {
    transportInput: {
      dynIr,
      points: new Int32Array([n]),
      xLo: new Float64Array([-1.0]),
      xHi: new Float64Array([1.0]),
      nodes,
      actions: new Float64Array([-1.0, 0.0, 1.0]),
      d: 1,
      m: 1,
      dt,
    },
    howardFactory: (tr: {
      admissible: Uint8Array;
      costs: Float64Array;
      indices: Int32Array;
      weights: Float64Array;
      terminalSuccessors: Float64Array | null;
    }) => {
      const adm = new Int32Array(tr.admissible.length);
      for (let i = 0; i < tr.admissible.length; i++) adm[i] = tr.admissible[i];
      return {
        n,
        a: 3,
        k: 2,
        targetMask,
        boundaryValues: bvals,
        admissible: adm,
        costs: tr.costs,
        indices: tr.indices,
        weights: tr.weights,
        terminalSuccessors: tr.terminalSuccessors,
        tol: 1e-10,
        maxPi: 40,
        maxVi: 500,
      };
    },
  };
}

test("WP-17 preview relative URL resolution and PyodideWorkerRuntime integration", () => {
  assert.equal(
    resolvePreviewWasmUrl("https://kozttah.github.io/ControlLab_Web/preview/"),
    "https://kozttah.github.io/ControlLab_Web/preview/wasm/optimal_control_rust.wasm",
  );
  assert.equal(
    resolvePreviewWasmUrl("http://127.0.0.1:4173/index.html"),
    "http://127.0.0.1:4173/wasm/optimal_control_rust.wasm",
  );
  assert.equal(resolvePreviewWasmUrl(undefined), DEFAULT_PREVIEW_WASM_RELATIVE_PATH);

  const runtime = new PyodideWorkerRuntime({
    origin: "https://kozttah.github.io/ControlLab_Web/preview/",
    postMessage: () => {},
  });
  assert.equal(
    runtime.optimalRust.getWasmUrl(),
    "https://kozttah.github.io/ControlLab_Web/preview/wasm/optimal_control_rust.wasm",
  );
  runtime.optimalRust.dispose();
});

test("WP-17 executes both grid and two-stage meshless flows through real WASM with observed provenance", async () => {
  const bytes = new Uint8Array(readFileSync(WASM_PATH));
  const dispatcher = new OptimalRustDispatcher({ wasmBytes: bytes, forceWasm: true });

  // 1. Grid solve (transport -> Howard)
  const gridProgress: Array<{ stage: string; completed: number; total: number }> = [];
  const grid = makeGridProblem(INTEGRATOR_1D_IR, 0.2);
  let fallbackCalled = false;
  const gridRes = await dispatcher.runGridSolve({
    ctx: {
      taskId: "grid-task-1",
      engineRequested: "rust_wasm",
      onProgress: (ev) => gridProgress.push(ev),
    },
    transportInput: grid.transportInput,
    howardFactory: grid.howardFactory,
    pythonFallback: () => {
      fallbackCalled = true;
      return "py";
    },
  });
  assert.equal(fallbackCalled, false);
  assert.equal(gridRes.mode, "rust_wasm");
  assert.equal(gridRes.howard?.status, "converged");
  assert.equal(gridRes.engine_provenance.engine_effective, "rust_wasm");
  assert.equal(gridRes.engine_provenance.executed_in_rust, true);
  assert.equal(gridRes.engine_provenance.operation_counts.wasm_transport_tables, 1);
  assert.equal(gridRes.engine_provenance.operation_counts.wasm_howard_solves, 1);
  assert.equal(gridProgress.length, 3);

  // 2. Meshless stage 1 (critic_vi) + stage 2 (actor_refine with snapshot resume)
  const criticRes = await dispatcher.runMeshlessStage({
    ctx: { taskId: "mesh-critic-1", engineRequested: "rust_wasm" },
    phase: "critic",
    criticSnapshotHash: "sha256-critic-snap-001",
    viInput: {
      dynIr: INTEGRATOR_1D_IR,
      xBatch: new Float64Array([-0.5, 0.5]),
      uBatch: new Float64Array([1.0, -1.0]),
      d: 1,
      m: 1,
      dt: 0.1,
      substeps: 2,
      xLo: new Float64Array([-1.0]),
      xHi: new Float64Array([1.0]),
      tLo: new Float64Array([-0.1]),
      tHi: new Float64Array([0.1]),
    },
    pythonFallback: () => "py",
  });
  assert.equal(criticRes.mode, "hybrid");
  assert.equal(criticRes.criticSnapshotHash, "sha256-critic-snap-001");
  assert.equal(criticRes.engine_provenance.stages.critic_vi.operation_counts.wasm_vi_batches, 1);

  const actorRes = await dispatcher.runMeshlessStage({
    ctx: { taskId: "mesh-actor-1", engineRequested: "rust_wasm" },
    phase: "actor",
    criticSnapshotHash: criticRes.criticSnapshotHash,
    actorVjpInputs: [
      {
        dynIr: INTEGRATOR_1D_IR,
        x0: new Float64Array([0.4]),
        u: new Float64Array([-1.0]),
        cotX: new Float64Array([1.0]),
        cotCost: 0.0,
        dt: 0.1,
        substeps: 2,
      },
    ],
    pythonFallback: () => "py",
  });
  assert.equal(actorRes.mode, "hybrid");
  assert.equal(actorRes.criticSnapshotHash, "sha256-critic-snap-001");
  assert.equal(actorRes.engine_provenance.stages.actor_refine.operation_counts.wasm_actor_vjp_calls, 1);

  // 3. Restart resets runtime cleanly and reloads
  dispatcher.restart();
  assert.equal(dispatcher.getRuntime().available, false);
  const reloaded = await dispatcher.ensureLoaded();
  assert.equal(reloaded.wasm_available, true);
  assert.equal(dispatcher.getRuntime().getOperationCounts().wasm_howard_solves, 0);
  dispatcher.dispose();
});

test("WP-17 forced-WASM fails closed when WASM is missing, explicit recovery works when non-forced, and cancellation never retries", async () => {
  const bytes = new Uint8Array(readFileSync(WASM_PATH));

  // Forced-WASM MUST fail when WASM returns HTTP 404
  const forcedMissing = new OptimalRustDispatcher({
    wasmUrl: "./wasm/missing.wasm",
    fetchImpl: async () => new Response(null, { status: 404 }),
    forceWasm: true,
  });
  const grid = makeGridProblem(INTEGRATOR_1D_IR, 0.2);
  await assert.rejects(
    () =>
      forcedMissing.runGridSolve({
        ctx: { taskId: "forced-404", engineRequested: "rust_wasm" },
        transportInput: grid.transportInput,
        howardFactory: grid.howardFactory,
        pythonFallback: () => "should_not_run",
      }),
    /WASM_FORCED_EXECUTION_FAILED:load_failed_http_404/,
  );

  // Non-forced stiff Picard failure triggers explicit Python recovery
  const nonForced = new OptimalRustDispatcher({ wasmBytes: bytes, forceWasm: false });
  const stiff = makeGridProblem(STIFF_1D_IR, 0.2);
  let recoveredReason = "";
  const stiffRes = await nonForced.runGridSolve({
    ctx: { taskId: "stiff-recover", engineRequested: "rust_wasm" },
    transportInput: stiff.transportInput,
    howardFactory: stiff.howardFactory,
    pythonFallback: (reason) => {
      recoveredReason = reason;
      return "python_recovered";
    },
  });
  assert.equal(stiffRes.mode, "python");
  assert.equal(stiffRes.pythonResult, "python_recovered");
  assert.ok(recoveredReason.startsWith("picard_failures_"));
  assert.equal(stiffRes.engine_provenance.engine_effective, "python");
  assert.ok(stiffRes.engine_provenance.fallback_reason?.startsWith("picard_failures_"));

  // Cancelled task MUST throw CANCELLED and NEVER invoke pythonFallback
  let cancelFallbackCalled = false;
  await assert.rejects(
    () =>
      nonForced.runGridSolve({
        ctx: {
          taskId: "cancelled-task",
          engineRequested: "rust_wasm",
          signal: { aborted: true },
        },
        transportInput: grid.transportInput,
        howardFactory: grid.howardFactory,
        pythonFallback: () => {
          cancelFallbackCalled = true;
          return "never";
        },
      }),
    /CANCELLED/,
  );
  assert.equal(cancelFallbackCalled, false);
  nonForced.dispose();
});
