/**
 * Internal Python/Pyodide coordinator for the configurable product critic.
 * Caller owns actual device admission and lifetime. No worker RPC or public
 * routing is registered here; caller must close the source on every exit.
 */
import { generateUuid, isPlainObject } from "../bridge/protocol.ts";
import { RVIError, type Device } from "./optimal_webgpu_rvi_kernel.ts";
import type { BoundaryTeacher } from "./optimal_webgpu_rvi_selective_train.ts";
import { runProductViCritic, type ProductCriticDescriptor, type ProductCriticCoordinator, type ProductCriticOptions } from "./optimal_webgpu_product_vi_critic.ts";
import { runProductActorC, type ProductActorCCoordinator } from "./optimal_webgpu_product_actor_c.ts";
import { PRODUCT_VI_SHAPE as SHAPE } from "./optimal_webgpu_product_vi_layout.ts";
import type { PyodideInterfaceLike } from "./pyodide_worker.ts";
import { PyProxyRegistry, type PyProxyLike } from "./pyproxy_guard.ts";

const MODULE="control_lab.core.optimal_webgpu_product_session";
type Obj=Record<string,unknown>;
type Fn=((...args:unknown[])=>unknown)&{callKwargs?:(...args:unknown[])=>unknown};
const hash=(x:unknown)=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
function ensure(ok:unknown):asserts ok {if(!ok)throw new RVIError("invalid_readback");}
const isProxy=(x:unknown):x is PyProxyLike=>x!==null&&(typeof x==="object"||typeof x==="function")&&typeof (x as PyProxyLike).destroy==="function";
function owned(x:unknown):unknown {
  if(x===undefined||x===null)return null;
  if(typeof x==="boolean"||typeof x==="string"||typeof x==="number"&&Number.isFinite(x))return x;
  if(ArrayBuffer.isView(x)&&!(x instanceof DataView))return Array.from(x as unknown as ArrayLike<number>,owned);
  if(Array.isArray(x))return x.map(owned);
  ensure(isPlainObject(x));
  const out:Obj={};
  for(const [key,v] of Object.entries(x)){ensure(!["__proto__","constructor","prototype"].includes(key));out[key]=owned(v);}
  return out;
}
function sync<T>(py:PyodideInterfaceLike,registry:PyProxyRegistry,
  work:(get:(name:string,module?:string)=>Fn,convert:(value:unknown)=>unknown,copy:(value:unknown)=>unknown,acquire:(value:unknown)=>unknown)=>T):T {
  ensure(py.toPy&&py.pyimport&&registry.activeProxies===0);
  const held=new Set<PyProxyLike>();
  const acquire=(x:unknown)=>{if(isProxy(x)){registry.track(x,"product_vi");held.add(x);} return x;};
  const get=(name:string,module=MODULE)=>{
    const m=acquire(py.pyimport!(module)) as Obj;
    const f=acquire(m[name]);ensure(typeof f==="function");return f as Fn;
  };
  const convert=(value:unknown)=>acquire(py.toPy!(value));
  const copy=(value:unknown)=>{acquire(value);return isProxy(value)?owned(value.toJs?.({dict_converter:Object.fromEntries,create_pyproxies:false})):owned(value);};
  try{return work(get,convert,copy,acquire);}
  finally{for(const p of Array.from(held).reverse())registry.release(p);}
}
const bytes=(a:Float32Array|Uint32Array)=>new Uint8Array(a.buffer,a.byteOffset,a.byteLength);
function validationBytes(b:BoundaryTeacher){
  const n=SHAPE.train,v=SHAPE.validation;
  ensure(b.rows.length===(n+v)*24);
  const data=new Uint8Array(8*v),view=new DataView(data.buffer);
  for(let j=0;j<v;j++){
    view.setFloat32(4*j,b.rows[24*(n+j)],true);
    view.setUint32(4*(v+j),b.rows[24*(n+j)+1],true);
  }
  return data;
}

