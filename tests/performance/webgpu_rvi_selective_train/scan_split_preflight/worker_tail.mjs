// Separate scan split preflight tail; A1's worker prelude/body prefix and numerical modules are unmodified.
const phases=[], moduleLabels=["vjp","score","reduce","pack_witness","validate_meta_rows","scan","regression","adam","pack"], pipelineLabels=["score_lanes","reduce_initial","reduce_final","selected_vjp","pack_witness","validate_meta_rows","scan","regression","adam","pack"];
const moduleIdentity=new WeakMap();let startTime=null,finished=false,moduleOrdinal=0,pipelineOrdinal=0,allocated=0;
function phase(name,state){if(startTime===null||finished)return;check(phases.length<96,"init phase bound");const elapsed=Math.ceil(performance.now()-startTime);const r={name,state,ms:Math.min(75000,Math.max(0,elapsed)),overDeadline:elapsed>75000};phases.push(r);self.postMessage({kind:"phase",seq:phases.length,...r});}
function around(klass,name,identify,asyncCall=false){wrap(klass,name,function(o,args){if(startTime===null||finished)return originalCall(o,this,args);const label=identify.call(this,args);if(label===null)return originalCall(o,this,args);phase(label,"start");try{const result=originalCall(o,this,args);if(asyncCall)return Promise.resolve(result).then(v=>{phase(label,"end");return v;},e=>{phase(label,"error");throw e;});phase(label,"end");return result;}catch(e){phase(label,"error");throw e;}});}
function initHooks(){
 around("GPU","requestAdapter",()=>"adapter",true);
 around("GPUAdapter","requestDevice",()=>"device",true);
 around("GPUDevice","createBuffer",()=>++allocated===1?"first_buffer":allocated===21?"last_buffer":null);
 wrap("GPUDevice","createShaderModule",function(o,args){if(startTime===null||finished)return originalCall(o,this,args);const label=moduleLabels[moduleOrdinal++];check(label!==undefined,"module roster");phase("module_"+label,"start");try{const m=originalCall(o,this,args);moduleIdentity.set(m,label);phase("module_"+label,"end");return m;}catch(e){phase("module_"+label,"error");throw e;}});
 around("GPUShaderModule","getCompilationInfo",function(){const label=moduleIdentity.get(this);check(label,"actual module identity");return "compile_"+label;},true);
 around("GPUDevice","createComputePipelineAsync",args=>{const label=args[0].compute.entryPoint;check(label===pipelineLabels[pipelineOrdinal++],"pipeline roster");return "pipeline_"+label;},true);
}
self.addEventListener("unhandledrejection",()=>errors++);
let received=false;
self.addEventListener("message",async e=>{
 if(received)return;received=true;let session=null,py=null,reason=null,opened=false;
 try{
  check(e.data==="rvt-scan-preflight","private init invocation");install();suiteHooks();initHooks();
  const a=await navigator.gpu.requestAdapter();software=isSoftware(a);check(software&&isSecureContext&&(Object.prototype.toString.call(self)==="[object DedicatedWorkerGlobalScope]"||self.constructor?.name==="DedicatedWorkerGlobalScope"),"software adapter unavailable");
  const {loadPyodide}=await import("/dist/pyodide/pyodide.mjs");py=await loadPyodide({indexURL:"/dist/pyodide/"});await py.loadPackage(["numpy","scipy","/dist/wheels/control_lab-1.0.0-py3-none-any.whl"]);registry=new PyProxyRegistry();
  const fx=await fetch("/session_fixture.json").then(r=>{check(r.ok,"fixture fetch");return r.json();});check(fx.profile==="ring"&&fx.seed===9&&fx.updates===2&&fx.graph===79,"exact diagnostic fixture");
  reset();capture=new Map();const abort=new AbortController();startTime=performance.now();phase("opening","start");
  try{session=await openPrivateRVT(py,registry,fx.raw,{capacity:C,maxBytes:64*1024**2,allowSoftwareDiagnostic:true,initTimeoutMs:initMs,runTimeoutMs:runMs,signal:abort.signal});
   const w=f1Witness(py),id=publicIdentity(session.info.identity);check(w.status.state==="ready"&&w.status.clock===0&&w.status.committed===0&&w.total===fx.reserve&&w.capacity===C&&w.graph===79&&w.requested===64*1024**2&&id.typed_hash===fx.typed_hash&&id.raw_hash===fx.bridge_raw_hash,"actual opening identity");
   opened=true;phase("opening","end");
  }catch(x){reason=x?.reason??null;check(reason==="timeout","expected typed init timeout or opened");phase("opening","error");}
  finally{finished=true;session?.close();}
  const created=events.filter(x=>x[0]==="new"),destroyed=events.filter(x=>x[0]==="destroy");
  eq(created.map(x=>x[1]).sort((a,b)=>a-b),destroyed.map(x=>x[1]).sort((a,b)=>a-b),"init cleanup all buffers");
  empty(py);const counts=Object.fromEntries(["device","new","destroy","device_destroy","module","compile_info","pipeline","bind","write","encoder","dispatch","copy","submit","map","range","unmap","sync_pipeline","indirect"].map(k=>[k,count(events,k)]));
  check(counts.device===counts.device_destroy&&counts.device<=1&&counts.new<=21&&counts.module<=9&&counts.pipeline<=10&&counts.bind<=7&&counts.write<=5,"bounded init counts");
  check(["encoder","dispatch","copy","submit","map","range","unmap","sync_pipeline","indirect"].every(k=>counts[k]===0)&&errors===0&&liveProxyAtNative===0,"no training or leakage");
  if(opened){eq([counts.device,counts.new,counts.module,counts.compile_info,counts.pipeline,counts.bind,counts.write],[1,21,9,9,10,7,5],"exact full init");eq(events.filter(x=>x[0]==="pipeline").map(x=>x[1]),pipelineLabels,"exact pipeline completion order");}
  self.postMessage({kind:"complete",diagnostic:true,software:true,opened,reason,phases,counts,proxies:registry.activeProxies,remaining_python:0,native_errors:errors,liveProxyAtNative});
 }catch(e){self.postMessage({kind:"complete",diagnostic:false,software,opened:false,reason:"diagnostic_failure",phases,stage:"probe",check:e instanceof GateError?e.label:null});}
 finally{for(const f of restore.reverse())f();}
});
