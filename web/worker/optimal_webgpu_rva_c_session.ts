/** RVC06 private composed u40/C and R+B+C session. No production dispatch.
 * The accepted RVT session owns the device, source checkpoints and computation;
 * this module consumes its fresh final-teacher lease exactly once.
 */
import {RVIError,type Limits,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {PrivateRVTSession,openPrivateRVT,type BoundaryEvent,type BlockResult,type RVIOptions} from "./optimal_webgpu_rvi_selective_train_session.ts";
import {openPhysicalRVT,type PhysicalAdapterEvidence} from "./optimal_webgpu_rvi_physical_session.ts";
import {type Progress} from "./optimal_webgpu_rvi_selective_train.ts";
import {ACTOR_R_PARAMS as P} from "./optimal_webgpu_actor_r.ts";
import {ResidentActorC,ResidentCHandoff,actorCReservation,cHistoryReserve,combinedCReservation,ACTOR_C_LAYOUT,type ActorCCheckpoint,type CMode,type CEpochs} from "./optimal_webgpu_actor_vi_rbc.ts";
import {r80HandoffProfile} from "./optimal_webgpu_rva_actor_handoff.ts";
import type {PyodideInterfaceLike} from "./pyodide_worker.ts";
import {PyProxyRegistry,type PyProxyLike} from "./pyproxy_guard.ts";
import {isPlainObject} from "../bridge/protocol.ts";

type Obj=Record<string,unknown>;
type Failure=Reason|"numerically_uncertain";
type Fn=((...args:unknown[])=>unknown)&{callKwargs?:(...args:unknown[])=>unknown};
const MODULE="control_lab.core.optimal_webgpu_rva_c_session";
const PACK=ACTOR_C_LAYOUT.packBytes;
const isDigest=(x:unknown):x is string=>typeof x==="string"&&/^[0-9a-f]{64}$/.test(x);
function ensure(ok:unknown,reason:Reason="invalid_readback"):asserts ok{if(!ok)throw new RVIError(reason);}
const plain=(x:unknown):x is Obj=>isPlainObject(x);
const proxy=(x:unknown):x is PyProxyLike=>x!==null&&(typeof x==="object"||typeof x==="function")&&typeof (x as PyProxyLike).destroy==="function";
function detached(x:unknown):unknown{
 if(x===undefined)return null;
 if(x===null||typeof x==="string"||typeof x==="boolean"||typeof x==="number"&&Number.isFinite(x))return x;
 if(ArrayBuffer.isView(x)&&!(x instanceof DataView))return Array.from(x as unknown as ArrayLike<number>,v=>detached(v));
 if(Array.isArray(x))return x.map(detached);
 if(plain(x)){const o:Obj={};for(const [k,v] of Object.entries(x)){ensure(!["__proto__","constructor","prototype"].includes(k));o[k]=detached(v);}return o;}
 throw new RVIError("invalid_readback");
}
function key(x:unknown):string{
 if(x===null||typeof x!=="object")return JSON.stringify(x)??"undefined";
 if(Array.isArray(x))return "["+x.map(key).join(",")+"]";
 const o=x as Obj;return "{"+Object.keys(o).sort().map(k=>JSON.stringify(k)+":"+key(o[k])).join(",")+"}";
}
/** Scoped synchronous Python calls only. Every proxy (including byte conversions
 * and functions) is released before an await or any native operation. */
function sync<T>(py:PyodideInterfaceLike,registry:PyProxyRegistry,work:(get:(name:string,module?:string)=>Fn,convert:(v:unknown)=>unknown,copy:(v:unknown)=>unknown,bytes:(v:Uint8Array)=>unknown,tuple:(v:string[])=>unknown)=>T):T{
 ensure(registry.activeProxies===0&&py.pyimport&&py.toPy,"unsupported_profile");
 const held=new Set<PyProxyLike>();
 const track=(x:unknown)=>{if(proxy(x)){registry.track(x,"private_rva_c_compose");held.add(x);}return x;};
 const get=(name:string,module=MODULE)=>{const m=track(py.pyimport!(module)) as Obj;const f=track(m[name]);ensure(typeof f==="function","unsupported_profile");return f as Fn;};
 const convert=(x:unknown)=>track(py.toPy!(x));
 const copy=(x:unknown)=>{track(x);return proxy(x)?detached(x.toJs?.({dict_converter:Object.fromEntries,create_pyproxies:false})):detached(x);};
 const bytes=(x:Uint8Array)=>track(get("bytes","builtins")(convert(x)));
 const tuple=(x:string[])=>track(get("tuple","builtins")(convert(x)));
 try{return work(get,convert,copy,bytes,tuple);}
 finally{let failed=false;for(const p of Array.from(held).reverse())try{registry.release(p);}catch{failed=true;}ensure(!failed&&registry.activeProxies===0);}
}
function object(x:unknown){ensure(plain(x));return x;}
function byteArray(x:unknown,n:number):Uint8Array{ensure(Array.isArray(x)&&x.length===n&&x.every(v=>Number.isInteger(v)&&v>=0&&v<=255));return Uint8Array.from(x as number[]);}
const limits=(l:Limits)=>({max_buffer_size:l.maxBufferSize,max_storage_binding:l.maxStorageBufferBindingSize,max_workgroups:l.maxComputeWorkgroupsPerDimension,max_invocations:l.maxComputeInvocationsPerWorkgroup,max_workgroup_size_x:l.maxComputeWorkgroupSizeX,max_storage_buffers:l.maxStorageBuffersPerShaderStage});
// Old RVT reserve_train requires at least these fixed minima. Every additional
// actor/handoff allocation and workgroup count is strictly below those minima.
// Therefore this prospective F1 check before opening RVT is conservative for
// the actual device too; re-check actual limits at the lease before new buffers.
const MIN_LIMITS={max_buffer_size:5898240,max_storage_binding:5898240,max_workgroups:67,max_invocations:64,max_workgroup_size_x:64,max_storage_buffers:8};
function capOptions(seed:number,mode:CMode,maxBytes:number,audit:boolean,deviceLimits:ReturnType<typeof limits>,epochs:CEpochs){return {seed,mode,max_bytes:maxBytes,audit,...deviceLimits,...(epochs===80?{epochs}:{})};}
function validateReservation(v:Obj,seed:number,mode:CMode,maxBytes:number,audit:boolean,deviceLimits:ReturnType<typeof limits>,epochs:CEpochs){
 const s=object(v.source_reservation),a=object(v.actor_reservation),plan=actorCReservation(seed,audit,mode),{layout:L,reservation:R}=r80HandoffProfile(seed),A=L.active;
 const historyReserve=cHistoryReserve(epochs,audit),combined=combinedCReservation(seed,audit,mode,epochs);
 ensure(v.seed===seed&&v.mode===mode&&v.rows===A&&v.epochs===epochs&&v.history_reserve===historyReserve&&v.profile_cap===R.maximumBytes&&v.requested_cap===maxBytes&&v.audited===audit&&v.total_bytes===combined&&combined<=maxBytes
  &&s.total_bytes===R.criticBytes&&a.total_bytes===plan.totalBytes&&a.rows===A&&a.epochs===epochs&&a.minibatch_attempts===24*epochs&&a.max_adam_updates===24*epochs&&a.audit_bytes===plan.auditWords*4&&a.audit_disk_cap===12*epochs*plan.auditWords*4
  &&a.device_bytes===plan.deviceBytes&&a.host_bytes===plan.hostBytes&&v.handoff_device_bytes===R.explicitBytes
  &&v.handoff_host_bytes===4*R.explicitBytes+2*1024**2&&v.handoff_total_bytes===R.extraBytes
  &&v.witness_bytes===L.witnessBytes&&v.teacher_bytes===L.teacherBytes&&v.actor_input_bytes===12*P&&v.order_bytes===4*A&&v.pack_bytes===PACK
  &&key(v.handoff_buffers)===key([["handoff_status",L.statusBytes],["handoff_modelWitness",L.modelBytes],["handoff_sealMap",L.witnessBytes]])
  &&key(Object.fromEntries(v.device_limits as [string,number][]))===key(deviceLimits)
  &&key(a.gpu_buffers)===key(plan.buffers.map(b=>[b.name,b.size])),"resource_limit");
}
function reserve(py:PyodideInterfaceLike,registry:PyProxyRegistry,seed:number,mode:CMode,maxBytes:number,audit:boolean,deviceLimits:ReturnType<typeof limits>,epochs:CEpochs){
 const v=sync(py,registry,(get,_convert,copy)=>{const f=get("rva_c_reservation");ensure(f.callKwargs);return object(copy(f.callKwargs(capOptions(seed,mode,maxBytes,audit,deviceLimits,epochs))));});
 validateReservation(v,seed,mode,maxBytes,audit,deviceLimits,epochs);return v;
}
async function hashBytes(x:Uint8Array){return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",x.slice().buffer)),v=>v.toString(16).padStart(2,"0")).join("");}
function sanitized(x:Obj){const o=object(detached(x));if(plain(o.identity)){delete o.identity.owner;delete o.identity.token;}delete o.owner;delete o.token;return o;}
function classify(e:unknown):Failure{
 if(e instanceof RVIError)return e.reason;
 if(e!==null&&typeof e==="object"&&(e as {reason?:unknown}).reason==="numerically_uncertain")return "numerically_uncertain";
 return "invalid_readback";
}
const abortReason=(r:Failure)=>["cancelled","device_lost","timeout","invalid_readback","resource_limit","numerically_uncertain"].includes(r)?r:"invalid_readback";
export type ComposeHandoffEvent={phase:"pre"|"post";witness:Uint8Array;identity:Obj;reservation:Obj;progress:Readonly<Progress>;counters:Obj};
export type ComposeActorEvent={epoch:number;staged:boolean;order:Uint32Array;checkpoint:Obj;actorStatus:Obj;pack:Uint8Array;audit?:Uint32Array;counters:Obj};
export type ComposeActorProgress={epoch:number;clock:number;completed:number;total:CEpochs;value:number;gradientNorm:number};
/** Closed opt-in diagnostic for the private integration test, never a trace of
 * state, parameters, witness, hashes, exceptions, or arbitrary text. */
export type CComposeStage="admission"|"reserve_preflight"|"source_open"|"critic_block"|"critic_final"|"source_lease"|"lease_check"|"reserve_actual"|"handoff_init"|"preseal"|"begin"|"descriptor"|"descriptor_identity"|"descriptor_layout"|"witness_hash"|"handoff_pre_callback"|"input_bytes"|"input_hash"|"transfer"|"actor_init"|"actor_init_check"|"epoch_begin"|"epoch_ticket"|"epoch_order"|"epoch_train"|"epoch_result"|"epoch_audit"|"epoch_commit"|"epoch_commit_check"|"epoch_gradient_hash"|"epoch_status"|"epoch_boundary_callback"|"epoch_progress_callback"|"postseal"|"handoff_post_callback"|"finish"|"finish_check"|"final_progress_callback"|"lease_exit"|"cleanup"|"complete";
type ActorStage="absent"|"ready"|"active"|"awaiting_post_seal"|"complete"|"aborted"|"closed"|"other";
type CallbackCounts={started:number;completed:number};
type DiagnosticReason=Failure|"other"|null;
export type CComposeDiagnostic={stage:CComposeStage;actorEpoch:number;status:"complete"|"failed";reason:DiagnosticReason;actorState:ActorStage;committed:number|null;trainedEpochs:number|null;handoffs:CallbackCounts;actorBoundaries:CallbackCounts;actorProgress:CallbackCounts;cleanupFailed:boolean};
function diagnosticActorState(x:unknown):ActorStage{
 switch(x){case "ready":case "active":case "awaiting_post_seal":case "complete":case "aborted":case "closed":return x;case undefined:return "absent";default:return "other";}
}
function diagnosticEpoch(x:unknown,epochs:CEpochs):number|null{return typeof x==="number"&&Number.isInteger(x)&&x>=0&&x<=epochs?x:null;}
function diagnosticReason(x:unknown):DiagnosticReason{
 switch(x){case null:case "cancelled":case "timeout":case "device_lost":case "closed":case "invalid_readback":case "resource_limit":case "unsupported_profile":case "adapter_unavailable":case "software_refused":case "compute_failed":case "numerically_uncertain":return x;default:return "other";}
}
export type RVACOptions=RVIOptions&{
 diagnostic?:true;
 physicalBenchmark?:true;
 audit:boolean;mode:CMode;epochs?:CEpochs;onAuditBlock?:(epoch:number,block:number,words:Uint32Array)=>Promise<void>;onCriticProgress?:(p:Progress)=>void;onCriticBoundary?:(p:BoundaryEvent)=>void|Promise<void>;
 onHandoff?:(p:ComposeHandoffEvent)=>void|Promise<void>;onActorBoundary?:(p:ComposeActorEvent)=>void|Promise<void>;onActorProgress?:(p:ComposeActorProgress)=>void|Promise<void>;
};
export type RVACResult={status:"complete"|"failed";reason:Failure|null;critic?:BlockResult;actor?:Obj;actorStatus?:Obj;
 counters:{critic?:Obj;actor?:Obj;handoff?:Obj};reservation?:Obj;cleanup:boolean;softwareDiagnostic:boolean;adapterEvidence?:PhysicalAdapterEvidence;diagnostic?:CComposeDiagnostic};
export async function trainPrivateRVAC(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,opt:RVACOptions):Promise<RVACResult>{
 opt={...opt};const epochs=opt.epochs??2;let source:PrivateRVTSession|undefined,handoff:ResidentCHandoff|undefined,actor:ResidentActorC|undefined;
 let adapterEvidence:PhysicalAdapterEvidence|undefined;
 let critic:BlockResult|undefined,actorExport:Obj|undefined,actorStatus:Obj|undefined,reservation:Obj|undefined;
 let token:string|undefined,owner:string|undefined,ticket:Obj|undefined,reason:Failure|null=null,complete=false,cleanup=true;
 const counters:RVACResult["counters"]={};
 let stage:CComposeStage="admission",failureStage:CComposeStage|undefined,actorEpoch=0;
 const handoffs:CallbackCounts={started:0,completed:0},actorBoundaries:CallbackCounts={started:0,completed:0},actorProgress:CallbackCounts={started:0,completed:0};
 const mark=(next:CComposeStage)=>{stage=next;};
 const live=()=>{ensure(!opt.signal?.aborted,"cancelled");ensure(registry.activeProxies===0);};
 const cleanupActor=(why:Failure|null)=>{
  // Outer and lease-finally can both execute (e.g. timeout racing the callback).
  // Ownership tokens are consumed exactly once before running cleanup.
  if(token&&owner){const t=token,o=owner;token=undefined;
   try{
    if(!complete&&why){
     const r=abortReason(why);
     try{
      if(ticket)sync(py,registry,(get,convert)=>get("rva_c_abort")(o,t,convert(ticket),r));
      else sync(py,registry,get=>get("rva_c_fail")(o,t,r));
     }catch{/* typed cancelled/invalid terminal state; status remains exportable */}
    }
    actorStatus=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_c_status")(o,t))));
    actorExport=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_c_export")(o,t))));
    if(complete)ensure(actorStatus.state==="complete"&&actorStatus.committed===epochs&&actorStatus.trained_epochs===epochs&&object(actorExport.checkpoint).digest===actorStatus.checkpoint_digest);
   }catch{cleanup=false;}
   finally{ticket=undefined;try{sync(py,registry,get=>get("rva_c_close")(o,t));}catch{cleanup=false;}}
  }
  // The handoff owns the compact teacher until transfer. After transfer the
  // actor destroys it, so closing both never double-destroys a buffer.
  if(actor){actor.close();counters.actor={...actor.counters,teacherTransferred:actor.teacherTransferred};actor=undefined;}
  if(handoff){handoff.close();counters.handoff={...handoff.counters};handoff=undefined;}
 };
 try{
  live();ensure(opt.physicalBenchmark!==true||(opt.allowSoftwareDiagnostic===undefined&&epochs===80&&!opt.audit),"unsupported_profile");ensure(epochs===2||(epochs===80&&!opt.audit),"unsupported_profile");ensure(plain(raw)&&plain(raw.training)&&[0,9].includes(raw.training.seed as number)&&raw.training.updates===40&&raw.profile==="mobile"&&opt.capacity===256&&typeof opt.audit==="boolean"&&opt.audit===Boolean(opt.onAuditBlock)&&(opt.mode==="C"||opt.mode==="RBC")&&!("experimentalFusedR80" in opt),"unsupported_profile");
  ensure(Number.isFinite(opt.runTimeoutMs??30000)&&(opt.runTimeoutMs??30000)>0&&(opt.runTimeoutMs??30000)<=30000,"timeout");
  const seed=raw.training.seed as number,mode=opt.mode,{layout:L,reservation:R}=r80HandoffProfile(seed),A=L.active;
  const combined=combinedCReservation(seed,opt.audit,mode,epochs);
  ensure(Number.isSafeInteger(opt.maxBytes)&&opt.maxBytes>=combined&&opt.maxBytes<=R.maximumBytes,"resource_limit");
  mark("reserve_preflight");reserve(py,registry,seed,mode,opt.maxBytes,opt.audit,MIN_LIMITS,epochs);live();
  // Both established opening paths validate actual device limits and
  // own the sole device lifetime; physical mode is an explicit private opt-in.
  mark("source_open");
  const opening={capacity:256,maxBytes:opt.maxBytes,signal:opt.signal,initTimeoutMs:opt.initTimeoutMs,runTimeoutMs:opt.runTimeoutMs};
  if(opt.physicalBenchmark===true){
   const physical=await openPhysicalRVT(py,registry,raw,{...opening,physicalBenchmark:true});
   source=physical.session;adapterEvidence=physical.adapterEvidence;
  }else source=await openPrivateRVT(py,registry,raw,{...opening,allowSoftwareDiagnostic:opt.allowSoftwareDiagnostic});
  live();
  for(let b=0;b<20;b++){
   mark("critic_block");critic=await source.trainBlock({onProgress:opt.onCriticProgress,onBoundary:opt.onCriticBoundary});live();
   if(critic.status==="failed"){reason=critic.reason??"invalid_readback";throw new RVIError(reason==="numerically_uncertain"?"invalid_readback":reason);}
   ensure(critic.completed===2*(b+1)&&critic.stopReason==="updates"&&critic.status===(b===19?"complete":"continue"));
  }
  mark("critic_final");ensure(critic&&critic.checkpoint.update===40&&critic.checkpoint.clock===960);
  mark("source_lease");await source.consumeFinalTeacherRB(seed,async(lease,context)=>{
   mark("lease_check");const check=()=>{lease.check();live();};check();owner=context.owner;
   const actualLimits=limits(lease.device.limits);
   mark("reserve_actual");reservation=reserve(py,registry,seed,mode,opt.maxBytes,opt.audit,actualLimits,epochs);check();
   mark("handoff_init");handoff=new ResidentCHandoff(lease,seed,opt.maxBytes,opt.audit,mode,epochs);
   await handoff.init();check();mark("preseal");const pre=await handoff.preseal();check();
   mark("begin");const created=sync(py,registry,(get,convert,copy,bytes)=>{
    const f=get("begin_rva_c");ensure(f.callKwargs);const v=f.callKwargs(context.owner,context.sourceToken,bytes(pre),convert(lease.progress),capOptions(seed,mode,opt.maxBytes,opt.audit,actualLimits,epochs));
    const t=typeof v==="string"?v:copy(v);if(isDigest(t))token=t;return t;
   });
   ensure(isDigest(created)&&created===token);const t=token!;
   mark("descriptor");const desc=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_c_descriptor")(context.owner,t))));
   const identity=object(desc.identity),cp0=object(desc.checkpoint);
   mark("descriptor_identity");ensure(identity.owner===context.owner&&identity.token===t&&identity.version==="optimal-webgpu-rva-c-session/1"&&identity.scope==="private_rvc_q01_u40_c_rbc_compose_structural_unverified"
    &&identity.source_checkpoint_digest===context.checkpointDigest&&identity.source_generation===40&&identity.source_clock===960&&identity.source_updates===40
    &&identity.source_raw_hash===context.sourceIdentity.raw_hash&&identity.source_typed_hash===context.sourceIdentity.typed_hash&&identity.source_split_hash===context.sourceIdentity.split_hash
    &&identity.profile==="q01"&&identity.seed===seed&&identity.epochs===epochs&&identity.mode===mode&&identity.mode_tag===(mode==="C"?3:4)&&identity.precision==="fp32_actor_c_detached_selective_score"&&identity.rows===A&&identity.batch_size===64
    &&key(identity.terms)===key(Array.from(mode))&&key(identity.weights)===key({R:mode==="RBC"?1:0,B:mode==="RBC"?1:0,C:1,D:0,E:0})&&isDigest(identity.critic_hash)&&isDigest(identity.teacher_hash)&&isDigest(desc.identity_hash)
    &&cp0.epoch===0&&cp0.clock===0&&isDigest(cp0.digest)&&cp0.identity_hash===desc.identity_hash);
   mark("descriptor_layout");ensure(desc.pack_bytes===PACK&&desc.pack_words===ACTOR_C_LAYOUT.packWords&&desc.audit_row_words===ACTOR_C_LAYOUT.rowAuditWords&&desc.audit_batch_words===ACTOR_C_LAYOUT.batchAuditWords&&desc.visit_words===21&&desc.visit_audit_words===189&&desc.audit_batches===2&&desc.audit_blocks===12&&identity.horizon===16&&identity.audit_batches===2
    &&key(desc.pack_sections)===key(["params","moments","variances","combined_gradient","r_gradient","b_gradient","c_gradient"].map((k,i)=>[k,i*P,P,"<f4"]))
    &&key(desc.progress_layout)===key(["rows","consumed","clock","start_clock","error","batches","updates","skipped","value","gradient_norm","min_margin","near_kinks","nonzero","last_batch_loss","last_batch_norm","r_value","r_gradient_norm","b_value","b_gradient_norm","last_r_value","last_r_norm","last_b_value","last_b_norm","b_valid","b_invalid","terminal_origin","terminal_endpoint","gap_positive","gap_equal","gap_negative","guard_resolved","guard_unresolved","near_hinge","last_valid","last_invalid","last_positive","last_equal","last_negative","mode","reserved","c_value","c_gradient_norm","last_c_value","last_c_norm","visits","min_visits","max_visits","last_visits","c_invalid","c_terminal_endpoint","c_guard_resolved","c_guard_unresolved","stop_origin_target","stop_invalid","stop_terminal","stop_horizon"].map((k,i)=>[k,7*P+i,[8,9,10,13,14,15,16,17,18,19,20,21,22,40,41,42,43].includes(i)?"<f4":"<u4"]))
    &&key(desc.input_layout)===key(["params","moments","variances"].map(k=>[k,[P],"<f4"]))&&key(desc.reservation)===key(reservation));
   mark("witness_hash");ensure(await lease.wait(hashBytes(pre))===identity.witness_sha256&&await lease.wait(hashBytes(pre.subarray(0,L.teacherBytes)))===identity.teacher_hash
    &&await lease.wait(hashBytes(pre.subarray(L.modelOffset,L.statusOffset)))===identity.critic_hash);check();
   if(opt.onHandoff){mark("handoff_pre_callback");handoffs.started++;await lease.wait(Promise.resolve(opt.onHandoff({phase:"pre",witness:pre.slice(),identity:sanitized(identity),reservation:object(detached(reservation)),progress:lease.progress,counters:{...handoff.counters}})));handoffs.completed++;}
   check();
   mark("input_bytes");const inputs=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_c_input_bytes")(context.owner,t))));
   ensure(key(Object.keys(inputs).sort())===key(["moments","params","variances"]));
   const initial:Record<string,Float32Array>={};const hashes=object(identity.input_hashes);
   mark("input_hash");for(const k of ["params","moments","variances"]){const a=byteArray(inputs[k],4*P);ensure(await lease.wait(hashBytes(a))===hashes[k]);initial[k]=new Float32Array(a.buffer);}
   check();ensure(initial.moments.every(x=>x===0)&&initial.variances.every(x=>x===0));
   mark("transfer");const transfer=handoff.transfer(identity.critic_hash as string,identity.teacher_hash as string);
   actor=ResidentActorC.fromResidentTeacher(seed,mode,lease.device,{rows:A,params:initial.params,moments:initial.moments,variances:initial.variances,clock:0,criticHash:identity.critic_hash as string,teacherHash:identity.teacher_hash as string},{maxBytes:opt.maxBytes,audit:opt.audit,signal:opt.signal,timeoutMs:opt.runTimeoutMs??30000,initTimeoutMs:opt.initTimeoutMs??30000,softwareDiagnostic:opt.allowSoftwareDiagnostic===true&&source?.softwareDiagnostic===true,onAuditBlock:opt.onAuditBlock,epochs},transfer);
   mark("actor_init");await lease.wait(actor.init());check();mark("actor_init_check");ensure(actor.teacherTransferred&&actor.counters.teacherUploads===0);
   let prior=cp0.digest,clock=0,staged:Obj|undefined,last:ActorCCheckpoint|undefined;
   for(let epoch=1;epoch<=epochs;epoch++){
    actorEpoch=epoch;mark("epoch_begin");ticket=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_c_begin_epoch")(context.owner,t))));
    mark("epoch_ticket");ensure(ticket.owner===context.owner&&ticket.token===t&&ticket.epoch===epoch&&ticket.generation===epoch&&ticket.identity_hash===desc.identity_hash&&ticket.prior===prior&&isDigest(ticket.order_sha256)&&Array.isArray(identity.order_sha256)&&identity.order_sha256.length===epochs&&ticket.order_sha256===identity.order_sha256[epoch-1]);
    mark("epoch_order");const orderBytes=sync(py,registry,(get,convert,copy)=>byteArray(copy(get("rva_c_order_bytes")(context.owner,t,convert(ticket))),4*A));
    ensure(await lease.wait(hashBytes(orderBytes))===ticket.order_sha256);check();
    const order=new Uint32Array(orderBytes.buffer);mark("epoch_train");last=await lease.wait(actor.trainEpoch(order));check();
    mark("epoch_result");ensure(last.epoch===epoch&&last.clock===clock+last.updates&&last.batches===24&&last.updates+last.skipped===24&&last.bytes.length===PACK&&last.criticHash===identity.critic_hash&&last.teacherHash===identity.teacher_hash);
    mark("epoch_audit");const auditSha=last.auditHashes??null;ensure(opt.audit?auditSha?.length===12&&auditSha.every(isDigest):auditSha===null);const packSha=await lease.wait(hashBytes(last.bytes));check();
    mark("epoch_commit");const committed=sync(py,registry,(get,convert,copy,bytes,tuple)=>{
     const f=get("rva_c_commit");ensure(f.callKwargs);return object(copy(f.callKwargs(context.owner,t,convert(ticket),bytes(last!.bytes),ticket!.order_sha256,{completed:true,audit_sha256:auditSha?tuple(auditSha):null})));
    });
    mark("epoch_commit_check");const history=committed.history;ensure(committed.epoch===epoch&&committed.clock===last.clock&&isDigest(committed.digest)&&committed.identity_hash===desc.identity_hash&&Array.isArray(history)&&history.length===epoch);
    const entry=object(history[epoch-1]);ensure(entry.pack_sha256===packSha&&key(entry.audit_sha256)===key(auditSha)&&entry.order_sha256===ticket.order_sha256&&entry.prior===prior);
    mark("epoch_gradient_hash");for(const [field,i] of [["gradient_sha256",3],["r_gradient_sha256",4],["b_gradient_sha256",5],["c_gradient_sha256",6]] as const)ensure(entry[field]===await lease.wait(hashBytes(last.bytes.subarray(4*P*i,4*P*(i+1)))));check();
    ticket=undefined;
    mark("epoch_status");const state=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_c_status")(context.owner,t))));
    ensure(state.trained_epochs===epoch&&state.committed===(epoch===epochs?epochs-1:epoch)&&state.state===(epoch===epochs?"awaiting_post_seal":"ready")&&state.checkpoint_digest===(epoch===epochs?prior:committed.digest));
    prior=committed.digest;clock=last.clock;
    if(epoch===epochs)staged=committed;
    if(opt.onActorBoundary){mark("epoch_boundary_callback");actorBoundaries.started++;await lease.wait(Promise.resolve(opt.onActorBoundary({epoch,staged:epoch===epochs,order:order.slice(),checkpoint:sanitized(committed),actorStatus:sanitized(state),pack:last.bytes.slice(),counters:{...actor.counters,teacherTransferred:true}})));actorBoundaries.completed++;}
    check();if(epoch<epochs&&opt.onActorProgress){mark("epoch_progress_callback");actorProgress.started++;await lease.wait(Promise.resolve(opt.onActorProgress({epoch,clock,completed:epoch,total:epochs,value:last.value,gradientNorm:last.gradientNorm})));actorProgress.completed++;}check();if(epoch<epochs)last=undefined;
   }
   mark("postseal");ensure(staged&&last&&last.epoch===epochs);check();const post=await handoff.postseal();check();
   if(opt.onHandoff){mark("handoff_post_callback");handoffs.started++;await lease.wait(Promise.resolve(opt.onHandoff({phase:"post",witness:post.slice(),identity:sanitized(identity),reservation:object(detached(reservation)),progress:lease.progress,counters:{...handoff.counters}})));handoffs.completed++;}
   check();mark("finish");const final=sync(py,registry,(get,_convert,copy,bytes)=>object(copy(get("rva_c_finish")(context.owner,t,bytes(post)))));
   mark("finish_check");ensure(key(final)===key(staged));complete=true;mark("cleanup");cleanupActor(null);
   // Final progress is emitted only after the staged final epoch and post-seal
   // have both committed. It cannot feed the optimizer.
   if(opt.onActorProgress){mark("final_progress_callback");actorProgress.started++;await lease.wait(Promise.resolve(opt.onActorProgress({epoch:epochs,clock:last.clock,completed:epochs,total:epochs,value:last.value,gradientNorm:last.gradientNorm})));actorProgress.completed++;}
   check();mark("lease_exit");
  });
 }catch(e){failureStage=stage;if(!complete)reason=reason??classify(e);}
 finally{
  cleanupActor(complete?null:reason??"invalid_readback");
  if(source){try{source.close(reason??"cancelled");}catch{cleanup=false;}counters.critic=source.counters;}
  cleanup=cleanup&&registry.activeProxies===0;
 }
 const status=complete?"complete":"failed",resultReason=complete?null:reason??"invalid_readback";
 const diagnostic:CComposeDiagnostic={stage:failureStage??(!cleanup?"cleanup":"complete"),actorEpoch,status,reason:diagnosticReason(resultReason),actorState:diagnosticActorState(actorStatus?.state),committed:diagnosticEpoch(actorStatus?.committed,epochs),trainedEpochs:diagnosticEpoch(actorStatus?.trained_epochs,epochs),handoffs,actorBoundaries,actorProgress,cleanupFailed:!cleanup};
 return {status,reason:resultReason,...(critic?{critic}:{}),...(actorExport?{actor:sanitized(actorExport)}:{}),...(actorStatus?{actorStatus:sanitized(actorStatus)}:{}),counters,...(reservation?{reservation}:{}),cleanup,softwareDiagnostic:source?.softwareDiagnostic===true,...(adapterEvidence?{adapterEvidence}:{}),...(opt.diagnostic===true?{diagnostic}:{})};
}
