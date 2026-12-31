// One real dedicated software WebGPU Worker, no per-minibatch traces or replay.
import {trainPrivateRVAC} from "../../../web/worker/optimal_webgpu_rva_c_session.ts";
import {PyProxyRegistry} from "../../../web/worker/pyproxy_guard.ts";

const check=(x,label)=>{if(!x)throw Error(label);};
const counts={score_lanes:0,adam:0,actor_c_score:0,actor_shared_score:0,actor_rb_forward:0,actor_rb_r_vjp:0,actor_rb_b_vjp:0,actor_adam:0,actor_c_pack:0};
const entries=new WeakMap(), passes=new WeakMap();
let devices=0,destroyed=0,errors=0,packMaps=0,lastNetwork=null;
const restore=[];
function wrap(klass,method,fn){
 const proto=globalThis[klass]?.prototype,orig=proto?.[method];
 check(typeof orig==="function","native_api");
 proto[method]=function(...args){return fn.call(this,orig,args);};
 restore.push(()=>{proto[method]=orig;});
}
const call=(orig,self,args)=>Reflect.apply(orig,self,args);
function observe(){
 wrap("GPUAdapter","requestDevice",async function(orig,args){
  const dev=await call(orig,this,args);devices++;
  dev.addEventListener("uncapturederror",()=>errors++);return dev;
 });
 wrap("GPUDevice","destroy",function(orig,args){destroyed++;return call(orig,this,args);});
 wrap("GPUDevice","createComputePipelineAsync",async function(orig,args){
  const pipe=await call(orig,this,args);entries.set(pipe,args[0].compute.entryPoint);return pipe;
 });
 wrap("GPUComputePassEncoder","setPipeline",function(orig,args){
  passes.set(this,entries.get(args[0]));return call(orig,this,args);
 });
 wrap("GPUComputePassEncoder","dispatchWorkgroups",function(orig,args){
  const result=call(orig,this,args),entry=passes.get(this);
  if(Object.hasOwn(counts,entry))counts[entry]++;
  return result;
 });
 // The resident C pack is uniquely 9688 bytes. Retain only its latest network
 // prefix, independently of the Python export. Data never enter the receipt.
 wrap("GPUBuffer","getMappedRange",function(orig,args){
  const result=call(orig,this,args);
  if(result.byteLength===9688){packMaps++;lastNetwork=new Uint8Array(result.slice(0,4056));}
  return result;
 });
}
async function sha(bytes){return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),v=>v.toString(16).padStart(2,"0")).join("");}
let started=false,stage="bootstrap";
self.addEventListener("unhandledrejection",()=>errors++);
self.addEventListener("message",async e=>{
 if(started)return;started=true;
 try{
  const profile=e.data;check(profile==="C"||profile==="RBC","invocation");
  check(isSecureContext && (self.constructor?.name==="DedicatedWorkerGlobalScope"||Object.prototype.toString.call(self)==="[object DedicatedWorkerGlobalScope]"),"dedicated");
  observe();
  stage="load";
  const {loadPyodide}=await import("/dist/pyodide/pyodide.mjs");
  const py=await loadPyodide({indexURL:"/dist/pyodide/"});
  await py.loadPackage(["numpy","scipy","/dist/wheels/control_lab-1.0.0-py3-none-any.whl"]);
  const raw=await fetch("/fixture.json").then(r=>{check(r.ok,"fixture");return r.json();});
  const registry=new PyProxyRegistry();
  stage="train";
  const result=await trainPrivateRVAC(py,registry,raw,{
   capacity:256,maxBytes:96*1024**2,mode:profile,epochs:80,audit:false,
   allowSoftwareDiagnostic:true,initTimeoutMs:75000,runTimeoutMs:30000,diagnostic:true,
   onActorProgress:p=>{if(p.epoch%10===0)self.postMessage({kind:"progress",epoch:p.epoch});}
  });
  if(result.status!=="complete"){
   self.postMessage({kind:"complete",success:false,stage:"train",
    reason:["adapter_unavailable","software_refused","timeout","cancelled","device_lost","numerically_uncertain","invalid_readback","unsupported_profile","compute_failed","resource_limit","closed"].includes(result.reason)?result.reason:"other",
    completed:result.actorStatus?.committed??0});return;
  }
  stage="final";
  const bytes=Uint8Array.from(result.actor.network);
  check(lastNetwork?.length===4056&&bytes.length===4056&&lastNetwork.every((v,i)=>v===bytes[i]),"last_native_network");
  const hash=await sha(bytes);
  check(hash===result.actor.checkpoint.network_sha256,"checkpoint");
  const remaining=py.runPython("sum(len(__import__(m,fromlist=['_sessions'])._sessions) for m in ('control_lab.core.optimal_webgpu_rva_c_session','control_lab.core.optimal_webgpu_rvi_selective_train_session'))");
  self.postMessage({
   kind:"complete",success:true,profile,software:result.softwareDiagnostic,cleanup:result.cleanup,
   sourceUpdates:result.critic.completed,sourceClock:result.critic.checkpoint.clock,
   epochs:result.actorStatus.committed,trainedEpochs:result.actorStatus.trained_epochs,
   actorClock:result.actor.checkpoint.clock,route:"trainPrivateRVAC",fallback:false,
   actor:result.counters.actor,critic:result.counters.critic.trainer,handoff:result.counters.handoff,
   native:{devices,destroyed,errors,packMaps,...counts},proxies:registry.activeProxies,remaining,
   networkSha:hash,network:Array.from(bytes)
  });
 }catch{self.postMessage({kind:"complete",success:false,stage,reason:"gate_failure"});}
 finally{for(const fn of restore.reverse())fn();}
});
