import { openScientificWasmBridge } from "./scientific_wasm.ts";
import { ACTOR_RESIDENT_DEFAULT_BUDGET, openMeshlessExtras } from "./meshless_extra_wasm.ts";
import { MeshlessTrace } from "./meshless_trace.ts";
/**
 * On-demand WebAssembly runtime adapter for the Phase 13 Rust optimal-control kernel.
 *
 * Exposes all five Rust WASM capabilities (`tape`, `vi`, `actor`, `howard`, `transport`),
 * validates ABI version and per-capability exports, invalidates prior runtime state on any
 * failed reload, refreshes TypedArray views across linear-memory growth, frees all scratch
 * allocations deterministically in `finally`, and suppresses cancelled / late results.
 */

export const OPTIMAL_WASM_ABI_VERSION = 1;
// Private build-time experiment. The released Worker constructs the runtime
// without arguments; only a separately pinned F9 test build may flip this.
const ACTOR_RESIDENCY_EXPERIMENT = false;
interface ActorResidencyExperiment {
  enabled: boolean;
  budgetBytes?: number;
}

export type OptimalEngineChoice = "python" | "rust_wasm" | "auto";
export type WasmCapability = "tape" | "vi" | "actor" | "howard" | "transport";

export interface OptimalEngineReport {
  engine_requested: OptimalEngineChoice;
  engine_effective: "python" | "rust_wasm";
  abi_version: number | null;
  wasm_available: boolean;
  fallback_reason: string | null;
  supported_stages?: WasmCapability[];
  capabilities?: Record<WasmCapability, boolean>;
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

export interface WasmExecutionOptions {
  chunkRows?: number;
  signal?: { aborted: boolean };
  taskId?: string;
  onProgress?: (done: number, total: number) => void;
}

export interface ViRk4BatchInput {
  dynIr: ExpressionGraphIr;
  costIr?: ExpressionGraphIr | null;
  xBatch: Float64Array;
  uBatch: Float64Array;
  d: number;
  m: number;
  dt: number;
  substeps: number;
  xLo: Float64Array;
  xHi: Float64Array;
  tLo: Float64Array;
  tHi: Float64Array;
}

export interface ViRk4BatchResult {
  nextStates: Float64Array;
  costs: Float64Array;
  admissible: Uint8Array;
  terminalHit: Uint8Array;
}

export interface ActorRk4VjpInput {
  dynIr: ExpressionGraphIr;
  costIr?: ExpressionGraphIr | null;
  x0: Float64Array;
  u: Float64Array;
  cotX: Float64Array;
  cotCost: number;
  dt: number;
  substeps: number;
}

export interface ActorRk4VjpResult {
  nextState: Float64Array;
  cost: number;
  dx0: Float64Array;
  du: Float64Array;
}

export interface HowardSolveInput {
  n: number;
  a: number;
  k: number;
  targetMask: Int32Array;
  boundaryValues: Float64Array;
  admissible: Int32Array;
  costs: Float64Array;
  indices: Int32Array;
  weights: Float64Array;
  terminalSuccessors?: Float64Array | null;
  initialValues?: Float64Array | null;
  tol: number;
  maxPi: number;
  maxVi: number;
}

export interface HowardHistoryEntry {
  iteration: number;
  value_iterations: number;
  fixed_residual: number;
  value_span: number;
  bellman_residual: number;
  mean_value: number;
  saturated_fraction: number;
  changed_actions: number;
}

export interface HowardSolveResult {
  values: Float64Array;
  policy: Int32Array;
  status: "converged" | "value_iteration_limit" | "policy_iteration_limit" | "policy_cycle";
  policy_iterations: number;
  value_iterations: number;
  fixed_residual: number;
  bellman_residual: number;
  residual: number;
  value_span: number;
  cycle_period: number | null;
  changed_actions: number;
  history: HowardHistoryEntry[];
}

export interface UniformTransportInput {
  dynIr: ExpressionGraphIr;
  costIr?: ExpressionGraphIr | null;
  points: Int32Array;
  xLo: Float64Array;
  xHi: Float64Array;
  nodes: Float64Array;
  actions: Float64Array;
  d: number;
  m: number;
  dt: number;
  maxPicard?: number;
  picardTol?: number;
  lqr?: {
    xeq: Float64Array;
    p: Float64Array;
    cmax: number;
  } | null;
}

export interface UniformTransportResult {
  admissible: Uint8Array;
  costs: Float64Array;
  indices: Int32Array;
  weights: Float64Array;
  terminalSuccessors: Float64Array | null;
  picardFailures: number;
}

export interface WasmOperationCounts {
  wasm_tape_calls: number;
  wasm_vi_batches: number;
  wasm_actor_vjp_calls: number;
  wasm_howard_solves: number;
  wasm_transport_tables: number;
}

interface OptimalWasmExports {
  memory: WebAssembly.Memory;
  cl_abi_version(): number;
  cl_alloc_f64(len: number): number;
  cl_free_f64(ptr: number, len: number): void;
  cl_alloc_i32(len: number): number;
  cl_free_i32(ptr: number, len: number): void;
  cl_tape_eval_vjp?(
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
  cl_vi_rk4_batch?(
    d: number,
    m: number,
    nRows: number,
    dt: number,
    substeps: number,
    dynNNodes: number,
    dynOpcodes: number,
    dynA: number,
    dynB: number,
    dynC: number,
    dynActive: number,
    dynOutputs: number,
    hasCost: number,
    costNNodes: number,
    costOpcodes: number,
    costA: number,
    costB: number,
    costC: number,
    costActive: number,
    costOutputs: number,
    xLoPtr: number,
    xHiPtr: number,
    tLoPtr: number,
    tHiPtr: number,
    xPtr: number,
    uPtr: number,
    outXPtr: number,
    outCostPtr: number,
    outAdmPtr: number,
    outTermPtr: number,
  ): number;
  cl_vi_rk4_retain_batch?(...args: number[]): number;
  cl_vi_rk4_domain_retain_batch?(...args: number[]): number;
  cl_vi_rk4_retained_vjp_batch?(...args: number[]): number;
  cl_actor_rk4_vjp_batch?(...args: number[]): number;
  cl_actor_rk4_vjp?(
    d: number,
    m: number,
    dt: number,
    substeps: number,
    dynNNodes: number,
    dynOpcodes: number,
    dynA: number,
    dynB: number,
    dynC: number,
    dynActive: number,
    dynOutputs: number,
    hasCost: number,
    costNNodes: number,
    costOpcodes: number,
    costA: number,
    costB: number,
    costC: number,
    costActive: number,
    costOutputs: number,
    x0Ptr: number,
    uPtr: number,
    cotXPtr: number,
    cotCost: number,
    outXPtr: number,
    outCostPtr: number,
    outDx0Ptr: number,
    outDuPtr: number,
  ): number;
  cl_howard_solve?(
    n: number,
    a: number,
    k: number,
    targetPtr: number,
    bvalsPtr: number,
    admPtr: number,
    costsPtr: number,
    indicesPtr: number,
    weightsPtr: number,
    hasTerminal: number,
    terminalPtr: number,
    hasInitial: number,
    initialPtr: number,
    tol: number,
    maxPi: number,
    maxVi: number,
    outValuesPtr: number,
    outPolicyPtr: number,
    outMetaPtr: number,
    outHistoryPtr: number,
  ): number;
  cl_sim_rk4_batch_v1?(...args: number[]): number;
  cl_terminal_lqr_batch?(...args: number[]): number;
  cl_transport_advance?(...args: number[]): number;
  cl_transport_uniform?(
    d: number,
    m: number,
    nNodes: number,
    nActions: number,
    dt: number,
    maxPicard: number,
    picardTol: number,
    dynNNodes: number,
    dynOpcodes: number,
    dynA: number,
    dynB: number,
    dynC: number,
    dynActive: number,
    dynOutputs: number,
    hasCost: number,
    costNNodes: number,
    costOpcodes: number,
    costA: number,
    costB: number,
    costC: number,
    costActive: number,
    costOutputs: number,
    pointsPtr: number,
    xLoPtr: number,
    xHiPtr: number,
    nodesPtr: number,
    actionsPtr: number,
    hasLqr: number,
    lqrXeqPtr: number,
    lqrPPtr: number,
    lqrCmax: number,
    outAdmPtr: number,
    outCostsPtr: number,
    outIndicesPtr: number,
    outWeightsPtr: number,
    outTerminalPtr: number,
  ): number;
}

export interface OptimalWasmLoaderOptions {
  wasmUrl?: string;
  wasmBytes?: ArrayBuffer | Uint8Array;
  fetchImpl?: typeof fetch;
  instantiateImpl?: (bytes: BufferSource) => Promise<WebAssembly.WebAssemblyInstantiatedSource>;
}

interface PackedIrPtrs {
  nNodes: number;
  opPtr: number;
  aPtr: number;
  bPtr: number;
  cPtr: number;
  actPtr: number;
  outPtr: number;
}

class WasmArena {
  private readonly ex: OptimalWasmExports;
  private readonly f64Allocs: Array<{ ptr: number; len: number }> = [];
  private readonly i32Allocs: Array<{ ptr: number; len: number }> = [];

