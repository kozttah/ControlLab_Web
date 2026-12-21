import { openGridWasmBridge } from "./grid_wasm.ts";
import { openMeshlessWasmBridge } from "./meshless_wasm.ts";
/**
 * Production Worker dispatcher for Phase 13 Rust/WASM optimal-control RPCs
 * (WP-AUDIT3-FIX-P13-17-F7-ROUTE).
 *
 * Bridges real grid (`optimal_control.*`) and meshless (`optimal_control.meshless_*`)
 * RPCs to `OptimalWasmRuntime`, tracks observed per-stage operation counters, resolves
 * preview-relative WASM URLs, enforces forced-WASM test mode (failing closed if WASM
 * is bypassed), and handles explicit recovery to Python without retrying cancellations.
 */

import {
  OPTIMAL_WASM_ABI_VERSION,
  OptimalWasmRuntime,
  type ActorRk4VjpInput,
  type HowardSolveInput,
  type OptimalEngineChoice,
  type OptimalEngineReport,
  type OptimalWasmLoaderOptions,
  type UniformTransportInput,
  type ViRk4BatchInput,
  type WasmOperationCounts,
} from "./optimal_wasm_runtime.ts";

export const DEFAULT_PREVIEW_WASM_RELATIVE_PATH = "./wasm/optimal_control_rust.wasm";
export const CONTRACT_VERSION = "optimal-rust-ir/1.0";
export const ENGINE_ABI_VERSION = "optimal-rust-abi/1.0";

export interface StageProvenanceRecord {
  stage: string;
  capability: "tape" | "vi" | "actor" | "howard" | "transport";
  contract_version: string;
  engine_abi_version: string;
  task_id: string;
  engine_requested: OptimalEngineChoice;
  engine_effective: "python" | "rust_wasm" | "hybrid";
  wasm_available: boolean;
  executed_in_rust: boolean;
  mixed_path: boolean;
  operation_counts: Record<string, number>;
  fallback_reason: string | null;
}

export interface ExecutionProvenanceRecord {
  contract_version: string;
  engine_abi_version: string;
  task_id: string;
  engine_requested: OptimalEngineChoice;
  engine_effective: "python" | "rust_wasm" | "hybrid";
  wasm_available: boolean;
  execution_verified: boolean;
  executed_in_rust: boolean;
  mixed_path: boolean;
  fallback_reason: string | null;
  operation_counts: Record<string, number>;
  stages: Record<string, StageProvenanceRecord>;
}

export interface OptimalDispatchOptions {
  wasmUrl?: string;
  wasmBytes?: ArrayBuffer | Uint8Array;
  fetchImpl?: typeof fetch;
  instantiateImpl?: OptimalWasmLoaderOptions["instantiateImpl"];
  baseUrl?: string;
  /** When true, any request expecting Rust/WASM MUST execute >= 1 real WASM op or fail. */
  forceWasm?: boolean;
}

export interface DispatchTaskContext {
  taskId: string;
  engineRequested?: OptimalEngineChoice;
  forceWasm?: boolean;
  signal?: { aborted: boolean };
  onProgress?: (event: { stage: string; completed: number; total: number }) => void;
}

export function resolvePreviewWasmUrl(
  baseUrl?: string,
  relativePath: string = DEFAULT_PREVIEW_WASM_RELATIVE_PATH,
): string {
  if (/^https?:\/\//i.test(relativePath) || relativePath.startsWith("/")) {
    return relativePath;
  }
  if (!baseUrl) {
    return relativePath;
  }
  try {
    return new URL(relativePath, baseUrl).toString();
  } catch {
    return relativePath;
  }
}

function diffCounts(before: WasmOperationCounts, after: WasmOperationCounts): WasmOperationCounts {
  return {
    wasm_tape_calls: Math.max(0, after.wasm_tape_calls - before.wasm_tape_calls),
    wasm_vi_batches: Math.max(0, after.wasm_vi_batches - before.wasm_vi_batches),
    wasm_actor_vjp_calls: Math.max(0, after.wasm_actor_vjp_calls - before.wasm_actor_vjp_calls),
    wasm_howard_solves: Math.max(0, after.wasm_howard_solves - before.wasm_howard_solves),
    wasm_transport_tables: Math.max(0, after.wasm_transport_tables - before.wasm_transport_tables),
  };
}

