/**
 * Private I04 async hint boundary, not a solver or a public route.
 * All data crossing an await are owned JS typed arrays. The host must certify
 * every hint against its frozen f64 candidate group, replay the exact winner,
 * or evaluate the entire group in reference order (I03).
 */
import type { WebGpuProbeEnvironment } from "./optimal_webgpu_capability.ts";

export type HintFailure = "adapter_unavailable" | "device_lost" | "timeout" |
  "cancelled" | "resource_limit" | "invalid_readback" | "unsupported_profile";

export interface HintBatch {
  pairs: Float32Array;
  offsets: Uint32Array;
  incumbents: Float32Array; // -1 = no previous incumbent
}
export interface HintTelemetry {
  adapterAvailable: boolean;
  submissions: number;
  readbacks: number;
  readbackRows: number;
  uploadBytes: number;
  downloadBytes: number;
  submitToMapMs: number | null;
  allocatedBufferBytes: number;
}
export interface HintResult {
  reason: HintFailure | null;
  hints: Int32Array | null;
  telemetry: HintTelemetry;
}
export interface HintOptions {
  environment?: WebGpuProbeEnvironment;
  signal?: AbortSignal;
  timeoutMs?: number;
  maxBufferBytes?: number;
}
type Adapter = NonNullable<Awaited<ReturnType<NonNullable<WebGpuProbeEnvironment["gpu"]>["requestAdapter"]>>>;
type Device = Awaited<ReturnType<Adapter["requestDevice"]>>;
type GpuBuffer = ReturnType<Device["createBuffer"]>;
type WritableQueue = Device["queue"] & {writeBuffer(buffer: GpuBuffer, offset: number, data: ArrayBuffer): void};

const defaultBudget = 32 * 1024 * 1024;
const maxGroupCandidates = 1024;
const marker = 0x5a17c0de;
const shader = `
@group(0) @binding(0) var<storage, read> input: array<u32>;
@group(0) @binding(1) var<storage, read_write> output: array<u32>;
@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) gid: vec3u) {
  let row = gid.x;
  let rows = input[0u];
  if (row >= rows) { return; }
  let row_offset = 1u + 3u * row;
  let start = input[row_offset];
  let count = input[row_offset + 1u];
  let previous = bitcast<f32>(input[row_offset + 2u]);
  var best = select(previous, 2.0, previous < 0.0);
  var winner = 0xffffffffu;
  for (var j = 0u; j < count; j++) {
    let pair = 1u + 3u * rows + 2u * (start + j);
    let g = bitcast<f32>(input[pair]);
    let w = bitcast<f32>(input[pair + 1u]);
    let c = g * (1.0 - w);
    let score = (w + c) / (1.0 + c);
    if (score < best) { best = score; winner = j; }
  }
  output[2u * row] = winner;
  output[2u * row + 1u] = 0x5a17c0deu ^ row;
}`;

function environment(): WebGpuProbeEnvironment {
  const nav = globalThis.navigator as unknown as {gpu?: WebGpuProbeEnvironment["gpu"]} | undefined;
  return {dedicatedWorker: Object.prototype.toString.call(globalThis) === "[object DedicatedWorkerGlobalScope]" ||
      globalThis.constructor?.name === "DedicatedWorkerGlobalScope",
    secureContext: globalThis.isSecureContext === true, gpu: nav?.gpu};
}
function quiet(action: () => void) { try { action(); } catch { /* best effort cleanup */ } }
function blankTelemetry(): HintTelemetry {
  return {adapterAvailable:false, submissions:0, readbacks:0, readbackRows:0, uploadBytes:0,
    downloadBytes:0, submitToMapMs:null, allocatedBufferBytes:0};
}