  constructor(ex: OptimalWasmExports) {
    this.ex = ex;
  }

  allocF64(len: number): number {
    const safeLen = Math.max(1, len);
    const ptr = this.ex.cl_alloc_f64(safeLen);
    this.f64Allocs.push({ ptr, len: safeLen });
    return ptr;
  }

  allocI32(len: number): number {
    const safeLen = Math.max(1, len);
    const ptr = this.ex.cl_alloc_i32(safeLen);
    this.i32Allocs.push({ ptr, len: safeLen });
    return ptr;
  }

  writeF64(ptr: number, data: ArrayLike<number>): void {
    // Re-acquire view from current memory.buffer in case prior allocs grew memory.
    new Float64Array(this.ex.memory.buffer).set(data, ptr >> 3);
  }

  writeI32(ptr: number, data: ArrayLike<number>): void {
    new Int32Array(this.ex.memory.buffer).set(data, ptr >> 2);
  }

  // Borrow immediately for an explicit copy; never retain across a kernel/allocator call.
  viewF64(ptr: number, len: number): Float64Array {
    return new Float64Array(this.ex.memory.buffer, ptr, len);
  }

  viewI32(ptr: number, len: number): Int32Array {
    return new Int32Array(this.ex.memory.buffer, ptr, len);
  }

  readF64(ptr: number, len: number): Float64Array {
    const view = new Float64Array(this.ex.memory.buffer);
    return view.slice(ptr >> 3, (ptr >> 3) + len);
  }

  readI32(ptr: number, len: number): Int32Array {
    const view = new Int32Array(this.ex.memory.buffer);
    return view.slice(ptr >> 2, (ptr >> 2) + len);
  }

  packIr(ir: ExpressionGraphIr): PackedIrPtrs {
    const nNodes = ir.nodes.length;
    const nOutputs = ir.outputs.length;
    if (ir.symbols.length <= 0 || nNodes <= 0 || nOutputs <= 0) {
      throw new Error("VALIDATION_ERROR");
    }
    const opPtr = this.allocI32(nNodes);
    const aPtr = this.allocI32(nNodes);
    const bPtr = this.allocI32(nNodes);
    const cPtr = this.allocF64(nNodes);
    const actPtr = this.allocI32(nNodes);
    const outPtr = this.allocI32(nOutputs);

    const ops = new Int32Array(nNodes);
    const a = new Int32Array(nNodes);
    const b = new Int32Array(nNodes);
    const c = new Float64Array(nNodes);
    const act = new Int32Array(nNodes);
    const outs = new Int32Array(nOutputs);

    for (let i = 0; i < nNodes; i++) {
      ops[i] = ir.nodes[i].opcode;
      a[i] = ir.nodes[i].a;
      b[i] = ir.nodes[i].b;
      c[i] = ir.nodes[i].c;
      act[i] = ir.nodes[i].active ? 1 : 0;
    }
    for (let j = 0; j < nOutputs; j++) {
      outs[j] = ir.outputs[j];
    }

    this.writeI32(opPtr, ops);
    this.writeI32(aPtr, a);
    this.writeI32(bPtr, b);
    this.writeF64(cPtr, c);
    this.writeI32(actPtr, act);
    this.writeI32(outPtr, outs);

    return { nNodes, opPtr, aPtr, bPtr, cPtr, actPtr, outPtr };
  }

