/**
 * On-demand WebAssembly runtime adapter for the Phase 13 Rust optimal-control kernel.
 *
 * Negotiates ABI version, refreshes TypedArray views after every allocation to stay
 * safe across linear-memory growth, frees buffers deterministically in `finally`,
 * and falls back cleanly to Python on load/ABI failure without retrying cancellations.
 */

export const OPTIMAL_WASM_ABI_VERSION = 1;

export type OptimalEngineChoice = "python" | "rust_wasm" | "auto";

export interface OptimalEngineReport {
  engine_requested: OptimalEngineChoice;
  engine_effective: "python" | "rust_wasm";
  abi_version: number | null;
  wasm_available: boolean;
  fallback_reason: string | null;
}

export interface ExpressionGraphIr {
  version: string;
  symbols: readonly string[];
  nodes: ReadonlyArray<{
    op: string;
    opcode: number;
    a: number;
    b: number;
    c: number;
    active: boolean;
  }>;
  outputs: readonly number[];
}

interface OptimalWasmExports {
  memory: WebAssembly.Memory;
  cl_abi_version(): number;
  cl_alloc_f64(len: number): number;
  cl_free_f64(ptr: number, len: number): void;
  cl_alloc_i32(len: number): number;
  cl_free_i32(ptr: number, len: number): void;
  cl_tape_eval_vjp(
    numSymbols: number,
    nNodes: number,
    nOutputs: number,
    nRows: number,
    opcodesPtr: number,
    argAPtr: number,
    argBPtr: number,
    constsPtr: number,
    activePtr: number,
    outputsPtr: number,
    xyPtr: number,
    cotPtr: number,
    outPtr: number,
    dxPtr: number,
  ): number;
}

export interface OptimalWasmLoaderOptions {
  wasmUrl?: string;
  wasmBytes?: ArrayBuffer | Uint8Array;
  fetchImpl?: typeof fetch;
  instantiateImpl?: (bytes: BufferSource) => Promise<WebAssembly.WebAssemblyInstantiatedSource>;
}

export class OptimalWasmRuntime {
  private exports: OptimalWasmExports | null = null;
  private abiVersion: number | null = null;
  private fallbackReason: string | null = null;
  private disposed = false;

  get available(): boolean {
    return this.exports !== null && !this.disposed;
  }

  report(requested: OptimalEngineChoice = "python"): OptimalEngineReport {
    const useWasm = (requested === "rust_wasm" || requested === "auto") && this.available;
    return {
      engine_requested: requested,
      engine_effective: useWasm ? "rust_wasm" : "python",
      abi_version: this.abiVersion,
      wasm_available: this.available,
      fallback_reason:
        requested === "rust_wasm" && !this.available
          ? (this.fallbackReason ?? "wasm_unavailable")
          : null,
    };
  }

  async load(options: OptimalWasmLoaderOptions): Promise<OptimalEngineReport> {
    if (this.disposed) {
      this.fallbackReason = "runtime_disposed";
      return this.report("rust_wasm");
    }
    try {
      let bytes: BufferSource;
      if (options.wasmBytes) {
        bytes = options.wasmBytes;
      } else if (options.wasmUrl) {
        const fetcher = options.fetchImpl ?? fetch;
        const resp = await fetcher(options.wasmUrl);
        if (!resp.ok) {
          this.fallbackReason = `load_failed_http_${resp.status}`;
          return this.report("rust_wasm");
        }
        bytes = await resp.arrayBuffer();
      } else {
        this.fallbackReason = "missing_wasm_source";
        return this.report("rust_wasm");
      }

      const inst = options.instantiateImpl
        ? await options.instantiateImpl(bytes)
        : await WebAssembly.instantiate(bytes, {});
      const raw = inst.instance.exports as unknown as Partial<OptimalWasmExports>;
      if (
        !raw.memory ||
        typeof raw.cl_abi_version !== "function" ||
        typeof raw.cl_alloc_f64 !== "function" ||
        typeof raw.cl_free_f64 !== "function" ||
        typeof raw.cl_alloc_i32 !== "function" ||
        typeof raw.cl_free_i32 !== "function" ||
        typeof raw.cl_tape_eval_vjp !== "function"
      ) {
        this.fallbackReason = "missing_exports";
        return this.report("rust_wasm");
      }
      const abi = raw.cl_abi_version();
      if (abi !== OPTIMAL_WASM_ABI_VERSION) {
        this.abiVersion = abi;
        this.fallbackReason = "incompatible_abi";
        return this.report("rust_wasm");
      }
      this.exports = raw as OptimalWasmExports;
      this.abiVersion = abi;
      this.fallbackReason = null;
      return this.report("rust_wasm");
    } catch {
      this.exports = null;
      this.fallbackReason = "load_failed";
      return this.report("rust_wasm");
    }
  }

