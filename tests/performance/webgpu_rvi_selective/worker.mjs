// F9 body appended after unchanged audited RVI03A instrumentation + fixtureGate.
import {prepare,Resident,STRIDE} from "/gate/kernel.js";
import {compareFixture,compareGreedy} from "/gate/comparators.mjs";
import {prepareSelective,SelectiveResident,runSelectiveArithmetic} from "/gate/selective.js";
import {openPrivateRVSP} from "/gate/selective_session.js";
import {PyProxyRegistry} from "/gate/registry.js";
const F=Math.fround, initial=[[0,0],[-1,0],[1,0],[0,-1],[0,1]], cap=64*1024*1024;
const opts={capacity:C,maxBytes:cap,allowSoftwareDiagnostic:true,initTimeoutMs:initMs,runTimeoutMs:runMs};
let signedCapture=null;
const progressStart=performance.now();let progressSeq=0,progressTeacher=0,progressDiag=0;
function progress(phase,ordinal=-1,extra=0){if(++progressSeq>96)throw new GateError("progress bound");self.postMessage({progress:true,seq:progressSeq,phase,ordinal,teacher:progressTeacher,diagnostic:progressDiag,extra,events:events.length,elapsed_ms:Math.min(285000,Math.max(0,Math.round(performance.now()-progressStart)))});}
function b64(a){const v=new Uint8Array(a.buffer,a.byteOffset,a.byteLength);let chunks=[];for(let i=0;i<v.length;i+=8192)chunks.push(String.fromCharCode(...v.subarray(i,i+8192)));return btoa(chunks.join("")); }
function flat(a){return Float32Array.from(a.flat(Infinity));}
function finite(a,n){check(a instanceof Float32Array&&a.length===n&&a.every(Number.isFinite),"binary output");}
function count(t,what){return t.filter(v=>v[0]===what).length;}
function same(a,b){return a[0]===b[0]&&a[1]===b[1];}
function groups(states,metadata){
 const a=[];
 for(let i=0;i<states.length;i++){
  const x=states[i],p=i*100;
  for(const u of initial)a.push([...x,...u]);
  if(![2,3].includes(metadata[p]))continue;
  const u=[metadata[p+3],metadata[p+4]],du=[-metadata[p+7],-metadata[p+8]],scale=Math.max(...du.map(Math.abs));
  if(scale<=0)continue;
  const seen=initial.slice();
  for(const step of [.25,.5,1]){
   const v=u.map((q,j)=>F(Math.max(-1,Math.min(1,F(q+F(F(step*du[j])/scale))))));
   if(!seen.some(z=>same(v,z))){seen.push(v);a.push([...x,...v]);}
  }
 }
 return a;
}
function selectiveInit(t,k){
 const new_=t.filter(e=>e[0]==="new"),bind=t.filter(e=>e[0]==="bind"),ids=new_.map(e=>e[1]);
 check(ids.length===7&&bind.length===1,"selective allocations");ids.push(bind[0][1]);
 const model=4*(k+366),physics=8*(k+46),sizes=[4+32*C,model,112*C,512*C,180*C,physics,400*C];
 eq(new_.map(e=>e.slice(2)),sizes.map((n,i)=>[n,[136,136,132,9,128,136,132][i],false]),"selective sizes");
 eq(bind[0][2],[0,1,2,4,5,6].map((i,b)=>[b,ids[i],0,-1]),"selective binding");
 eq(t.filter(e=>e[0]==="write"),[["write",ids[1],0,model,0],["write",ids[5],0,physics,0]],"one model physics upload");
 check(count(t,"pipeline")===4&&count(t,"module")===3&&count(t,"compile_info")===3&&!count(t,"sync_pipeline")&&!count(t,"indirect"),"selective compile");
 return {ids,model,physics,bytes:sizes.reduce((a,b)=>a+b,0)};
}
function verifySelective(t,ids,n){
 const enc=t.find(e=>e[0]==="encoder")?.[1];check(enc!==undefined,"selective encoder");
 eq(t,[["write",ids[0],0,4+24*n,0],["encoder",enc],...GREEDY.map(([name,y])=>["dispatch",enc,name,ids[7],Math.ceil(n/64),y,1]),["copy",enc,ids[2],0,ids[3],0,112*n],["copy",enc,ids[6],0,ids[3],112*n,400*n],["submit",enc],["map",ids[3],1,0,512*n],["range",ids[3],0,512*n],["unmap",ids[3]]],"selective transaction");
}
function diagnosticInit(t,k){
 const news=t.filter(e=>e[0]==="new"),bind=t.filter(e=>e[0]==="bind"),ids=news.map(e=>e[1]);
 check(ids.length===5&&bind.length===1,"diagnostic allocation");ids.push(bind[0][1]);
 const model=4*(k+366);
 eq(news.map(e=>e.slice(2)),[[4+32*C,136,false],[model,136,false],[112*C,132,false],[112*C,9,false],[180*C,128,false]],"diagnostic sizes");
 eq(bind[0][2],[[0,ids[0],0,-1],[1,ids[1],0,-1],[2,ids[2],0,-1],[3,ids[4],0,-1]],"diagnostic bind");
 eq(t.filter(e=>e[0]==="write"),[["write",ids[1],0,model,0]],"diagnostic model");
 check(count(t,"pipeline")===5&&!count(t,"sync_pipeline")&&!count(t,"indirect"),"diagnostic pipelines");
 return ids;
}
function noProxy(py){
 const n=py.runPython("len(__import__('control_lab.core.optimal_webgpu_rvi_selective_session',fromlist=['_sessions'])._sessions)+len(__import__('control_lab.core.optimal_webgpu_rvi_session',fromlist=['_sessions'])._sessions)");
 check(registry.activeProxies===0&&n===0&&liveProxyAtNative===0,"session cleanup");
}
function pythonWitness(py,identity,status){
 const text=py.runPython("__import__('json').dumps([{'identity':s.identity,'state':s._state,'index':s._index,'generation':s._generation} for s in __import__('control_lab.core.optimal_webgpu_rvi_selective_session',fromlist=['_sessions'])._sessions.values()])");
 const r=JSON.parse(text);check(r.length===1,"live Python session");
 eq(r[0].identity,identity,"Python identity");eq([r[0].state,r[0].index,r[0].generation],[status.state,status.completed_chunks,status.generation],"Python status");
}
function identityFields(identity,expected){
 for(const k of Object.keys(expected))eq(identity[k],expected[k],"snapshot identity");
 for(const k of ["raw_hash","typed_hash","split_hash","snapshot_hash","physical_hash","represented_hash","hi_lo_hash","residual_hash","abi_hash","legacy_model_hash"])check(/^[a-f0-9]{64}$/.test(identity[k]),"hash field");
 check(identity.scope==="private_selective_structural_unverified"&&identity.mode==="mask_only"&&identity.precision==="fp32_mask_ds"&&identity.guard_threshold===1e-4,"snapshot scope");
 const clean={};for(const k of Object.keys(expected))clean[k]=identity[k];return clean;
}
async function adapterDevice(){
 const a=await navigator.gpu.requestAdapter();check(isSoftware(a),"software adapter unavailable");
 const d=await a.requestDevice();const l=d.limits;
 const limits=[l.maxBufferSize,l.maxStorageBufferBindingSize,l.maxComputeWorkgroupsPerDimension,l.maxComputeInvocationsPerWorkgroup,l.maxComputeWorkgroupSizeX,l.maxStorageBuffersPerShaderStage];
 check(limits.every(Number.isSafeInteger)&&limits[2]>=26&&limits[3]>=64&&limits[4]>=64&&limits[5]>=6,"actual device limits");
 return {d,limits};
}
async function natural(py,f){
 const boundaries=[],reports=[];let allDiag=0,allOpt=0;
 for(let o=0;o<3;o++){
  stage="teacher_snapshot";progress("teacher_init",o);const snap=f.snapshots[o],p=flat(snap.params), k=snap.model.ir.nodes.length;
  let start=events.length;
  const s=await openPrivateRVSP(py,registry,f.raw,p,o,opts);
  const info=s.info, identity=identityFields(info.identity,snap.identity);
  check(info.reservation.total_bytes===f.reserve&&info.reservation.capacity===C&&info.reservation.staging_bytes===512*C&&s.softwareDiagnostic===true,"reservation");
  const ini=selectiveInit(events.slice(start),k),bd=[],opt=[];progress("teacher_initialized",o);
  pythonWitness(py,info.identity,s.status());
  try{
   for(const key of o<2?["train","validation"]:["train"]){
    const states=f.splits[key],n=states.length;check(n===(key==="train"?1536:96),"split width");
    const rows=new Float32Array(n*24),telemetry=new Float32Array(n*4),metadata=new Float32Array(n*100);
    for(let offset=0;offset<n;offset+=C){
     const size=Math.min(C,n-offset);const ticket=s.beginChunk(key,offset,size);pythonWitness(py,info.identity,s.status());
     const before=events.length;
     const r=await s.runChunk(ticket);finite(r.rows,size*24);finite(r.telemetry,size*4);finite(r.metadata,size*100);
     verifySelective(events.slice(before),ini.ids,size);
     check(r.receipt.completed_chunks===opt.length+1&&r.receipt.generation===opt.length+1,"structural completion");
     pythonWitness(py,info.identity,r.receipt);
     rows.set(r.rows,offset*24);telemetry.set(r.telemetry,offset*4);metadata.set(r.metadata,offset*100);
     opt.push(size);allOpt++;progressTeacher++;progress("teacher_chunk",o);
    }
    bd.push({ordinal:o,split:key,states,rows,telemetry,metadata});
   }
   check(s.status().state==="complete","snapshot complete");
   const c=s.counters;
   check(c.modelUploads===1&&c.physicsUploads===1&&c.readbacks===opt.length&&c.submits===opt.length&&c.copies===2*opt.length&&c.dispatches===6*opt.length&&c.greedyCalls===opt.length&&c.allocatedBytes===ini.bytes,"selective counters");
   check(c.uploadBytes===ini.model+ini.physics+opt.reduce((a,n)=>a+4+24*n,0)&&c.downloadBytes===opt.reduce((a,n)=>a+512*n,0),"selective bytes");
   reports.push({ordinal:o,identity,optimized:{rows:opt,allocated:ini.bytes,model:ini.model,physics:ini.physics,counters:c},diagnostic:null});
  }finally{start=events.length;s.close();check(count(events.slice(start),"destroy")===7&&count(events.slice(start),"device_destroy")===1,"selective close");}
  noProxy(py);progress("teacher_closed",o);
  // Nothing in the diagnostic route can influence any completed teacher snapshot.
  stage="diagnostic_groups";progress("diagnostic_init",o);
  const {d,limits}=await adapterDevice();let prior=null;
  try{
   start=events.length;prior=new Resident(d,prepare(snap.model),C,32*1024*1024);await prior.init(undefined,initMs);
   const ids=diagnosticInit(events.slice(start),k),chunks=[];progress("diagnostic_initialized",o);
   for(const b of bd){
    const candidates=groups(b.states,b.metadata);
    check(candidates.length===b.telemetry.reduce((a,t,i)=>a+(i%4<2?t:0),0),"candidate count");
    const data=new Float32Array(24*candidates.length);
    for(let j=0;j<candidates.length;j+=C){
     const part=candidates.slice(j,j+C),before=events.length;
     const v=await prior.run(part,"all_vjp",undefined,runMs);finite(v,part.length*24);
     verifyCall(events.slice(before),ids,part.length,"all_vjp");data.set(v,j*24);
     chunks.push(part.length);allDiag++;progressDiag++;check(allDiag<=150,"diagnostic cap");if(allDiag%5===0||j+part.length===candidates.length)progress("diagnostic_chunk",o);
    }
    boundaries.push({ordinal:b.ordinal,split:b.split,rows:b64(b.rows),telemetry:b64(b.telemetry),metadata:b64(b.metadata),diagnostic:b64(data)});
   }
   const c=prior.counters;check(c.readbacks===chunks.length&&c.dispatches===chunks.length&&c.submits===chunks.length&&c.copies===chunks.length,"diagnostic counters");
   reports[o].diagnostic={chunks,counters:c,limits}; 
  }finally{start=events.length;prior?.close();d.destroy();check(count(events.slice(start),"destroy")===5&&count(events.slice(start),"device_destroy")===1,"diagnostic close");}
  noProxy(py);progress("diagnostic_closed",o);
 }
 check(allOpt===20&&allDiag<=150&&boundaries.length===5,"exact teacher roster");
 return {boundaries,reports,allDiag,allOpt};
}
async function arithmeticGate(f){
 stage="arithmetic";progress("arithmetic_start");const {d,limits}=await adapterDevice();const raw={},reports=[];
 try{
  for(const a of f.arithmetic){
   const input=flat(a.packed),n=input.length/30,before=events.length;
   const result=await runSelectiveArithmetic(d,input,undefined,runMs);finite(result,n*3);
   const t=events.slice(before),new_=t.filter(e=>e[0]==="new"),ids=new_.map(e=>e[1]),bind=t.find(e=>e[0]==="bind");
   eq(new_.map(e=>e.slice(2)),[[120*n,136,false],[12*n,132,false],[12*n,9,false]],"arithmetic alloc");
   eq(bind[2],[[0,ids[0],0,-1],[1,ids[1],0,-1]],"arithmetic bind");
   eq(t.filter(e=>e[0]==="write"),[["write",ids[0],0,120*n,0]],"arith upload");
   const enc=t.find(e=>e[0]==="encoder")[1];
   eq(t.filter(e=>["dispatch","copy","submit","map","range","unmap","destroy"].includes(e[0])),[
    ["dispatch",enc,"arithmetic",bind[1],Math.ceil(n/64),1,1],["copy",enc,ids[1],0,ids[2],0,12*n],["submit",enc],["map",ids[2],1,0,12*n],["range",ids[2],0,12*n],["unmap",ids[2]],...ids.map(id=>["destroy",id])
   ],"arithmetic native");
   check(count(t,"pipeline")===1&&count(t,"compile_info")===1&&!count(t,"sync_pipeline"),"arithmetic pipeline");
   raw[a.label]=b64(result);progress("arithmetic_done",-1,reports.length+1);reports.push({label:a.label,n,alloc:144*n,upload:120*n,download:12*n,dispatch:1,map:1,limits});
  }
 }finally{d.destroy();}
 return {raw,reports};
}
async function witnessGate(f){
 stage="witness";progress("witness_start");const records=[],reports=[];
 for(const a of f.witnesses){progress("witness_case",-1,records.length+1);
  const {d}=await adapterDevice();let selective=null,prior=null;
  try{
   const k=a.model.ir.nodes.length;let before=events.length;
   selective=new SelectiveResident(d,prepareSelective(a.model,[0,0],flat(a.physics)),cap);
   await selective.init(undefined,initMs);const ini=selectiveInit(events.slice(before),k);
   before=events.length;
   if(a.layer==="uncertain"){
    let reason=null;try{await selective.run(a.states,undefined,runMs);}catch(e){reason=e.reason;}
    check(reason==="numerically_uncertain","uncertain reason");const trace=events.slice(before),cut=trace.findIndex(e=>e[0]==="destroy");check(cut>=0,"uncertain cleanup");verifySelective(trace.slice(0,cut),ini.ids,1);eq(trace.slice(cut),ini.ids.slice(0,7).map(id=>["destroy",id]),"uncertain destroyed");
    records.push({layer:a.layer,side:a.side,reason});reports.push({layer:a.layer,side:a.side,reason,selective:selective.counters});continue;
   }
   const r=await selective.run(a.states,undefined,runMs);verifySelective(events.slice(before),ini.ids,1);const c=selective.counters;
   let closeAt=events.length;selective.close();eq(events.slice(closeAt),ini.ids.slice(0,7).map(id=>["destroy",id]),"witness selective cleanup");selective=null;
   before=events.length;prior=new Resident(d,prepare(a.model),C,32*1024*1024);await prior.init(undefined,initMs);const ids=diagnosticInit(events.slice(before),k);
   before=events.length;const v=await prior.run([[...a.states[0],...Array.from(r.metadata.slice(3,5))]],"all_vjp",undefined,runMs);
   verifyCall(events.slice(before),ids,1,"all_vjp");
   before=events.length;const base=await prior.run(a.states,"greedy",undefined,runMs);verifyCall(events.slice(before),ids,1,"greedy");
   records.push({layer:a.layer,side:a.side,rows:b64(r.rows),metadata:b64(r.metadata),originalVjp:b64(v),originalGreedy:b64(base)});
   reports.push({layer:a.layer,side:a.side,selective:c,original:prior.counters});closeAt=events.length;prior.close();eq(events.slice(closeAt),ids.slice(0,5).map(id=>["destroy",id]),"witness original cleanup");prior=null;
  }finally{prior?.close();selective?.close();d.destroy();}
 }
 return {records,reports};
}
let rejectionDiagnostic=null;
async function rejectReason(fn,allowed,arm){let reason=null,threw=false;try{await fn();}catch(e){threw=true;reason=e?.reason??e?.code??(String(e?.message??"").includes("RESOURCE_LIMIT")?"RESOURCE_LIMIT":null);}if(!allowed.includes(reason)){const known=["resource_limit","RESOURCE_LIMIT","software_refused","unsupported_profile","timeout","cancelled","device_lost","invalid_readback","closed","compute_failed"];rejectionDiagnostic={arm,expected:allowed,observed:reason===null?null:known.includes(reason)?reason:"other",threw};throw new GateError("typed rejection");}return reason;}
async function faults(py,f){
 const raw=f.raw,p=flat(f.snapshots[0].params),key=f.profile+f.seed;const out={};
 const open=(extra={})=>openPrivateRVSP(py,registry,raw,p,0,{...opts,...extra});
 if(key==="vant0"){
  stage="fault_refusals";progress("refusals");
  for(const [label,extra,allowed] of [["cap0",{maxBytes:0},["resource_limit"]],["capInsufficient",{maxBytes:1},["resource_limit","RESOURCE_LIMIT"]],["softwareRefused",{allowSoftwareDiagnostic:false,initTimeoutMs:30000},["software_refused"]]]){
   const before=events.length;out[label]=await rejectReason(()=>open(extra),allowed,label);check(count(events.slice(before),"new")===0,"preflight allocated");noProxy(py);
  }
  const s=await open();
  try{
   const before=events.length;
   out.order=await rejectReason(()=>s.beginChunk("train",256,256),["unsupported_profile"],"order");
   const t=s.beginChunk("train",0,256);
   out.stale=await rejectReason(()=>s.runChunk({...t,generation:2}),["unsupported_profile"],"stale");
   out.foreign=await rejectReason(()=>s.runChunk({...t,identity:{...t.identity,owner:"foreign"}}),["unsupported_profile"],"foreign");
   check(events.length===before,"bad ticket native dispatch");
   const pending=s.runChunk(t);
   out.parallel=await rejectReason(()=>s.runChunk(t),["unsupported_profile"],"parallel");
   const r=await pending;check(r.receipt.completed_chunks===1,"parallel result");
  }finally{s.close();}
  noProxy(py);out.limitStructural=true; // Actual device limits separately recorded; unit/P02 insufficient limit literal.
  stage="signed_zero_detach";progress("signed_zero");
  const copyRaw=structuredClone(raw),copyP=p.slice(),copyOpt={...opts};copyP[0]=-0;
  signedCapture={k:f.snapshots[0].model.ir.nodes.length,hits:0,exact:false};
  const promise=openPrivateRVSP(py,registry,copyRaw,copyP,0,copyOpt);
  copyRaw.training.seed=9;copyP[0]=1;copyOpt.maxBytes=0;
  let signed=null;
  try{signed=await promise;const identity=signed.info.identity;check(identity.snapshot_hash===f.signed_zero_hash&&identity.typed_hash===f.snapshots[0].identity.typed_hash&&identity.seed===0&&signed.info.reservation.requested_cap===cap,"signed-zero detached identity");
   check(signedCapture.hits===1&&signedCapture.exact,"signed-zero native upload");
   const t=signed.beginChunk("train",0,256),r=await signed.runChunk(t);check(r.receipt.completed_chunks===1,"signed-zero chunk");
   out.signedZero={identity:true,nativeBits:true,chunk:1};
  }finally{signedCapture=null;signed?.close();}noProxy(py);
 }else if(key==="vant9"||key==="vant17"){
  // Actual native fault is induced only after opening actual Python/GPU session.
  for(const mode of key==="vant9"?["cancel","timeout"]:["loss","metadata"]){
   stage="fault_"+mode;progress("fault_"+mode);
   const ctl=new AbortController(),before=events.length,s=await open({signal:ctl.signal,runTimeoutMs:mode==="timeout"?1000:runMs});
   let reason=null,hit=false;
   try{
    const first=s.beginChunk("train",0,256),ok=await s.runChunk(first);check(ok.receipt.completed_chunks===1,"fault prior complete");
    const t=s.beginChunk("train",256,256);const pre=py.runPython("len(_rvsp_f9_finishes)");
    inject={mode,ctl,hit:false};
    reason=await rejectReason(()=>s.runChunk(t),[mode==="cancel"?"cancelled":mode==="timeout"?"timeout":mode==="loss"?"device_lost":"invalid_readback"],mode);
    hit=inject.hit;check(hit,"fault reached native");
    check(py.runPython("len(_rvsp_f9_finishes)")===pre&&py.runPython("_rvsp_f9_aborts[-1]")===1,"fault no partial publication");
   }finally{inject=null;s.close();}
   const tr=events.slice(before);check(count(tr,"new")===7&&count(tr,"destroy")===7&&count(tr,"device_destroy")===(mode==="loss"?2:1),"fault lifetime");
   noProxy(py);out[mode]={reason,hit,remaining:0,last_completed:1};
  }
  stage="recovery";progress("recovery");const s=await open();
  try{const t=s.beginChunk("train",0,256),r=await s.runChunk(t);check(r.receipt.completed_chunks===1,"native recovery");out.recovery=true;}
  finally{s.close();}noProxy(py);
 }
 return out;
}
self.onmessage=async()=>{
 try{
  install();
  // Extend old pinned wrapper only for fixed metadata corruption fault; never positive route.
  wrap("GPUQueue","writeBuffer",function(o,a){if(signedCapture){const b=a[2];const k=signedCapture.k;if(b instanceof Float32Array&&b.byteLength===4*(k+366)&&a[1]===0){signedCapture.hits++;signedCapture.exact=new DataView(b.buffer,b.byteOffset,b.byteLength).getUint32(4*(k+43),true)===0x80000000;}}return originalCall(o,this,a);});
  wrap("GPUBuffer","getMappedRange",function(o,a){const r=originalCall(o,this,a);if(inject?.mode==="metadata"&&!inject.hit){inject.hit=true;const v=new Float32Array(r);const n=v.length/128;check(Number.isInteger(n),"metadata fault size");v[28*n+97]=1;}return r;});
  stage="bootstrap";progress("bootstrap");check((Object.prototype.toString.call(self)==="[object DedicatedWorkerGlobalScope]"||self.constructor?.name==="DedicatedWorkerGlobalScope")&&isSecureContext,"dedicated secure worker");
  const adapter=await navigator.gpu.requestAdapter();software=isSoftware(adapter);check(software,"software adapter");
  const f=await fetch("/session_fixture.json").then(r=>{check(r.ok,"fixture fetch");return r.json();});
  const {loadPyodide}=await import("/dist/pyodide/pyodide.mjs");
  const py=await loadPyodide({indexURL:"/dist/pyodide/"});await py.loadPackage(["numpy","scipy","/dist/wheels/control_lab-1.0.0-py3-none-any.whl"]);
  registry=new PyProxyRegistry();noProxy(py);progress("pyodide_loaded");
  py.runPython(`import control_lab.core.optimal_webgpu_rvi_selective_session as _rvsp_f9
_rvsp_f9_finishes=[]
_rvsp_f9_aborts=[]
_rvsp_f9_finish_orig=_rvsp_f9.rvsp_finish_chunk
_rvsp_f9_abort_orig=_rvsp_f9.rvsp_abort
def _rvsp_f9_finish(owner,token,ticket,completion):
    result=_rvsp_f9_finish_orig(owner,token,ticket,completion)
    _rvsp_f9_finishes.append(result["completed_chunks"])
    return result
def _rvsp_f9_abort(owner,token,ticket,reason):
    _rvsp_f9_aborts.append(_rvsp_f9._sessions[token]._index)
    return _rvsp_f9_abort_orig(owner,token,ticket,reason)
_rvsp_f9.rvsp_finish_chunk=_rvsp_f9_finish
_rvsp_f9.rvsp_abort=_rvsp_f9_abort`);
  const regular=await natural(py,f);progress("natural_complete");
  const extra={},privateData={boundaries:regular.boundaries};
  if(f.profile==="ring"&&f.seed===0){progress("fixture_start");extra.fixture=await fixtureGate();progress("fixture_complete");}
  if(f.profile==="ring"&&f.seed===9){const a=await arithmeticGate(f);extra.arithmetic=a.reports;privateData.arithmetic=a.raw;}
  if(f.profile==="ring"&&f.seed===17){const w=await witnessGate(f);extra.witnesses=w.reports;privateData.witnesses=w.records;}
  if(f.profile==="vant")extra.faults=await faults(py,f);
  noProxy(py);check(errors===0&&liveProxyAtNative===0,"native errors/proxies");progress("complete");
  self.postMessage({success:true,software:true,profile:f.profile,seed:f.seed,reports:regular.reports,allOpt:regular.allOpt,allDiag:regular.allDiag,extra,privateData,proxies:0,remaining_python:0,native_errors:errors,liveProxyAtNative,events:events.length});
 }catch(e){self.postMessage({success:false,stage,reason:e?.reason??e?.code??"gate_failure",check:e instanceof GateError?e.label:null,rejection:rejectionDiagnostic});}
 finally{for(const undo of restore.reverse()){try{undo();}catch{/* cleanup */}}}
};
