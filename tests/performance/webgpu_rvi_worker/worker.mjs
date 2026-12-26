// F9 independent diagnostic worker. No raw receipt, policy or credentials cross postMessage.
import {prepare,Resident,STRIDE} from "/gate/kernel.js";
import {openPrivateRVI} from "/gate/session.js";
import {PyProxyRegistry} from "/gate/registry.js";
import {compareFixture,compareGreedy} from "/gate/comparators.mjs";
class GateError extends Error {constructor(label){super("gate");this.label=label;}}
const check=(x,label)=>{if(!x)throw new GateError(label);};
const eq=(a,b,label)=>check(JSON.stringify(a)===JSON.stringify(b),label);
const C=256, initMs=75000, runMs=30000;
const GREEDY=[["score_lanes",5],["reduce_initial",1],["selected_vjp",1],["score_lanes",3],["reduce_final",1],["selected_vjp",1]];
let registry=null, stage="bootstrap", errors=0, software=false;
const events=[], restore=[], buffers=new WeakMap(),pipelines=new WeakMap(),bindings=new WeakMap(),passes=new WeakMap(),encoders=new WeakMap(),commands=new WeakMap();
let nextBuffer=0,nextBinding=0,nextEncoder=0,liveProxyAtNative=0,inject=null,nativeDevice=null;
function push(e){check(events.length<4096,"native trace overflow");events.push(e);}
function wrap(klass,name,fn){const proto=self[klass]?.prototype;check(typeof proto?.[name]==="function","native method");const original=proto[name];proto[name]=function(...args){if(registry?.activeProxies)liveProxyAtNative++;return fn.call(this,original,args);};restore.push(()=>{proto[name]=original;});}
function originalCall(o,t,a){return Reflect.apply(o,t,a);}
function id(map,obj){check(map.has(obj),"native identity");return map.get(obj);}
function install(){
 wrap("GPUAdapter","requestDevice",function(o,a){return Promise.resolve(originalCall(o,this,a)).then(d=>{nativeDevice=d;d.addEventListener("uncapturederror",()=>errors++);push(["device"]);return d;});});
 wrap("GPUDevice","createBuffer",function(o,a){const b=originalCall(o,this,a);const n=++nextBuffer;buffers.set(b,n);push(["new",n,a[0].size,a[0].usage,!!a[0].mappedAtCreation]);return b;});
 wrap("GPUBuffer","destroy",function(o,a){push(["destroy",id(buffers,this)]);return originalCall(o,this,a);});
 wrap("GPUDevice","createShaderModule",function(o,a){push(["module"]);return originalCall(o,this,a);});
 wrap("GPUShaderModule","getCompilationInfo",function(o,a){push(["compile_info"]);return originalCall(o,this,a);});
 wrap("GPUDevice","createComputePipelineAsync",function(o,a){const entry=a[0].compute.entryPoint;const pending=Promise.resolve(originalCall(o,this,a)).then(p=>{pipelines.set(p,entry);push(["pipeline",entry]);return p;});if(inject?.mode==="init_cancel"&&!inject.hit){inject.hit=true;inject.pending=pending;queueMicrotask(()=>inject.ctl.abort());}return pending;});
 wrap("GPUDevice","createComputePipeline",function(o,a){push(["sync_pipeline"]);return originalCall(o,this,a);});
 wrap("GPUDevice","createBindGroup",function(o,a){const b=originalCall(o,this,a),n=++nextBinding;bindings.set(b,n);push(["bind",n,a[0].entries.map(e=>[e.binding,id(buffers,e.resource.buffer),e.resource.offset??0,e.resource.size??-1])]);return b;});
 wrap("GPUQueue","writeBuffer",function(o,a){const data=a[2],scale=ArrayBuffer.isView(data)?data.BYTES_PER_ELEMENT:1;const offset=(a[3]??0)*scale,size=a[4]===undefined?data.byteLength-offset:a[4]*scale;push(["write",id(buffers,a[0]),a[1],size,offset]);return originalCall(o,this,a);});
 wrap("GPUDevice","createCommandEncoder",function(o,a){const e=originalCall(o,this,a);encoders.set(e,++nextEncoder);push(["encoder",nextEncoder]);return e;});
 wrap("GPUCommandEncoder","beginComputePass",function(o,a){const p=originalCall(o,this,a);passes.set(p,{encoder:id(encoders,this),entry:null,binding:null});return p;});
 wrap("GPUComputePassEncoder","setPipeline",function(o,a){const p=passes.get(this);check(p,"pass");p.entry=id(pipelines,a[0]);return originalCall(o,this,a);});
 wrap("GPUComputePassEncoder","setBindGroup",function(o,a){const p=passes.get(this);check(p&&a[0]===0,"bind index");p.binding=id(bindings,a[1]);return originalCall(o,this,a);});
 wrap("GPUComputePassEncoder","dispatchWorkgroups",function(o,a){const p=passes.get(this);check(p?.entry&&p.binding,"dispatch state");push(["dispatch",p.encoder,p.entry,p.binding,a[0],a[1]??1,a[2]??1]);return originalCall(o,this,a);});
 wrap("GPUComputePassEncoder","dispatchWorkgroupsIndirect",function(o,a){push(["indirect"]);return originalCall(o,this,a);});
 wrap("GPUCommandEncoder","copyBufferToBuffer",function(o,a){push(["copy",id(encoders,this),id(buffers,a[0]),a[1],id(buffers,a[2]),a[3],a[4]]);return originalCall(o,this,a);});
 wrap("GPUCommandEncoder","finish",function(o,a){const c=originalCall(o,this,a);commands.set(c,id(encoders,this));return c;});
 wrap("GPUQueue","submit",function(o,a){push(["submit",...a[0].map(c=>id(commands,c))]);const r=originalCall(o,this,a);if(inject?.mode==="loss"&&!inject.hit){inject.hit=true;nativeDevice.destroy();}return r;});
 wrap("GPUBuffer","mapAsync",function(o,a){push(["map",id(buffers,this),a[0],a[1]??0,a[2]??-1]);const p=originalCall(o,this,a);if(inject?.mode==="timeout"&&!inject.hit){inject.hit=true;Promise.resolve(p).catch(()=>{});return new Promise(()=>{});}if(inject?.mode==="cancel"&&!inject.hit){inject.hit=true;queueMicrotask(()=>inject.ctl.abort());}return p;});
 wrap("GPUBuffer","getMappedRange",function(o,a){push(["range",id(buffers,this),a[0]??0,a[1]??-1]);const r=originalCall(o,this,a);if(["corrupt","command"].includes(inject?.mode)&&!inject.hit){inject.hit=true;new Float32Array(r)[inject.mode==="corrupt"?1:21]=2;}return r;});
 wrap("GPUBuffer","unmap",function(o,a){push(["unmap",id(buffers,this)]);return originalCall(o,this,a);});
 wrap("GPUDevice","destroy",function(o,a){push(["device_destroy"]);return originalCall(o,this,a);});
}
function isSoftware(adapter){const i=adapter?.info??{};return !!adapter&&(i.isFallbackAdapter===true||adapter.isFallbackAdapter===true||/swiftshader|llvmpipe|software rasterizer/i.test([i.architecture,i.device,i.description,i.vendor].join(" ")));}

