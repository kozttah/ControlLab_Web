/* Private dedicated benchmark Worker. All numeric model/parameter data stay in this Worker. */
import {openPhysicalRVT} from "./physical_session.js";
import {openPrivateRVT} from "./session.js";
import {PyProxyRegistry} from "./registry.js";
import {OptimalRustDispatcher,MESHLESS_WASM_PYTHON_ADAPTER} from "./rust.js";
import {createVerifier} from "./native_verifier.mjs";
import {events,install,setRegistry,readStats,isSoftware} from "./native_hooks.mjs";
import {splitLeanTrace,verifyLeanTotals} from "./native_observer.mjs";
const CAP=96*1024**2;
const check=(condition,label)=>{if(!condition)throw Error(label);};
const now=()=>performance.now();
const hash=async v=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(JSON.stringify(v)))),x=>x.toString(16).padStart(2,"0")).join("");
const safeReason=e=>["software_refused","adapter_unavailable","unsupported_profile","resource_limit","RESOURCE_LIMIT","cancelled","timeout","device_lost","invalid_readback","numerically_uncertain","closed"].includes(e?.reason)?e.reason:"gate_failure";
let ctl=null,busy=false,py=null,registry=null,fixture=null,params=null,bootstrapMs=null;
function emit(type,data={}){self.postMessage({type,...data});}
async function boot(){
 if(py)return;
 const s=now();
 const mod=await import("/dist/pyodide/pyodide.mjs");
 py=await mod.loadPyodide({indexURL:"/dist/pyodide/"});
 await py.loadPackage(["numpy","scipy","/dist/wheels/control_lab-1.0.0-py3-none-any.whl"]);
 registry=new PyProxyRegistry();setRegistry(registry);
 bootstrapMs=now()-s;
}
function pythonValue(name,v){py.globals.set(name,JSON.stringify(v));}
function runJSON(source){const result=py.runPython(source);check(typeof result==="string","Python JSON");return JSON.parse(result);}
function cleanRegistry(){return registry.activeProxies===0&&py.runPython("len(__import__('control_lab.core.optimal_webgpu_rvi_selective_train_session',fromlist=['_sessions'])._sessions)")==0;}
const publicKeys=["raw_hash","typed_hash","split_hash","snapshot_hash","physical_hash","represented_hash","hi_lo_hash","residual_hash","profile","seed","updates"];
function identityOf(s){return Object.fromEntries(publicKeys.map(k=>[k,s.info.identity[k]]));}
function identityMatches(actual,want){check(publicKeys.every(k=>actual[k]===want[k]),"fixture identity");}
function checkClosed(){const stats=readStats();check(cleanRegistry()&&stats.errors===0&&stats.liveProxyAtNative===0,"native cleanup");return stats;}
let observerInstalled=false;
function prepareObserver(){check(!observerInstalled,"new Worker per arm");install();observerInstalled=true;}
function nativeCounts(c,n){
 check(c.kernel.buffersCreated===7&&c.kernel.buffersDestroyed===7&&c.trainer.buffersCreated===14&&c.trainer.buffersDestroyed===14&&c.kernel.allocatedBytes+c.trainer.allocatedBytes===n.allocatedBytes&&c.kernel.pipelineCreates+c.trainer.pipelineCreates===10,"lifecycle counters");
 for(const k of ["teacherChunks","teacherDispatches","witnessDispatches","validatorDispatches","minibatches","progressPackets","progressBytes","checkpointReads","checkpointBytes","diagnosticReads","diagnosticBytes","witnessDiagnosticReads","witnessDiagnosticBytes","maps","copies","copyBytes","submits","teacherRetentions","frozenCopies"])check(c.trainer[k]===n[k],"native counters");
 check(c.trainer.dispatches===n.dispatch&&c.trainer.writes+2===n.writes&&c.trainer.uploadBytes+c.kernel.uploadBytes===n.uploadBytes,"transport counters");
}
async function gpuWork(fx,softwareSmoke=false,openingOnly=false){
 if(!navigator.gpu)throw {reason:"adapter_unavailable"};
 prepareObserver();
 const begin=now();let session=null,adapter=null,result=null,setupMs=0,trainMs=0,observerMs=0,cleanupMs=0,native=null,lastClock=0,origins=0,candidates=0;
 try{
  const options={capacity:256,maxBytes:softwareSmoke?64*1024**2:CAP,signal:ctl.signal,initTimeoutMs:softwareSmoke?75000:30000,runTimeoutMs:30000};
  if(softwareSmoke)session=await openPrivateRVT(py,registry,fx.raw,{...options,allowSoftwareDiagnostic:true});
  else {const opened=await openPhysicalRVT(py,registry,fx.raw,{...options,physicalBenchmark:true});session=opened.session;adapter=opened.adapterEvidence;}
  setupMs=now()-begin;
  const identity=identityOf(session);identityMatches(identity,fx.identity);
  check(session.softwareDiagnostic===softwareSmoke&&session.info.reservation.total_bytes===fx.reserve,"route");
  if(openingOnly){
   const start=now();session.close();cleanupMs=now()-start;
   checkClosed();const n=events.filter(e=>e[0]==="new").length,d=events.filter(e=>e[0]==="destroy").length;
   check(n===21&&d===n&&events.filter(e=>e[0]==="device_destroy").length===1&&events.every(e=>e[0]!=="dispatch"),"initial cleanup");
   return {stage:"opening_only",success:true,adapter,setupMs,cleanupMs,buffers:n,closed:true,identity};
  }
  const verifier=createVerifier(fx.graph,fx.updates,false);
  let ordinal=0,progress=Object.create(null),checkedClock=0;
  const teacherCounts=[],teacherActive=[];
  const blocks=[];
  const t0=now();
  for(let b=0;b<fx.updates/2;b++){
   const guard=setTimeout(()=>ctl.abort(),285000);
   try{
    result=await session.trainBlock({onProgress:p=>{
      check(p.error===0&&p.unresolved===0&&Number.isFinite(p.loss),"actual progress");
      const final=p.updates===fx.updates;
      if(p.batches===0&&p.processed===(final?1536:1632)&&p.clock===p.updates*24){
       check(!progress[p.updates]&&Number.isSafeInteger(p.active),"unique teacher completion");
       if(!softwareSmoke)check(p.active===1534&&p.validation===(final?0:96),"Q01 actual active masks");
       progress[p.updates]={active:p.active,initial:p.initial,descent:p.descent,processed:p.processed,validation:p.validation,clock:p.clock};
      }
    }});
   } finally {clearTimeout(guard);}
   check(result.status===(b+1===fx.updates/2?"complete":"continue")&&result.reason===null&&result.stopReason==="updates"&&result.completed===2*(b+1)&&result.checkpoint.clock===24*result.completed,"complete block");
   const verifiedAt=now(),final=b+1===fx.updates/2;
   const parts=splitLeanTrace(events,2,final);
   for(const t of parts){
     const p=progress[ordinal];check(p&&p.clock===checkedClock,"actual final teacher counters");
     const full=ordinal<fx.updates;
     verifier.verify(t,{ordinal,kind:full?"update":"final",progress:p});
     teacherCounts.push(p.initial+p.descent);teacherActive.push(p.active);origins+=p.processed;candidates+=p.initial+p.descent; checkedClock+=full?Math.ceil(p.active/64):0;
     delete progress[ordinal++];
   }
   events.length=0;observerMs+=now()-verifiedAt;
   blocks.push({ordinal:b,completed:result.completed,clock:result.checkpoint.clock});
   emit("progress",{stage:"training",completed:result.completed,total:fx.updates});
  }
  trainMs=now()-t0;
  const cp=result.checkpoint;
  check(ordinal===fx.updates+1&&checkedClock===cp.clock&&Object.keys(progress).length===0,"final teacher");
  lastClock=cp.clock;
  const tclose=now();session.close();cleanupMs=now()-tclose;native=verifier.close(events);
  verifyLeanTotals(native,fx.updates);nativeCounts(session.counters,native);checkClosed();
  check(origins===fx.origins&&candidates===fx.candidates,"actual exact candidates");
  const coreMs=now()-begin;
  const numeric={params:cp.params,moments:cp.moments,variances:cp.variances,history:cp.history.map(({prior,...e})=>e)};
  const numericHashes=Object.fromEntries(await Promise.all(Object.entries(numeric).map(async ([k,v])=>[k,await hash(v)])));
  params=cp.params;
  return {stage:softwareSmoke?"software_smoke":"trained",success:true,software:softwareSmoke,adapter,identity,
    train:{actual_updates:fx.updates,clock:lastClock,origins,candidates,stops:"updates",native,blocks,teacher_counts:teacherCounts,teacher_active:teacherActive,numeric_hashes:numericHashes},
    times:{setup_ms:setupMs,train_ms:trainMs,observer_verify_ms:observerMs,cleanup_ms:cleanupMs,core_ms:coreMs},
    cleanup:true};
 }finally{session?.close();}
}
async function cpuWork(fx,engine){
 const start=now();let bridge,dispatcher,kernelMap,train=null;
 try{
  if(engine==="rust"){
    dispatcher=new OptimalRustDispatcher({wasmUrl:"/dist/wasm/optimal_control_rust.wasm",forceWasm:true});
    bridge=await dispatcher.openMeshlessBridge({taskId:"rvtphys-private",signal:ctl.signal,forceWasm:true},true,false);
    check(bridge,"Rust bridge unavailable");
    py.globals.set("_cl_meshless_bridge",bridge);
    kernelMap=py.runPython(MESHLESS_WASM_PYTHON_ADAPTER);kernelMap?.destroy?.();kernelMap=null;
  }
  pythonValue("_rvt_raw",fx.raw);py.globals.set("_rvt_hash",fx.identity.raw_hash);
  // The F6 output is produced by the stock production algorithm. Parameters
  // are retained only for the subsequent external diagnostic, not sent to UI.
  py.globals.set("_rvt_progress",(completed,total)=>emit("progress",{stage:"training",completed,total}));
  py.globals.set("_rvt_cancelled",()=>Boolean(ctl.signal.aborted||(interrupt&&Atomics.load(interrupt,0)===1)));
  const setupMs=now()-start,t=now();
  const code=engine==="rust"?"rust_wasm":"python";
  const result=runJSON(`
import json
from control_lab.optimization.optimal_control.webgpu_rvt_physical_reference import run_cpu_benchmark
_rvt_answer=run_cpu_benchmark(json.loads(_rvt_raw),_rvt_hash,engine="${code}"${engine==="rust"?",rust_kernels=_cl_meshless_kernels":""},cancelled=_rvt_cancelled,progress=lambda e:_rvt_progress(e["completed"],e["total"]))
json.dumps(_rvt_answer,allow_nan=False)
`);
  train=now()-t;
  const bridgeTrace=bridge?bridge.counts("critic"):null;
  const runtime=dispatcher?dispatcher.getRuntime().getOperationCounts():null;
  if(bridge)check(bridgeTrace.bridge_greedy_calls>0&&bridgeTrace.bridge_retained_rk4_rows>0&&bridgeTrace.bridge_retained_vjp_rows>0&&runtime.wasm_vi_batches>0&&runtime.wasm_actor_vjp_calls>0&&Object.keys(bridge.counts("actor")).length===0,"actual Rust teacher");
  params=result.params;
  const c=now();bridge?.close();bridge=null;
  for(const k of ["_rvt_raw","_rvt_hash","_rvt_answer","_rvt_cancelled","_rvt_progress","_cl_meshless_bridge","_cl_meshless_kernels"])if(py.globals.has(k))py.globals.delete(k);
  return {stage:"trained",success:true,engine,software:false,train:result.receipt,bridge_trace:bridgeTrace,runtime_counts:runtime,times:{setup_ms:setupMs,train_ms:train,observer_verify_ms:0,cleanup_ms:now()-c,core_ms:now()-start},cleanup:cleanRegistry()};
 }finally{kernelMap?.destroy?.();bridge?.close();}
}
let interrupt=null;
self.onmessage=async e=>{
 const m=e.data;
 if(m?.type==="cancel"){ctl?.abort();return;}
 if(busy)return;
 busy=true;ctl=new AbortController();
 try {
  check(isSecureContext&&Object.prototype.toString.call(self)==="[object DedicatedWorkerGlobalScope]","secure Worker");
  if(m.type==="start"){
   interrupt=m.interrupt?new Int32Array(m.interrupt):null;fixture=m.fixture;
   check(["python","rust","webgpu","software_smoke","opening"].includes(m.engine),"engine roster");
   emit("progress",{stage:"bootstrap",completed:0,total:1});await boot();
   let result;
   if(m.engine==="software_smoke")result=await gpuWork(fixture,true,false);
   else if(m.engine==="webgpu"||m.engine==="opening")result=await gpuWork(fixture,false,m.engine==="opening");
   else result=await cpuWork(fixture,m.engine);
   emit("complete",{result:{...result,bootstrap_ms:bootstrapMs},params_available:params!==null});
  }else if(m.type==="retrieve"){
   // Private same-origin structured-clone broker between per-arm Worker and
   // quality Worker, never part of receipt/export. Driver drops immediately.
   check(params!==null,"no trained snapshot");emit("snapshot",{params});params=null;
  }else if(m.type==="quality"){
   const begin=now();await boot();
   pythonValue("_rvt_raw",m.fixture.raw);py.globals.set("_rvt_hash",m.fixture.identity.raw_hash);
   pythonValue("_rvt_arms",m.params);const q=runJSON(`
import json
from control_lab.optimization.optimal_control.webgpu_rvt_physical_reference import evaluate_cpu_benchmark_quality
import numpy as np
_rvt_packs=json.loads(_rvt_arms)
if "rust" in _rvt_packs: _rvt_packs["rust_wasm"]=_rvt_packs.pop("rust")
_rvt_qa={name:evaluate_cpu_benchmark_quality(json.loads(_rvt_raw),_rvt_hash,{"python":_rvt_packs["python"],name:_rvt_packs[name]},candidate_name=name) for name in ("rust_wasm","webgpu") if name in _rvt_packs}
_rvt_a=[np.asarray(a,dtype=np.float64) for a in _rvt_packs["python"]]
_rvt_b=[np.asarray(a,dtype=np.float64) for a in _rvt_packs["rust_wasm"]] if "rust_wasm" in _rvt_packs else None
_rvt_qa["fp64_parity"]={"allclose":bool(all(np.allclose(a,b,atol=1e-10,rtol=1e-8) for a,b in zip(_rvt_a,_rvt_b,strict=True))),"max_abs":max(float(np.max(np.abs(a-b))) for a,b in zip(_rvt_a,_rvt_b,strict=True))} if _rvt_b is not None else None
json.dumps(_rvt_qa,allow_nan=False)
`);
   py.globals.delete("_rvt_raw");py.globals.delete("_rvt_hash");py.globals.delete("_rvt_arms");for(const k of ["_rvt_packs","_rvt_a","_rvt_b","_rvt_qa"])py.globals.delete(k);
   emit("quality",{quality:q,wall_ms:now()-begin,cleanup:cleanRegistry()});
  }else throw Error("message type");
 }catch(error){emit("failed",{reason:safeReason(error),gate:"private_benchmark"});}
 finally{busy=false;}
};
