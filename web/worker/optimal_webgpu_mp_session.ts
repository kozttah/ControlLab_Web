/** Private internal worker bridge for MP02. No public RPC registration. */
import { MPGpu, type MPReason } from "./optimal_webgpu_mp_kernel.ts";
import type {PyodideInterfaceLike} from "./pyodide_worker.ts";
import {PyProxyRegistry,type PyProxyLike} from "./pyproxy_guard.ts";
import {ControlLabBridgeError,generateUuid,isPlainObject} from "../bridge/protocol.ts";
type Fn=((...args:unknown[])=>unknown)&{callKwargs?:(...args:unknown[])=>unknown};
function proxy(value:unknown): value is PyProxyLike {
 return value!==null&&(typeof value==="object"||typeof value==="function")&&typeof (value as PyProxyLike).destroy==="function";
}
function owned(v:unknown):unknown{
 if(v===undefined)return null;
 if(v===null||typeof v==="string"||typeof v==="boolean"||(typeof v==="number"&&Number.isFinite(v)))return v;
 if(ArrayBuffer.isView(v)&&!(v instanceof DataView))return Array.from(v as unknown as ArrayLike<number>);
 if(Array.isArray(v))return v.map(owned);
 if(isPlainObject(v)){const result:Record<string,unknown>={};for(const [k,a] of Object.entries(v)){if(k==="__proto__"||k==="constructor"||k==="prototype")throw Error("key");result[k]=owned(a);}return result;}
 throw Error("non-owned Python output");
}
export interface MPOptions{signal?:AbortSignal;maxBytes?:number;timeoutMs?:number;onProgress?:(entry:unknown)=>void}
type Ticket={generation:number;group_digest:string;critic_hash:string;session:string;version:string;block:number;stage:string};
type Ledger={generation:number;group_digest:string;critic_hash:string;rows:number;submitted:boolean;readback:boolean;reason:MPReason|null};
export async function runPrivateMP(py:PyodideInterfaceLike,registry:PyProxyRegistry,problem:Record<string,unknown>,opt:MPOptions={}){
 const signal=opt.signal??new AbortController().signal;const maxBytes=opt.maxBytes??64*1024**2;
 if(!Number.isSafeInteger(maxBytes)||maxBytes<1||maxBytes>256*1024**2)throw new ControlLabBridgeError("VALIDATION_ERROR","Limite privado MP inválido.");
 const timeoutMs=opt.timeoutMs??10000;
 if(!Number.isFinite(timeoutMs)||timeoutMs<=0||timeoutMs>120000)throw new ControlLabBridgeError("VALIDATION_ERROR","Prazo privado MP inválido.");
 const check=()=>{if(signal.aborted)throw new ControlLabBridgeError("CANCELLED","Treino MP cancelado.");};
 const gpu=new MPGpu();const owner=generateUuid();let token:string|undefined;let hostMs=0;let lastGeneration=0;const tickets:Ledger[]=[];const start=performance.now();
 function synchronous<T>(action:(get:(name:string,module?:string)=>Fn,convert:(v:unknown)=>unknown,copy:(v:unknown)=>unknown)=>T):T{
   const before=performance.now();const held:PyProxyLike[]=[];
   const acquire=(v:unknown)=>{if(proxy(v)){registry.track(v,"private_mp");held.push(v);}return v;};
   const convert=(v:unknown)=>{if(!py.toPy)throw Error("toPy");return acquire(py.toPy(v));};
   const get=(name:string,module="control_lab.core.optimal_webgpu_mp_session")=>{
     if(!py.pyimport)throw Error("pyimport");const mod=acquire(py.pyimport(module)) as Record<string,unknown>;
     const fn=acquire(mod[name]);if(typeof fn!=="function")throw Error("entrypoint");return fn as Fn;
   };
   const copy=(v:unknown)=>{acquire(v);return owned(proxy(v)?v.toJs?.({dict_converter:Object.fromEntries,create_pyproxies:false}):v);};
   try{return action(get,convert,copy);}
   finally{for(const p of held.reverse())registry.release(p);hostMs+=performance.now()-before;}
 }
 try{
  check();
  // callback builds a detached JS value; never retains borrowed Python arguments.
  const progress=(v:unknown)=>{if(signal.aborted)return;try{opt.onProgress?.(owned(proxy(v)?v.toJs?.({dict_converter:Object.fromEntries,create_pyproxies:false}):v));}catch{/* observer only */}};
  token=synchronous((get,convert,copy)=>copy(get("begin_mp_vi")(owner,convert(problem),maxBytes,progress,()=>signal.aborted))) as string;
  if(typeof token!=="string")throw Error("session");
  let stage=synchronous((get,_convert,copy)=>copy(get("next_mp_vi")(owner,token))) as Record<string,unknown>;
  while(stage.status==="group"){
   check();if(registry.activeProxies!==0)throw Error("live MP proxy");
   const ticket=stage.ticket as Ticket;
   if(!isPlainObject(ticket)||ticket.session!==token||!Number.isSafeInteger(ticket.generation)||ticket.generation!==lastGeneration+1||typeof ticket.group_digest!=="string"||!/^[0-9a-f]{64}$/.test(ticket.group_digest)||typeof ticket.critic_hash!=="string"||!/^[0-9a-f]{64}$/.test(ticket.critic_hash))throw Error("identity");
   lastGeneration=ticket.generation;
   if(tickets.length>=100000||tickets.length*512>maxBytes/4)throw new ControlLabBridgeError("RESOURCE_LIMIT","Limite de recibos MP atingido.");
   let reason=(stage.required_fallback??"unsupported_profile") as MPReason;let observation:Float32Array|null=null;let submitted=false,readback=false,rows=0;
   if(stage.descriptor!==null&&isPlainObject(stage.descriptor)){
      const shape=stage.observation_shape;
      if(!Array.isArray(shape)||shape.length!==2||!Number.isSafeInteger(shape[0])||!Number.isSafeInteger(shape[1])||shape[0]<=0||shape[1]<=0)throw Error("shape");
      rows=shape[0];
      if(typeof stage.estimated_transport_bytes!=="number"||stage.estimated_transport_bytes>maxBytes)reason="resource_limit";
      else{
        const r=await gpu.run(stage.descriptor as Parameters<MPGpu["run"]>[0],signal,maxBytes,timeoutMs);
        reason=r.reason!;observation=r.observation;submitted=r.submitted;readback=r.readback;
        if(observation!==null&&observation.length!==rows*shape[1]){observation=null;reason="invalid_readback";readback=false;}
      }
   }
   check();
   tickets.push({generation:ticket.generation,group_digest:ticket.group_digest,critic_hash:ticket.critic_hash,rows,submitted,readback,reason:observation?null:reason});
   stage=synchronous((get,convert,copy)=>{
     // F1 accepts ndarray f32[n,8+nx], not a JS or Python nested-list impostor.
     const input=observation?Array.from({length:rows},(_,r)=>Array.from(observation!.subarray(r*(observation!.length/rows),(r+1)*(observation!.length/rows)))):null;
     let array:unknown=null;
     if(input){
       const fn=get("ascontiguousarray","numpy");
       if(!fn.callKwargs)throw Error("NumPy bridge");
       array=fn.callKwargs(convert(input),{dtype:"float32"});
       if(!proxy(array))throw Error("numpy array");
       registry.track(array,"mp_observation");
     }
     try{
       const fn=get("resume_mp_vi");
       if(!fn.callKwargs)throw Error("resume");
       return copy(fn.callKwargs(owner,token,convert(ticket),array,{reason:observation?null:reason,submitted,readback}));
     }finally{if(proxy(array))registry.release(array);}
   }) as Record<string,unknown>;
  }
  check();if(stage.status!=="done"||registry.activeProxies!==0)throw Error("incomplete MP");
  return {...stage,native:{...gpu.counters,hostMs,elapsedMs:performance.now()-start,tickets}};
 }finally{
  gpu.close();
  try{if(token)synchronous((get)=>{get("close_mp_vi")(owner,token);});}finally{registry.destroyAll();}
 }
}
