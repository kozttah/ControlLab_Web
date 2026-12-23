/**
 * Bounded, isolated capability probe. This is NOT an optimal-control engine,
 * a route qualification or a physical-GPU performance measurement.
 * The injected surface is deliberately minimal: no build-time GPU dependency.
 */
export type WebGpuProbeReason = "not_dedicated_worker" | "insecure_context" | "api_unavailable" |
  "adapter_unavailable" | "adapter_failed" | "limits_unsupported" | "device_failed" |
  "device_lost" | "compute_failed" | "readback_mismatch" | "cancelled" | "timeout";

export interface WebGpuProbeResult {
  available: boolean;
  reason: WebGpuProbeReason | null;
  // null means the implementation did not expose a reliable fallback flag.
  fallbackAdapter: boolean | null;
  checkedRows: number;
}

interface Limits {
  maxBufferSize: number;
  maxStorageBufferBindingSize: number;
  maxStorageBuffersPerShaderStage: number;
  maxComputeInvocationsPerWorkgroup: number;
  maxComputeWorkgroupSizeX: number;
  maxComputeWorkgroupsPerDimension: number;
}
interface Buffer {
  mapAsync(mode: number, offset: number, size: number): Promise<void>;
  getMappedRange(offset: number, size: number): ArrayBuffer;
  unmap(): void;
  destroy(): void;
}
interface Pipeline { getBindGroupLayout(index: number): unknown }
interface Pass {
  setPipeline(pipeline: Pipeline): void;
  setBindGroup(index: number, group: unknown): void;
  dispatchWorkgroups(x: number): void;
  end(): void;
}
interface Encoder {
  beginComputePass(): Pass;
  copyBufferToBuffer(source: Buffer, sourceOffset: number, destination: Buffer, destinationOffset: number, size: number): void;
  finish(): unknown;
}
interface Device {
  readonly limits: Limits;
  readonly lost: Promise<unknown>;
  readonly queue: { submit(commands: unknown[]): void };
  pushErrorScope(filter: "validation" | "out-of-memory" | "internal"): void;
  popErrorScope(): Promise<unknown>;
  createBuffer(options: { size: number; usage: number }): Buffer;
  createShaderModule(options: {code: string}): unknown;
  createComputePipelineAsync(options: {layout: "auto"; compute: {module: unknown; entryPoint: string}}): Promise<Pipeline>;
  createBindGroup(options: {layout: unknown; entries: {binding: number; resource: {buffer: Buffer}}[]}): unknown;
  createCommandEncoder(): Encoder;
  destroy(): void;
}
interface Adapter {
  readonly limits: Limits;
  readonly info?: {isFallbackAdapter?: boolean};
  readonly isFallbackAdapter?: boolean;
  requestDevice(): Promise<Device>;
}
export interface WebGpuProbeEnvironment {
  dedicatedWorker: boolean;
  secureContext: boolean;
  gpu?: {requestAdapter(): Promise<Adapter | null>};
}

function currentEnvironment(): WebGpuProbeEnvironment {
  const dedicated = Object.prototype.toString.call(globalThis) === "[object DedicatedWorkerGlobalScope]" ||
    globalThis.constructor?.name === "DedicatedWorkerGlobalScope";
  const nav = globalThis.navigator as unknown as {gpu?: WebGpuProbeEnvironment["gpu"]} | undefined;
  return {dedicatedWorker: dedicated, secureContext: globalThis.isSecureContext === true, gpu: nav?.gpu};
}

const bytes = 16;
const shader = `
@group(0) @binding(0) var<storage, read_write> result: array<u32>;
@compute @workgroup_size(4)
fn main(@builtin(global_invocation_id) id: vec3u) {
  if (id.x < 4u) { result[id.x] = 3u + 7u * id.x; }
}
`;
const fits = (limits: Limits) => [
  [limits.maxBufferSize, bytes],
  [limits.maxStorageBufferBindingSize, bytes],
  [limits.maxStorageBuffersPerShaderStage, 1],
  [limits.maxComputeInvocationsPerWorkgroup, 4],
  [limits.maxComputeWorkgroupSizeX, 4],
  [limits.maxComputeWorkgroupsPerDimension, 1],
].every(([actual, minimum]) => Number.isSafeInteger(actual) && actual >= minimum);

function quiet(action: () => void): void {
  try { action(); } catch { /* disposal is best effort; never mask the failure */ }
}