  evalTapeVjp(
    ir: ExpressionGraphIr,
    xy: Float64Array,
    cotangent: Float64Array,
    options?: {
      chunkRows?: number;
      signal?: { aborted: boolean };
      onProgress?: (doneRows: number, totalRows: number) => void;
    },
  ): { values: Float64Array; vjp: Float64Array } {
    if (!this.exports || this.disposed) {
      throw new Error("WASM runtime unavailable");
    }
    if (options?.signal?.aborted) {
      throw new Error("CANCELLED");
    }
    const numSymbols = ir.symbols.length;
    const nNodes = ir.nodes.length;
    const nOutputs = ir.outputs.length;
    if (numSymbols <= 0 || nNodes <= 0 || nOutputs <= 0 || xy.length % numSymbols !== 0) {
      throw new Error("VALIDATION_ERROR");
    }
    const totalRows = xy.length / numSymbols;
    if (cotangent.length !== totalRows * nOutputs) {
      throw new Error("VALIDATION_ERROR");
    }

    const ex = this.exports;
    const opPtr = ex.cl_alloc_i32(nNodes);
    const aPtr = ex.cl_alloc_i32(nNodes);
    const bPtr = ex.cl_alloc_i32(nNodes);
    const cPtr = ex.cl_alloc_f64(nNodes);
    const actPtr = ex.cl_alloc_i32(nNodes);
    const outIdxPtr = ex.cl_alloc_i32(nOutputs);

    const chunkSize = Math.max(1, Math.min(totalRows, options?.chunkRows ?? totalRows));
    const xyPtr = ex.cl_alloc_f64(chunkSize * numSymbols);
    const cotPtr = ex.cl_alloc_f64(chunkSize * nOutputs);
    const resPtr = ex.cl_alloc_f64(chunkSize * nOutputs);
    const dxPtr = ex.cl_alloc_f64(chunkSize * numSymbols);

    try {
      // Acquire views AFTER all allocations so memory.grow cannot detach them.
      const i32 = () => new Int32Array(ex.memory.buffer);
      const f64 = () => new Float64Array(ex.memory.buffer);

      const opView = i32().subarray(opPtr >> 2, (opPtr >> 2) + nNodes);
      const aView = i32().subarray(aPtr >> 2, (aPtr >> 2) + nNodes);
      const bView = i32().subarray(bPtr >> 2, (bPtr >> 2) + nNodes);
      const cView = f64().subarray(cPtr >> 3, (cPtr >> 3) + nNodes);
      const actView = i32().subarray(actPtr >> 2, (actPtr >> 2) + nNodes);
      const outIdxView = i32().subarray(outIdxPtr >> 2, (outIdxPtr >> 2) + nOutputs);

      for (let i = 0; i < nNodes; i++) {
        opView[i] = ir.nodes[i].opcode;
        aView[i] = ir.nodes[i].a;
        bView[i] = ir.nodes[i].b;
        cView[i] = ir.nodes[i].c;
        actView[i] = ir.nodes[i].active ? 1 : 0;
      }
      for (let j = 0; j < nOutputs; j++) {
        outIdxView[j] = ir.outputs[j];
      }

      const values = new Float64Array(totalRows * nOutputs);
      const vjp = new Float64Array(totalRows * numSymbols);

      for (let start = 0; start < totalRows; start += chunkSize) {
        if (options?.signal?.aborted) {
          throw new Error("CANCELLED");
        }
        const count = Math.min(chunkSize, totalRows - start);
        f64().set(xy.subarray(start * numSymbols, (start + count) * numSymbols), xyPtr >> 3);
        f64().set(cotangent.subarray(start * nOutputs, (start + count) * nOutputs), cotPtr >> 3);

        const rc = ex.cl_tape_eval_vjp(
          numSymbols,
          nNodes,
          nOutputs,
          count,
          opPtr,
          aPtr,
          bPtr,
          cPtr,
          actPtr,
          outIdxPtr,
          xyPtr,
          cotPtr,
          resPtr,
          dxPtr,
        );
        if (rc !== 0) {
          throw new Error(`WASM_TAPE_ERROR_${rc}`);
        }
        // Re-read memory.buffer in case internal scratch Vec grew linear memory.
        const memF64 = f64();
        values.set(
          memF64.subarray(resPtr >> 3, (resPtr >> 3) + count * nOutputs),
          start * nOutputs,
        );
        vjp.set(
          memF64.subarray(dxPtr >> 3, (dxPtr >> 3) + count * numSymbols),
          start * numSymbols,
        );
        options?.onProgress?.(start + count, totalRows);
      }
      return { values, vjp };
    } finally {
      ex.cl_free_f64(dxPtr, chunkSize * numSymbols);
      ex.cl_free_f64(resPtr, chunkSize * nOutputs);
      ex.cl_free_f64(cotPtr, chunkSize * nOutputs);
      ex.cl_free_f64(xyPtr, chunkSize * numSymbols);
      ex.cl_free_i32(outIdxPtr, nOutputs);
      ex.cl_free_i32(actPtr, nNodes);
      ex.cl_free_f64(cPtr, nNodes);
      ex.cl_free_i32(bPtr, nNodes);
      ex.cl_free_i32(aPtr, nNodes);
      ex.cl_free_i32(opPtr, nNodes);
    }
  }

  dispose(): void {
    this.exports = null;
    this.disposed = true;
  }
}
