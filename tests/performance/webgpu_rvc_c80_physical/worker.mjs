// Dedicated Worker, identical Q01-C80 workload; all final weights remain here.
import {trainPrivateRVAC} from "../../../web/worker/optimal_webgpu_rva_c_session.ts";
import {PyProxyRegistry} from "../../../web/worker/pyproxy_guard.ts";
import {OptimalRustDispatcher} from "../../../web/worker/optimal_rust_dispatch.ts";
import {MESHLESS_WASM_PYTHON_ADAPTER} from "../../../web/worker/meshless_wasm.ts";
const check=(x,msg)=>{if(!x)throw Error(msg);};
const emit=(kind,body={})=>postMessage({kind,...body});
let busy=false,py,registry,params={},raw,asset,ctl;
const runJSON=src=>JSON.parse(py.runPython(src));
async function boot(){
 if(py)return;
 const m=await import(new URL("pyodide/pyodide.mjs",asset).href);
 py=await m.loadPyodide({indexURL:new URL("pyodide/",asset).href});
 await py.loadPackage(["numpy","scipy",new URL("wheels/control_lab-1.0.0-py3-none-any.whl",asset).href]);
 registry=new PyProxyRegistry();
 py.globals.set("_raw",JSON.stringify(raw));
 py.runPython(`
import json, numpy as np
from dataclasses import replace
from time import perf_counter
from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.webgpu_rva_c_reference import c_diagnostic_problem
from control_lab.optimization.optimal_control.webgpu_rva_r80_reference import r80_actor_quality
from control_lab.optimization.optimal_control.webgpu_rvt_physical_reference import run_cpu_benchmark, RAW_HASH
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
raw=json.loads(_raw)
problem=MeshlessProblem.from_dict(raw)
d=c_diagnostic_problem(problem,"C")
d=replace(d,actor_loss=replace(d.actor_loss,pretrain=replace(d.actor_loss.pretrain,epochs=80)))
`);
}
async function cpu(engine){
 let dispatcher,bridge;
 try{
  if(engine==="rust"){
   dispatcher=new OptimalRustDispatcher({wasmUrl:new URL("wasm/optimal_control_rust.wasm",asset).href,forceWasm:true});
   bridge=await dispatcher.openMeshlessBridge({taskId:"c80-physical",signal:ctl.signal,forceWasm:true},true,false);
   check(bridge,"rust_bridge");
   py.globals.set("_cl_meshless_bridge",bridge);
   const x=py.runPython(MESHLESS_WASM_PYTHON_ADAPTER);x?.destroy?.();
  }
  py.globals.set("_engine",engine==="rust"?"rust_wasm":"python");
  py.globals.set("_progress",(stage,n)=>emit("progress",{engine,stage,n}));
  const begin=performance.now();
  const r=runJSON(`
cpu=run_cpu_benchmark(raw,RAW_HASH,engine=_engine,rust_kernels=_cl_meshless_kernels if _engine=="rust_wasm" else None,progress=lambda e:_progress("critic",e["completed"]))
p=cpu["params"]
w={"weights":p[::2],"biases":p[1::2]}
at=perf_counter()
a=train_harmonic_vi(d,critic_weights=w,engine=_engine,rust_kernels=_cl_meshless_kernels if _engine=="rust_wasm" else None)
actor_seconds=perf_counter()-at
assert a["status"]=="completed" and len(a["history"])==80
report=a["engine_report"]
assert report["fallback_reason"] is None
json.dumps({"critic":cpu["receipt"]["engine_report"],"critic_seconds":cpu["receipt"]["train_wall_seconds"],"actor_seconds":actor_seconds,"actor":report,"params":[v for pair in zip(a["actor"]["weights"],a["actor"]["biases"],strict=True) for v in pair]},allow_nan=False)
`);
  params[engine]=r.params;delete r.params;
  const trace=bridge?{critic:bridge.counts("critic"),actor:bridge.counts("actor"),runtime:dispatcher.getRuntime().getOperationCounts()}:null;
  if(engine==="rust")check(trace.critic.bridge_greedy_calls>0&&r.critic.executed_in_rust===true,"rust_execution");
  return {...r,train_ms:performance.now()-begin,trace,cleanup:true};
 }finally{
  bridge?.close();
  for(const k of ["_cl_meshless_bridge","_cl_meshless_kernels","_progress","cpu","a","p","w","report","at","actor_seconds"])if(py.globals.has(k))py.globals.delete(k);
 }
}
async function gpu(){
 const begin=performance.now();
 const r=await trainPrivateRVAC(py,registry,raw,{capacity:256,maxBytes:96*1024**2,mode:"C",epochs:80,audit:false,physicalBenchmark:true,initTimeoutMs:30000,runTimeoutMs:30000,signal:ctl.signal,
  onCriticProgress:p=>{if(p.updates>0&&p.batches===0)emit("progress",{engine:"webgpu",stage:"critic",n:p.updates});},
  onActorProgress:p=>{if(p.epoch%5===0)emit("progress",{engine:"webgpu",stage:"actor",n:p.epoch});}});
 const train_ms=performance.now()-begin;
 check(r.status==="complete",r.reason||"gpu_failure");
 check(r.adapterEvidence?.classification==="hardware_candidate"&&!r.softwareDiagnostic&&r.cleanup&&registry.activeProxies===0,"hardware_route");
 check(py.runPython("sum(len(__import__(m,fromlist=['_sessions'])._sessions) for m in ('control_lab.core.optimal_webgpu_rva_c_session','control_lab.core.optimal_webgpu_rvi_selective_train_session'))")===0,"cleanup");
 check(r.critic.completed===40&&r.critic.checkpoint.clock===960&&r.actorStatus.committed===80&&r.actorStatus.trained_epochs===80,"workload");
 const c=r.counters.actor;
 check(c.batches===1920&&c.updates+c.skipped===1920&&c.checkpointReads===80&&c.auditReads===0&&c.teacherTransferred===true&&c.teacherUploads===0,"resident_actor");
 check(r.counters.critic.trainer.dispatches>0&&r.counters.handoff.teacherTransfers===1,"resident_critic");
 const bytes=Uint8Array.from(r.actor.network);
 check(bytes.length===4056,"network");
 const sha=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),v=>v.toString(16).padStart(2,"0")).join("");
 check(sha===r.actor.checkpoint.network_sha256,"network_hash");
 const v=Array.from(new Float32Array(bytes.buffer));check(v.every(Number.isFinite),"network_finite");
 // Keep raw weights in Worker, evaluate with the same independent Python battery.
 py.globals.set("_v",JSON.stringify(v));
 params.webgpu=runJSON(`v=np.asarray(json.loads(_v),dtype="<f4")
shapes=[(6,14),(14,),(14,14),(14,),(14,2),(2,)]
offsets=np.cumsum([0,*[int(np.prod(s)) for s in shapes]])
json.dumps([v[offsets[i]:offsets[i+1]].reshape(s).tolist() for i,s in enumerate(shapes)],allow_nan=False)`);
 py.globals.delete("_v");
 return {train_ms,adapter:r.adapterEvidence,critic:r.counters.critic.trainer,actor:c,handoff:r.counters.handoff,cleanup:true};
}
async function quality(){
 py.globals.set("_params",JSON.stringify(params));
 return runJSON(`
p={k:tuple(np.asarray(v,dtype="<f8") for v in a) for k,a in json.loads(_params).items()}
q={k:r80_actor_quality(problem,{"fp64":p["python"],"candidate":p[k]}) for k in ("rust","webgpu") if k in p}
json.dumps(q,allow_nan=False)
`);
}
onmessage=async e=>{
 if(e.data.kind==="cancel"){ctl?.abort();return;}
 if(busy)return;busy=true;ctl=new AbortController();
 try{
  if(!raw){raw=e.data.raw;asset=e.data.asset;}
  const t=performance.now();await boot();const bootstrap_ms=performance.now()-t;
  if(e.data.kind==="quality"){emit("quality",{quality:await quality()});return;}
  const engine=e.data.engine;check(["python","rust","webgpu"].includes(engine),"engine");
  const r=engine==="webgpu"?await gpu():await cpu(engine);
  emit("complete",{engine,success:true,bootstrap_ms,...r});
 }catch(err){emit("failed",{engine:e.data.engine,reason:String(err?.message||"failure").slice(0,96)});}
 finally{busy=false;}
};