function totalWasmOps(counts: WasmOperationCounts): number {
  return (
    counts.wasm_tape_calls +
    counts.wasm_vi_batches +
    counts.wasm_actor_vjp_calls +
    counts.wasm_howard_solves +
    counts.wasm_transport_tables
  );
}

function buildProvenance(params: {
  taskId: string;
  requested: OptimalEngineChoice;
  wasmAvailable: boolean;
  stages: StageProvenanceRecord[];
  fallbackReason: string | null;
}): ExecutionProvenanceRecord {
  const stageMap: Record<string, StageProvenanceRecord> = {};
  const totals: Record<string, number> = {};
  let anyRust = false;
  let anyPython = false;
  let anyMixed = false;
  let fallback = params.fallbackReason;

  for (const st of params.stages) {
    stageMap[st.stage] = st;
    for (const [k, v] of Object.entries(st.operation_counts)) {
      totals[k] = (totals[k] ?? 0) + v;
      if ((k.startsWith("wasm_") || k.startsWith("rust_")) && v > 0) anyRust = true;
      if (k.startsWith("python_") && v > 0) anyPython = true;
    }
    if (st.mixed_path) anyMixed = true;
    if (fallback === null && st.fallback_reason !== null) fallback = st.fallback_reason;
  }

  const mixedPath = anyMixed || (anyRust && anyPython);
  const effective: "python" | "rust_wasm" | "hybrid" = mixedPath
    ? "hybrid"
    : anyRust
      ? "rust_wasm"
      : "python";

  return {
    contract_version: CONTRACT_VERSION,
    engine_abi_version: ENGINE_ABI_VERSION,
    task_id: params.taskId,
    engine_requested: params.requested,
    engine_effective: effective,
    wasm_available: params.wasmAvailable,
    execution_verified: effective === "python" ? true : anyRust,
    executed_in_rust: anyRust,
    mixed_path: mixedPath,
    fallback_reason: fallback,
    operation_counts: totals,
    stages: stageMap,
  };
}

function isCancelledError(err: unknown): boolean {
  return err instanceof Error && (err.message === "CANCELLED" || err.name === "AbortError");
}

export class OptimalRustDispatcher {
  private runtime: OptimalWasmRuntime;
  private readonly options: OptimalDispatchOptions;
  private loadPromise: Promise<OptimalEngineReport> | null = null;
  private lastReport: OptimalEngineReport | null = null;

  constructor(options: OptimalDispatchOptions = {}) {
    this.options = { ...options };
    this.runtime = new OptimalWasmRuntime();
  }

  getRuntime(): OptimalWasmRuntime {
    return this.runtime;
  }

  getWasmUrl(): string {
    return resolvePreviewWasmUrl(
      this.options.baseUrl,
      this.options.wasmUrl ?? DEFAULT_PREVIEW_WASM_RELATIVE_PATH,
    );
  }

  async ensureLoaded(): Promise<OptimalEngineReport> {
    if (this.runtime.available && this.lastReport?.wasm_available) {
      return this.lastReport;
    }
    if (this.loadPromise) {
      return this.loadPromise;
    }
    const loaderOpts: OptimalWasmLoaderOptions = {
      wasmBytes: this.options.wasmBytes,
      wasmUrl: this.options.wasmBytes ? undefined : this.getWasmUrl(),
      fetchImpl: this.options.fetchImpl,
      instantiateImpl: this.options.instantiateImpl,
    };
    this.loadPromise = this.runtime.load(loaderOpts).then((rep) => {
      this.lastReport = rep;
      this.loadPromise = null;
      return rep;
    });
    return this.loadPromise;
  }