interface Prepared {
  input: Uint32Array;
  counts: Uint32Array;
  hasIncumbent: Uint8Array;
  rows: number;
  outputBytes: number;
}
/** Synchronous validation + copy, before any await. Never retain input proxies. */
function prepare(batch: HintBatch, budget: number): Prepared | HintFailure {
  if (!(batch.pairs instanceof Float32Array) || !(batch.offsets instanceof Uint32Array) ||
      !(batch.incumbents instanceof Float32Array) ||
      ![batch.pairs, batch.offsets, batch.incumbents].every(a => a.buffer instanceof ArrayBuffer)) {
    return "unsupported_profile";
  }
  const rows = batch.incumbents.length;
  if (rows < 1 || batch.offsets.length !== rows + 1 || batch.pairs.length % 2 !== 0 ||
      batch.offsets[0] !== 0 || batch.offsets[rows] !== batch.pairs.length / 2) return "unsupported_profile";
  const inputBytes = 4 * (1 + 3 * rows + batch.pairs.length);
  const outputBytes = 8 * rows;
  // Budget includes packed CPU input/counts, GPU input/output/staging,
  // and copied CPU readback/hint. Not a measured process memory peak.
  if (!Number.isSafeInteger(budget) || budget < 1 || budget > defaultBudget ||
      2 * inputBytes + 4 * outputBytes + 5 * rows > budget) return "resource_limit";
  const input = new Uint32Array(inputBytes / 4);
  const floats = new Float32Array(input.buffer);
  const counts = new Uint32Array(rows);
  const hasIncumbent = new Uint8Array(rows);
  input[0] = rows;
  for (let row = 0; row < rows; row++) {
    const start = batch.offsets[row], count = batch.offsets[row + 1] - start;
    const incumbent = batch.incumbents[row];
    if (count < 1 || count > maxGroupCandidates || !(incumbent === -1 || incumbent >= 0 && incumbent <= 1)) {
      return "unsupported_profile";
    }
    const meta = 1 + 3 * row;
    input[meta] = start; input[meta+1] = count; floats[meta+2] = incumbent;
    counts[row] = count; hasIncumbent[row] = incumbent === -1 ? 0 : 1;
  }
  for (let j = 0; j < batch.pairs.length; j += 2) {
    const g = batch.pairs[j], w = batch.pairs[j+1];
    // A positive f64 stage may round to f32 zero; still harmless as hint.
    if (!(g >= 0 && g <= 1 && w >= 0 && w <= 1)) return "unsupported_profile";
    floats[1 + 3 * rows + j] = g; floats[2 + 3 * rows + j] = w;
  }
  return {input, counts, hasIncumbent, rows, outputBytes};
}
function fits(limits: Adapter["limits"], data: Prepared): boolean {
  const need = Math.max(data.input.byteLength, data.outputBytes);
  return [[limits.maxBufferSize, need], [limits.maxStorageBufferBindingSize, need],
    [limits.maxStorageBuffersPerShaderStage, 2], [limits.maxComputeInvocationsPerWorkgroup, 64],
    [limits.maxComputeWorkgroupSizeX, 64], [limits.maxComputeWorkgroupsPerDimension, Math.ceil(data.rows/64)]]
    .every(([actual, required]) => Number.isSafeInteger(actual) && actual >= required);
}