  freeAll(): void {
    for (let i = this.f64Allocs.length - 1; i >= 0; i--) {
      const a = this.f64Allocs[i];
      this.ex.cl_free_f64(a.ptr, a.len);
    }
    for (let i = this.i32Allocs.length - 1; i >= 0; i--) {
      const a = this.i32Allocs[i];
      this.ex.cl_free_i32(a.ptr, a.len);
    }
    this.f64Allocs.length = 0;
    this.i32Allocs.length = 0;
  }
}

function emptyCapabilities(): Record<WasmCapability, boolean> {
  return {
    tape: false,
    vi: false,
    actor: false,
    howard: false,
    transport: false,
  };
}

function emptyCounts(): WasmOperationCounts {
  return {
    wasm_tape_calls: 0,
    wasm_vi_batches: 0,
    wasm_actor_vjp_calls: 0,
    wasm_howard_solves: 0,
    wasm_transport_tables: 0,
  };
}

export class OptimalWasmRuntime {
  private exports: OptimalWasmExports | null = null;
  private abiVersion: number | null = null;
  private fallbackReason: string | null = null;
  private capabilities: Record<WasmCapability, boolean> = emptyCapabilities();
  private counts: WasmOperationCounts = emptyCounts();
  private disposed = false;
  private loadGeneration = 0;
  private activeTaskId: string | null = null;
  private cancelledTasks = new Set<string>();
  private readonly residentExperiment: boolean;
  private readonly residentBudget: number;
  private readonly residentSessions = new Set<() => void>();

  constructor(experiment: ActorResidencyExperiment = { enabled: ACTOR_RESIDENCY_EXPERIMENT }) {
    this.residentExperiment = experiment.enabled === true;
    const budget = experiment.budgetBytes ?? ACTOR_RESIDENT_DEFAULT_BUDGET;
    if (!Number.isSafeInteger(budget) || budget < 0 || budget > ACTOR_RESIDENT_DEFAULT_BUDGET) {
      throw new Error("WASM_EXTRA_RESIDENT_BUDGET");
    }
    this.residentBudget = budget;
  }

  private retireResidentSessions(): void {
    for (const retire of this.residentSessions) retire();
    this.residentSessions.clear();
  }

  get available(): boolean {
    return this.exports !== null && !this.disposed;
  }

  hasCapability(cap: WasmCapability): boolean {
    return this.available && this.capabilities[cap];
  }

  getOperationCounts(): WasmOperationCounts {
    return { ...this.counts };
  }

  resetOperationCounts(): void {
    this.counts = emptyCounts();
  }

  beginTask(taskId: string): void {
    if (this.residentExperiment && this.activeTaskId !== taskId) this.retireResidentSessions();
    if (this.activeTaskId !== null && this.activeTaskId !== taskId) {
      this.cancelledTasks.add(this.activeTaskId);
    }
    this.cancelledTasks.delete(taskId);
    this.activeTaskId = taskId;
  }

  endTask(taskId: string): void {
    if (this.activeTaskId === taskId) {
      if (this.residentExperiment) this.retireResidentSessions();
      this.activeTaskId = null;
    }
    this.cancelledTasks.delete(taskId);
  }

  cancelTask(taskId: string): void {
    this.cancelledTasks.add(taskId);
    if (this.activeTaskId === taskId) {
      if (this.residentExperiment) this.retireResidentSessions();
      this.activeTaskId = null;
    }
  }

  isTaskCancelled(taskId?: string, signal?: { aborted: boolean }): boolean {
    if (signal?.aborted) {
      return true;
    }
    if (taskId !== undefined) {
      if (this.cancelledTasks.has(taskId)) {
        return true;
      }
      if (this.activeTaskId !== null && this.activeTaskId !== taskId) {
        return true;
      }
    }
    return false;
  }

  private assertNotCancelled(options?: WasmExecutionOptions): void {
    if (this.isTaskCancelled(options?.taskId, options?.signal)) {
      throw new Error("CANCELLED");
    }
  }

  private invalidateLoadedState(reason: string, abi: number | null = null): void {
    if (this.residentExperiment) this.retireResidentSessions();
    this.exports = null;
    this.abiVersion = abi;
    this.capabilities = emptyCapabilities();
    this.fallbackReason = reason;
  }

  report(requested: OptimalEngineChoice = "python"): OptimalEngineReport {
    const supported = (Object.keys(this.capabilities) as WasmCapability[]).filter(
      (k) => this.available && this.capabilities[k],
    );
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
      supported_stages: supported,
      capabilities: { ...this.capabilities },
    };
  }

  async load(options: OptimalWasmLoaderOptions): Promise<OptimalEngineReport> {
    const gen = ++this.loadGeneration;
    if (this.residentExperiment) this.retireResidentSessions();
    if (this.disposed) {
      this.invalidateLoadedState("runtime_disposed");
      return this.report("rust_wasm");
    }
    try {
      let bytes: BufferSource;
      if (options.wasmBytes) {
        bytes = options.wasmBytes;
      } else if (options.wasmUrl) {
        const fetcher = options.fetchImpl ?? fetch;
        const resp = await fetcher(options.wasmUrl);
        if (gen !== this.loadGeneration || this.disposed) {
          this.invalidateLoadedState("load_superseded");
          return this.report("rust_wasm");
        }
        if (!resp.ok) {
          this.invalidateLoadedState(`load_failed_http_${resp.status}`);
          return this.report("rust_wasm");
        }
        bytes = await resp.arrayBuffer();
      } else {
        this.invalidateLoadedState("missing_wasm_source");
        return this.report("rust_wasm");
      }

      const inst = options.instantiateImpl
        ? await options.instantiateImpl(bytes)
        : await WebAssembly.instantiate(bytes, {});

      if (gen !== this.loadGeneration || this.disposed) {
        this.invalidateLoadedState("load_superseded");
        return this.report("rust_wasm");
      }

      const raw = inst.instance.exports as unknown as Partial<OptimalWasmExports>;
      if (
        !raw.memory ||
        typeof raw.cl_abi_version !== "function" ||
        typeof raw.cl_alloc_f64 !== "function" ||
        typeof raw.cl_free_f64 !== "function" ||
        typeof raw.cl_alloc_i32 !== "function" ||
        typeof raw.cl_free_i32 !== "function"
      ) {
        this.invalidateLoadedState("missing_exports");
        return this.report("rust_wasm");
      }

      const caps: Record<WasmCapability, boolean> = {
        tape: typeof raw.cl_tape_eval_vjp === "function",
        vi: typeof raw.cl_vi_rk4_batch === "function",
        actor: typeof raw.cl_actor_rk4_vjp === "function",
        howard: typeof raw.cl_howard_solve === "function",
        transport: typeof raw.cl_transport_uniform === "function",
      };
      if (!caps.tape && !caps.vi && !caps.actor && !caps.howard && !caps.transport) {
        this.invalidateLoadedState("missing_exports");
        return this.report("rust_wasm");
      }

      const abi = raw.cl_abi_version();
      if (abi !== OPTIMAL_WASM_ABI_VERSION) {
        this.invalidateLoadedState("incompatible_abi", abi);
        return this.report("rust_wasm");
      }

      this.exports = raw as OptimalWasmExports;
      this.abiVersion = abi;
      this.capabilities = caps;
      this.fallbackReason = null;
      return this.report("rust_wasm");
    } catch {
      this.invalidateLoadedState("load_failed");
      return this.report("rust_wasm");
    }
  }