  /** Only expose trusted kernels if the exact batch ABI is present. */
  async openMeshlessBridge(ctx: DispatchTaskContext, requireActor = true, allowDomain = false) {
    const rep = await this.ensureLoaded();
    if (!rep.wasm_available || !(requireActor ? this.runtime.hasMeshlessBatch() : this.runtime.hasCapability("vi")) || ctx.signal?.aborted) return undefined;
    const runtime = this.runtime;
    runtime.beginTask(ctx.taskId);
    let bridge: ReturnType<typeof openMeshlessWasmBridge>;
    try {
      bridge = openMeshlessWasmBridge(runtime, { taskId: ctx.taskId, signal: ctx.signal }, requireActor, allowDomain);
    } catch (error) {
      runtime.endTask(ctx.taskId);
      throw error;
    }
    return { ...bridge, close() {
      try { bridge.close(); }
      finally { runtime.endTask(ctx.taskId); }
    } };
  }

  async openGridBridge(ctx: DispatchTaskContext, adaptive = false) {
    const rep = await this.ensureLoaded();
    if (!rep.wasm_available || (adaptive ? !this.runtime.hasAdaptiveAdvance() : !this.runtime.hasCapability("transport")) ||
      !this.runtime.hasCapability("howard") || ctx.signal?.aborted) return undefined;
    const runtime = this.runtime;
    runtime.beginTask(ctx.taskId);
    return {
      ...openGridWasmBridge(runtime, { taskId: ctx.taskId, signal: ctx.signal }),
      close: () => runtime.endTask(ctx.taskId),
    };
  }

  async openScientificBridge(ctx: DispatchTaskContext) {
    const rep = await this.ensureLoaded();
    if (!rep.wasm_available || ctx.signal?.aborted) return undefined;
    const runtime = this.runtime;
    runtime.beginTask(ctx.taskId);
    try {
      const bridge = runtime.openScientificBridge({ taskId: ctx.taskId, signal: ctx.signal });
      if (!bridge) {
        runtime.endTask(ctx.taskId);
        return undefined;
      }
      return { ...bridge, close() {
        try { bridge.close(); }
        finally { runtime.endTask(ctx.taskId); }
      } };
    } catch (error) {
      runtime.endTask(ctx.taskId);
      throw error;
    }
  }

  /** Restart the WASM runtime cleanly (e.g. after Worker restart or reload). */
  restart(): void {
    this.runtime.dispose();
    this.runtime = new OptimalWasmRuntime();
    this.loadPromise = null;
    this.lastReport = null;
  }

  dispose(): void {
    this.runtime.dispose();
    this.loadPromise = null;
    this.lastReport = null;
  }

  /**
   * Prepare capability report for `optimal_control.prepare` or `optimal_control.meshless_prepare`.
   */
  async prepareCapabilities(requested: OptimalEngineChoice = "python"): Promise<OptimalEngineReport> {
    if (requested === "python") {
      return this.runtime.report("python");
    }
    await this.ensureLoaded();
    return this.runtime.report(requested);
  }

