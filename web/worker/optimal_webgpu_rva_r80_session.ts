/** RVA07C private composed u40/R80 session. No production dispatch.
 * The accepted RVT session owns the device, source checkpoints and computation;
 * this module consumes its fresh final-teacher lease exactly once.
 */
import {RVIError,type Limits,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {PrivateRVTSession,openPrivateRVT,type BoundaryEvent,type BlockResult,type RVIOptions} from "./optimal_webgpu_rvi_selective_train_session.ts";
import {r80Roster,type Progress} from "./optimal_webgpu_rvi_selective_train.ts";
import {ResidentActorR,actorR80Reservation,ACTOR_R_PARAMS as P,type ActorRCheckpoint} from "./optimal_webgpu_actor_r.ts";
import {createR80Handoff,r80HandoffProfile} from "./optimal_webgpu_rva_r80_handoff.ts";
import type {ResidentTeacherHandoff} from "./optimal_webgpu_rva_actor_handoff.ts";
import type {PyodideInterfaceLike} from "./pyodide_worker.ts";
import {PyProxyRegistry,type PyProxyLike} from "./pyproxy_guard.ts";
import {isPlainObject} from "../bridge/protocol.ts";

type Obj=Record<string,unknown>;
type Failure=Reason|"numerically_uncertain";
type Fn=((...args:unknown[])=>unknown)&{callKwargs?:(...args:unknown[])=>unknown};
const MODULE="control_lab.core.optimal_webgpu_rva_r80_session";
const PACK=5472,ACTOR_CAP=16*1024**2;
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
function sync<T>(py:PyodideInterfaceLike,registry:PyProxyRegistry,work:(get:(name:string,module?:string)=>Fn,convert:(v:unknown)=>unknown,copy:(v:unknown)=>unknown,bytes:(v:Uint8Array)=>unknown)=>T):T{
 ensure(registry.activeProxies===0&&py.pyimport&&py.toPy,"unsupported_profile");
 const held=new Set<PyProxyLike>();
 const track=(x:unknown)=>{if(proxy(x)){registry.track(x,"private_rva_compose");held.add(x);}return x;};
 const get=(name:string,module=MODULE)=>{const m=track(py.pyimport!(module)) as Obj;const f=track(m[name]);ensure(typeof f==="function","unsupported_profile");return f as Fn;};
 const convert=(x:unknown)=>track(py.toPy!(x));
 const copy=(x:unknown)=>{track(x);return proxy(x)?detached(x.toJs?.({dict_converter:Object.fromEntries,create_pyproxies:false})):detached(x);};
 const bytes=(x:Uint8Array)=>track(get("bytes","builtins")(convert(x)));
 try{return work(get,convert,copy,bytes);}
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
function capOptions(seed:number,maxBytes:number,audit:boolean,deviceLimits:ReturnType<typeof limits>){return {seed,max_bytes:maxBytes,audit,...deviceLimits};}
function validateReservation(v:Obj,seed:number,maxBytes:number,audit:boolean,deviceLimits:ReturnType<typeof limits>){
 const s=object(v.source_reservation),a=object(v.actor_reservation),plan=actorR80Reservation(seed,audit),{layout:L,reservation:R}=r80HandoffProfile(seed),A=L.active;
 ensure(v.seed===seed&&v.rows===A&&v.epochs===80&&v.history_reserve===2*1024**2&&v.profile_cap===R.maximumBytes&&v.requested_cap===maxBytes&&v.audited===audit&&v.total_bytes===(audit?R.auditBytes:R.leanBytes)&&Number(v.total_bytes)<=maxBytes
  &&s.total_bytes===R.criticBytes&&a.total_bytes===plan.totalBytes&&a.total_bytes===(audit?R.actorAuditBytes:R.actorLeanBytes)
  &&a.rows===A&&a.epochs===80&&a.minibatch_attempts===1920&&a.max_adam_updates===1920&&a.audit_bytes===plan.auditWords*4&&a.audit_disk_cap===2*plan.auditWords*4
  &&a.device_bytes===plan.deviceBytes&&a.host_bytes===plan.hostBytes&&v.handoff_device_bytes===R.explicitBytes
  &&v.handoff_host_bytes===4*R.explicitBytes+2*1024**2&&v.handoff_total_bytes===R.extraBytes
  &&v.witness_bytes===L.witnessBytes&&v.teacher_bytes===L.teacherBytes&&v.actor_input_bytes===12*P&&v.order_bytes===4*A&&v.pack_bytes===PACK
  &&key(v.handoff_buffers)===key([["handoff_status",L.statusBytes],["handoff_modelWitness",L.modelBytes],["handoff_sealMap",L.witnessBytes]])
  &&key(Object.fromEntries(v.device_limits as [string,number][]))===key(deviceLimits)
  &&key(a.gpu_buffers)===key(plan.buffers.map(b=>[b.name,b.size])),"resource_limit");
}
function reserve(py:PyodideInterfaceLike,registry:PyProxyRegistry,seed:number,maxBytes:number,audit:boolean,deviceLimits:ReturnType<typeof limits>){
 const v=sync(py,registry,(get,_convert,copy)=>{const f=get("rva_r80_reservation");ensure(f.callKwargs);return object(copy(f.callKwargs(capOptions(seed,maxBytes,audit,deviceLimits))));});
 validateReservation(v,seed,maxBytes,audit,deviceLimits);return v;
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
export type ComposeActorProgress={epoch:number;clock:number;completed:number;total:80;value:number;gradientNorm:number};
export type RVAR80Options=RVIOptions&{
 audit:boolean;experimentalFusedR80?:boolean;onCriticProgress?:(p:Progress)=>void;onCriticBoundary?:(p:BoundaryEvent)=>void|Promise<void>;
 onHandoff?:(p:ComposeHandoffEvent)=>void|Promise<void>;onActorBoundary?:(p:ComposeActorEvent)=>void|Promise<void>;onActorProgress?:(p:ComposeActorProgress)=>void|Promise<void>;
};
export type RVAR80Result={status:"complete"|"failed";reason:Failure|null;critic?:BlockResult;actor?:Obj;actorStatus?:Obj;
 counters:{critic?:Obj;actor?:Obj;handoff?:Obj};reservation?:Obj;cleanup:boolean;softwareDiagnostic:boolean};
export async function trainPrivateRVAR80(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,opt:RVAR80Options):Promise<RVAR80Result>{
 opt={...opt};let source:PrivateRVTSession|undefined,handoff:ResidentTeacherHandoff|undefined,actor:ResidentActorR|undefined;
 let critic:BlockResult|undefined,actorExport:Obj|undefined,actorStatus:Obj|undefined,reservation:Obj|undefined;
 let token:string|undefined,owner:string|undefined,ticket:Obj|undefined,reason:Failure|null=null,complete=false,cleanup=true;
 const counters:RVAR80Result["counters"]={};
 const live=()=>{ensure(!opt.signal?.aborted,"cancelled");ensure(registry.activeProxies===0);};
 const cleanupActor=(why:Failure|null)=>{
  // Outer and lease-finally can both execute (e.g. timeout racing the callback).
  // Ownership tokens are consumed exactly once before running cleanup.
  if(token&&owner){const t=token,o=owner;token=undefined;
   try{
    if(!complete&&why){
     const r=abortReason(why);
     try{
      if(ticket)sync(py,registry,(get,convert)=>get("rva_r80_abort")(o,t,convert(ticket),r));
      else sync(py,registry,get=>get("rva_r80_fail")(o,t,r));
     }catch{/* typed cancelled/invalid terminal state; status remains exportable */}
    }
    actorStatus=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_r80_status")(o,t))));
    actorExport=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_r80_export")(o,t))));
    if(complete)ensure(actorStatus.state==="complete"&&actorStatus.committed===80&&actorStatus.trained_epochs===80&&object(actorExport.checkpoint).digest===actorStatus.checkpoint_digest);
   }catch{cleanup=false;}
   finally{ticket=undefined;try{sync(py,registry,get=>get("rva_r80_close")(o,t));}catch{cleanup=false;}}
  }
  // The handoff owns the compact teacher until transfer. After transfer the
  // actor destroys it, so closing both never double-destroys a buffer.
  if(actor){actor.close();counters.actor={...actor.counters,teacherTransferred:actor.teacherTransferred,...(actor.experimentalFusedR80?{experimentalFusedR80:true}:{})};actor=undefined;}
  if(handoff){handoff.close();counters.handoff={...handoff.counters};handoff=undefined;}
 };
 try{
  live();ensure(plain(raw)&&plain(raw.training)&&[0,9,17,7,23,41].includes(raw.training.seed as number)&&raw.training.updates===40&&raw.profile==="mobile"&&opt.capacity===256&&typeof opt.audit==="boolean"&&(opt.experimentalFusedR80===undefined||typeof opt.experimentalFusedR80==="boolean"),"unsupported_profile");
  ensure(Number.isFinite(opt.runTimeoutMs??30000)&&(opt.runTimeoutMs??30000)>0&&(opt.runTimeoutMs??30000)<=30000,"timeout");
  const seed=raw.training.seed as number,{layout:L,reservation:R}=r80HandoffProfile(seed),A=L.active,AUDIT=actorR80Reservation(seed,true).auditWords*4;
  ensure(Number.isSafeInteger(opt.maxBytes)&&opt.maxBytes>=(opt.audit?R.auditBytes:R.leanBytes)&&opt.maxBytes<=R.maximumBytes,"resource_limit");
  reserve(py,registry,seed,opt.maxBytes,opt.audit,MIN_LIMITS);live();
  // No new adapter request or changed opening path. Source validates its
  // original actual device limits and owns the sole device lifetime.
  source=await openPrivateRVT(py,registry,raw,{capacity:256,maxBytes:opt.maxBytes,signal:opt.signal,allowSoftwareDiagnostic:opt.allowSoftwareDiagnostic,initTimeoutMs:opt.initTimeoutMs,runTimeoutMs:opt.runTimeoutMs});
  live();
  for(let b=0;b<20;b++){
   critic=await source.trainBlock({onProgress:opt.onCriticProgress,onBoundary:opt.onCriticBoundary});live();
   if(critic.status==="failed"){reason=critic.reason??"invalid_readback";throw new RVIError(reason==="numerically_uncertain"?"invalid_readback":reason);}
   ensure(critic.completed===2*(b+1)&&critic.stopReason==="updates"&&critic.status===(b===19?"complete":"continue"));
  }
  ensure(critic&&critic.checkpoint.update===40&&critic.checkpoint.clock===960);
  await source.consumeFinalTeacherR80(seed,async(lease,context)=>{
   const check=()=>{lease.check();live();};check();owner=context.owner;
   const actualLimits=limits(lease.device.limits);
   reservation=reserve(py,registry,seed,opt.maxBytes,opt.audit,actualLimits);check();
   handoff=createR80Handoff(lease,seed,opt.maxBytes,opt.audit);
   await handoff.init();check();const pre=await handoff.preseal();check();
   const created=sync(py,registry,(get,convert,copy,bytes)=>{
    const f=get("begin_rva_r80");ensure(f.callKwargs);const v=f.callKwargs(context.owner,context.sourceToken,bytes(pre),convert(lease.progress),capOptions(seed,opt.maxBytes,opt.audit,actualLimits));
    const t=typeof v==="string"?v:copy(v);if(isDigest(t))token=t;return t;
   });
   ensure(isDigest(created)&&created===token);const t=token!;
   const desc=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_r80_descriptor")(context.owner,t))));
   const identity=object(desc.identity),cp0=object(desc.checkpoint);
   ensure(identity.owner===context.owner&&identity.token===t&&identity.version==="optimal-webgpu-rva-r80-compose-session/1"&&identity.scope==="private_rva_q01_u40_r80_compose_structural_unverified"
    &&identity.source_checkpoint_digest===context.checkpointDigest&&identity.source_generation===40&&identity.source_clock===960&&identity.source_updates===40
    &&identity.source_raw_hash===context.sourceIdentity.raw_hash&&identity.source_typed_hash===context.sourceIdentity.typed_hash&&identity.source_split_hash===context.sourceIdentity.split_hash
    &&identity.profile==="q01"&&identity.seed===seed&&identity.epochs===80&&identity.rows===A&&identity.batch_size===64
    &&key(identity.terms)===key(["R"])&&key(identity.weights)===key({R:1})&&isDigest(identity.critic_hash)&&isDigest(identity.teacher_hash)&&isDigest(desc.identity_hash)
    &&cp0.epoch===0&&cp0.clock===0&&isDigest(cp0.digest)&&cp0.identity_hash===desc.identity_hash
    &&desc.pack_bytes===PACK&&key(desc.input_layout)===key(["params","moments","variances"].map(k=>[k,[P],"<f4"]))&&key(desc.reservation)===key(reservation));
   ensure(await lease.wait(hashBytes(pre))===identity.witness_sha256&&await lease.wait(hashBytes(pre.subarray(0,L.teacherBytes)))===identity.teacher_hash
    &&await lease.wait(hashBytes(pre.subarray(L.modelOffset,L.statusOffset)))===identity.critic_hash);check();
   if(opt.onHandoff)await lease.wait(Promise.resolve(opt.onHandoff({phase:"pre",witness:pre.slice(),identity:sanitized(identity),reservation:object(detached(reservation)),progress:lease.progress,counters:{...handoff.counters}})));
   check();
   const inputs=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_r80_input_bytes")(context.owner,t))));
   ensure(key(Object.keys(inputs).sort())===key(["moments","params","variances"]));
   const initial:Record<string,Float32Array>={};const hashes=object(identity.input_hashes);
   for(const k of ["params","moments","variances"]){const a=byteArray(inputs[k],4*P);ensure(await lease.wait(hashBytes(a))===hashes[k]);initial[k]=new Float32Array(a.buffer);}
   check();ensure(initial.moments.every(x=>x===0)&&initial.variances.every(x=>x===0));
   const transfer=handoff.transfer(identity.critic_hash as string,identity.teacher_hash as string);
   actor=(opt.experimentalFusedR80===true?ResidentActorR.fromResidentTeacherR80Fused:ResidentActorR.fromResidentTeacherR80)(seed,lease.device,{rows:A,params:initial.params,moments:initial.moments,variances:initial.variances,clock:0,criticHash:identity.critic_hash as string,teacherHash:identity.teacher_hash as string},{maxBytes:ACTOR_CAP,audit:opt.audit,signal:opt.signal,timeoutMs:opt.runTimeoutMs??30000},transfer);
   await lease.wait(actor.init());check();ensure(actor.teacherTransferred&&actor.counters.teacherUploads===0);
   let prior=cp0.digest,clock=0,staged:Obj|undefined,last:ActorRCheckpoint|undefined;
   for(let epoch=1;epoch<=80;epoch++){
    ticket=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_r80_begin_epoch")(context.owner,t))));
    ensure(ticket.owner===context.owner&&ticket.token===t&&ticket.epoch===epoch&&ticket.generation===epoch&&ticket.identity_hash===desc.identity_hash&&ticket.prior===prior&&isDigest(ticket.order_sha256)&&Array.isArray(identity.order_sha256)&&identity.order_sha256.length===80&&ticket.order_sha256===identity.order_sha256[epoch-1]);
    const orderBytes=sync(py,registry,(get,convert,copy)=>byteArray(copy(get("rva_r80_order_bytes")(context.owner,t,convert(ticket))),4*A));
    ensure(await lease.wait(hashBytes(orderBytes))===ticket.order_sha256);check();
    const order=new Uint32Array(orderBytes.buffer);last=await lease.wait(actor.trainEpoch(order));check();
    ensure(last.epoch===epoch&&last.clock===clock+last.updates&&last.batches===24&&last.updates+last.skipped===24&&last.bytes.length===PACK&&last.criticHash===identity.critic_hash&&last.teacherHash===identity.teacher_hash);
    const auditBytes=last.audit?new Uint8Array(last.audit.buffer,last.audit.byteOffset,last.audit.byteLength):undefined;
    ensure(opt.audit?auditBytes?.length===AUDIT:auditBytes===undefined);
    const auditSha=auditBytes?await lease.wait(hashBytes(auditBytes)):null,packSha=await lease.wait(hashBytes(last.bytes));check();
    const committed=sync(py,registry,(get,convert,copy,bytes)=>{
     const f=get("rva_r80_commit");ensure(f.callKwargs);return object(copy(f.callKwargs(context.owner,t,convert(ticket),bytes(last!.bytes),ticket!.order_sha256,{completed:true,audit_sha256:auditSha})));
    });
    const history=committed.history;ensure(committed.epoch===epoch&&committed.clock===last.clock&&isDigest(committed.digest)&&committed.identity_hash===desc.identity_hash&&Array.isArray(history)&&history.length===epoch);
    const entry=object(history[epoch-1]);ensure(entry.pack_sha256===packSha&&entry.audit_sha256===auditSha&&entry.order_sha256===ticket.order_sha256&&entry.prior===prior);
    ticket=undefined;
    const state=sync(py,registry,(get,_convert,copy)=>object(copy(get("rva_r80_status")(context.owner,t))));
    ensure(state.trained_epochs===epoch&&state.committed===(epoch===80?79:epoch)&&state.state===(epoch===80?"awaiting_post_seal":"ready")&&state.checkpoint_digest===(epoch===80?prior:committed.digest));
    prior=committed.digest;clock=last.clock;
    if(epoch===80)staged=committed;
    if(opt.onActorBoundary)await lease.wait(Promise.resolve(opt.onActorBoundary({epoch,staged:epoch===80,order:order.slice(),checkpoint:sanitized(committed),actorStatus:sanitized(state),pack:last.bytes.slice(),...(last.audit?{audit:last.audit.slice()}:{}),counters:{...actor.counters,teacherTransferred:true,...(actor.experimentalFusedR80?{experimentalFusedR80:true}:{})}})));
    check();if(epoch<80&&opt.onActorProgress)await lease.wait(Promise.resolve(opt.onActorProgress({epoch,clock,completed:epoch,total:80,value:last.value,gradientNorm:last.gradientNorm})));check();if(epoch<80)last=undefined;
   }
   ensure(staged&&last&&last.epoch===80);check();const post=await handoff.postseal();check();
   if(opt.onHandoff)await lease.wait(Promise.resolve(opt.onHandoff({phase:"post",witness:post.slice(),identity:sanitized(identity),reservation:object(detached(reservation)),progress:lease.progress,counters:{...handoff.counters}})));
   check();const final=sync(py,registry,(get,_convert,copy,bytes)=>object(copy(get("rva_r80_finish")(context.owner,t,bytes(post)))));
   ensure(key(final)===key(staged));complete=true;cleanupActor(null);
   // Final progress is emitted only after the staged final epoch and post-seal
   // have both committed. It cannot feed the optimizer.
   if(opt.onActorProgress)await lease.wait(Promise.resolve(opt.onActorProgress({epoch:80,clock:last.clock,completed:80,total:80,value:last.value,gradientNorm:last.gradientNorm})));
   check();
  });
 }catch(e){if(!complete)reason=reason??classify(e);}
 finally{
  cleanupActor(complete?null:reason??"invalid_readback");
  if(source){try{source.close(reason??"cancelled");}catch{cleanup=false;}counters.critic=source.counters;}
  cleanup=cleanup&&registry.activeProxies===0;
 }
 return {status:complete?"complete":"failed",reason:complete?null:reason??"invalid_readback",...(critic?{critic}:{}),...(actorExport?{actor:sanitized(actorExport)}:{}),...(actorStatus?{actorStatus:sanitized(actorStatus)}:{}),counters,...(reservation?{reservation}:{}),cleanup,softwareDiagnostic:source?.softwareDiagnostic===true};
}