  private requireCapability(cap: WasmCapability): OptimalWasmExports {
    if (!this.exports || this.disposed) {
      throw new Error("WASM runtime unavailable");
    }
    if (!this.capabilities[cap]) {
      throw new Error(`WASM_CAPABILITY_MISSING_${cap.toUpperCase()}`);
    }
    return this.exports;
  }

  evalTapeVjp(
    ir: ExpressionGraphIr,
    xy: Float64Array,
    cotangent: Float64Array,
    options?: WasmExecutionOptions,
  ): { values: Float64Array; vjp: Float64Array } {
    this.assertNotCancelled(options);
    const ex = this.requireCapability("tape");
    const numSymbols = ir.symbols.length;
    const nOutputs = ir.outputs.length;
    if (numSymbols <= 0 || ir.nodes.length <= 0 || nOutputs <= 0 || xy.length % numSymbols !== 0) {
      throw new Error("VALIDATION_ERROR");
    }
    const totalRows = xy.length / numSymbols;
    if (cotangent.length !== totalRows * nOutputs) {
      throw new Error("VALIDATION_ERROR");
    }

    const arena = new WasmArena(ex);
    try {
      const packed = arena.packIr(ir);
      const chunkSize = Math.max(1, Math.min(totalRows, options?.chunkRows ?? totalRows));
      const xyPtr = arena.allocF64(chunkSize * numSymbols);
      const cotPtr = arena.allocF64(chunkSize * nOutputs);
      const resPtr = arena.allocF64(chunkSize * nOutputs);
      const dxPtr = arena.allocF64(chunkSize * numSymbols);

      const values = new Float64Array(totalRows * nOutputs);
      const vjp = new Float64Array(totalRows * numSymbols);

      for (let start = 0; start < totalRows; start += chunkSize) {
        this.assertNotCancelled(options);
        const count = Math.min(chunkSize, totalRows - start);
        arena.writeF64(xyPtr, xy.subarray(start * numSymbols, (start + count) * numSymbols));
        arena.writeF64(cotPtr, cotangent.subarray(start * nOutputs, (start + count) * nOutputs));

        const rc = ex.cl_tape_eval_vjp!(
          numSymbols,
          packed.nNodes,
          nOutputs,
          count,
          packed.opPtr,
          packed.aPtr,
          packed.bPtr,
          packed.cPtr,
          packed.actPtr,
          packed.outPtr,
          xyPtr,
          cotPtr,
          resPtr,
          dxPtr,
        );
        if (rc !== 0) {
          throw new Error(`WASM_TAPE_ERROR_${rc}`);
        }
        this.counts.wasm_tape_calls += 1;
        this.assertNotCancelled(options);

        values.set(arena.readF64(resPtr, count * nOutputs), start * nOutputs);
        vjp.set(arena.readF64(dxPtr, count * numSymbols), start * numSymbols);
        options?.onProgress?.(start + count, totalRows);
      }
      this.assertNotCancelled(options);
      return { values, vjp };
    } finally {
      arena.freeAll();
    }
  }

  hasMeshlessBatch(): boolean {
    return this.hasCapability("vi") && typeof this.exports?.cl_actor_rk4_vjp_batch === "function";
  }