/** GPU computes only hints. No GPU row is certified or accepted here. */
export async function runWebGpuHints(batch: HintBatch, options: HintOptions = {}): Promise<HintResult> {
  const telemetry = blankTelemetry();
  const fail = (reason: HintFailure): HintResult => ({reason, hints:null, telemetry});
  const signal = options.signal;
  if (signal?.aborted) return fail("cancelled");
  const timeout = options.timeoutMs ?? 10000;
  if (!Number.isFinite(timeout) || timeout <= 0 || timeout > 120000) return fail("timeout");
  let data: Prepared | HintFailure;
  let env: WebGpuProbeEnvironment;
  try { data = prepare(batch, options.maxBufferBytes ?? defaultBudget); env = options.environment ?? environment(); }
  catch { return fail("unsupported_profile"); }
  if (typeof data === "string") return fail(data);
  if (!env.dedicatedWorker || !env.secureContext || !env.gpu) return fail("adapter_unavailable");
  let stopped: HintFailure | null = null;
  let stop!: (reason: HintFailure) => void;
  const termination = new Promise<never>((_, reject) => {
    stop = reason => { if (stopped === null) { stopped = reason; reject(reason); } };
  });
  void termination.catch(() => undefined);
  const onAbort = () => stop("cancelled");
  signal?.addEventListener("abort", onAbort, {once:true});
  const timer = setTimeout(() => stop("timeout"), timeout);
  const awaitStep = async <T>(pending: Promise<T>): Promise<T> => {
    const value = await Promise.race([termination, pending]);
    if (stopped !== null) throw stopped;
    return value;
  };
  let device: Device | undefined, input: GpuBuffer | undefined, output: GpuBuffer | undefined, staging: GpuBuffer | undefined;
  let mapped = false, scopeCount = 0, finished = false;
  let phase: HintFailure = "adapter_unavailable";
  try {
    if (signal?.aborted) return fail("cancelled");
    const adapter = await awaitStep(env.gpu.requestAdapter());
    if (!adapter) return fail("adapter_unavailable");
    telemetry.adapterAvailable = true;
    if (!fits(adapter.limits, data)) return fail("resource_limit");
    phase = "device_lost";
    const d = await awaitStep(adapter.requestDevice().then(late => {
      if (finished) quiet(() => late.destroy()); else device = late;
      return late;
    }));
    device = d;
    if (!fits(d.limits, data)) return fail("resource_limit");
    void d.lost.then(() => { if (!finished) stop("device_lost"); }, () => { if (!finished) stop("device_lost"); });
    phase = "invalid_readback";
    for (const filter of ["internal", "out-of-memory", "validation"] as const) { d.pushErrorScope(filter); scopeCount++; }
    input = d.createBuffer({size:data.input.byteLength, usage:0x80 | 8});
    output = d.createBuffer({size:data.outputBytes, usage:0x80 | 4});
    staging = d.createBuffer({size:data.outputBytes, usage:1 | 8});
    telemetry.allocatedBufferBytes = data.input.byteLength + 2 * data.outputBytes;
    const pipeline = await awaitStep(d.createComputePipelineAsync({
      layout:"auto", compute:{module:d.createShaderModule({code:shader}), entryPoint:"main"},
    }));
    const group = d.createBindGroup({layout:pipeline.getBindGroupLayout(0), entries:[
      {binding:0,resource:{buffer:input}}, {binding:1,resource:{buffer:output}},
    ]});
    (d.queue as WritableQueue).writeBuffer(input, 0, data.input.buffer as ArrayBuffer);
    telemetry.uploadBytes = data.input.byteLength;
    const encoder = d.createCommandEncoder();
    const pass = encoder.beginComputePass();
    pass.setPipeline(pipeline); pass.setBindGroup(0, group);
    pass.dispatchWorkgroups(Math.ceil(data.rows/64)); pass.end();
    encoder.copyBufferToBuffer(output, 0, staging, 0, data.outputBytes);
    const submitted = performance.now();
    d.queue.submit([encoder.finish()]); telemetry.submissions++;
    await awaitStep(staging.mapAsync(1, 0, data.outputBytes)); mapped = true;
    telemetry.submitToMapMs = performance.now() - submitted;
    const bytes = staging.getMappedRange(0, data.outputBytes);
    if (bytes.byteLength !== data.outputBytes) return fail("invalid_readback");
    const raw = new Uint32Array(bytes).slice();
    telemetry.downloadBytes = bytes.byteLength;
    staging.unmap(); mapped = false;
    while (scopeCount > 0) {
      const pending = d.popErrorScope(); scopeCount--;
      if (await awaitStep(pending)) return fail("invalid_readback");
    }
    const hints = new Int32Array(data.rows);
    for (let row = 0; row < data.rows; row++) {
      const hint = raw[2*row];
      if (raw[2*row+1] !== (marker ^ row) >>> 0 ||
          (hint === 0xffffffff ? !data.hasIncumbent[row] : hint >= data.counts[row])) return fail("invalid_readback");
      hints[row] = hint === 0xffffffff ? -1 : hint;
    }
    if (signal?.aborted || stopped) return fail(stopped ?? "cancelled");
    telemetry.readbacks = 1; telemetry.readbackRows = data.rows;
    return {reason:null, hints, telemetry};
  } catch { return fail(stopped ?? phase); }
  finally {
    finished = true; clearTimeout(timer); signal?.removeEventListener("abort", onAbort);
    if (mapped) quiet(() => staging?.unmap());
    quiet(() => staging?.destroy()); quiet(() => output?.destroy()); quiet(() => input?.destroy());
    while (device && scopeCount > 0) {
      scopeCount--;
      quiet(() => { void device!.popErrorScope().catch(() => undefined); });
    }
    quiet(() => device?.destroy());
  }
}