  /**
   * Execute the grid optimal-control pipeline (`buildUniformTransport` -> `solveHoward`)
   * through the production Worker WASM runtime, with observed per-stage counters,
   * forced-WASM guard, cancellation without retry, and explicit Python recovery.
   */
  async runGridSolve<TPythonResult>(params: {
    ctx: DispatchTaskContext;
    transportInput: UniformTransportInput;
    howardFactory: (tr: {
      admissible: Uint8Array;
      costs: Float64Array;
      indices: Int32Array;
      weights: Float64Array;
      terminalSuccessors: Float64Array | null;
    }) => HowardSolveInput;
    pythonFallback: (reason: string) => Promise<TPythonResult> | TPythonResult;
  }): Promise<{
    mode: "rust_wasm" | "python";
    howard?: ReturnType<OptimalWasmRuntime["solveHoward"]>;
    transport?: ReturnType<OptimalWasmRuntime["buildUniformTransport"]>;
    pythonResult?: TPythonResult;
    engine_provenance: ExecutionProvenanceRecord;
  }> {
    const { ctx } = params;
    const requested: OptimalEngineChoice = ctx.engineRequested ?? "python";
    const forceWasm = ctx.forceWasm ?? this.options.forceWasm ?? false;

    if (ctx.signal?.aborted) {
      throw new Error("CANCELLED");
    }
    this.runtime.beginTask(ctx.taskId);

    const runPython = async (reason: string | null, wasmAvailable: boolean) => {
      if (ctx.signal?.aborted || this.runtime.isTaskCancelled(ctx.taskId, ctx.signal)) {
        throw new Error("CANCELLED");
      }
      if (forceWasm && requested !== "python") {
        throw new Error(`WASM_FORCED_EXECUTION_FAILED:${reason ?? "wasm_bypassed"}`);
      }
      const pyRes = await params.pythonFallback(reason ?? "python_requested");
      const stages: StageProvenanceRecord[] = [
        {
          stage: "transport",
          capability: "transport",
          contract_version: CONTRACT_VERSION,
          engine_abi_version: ENGINE_ABI_VERSION,
          task_id: ctx.taskId,
          engine_requested: requested,
          engine_effective: "python",
          wasm_available: wasmAvailable,
          executed_in_rust: false,
          mixed_path: false,
          operation_counts: { python_transport_tables: 1 },
          fallback_reason: reason,
        },
        {
          stage: "howard",
          capability: "howard",
          contract_version: CONTRACT_VERSION,
          engine_abi_version: ENGINE_ABI_VERSION,
          task_id: ctx.taskId,
          engine_requested: requested,
          engine_effective: "python",
          wasm_available: wasmAvailable,
          executed_in_rust: false,
          mixed_path: false,
          operation_counts: { python_howard_solves: 1 },
          fallback_reason: reason,
        },
      ];
      return {
        mode: "python" as const,
        pythonResult: pyRes,
        engine_provenance: buildProvenance({
          taskId: ctx.taskId,
          requested,
          wasmAvailable,
          stages,
          fallbackReason: reason,
        }),
      };
    };

    if (requested === "python") {
      return runPython(null, this.runtime.available);
    }

    const rep = await this.ensureLoaded();
    if (!rep.wasm_available || !this.runtime.hasCapability("transport") || !this.runtime.hasCapability("howard")) {
      return runPython(rep.fallback_reason ?? "wasm_unavailable", false);
    }

    const before = this.runtime.getOperationCounts();
    try {
      ctx.onProgress?.({ stage: "transport", completed: 0, total: 2 });
      const tr = this.runtime.buildUniformTransport(params.transportInput, {
        taskId: ctx.taskId,
        signal: ctx.signal,
      });
      if (tr.picardFailures > 0) {
        const reason = `picard_failures_${tr.picardFailures}_recovered_python`;
        if (forceWasm) {
          throw new Error(`WASM_FORCED_EXECUTION_FAILED:${reason}`);
        }
        return runPython(reason, true);
      }
      ctx.onProgress?.({ stage: "transport", completed: 1, total: 2 });

      const hwInput = params.howardFactory(tr);
      const hw = this.runtime.solveHoward(hwInput, {
        taskId: ctx.taskId,
        signal: ctx.signal,
      });
      ctx.onProgress?.({ stage: "howard", completed: 2, total: 2 });

      const delta = diffCounts(before, this.runtime.getOperationCounts());
      if (forceWasm && (delta.wasm_transport_tables === 0 || delta.wasm_howard_solves === 0)) {
        throw new Error("WASM_FORCED_EXECUTION_FAILED:zero_wasm_ops_observed");
      }

      const stages: StageProvenanceRecord[] = [
        {
          stage: "transport",
          capability: "transport",
          contract_version: CONTRACT_VERSION,
          engine_abi_version: ENGINE_ABI_VERSION,
          task_id: ctx.taskId,
          engine_requested: requested,
          engine_effective: "rust_wasm",
          wasm_available: true,
          executed_in_rust: delta.wasm_transport_tables > 0,
          mixed_path: false,
          operation_counts: { wasm_transport_tables: delta.wasm_transport_tables },
          fallback_reason: null,
        },
        {
          stage: "howard",
          capability: "howard",
          contract_version: CONTRACT_VERSION,
          engine_abi_version: ENGINE_ABI_VERSION,
          task_id: ctx.taskId,
          engine_requested: requested,
          engine_effective: "rust_wasm",
          wasm_available: true,
          executed_in_rust: delta.wasm_howard_solves > 0,
          mixed_path: false,
          operation_counts: { wasm_howard_solves: delta.wasm_howard_solves },
          fallback_reason: null,
        },
      ];
      return {
        mode: "rust_wasm",
        transport: tr,
        howard: hw,
        engine_provenance: buildProvenance({
          taskId: ctx.taskId,
          requested,
          wasmAvailable: true,
          stages,
          fallbackReason: null,
        }),
      };
    } catch (err) {
      if (isCancelledError(err)) {
        // NEVER retry or fall back on cancellation.
        throw err;
      }
      if (forceWasm) {
        throw err;
      }
      const reason = err instanceof Error ? err.message : "wasm_execution_error";
      return runPython(reason, this.runtime.available);
    }
  }