  /** Hold one graph and bounded scratch arena for the lifetime of a Python training task. */
  openMeshlessBatchSession(options: WasmExecutionOptions, requireActor = true): {
    configure: (dyn: ExpressionGraphIr, cost: ExpressionGraphIr | null, d: number, m: number) => void;
    run: (actor: boolean, dt: number, substeps: number, inputs: Float64Array[], outputs: Float64Array[], retained?: Float64Array, endpoint?: Float64Array, domain?: boolean) => void;
    extras: ReturnType<typeof openMeshlessExtras>;
    trace: MeshlessTrace;
    retainedSupported: boolean;
    domainRetainedSupported: boolean;
    actorSupported: boolean;
    close: () => void;
  } {
    const ex = this.requireCapability("vi");
    const actorSupported = typeof ex.cl_actor_rk4_vjp_batch === "function";
    if (requireActor && !actorSupported) throw new Error("WASM_ACTOR_BATCH_UNAVAILABLE");
    const arena = new WasmArena(ex);
    const chunk = 256;
    const trace = new MeshlessTrace();
    const owner = options.taskId, loadGeneration = this.loadGeneration;
    // A session never receives resident capability without a live task lease.
    // Runtime retirement proactively releases the cache (or poisons a busy
    // synchronous call until it unwinds); task IDs cannot resurrect a lease.
    const allowResident = this.residentExperiment && owner !== undefined && this.activeTaskId === owner;
    const checkSession = () => {
      if (allowResident && this.isTaskCancelled(options.taskId,options.signal)) extras.invalidateResident("cancelled");
      this.assertNotCancelled(options);
    };
    const extras: ReturnType<typeof openMeshlessExtras> = openMeshlessExtras(ex as unknown as Parameters<typeof openMeshlessExtras>[0],
      checkSession, trace, allowResident ? {
        budgetBytes: this.residentBudget,
        check: () => {
          this.assertNotCancelled(options);
          if (this.activeTaskId !== owner || this.loadGeneration !== loadGeneration || this.exports !== ex || this.disposed) {
            throw new Error("WASM_EXTRA_RESIDENT_UNAVAILABLE");
          }
        },
      } : undefined);
    if (allowResident) this.residentSessions.add(extras.retireResident);
    const retainedSupported = typeof ex.cl_vi_rk4_retain_batch === "function" &&
      typeof ex.cl_vi_rk4_retained_vjp_batch === "function";
    const domainRetainedSupported = retainedSupported && typeof ex.cl_vi_rk4_domain_retain_batch === "function";
    let retainedArena = new WasmArena(ex), retainedPtr = 0, retainedCapacity = 0;
    let d = 0, m = 0, closed = false;
    let graphs: number[] = [], ptr: number[] = [];
    const args = (p: PackedIrPtrs) => [p.nNodes, p.opPtr, p.aPtr, p.bPtr, p.cPtr, p.actPtr, p.outPtr];
    return {
      configure(dyn, cost, nx, nu) {
        if (closed || d || !Number.isInteger(nx) || nx < 6 || nx > 20 ||
            !Number.isInteger(nu) || nu < 1 || nu > 8 || dyn.outputs.length !== nx ||
            dyn.symbols.length !== nx + nu || (cost && (cost.outputs.length !== 1 || cost.symbols.length !== nx + nu))) {
          throw new Error("VALIDATION_ERROR");
        }
        d = nx; m = nu;
        const dynamics = arena.packIr(dyn);
        graphs = [...args(dynamics), cost ? 1 : 0, ...args(cost ? arena.packIr(cost) : dynamics)];
        ptr = [chunk*d, chunk*m, chunk*d, chunk, chunk*d, chunk, chunk*d, chunk*m,
          d, d, d, d].map(n => arena.allocF64(n))
          .concat(arena.allocI32(chunk), arena.allocI32(chunk));
      },
      extras, trace, retainedSupported, domainRetainedSupported, actorSupported,
      run: (actor, dt, substeps, inputs, outputs, retained, endpoint, domain = false) => {
        if (domain && (actor || !retained || !domainRetainedSupported)) {
          throw new Error("WASM_DOMAIN_RETAINED_BATCH_UNAVAILABLE");
        }
        if (actor && !actorSupported) throw new Error("WASM_ACTOR_BATCH_UNAVAILABLE");
        if (closed || !d || !Number.isFinite(dt) || dt <= 0 || !Number.isSafeInteger(substeps) || substeps < 1) {
          throw new Error("VALIDATION_ERROR");
        }
        const n = inputs[0].length / d;
        const inStride = actor ? [d, m, d, 1] : [d, m, 0, 0, 0, 0];
        const outStride = actor ? [d, 1, d, m, 1] : [d, 1, 1, 1];
        if (!Number.isSafeInteger(n) || n < 1 || inputs.length !== inStride.length ||
            outputs.length !== outStride.length || inputs.some((a,i)=>a.length !== (inStride[i] ? n*inStride[i] : d)) ||
            outputs.some((a,i)=>a.length !== n*outStride[i])) throw new Error("VALIDATION_ERROR");
        const retainedStride = 4*substeps*d;
        if (retained && (!retainedSupported || retained.length !== n*retainedStride ||
            retained.length > 1_048_576 || (actor && endpoint?.length !== n*d))) {
          throw new Error("VALIDATION_ERROR_RETAINED_RK4");
        }
        if (retained && retainedCapacity < Math.min(n,chunk)*retainedStride) {
          retainedArena.freeAll();
          retainedArena = new WasmArena(ex);
          retainedCapacity = Math.min(n,chunk)*retainedStride;
          retainedPtr = retainedArena.allocF64(retainedCapacity);
        }
        const [x,u,cx,cg,y,g,dx,du,xlo,xhi,tlo,thi,valid,terminal] = ptr;
        for (let start=0; start<n; start+=chunk) {
          checkSession();
          const end=Math.min(start+chunk,n), count=end-start;
          const block=(i: number)=>inputs[i].subarray(start*inStride[i],end*inStride[i]);
          const scalarInputs = count*(d+m+(actor ? d+1 : 0)) + (!actor && !start ? 4*d : 0);
          const scalarOutputs = count*(actor ? 2*d+m+(retained ? 0 : 1) : d+1);
          const retainedScalars = retained ? count*(retainedStride+(actor ? d : 0)) : 0;
          const bytes = 8*(scalarInputs+scalarOutputs+retainedScalars) + 4*count*(actor ? 1 : 2);
          trace.track(actor ? (retained ? "retained_vjp" : "vjp") : (retained ? "retained_rk4" : "rk4"),
            count, bytes, () => {
          if (!actor && !start) [xlo,xhi,tlo,thi].forEach((p,i)=>arena.writeF64(p,inputs[i+2]));
          arena.writeF64(x,block(0)); arena.writeF64(u,block(1));
          let rc: number;
          if (actor) {
            arena.writeF64(cx,block(2)); arena.writeF64(cg,block(3));
            if (retained && endpoint) {
              arena.writeF64(y,endpoint.subarray(start*d,end*d));
              arena.writeF64(retainedPtr,retained.subarray(start*retainedStride,end*retainedStride));
              rc=ex.cl_vi_rk4_retained_vjp_batch!(d,m,count,dt,substeps,...graphs,x,u,cx,cg,
                y,retainedPtr,count*retainedStride,dx,du,valid);
            } else {
              rc=ex.cl_actor_rk4_vjp_batch!(d,m,count,dt,substeps,...graphs,x,u,cx,cg,y,g,dx,du,valid);
            }
          } else {
            // Existing typed signature also protects standalone callers.
            const [dn,do_,da,db,dc,dact,dout,hc,cn,co,ca,cb,cc,cact,cout]=graphs;
            rc=retained
              ? (domain ? ex.cl_vi_rk4_domain_retain_batch! : ex.cl_vi_rk4_retain_batch!)(
                  d,m,count,dt,substeps,...graphs,xlo,xhi,tlo,thi,x,u,y,g,valid,terminal,
                  retainedPtr,count*retainedStride)
              : ex.cl_vi_rk4_batch!(d,m,count,dt,substeps,dn,do_,da,db,dc,dact,dout,hc,cn,co,ca,cb,cc,cact,cout,
                  xlo,xhi,tlo,thi,x,u,y,g,valid,terminal);
          }
          if (rc !== 0) throw new Error(`WASM_MESHLESS_ERROR_${rc}`);
          if (actor) this.counts.wasm_actor_vjp_calls++; else this.counts.wasm_vi_batches++;
          checkSession();
          const result = actor ? [y,g,dx,du,valid] : [y,g,valid,terminal];
          result.forEach((p,i) => {
            if (actor && retained && i === 1) outputs[i].fill(NaN,start,end);
            else outputs[i].set(
              i >= (actor ? 4 : 2) ? arena.viewI32(p,count) : arena.viewF64(p,count*outStride[i]), start*outStride[i]);
          });
          if (retained && !actor) retained.set(arena.viewF64(retainedPtr,count*retainedStride),start*retainedStride);
          });
        }
      },
      close: () => {
        if (!closed) {
          closed = true;
          if (allowResident) this.residentSessions.delete(extras.retireResident);
          extras.close(); retainedArena.freeAll(); arena.freeAll();
        }
      },
    };
  }