function verifyCall(trace,ids,n,mode){
 const greedy=mode==="greedy",out=(greedy?28:24)*n*4,inBytes=(1+(greedy?6:8)*n)*4;
 const enc=trace.find(e=>e[0]==="encoder")?.[1];check(enc!==undefined,"call encoder");
 const expected=[["write",ids[0],0,inBytes,0],["encoder",enc],...(greedy?GREEDY:[["all_vjp",1]]).map(([name,y])=>["dispatch",enc,name,ids[5],Math.ceil(n/64),y,1]),["copy",enc,ids[2],0,ids[3],0,out],["submit",enc],["map",ids[3],1,0,out],["range",ids[3],0,out],["unmap",ids[3]]];
 eq(trace,expected,"native exact per transaction");
 return {n,mode,upload:inBytes,download:out,dispatch:greedy?6:1,submit:1};
}
async function fixtureGate(){
 stage="fixture_adapter";check((Object.prototype.toString.call(self)==="[object DedicatedWorkerGlobalScope]"||self.constructor?.name==="DedicatedWorkerGlobalScope")&&isSecureContext,"not dedicated secure Worker");const adapter=await navigator.gpu.requestAdapter();software=isSoftware(adapter);check(software,"software adapter unavailable");
 const dev=await adapter.requestDevice();let resident=null;const reports=[],calls=[],allocations=[],models=[];
 try{
  for(let profile=0;profile<2;profile++){
   const label=profile===0?"ring":"vant";
   const fs=await Promise.all(["initial","descent"].map(s=>fetch("/fixtures/wgsl-"+label+"-"+s+".json").then(r=>{check(r.ok,"fixture fetch");return r.json();})));
   stage="fixture_init";const prep=prepare(fs[0].descriptor.model);const first=events.length;
   resident=new Resident(dev,prep,C,32*1024*1024);await resident.init(undefined,initMs);
   const init=events.slice(first),created=init.filter(e=>e[0]==="new"),bind=init.filter(e=>e[0]==="bind");const ids=created.map(e=>e[1]);check(ids.length===5&&bind.length===1,"allocation/bind count");ids.push(bind[0][1]);
   const modelBytes=4*(fs[0].descriptor.model.ir.nodes.length+366);
   eq(created.map(e=>e.slice(2)),[[4+32*C,136,false],[modelBytes,136,false],[112*C,132,false],[112*C,9,false],[180*C,128,false]],"buffer sizes/usage");
   eq(bind[0][2],[[0,ids[0],0,-1],[1,ids[1],0,-1],[2,ids[2],0,-1],[3,ids[4],0,-1]],"bind entries");
   eq(init.filter(e=>e[0]==="write"),[["write",ids[1],0,modelBytes,0]],"initial model upload");
   check(init.filter(e=>e[0]==="pipeline").length===5&&init.filter(e=>e[0]==="module").length===3&&init.filter(e=>e[0]==="compile_info").length===3&&!init.some(e=>e[0]==="sync_pipeline"),"pipeline creation");
   allocations.push({profile,label,bytes:created.reduce((a,e)=>a+e[2],0),modelBytes,count:created.length});models.push(modelBytes);
   const bridge={get counters(){return resident.counters;},async run(rows,mode,signal){
    check(mode!=="greedy"||rows.length<=C,"greedy chunk");const result=new Float32Array(rows.length*STRIDE);
    for(let i=0;i<rows.length;i+=C){const chunk=rows.slice(i,i+C),start=events.length;const out=await resident.run(chunk,mode,signal,runMs);check(out instanceof Float32Array&&out.length===chunk.length*STRIDE,"output shape");calls.push({profile,...verifyCall(events.slice(start),ids,chunk.length,mode)});result.set(out,i*STRIDE);}
    return result;
   }};
   for(let index=0;index<2;index++){
    const f=fs[index];if(index){stage="fixture_update_model";const start=events.length;resident.updateModel(prepare(f.descriptor.model));eq(events.slice(start),[["write",ids[1],0,modelBytes,0]],"model update upload");}
    stage="fixture_math";const rows=f.descriptor.states.map((x,i)=>[...x,...f.descriptor.commands[i]]);const all=compareFixture(f,await bridge.run(rows,"all_vjp"));const g=index?null:await compareGreedy(bridge,f);
    reports.push({label,index,all,greedy:g,counters:{...resident.counters},compiler:{...resident.diagnostic.compilation}});
   }
   const start=events.length;resident.close();check(resident.isClosed,"close");eq(events.slice(start),ids.slice(0,5).map(n=>["destroy",n]),"buffer destruction");resident=null;
  }
  eq(calls.map(x=>[x.profile,x.n,x.mode]),[[0,256,"all_vjp"],[0,149,"all_vjp"],[0,81,"greedy"],[0,256,"all_vjp"],[0,149,"all_vjp"],[0,162,"all_vjp"],[0,162,"all_vjp"],[1,256,"all_vjp"],[1,256,"all_vjp"],[1,143,"all_vjp"],[1,131,"greedy"],[1,256,"all_vjp"],[1,256,"all_vjp"],[1,143,"all_vjp"],[1,150,"all_vjp"],[1,150,"all_vjp"]],"fixed fixture chunk roster");
  const totals={dispatch:calls.reduce((a,b)=>a+b.dispatch,0),submit:calls.length,map:calls.length,upload:calls.reduce((a,b)=>a+b.upload,0)+2*models.reduce((a,b)=>a+b,0),download:calls.reduce((a,b)=>a+b.download,0),allocations:10,destroys:10,pipelines:10};
  check(totals.dispatch===26&&totals.submit===16&&errors===0,"fixture native totals");
  return {reports,totals,allocations,calls};
 }finally{resident?.close();dev.destroy();}
}
async function rejectAs(fn,allowed,label){let hit=false;try{await fn();}catch(e){const reason=e?.reason??e?.code??(String(e?.message??"").includes("RESOURCE_LIMIT")?"RESOURCE_LIMIT":null);check(allowed.includes(reason),label+" reason");hit=true;}check(hit,label+" accepted");return true;}
async function sessionGate(){
 stage="pyodide_boot";const {loadPyodide}=await import("/dist/pyodide/pyodide.mjs");const py=await loadPyodide({indexURL:"/dist/pyodide/"});await py.loadPackage(["numpy","scipy","/dist/wheels/control_lab-1.0.0-py3-none-any.whl"]);registry=new PyProxyRegistry();
 const fixture=await fetch("/session_fixture.json").then(r=>{check(r.ok,"session fixture");return r.json();});
 const raw=fixture.raw, opts={capacity:64,maxBytes:64*1024**2,allowSoftwareDiagnostic:true,initTimeoutMs:initMs,runTimeoutMs:runMs};
 function empty(){check(registry.activeProxies===0&&py.runPython("len(__import__('control_lab.core.optimal_webgpu_rvi_session',fromlist=['_sessions'])._sessions)")==0,"session cleanup");}
 function count(op,from){return events.slice(from).filter(e=>e[0]===op).length;}
 function activePython(info){
  // Independent actual Pyodide registry witness, never returned publicly.
  const witness=JSON.parse(py.runPython("(__import__('json').dumps([{'identity':s._identity,'update':s._checkpoint['update'],'digest':s._checkpoint['digest'],'state':s._state,'generation':s._generation} for s in __import__('control_lab.core.optimal_webgpu_rvi_session',fromlist=['_sessions'])._sessions.values()]))"));
  check(witness.length===1,"expected live Python session");eq(witness[0].identity,info.identity,"Python identity");check(witness[0].update===0&&witness[0].digest===info.checkpoint.digest,"prior checkpoint identity");return witness[0];
 }
 const neg={};
 stage="session_refusals";
 let start=events.length;
 neg.softwareRefused=await rejectAs(()=>openPrivateRVI(py,registry,raw,{...opts,allowSoftwareDiagnostic:false,initTimeoutMs:30000}),["software_refused"],"software refusal");
 check(count("device",start)===0&&count("new",start)===0,"software refusal alloc");empty();
 start=events.length;neg.capZero=await rejectAs(()=>openPrivateRVI(py,registry,raw,{...opts,maxBytes:0}),["resource_limit"],"zero cap");check(count("device",start)===0&&count("new",start)===0,"zero cap alloc");empty();
 start=events.length;neg.profileCap=await rejectAs(()=>openPrivateRVI(py,registry,raw,{...opts,maxBytes:1}),["resource_limit","RESOURCE_LIMIT"],"insufficient modeled cap");check(count("new",start)===0,"cap allocated buffers");empty();
 const cancelled=new AbortController();cancelled.abort();start=events.length;neg.initCancelled=await rejectAs(()=>openPrivateRVI(py,registry,raw,{...opts,signal:cancelled.signal}),["cancelled"],"init cancelled");check(count("new",start)===0,"cancel before init allocated");empty();
 stage="session_positive";start=events.length;
 let s=await openPrivateRVI(py,registry,raw,opts);
 const init=events.slice(start),created=init.filter(e=>e[0]==="new"),bind=init.filter(e=>e[0]==="bind");const ids=created.map(e=>e[1]);check(ids.length===5&&bind.length===1,"session allocation");ids.push(bind[0][1]);
 const info=s.info;check(s.softwareDiagnostic===true&&info.identity.scope==="private_structural_unverified"&&info.identity.precision==="fp32","session scope");
 check(info.reservation.capacity===64&&info.reservation.total_bytes===32208112&&info.reservation.graph_nodes===79&&info.reservation.requested_cap===opts.maxBytes,"session reservation");
 eq(created.map(e=>e.slice(2)),[[4+32*64,136,false],[1780,136,false],[112*64,132,false],[112*64,9,false],[180*64,128,false]],"session actual allocations");
 eq(bind[0][2],[[0,ids[0],0,-1],[1,ids[1],0,-1],[2,ids[2],0,-1],[3,ids[4],0,-1]],"session bind entries");
 eq(init.filter(e=>e[0]==="write"),[["write",ids[1],0,1780,0]],"session model upload");
 check(init.filter(e=>e[0]==="device").length===1&&init.filter(e=>e[0]==="pipeline").length===5&&init.filter(e=>e[0]==="module").length===3&&init.filter(e=>e[0]==="compile_info").length===3&&!init.some(e=>["sync_pipeline","indirect"].includes(e[0])),"session pipelines");
 check(activePython(info).state==="ready","Python ready");const ticket=s.beginUpdate();check(activePython(info).state==="active"&&ticket.generation===1&&ticket.update===1,"Python active");
 try{
  const before=events.length;
  neg.stale=await rejectAs(()=>s.runSplit({...ticket,generation:ticket.generation+1},"train",0,64),["unsupported_profile"],"stale");
  neg.foreign=await rejectAs(()=>s.runSplit({...ticket,identity:{...ticket.identity,owner:"foreign"}},"train",0,64),["unsupported_profile"],"other owner");
  neg.offset=await rejectAs(()=>s.runSplit(ticket,"train",1536,1),["resource_limit"],"invalid offset");
  check(events.length===before,"bad ticket dispatch");
  // Concurrent positive invocation; second must refuse without dispatch.
  const p=s.runSplit(ticket,"train",0,64);
  neg.parallel=await rejectAs(()=>s.runSplit(ticket,"train",64,1),["unsupported_profile"],"parallel");
  const output=await p;verifyCall(events.slice(before),ids,64,"greedy");
  check(output instanceof Float32Array&&output.length===64*24&&output.every(Number.isFinite),"session output");
  const v=fixture.reference;let scoreMax=0,validCount=0;
  for(let i=0;i<64;i++){const r=i*24;check((output[r+1]===1)===v.valid[i]&&(output[r+2]===1)===v.terminal[i]&&output[r+23]===0,"session mask");if(v.valid[i]){validCount++;scoreMax=Math.max(scoreMax,Math.abs(output[r]-v.score[i]));check(output[r+21]>=-1&&output[r+21]<=1&&output[r+22]>=-1&&output[r+22]<=1,"session command");}}
  check(validCount>0&&scoreMax<=1e-4&&registry.activeProxies===0&&liveProxyAtNative===0&&errors===0,"session numerical/lifetime");
  check(activePython(info).state==="active","checkpoint not published");
  const result={validCount,scoreMax,rows:64,bytes:created.reduce((a,e)=>a+e[2],0),counters:s.counters,scope:info.identity.scope,reservationBytes:info.reservation.total_bytes,proxy:{active:registry.activeProxies}};
  // No public token/digest/weights: select only counts.
  result.proxy={active:registry.activeProxies};return await finishSessionGate(s,ticket,result,neg,py,raw,opts,empty);
 }catch(e){s.close();throw e;}
}
async function finishSessionGate(s,ticket,positive,neg,py,raw,opts,empty){
 const countEvent=(op,from)=>events.slice(from).filter(e=>e[0]===op).length;
 stage="session_close";const closeStart=events.length;s.close();empty();check(countEvent("destroy",closeStart)===5&&countEvent("device_destroy",closeStart)===1,"session close lifetime");neg.closed=await rejectAs(()=>s.runSplit(ticket,"train",0,1),["unsupported_profile","closed"],"closed");
 // Native injected fault arms; each fresh session proves prior registry cleaned.
 for(const [mode,allowed] of [["cancel",["cancelled"]],["timeout",["timeout"]],["loss",["device_lost"]],["corrupt",["invalid_readback"]],["command",["invalid_readback"]]]){
  stage="session_"+mode;const ctl=new AbortController();const start=events.length;let live=await openPrivateRVI(py,registry,raw,{...opts,signal:ctl.signal,runTimeoutMs:mode==="timeout"?100:runMs});const t=live.beginUpdate();
  inject={mode,ctl,hit:false};
  try{neg[mode]=await rejectAs(()=>live.runSplit(t,"train",0,32),allowed,mode);check(inject.hit,"native injection not reached");}
  finally{inject=null;live.close();}
  empty();const actual=events.slice(start);check(actual.filter(e=>e[0]==="new").length===5&&actual.filter(e=>e[0]==="destroy").length===5,"fault lifetime");check(liveProxyAtNative===0,"fault proxy");
 }
 stage="session_init_cancel_inflight";const ctlInit=new AbortController();const startInit=events.length;inject={mode:"init_cancel",ctl:ctlInit,hit:false,pending:null};
 try{neg.initCancelledInflight=await rejectAs(()=>openPrivateRVI(py,registry,raw,{...opts,signal:ctlInit.signal}),["cancelled"],"inflight init cancel");check(inject.hit&&inject.pending,"actual native pipeline not reached");await inject.pending.catch(()=>{});}finally{inject=null;}
 empty();check(countEvent("new",startInit)===5&&countEvent("destroy",startInit)===5,"cancel init lifetime");
 stage="session_recovery";let recovered=await openPrivateRVI(py,registry,raw,opts);
 try{const t=recovered.beginUpdate(),v=await recovered.runSplit(t,"train",0,1);check(v.length===24&&v.every(Number.isFinite),"recovery run");neg.recovery=true;}finally{recovered.close();}empty();
 check(registry.activeProxies===0&&liveProxyAtNative===0,"final proxy");return {positive,neg,liveProxyAtNative,finalActive:registry.activeProxies,remainingPython:0};
}

self.addEventListener("unhandledrejection",()=>errors++);
self.addEventListener("message",async event=>{
 try{check(event.data==="rvi03-gate","bad invocation");install();const fixtures=await fixtureGate();const sessions=await sessionGate();self.postMessage({success:true,software:true,fixtures,sessions,errors,stage:"complete"});}
 catch(e){self.postMessage({success:false,software,stage,reason:e?.reason??"gate_failure",check:e instanceof GateError?e.label:null});}
 finally{for(const f of restore.reverse())f();}
},{once:true});
