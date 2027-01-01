/** Explicit experimental VI + C product request. No fallback and no Auto route. */
import { ControlLabBridgeError, isPlainObject, validateRpcResponse, type RpcRequest, type RpcResponse } from "../bridge/protocol.ts";
import { openPhysicalOptimalWebGpuDevice } from "./optimal_webgpu_physical_capability.ts";
import { openProductViCriticSource } from "./optimal_webgpu_product_vi_source.ts";
import { guardProductTrainingDevice } from "./optimal_webgpu_product_device_guard.ts";
import { RVIError } from "./optimal_webgpu_rvi_kernel.ts";
import { RVSPUncertain } from "./optimal_webgpu_rvi_selective.ts";
import type { PyodideInterfaceLike } from "./pyodide_worker.ts";
import type { PyProxyRegistry } from "./pyproxy_guard.ts";

const phaseLabels={
  admission:"admissão",device_probe:"verificação do dispositivo",source_open:"preparação da sessão",
  critic_init:"inicialização do crítico",teacher:"avaliação do professor",regression:"regressão do crítico",
  critic_commit:"registro da atualização do crítico",final_teacher:"professor final do crítico",
  critic_finalize:"fechamento do crítico",actor_init:"inicialização do ator",actor_epoch:"treino do ator",
  actor_finalize:"fechamento do ator",device_finalize:"verificação final do dispositivo",response:"montagem do resultado",
} as const;
type TrainingPhase=keyof typeof phaseLabels;
type FailureOrigin="boundary"|"device_guard"|"kernel"|"numeric_guard"|"host";

export function productTrainingFailure(reason:string,phase:TrainingPhase,criticUpdateObserved:number,
  actorEpochsCompleted:number,origin:FailureOrigin="boundary"){
  const numerical=reason==="invalid_readback"||reason==="numerically_uncertain";
  const message=`Treinamento experimental WebGPU não concluído. Etapa registrada: ${phaseLabels[phase]}. Última atualização do crítico iniciada: ${criticUpdateObserved}; épocas do ator concluídas: ${actorEpochsCompleted}.`+
    (reason==="numerically_uncertain"?" A precisão disponível não resolveu uma decisão numérica.":"")+
    (origin==="device_guard"?" Erro detectado pelo dispositivo.":origin==="host"?" Falha na coordenação do treino.":"");
  return new ControlLabBridgeError(reason==="cancelled"?"CANCELLED":reason==="resource_limit"?"RESOURCE_LIMIT":
      reason==="unsupported_profile"?"UNSUPPORTED_MODEL":numerical?"NUMERICAL_INCONCLUSIVE":"SOLVER_UNAVAILABLE",message,{
    parameters:{engine:"webgpu",reason,phase,critic_update_observed:criticUpdateObserved,actor_epochs_completed:actorEpochsCompleted,origin},
    next_step:"Verifique a configuração/dispositivo ou selecione explicitamente Rust ou Python.",
  });
}

export function productTrainingReason(error:unknown):{reason:string;origin:FailureOrigin}{
  if(error instanceof RVSPUncertain)return {reason:error.reason,origin:"numeric_guard"};
  if(error instanceof RVIError)return {reason:error.reason,origin:"kernel"};
  return {reason:"compute_failed",origin:"host"};
}

export async function trainExplicitWebGpu(py:PyodideInterfaceLike,registry:PyProxyRegistry,request:RpcRequest,
  prepared:RpcResponse,signal:AbortSignal,maxMemoryBytes:number,interrupt?:Uint8Array,
  progress?:(completed:number,total:number)=>void):Promise<RpcResponse>{
  // Only the Python preflight can admit a mathematical profile. Its failure
  // envelope has original request identity and is returned without GPU use.
  if(prepared.status!=="success")return prepared;
  const admission=prepared.result?.product_admission;
  let phase:TrainingPhase="admission",criticUpdateObserved=0,actorEpochsCompleted=0;
  const fail=(reason:string,origin:FailureOrigin="boundary")=>productTrainingFailure(
    reason,phase,criticUpdateObserved,actorEpochsCompleted,origin);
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
    phase="device_probe";check();lease=await openPhysicalOptimalWebGpuDevice({signal:controller.signal});check();
    if(!lease.probe.available||!lease.device)throw fail(lease.probe.reason??"adapter_unavailable");
    guard=guardProductTrainingDevice(lease.device,controller.signal,()=>controller.abort());
    phase="source_open";source=openProductViCriticSource(py,registry,lease.device,request.payload.problem,Math.min(cap,maxMemoryBytes),
      {signal:controller.signal,cancelled,onStage:(stage,update)=>{
        phase=stage;
        if(Number.isSafeInteger(update)&&update>=0&&update<=40)criticUpdateObserved=Math.max(criticUpdateObserved,update);
      },onProgress:event=>{
        check();
        if(event.stage==="regression")progress?.(Math.min(event.update,source!.schedule.updates),source!.schedule.updates+source!.schedule.epochs);
      }});
    const {updates,epochs}=source.schedule,total=updates+epochs;
    progress?.(0,total);
    phase="critic_init";
    const critic=await source.run();check();progress?.(updates,total);
    phase="actor_init";
    const actor=await source.runActorC({onStage:stage=>{phase=stage;},onEpoch:event=>{
      check();
      if(Number.isSafeInteger(event.epoch)&&event.epoch>=0&&event.epoch<80)actorEpochsCompleted=event.epoch+1;
      progress?.(updates+event.epoch+1,total);
    }});
    check();
    phase="device_finalize";await guard.finish();check();
    phase="response";const response=validateRpcResponse(source.response(request as unknown as Record<string,unknown>,{
      adapter:lease.probe.classification,kernel:critic.counters.kernel,critic:critic.counters.critic,actor:actor.counters,
    }));
    check();return response;
  }catch(error){
    if(cancelled())throw fail("cancelled");
    if(guard?.reason)throw fail(guard.reason,"device_guard");
    if(error instanceof ControlLabBridgeError)throw error;
    // Pyodide exceptions are not a stable wire format. Never expose raw driver
    // identities or stack traces. Device-specific failures fail closed.
    const {reason,origin}=productTrainingReason(error);
    throw fail(reason,origin);
  }finally{
    clearInterval(poll);signal.removeEventListener("abort",abort);
    try{source?.close();}finally{try{guard?.close();}finally{lease?.close();}}
  }
}