  evalViRk4Batch(input: ViRk4BatchInput, options?: WasmExecutionOptions): ViRk4BatchResult {
    this.assertNotCancelled(options);
    const ex = this.requireCapability("vi");
    const { d, m, dt, substeps, xBatch, uBatch, xLo, xHi, tLo, tHi } = input;
    if (
      d <= 0 ||
      m <= 0 ||
      substeps <= 0 ||
      !Number.isFinite(dt) ||
      dt <= 0 ||
      xBatch.length % d !== 0
    ) {
      throw new Error("VALIDATION_ERROR");
    }
    const nRows = xBatch.length / d;
    if (
      uBatch.length !== nRows * m ||
      xLo.length !== d ||
      xHi.length !== d ||
      tLo.length !== d ||
      tHi.length !== d
    ) {
      throw new Error("VALIDATION_ERROR");
    }

    const arena = new WasmArena(ex);
    try {
      const dyn = arena.packIr(input.dynIr);
      const hasCost = input.costIr ? 1 : 0;
      const cost = input.costIr
        ? arena.packIr(input.costIr)
        : {
            nNodes: 0,
            opPtr: arena.allocI32(1),
            aPtr: arena.allocI32(1),
            bPtr: arena.allocI32(1),
            cPtr: arena.allocF64(1),
            actPtr: arena.allocI32(1),
            outPtr: arena.allocI32(1),
          };

      const xLoPtr = arena.allocF64(d);
      const xHiPtr = arena.allocF64(d);
      const tLoPtr = arena.allocF64(d);
      const tHiPtr = arena.allocF64(d);
      arena.writeF64(xLoPtr, xLo);
      arena.writeF64(xHiPtr, xHi);
      arena.writeF64(tLoPtr, tLo);
      arena.writeF64(tHiPtr, tHi);

      const chunkSize = Math.max(1, Math.min(nRows, options?.chunkRows ?? nRows));
      const xPtr = arena.allocF64(chunkSize * d);
      const uPtr = arena.allocF64(chunkSize * m);
      const outXPtr = arena.allocF64(chunkSize * d);
      const outCostPtr = arena.allocF64(chunkSize);
      const outAdmPtr = arena.allocI32(chunkSize);
      const outTermPtr = arena.allocI32(chunkSize);

      const nextStates = new Float64Array(nRows * d);
      const costs = new Float64Array(nRows);
      const admissible = new Uint8Array(nRows);
      const terminalHit = new Uint8Array(nRows);

      for (let start = 0; start < nRows; start += chunkSize) {
        this.assertNotCancelled(options);
        const count = Math.min(chunkSize, nRows - start);
        arena.writeF64(xPtr, xBatch.subarray(start * d, (start + count) * d));
        arena.writeF64(uPtr, uBatch.subarray(start * m, (start + count) * m));

        const rc = ex.cl_vi_rk4_batch!(
          d,
          m,
          count,
          dt,
          substeps,
          dyn.nNodes,
          dyn.opPtr,
          dyn.aPtr,
          dyn.bPtr,
          dyn.cPtr,
          dyn.actPtr,
          dyn.outPtr,
          hasCost,
          cost.nNodes,
          cost.opPtr,
          cost.aPtr,
          cost.bPtr,
          cost.cPtr,
          cost.actPtr,
          cost.outPtr,
          xLoPtr,
          xHiPtr,
          tLoPtr,
          tHiPtr,
          xPtr,
          uPtr,
          outXPtr,
          outCostPtr,
          outAdmPtr,
          outTermPtr,
        );
        if (rc !== 0) {
          throw new Error(`WASM_VI_ERROR_${rc}`);
        }
        this.counts.wasm_vi_batches += 1;
        this.assertNotCancelled(options);

        nextStates.set(arena.readF64(outXPtr, count * d), start * d);
        costs.set(arena.readF64(outCostPtr, count), start);
        const admI32 = arena.readI32(outAdmPtr, count);
        const termI32 = arena.readI32(outTermPtr, count);
        for (let i = 0; i < count; i++) {
          admissible[start + i] = admI32[i] !== 0 ? 1 : 0;
          terminalHit[start + i] = termI32[i] !== 0 ? 1 : 0;
        }
        options?.onProgress?.(start + count, nRows);
      }
      this.assertNotCancelled(options);
      return { nextStates, costs, admissible, terminalHit };
    } finally {
      arena.freeAll();
    }
  }

  evalActorRk4Vjp(input: ActorRk4VjpInput, options?: WasmExecutionOptions): ActorRk4VjpResult {
    this.assertNotCancelled(options);
    const ex = this.requireCapability("actor");
    const d = input.x0.length;
    const m = input.u.length;
    if (
      d <= 0 ||
      m <= 0 ||
      input.cotX.length !== d ||
      input.substeps <= 0 ||
      !Number.isFinite(input.dt) ||
      input.dt <= 0
    ) {
      throw new Error("VALIDATION_ERROR");
    }

    const arena = new WasmArena(ex);
    try {
      const dyn = arena.packIr(input.dynIr);
      const hasCost = input.costIr ? 1 : 0;
      const cost = input.costIr
        ? arena.packIr(input.costIr)
        : {
            nNodes: 0,
            opPtr: arena.allocI32(1),
            aPtr: arena.allocI32(1),
            bPtr: arena.allocI32(1),
            cPtr: arena.allocF64(1),
            actPtr: arena.allocI32(1),
            outPtr: arena.allocI32(1),
          };

      const x0Ptr = arena.allocF64(d);
      const uPtr = arena.allocF64(m);
      const cotXPtr = arena.allocF64(d);
      const outXPtr = arena.allocF64(d);
      const outCostPtr = arena.allocF64(1);
      const outDx0Ptr = arena.allocF64(d);
      const outDuPtr = arena.allocF64(m);

      arena.writeF64(x0Ptr, input.x0);
      arena.writeF64(uPtr, input.u);
      arena.writeF64(cotXPtr, input.cotX);

      const rc = ex.cl_actor_rk4_vjp!(
        d,
        m,
        input.dt,
        input.substeps,
        dyn.nNodes,
        dyn.opPtr,
        dyn.aPtr,
        dyn.bPtr,
        dyn.cPtr,
        dyn.actPtr,
        dyn.outPtr,
        hasCost,
        cost.nNodes,
        cost.opPtr,
        cost.aPtr,
        cost.bPtr,
        cost.cPtr,
        cost.actPtr,
        cost.outPtr,
        x0Ptr,
        uPtr,
        cotXPtr,
        input.cotCost,
        outXPtr,
        outCostPtr,
        outDx0Ptr,
        outDuPtr,
      );
      if (rc !== 0) {
        throw new Error(`WASM_ACTOR_ERROR_${rc}`);
      }
      this.counts.wasm_actor_vjp_calls += 1;
      this.assertNotCancelled(options);

      return {
        nextState: arena.readF64(outXPtr, d),
        cost: arena.readF64(outCostPtr, 1)[0],
        dx0: arena.readF64(outDx0Ptr, d),
        du: arena.readF64(outDuPtr, m),
      };
    } finally {
      arena.freeAll();
    }
  }

