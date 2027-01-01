/** Explicit experimental VI + C product request. No fallback and no Auto route. */
import { ControlLabBridgeError, isPlainObject, validateRpcResponse, type RpcRequest, type RpcResponse } from "../bridge/protocol.ts";
import { openPhysicalOptimalWebGpuDevice } from "./optimal_webgpu_physical_capability.ts";
import { openProductViCriticSource } from "./optimal_webgpu_product_vi_source.ts";
import { guardProductTrainingDevice } from "./optimal_webgpu_product_device_guard.ts";
import { RVIError } from "./optimal_webgpu_rvi_kernel.ts";
import type { PyodideInterfaceLike } from "./pyodide_worker.ts";
import type { PyProxyRegistry } from "./pyproxy_guard.ts";

export async function trainExplicitWebGpu(py:PyodideInterfaceLike,registry:PyProxyRegistry,request:RpcRequest,
  prepared:RpcResponse,signal:AbortSignal,maxMemoryBytes:number,interrupt?:Uint8Array,
  progress?:(completed:number,total:number)=>void):Promise<RpcResponse>{
  // Only the Python preflight can admit a mathematical profile. Its failure
  // envelope has original request identity and is returned without GPU use.
  if(prepared.status!=="success")return prepared;
  const admission=prepared.result?.product_admission;
  const fail=(reason:string)=>new ControlLabBridgeError(
    reason==="cancelled"?"CANCELLED":reason==="resource_limit"?"RESOURCE_LIMIT":
      reason==="unsupported_profile"?"UNSUPPORTED_MODEL":reason==="invalid_readback"?"NUMERICAL_INCONCLUSIVE":"SOLVER_UNAVAILABLE",
    "Treinamento experimental WebGPU não concluído.",{
      parameters:{engine:"webgpu",reason},next_step:"Verifique a configuração/dispositivo ou selecione explicitamente Rust ou Python.",
    });
  if(!isPlainObject(admission)||admission.mode!=="C"||!isPlainObject(admission.resource_plan)||
    !isPlainObject(request.payload.problem))throw fail("unsupported_profile");
  const cap=admission.resource_plan.requested_cap;
  if(typeof cap!=="number"||!Number.isSafeInteger(cap)||cap<=0||!Number.isSafeInteger(maxMemoryBytes)||maxMemoryBytes<=0)throw fail("resource_limit");
  const controller=new AbortController();
  const cancelled=()=>signal.aborted||(interrupt!==undefined&&Atomics.load(interrupt,1)!==0);
  const check=()=>{if(cancelled())controller.abort();guard?.check();if(controller.signal.aborted)throw fail("cancelled");};
  const abort=()=>controller.abort();signal.addEventListener("abort",abort,{once:true});
  const poll=setInterval(()=>{if(cancelled())controller.abort();},30);
  let guard:ReturnType<typeof guardProductTrainingDevice>|undefined;
  let lease:Awaited<ReturnType<typeof openPhysicalOptimalWebGpuDevice>>|undefined;
  let source:ReturnType<typeof openProductViCriticSource>|undefined;
  try{
    check();lease=await openPhysicalOptimalWebGpuDevice({signal:controller.signal});check();
    if(!lease.probe.available||!lease.device)throw fail(lease.probe.reason??"adapter_unavailable");
    guard=guardProductTrainingDevice(lease.device,controller.signal,()=>controller.abort());
    source=openProductViCriticSource(py,registry,lease.device,request.payload.problem,Math.min(cap,maxMemoryBytes),
      {signal:controller.signal,cancelled,onProgress:event=>{
        check();
        if(event.stage==="regression")progress?.(Math.min(event.update,source!.schedule.updates),source!.schedule.updates+source!.schedule.epochs);
      }});
    const {updates,epochs}=source.schedule,total=updates+epochs;
    progress?.(0,total);
    const critic=await source.run();check();progress?.(updates,total);
    const actor=await source.runActorC({onEpoch:event=>{check();progress?.(updates+event.epoch+1,total);}});
    check();
    await guard.finish();check();
    const response=validateRpcResponse(source.response(request as unknown as Record<string,unknown>,{
      adapter:lease.probe.classification,kernel:critic.counters.kernel,critic:critic.counters.critic,actor:actor.counters,
    }));
    check();return response;
  }catch(error){
    if(cancelled())throw fail("cancelled");
    if(guard?.reason)throw fail(guard.reason);
    if(error instanceof ControlLabBridgeError)throw error;
    if(error instanceof RVIError)throw fail(error.reason);
    // Pyodide exceptions are not a stable wire format. Never expose raw driver
    // identities or stack traces. Device-specific failures fail closed.
    throw fail("compute_failed");
  }finally{
    clearInterval(poll);signal.removeEventListener("abort",abort);
    try{source?.close();}finally{try{guard?.close();}finally{lease?.close();}}
  }
}