  /**
   * Execute meshless training stages (`critic_only`, `actor` refit from frozen critic snapshot,
   * or full `critic_vi + actor_refine`) using real WASM `evalViRk4Batch` and `evalActorRk4Vjp`.
   */
  async runMeshlessStage<TPythonResult>(params: {
    ctx: DispatchTaskContext;
    phase: "critic" | "actor" | "full";
    criticSnapshotHash?: string | null;
    viInput?: ViRk4BatchInput;
    actorVjpInputs?: ActorRk4VjpInput[];
    pythonFallback: (reason: string) => Promise<TPythonResult> | TPythonResult;
  }): Promise<{
    mode: "hybrid" | "python";
    criticSnapshotHash: string | null;
    viResult?: ReturnType<OptimalWasmRuntime["evalViRk4Batch"]>;
    actorVjpResults?: Array<ReturnType<OptimalWasmRuntime["evalActorRk4Vjp"]>>;
    pythonResult?: TPythonResult;
    engine_provenance: ExecutionProvenanceRecord;
  }> {
    const { ctx, phase } = params;
    const requested: OptimalEngineChoice = ctx.engineRequested ?? "python";
    const forceWasm = ctx.forceWasm ?? this.options.forceWasm ?? false;

    if (ctx.signal?.aborted) {
      throw new Error("CANCELLED");
    }
    this.runtime.beginTask(ctx.taskId);

    const runPython = async (reason: string | null, wasmAvailable: boolean) => {
      if (ctx.signal?.aborted || this.runtime.isTaskCancelled(ctx.taskId, ctx.signal)) {
        throw new Error("CANCELLED");
      }
      if (forceWasm && requested !== "python") {
        throw new Error(`WASM_FORCED_EXECUTION_FAILED:${reason ?? "wasm_bypassed"}`);
      }
      const pyRes = await params.pythonFallback(reason ?? "python_requested");
      const stageName = phase === "critic" ? "critic_vi" : "actor_refine";
      const stages: StageProvenanceRecord[] = [
        {
          stage: stageName,
          capability: phase === "critic" ? "vi" : "actor",
          contract_version: CONTRACT_VERSION,
          engine_abi_version: ENGINE_ABI_VERSION,
          task_id: ctx.taskId,
          engine_requested: requested,
          engine_effective: "python",
          wasm_available: wasmAvailable,
          executed_in_rust: false,
          mixed_path: false,
          operation_counts:
            phase === "critic" ? { python_vi_batches: 1 } : { python_actor_steps: 1 },
          fallback_reason: reason,
        },
      ];
      return {
        mode: "python" as const,
        criticSnapshotHash: params.criticSnapshotHash ?? null,
        pythonResult: pyRes,
        engine_provenance: buildProvenance({
          taskId: ctx.taskId,
          requested,
          wasmAvailable,
          stages,
          fallbackReason: reason,
        }),
      };
    };

    if (requested === "python") {
      return runPython(null, this.runtime.available);
    }

    const rep = await this.ensureLoaded();
    const needsVi = phase === "critic" || phase === "full";
    const needsActor = phase === "actor" || phase === "full";
    if (
      !rep.wasm_available ||
      (needsVi && !this.runtime.hasCapability("vi")) ||
      (needsActor && !this.runtime.hasCapability("actor"))
    ) {
      return runPython(rep.fallback_reason ?? "wasm_unavailable", false);
    }

    const before = this.runtime.getOperationCounts();
    try {
      const stages: StageProvenanceRecord[] = [];
      let viResult: ReturnType<OptimalWasmRuntime["evalViRk4Batch"]> | undefined;
      let actorVjpResults: Array<ReturnType<OptimalWasmRuntime["evalActorRk4Vjp"]>> | undefined;

      if (needsVi && params.viInput) {
        const viBefore = this.runtime.getOperationCounts();
        viResult = this.runtime.evalViRk4Batch(params.viInput, {
          taskId: ctx.taskId,
          signal: ctx.signal,
          onProgress: (done, total) => ctx.onProgress?.({ stage: "critic_vi", completed: done, total }),
        });
        const viDelta = diffCounts(viBefore, this.runtime.getOperationCounts());
        stages.push({
          stage: "critic_vi",
          capability: "vi",
          contract_version: CONTRACT_VERSION,
          engine_abi_version: ENGINE_ABI_VERSION,
          task_id: ctx.taskId,
          engine_requested: requested,
          engine_effective: "hybrid",
          wasm_available: true,
          executed_in_rust: viDelta.wasm_vi_batches > 0,
          mixed_path: true,
          operation_counts: {
            wasm_vi_batches: viDelta.wasm_vi_batches,
            python_mlp_evals: 1,
          },
          fallback_reason: null,
        });
      }

      if (needsActor && params.actorVjpInputs && params.actorVjpInputs.length > 0) {
        const actBefore = this.runtime.getOperationCounts();
        actorVjpResults = [];
        const total = params.actorVjpInputs.length;
        for (let i = 0; i < total; i++) {
          actorVjpResults.push(
            this.runtime.evalActorRk4Vjp(params.actorVjpInputs[i], {
              taskId: ctx.taskId,
              signal: ctx.signal,
            }),
          );
          ctx.onProgress?.({ stage: "actor_refine", completed: i + 1, total });
        }
        const actDelta = diffCounts(actBefore, this.runtime.getOperationCounts());
        stages.push({
          stage: "actor_refine",
          capability: "actor",
          contract_version: CONTRACT_VERSION,
          engine_abi_version: ENGINE_ABI_VERSION,
          task_id: ctx.taskId,
          engine_requested: requested,
          engine_effective: "hybrid",
          wasm_available: true,
          executed_in_rust: actDelta.wasm_actor_vjp_calls > 0,
          mixed_path: true,
          operation_counts: {
            wasm_actor_vjp_calls: actDelta.wasm_actor_vjp_calls,
            python_mlp_evals: 1,
          },
          fallback_reason: null,
        });
      }

      const delta = diffCounts(before, this.runtime.getOperationCounts());
      if (forceWasm && totalWasmOps(delta) === 0) {
        throw new Error("WASM_FORCED_EXECUTION_FAILED:zero_wasm_ops_observed");
      }

      return {
        mode: "hybrid",
        criticSnapshotHash: params.criticSnapshotHash ?? null,
        viResult,
        actorVjpResults,
        engine_provenance: buildProvenance({
          taskId: ctx.taskId,
          requested,
          wasmAvailable: true,
          stages,
          fallbackReason: null,
        }),
      };
    } catch (err) {
      if (isCancelledError(err)) {
        throw err;
      }
      if (forceWasm) {
        throw err;
      }
      const reason = err instanceof Error ? err.message : "wasm_execution_error";
      return runPython(reason, this.runtime.available);
    }
  }

  /**
   * Build the bridge object exposed to Pyodide globals so Python optimal-control RPCs
   * inside the production Worker can query ABI and invoke WASM kernels synchronously.
   */
  createPyodideBridge(): Record<string, unknown> {
    return {
      abi_version: OPTIMAL_WASM_ABI_VERSION,
      wasm_available: () => this.runtime.available,
      operation_counts: () => this.runtime.getOperationCounts(),
      report: (requested: OptimalEngineChoice = "python") => this.runtime.report(requested),
    };
  }
}