  solveHoward(input: HowardSolveInput, options?: WasmExecutionOptions): HowardSolveResult {
    this.assertNotCancelled(options);
    const ex = this.requireCapability("howard");
    const { n, a, k, tol, maxPi, maxVi } = input;
    if (
      n <= 0 ||
      a <= 0 ||
      k <= 0 ||
      maxPi <= 0 ||
      maxVi <= 0 ||
      !Number.isFinite(tol) ||
      tol <= 0 ||
      input.targetMask.length !== n ||
      input.boundaryValues.length !== n ||
      input.admissible.length !== n * a ||
      input.costs.length !== n * a ||
      input.indices.length !== n * a * k ||
      input.weights.length !== n * a * k
    ) {
      throw new Error("VALIDATION_ERROR");
    }
    if (input.terminalSuccessors && input.terminalSuccessors.length !== n * a) {
      throw new Error("VALIDATION_ERROR");
    }
    if (input.initialValues && input.initialValues.length !== n) {
      throw new Error("VALIDATION_ERROR");
    }

    const arena = new WasmArena(ex);
    try {
      const targetPtr = arena.allocI32(n);
      const bvalsPtr = arena.allocF64(n);
      const admPtr = arena.allocI32(n * a);
      const costsPtr = arena.allocF64(n * a);
      const indicesPtr = arena.allocI32(n * a * k);
      const weightsPtr = arena.allocF64(n * a * k);

      const hasTerminal = input.terminalSuccessors ? 1 : 0;
      const terminalPtr = arena.allocF64(hasTerminal ? n * a : 1);
      const hasInitial = input.initialValues ? 1 : 0;
      const initialPtr = arena.allocF64(hasInitial ? n : 1);

      const outValuesPtr = arena.allocF64(n);
      const outPolicyPtr = arena.allocI32(n);
      const outMetaPtr = arena.allocF64(7);
      const outHistoryPtr = arena.allocF64(maxPi * 8);

      arena.writeI32(targetPtr, input.targetMask);
      arena.writeF64(bvalsPtr, input.boundaryValues);
      arena.writeI32(admPtr, input.admissible);
      arena.writeF64(costsPtr, input.costs);
      arena.writeI32(indicesPtr, input.indices);
      arena.writeF64(weightsPtr, input.weights);
      if (input.terminalSuccessors) {
        arena.writeF64(terminalPtr, input.terminalSuccessors);
      }
      if (input.initialValues) {
        arena.writeF64(initialPtr, input.initialValues);
      }

      const statusCode = ex.cl_howard_solve!(
        n,
        a,
        k,
        targetPtr,
        bvalsPtr,
        admPtr,
        costsPtr,
        indicesPtr,
        weightsPtr,
        hasTerminal,
        terminalPtr,
        hasInitial,
        initialPtr,
        tol,
        maxPi,
        maxVi,
        outValuesPtr,
        outPolicyPtr,
        outMetaPtr,
        outHistoryPtr,
      );
      if (statusCode < 0) {
        throw new Error(`WASM_HOWARD_ERROR_${statusCode}`);
      }
      this.counts.wasm_howard_solves += 1;
      this.assertNotCancelled(options);

      const statusNames: HowardSolveResult["status"][] = [
        "converged",
        "value_iteration_limit",
        "policy_iteration_limit",
        "policy_cycle",
      ];
      const meta = arena.readF64(outMetaPtr, 7);
      const nIters = Math.trunc(meta[0]);
      const histRaw = arena.readF64(outHistoryPtr, nIters * 8);
      const history: HowardHistoryEntry[] = [];
      for (let i = 0; i < nIters; i++) {
        const base = i * 8;
        history.push({
          iteration: Math.trunc(histRaw[base]),
          value_iterations: Math.trunc(histRaw[base + 1]),
          fixed_residual: histRaw[base + 2],
          value_span: histRaw[base + 3],
          bellman_residual: histRaw[base + 4],
          mean_value: histRaw[base + 5],
          saturated_fraction: histRaw[base + 6],
          changed_actions: Math.trunc(histRaw[base + 7]),
        });
      }
      return {
        values: arena.readF64(outValuesPtr, n),
        policy: arena.readI32(outPolicyPtr, n),
        status: statusNames[statusCode] ?? "policy_iteration_limit",
        policy_iterations: nIters,
        value_iterations: Math.trunc(meta[1]),
        fixed_residual: meta[2],
        bellman_residual: meta[5],
        residual: meta[5],
        value_span: meta[3],
        cycle_period: meta[4] > 0 ? Math.trunc(meta[4]) : null,
        changed_actions: Math.trunc(meta[6]),
        history,
      };
    } finally {
      arena.freeAll();
    }
  }

  openScientificBridge(options: WasmExecutionOptions) {
    const ex = this.exports;
    if (!this.available || !ex) return undefined;
    this.assertNotCancelled(options);
    return openScientificWasmBridge(ex, () => this.assertNotCancelled(options));
  }

  hasAdaptiveAdvance(): boolean {
    return this.available && typeof this.exports?.cl_transport_advance === "function";
  }

