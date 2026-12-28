import {privateSetupTimer,type PrivateSetupProfile,type PrivateSetupMode} from "./optimal_webgpu_compile_wave.ts";
/** RVT03 private software-diagnostic resident training session. No public RPC. */
import {RVIError,type Device,type Model,type Limits,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {prepareSelective,RVSPUncertain,CAPACITY} from "./optimal_webgpu_rvi_selective.ts";
import {createSelectiveTrainer,PACK_BYTES,PACK_WORDS,type LimitsPlan,type Progress,type PackedCheckpoint,type BoundaryTeacher} from "./optimal_webgpu_rvi_selective_train.ts";
import {RVI_N as N,RVI_V as V,RVI_S as S,RVI_P as P,RVI_B as B,RVI_BLOCK as BLOCK} from "./optimal_webgpu_rvi_train.ts";
import type {PyodideInterfaceLike} from "./pyodide_worker.ts";
import {PyProxyRegistry,type PyProxyLike} from "./pyproxy_guard.ts";
import {generateUuid,isPlainObject} from "../bridge/protocol.ts";
type Fn=((...args:unknown[])=>unknown)&{callKwargs?:(...args:unknown[])=>unknown};
type Adapter={limits:Limits;info?:{isFallbackAdapter?:boolean;architecture?:string;device?:string;description?:string;vendor?:string};isFallbackAdapter?:boolean;requestDevice():Promise<Device>};
type GPU={requestAdapter():Promise<Adapter|null>};
type Obj=Record<string,unknown>;
export interface RVIOptions{experimentalSetup?:PrivateSetupMode;capacity:number;maxBytes:number;signal?:AbortSignal;allowSoftwareDiagnostic?:boolean;initTimeoutMs?:number;runTimeoutMs?:number}
const version="optimal-webgpu-rvi-selective-train-session/1";
const digest=(x:unknown)=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const plain=(x:unknown):x is Obj=>isPlainObject(x);
const proxy=(v:unknown):v is PyProxyLike=>v!==null&&(typeof v==="object"||typeof v==="function")&&typeof (v as PyProxyLike).destroy==="function";
function owned(v:unknown,pythonNone=false):unknown{
 // Pyodide maps Python None to undefined; retain the explicit passive null field.
 if(v===undefined&&pythonNone)return null;
 if(v===null||typeof v==="string"||typeof v==="boolean"||(typeof v==="number"&&Number.isFinite(v)))return v;
 if(ArrayBuffer.isView(v)&&!(v instanceof DataView))return Array.from(v as unknown as ArrayLike<number>,n=>owned(n,pythonNone));
 if(Array.isArray(v))return v.map(a=>owned(a,pythonNone));
 if(plain(v)){const result:Obj={};for(const [k,a] of Object.entries(v)){if(["__proto__","constructor","prototype"].includes(k))throw new RVIError("unsupported_profile");result[k]=owned(a,pythonNone);}return result;}
 throw new RVIError("unsupported_profile");
}

function key(v:unknown):string{if(v===null||typeof v!=="object")return JSON.stringify(v)??'undefined';if(Array.isArray(v))return "["+v.map(key).join(",")+"]";const obj=v as Obj;return "{"+Object.keys(obj).sort().map(k=>JSON.stringify(k)+":"+key(obj[k])).join(",")+"}";}
function sync<T>(py:PyodideInterfaceLike,registry:PyProxyRegistry,work:(get:(name:string,module?:string)=>Fn,convert:(v:unknown)=>unknown,copy:(v:unknown)=>unknown,acquire:(v:unknown)=>unknown)=>T):T{
 if(registry.activeProxies!==0)throw new RVIError("unsupported_profile");
 const held=new Set<PyProxyLike>();
 const acquire=(v:unknown)=>{if(proxy(v)){registry.track(v,"private_rvt");held.add(v);}return v;};
 const get=(name:string,module="control_lab.core.optimal_webgpu_rvi_selective_train_session")=>{if(!py.pyimport)throw new RVIError("unsupported_profile");const mod=acquire(py.pyimport(module)) as Obj;const f=acquire(mod[name]);if(typeof f!=="function")throw new RVIError("unsupported_profile");return f as Fn;};
 const convert=(v:unknown)=>{if(!py.toPy)throw new RVIError("unsupported_profile");return acquire(py.toPy(v));};
 const copy=(v:unknown)=>{acquire(v);return proxy(v)?owned(v.toJs?.({dict_converter:Object.fromEntries,create_pyproxies:false}),true):owned(v);};
 try{return work(get,convert,copy,acquire);}finally{for(const p of Array.from(held).reverse())registry.release(p);}
}
const limits=(l:Limits)=>({max_buffer_size:l.maxBufferSize,max_storage_binding:l.maxStorageBufferBindingSize,max_workgroups:l.maxComputeWorkgroupsPerDimension,max_invocations:l.maxComputeInvocationsPerWorkgroup,max_workgroup_size_x:l.maxComputeWorkgroupSizeX,max_storage_buffers:l.maxStorageBuffersPerShaderStage});
function check(signal?:AbortSignal){if(signal?.aborted)throw new RVIError("cancelled");}
async function pending<T>(p:Promise<T>,signal:AbortSignal|undefined,deadline:number,dispose?:(v:T)=>void):Promise<T>{
 let timer:ReturnType<typeof setTimeout>|undefined,expired=false;
 let stop!:(reason:Reason)=>void;
 const interrupted=new Promise<never>((_,reject)=>{stop=reason=>{expired=true;reject(new RVIError(reason));};});
 const cancel=()=>stop("cancelled");signal?.addEventListener("abort",cancel,{once:true});
 timer=setTimeout(()=>stop("timeout"),Math.max(0,deadline-performance.now()));
 // Delayed device requests are explicitly disposed if the request is abandoned.
 const guarded=p.then(v=>{if(expired){try{dispose?.(v);}catch{/* best effort */}}return v;});
 try{if(signal?.aborted)cancel();return await Promise.race([guarded,interrupted]);}finally{clearTimeout(timer);signal?.removeEventListener("abort",cancel);}
}


type FailReason=Reason|"numerically_uncertain";
type Ticket={identity:Obj;generation:number;update:number;prior:string};
type Desc={identity:Obj;raw:Obj;model:Model;nominal:number[];split:{train:number[][];validation:number[][]};checkpoint:Obj;reservation:LimitsPlan&{policy:string;base_reservation:{total_bytes:number;gpu_buffers:[string,number][];device_limits:[string,number][]};extra_explicit_bytes:number;ds_local_modeled:number;extra_device_bytes:number;extra_host_bytes:number;staging_bytes:number;progress_bytes:number;pack_bytes:number;boundary_bytes:number;audit_boundary_cap:number;audit_disk_cap:number};admission:Obj;metadata_words:number;terminal_words:number;physics_binding:number;metadata_binding:number;metadata_layout:unknown;status_codes:unknown;lane_words:number;lane_layout:unknown};
const ensure=(ok:unknown,reason:Reason="unsupported_profile"):void=>{if(!ok)throw new RVIError(reason);};
const scope="private_selective_training_structural_unverified";
const hashFields=["raw_hash","typed_hash","split_hash","snapshot_hash","legacy_model_hash","physical_hash","represented_hash","hi_lo_hash","physics_layout_hash","residual_hash","abi_hash","reservation_hash","admission_hash"];
function validate(d:Desc,raw:Obj,owner:string,token:string,opt:RVIOptions,l:Limits):2|40{
 const i=d?.identity,r=d?.reservation,k=d?.model?.ir?.nodes?.length,u=i?.updates,q=u===40;
 ensure(plain(i)&&i.version===version&&i.scope===scope&&i.owner===owner&&i.token===token&&i.mode==="mask_only"&&i.precision==="fp32_mask_ds"&&i.guard_threshold===1e-4&&hashFields.every(f=>digest(i[f])));
 ensure((u===2&&!q&&(i.profile==="ring"||i.profile==="vant")&&[0,9,17].includes(i.seed as number)&&k===(i.profile==="ring"?79:70))||(q&&i.profile==="q01"&&[0,9,17,7,23,41].includes(i.seed as number)&&k===90&&opt.allowSoftwareDiagnostic===true));
 ensure(raw.profile==="mobile"&&plain(raw.training)&&raw.training.updates===u&&raw.training.seed===i.seed&&plain(d.admission)&&d.admission.public_profile==="mobile"&&d.admission.public_work_cap===4000000&&d.admission.public_status===(q?"resource_limit":"accepted")&&d.admission.private_research===q&&d.admission.work_cap===(q?4817664:4000000)&&d.admission.estimated_work_units===(q?4817664:352512)&&d.admission.estimated_bytes===(k===79?12502976:k===70?12520576:12430976));
 ensure(key(d.raw)===key(raw)&&plain(d.checkpoint)&&key(d.checkpoint.identity)===key(i)&&d.checkpoint.update===0&&d.checkpoint.clock===0&&digest(d.checkpoint.digest));
 ensure(r.capacity===CAPACITY&&r.graph_nodes===k&&r.requested_cap===opt.maxBytes&&r.profile_cap===(q?96:64)*1024**2&&r.policy===(q?"q01_private_research_96mib":"u2_fixed_64mib")&&Number.isSafeInteger(r.total_bytes)&&r.total_bytes>0&&r.total_bytes<=Math.min(r.profile_cap,r.requested_cap),"resource_limit");
 ensure(key(Object.fromEntries(r.base_reservation.device_limits))===key(limits(l)),"resource_limit");
 const c=CAPACITY,physical=8*(k+46),e=physical+800*c,retained=436*S,L=4*(k+128)*8*c,device=2*(e+L+retained),host=4*(e+retained)+2*physical+2*1024**2;
 ensure(key(Object.fromEntries(r.extra_explicit))===key({physics_hi_lo:physical,guard_metadata:400*c,terminal_staging_delta:400*c,metadata_current:400*S,lane_witness:36*S})&&r.extra_explicit_bytes===e+retained&&r.ds_local_modeled===L&&r.extra_device_bytes===device&&r.extra_host_bytes===host&&r.total_bytes===r.base_reservation.total_bytes+device+host&&r.staging_bytes===512*c&&r.progress_bytes===128&&r.pack_bytes===PACK_BYTES&&r.audit_boundary_cap===2*1024**2&&r.audit_disk_cap===64*1024**2&&r.boundary_bytes===4*S*137+PACK_BYTES+4*N+16*1024,"resource_limit");
 ensure(d.metadata_words===100&&d.terminal_words===128&&d.physics_binding===4&&d.metadata_binding===5&&d.lane_words===9&&key(d.lane_layout)===key([["score_f32_bits",0,8],["presence_valid_initial_final",8,1]]));
 ensure(key(d.metadata_layout)===key([["status",0,1],["minabs",1,1],["initial_score",2,1],["initial_action",3,2],["original_du",5,2],["used_du",7,2],["original_used_h_k_masks",9,4],["original_h_k",13,28],["ds_hi_h_k",41,28],["ds_lo_h_k",69,28],["reserved_zero",97,3]])&&key(d.status_codes)===key([["no_proposal",0],["terminal",1],["unguarded",2],["resolved",3],["unresolved",4],["invalid",5]]));
 ensure(d.split.train.length===N&&d.split.validation.length===V&&[...d.split.train,...d.split.validation].every(a=>Array.isArray(a)&&a.length===6&&a.every(v=>Number.isFinite(v)&&Math.fround(v)===v)));
 ensure(new Uint8Array(Uint32Array.of(0x01020304).buffer)[0]===4,"unsupported_profile");
 return u as 2|40;
}
function rejectRawNegativeZero(raw:unknown):void{
 // Every frozen RVT DTO uses canonical positive zero. Pyodide scalar conversion
 // can erase a JS negative zero, so fail closed before Python or adapter access.
 if(typeof raw==="number"){ensure(!Object.is(raw,-0));return;}
 if(Array.isArray(raw)){for(const value of raw)rejectRawNegativeZero(value);return;}
 if(plain(raw)){for(const value of Object.values(raw))rejectRawNegativeZero(value);}
}
function byteArray(value:unknown,n:number):Uint8Array{
 ensure(Array.isArray(value)&&value.length===n&&value.every(x=>Number.isInteger(x)&&x>=0&&x<=255));
 return Uint8Array.from(value as number[]);
}
function reasonOf(e:unknown):FailReason{return e instanceof RVIError||e instanceof RVSPUncertain?e.reason:"invalid_readback";}
function publicCheckpoint(cp:Obj):Obj{
 const c=owned(cp) as Obj;if(plain(c.identity)){delete c.identity.owner;delete c.identity.token;}return c;
}
function compactCheckpoint(cp:Obj):Obj{
 const id=owned(cp.identity) as Obj;delete id.owner;delete id.token;
 return {identity:id,digest:cp.digest,update:cp.update,clock:cp.clock,history:owned(cp.history)};
}
// RVA05_COMPOSE_CONTEXT_BEGIN
export type FinalTeacherContext=Readonly<{owner:string;sourceToken:string;checkpointDigest:string;sourceIdentity:Readonly<Obj>}>;
// RVA05_COMPOSE_CONTEXT_END
type TrainerPair=ReturnType<typeof createSelectiveTrainer>;
export type BoundaryEvent=BoundaryTeacher&{kind:"update"|"final";ordinal:number;checkpoint:Obj;prior:string;pack:Uint8Array|null;permutation:Uint32Array|null;permutationHash:string|null;progress:Progress;counters:Record<string,unknown>};
export interface CriticOptions {onProgress?:(p:Progress)=>void;onBoundary?:(boundary:BoundaryEvent)=>void|Promise<void>}
export type BlockResult={status:"continue"|"complete"|"failed";reason:FailReason|null;stopReason:string;checkpoint:Obj;completed:number;counters:Record<string,unknown>;softwareDiagnostic:boolean};
export class PrivateRVTSession{
 private ticket?:Ticket;private busy=false;private closed=false;private done=false;private generation=0;
 private checkpoint:Obj;
 private readonly py:PyodideInterfaceLike;private readonly registry:PyProxyRegistry;private readonly device:Device;private readonly pair:TrainerPair;private readonly identity:Obj;private readonly owner:string;private readonly token:string;private readonly options:RVIOptions;private readonly infoData:Obj;private readonly updatesLimit:2|40;
 readonly softwareDiagnostic:boolean;readonly setupProfile?:PrivateSetupProfile;
 // RVA05_COMPOSE_SESSION_STATE_BEGIN
 private finalProgress?:Progress;private handoffConsumed=false;
 // RVA05_COMPOSE_SESSION_STATE_END
 constructor(py:PyodideInterfaceLike,registry:PyProxyRegistry,device:Device,pair:TrainerPair,d:Desc,owner:string,token:string,options:RVIOptions,software:boolean,updates:2|40,setupProfile?:PrivateSetupProfile){
  this.py=py;this.registry=registry;this.device=device;this.pair=pair;this.identity=d.identity;this.owner=owner;this.token=token;this.options={...options};this.checkpoint=d.checkpoint;this.softwareDiagnostic=software;this.updatesLimit=updates;this.setupProfile=setupProfile;
  this.infoData=owned({identity:d.identity,reservation:d.reservation,admission:d.admission}) as Obj;
 }
 get info(){return owned(this.infoData);}
 get counters(){return {kernel:{...this.pair.kernel.counters},trainer:{...this.pair.trainer.counters}};}
 status(){ensure(!this.closed,"closed");return sync(this.py,this.registry,(get,_convert,copy)=>copy(get("rvt_status")(this.owner,this.token)));}
 private live(){check(this.options.signal);ensure(!this.closed,"closed");ensure(this.registry.activeProxies===0);}
 private nextTicket():Ticket{
  this.live();ensure(!this.ticket&&Number(this.checkpoint.update)<this.updatesLimit);
  const t=sync(this.py,this.registry,(get,_convert,copy)=>copy(get("rvt_begin_update")(this.owner,this.token))) as Ticket;
  ensure(t&&key(t.identity)===key(this.identity)&&t.generation===this.generation+1&&t.update===Number(this.checkpoint.update)+1&&digest(t.prior)&&t.prior===this.checkpoint.digest,"invalid_readback");
  this.generation=t.generation;this.ticket=t;return t;
 }
 private decide(t:Ticket,p:Progress){
  this.live();ensure(this.ticket===t);
  return sync(this.py,this.registry,(get,convert,copy)=>{const f=get("rvt_permutation");ensure(f.callKwargs);return copy(f.callKwargs!(this.owner,this.token,convert(t),p.active,p.validation,{validation_unchanged:p.unchanged}));}) as {status:string;indices:number[]|null;digest:string|null};
 }
 private publish(t:Ticket,pack:PackedCheckpoint,hash:string){
  this.live();ensure(this.ticket===t&&pack.bytes.length===PACK_BYTES&&digest(hash));
  const cp=sync(this.py,this.registry,(get,convert,copy,acquire)=>{
   const bytes=acquire(get("bytes","builtins")(convert(pack.bytes))),f=get("rvt_commit");ensure(f.callKwargs);
   return copy(f.callKwargs!(this.owner,this.token,convert(t),bytes,hash,{completed:true}));
  }) as Obj;
  ensure(plain(cp)&&key(cp.identity)===key(this.identity)&&cp.update===t.update&&cp.clock===pack.clock&&digest(cp.digest)&&Array.isArray(cp.history)&&cp.history.length===t.update,"invalid_readback");
  const h=(cp.history as Obj[])[t.update-1];ensure(h.prior===t.prior&&h.permutation_hash===hash&&h.clock===pack.clock&&digest(h.snapshot_hash),"invalid_readback");
  this.checkpoint=cp;this.ticket=undefined;
 }
 private plateau(t:Ticket,full:BoundaryTeacher){
  this.live();ensure(this.ticket===t&&full.rows.length===24*S);
  const bytes=new Uint8Array(8*V),view=new DataView(bytes.buffer);
  for(let j=0;j<V;j++){view.setFloat32(4*j,full.rows[24*(N+j)],true);view.setUint32(4*(V+j),full.rows[24*(N+j)+1],true);}
  const r=sync(this.py,this.registry,(get,convert,copy,acquire)=>copy(get("rvt_stop")(this.owner,this.token,convert(t),acquire(get("bytes","builtins")(convert(bytes)))))) as {status:string;checkpoint:Obj};
  ensure(r.status==="validation_target_tolerance"&&r.checkpoint.digest===this.checkpoint.digest,"invalid_readback");this.ticket=undefined;
 }
 private async emit(opt:CriticOptions,data:BoundaryEvent){
  this.live();if(!opt.onBoundary)return;
  const callback=opt.onBoundary(data);
  if(callback!==undefined){
   const lost=this.device.lost.then(()=>{throw new RVIError("device_lost");},()=>{throw new RVIError("device_lost");});
   void lost.catch(()=>{});
   await pending(Promise.race([Promise.resolve(callback),lost]),this.options.signal,performance.now()+(this.options.runTimeoutMs??30000));
  }
  this.live();
 }
 async trainBlock(opt:CriticOptions={}):Promise<BlockResult>{
  this.live();ensure(!this.busy&&!this.done);
  this.busy=true;opt={...opt};
  let status:BlockResult["status"]="failed",reason:FailReason|null=null,stopReason="updates";
  const trainer=this.pair.trainer;
  const progress=(p:Progress)=>{this.live();opt.onProgress?.({...p});this.live();};
  const teacher=async(full:boolean)=>{
   await trainer.beginTeacher();let chunks=0,p:Progress|undefined;
   for(const [start,end] of full?[[0,N],[N,S]]:[[0,N]]){
    for(let off=start;off<end;off+=CAPACITY){
     this.live();await trainer.teacherChunk(off,Math.min(CAPACITY,end-off));chunks++;
     if(chunks%BLOCK===0||(off+CAPACITY>=end&&end===(full?S:N))){p=await trainer.progress(true);progress(p);}
    }
   }
   if(!p||p.processed!==(full?S:N))throw new RVIError("invalid_readback");return p;
  };
  try{
   const limit=Math.min(this.updatesLimit,Number(this.checkpoint.update)+2);
   while(Number(this.checkpoint.update)<limit){
    const t=this.nextTicket(),p=await teacher(true);
    if(p.active<1||p.validation<1)throw new RVIError("invalid_readback");
    const d=this.decide(t,p);
    if(d.status==="validation_stop_pending"){
     const full=await trainer.teacherSnapshot(S);this.plateau(t,full);stopReason="validation_target_tolerance";
     await this.emit(opt,{kind:"final",ordinal:Number(this.checkpoint.update),checkpoint:compactCheckpoint(this.checkpoint),prior:t.prior,pack:null,permutation:null,permutationHash:null,progress:p,counters:this.counters,...full});
     this.done=true;status="complete";break;
    }
    if(d.status!=="train"||!d.indices||!digest(d.digest)||p.active<=P)throw new RVIError("invalid_readback");
    trainer.setPermutation(d.indices);
    for(let j=0,b=0;j<d.indices.length;j+=B){
     this.live();await trainer.minibatch(j,Math.min(B,d.indices.length-j));b++;
     if(b%BLOCK===0||j+B>=d.indices.length)progress(await trainer.progress(false));
    }
    const pack=await trainer.checkpoint();this.live();this.publish(t,pack,d.digest!);
    await trainer.retainTeacher();
    if(opt.onBoundary){
     const full=await trainer.teacherSnapshot(S);
     await this.emit(opt,{kind:"update",ordinal:t.update-1,checkpoint:compactCheckpoint(this.checkpoint),prior:t.prior,pack:pack.bytes,permutation:Uint32Array.from(d.indices),permutationHash:d.digest,progress:p,counters:this.counters,...full});
    }
   }
   if(!this.done&&Number(this.checkpoint.update)===this.updatesLimit){
    const p=await teacher(false);this.live();
    if(opt.onBoundary){const final=await trainer.teacherSnapshot(N);
     await this.emit(opt,{kind:"final",ordinal:this.updatesLimit,checkpoint:compactCheckpoint(this.checkpoint),prior:this.checkpoint.digest as string,pack:null,permutation:null,permutationHash:null,progress:p,counters:this.counters,...final});}
    // RVA05_COMPOSE_FINAL_P_BEGIN
    this.finalProgress={...p};
    // RVA05_COMPOSE_FINAL_P_END
    this.done=true;status="complete";
   }else if(!this.done)status="continue";
  }catch(e){reason=reasonOf(e);this.close(reason);}
  finally{this.busy=false;}
  return {status,reason,stopReason,checkpoint:publicCheckpoint(this.checkpoint),completed:Number(this.checkpoint.update),counters:this.counters,softwareDiagnostic:this.softwareDiagnostic};
 }
 // RVA05_COMPOSE_CONSUME_BEGIN
 /** Private one-shot composition boundary; the original device and RVT token
  * remain live, no intermediate state is returned from the device lease. */
 async consumeFinalTeacher(consume:(lease:import("./optimal_webgpu_rvi_selective_train.ts").FinalTeacherLease,context:FinalTeacherContext)=>Promise<void>):Promise<void>{
  this.live();ensure(!this.handoffConsumed&&this.done&&!this.busy&&!this.ticket&&this.updatesLimit===40&&this.checkpoint.update===40
   &&this.checkpoint.clock===960&&this.generation===40&&this.identity.profile==="q01"&&this.identity.seed===0&&digest(this.checkpoint.digest)&&this.finalProgress!==undefined&&typeof consume==="function");
  this.handoffConsumed=true;this.busy=true;
  const ctx=Object.freeze({owner:this.owner,sourceToken:this.token,checkpointDigest:this.checkpoint.digest as string,sourceIdentity:Object.freeze(owned(this.identity) as Obj)});
  try{await this.pair.trainer.withFinalTeacherBuffers(this.finalProgress!,async lease=>{this.live();await consume(lease,ctx);this.live();});}
  catch(e){this.close(reasonOf(e));throw e;}finally{this.busy=false;}
 }
 // RVA05_COMPOSE_CONSUME_END
 async consumeFinalTeacherR80(seed:number,consume:(lease:import("./optimal_webgpu_rvi_selective_train.ts").FinalTeacherLease,context:FinalTeacherContext)=>Promise<void>):Promise<void>{
  this.live();ensure(!this.handoffConsumed&&this.done&&!this.busy&&!this.ticket&&this.updatesLimit===40&&this.checkpoint.update===40&&this.checkpoint.clock===960&&this.generation===40&&this.identity.profile==="q01"&&[0,9,17,7,23,41].includes(seed)&&this.identity.seed===seed&&digest(this.checkpoint.digest)&&this.finalProgress!==undefined&&typeof consume==="function");
  this.handoffConsumed=true;this.busy=true;
  const ctx=Object.freeze({owner:this.owner,sourceToken:this.token,checkpointDigest:this.checkpoint.digest as string,sourceIdentity:Object.freeze(owned(this.identity) as Obj)});
  try{await this.pair.trainer.withFinalTeacherR80(this.finalProgress!,seed,async lease=>{this.live();await consume(lease,ctx);this.live();});}
  catch(e){this.close(reasonOf(e));throw e;}finally{this.busy=false;}
 }

 /** RB uses the same one-shot source tombstone but a distinct capability. */
 async consumeFinalTeacherRB(seed:number,consume:(lease:import("./optimal_webgpu_rvi_selective_train.ts").FinalTeacherRBLease,context:FinalTeacherContext)=>Promise<void>):Promise<void>{
  this.live();ensure(!this.handoffConsumed&&this.done&&!this.busy&&!this.ticket&&this.updatesLimit===40&&this.checkpoint.update===40
   &&this.checkpoint.clock===960&&this.generation===40&&this.identity.profile==="q01"&&[0,9].includes(seed)&&this.identity.seed===seed&&digest(this.checkpoint.digest)&&this.finalProgress!==undefined&&typeof consume==="function");
  this.handoffConsumed=true;this.busy=true;
  const ctx=Object.freeze({owner:this.owner,sourceToken:this.token,checkpointDigest:this.checkpoint.digest as string,sourceIdentity:Object.freeze(owned(this.identity) as Obj)});
  try{await this.pair.trainer.withFinalTeacherRB(this.finalProgress!,seed,async lease=>{this.live();await consume(lease,ctx);this.live();});}
  catch(e){this.close(reasonOf(e));throw e;}finally{this.busy=false;}
 }
 async diagnose(scores:number[],rows:number[]){
  this.live();ensure(!this.busy&&!this.done&&this.checkpoint.update===0);this.busy=true;
  try{return {...await this.pair.trainer.diagnose(scores,rows),counters:this.counters,softwareDiagnostic:this.softwareDiagnostic};}
  finally{this.busy=false;this.done=true;}
 }
 close(reason:FailReason="cancelled"){
  if(this.closed)return;this.closed=true;this.pair.trainer.close();this.pair.kernel.close();try{this.device.destroy();}catch{/* lost */}
  try{if(this.ticket){const abort=["cancelled","device_lost","timeout","invalid_readback","resource_limit","numerically_uncertain"].includes(reason)?reason:"invalid_readback";try{sync(this.py,this.registry,(get,convert)=>{get("rvt_abort")(this.owner,this.token,convert(this.ticket),abort);});}catch{/* cancellation intentionally raises */}}}
  finally{this.ticket=undefined;sync(this.py,this.registry,(get)=>{get("rvt_close")(this.owner,this.token);});}
 }
}
export async function openPrivateRVT(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,opt:RVIOptions):Promise<PrivateRVTSession>{
 ensure(plain(raw));raw=owned(raw) as Obj;rejectRawNegativeZero(raw);opt={...opt};check(opt.signal);
 ensure(opt.experimentalSetup===undefined||((opt.experimentalSetup==="serial"||opt.experimentalSetup==="width2")&&raw.profile==="mobile"&&plain(raw.training)&&raw.training.updates===40&&[0,9,17,7,23,41].includes(raw.training.seed as number)));
 const setup=privateSetupTimer(opt.experimentalSetup),mark=setup.mark,parallel=opt.experimentalSetup==="width2";
 const dedicated=Object.prototype.toString.call(globalThis)==="[object DedicatedWorkerGlobalScope]"||globalThis.constructor?.name==="DedicatedWorkerGlobalScope";
 ensure(dedicated&&globalThis.isSecureContext===true&&registry.activeProxies===0);
 ensure(opt.capacity===CAPACITY&&Number.isSafeInteger(opt.maxBytes)&&opt.maxBytes>=1&&opt.maxBytes<=96*1024**2,"resource_limit");
 const gpu=(navigator as unknown as {gpu?:GPU}).gpu;if(!gpu)throw new RVIError("adapter_unavailable");
 const timeout=opt.initTimeoutMs??30000,run=opt.runTimeoutMs??30000;ensure(Number.isFinite(timeout)&&timeout>0&&timeout<=(opt.allowSoftwareDiagnostic?75000:30000)&&Number.isFinite(run)&&run>0&&run<=30000,"timeout");
 mark("adapter_start");const deadline=performance.now()+timeout,adapter=await pending(gpu.requestAdapter(),opt.signal,deadline);mark("adapter_end");if(!adapter)throw new RVIError("adapter_unavailable");
 const info=adapter.info,software=info?.isFallbackAdapter===true||adapter.isFallbackAdapter===true||/swiftshader|llvmpipe|software rasterizer/i.test([info?.architecture,info?.device,info?.description,info?.vendor].join(" "));
 if(software&&!opt.allowSoftwareDiagnostic)throw new RVIError("software_refused");ensure(!opt.allowSoftwareDiagnostic||software);
 mark("device_start");const device=await pending(adapter.requestDevice(),opt.signal,deadline,d=>d.destroy()),owner=generateUuid();mark("device_end");let token:string|undefined,pair:TrainerPair|undefined,success=false;
 try{
  check(opt.signal);
  mark("source_start");const result=sync(py,registry,(get,convert,copy)=>{const fn=get("begin_rvt_session");ensure(fn.callKwargs);const value=fn.callKwargs!(owner,convert(raw),{mode:"mask_only",capacity:CAPACITY,max_bytes:opt.maxBytes,...limits(device.limits)});const t=typeof value==="string"?value:copy(value);if(typeof t==="string"&&digest(t))token=t;return t;});
  ensure(typeof result==="string"&&digest(result)&&token===result);
  mark("source_end");mark("descriptor_start");const d=sync(py,registry,(get,_convert,copy)=>copy(get("rvt_descriptor")(owner,token))) as Desc;const updates=validate(d,raw,owner,token!,opt,device.limits),k=d.model.ir.nodes.length;
  mark("descriptor_end");mark("bytes_start");const rawBytes=(name:string,n:number)=>sync(py,registry,(get,_convert,copy)=>byteArray(copy(get(name)(owner,token)),n));
  const initial=new Float32Array(rawBytes("rvt_network_bytes",12*P).buffer),splits=new Float32Array(rawBytes("rvt_split_bytes",24*S).buffer),physics=new Float32Array(rawBytes("rvt_physics_bytes",8*(k+46)).buffer);
  ensure(splits.every((v,j)=>v===(j<6*N?d.split.train[Math.floor(j/6)][j%6]:d.split.validation[Math.floor((j-6*N)/6)][j%6])));
  mark("bytes_end");mark("buffers_start");pair=createSelectiveTrainer({device,prepared:prepareSelective(d.model,d.nominal,physics),plan:d.reservation,splits,initial,updates,signal:opt.signal,runTimeoutMs:run});
  mark("buffers_end");mark("kernel_start");ensure(registry.activeProxies===0);await pair.kernel.init(opt.signal,deadline-performance.now(),parallel);check(opt.signal);mark("kernel_end");
  mark("trainer_start");ensure(registry.activeProxies===0);await pair.trainer.init(deadline-performance.now(),parallel);check(opt.signal);ensure(registry.activeProxies===0);mark("trainer_end");
  success=true;return new PrivateRVTSession(py,registry,device,pair,d,owner,token!,opt,software,updates,setup.finish());
 }finally{if(!success){pair?.trainer.close();pair?.kernel.close();try{device.destroy();}catch{/* lost */}if(token)sync(py,registry,(get)=>{get("rvt_close")(owner,token);});}}
}
/** Private u2 convenience; u40 uses one session with 20 successive trainBlock calls. */
export async function trainPrivateRVT(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,opt:RVIOptions&CriticOptions){
 opt={...opt};
 const session=await openPrivateRVT(py,registry,raw,opt);
 try{ensure((session.info as {identity:Obj}).identity.updates===2);return await session.trainBlock(opt);}
 finally{session.close();}
}
/** Pure entry ownership helper, shared by the actual diagnostic opening path and structural tests. */
export function ownDiagnosticInputs(scores:number[],rows:number[]){
 ensure(Array.isArray(scores)&&Array.isArray(rows)&&scores.length>=1&&scores.length<=B&&rows.length===scores.length);
 const ownedScores=Array.from(scores),ownedRows=Array.from(rows);
 ensure(ownedScores.every(v=>typeof v==="number"&&Number.isFinite(v)&&v>=0&&v<=1)&&ownedRows.every(v=>Number.isSafeInteger(v)&&v>=0&&v<N)&&new Set(ownedRows).size===ownedRows.length);
 return {scores:ownedScores,rows:ownedRows};
}
export async function diagnosePrivateRVTMinibatch(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,opt:RVIOptions,scores:number[],rows:number[]){
 const ownedInput=ownDiagnosticInputs(scores,rows);opt={...opt};
 const session=await openPrivateRVT(py,registry,raw,opt);
 try{return await session.diagnose(ownedInput.scores,ownedInput.rows);}finally{session.close();}
}