/** One source transaction, one run; keep it open only to fetch actor orders. */
export function openProductViCriticSource(py:PyodideInterfaceLike,registry:PyProxyRegistry,device:Device,
  raw:Obj,maxBytes:number,options:ProductCriticOptions & {cancelled?:()=>boolean}={}){
  if(options.signal?.aborted)throw new RVIError("cancelled");
  ensure(isPlainObject(raw)&&Number.isSafeInteger(maxBytes)&&maxBytes>0);
  const owner=generateUuid(),l=device.limits;
  const limits={max_buffer_size:l.maxBufferSize,max_storage_binding:l.maxStorageBufferBindingSize,
    max_workgroups:l.maxComputeWorkgroupsPerDimension,max_invocations:l.maxComputeInvocationsPerWorkgroup,
    max_workgroup_size_x:l.maxComputeWorkgroupSizeX,max_storage_buffers:l.maxStorageBuffersPerShaderStage};
  let token:string|undefined;
  let closed=false,started=false,completed=false,actorStarted=false;
  let criticReceipt:Obj|undefined;
  const close=()=>{
    if(closed)return;
    closed=true;
    if(token!==undefined)sync(py,registry,(get,_convert,_copy,acquire)=>{acquire(get("product_close")(owner,token));});
  };
  let desc:ProductCriticDescriptor;
  try{
    // Obtain the small opaque token first. A failed conversion of the much
    // larger descriptor can then never orphan an opened Python source.
    const opened=sync(py,registry,(get,convert,copy)=>{
      const f=get("begin_product_session");ensure(f.callKwargs);
      return copy(f.callKwargs(owner,convert(raw),{max_bytes:maxBytes,device_limits:convert(limits)}));
    });
    ensure(typeof opened==="string"&&/^[a-f0-9]{48}$/.test(opened));token=opened;
    const result=sync(py,registry,(get,_convert,copy)=>copy(get("product_descriptor")(owner,token)));
    ensure(isPlainObject(result)&&isPlainObject(result.identity)&&result.identity.token===token&&result.identity.owner===owner&&
      isPlainObject(result.inputs)&&isPlainObject(result.admission)&&isPlainObject(result.resource_plan)&&isPlainObject(result.checkpoint));
    desc={inputs:result.inputs,schedule:result.schedule??result.identity.schedule,admission:result.admission,
      reservation:result.reservation??result.resource_plan,checkpoint:result.checkpoint} as unknown as ProductCriticDescriptor;
    // Critic capability is broader than the first end-to-end actor route.
    // Reject RBC before GPU work until its explicit normalized R/B lane exists.
    if(desc.schedule.mode!=="C")throw new RVIError("unsupported_profile");
  }catch(error){close();throw error;}
  const coord:ProductCriticCoordinator<Obj>={
    beginUpdate(){return sync(py,registry,(get,_convert,copy)=>copy(get("product_begin_update")(owner,token))) as ReturnType<ProductCriticCoordinator<Obj>["beginUpdate"]>;},
    permutation(ticket,p){return sync(py,registry,(get,convert,copy)=>{
      const f=get("product_permutation");ensure(f.callKwargs);
      return copy(f.callKwargs(owner,token,convert(ticket),p.active,p.validation,{validation_unchanged:p.unchanged}));
    }) as ReturnType<ProductCriticCoordinator<Obj>["permutation"]>;},
    commit(ticket,pack,permutationHash){return sync(py,registry,(get,convert,copy,acquire)=>{
      const f=get("product_commit");ensure(f.callKwargs);
      const data=acquire(get("bytes","builtins")(convert(pack)));
      return copy(f.callKwargs(owner,token,convert(ticket),data,permutationHash,{completed:true}));
    }) as ReturnType<ProductCriticCoordinator<Obj>["commit"]>;},
    stop(ticket,boundary){return sync(py,registry,(get,convert,copy,acquire)=>{
      const data=acquire(get("bytes","builtins")(convert(validationBytes(boundary))));
      return copy(get("product_stop")(owner,token,convert(ticket),data));
    }) as ReturnType<ProductCriticCoordinator<Obj>["stop"]>;},
    finish(p,boundary,network){
      return sync(py,registry,(get,convert,copy,acquire)=>{
        const data=(array:Float32Array|Uint32Array)=>acquire(get("bytes","builtins")(convert(bytes(array))));
        const result=copy(get("product_finalize_critic")(owner,token,data(boundary.rows),data(boundary.telemetry),
          data(boundary.metadata),data(boundary.witness),convert(p),data(network)));
        ensure(isPlainObject(result)&&hash(result.source_checkpoint_digest)&&hash(result.source_network_sha256));
        return result;
      });
    },
  };
  const orderFor=(epoch:number)=>{
    ensure(!closed&&completed&&Number.isSafeInteger(epoch)&&epoch>=0&&epoch<desc.schedule.epochs);
    const result=sync(py,registry,(get,_convert,copy)=>copy(get("product_actor_order")(owner,token,epoch)));
    ensure(isPlainObject(result)&&result.epoch===epoch&&Array.isArray(result.indices)&&hash(result.digest));
    return result as ReturnType<ProductActorCCoordinator<Obj>["order"]>;
  };
  return {
    async run(){
      ensure(!closed&&!started);started=true;
      try{
        const result=await runProductViCritic(device,desc,coord,options);
        const k=result.counters.kernel as Obj,c=result.counters.critic as Obj;
        ensure(k.buffersCreated===7&&k.buffersCreated===k.buffersDestroyed&&
          c.buffersCreated===14&&c.buffersCreated===c.buffersDestroyed);
        sync(py,registry,(get,_convert,_copy,acquire)=>{acquire(get("product_confirm_source_closed")(
          owner,token,k.buffersCreated,k.buffersDestroyed,c.buffersCreated,c.buffersDestroyed));});
        criticReceipt=structuredClone(result.receipt);completed=true;return result;
      }
      catch(error){close();throw error;}
    },
    actorOrder(epoch:number){ensure(!actorStarted);return orderFor(epoch);},
    async runActorC(actorOptions:Parameters<typeof runProductActorC<Obj>>[6]={}){
      ensure(!closed&&completed&&!actorStarted&&criticReceipt&&desc.schedule.mode==="C");
      actorStarted=true;
      const actorCoord:ProductActorCCoordinator<Obj>={
        order:orderFor,
        commit(epoch,packed,orderDigest){return sync(py,registry,(get,convert,copy,acquire)=>{
          const data=acquire(get("bytes","builtins")(convert(packed)));
          const result=copy(get("product_actor_commit")(owner,token,epoch,data,orderDigest));
          ensure(isPlainObject(result)&&result.epoch===epoch&&Number.isSafeInteger(result.clock)&&hash(result.digest)&&typeof result.state==="string");
          return result as ReturnType<ProductActorCCoordinator<Obj>["commit"]>;
        });},
        finalize(){return sync(py,registry,(get,_convert,copy)=>{
          const f=get("product_finalize_actor");ensure(f.callKwargs);
          const result=copy(f.callKwargs(owner,token,{cancelled:options.cancelled??(()=>options.signal?.aborted===true)}));
          ensure(isPlainObject(result)&&isPlainObject(result.weights)&&hash(result.weights_hash)&&
            isPlainObject(result.diagnostic)&&isPlainObject(result.workspace_snapshot));return result;
        });},
      };
      try{return await runProductActorC(device,desc.inputs,desc.schedule,criticReceipt,
        desc.reservation as unknown as Parameters<typeof runProductActorC<Obj>>[4],actorCoord,
        {...actorOptions,signal:options.signal??actorOptions.signal});}
      catch(error){close();throw error;}
    },
    response(request:Obj,observations:Obj){
      ensure(!closed&&completed&&actorStarted);
      return sync(py,registry,(get,convert,copy)=>copy(get("product_webgpu_train_response")(
        owner,token,convert(request),convert(observations))));
    },
    schedule:desc.schedule,
    close,
  };
}
