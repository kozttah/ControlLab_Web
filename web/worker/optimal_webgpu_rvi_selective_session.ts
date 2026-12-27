/** P03 private selective teacher session. No public RPC. */
import {RVIError,type Device,type Model,type Limits,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {prepareSelective,SelectiveResident,RVSPUncertain,CAPACITY,type SelectiveResult} from "./optimal_webgpu_rvi_selective.ts";
import type {PyodideInterfaceLike} from "./pyodide_worker.ts";
import {PyProxyRegistry,type PyProxyLike} from "./pyproxy_guard.ts";
import {generateUuid,isPlainObject} from "../bridge/protocol.ts";
type Fn=((...args:unknown[])=>unknown)&{callKwargs?:(...args:unknown[])=>unknown};
type Adapter={limits:Limits;info?:{isFallbackAdapter?:boolean;architecture?:string;device?:string;description?:string;vendor?:string};isFallbackAdapter?:boolean;requestDevice():Promise<Device>};
type GPU={requestAdapter():Promise<Adapter|null>};
type Obj=Record<string,unknown>;
export interface RVIOptions{capacity:number;maxBytes:number;signal?:AbortSignal;allowSoftwareDiagnostic?:boolean;initTimeoutMs?:number;runTimeoutMs?:number}
const version="optimal-webgpu-rvi-selective-session/1";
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
 const acquire=(v:unknown)=>{if(proxy(v)){registry.track(v,"private_rvsp");held.add(v);}return v;};
 const get=(name:string,module="control_lab.core.optimal_webgpu_rvi_selective_session")=>{if(!py.pyimport)throw new RVIError("unsupported_profile");const mod=acquire(py.pyimport(module)) as Obj;const f=acquire(mod[name]);if(typeof f!=="function")throw new RVIError("unsupported_profile");return f as Fn;};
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

type Ticket={identity:Obj;generation:number;index:number;split:"train"|"validation";offset:number;count:number};
type Desc={identity:Obj;model:Model;nominal:number[];split:{train:number[][];validation:number[][]};physics_hi_lo:number[][];reservation:{capacity:number;graph_nodes:number;requested_cap:number;profile_cap:number;total_bytes:number;staging_bytes:number;extra_explicit:[string,number][];extra_explicit_bytes:number;ds_local_modeled:number;extra_device_bytes:number;extra_host_bytes:number;base_reservation:{total_bytes:number;gpu_buffers:[string,number][];device_limits:[string,number][]}};metadata_words:number;terminal_words:number;physics_binding:number;metadata_binding:number;metadata_layout:unknown;status_codes:unknown};
type Receipt={scope:string;state:string;completed_chunks:number;planned_chunks:number;generation:number};
const ensure=(ok:unknown,reason:Reason="unsupported_profile")=>{if(!ok)throw new RVIError(reason);};
const scopes="private_selective_structural_unverified";
function validate(d:Desc,owner:string,token:string,opt:RVIOptions,ord:number,l:Limits){
 const i=d.identity,r=d.reservation,k=d.model.ir.nodes.length;
 ensure(plain(i)&&i.version===version&&i.scope===scopes&&i.owner===owner&&i.token===token&&i.mode==="mask_only"&&i.precision==="fp32_mask_ds"&&i.snapshot_ordinal===ord&&i.guard_threshold===1e-4&&[0,9,17].includes(i.seed as number));
 ensure(Object.keys(i).filter(k=>k.endsWith("_hash")).length>=10&&Object.entries(i).filter(([k])=>k.endsWith("_hash")).every(([,v])=>digest(v)));
 ensure(r.capacity===CAPACITY&&r.graph_nodes===k&&r.requested_cap===opt.maxBytes&&r.total_bytes<=Math.min(r.requested_cap,r.profile_cap)&&Number.isSafeInteger(r.total_bytes)&&r.total_bytes>0,"resource_limit");
 ensure(key(Object.fromEntries(r.base_reservation.device_limits))===key(limits(l)),"resource_limit");
 const C=CAPACITY,physical=8*(k+46),E=physical+800*C,L=4*(k+128)*8*C,device=2*(E+L),host=4*E+2*physical+2*1024**2;
 ensure(key(Object.fromEntries(r.extra_explicit))===key({physics_hi_lo:physical,guard_metadata:400*C,terminal_staging_delta:400*C})&&r.extra_explicit_bytes===E&&r.ds_local_modeled===L&&r.extra_device_bytes===device&&r.extra_host_bytes===host&&r.total_bytes===r.base_reservation.total_bytes+device+host&&r.staging_bytes===512*C,"resource_limit");
 ensure(d.metadata_words===100&&d.terminal_words===128&&d.physics_binding===4&&d.metadata_binding===5);
 ensure(key(d.metadata_layout)===key([["status",0,1],["minabs",1,1],["initial_score",2,1],["initial_action",3,2],["original_du",5,2],["used_du",7,2],["original_used_h_k_masks",9,4],["original_h_k",13,28],["ds_hi_h_k",41,28],["ds_lo_h_k",69,28],["reserved_zero",97,3]])&&key(d.status_codes)===key([["no_proposal",0],["terminal",1],["unguarded",2],["resolved",3],["unresolved",4],["invalid",5]]));
 ensure(Array.isArray(d.physics_hi_lo)&&d.physics_hi_lo.length===2&&d.physics_hi_lo.every(a=>Array.isArray(a)&&a.length===k+46&&a.every(v=>typeof v==="number"&&Number.isFinite(v)&&Math.fround(v)===v)));
 ensure(d.split.train.length===1536&&d.split.validation.length===96&&[...d.split.train,...d.split.validation].every(a=>Array.isArray(a)&&a.length===6&&a.every(v=>Number.isFinite(v)&&Math.fround(v)===v)));
}
export class PrivateRVSPSession{
 private ticket?:Ticket;private running=false;private closed=false;private generation=0;private index=0;
 private readonly py:PyodideInterfaceLike;private readonly registry:PyProxyRegistry;private readonly device:Device;private readonly resident:SelectiveResident;private descriptor:Desc|undefined;private readonly infoSnapshot:Obj;private readonly owner:string;private readonly token:string;private readonly opt:RVIOptions;readonly softwareDiagnostic:boolean;
 constructor(py:PyodideInterfaceLike,registry:PyProxyRegistry,device:Device,resident:SelectiveResident,descriptor:Desc,owner:string,token:string,opt:RVIOptions,softwareDiagnostic:boolean){this.py=py;this.registry=registry;this.device=device;this.resident=resident;this.descriptor=descriptor;this.infoSnapshot=owned({identity:descriptor.identity,reservation:descriptor.reservation}) as Obj;this.owner=owner;this.token=token;this.opt=opt;this.softwareDiagnostic=softwareDiagnostic;}
 get info(){return owned(this.infoSnapshot);}
 get counters(){return {...this.resident.counters};}
 status():Receipt{ensure(!this.closed,"closed");return sync(this.py,this.registry,(get,_convert,copy)=>copy(get("rvsp_status")(this.owner,this.token))) as Receipt;}
 beginChunk(split:"train"|"validation",offset:number,count:number):Ticket{
  check(this.opt.signal);ensure(!this.closed&&!this.running&&!this.ticket&&["train","validation"].includes(split)&&Number.isSafeInteger(offset)&&offset>=0&&Number.isSafeInteger(count)&&count>=1&&count<=CAPACITY);
  let t:Ticket;try{t=sync(this.py,this.registry,(get,_convert,copy)=>copy(get("rvsp_begin_chunk")(this.owner,this.token,split,offset,count))) as Ticket;}catch{throw new RVIError("unsupported_profile");}
  if(!t||key(t.identity)!==key(this.descriptor!.identity)||t.generation!==this.generation+1||t.index!==this.index||t.split!==split||t.offset!==offset||t.count!==count){this.close("invalid_readback");throw new RVIError("unsupported_profile");}
  this.ticket=t;this.generation=t.generation;return owned(t) as Ticket;
 }
 async runChunk(t:Ticket):Promise<SelectiveResult&{receipt:Receipt}>{
  ensure(!this.closed&&!this.running&&this.ticket&&key(t)===key(this.ticket)&&this.registry.activeProxies===0);
  this.running=true;
  try{
   const rows=this.descriptor!.split[t.split].slice(t.offset,t.offset+t.count);
   ensure(rows.length===t.count);
   const out=await this.resident.run(rows,this.opt.signal,this.opt.runTimeoutMs??30000);
   check(this.opt.signal);ensure(!this.closed&&this.registry.activeProxies===0&&this.ticket&&key(t)===key(this.ticket),"closed");
   const receipt=sync(this.py,this.registry,(get,convert,copy)=>copy(get("rvsp_finish_chunk")(this.owner,this.token,convert(t),convert({completed:true,rows:t.count})))) as Receipt;
   this.ticket=undefined;this.index++;
   ensure(receipt.scope===scopes&&receipt.generation===this.generation&&receipt.completed_chunks===this.index&&receipt.state===(receipt.completed_chunks===receipt.planned_chunks?"complete":"ready"),"invalid_readback");
   return {...out,receipt};
  }catch(err){this.close(err instanceof RVIError||err instanceof RVSPUncertain?err.reason:"invalid_readback");throw err;}
  finally{this.running=false;}
 }
 close(reason:Reason|"numerically_uncertain"="cancelled"){
  if(this.closed)return;this.closed=true;this.resident.close();try{this.device.destroy();}catch{/* lost */}
  try{if(this.ticket){const abort=["cancelled","device_lost","timeout","invalid_readback","resource_limit","numerically_uncertain"].includes(reason)?reason:"invalid_readback";try{sync(this.py,this.registry,(get,convert)=>{get("rvsp_abort")(this.owner,this.token,convert(this.ticket),abort);});}catch{/* cancellation deliberately raises */}}}
  finally{this.ticket=undefined;this.descriptor=undefined;sync(this.py,this.registry,(get)=>{get("rvsp_close")(this.owner,this.token);});}
 }
}
export async function openPrivateRVSP(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,frozen:Float32Array,snapshotOrdinal:number,opt:RVIOptions):Promise<PrivateRVSPSession>{
 // Own all entry data before any adapter/device promise can yield. The signal itself stays live.
 ensure(plain(raw));raw=owned(raw) as Obj;opt={...opt};
 check(opt.signal);
 const dedicated=Object.prototype.toString.call(globalThis)==="[object DedicatedWorkerGlobalScope]"||globalThis.constructor?.name==="DedicatedWorkerGlobalScope";
 ensure(dedicated&&globalThis.isSecureContext===true&&registry.activeProxies===0);
 ensure(frozen instanceof Float32Array&&frozen.length===323&&frozen.every(Number.isFinite)&&[0,1,2].includes(snapshotOrdinal));frozen=frozen.slice();
 const packed=new Uint8Array(frozen.byteLength),packedView=new DataView(packed.buffer),bits=new Uint32Array(frozen.buffer,frozen.byteOffset,frozen.length);
 for(let i=0;i<bits.length;i++)packedView.setUint32(4*i,bits[i],true);
 ensure(opt.capacity===CAPACITY&&Number.isSafeInteger(opt.maxBytes)&&opt.maxBytes>=1&&opt.maxBytes<=256*1024**2,"resource_limit");
 const gpu=(navigator as unknown as {gpu?:GPU}).gpu;if(!gpu)throw new RVIError("adapter_unavailable");
 const timeout=opt.initTimeoutMs??30000;ensure(Number.isFinite(timeout)&&timeout>0&&timeout<=(opt.allowSoftwareDiagnostic?75000:30000),"timeout");
 const deadline=performance.now()+timeout,adapter=await pending(gpu.requestAdapter(),opt.signal,deadline);if(!adapter)throw new RVIError("adapter_unavailable");
 const info=adapter.info,software=info?.isFallbackAdapter===true||adapter.isFallbackAdapter===true||/swiftshader|llvmpipe|software rasterizer/i.test([info?.architecture,info?.device,info?.description,info?.vendor].join(" "));
 if(software&&!opt.allowSoftwareDiagnostic)throw new RVIError("software_refused");ensure(!opt.allowSoftwareDiagnostic||software);
 const device=await pending(adapter.requestDevice(),opt.signal,deadline,d=>d.destroy()),owner=generateUuid();let token:string|undefined,resident:SelectiveResident|undefined,success=false;
 try{
  check(opt.signal);
  const result=sync(py,registry,(get,convert,copy,acquire)=>{
   // Canonical little-endian 1292-byte pack, not Python scalar conversion (which loses -0).
   const bytes=acquire(get("bytes","builtins")(convert(packed)));
   const fn=get("begin_rvsp_session");ensure(fn.callKwargs);
   const ret=fn.callKwargs!(owner,convert(raw),bytes,{snapshot_ordinal:snapshotOrdinal,mode:"mask_only",capacity:CAPACITY,max_bytes:opt.maxBytes,...limits(device.limits)});
   const t=typeof ret==="string"?ret:copy(ret);if(typeof t==="string"&&digest(t))token=t;return t;
  });
  ensure(typeof result==="string"&&digest(result)&&token===result);
  const descriptor=sync(py,registry,(get,_convert,copy)=>copy(get("rvsp_descriptor")(owner,token))) as Desc;
  validate(descriptor,owner,token!,opt,snapshotOrdinal,device.limits);
  resident=new SelectiveResident(device,prepareSelective(descriptor.model,descriptor.nominal,Float32Array.from(descriptor.physics_hi_lo.flat())),descriptor.reservation.total_bytes);
  ensure(registry.activeProxies===0);await resident.init(opt.signal,deadline-performance.now());check(opt.signal);ensure(registry.activeProxies===0);
  success=true;return new PrivateRVSPSession(py,registry,device,resident,descriptor,owner,token!,{...opt},software);
 }finally{if(!success){resident?.close();try{device.destroy();}catch{/* lost */}if(token)sync(py,registry,(get)=>{get("rvsp_close")(owner,token);});}}
}
