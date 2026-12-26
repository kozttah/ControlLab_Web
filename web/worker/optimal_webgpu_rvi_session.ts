/** Private RVI03 asynchronous Worker session. No public RPC registration. */
import { RVIError, Resident, prepare, type Device, type Model, type Limits, type Reason } from "./optimal_webgpu_rvi_kernel.ts";
import {ResidentCritic,RVI_N,RVI_V,RVI_S,RVI_P,RVI_B,RVI_C,RVI_BLOCK,type Progress,type PackedCheckpoint} from "./optimal_webgpu_rvi_train.ts";
import type {PyodideInterfaceLike} from "./pyodide_worker.ts";
import {PyProxyRegistry,type PyProxyLike} from "./pyproxy_guard.ts";
import {generateUuid,isPlainObject} from "../bridge/protocol.ts";
type Fn=((...args:unknown[])=>unknown)&{callKwargs?:(...args:unknown[])=>unknown};
type Adapter={limits:Limits;info?:{isFallbackAdapter?:boolean;architecture?:string;device?:string;description?:string;vendor?:string};isFallbackAdapter?:boolean;requestDevice():Promise<Device>};
type GPU={requestAdapter():Promise<Adapter|null>};
type Obj=Record<string,unknown>;
type Ticket={identity:Obj; generation:number; update:number; prior:string};
type Descriptor={identity:Obj;reservation:{capacity:number;graph_nodes:number;requested_cap:number;profile_cap:number;total_bytes:number;gpu_buffers:[string,number][];device_limits:[string,number][]};model:Model;nominal:number[];split:Obj;checkpoint:Obj};
export interface RVIOptions{capacity:number;maxBytes:number;signal?:AbortSignal;allowSoftwareDiagnostic?:boolean;initTimeoutMs?:number;runTimeoutMs?:number}
const version="optimal-webgpu-rvi-session/1";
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
export {owned as copyRVIValue};
function key(v:unknown):string{if(v===null||typeof v!=="object")return JSON.stringify(v)??'undefined';if(Array.isArray(v))return "["+v.map(key).join(",")+"]";const obj=v as Obj;return "{"+Object.keys(obj).sort().map(k=>JSON.stringify(k)+":"+key(obj[k])).join(",")+"}";}
function sync<T>(py:PyodideInterfaceLike,registry:PyProxyRegistry,work:(get:(name:string,module?:string)=>Fn,convert:(v:unknown)=>unknown,copy:(v:unknown)=>unknown,acquire:(v:unknown)=>unknown)=>T):T{
 if(registry.activeProxies!==0)throw new RVIError("unsupported_profile");
 const held=new Set<PyProxyLike>();
 const acquire=(v:unknown)=>{if(proxy(v)){registry.track(v,"private_rvi");held.add(v);}return v;};
 const get=(name:string,module="control_lab.core.optimal_webgpu_rvi_session")=>{if(!py.pyimport)throw new RVIError("unsupported_profile");const mod=acquire(py.pyimport(module)) as Obj;const f=acquire(mod[name]);if(typeof f!=="function")throw new RVIError("unsupported_profile");return f as Fn;};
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
function validate(d:Descriptor,owner:string,token:string,opt:RVIOptions,l:Limits):number{
 const i=d?.identity,r=d?.reservation;
 if(!plain(i)||i.version!==version||i.precision!=="fp32"||i.scope!=="private_structural_unverified"||i.owner!==owner||i.token!==token||!["raw_hash","typed_hash","split_hash","model_hash"].every(k=>digest(i[k]))||![0,9,17].includes(i.seed as number)||!r||r.capacity!==opt.capacity||r.requested_cap!==opt.maxBytes||!Number.isSafeInteger(r.total_bytes)||r.total_bytes>Math.min(opt.maxBytes,r.profile_cap)||r.total_bytes<=0||r.graph_nodes!==d.model.ir.nodes.length)throw new RVIError("unsupported_profile");
 if(key(Object.fromEntries(r.device_limits))!==key(limits(l)))throw new RVIError("resource_limit");
 const m=new Map(r.gpu_buffers);if(m.size!==r.gpu_buffers.length)throw new RVIError("resource_limit");
 const c=r.capacity,k=r.graph_nodes,expected:Record<string,number>={greedy_input:4+32*c,model:4*(k+366),greedy_output:112*c,greedy_staging:112*c,greedy_scratch:180*c};
 for(const [name,n] of Object.entries(expected))if(m.get(name)!==n)throw new RVIError("resource_limit");
 return Object.values(expected).reduce((a,b)=>a+b,0);
}
export class PrivateRVISession {
 private readonly py:PyodideInterfaceLike;private readonly registry:PyProxyRegistry;private readonly device:Device;private readonly kernel:Resident;private readonly descriptor:Descriptor;private readonly owner:string;private readonly token:string;private readonly options:RVIOptions;
 private ticket:Ticket|undefined; private closed=false; private busy=false;private generation=0; private checkpoint:Obj;private residentTraining=false;private readonly initDeadline:number;
 readonly softwareDiagnostic:boolean;
 constructor(py:PyodideInterfaceLike,registry:PyProxyRegistry,device:Device,kernel:Resident,descriptor:Descriptor,owner:string,token:string,options:RVIOptions,softwareDiagnostic:boolean,initDeadline:number){
  this.py=py;this.registry=registry;this.device=device;this.kernel=kernel;this.descriptor=descriptor;this.owner=owner;this.token=token;this.options={...options};this.softwareDiagnostic=softwareDiagnostic;this.checkpoint=descriptor.checkpoint;this.initDeadline=initDeadline;
 }
 get info(){return owned({identity:this.descriptor.identity,reservation:this.descriptor.reservation,checkpoint:this.checkpoint});}
 get counters(){return {...this.kernel.counters};}
 async runSplit(ticket:Ticket,split:'train'|'validation',offset:number,count:number):Promise<Float32Array>{
  const rows=this.descriptor.split[split];if(!Array.isArray(rows)||!Number.isSafeInteger(offset)||!Number.isSafeInteger(count)||offset<0||count<1||count>this.options.capacity||offset+count>rows.length)throw new RVIError('resource_limit');
  return this.run(ticket,rows.slice(offset,offset+count) as number[][],'greedy');
 }
 beginUpdate():Ticket{if(this.residentTraining)throw new RVIError("unsupported_profile");return this.nextTicket();}
 private nextTicket():Ticket{
  check(this.options.signal);if(this.closed||this.busy||this.ticket)throw new RVIError("unsupported_profile");
  const t=sync(this.py,this.registry,(get,_convert,copy)=>copy(get("rvi_begin_update")(this.owner,this.token))) as Ticket;
  if(!t||key(t.identity)!==key(this.descriptor.identity)||t.generation!==this.generation+1||t.update!==Number(this.checkpoint.update)+1||!digest(t.prior)||t.prior!==this.checkpoint.digest){this.close();throw new RVIError("unsupported_profile");}
  this.generation=t.generation;this.ticket=t;return owned(t) as Ticket;
 }
 async run(ticket:Ticket,rows:number[][],entry:"all_vjp"|"greedy"="greedy"):Promise<Float32Array>{
  if(this.closed||this.busy||this.residentTraining||!this.ticket||key(ticket)!==key(this.ticket)||this.registry.activeProxies!==0)throw new RVIError("unsupported_profile");
  this.busy=true;try{
   check(this.options.signal);const out=await this.kernel.run(rows,entry,this.options.signal,this.options.runTimeoutMs??30000);
   check(this.options.signal);if(this.closed||this.registry.activeProxies!==0||!this.ticket||key(ticket)!==key(this.ticket))throw new RVIError("closed");return out;
  }catch(e){const reason=e instanceof RVIError?e.reason:"invalid_readback";this.close(reason);throw e;}
  finally{this.busy=false;}
 }
 private constructCritic():ResidentCritic{
  if(this.closed||this.busy||this.residentTraining||this.ticket||this.checkpoint.update!==0||this.options.capacity!==RVI_C||this.registry.activeProxies!==0)throw new RVIError("unsupported_profile");
  return new ResidentCritic(this.device,this.kernel,this.descriptor.reservation,[this.descriptor.split.train,this.descriptor.split.validation],{
   params:this.checkpoint.params,moments:this.checkpoint.moments,variances:this.checkpoint.variances},this.options.signal,this.options.runTimeoutMs??30000);
 }
 /** Synchronous Python decision: the only host inputs are reduced counts/plateau. */
 private decide(ticket:Ticket,p:Progress){
  if(!this.ticket||key(ticket)!==key(this.ticket))throw new RVIError("unsupported_profile");
  return sync(this.py,this.registry,(get,convert,copy)=>{
   const fn=get("rvi_permutation");if(!fn.callKwargs)throw new RVIError("unsupported_profile");
   return copy(fn.callKwargs(this.owner,this.token,convert(ticket),p.active,p.validation,{validation_unchanged:p.unchanged}));
  }) as {status:string;indices:number[]|null;digest:string|null};
 }
 private publish(ticket:Ticket,pack:PackedCheckpoint,hash:string):Obj{
  if(!this.ticket||key(ticket)!==key(this.ticket)||!digest(hash))throw new RVIError("unsupported_profile");
  const checkpoint=sync(this.py,this.registry,(get,convert,copy,acquire)=>{
   const array=(values:unknown,dtype:"float32"|"uint32")=>{const fn=get("ascontiguousarray","numpy");if(!fn.callKwargs)throw new RVIError("unsupported_profile");const v=acquire(fn.callKwargs(convert(values),{dtype}));if(!proxy(v))throw new RVIError("unsupported_profile");return v;};
   const shaped=(values:Float32Array)=>{let start=0;return [[6,14],[14],[14,14],[14],[14,1],[1]].map(shape=>{
    if(shape.length===1){const out=array(Array.from(values.subarray(start,start+shape[0])),"float32");start+=shape[0];return out;}
    const out=array(Array.from({length:shape[0]},(_,i)=>Array.from(values.subarray(start+i*shape[1],start+(i+1)*shape[1]))),"float32");start+=shape[0]*shape[1];return out;
   });};
   const targets=(lo:number,hi:number)=>({scores:array(Array.from(pack.scores.subarray(lo,hi)),"float32"),mask:array(Array.from(pack.mask.subarray(lo,hi)),"uint32")});
   const result={params:shaped(pack.parameters),moments:shaped(pack.moments),variances:shaped(pack.variances),clock:pack.clock,train:targets(0,RVI_N),validation:targets(RVI_N,RVI_S),permutation_hash:hash,completed:true};
   return copy(get("rvi_commit")(this.owner,this.token,convert(ticket),convert(result)));
  }) as Obj;
  // F1 already validated the full ticket/result and performed atomic publication.
  this.checkpoint=checkpoint;this.ticket=undefined;
  return checkpoint;
 }
 private plateau(ticket:Ticket,teacher:Float32Array){
  if(!this.ticket||key(ticket)!==key(this.ticket)||teacher.length!==28*RVI_S)throw new RVIError("unsupported_profile");
  const receipt=sync(this.py,this.registry,(get,convert,copy,acquire)=>{
   const array=(values:number[],dtype:"float32"|"uint32")=>{const fn=get("ascontiguousarray","numpy");if(!fn.callKwargs)throw new RVIError("unsupported_profile");const a=acquire(fn.callKwargs(convert(values),{dtype}));if(!proxy(a))throw new RVIError("unsupported_profile");return a;};
   const score=Array.from({length:RVI_V},(_,i)=>teacher[24*(RVI_N+i)]),mask=Array.from({length:RVI_V},(_,i)=>teacher[24*(RVI_N+i)+1]);
   return copy(get("rvi_stop")(this.owner,this.token,convert(ticket),convert({scores:array(score,"float32"),mask:array(mask,"uint32")})));
  }) as {status:string;checkpoint:Obj};
  if(receipt.status!=="validation_target_tolerance"||receipt.checkpoint.digest!==this.checkpoint.digest)throw new RVIError("invalid_readback");
  this.ticket=undefined;return receipt.checkpoint;
 }
 private safeCheckpoint(checkpoint:Obj):Obj{
  const out=owned(checkpoint) as Obj;
  if(plain(out.identity)){delete out.identity.token;delete out.identity.owner;}
  return out;
 }
 async trainCritic(opt:CriticOptions={}):Promise<CriticResult>{
  let trainer:ResidentCritic|undefined,final:Float32Array|null=null,plateauValidation:Float32Array|null=null;
  const updates:CriticUpdate[]=[];let status:"complete"|"failed"="failed",reason:Reason|null=null,stopReason="updates";
  const onProgress=(p:Progress)=>{if(this.registry.activeProxies!==0)throw new RVIError("unsupported_profile");opt.onProgress?.({...p});check(this.options.signal);};
  try{
   trainer=this.constructCritic();this.residentTraining=true;await trainer.init(this.initDeadline-performance.now());
   const teacher=async(includeValidation:boolean)=>{
    await trainer!.beginTeacher();let chunks=0,p:Progress|undefined;
    for(const [start,end] of includeValidation?[[0,RVI_N],[RVI_N,RVI_S]]:[[0,RVI_N]]){
     for(let i=start;i<end;i+=RVI_C){
      check(this.options.signal);await trainer!.teacherChunk(i,Math.min(RVI_C,end-i));chunks++;
      if(chunks%RVI_BLOCK===0||(i+RVI_C>=end&&end===(includeValidation?RVI_S:RVI_N))){p=await trainer!.progress(true);onProgress(p);}
     }
    }
    if(!p||p.processed!==(includeValidation?RVI_S:RVI_N))throw new RVIError("invalid_readback");return p;
   };
   for(let u=0;u<2;u++){
    const ticket=this.nextTicket(),prior=this.checkpoint.digest as string;
    const p=await teacher(true);
    if(p.active<1||p.validation<1)throw new RVIError("invalid_readback");
    const d=this.decide(ticket,p);
    if(d.status==="validation_stop_pending"){
     const full=await trainer.teacherSnapshot(RVI_S);this.plateau(ticket,full);
     final=new Float32Array(28*RVI_N);final.set(full.subarray(0,24*RVI_N));final.set(full.subarray(24*RVI_S,24*RVI_S+4*RVI_N),24*RVI_N);
     plateauValidation=new Float32Array(28*RVI_V);plateauValidation.set(full.subarray(24*RVI_N,24*RVI_S));plateauValidation.set(full.subarray(24*RVI_S+4*RVI_N),24*RVI_V);
     stopReason="validation_target_tolerance";break;
    }
    if(d.status!=="train"||!d.indices||!d.digest||!digest(d.digest)||p.active<=RVI_P)throw new RVIError("invalid_readback");
    trainer.setPermutation(d.indices);
    for(let i=0,b=0;i<d.indices.length;i+=RVI_B){
     check(this.options.signal);await trainer.minibatch(i,Math.min(RVI_B,d.indices.length-i));b++;
     if(b%RVI_BLOCK===0||i+RVI_B>=d.indices.length)onProgress(await trainer.progress(false));
    }
    const pack=await trainer.checkpoint();check(this.options.signal);
    const cp=this.publish(ticket,pack,d.digest);
    const record:CriticUpdate={checkpoint:this.safeCheckpoint(cp),teacher:null,progress:p,permutation:opt.diagnosticBoundary?[...d.indices]:null,permutationHash:d.digest,prior};
    updates.push(record);await trainer.retainTeacher();
    if(opt.diagnosticBoundary)record.teacher=await trainer.teacherSnapshot(RVI_S);
   }
   if(!final){await teacher(false);final=await trainer.teacherSnapshot(RVI_N);}
   check(this.options.signal);status="complete";
  }catch(e){reason=e instanceof RVIError?e.reason:"invalid_readback";final=null;plateauValidation=null;}
  finally{trainer?.close();this.residentTraining=false;}
  return {status,reason,stopReason,checkpoint:this.safeCheckpoint(this.checkpoint),updates,final,plateauValidation,counters:trainer?{...trainer.counters}:null,softwareDiagnostic:this.softwareDiagnostic};
 }
 async diagnoseCritic(scores:number[],rows:number[]):Promise<CriticDiagnostic>{
  const trainer=this.constructCritic();this.residentTraining=true;let result:Awaited<ReturnType<ResidentCritic["diagnose"]>>;
  try{await trainer.init(this.initDeadline-performance.now());result=await trainer.diagnose(scores,rows);}
  finally{trainer.close();this.residentTraining=false;}
  return {...result,counters:{...trainer.counters},softwareDiagnostic:this.softwareDiagnostic};
 }
 close(reason:Reason="cancelled"){
  if(this.closed)return;this.closed=true;this.kernel.close();try{this.device.destroy();}catch{/* lost */}
  try{if(this.ticket){const permitted=["cancelled","device_lost","timeout","invalid_readback","resource_limit"].includes(reason)?reason:"invalid_readback";
   try{sync(this.py,this.registry,(get,convert)=>{get("rvi_abort")(this.owner,this.token,convert(this.ticket),permitted);});}catch{/* cancellation intentionally raises; close below */}
  }}finally{this.ticket=undefined;sync(this.py,this.registry,(get)=>{get("rvi_close")(this.owner,this.token);});}
 }
}
export async function openPrivateRVI(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,opt:RVIOptions):Promise<PrivateRVISession>{
 check(opt.signal);
 const dedicated=Object.prototype.toString.call(globalThis)==="[object DedicatedWorkerGlobalScope]"||globalThis.constructor?.name==="DedicatedWorkerGlobalScope";
 if(!dedicated||globalThis.isSecureContext!==true||registry.activeProxies!==0)throw new RVIError("unsupported_profile");
 if(!Number.isSafeInteger(opt.capacity)||opt.capacity<1||opt.capacity>512||!Number.isSafeInteger(opt.maxBytes)||opt.maxBytes<1||opt.maxBytes>256*1024**2)throw new RVIError("resource_limit");
 const gpu=(navigator as unknown as {gpu?:GPU}).gpu;if(!gpu)throw new RVIError("adapter_unavailable");
 const timeout=opt.initTimeoutMs??30000;if(!Number.isFinite(timeout)||timeout<=0||timeout>(opt.allowSoftwareDiagnostic?75000:30000))throw new RVIError("timeout");
 const deadline=performance.now()+timeout;
 const adapter=await pending(gpu.requestAdapter(),opt.signal,deadline);if(!adapter)throw new RVIError("adapter_unavailable");
 const info=adapter.info;const knownSoftware=info?.isFallbackAdapter===true||adapter.isFallbackAdapter===true||/swiftshader|llvmpipe|software rasterizer/i.test([info?.architecture,info?.device,info?.description,info?.vendor].join(" "));
 if(knownSoftware&&!opt.allowSoftwareDiagnostic)throw new RVIError("software_refused");
 if(opt.allowSoftwareDiagnostic&&!knownSoftware)throw new RVIError("unsupported_profile");
 const device=await pending(adapter.requestDevice(),opt.signal,deadline,d=>d.destroy());
 const owner=generateUuid();let token:string|undefined,kernel:Resident|undefined,success=false;
 try{
  check(opt.signal);const result=sync(py,registry,(get,convert,copy)=>{const fn=get("begin_rvi_session");if(!fn.callKwargs)throw new RVIError("unsupported_profile");const value=fn.callKwargs(owner,convert(raw),{capacity:opt.capacity,max_bytes:opt.maxBytes,...limits(device.limits)});const detached=typeof value==="string"?value:copy(value);if(typeof detached==="string"&&digest(detached))token=detached;return detached;});
  if(typeof result!=="string"||!digest(result)||token!==result)throw new RVIError("unsupported_profile");
  const descriptor=sync(py,registry,(get,_convert,copy)=>copy(get("rvi_descriptor")(owner,token))) as Descriptor;
  const cap=validate(descriptor,owner,token,opt,device.limits);kernel=new Resident(device,prepare(descriptor.model,descriptor.nominal),opt.capacity,cap);
  if(registry.activeProxies!==0)throw new RVIError("unsupported_profile");
  await kernel.init(opt.signal,deadline-performance.now());check(opt.signal);
  if(registry.activeProxies!==0)throw new RVIError("unsupported_profile");
  success=true;return new PrivateRVISession(py,registry,device,kernel,descriptor,owner,token,opt,knownSoftware,deadline);
 }finally{if(!success){kernel?.close();try{device.destroy();}catch{/* lost */}if(token)sync(py,registry,(get)=>{get("rvi_close")(owner,token);});}}
}

export interface CriticOptions{diagnosticBoundary?:boolean;onProgress?:(progress:Progress)=>void}
export interface CriticUpdate{checkpoint:Obj;teacher:Float32Array|null;progress:Progress;permutation:number[]|null;permutationHash:string;prior:string}
export interface CriticResult{status:"complete"|"failed";reason:Reason|null;stopReason:string;checkpoint:Obj;updates:CriticUpdate[];final:Float32Array|null;plateauValidation:Float32Array|null;counters:ResidentCritic["counters"]|null;softwareDiagnostic:boolean}
export type CriticDiagnostic=Awaited<ReturnType<ResidentCritic["diagnose"]>>&{counters:ResidentCritic["counters"];softwareDiagnostic:boolean};
/** Only private experimental Worker entry; no RPC or production route. */
export async function trainPrivateRVI(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,opt:RVIOptions&CriticOptions):Promise<CriticResult>{
 const session=await openPrivateRVI(py,registry,raw,opt);
 let result:CriticResult|undefined;
 try{result=await session.trainCritic(opt);return result;}
 finally{session.close(result?.reason??"cancelled");}
}
export async function diagnosePrivateRVIMinibatch(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,opt:RVIOptions,scores:number[],rows:number[]):Promise<CriticDiagnostic>{
 const session=await openPrivateRVI(py,registry,raw,opt);
 try{return await session.diagnoseCritic(scores,rows);}finally{session.close();}
}
