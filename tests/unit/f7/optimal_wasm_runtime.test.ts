import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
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

const SAMPLE_IR: ExpressionGraphIr = {
  version: "optimal-rust-ir/1.0",
  symbols: ["x0", "x1", "u"],
  nodes: [
    { op: "symbol", opcode: 1, a: 0, b: -1, c: 0, active: true },
    { op: "symbol", opcode: 1, a: 1, b: -1, c: 0, active: true },
    { op: "symbol", opcode: 1, a: 2, b: -1, c: 0, active: true },
    { op: "*", opcode: 6, a: 0, b: 1, c: 0, active: true },
    { op: "sin", opcode: 9, a: 3, b: -1, c: 0, active: true },
    { op: "abs", opcode: 21, a: 2, b: -1, c: 0, active: true },
    { op: "+", opcode: 4, a: 4, b: 5, c: 0, active: true },
  ],
  outputs: [6],
};

test("F7 Phase 13 WASM runtime negotiates ABI, computes chunked VJP, and cancels without retry", async () => {
  const runtime = new OptimalWasmRuntime();
  assert.equal(runtime.report("python").engine_effective, "python");
  assert.equal(runtime.report("rust_wasm").engine_effective, "python");
  assert.equal(runtime.report("rust_wasm").fallback_reason, "wasm_unavailable");

  if (!existsSync(WASM_PATH)) {
    // Allow CI jobs without cargo build to still verify load/ABI fallback behavior.
    return;
  }

  const bytes = new Uint8Array(readFileSync(WASM_PATH));
  const status = await runtime.load({ wasmBytes: bytes });
  assert.equal(status.wasm_available, true);
  assert.equal(status.abi_version, OPTIMAL_WASM_ABI_VERSION);
  assert.equal(status.engine_effective, "rust_wasm");
  assert.equal(status.fallback_reason, null);

  const xy = new Float64Array([0.6, -0.5, 0.0, -0.4, 0.7, 0.25]);
  const cot = new Float64Array([1.5, -0.8]);
  const progress: Array<[number, number]> = [];
  const { values, vjp } = runtime.evalTapeVjp(SAMPLE_IR, xy, cot, {
    chunkRows: 1,
    onProgress: (done, total) => progress.push([done, total]),
  });
  assert.deepEqual(progress, [
    [1, 2],
    [2, 2],
  ]);
  assert.ok(Math.abs(values[0] - Math.sin(-0.3)) < 1e-13);
  assert.ok(Math.abs(vjp[0] - 1.5 * Math.cos(-0.3) * -0.5) < 1e-12);
  assert.equal(vjp[2], 0.0);

  // Cancellation stops immediately and never retries.
  const controller = { aborted: true };
  assert.throws(
    () => runtime.evalTapeVjp(SAMPLE_IR, xy, cot, { signal: controller }),
    /CANCELLED/,
  );

  runtime.dispose();
  assert.equal(runtime.available, false);
});

test("F7 Phase 13 WASM runtime falls back cleanly to Python on HTTP failure or ABI mismatch", async () => {
  const httpFail = new OptimalWasmRuntime();
  const res1 = await httpFail.load({
    wasmUrl: "./optimal_control_rust.wasm",
    fetchImpl: (async () => ({ ok: false, status: 404 })) as unknown as typeof fetch,
  });
  assert.equal(res1.engine_effective, "python");
  assert.equal(res1.fallback_reason, "load_failed_http_404");

  const badAbi = new OptimalWasmRuntime();
  const res2 = await badAbi.load({
    wasmBytes: new Uint8Array([0, 97, 115, 109]),
    instantiateImpl: async () =>
      ({
        instance: {
          exports: {
            memory: new WebAssembly.Memory({ initial: 1 }),
            cl_abi_version: () => 999,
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
  assert.equal(res2.engine_effective, "python");
  assert.equal(res2.abi_version, 999);
  assert.equal(res2.fallback_reason, "incompatible_abi");
});
