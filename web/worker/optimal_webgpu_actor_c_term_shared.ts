/** RBC only, one evaluator pipeline across explicit RB and C bind groups.
 * C-only retains the accepted component unchanged. */
import {RVIError,type Buffer,type Device,type Encoder,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {prepareActorVIScoreShader} from "./optimal_webgpu_actor_vi_score.ts";
import {ACTOR_C_TERM_LAYOUT as L,actorCTermReservation,actorCTermBindings,prepareActorCTermShaders,type ActorCTermResources,type ActorCTermOptions} from "./optimal_webgpu_actor_c_term.ts";
const B=L.batch,H=L.chunks,P=L.params,STORAGE=128;
function ensure(v:unknown,reason:Reason="unsupported_profile"):asserts v{if(!v)throw new RVIError(reason);}
const storage=(binding:number,name:string,mode:"read"|"read_write",scalar="f32")=>`@group(0) @binding(${binding}) var<storage,${mode}> ${name}:array<${scalar}>;`;
const progress=(binding=0)=>`@group(0) @binding(${binding}) var<storage,read_write> pr:array<atomic<u32>>;`;
function replaceOnce(s:string,a:string,b:string){ensure(s.split(a).length===2);return s.replace(a,b);}
type SizedBuffer=Buffer&{readonly size:number;readonly usage:number};
export type ActorSharedCTermResources=ActorCTermResources&Readonly<{scorePhaseRB:Buffer;scorePhaseC:Buffer}>;
export function actorSharedCTermReservation(graphNodes:number,rows:number,audit=false){
 const old=actorCTermReservation(graphNodes,rows,audit);
 return Object.freeze({...old,totalBytes:old.totalBytes+8,resources:Object.freeze([...old.resources,Object.freeze({name:"scorePhaseRB" as const,size:4}),Object.freeze({name:"scorePhaseC" as const,size:4})])});
}
export function actorSharedCTermBindings(audit=false){
 const old=actorCTermBindings(audit);
 return Object.freeze({...old,actor_c_score:[...old.actor_c_score,{name:"scorePhaseC" as const,binding:7,access:"read-only-storage" as const}]});
}
/** RBC only: share one compiled evaluator, selecting its admission rules
 * with immutable phase buffers in two bind groups. The numerical body is
 * exactly the standalone actor VI score; the C admission is source-identical. */
export function prepareActorSharedScoreShader(vjp:string,graphNodes:number){
 let shader=prepareActorVIScoreShader(vjp,graphNodes);
 shader=replaceOnce(shader,"@compute @workgroup_size(64) fn actor_vi_score",progress(3)+storage(6,"c_ctl","read","u32")+storage(7,"score_phase","read","u32")+"\n@compute @workgroup_size(64) fn actor_shared_score");
 shader=replaceOnce(shader,"let row=id.x;if(row>=64u){return;}let n=inputs_buf[0];let o=row*100u;",
  "let row=id.x;if(row>=64u){return;}let n=inputs_buf[0];let phase=score_phase[0];if(phase==1u){if(atomicLoad(&pr[4])!=0u){return;}if(!finite(n)){atomicOr(&pr[4],1u);return;}let base=c_ctl[65]*64u;let expected=min(64u,c_ctl[64]-min(base,c_ctl[64]));if(c_ctl[65]>=16u||c_ctl[67]!=min(base,c_ctl[64])||n!=f32(expected)){atomicOr(&pr[4],1u);return;}if(n==0.){return;}}else if(phase!=0u){atomicOr(&pr[4],1u);return;}let o=row*100u;");
 return shader;
}

export async function createActorSharedCTerm(device:Device,resources:ActorSharedCTermResources,opt:ActorCTermOptions={}){
 ensure(resources!==null&&typeof resources==="object"&&opt!==null&&typeof opt==="object");
 const audit=resources.audit!==undefined;
 const reservation=actorSharedCTermReservation(resources.graphNodes,resources.rows,audit),limits=device.limits;
 ensure(Number.isSafeInteger(opt.maxBytes??reservation.totalBytes)&&(opt.maxBytes??reservation.totalBytes)>=reservation.totalBytes,"resource_limit");
 ensure([limits.maxBufferSize,limits.maxStorageBufferBindingSize,limits.maxStorageBuffersPerShaderStage,limits.maxComputeInvocationsPerWorkgroup,limits.maxComputeWorkgroupSizeX,limits.maxComputeWorkgroupsPerDimension].every(Number.isSafeInteger)
  &&limits.maxStorageBuffersPerShaderStage>=8&&limits.maxComputeInvocationsPerWorkgroup>=64&&limits.maxComputeWorkgroupSizeX>=64&&limits.maxComputeWorkgroupsPerDimension>=Math.ceil(P/64)
  &&reservation.resources.every(r=>r.size%4===0&&r.size<=limits.maxBufferSize&&r.size<=limits.maxStorageBufferBindingSize),"resource_limit");
 const buffers=reservation.resources.map(r=>resources[r.name] as SizedBuffer);
 ensure(new Set(buffers).size===buffers.length&&buffers.every((b,i)=>b&&b.size===reservation.resources[i].size&&Number.isSafeInteger(b.usage)&&(b.usage&STORAGE)!==0),"resource_limit");
 const timeout=opt.timeoutMs??30000;ensure(Number.isFinite(timeout)&&timeout>0&&timeout<=75000,"timeout");
 let closed=false,lost=false;const ops=new Map<string,{pipeline:unknown;bind:unknown}>();
 const counters={pipelineCreates:0,dispatches:0,allocatedBytes:0,uploads:0,submits:0,maps:0,copies:0};
 const check=()=>{ensure(!lost,"device_lost");ensure(!opt.signal?.aborted,"cancelled");ensure(!closed,"closed");opt.check?.();};
 check();const deadline=performance.now()+timeout;let stop!:(reason:Reason)=>void;
 const interrupted=new Promise<never>((_,reject)=>{stop=reason=>reject(new RVIError(reason));});void interrupted.catch(()=>{});
 const gone=()=>{lost=true;stop("device_lost");};void device.lost.then(gone,gone);
 const abort=()=>stop("cancelled");opt.signal?.addEventListener("abort",abort,{once:true});
 const timer=setTimeout(()=>stop("timeout"),timeout);
 const compiling=()=>{check();ensure(performance.now()<deadline,"timeout");};
 const wait=<T>(p:Promise<T>)=>Promise.race([p,interrupted]);
 const close=()=>{closed=true;ops.clear();opt.signal?.removeEventListener("abort",abort);};
 try{
  const shaders=prepareActorCTermShaders(resources.vjp,resources.graphNodes,resources.rows,audit),specs=actorSharedCTermBindings(audit);
  for(const entry of Object.keys(shaders) as (keyof typeof shaders)[]){
   const sharedScore=entry==="actor_c_score";
   const code=sharedScore?prepareActorSharedScoreShader(resources.vjp,resources.graphNodes):shaders[entry];
   const module=device.createShaderModule({code});const info=await wait(module.getCompilationInfo());compiling();ensure(!info.messages.some(m=>m.type==="error"),"compute_failed");
   const spec=specs[entry],layout=device.createBindGroupLayout({entries:spec.map(r=>({binding:r.binding,visibility:4,buffer:{type:r.access}}))});
   const pipelineLayout=device.createPipelineLayout({bindGroupLayouts:[layout]});
   const bind=device.createBindGroup({layout,entries:spec.map(r=>({binding:r.binding,resource:{buffer:resources[r.name]}}))});
   const pipeline=await wait(device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:sharedScore?"actor_shared_score":entry}}));compiling();
   ops.set(entry,{pipeline,bind});
   if(sharedScore){
    const rbBind=device.createBindGroup({layout,entries:spec.map(r=>({binding:r.binding,resource:{buffer:resources[r.name==="scorePhaseC"?"scorePhaseRB":r.name]}}))});
    ops.set("actor_rb_shared_score",{pipeline,bind:rbBind});
   }
   counters.pipelineCreates++;
  }
  const pass=(encoder:Encoder,entry:string,n:number)=>{check();const op=ops.get(entry);ensure(op,"closed");const p=encoder.beginComputePass();p.setPipeline(op.pipeline);p.setBindGroup(0,op.bind);p.dispatchWorkgroups(n,1);p.end();counters.dispatches++;};
  return {reservation,counters,close,encodeRBScore(encoder:Encoder,count:number){
   check();ensure(Number.isSafeInteger(count)&&count>=1&&count<=B);pass(encoder,"actor_rb_shared_score",1);check();
  },encode(encoder:Encoder){
   pass(encoder,"actor_c_init",Math.ceil(P/64));
   for(let tile=0;tile<H;tile++){
    pass(encoder,"actor_c_forward",1);pass(encoder,"actor_c_score",1);pass(encoder,"actor_c_vjp",1);pass(encoder,"actor_c_accumulate",Math.ceil(P/64));pass(encoder,"actor_c_stats",1);
   }
   pass(encoder,"actor_c_finish",1);check();
  }};
 }catch(e){close();throw e instanceof RVIError?e:new RVIError("compute_failed");}
 finally{clearTimeout(timer);opt.signal?.removeEventListener("abort",abort);}
}