  advanceTransport(
    input: Omit<UniformTransportInput, "points" | "lqr">,
    options?: WasmExecutionOptions,
  ): { admissible: Int32Array; costs: Float64Array; nextStates: Float64Array; picardFailures: number } {
    this.assertNotCancelled(options);
    const ex = this.exports;
    if (!ex?.cl_transport_advance || !this.hasAdaptiveAdvance()) throw new Error("WASM_ADVANCE_UNAVAILABLE");
    const { d, m, dt, xLo, xHi, nodes, actions } = input;
    if (!Number.isSafeInteger(d) || !Number.isSafeInteger(m) || d < 1 || m < 1 ||
      !Number.isFinite(dt) || dt <= 0 || xLo.length !== d || xHi.length !== d ||
      nodes.length === 0 || actions.length === 0 || nodes.length % d !== 0 || actions.length % m !== 0) {
      throw new Error("VALIDATION_ERROR");
    }
    const n = nodes.length / d, a = actions.length / m;
    const arena = new WasmArena(ex);
    try {
      const pack = (graph?: ExpressionGraphIr | null): number[] => {
        if (!graph) return [0, arena.allocI32(1), arena.allocI32(1), arena.allocI32(1),
          arena.allocF64(1), arena.allocI32(1), arena.allocI32(1)];
        const p = arena.packIr(graph);
        return [p.nNodes, p.opPtr, p.aPtr, p.bPtr, p.cPtr, p.actPtr, p.outPtr];
      };
      const dyn = pack(input.dynIr), cost = pack(input.costIr);
      const write = (array: Float64Array): number => {
        const ptr = arena.allocF64(array.length);
        arena.writeF64(ptr, array);
        return ptr;
      };
      const lo = write(xLo), hi = write(xHi), x = write(nodes), u = write(actions);
      const adm = arena.allocI32(n * a), g = arena.allocF64(n * a), y = arena.allocF64(n * a * d);
      const failures = ex.cl_transport_advance(d, m, n, a, dt, input.maxPicard ?? 32,
        input.picardTol ?? 1e-12, ...dyn, input.costIr ? 1 : 0, ...cost, lo, hi, x, u, adm, g, y);
      if (failures < 0) throw new Error(`WASM_TRANSPORT_ERROR_${failures}`);
      this.assertNotCancelled(options);
      return {
        admissible: arena.readI32(adm, n * a), costs: arena.readF64(g, n * a),
        nextStates: arena.readF64(y, n * a * d), picardFailures: failures,
      };
    } finally {
      arena.freeAll();
    }
  }

  buildUniformTransport(
    input: UniformTransportInput,
    options?: WasmExecutionOptions,
  ): UniformTransportResult {
    this.assertNotCancelled(options);
    const ex = this.requireCapability("transport");
    const { d, m, dt, points, xLo, xHi, nodes, actions } = input;
    if (
      d <= 0 ||
      m <= 0 ||
      !Number.isFinite(dt) ||
      dt <= 0 ||
      points.length !== d ||
      xLo.length !== d ||
      xHi.length !== d ||
      nodes.length % d !== 0 ||
      actions.length % m !== 0
    ) {
      throw new Error("VALIDATION_ERROR");
    }
    const nNodes = nodes.length / d;
    const nActions = actions.length / m;
    const k = d + 1;
    const maxPicard = input.maxPicard ?? 32;
    const picardTol = input.picardTol ?? 1e-12;

    const arena = new WasmArena(ex);
    try {
      const dyn = arena.packIr(input.dynIr);
      const hasCost = input.costIr ? 1 : 0;
      const cost = input.costIr
        ? arena.packIr(input.costIr)
        : {
            nNodes: 0,
            opPtr: arena.allocI32(1),
            aPtr: arena.allocI32(1),
            bPtr: arena.allocI32(1),
            cPtr: arena.allocF64(1),
            actPtr: arena.allocI32(1),
            outPtr: arena.allocI32(1),
          };

      const pointsPtr = arena.allocI32(d);
      const xLoPtr = arena.allocF64(d);
      const xHiPtr = arena.allocF64(d);
      const nodesPtr = arena.allocF64(nNodes * d);
      const actionsPtr = arena.allocF64(nActions * m);

      const hasLqr = input.lqr ? 1 : 0;
      const lqrXeqPtr = arena.allocF64(hasLqr ? d : 1);
      const lqrPPtr = arena.allocF64(hasLqr ? d * d : 1);
      const lqrCmax = input.lqr ? input.lqr.cmax : 0.0;

      const outAdmPtr = arena.allocI32(nNodes * nActions);
      const outCostsPtr = arena.allocF64(nNodes * nActions);
      const outIndicesPtr = arena.allocI32(nNodes * nActions * k);
      const outWeightsPtr = arena.allocF64(nNodes * nActions * k);
      const outTerminalPtr = arena.allocF64(nNodes * nActions);

      arena.writeI32(pointsPtr, points);
      arena.writeF64(xLoPtr, xLo);
      arena.writeF64(xHiPtr, xHi);
      arena.writeF64(nodesPtr, nodes);
      arena.writeF64(actionsPtr, actions);
      if (input.lqr) {
        arena.writeF64(lqrXeqPtr, input.lqr.xeq);
        arena.writeF64(lqrPPtr, input.lqr.p);
      }

      const fails = ex.cl_transport_uniform!(
        d,
        m,
        nNodes,
        nActions,
        dt,
        maxPicard,
        picardTol,
        dyn.nNodes,
        dyn.opPtr,
        dyn.aPtr,
        dyn.bPtr,
        dyn.cPtr,
        dyn.actPtr,
        dyn.outPtr,
        hasCost,
        cost.nNodes,
        cost.opPtr,
        cost.aPtr,
        cost.bPtr,
        cost.cPtr,
        cost.actPtr,
        cost.outPtr,
        pointsPtr,
        xLoPtr,
        xHiPtr,
        nodesPtr,
        actionsPtr,
        hasLqr,
        lqrXeqPtr,
        lqrPPtr,
        lqrCmax,
        outAdmPtr,
        outCostsPtr,
        outIndicesPtr,
        outWeightsPtr,
        outTerminalPtr,
      );
      if (fails < 0) {
        throw new Error(`WASM_TRANSPORT_ERROR_${fails}`);
      }
      this.counts.wasm_transport_tables += 1;
      this.assertNotCancelled(options);

      const admI32 = arena.readI32(outAdmPtr, nNodes * nActions);
      const admissible = new Uint8Array(nNodes * nActions);
      for (let i = 0; i < admI32.length; i++) {
        admissible[i] = admI32[i] !== 0 ? 1 : 0;
      }

      return {
        admissible,
        costs: arena.readF64(outCostsPtr, nNodes * nActions),
        indices: arena.readI32(outIndicesPtr, nNodes * nActions * k),
        weights: arena.readF64(outWeightsPtr, nNodes * nActions * k),
        terminalSuccessors: hasLqr ? arena.readF64(outTerminalPtr, nNodes * nActions) : null,
        picardFailures: fails,
      };
    } finally {
      arena.freeAll();
    }
  }

  dispose(): void {
    this.disposed = true;
    this.loadGeneration += 1;
    this.invalidateLoadedState("runtime_disposed");
    this.activeTaskId = null;
    this.cancelledTasks.clear();
  }
}