/** No device, buffer, raw adapter identifier or exception leaves this probe. */
export async function probeOptimalWebGpu(options: {
  environment?: WebGpuProbeEnvironment;
  signal?: AbortSignal;
  timeoutMs?: number;
} = {}): Promise<WebGpuProbeResult> {
  let fallbackAdapter: boolean | null = null;
  const failure = (reason: WebGpuProbeReason): WebGpuProbeResult =>
    ({available: false, reason, fallbackAdapter, checkedRows: 0});
  const signal = options.signal;
  if (signal?.aborted) return failure("cancelled");
  let env: WebGpuProbeEnvironment;
  try { env = options.environment ?? currentEnvironment(); }
  catch { return failure("api_unavailable"); }
  if (!env.dedicatedWorker) return failure("not_dedicated_worker");
  if (!env.secureContext) return failure("insecure_context");
  if (!env.gpu) return failure("api_unavailable");

  const timeoutMs = options.timeoutMs ?? 5000;
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0 || timeoutMs > 10000) return failure("timeout");
  let stopped: WebGpuProbeReason | null = null;
  let stop!: (reason: WebGpuProbeReason) => void;
  const termination = new Promise<never>((_resolve, reject) => {
    stop = reason => { if (stopped === null) { stopped = reason; reject(reason); } };
  });
  // A terminal event may precede the first await; absorb the rejection while
  // retaining the same promise as a race participant for every pending step.
  void termination.catch(() => undefined);
  const onAbort = () => stop("cancelled");
  signal?.addEventListener("abort", onAbort, {once: true});
  const timer = setTimeout(() => stop("timeout"), timeoutMs);
  const awaitStep = async <T>(pending: Promise<T>): Promise<T> => {
    const value = await Promise.race([termination, pending]);
    if (stopped !== null) throw stopped;
    return value;
  };
  let device: Device | undefined;
  let output: Buffer | undefined;
  let staging: Buffer | undefined;
  let mapped = false;
  let scopeCount = 0;
  let finished = false;
  let phase: WebGpuProbeReason = "adapter_failed";
  try {
    if (signal?.aborted) stop("cancelled");
    if (stopped) return failure(stopped);
    const adapter = await awaitStep(env.gpu.requestAdapter());
    if (!adapter) return failure("adapter_unavailable");
    const flag = adapter.info?.isFallbackAdapter ?? adapter.isFallbackAdapter;
    fallbackAdapter = typeof flag === "boolean" ? flag : null;
    if (!fits(adapter.limits)) return failure("limits_unsupported");
    if (stopped) return failure(stopped);
    phase = "device_failed";
    const requested = adapter.requestDevice();
    // A cancelled/timed-out requestDevice may still resolve later: dispose
    // the late device, even though the original RPC already returned.
    const activeDevice = await awaitStep(requested.then(late => {
      if (finished) quiet(() => late.destroy());
      else device = late;
      return late;
    }));
    device = activeDevice;
    if (!fits(activeDevice.limits)) return failure("limits_unsupported");
    void activeDevice.lost.then(() => { if (!finished) stop("device_lost"); },
      () => { if (!finished) stop("device_lost"); });
    phase = "compute_failed";
    for (const filter of ["internal", "out-of-memory", "validation"] as const) {
      activeDevice.pushErrorScope(filter);
      scopeCount++;
    }
    output = activeDevice.createBuffer({size: bytes, usage: 0x0080 | 0x0004}); // STORAGE | COPY_SRC
    staging = activeDevice.createBuffer({size: bytes, usage: 0x0001 | 0x0008}); // MAP_READ | COPY_DST
    const pipeline = await awaitStep(activeDevice.createComputePipelineAsync({
      layout: "auto", compute: {module: activeDevice.createShaderModule({code: shader}), entryPoint: "main"},
    }));
    const group = activeDevice.createBindGroup({layout: pipeline.getBindGroupLayout(0),
      entries: [{binding: 0, resource: {buffer: output}}]});
    const encoder = activeDevice.createCommandEncoder();
    const pass = encoder.beginComputePass();
    pass.setPipeline(pipeline);
    pass.setBindGroup(0, group);
    pass.dispatchWorkgroups(1);
    pass.end();
    encoder.copyBufferToBuffer(output, 0, staging, 0, bytes);
    activeDevice.queue.submit([encoder.finish()]);
    await awaitStep(staging.mapAsync(1, 0, bytes)); // READ
    mapped = true;
    const actual = new Uint32Array(staging.getMappedRange(0, bytes)).slice();
    staging.unmap();
    mapped = false;
    while (scopeCount > 0) {
      const pending = activeDevice.popErrorScope();
      scopeCount--;
      if (await awaitStep(pending)) return failure("compute_failed");
    }
    if (signal?.aborted || stopped) return failure(stopped ?? "cancelled");
    if (actual.length !== 4 || actual.some((v, i) => v !== 3 + 7 * i)) return failure("readback_mismatch");
    return {available: true, reason: null, fallbackAdapter, checkedRows: 4};
  } catch {
    return failure(stopped ?? phase);
  } finally {
    finished = true;
    clearTimeout(timer);
    signal?.removeEventListener("abort", onAbort);
    if (mapped) quiet(() => staging?.unmap());
    quiet(() => staging?.destroy());
    quiet(() => output?.destroy());
    while (device && scopeCount > 0) {
      scopeCount--;
      quiet(() => { void device!.popErrorScope().catch(() => undefined); });
    }
    quiet(() => device?.destroy());
  }
}
