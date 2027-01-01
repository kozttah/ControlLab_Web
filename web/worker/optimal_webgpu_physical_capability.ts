/**
 * Conservative physical-candidate admission for future public training.
 * This is a diagnostic only: it does not expose a motor, attest physical
 * hardware or qualify a profile. The shared EPI probe and private RVT
 * classifier remain unmodified; the classifier is applied to exactly the
 * adapter subsequently used by the shared compute probe.
 */
import { probeOptimalWebGpu, type WebGpuProbeEnvironment, type WebGpuProbeReason } from "./optimal_webgpu_capability.ts";
import { classifyPhysicalRVTAdapter, type PhysicalAdapterEvidence } from "./optimal_webgpu_rvi_physical_session.ts";
import { RVIError } from "./optimal_webgpu_rvi_kernel.ts";

export type PhysicalWebGpuRefusal = "software_refused" | "adapter_unidentified";
export type PhysicalWebGpuProbeResult =
  | { available: true; classification: "hardware_candidate"; reason: null;
      computeProbePassed: true; checkedRows: 4; physicalAttestationRequired: true }
  | { available: false; classification: "unavailable"; reason: PhysicalWebGpuRefusal | WebGpuProbeReason;
      computeProbePassed: false; checkedRows: 0 };

type PhysicalAdapterMetadata = Parameters<typeof classifyPhysicalRVTAdapter>[0];

/**
 * Recheck admission on the actual adapter used in a training session, since a
 * prior standalone probe cannot prove which adapter a later request will get.
 * Return only typed refusal/coarse evidence, never raw driver identifiers.
 */
export function admitPhysicalOptimalWebGpuAdapter(adapter: PhysicalAdapterMetadata):
  { evidence: PhysicalAdapterEvidence; reason: null } |
  { evidence: null; reason: PhysicalWebGpuRefusal } {
  try {
    return { evidence: classifyPhysicalRVTAdapter(adapter), reason: null };
  } catch (error) {
    return { evidence: null, reason: error instanceof RVIError && error.reason === "software_refused"
      ? "software_refused" : "adapter_unidentified" };
  }
}

export async function probePhysicalOptimalWebGpu(options: {
  environment?: WebGpuProbeEnvironment;
  signal?: AbortSignal;
  timeoutMs?: number;
} = {}): Promise<PhysicalWebGpuProbeResult> {
  const failure = (reason: PhysicalWebGpuRefusal | WebGpuProbeReason): PhysicalWebGpuProbeResult =>
    ({ available: false, classification: "unavailable", reason, computeProbePassed: false, checkedRows: 0 });

  if (options.signal?.aborted) return failure("cancelled");
  let environment: WebGpuProbeEnvironment;
  try {
    environment = options.environment ?? {
      dedicatedWorker: Object.prototype.toString.call(globalThis) === "[object DedicatedWorkerGlobalScope]" ||
        globalThis.constructor?.name === "DedicatedWorkerGlobalScope",
      secureContext: globalThis.isSecureContext === true,
      gpu: (globalThis.navigator as unknown as {gpu?: WebGpuProbeEnvironment["gpu"]} | undefined)?.gpu,
    };
  } catch {
    return failure("api_unavailable");
  }

  // A refusal is recorded in the closure only. The shared probe retains sole
  // ownership of timeout, cancellation, device lifetime and dispatch checks.
  // Returning the same adapter (not asking for another) is intentional.
  let refusal: PhysicalWebGpuRefusal | undefined;
  let admitted = false;
  const gpu = environment.gpu;
  const result = await probeOptimalWebGpu({
    environment: {
      dedicatedWorker: environment.dedicatedWorker,
      secureContext: environment.secureContext,
      gpu: gpu ? { async requestAdapter() {
        const adapter = await gpu.requestAdapter();
        if (!adapter) return null;
        const admission = admitPhysicalOptimalWebGpuAdapter(adapter);
        if (admission.reason !== null) {
          refusal = admission.reason;
          return null;
        }
        admitted = true;
        return adapter;
      } } : undefined,
    },
    signal: options.signal,
    timeoutMs: options.timeoutMs,
  });
  if (!result.available) {
    const reason = result.reason ?? "compute_failed";
    return failure(reason === "adapter_unavailable" && refusal ? refusal : reason);
  }
  if (!admitted || result.fallbackAdapter !== false || result.checkedRows !== 4) return failure("adapter_unidentified");
  return { available: true, classification: "hardware_candidate", reason: null,
    computeProbePassed: true, checkedRows: 4, physicalAttestationRequired: true };
}

/** Product training lease. Reuse the precise device which passed the common
 * compute probe: the probe releases its temporary buffers/scopes, while this
 * outer lease owns device destruction on every failure, cancel or exit.
 * No second adapter/device selection can silently change the backend.
 */
export async function openPhysicalOptimalWebGpuDevice(options: {
  environment?: WebGpuProbeEnvironment; signal?: AbortSignal; timeoutMs?: number;
} = {}) {
  const env=options.environment??{
    dedicatedWorker:Object.prototype.toString.call(globalThis)==="[object DedicatedWorkerGlobalScope]"||
      globalThis.constructor?.name==="DedicatedWorkerGlobalScope",
    secureContext:globalThis.isSecureContext===true,
    gpu:(globalThis.navigator as unknown as {gpu?:WebGpuProbeEnvironment["gpu"]}|undefined)?.gpu,
  };
  type Adapter=NonNullable<Awaited<ReturnType<NonNullable<WebGpuProbeEnvironment["gpu"]>["requestAdapter"]>>>;
  type ProbeDevice=Awaited<ReturnType<Adapter["requestDevice"]>>;
  let device:ProbeDevice|undefined,closed=false;
  const close=()=>{if(closed)return;closed=true;try{device?.destroy();}catch{/* already lost */}};
  const bind=<T extends object>(target:T, overrides:Partial<T>):T=>new Proxy(target,{
    get(t,p){if(Object.hasOwn(overrides,p))return Reflect.get(overrides,p);const value=Reflect.get(t,p,t);return typeof value==="function"?value.bind(t):value;},
  });
  try{
    const probe=await probePhysicalOptimalWebGpu({...options,environment:{...env,gpu:env.gpu&&{
      async requestAdapter(){
        const adapter=await env.gpu!.requestAdapter();
        if(!adapter)return null;
        return bind(adapter,{async requestDevice(){
          const actual=await adapter.requestDevice();
          if(closed){actual.destroy();throw new RVIError("closed");}
          device=actual;
          // The probe destroys its temporary lease. Actual device ownership
          // transfers only if all four compute witnesses passed.
          return bind(actual,{destroy(){}});
        }});
      },
    }}});
    if(!probe.available||!device){close();return {probe,device:null,close} as const;}
    return {probe,device:device as unknown as import("./optimal_webgpu_rvi_kernel.ts").Device,close} as const;
  }catch(error){close();throw error;}
}