/** Only owned DTO-like data, never shared memory or custom live objects. */
function ownedResult(value: unknown, seen = new Set<object>()): boolean {
  if (value === null || value === undefined || typeof value === "string" ||
      typeof value === "boolean" || typeof value === "number") return true;
  if (typeof value !== "object" || seen.has(value)) return false;
  if (value instanceof ArrayBuffer) return true;
  if (ArrayBuffer.isView(value)) return value.buffer instanceof ArrayBuffer;
  if (Object.getPrototypeOf(value) !== Object.prototype && !Array.isArray(value)) return false;
  seen.add(value);
  const valid = Object.values(value).every(v => ownedResult(v, seen));
  seen.delete(value);
  return valid;
}
export type StageResult<T> =
  | {outcome:"complete"; generation:number; value:T; hintResult:HintResult}
  | {outcome:"incomplete"; generation:number; reason:"cancelled" | "stale" | "host_failed"; hintResult:HintResult};
/**
 * Single-owner generation gate. A synchronous host resume is a PURE proposal
 * (no model-store commit); it must return an owned value, never a PyProxy or
 * Promise. Its caller owns the eventual atomic commit. On non-cancellation GPU
 * failure resume receives null and runs full f64 reference group(s).
 */
export class WebGpuAsyncStage {
  private generation = 0;
  private active?: AbortController;
  invalidate(): void { this.generation++; this.active?.abort(); this.active = undefined; }
  /** The caller must recheck synchronously at any later atomic commit. */
  isCurrent(generation: number): boolean { return generation === this.generation; }
  async run<T>(
    batch: HintBatch, options: HintOptions,
    resume: (hints: Int32Array | null, reason: HintFailure | null) => T,
  ): Promise<StageResult<T>> {
    this.invalidate();
    const generation = this.generation;
    const controller = new AbortController();
    this.active = controller;
    const outer = options.signal;
    const abort = () => controller.abort();
    outer?.addEventListener("abort", abort, {once:true});
    if (outer?.aborted) abort();
    try {
      const hintResult = await runWebGpuHints(batch, {...options, signal:controller.signal});
      if (generation !== this.generation) return {outcome:"incomplete",generation,reason:"stale",hintResult};
      if (controller.signal.aborted || hintResult.reason === "cancelled") {
        return {outcome:"incomplete",generation,reason:"cancelled",hintResult};
      }
      try {
        const proposed = resume(hintResult.hints?.slice() ?? null, hintResult.reason);
        // structuredClone rejects PyProxy/function/Promise and establishes
        // detached ownership; no live host object escapes this boundary.
        if (proposed instanceof Promise) {
          void proposed.catch(() => undefined);
          throw new TypeError("async resume");
        }
        const value = structuredClone(proposed);
        if (!ownedResult(value)) throw new TypeError("unowned result");
        if (generation !== this.generation) return {outcome:"incomplete",generation,reason:"stale",hintResult};
        if (controller.signal.aborted) return {outcome:"incomplete",generation,reason:"cancelled",hintResult};
        return {outcome:"complete",generation,value,hintResult};
      } catch { return {outcome:"incomplete",generation,reason:"host_failed",hintResult}; }
    } finally {
      outer?.removeEventListener("abort", abort);
      if (generation === this.generation) this.active = undefined;
    }
  }
}
