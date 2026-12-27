// F9 dedicated Worker body. Prefix is pinned historical native API instrumentation.
import {openPrivateRVT,diagnosePrivateRVTMinibatch} from "/gate/session.js";
import {PyProxyRegistry} from "/gate/registry.js";
import {prepare,Resident,STRIDE} from "/gate/kernel.js";
import {prepareSelective,SelectiveResident} from "/gate/selective.js";
import {createVerifier} from "/gate/native_check.mjs";

const N=1536,V=96,S=N+V,P=323,PACK=16936,PROGRESS=128;
const cap=64*1024*1024;
const shapes=[[6,14],[14],[14,14],[14],[14,1],[1]];
const sum=x=>x.reduce((a,b)=>a+b,0);
const count=(t,k)=>t.filter(e=>e[0]===k).length;
const finite=(a,n)=>check(a instanceof Float32Array&&a.length===n&&a.every(Number.isFinite),"f32 vector");
const flat=a=>Float32Array.from(a.flat(Infinity));
function b64(a){const v=new Uint8Array(a.buffer,a.byteOffset,a.byteLength),parts=[];for(let i=0;i<v.length;i+=8192)parts.push(String.fromCharCode(...v.subarray(i,i+8192)));return btoa(parts.join(""));}
const cpKey=v=>v===null||typeof v!=="object"?JSON.stringify(v):Array.isArray(v)?"["+v.map(cpKey).join(",")+"]":"{"+Object.keys(v).sort().map(k=>JSON.stringify(k)+":"+cpKey(v[k])).join(",")+"}";
const hex=v=>typeof v==="string"&&/^[a-f0-9]{64}$/.test(v);
async function sha(a){const b=typeof a==="string"?new TextEncoder().encode(a):a;return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),x=>x.toString(16).padStart(2,"0")).join("");}
let progressSeq=0,committed=0,block=0;
function progress(phase,ordinal=-1,extra=0){check(++progressSeq<=2048,"bounded status packets");self.postMessage({kind:"progress",seq:progressSeq,phase,ordinal,block,committed,extra,events:events.length});}
async function adapterDevice(){const a=await navigator.gpu.requestAdapter();check(isSoftware(a),"software witness adapter");const d=await a.requestDevice();const l=d.limits;return {d,limits:{storage:l.maxStorageBufferBindingSize,buffer:l.maxBufferSize,groups:l.maxComputeWorkgroupsPerDimension,bindings:l.maxStorageBuffersPerShaderStage}};}
function empty(py){check(registry.activeProxies===0&&liveProxyAtNative===0&&py.runPython("len(__import__('control_lab.core.optimal_webgpu_rvi_selective_train_session',fromlist=['_sessions'])._sessions)")==0,"native session/proxy cleanup");}
function cleanup(py,t,expect=true){const a=t.filter(e=>e[0]==="new").map(e=>e[1]).sort((x,y)=>x-y),b=t.filter(e=>e[0]==="destroy").map(e=>e[1]).sort((x,y)=>x-y);eq(a,b,"negative buffer cleanup");check(!expect||a.length===21,"negative actual full allocations");empty(py);}
const publicIdentity=i=>Object.fromEntries(Object.entries(i).filter(([k])=>k!=="owner"&&k!=="token"));
function f1Witness(py){
 check(registry.activeProxies===0,"F1 no active proxy");
 const w=JSON.parse(py.runPython("(__import__('json').dumps([{'identity':{k:v for k,v in s._identity.items() if k not in ('owner','token')},'status':s.status(),'total':s.reservation.total_bytes,'capacity':s.reservation.capacity,'graph':s.reservation.graph_nodes,'requested':s.reservation.requested_cap,'limits':dict(s.reservation.base_reservation.device_limits)} for s in __import__('control_lab.core.optimal_webgpu_rvi_selective_train_session',fromlist=['_sessions'])._sessions.values()]))"));
 check(w.length===1,"F1 live exactly one");
 const l=nativeDevice.limits,limits={max_buffer_size:l.maxBufferSize,max_storage_binding:l.maxStorageBufferBindingSize,max_workgroups:l.maxComputeWorkgroupsPerDimension,max_invocations:l.maxComputeInvocationsPerWorkgroup,max_workgroup_size_x:l.maxComputeWorkgroupSizeX,max_storage_buffers:l.maxStorageBuffersPerShaderStage};
 check(cpKey(w[0].limits)===cpKey(limits),"F1 native device limits");return w[0];
}
function pack6(a){finite(a,P);let pos=0;return shapes.map(sh=>{if(sh.length===1){const r=Array.from(a.slice(pos,pos+sh[0]));pos+=sh[0];return r;}const r=[];for(let j=0;j<sh[0];j++){r.push(Array.from(a.slice(pos,pos+sh[1])));pos+=sh[1];}return r;});}

let capture=null,arm=null,handles={},createdOrder=[],faultEvidence=null,packMaps=0;
function reset(){events.length=0;capture=null;arm=null;handles={};createdOrder=[];faultEvidence=null;packMaps=0;inject=null;}
function suiteHooks(){
 wrap("GPUDevice","createBuffer",function(o,a){const b=originalCall(o,this,a);createdOrder.push(b);return b;});
 wrap("GPUQueue","writeBuffer",function(o,a){
  const ix=createdOrder.indexOf(a[0]);const data=a[2],scale=ArrayBuffer.isView(data)?data.BYTES_PER_ELEMENT:1,offset=(a[3]??0)*scale,size=a[4]===undefined?data.byteLength-offset:a[4]*scale;
  if(capture&&[1,5,7,12].includes(ix)&&a[1]===0&&!capture.has(ix)){
   const b=ArrayBuffer.isView(data)?new Uint8Array(data.buffer,data.byteOffset+offset,size):new Uint8Array(data,offset,size);capture.set(ix,b.slice());
  }
  return originalCall(o,this,a);
 });
 wrap("GPUQueue","submit",function(o,a){
  if(arm&&!arm.hit){
   const ids=a[0].map(c=>id(commands,c));const has=name=>events.some(e=>e[0]==="dispatch"&&ids.includes(e[1])&&e[2]===name);
   const copies=events.filter(e=>e[0]==="copy"&&ids.includes(e[1]));
   if(arm.mode==="unresolved"&&copies.some(e=>e[2]===id(buffers,createdOrder[12])&&e[4]===id(buffers,createdOrder[1])&&e[6]===4*P)){
    // Predeclared synthetic nonzero 2^-31 h0 constant: actual shader must
    // refuse DS sign (not an injected status code). Other h/k biases fixed1.
    const p=new Float32Array(P);p[84]=2**-31;p.fill(1,85,98);p.fill(1,294,308);
    this.writeBuffer(createdOrder[12],0,p);arm.hit=true;
   }else if(arm.mode==="nan_second_pack"&&packMaps===1&&has("pack")){
    this.writeBuffer(createdOrder[12],0,Float32Array.of(NaN));arm.hit=true;
   }else if(["teacher_command","teacher_mask","guard_meta","lane_witness"].includes(arm.mode)&&has("validate_meta_rows")){
    const [idx,off,data]=arm.mode==="teacher_command"?[8,84,Float32Array.of(2)]:arm.mode==="teacher_mask"?[8,4,Float32Array.of(2)]:arm.mode==="guard_meta"?[19,97*4,Float32Array.of(1)]:[20,8*4,Uint32Array.of(0xff000000)];
    this.writeBuffer(createdOrder[idx],off,data);arm.hit=true;
   }
  }
  return originalCall(o,this,a);
 });
 // Negative-only: actual ordered 4B COPY after validator, before scan.
 // Use existing perm scratch (COPY_SRC/DST) before any permutation/optimizer.
 wrap("GPUCommandEncoder","beginComputePass",function(o,a){
  if(arm?.mode==="unknown_status"&&!arm.hit){
   const enc=id(encoders,this);
   if(events.some(e=>e[0]==="dispatch"&&e[1]===enc&&e[2]==="validate_meta_rows")){
    nativeDevice.queue.writeBuffer(createdOrder[11],0,Uint32Array.of(7));
    this.copyBufferToBuffer(createdOrder[11],0,createdOrder[13],0,4);
    arm.encoder=enc;arm.hit=true;
   }
  }
  return originalCall(o,this,a);
 });
 wrap("GPUBuffer","mapAsync",function(o,a){
  const n=a[2]??-1;if(n===PACK)packMaps++;
  const p=originalCall(o,this,a);
  if(arm?.mode==="timeout_progress"&&!arm.hit&&n===PROGRESS){arm.hit=true;Promise.resolve(p).catch(()=>{});return new Promise(()=>{});}
  if(arm?.mode==="loss_commit"&&!arm.hit&&n===PACK){arm.hit=true;nativeDevice.destroy();}
  return p;
 });
 wrap("GPUBuffer","getMappedRange",function(o,a){
  const b=originalCall(o,this,a);
  if(arm?.mode==="progress_corrupt"&&!arm.hit&&b.byteLength===PROGRESS){arm.hit=true;new Uint32Array(b)[11]=1;}
  if(["unresolved","unknown_status"].includes(arm?.mode)&&arm.hit&&b.byteLength===PROGRESS){const p=new Uint32Array(b);faultEvidence={error:p[11],processed:p[0],unresolved:p[22],batches:p[16],clock:p[6],initialVjp:p[14]};}
  return b;
 });
}
async function initialBytes(fx){
 check(capture?.size===4,"initial native uploads captured");
 const mb=capture.get(1),phy=capture.get(5),split=capture.get(7),network=capture.get(12);
 const got={model_physics:await sha(mb.subarray(0,4*(fx.graph+43))),model_params:await sha(mb.subarray(4*(fx.graph+43))),physics:await sha(phy),split:await sha(split),network:await sha(network)};
 eq(got,fx.upload_hashes,"native uploaded exact initial physics/split/params");capture=null;return got;
}
let acknowledged=null;
function transferBoundary(ordinal,meta,bytes){
 check(acknowledged===null,"one packet in flight");
 return new Promise((resolve,reject)=>{
  acknowledged={ordinal,resolve,reject};self.postMessage({kind:"boundary",meta,bytes},[bytes.buffer]);
 });
}
function ack(e){
 const a=e.data;
 if(a?.kind!=="ack")return false;
 if(!acknowledged||a.ordinal!==acknowledged.ordinal||a.persisted!==true){acknowledged?.reject(new GateError("transport ack"));acknowledged=null;return true;}
 const p=acknowledged;acknowledged=null;p.resolve();return true;
}

async function positive(py,fx,opt){
 reset();stage="resident_training";capture=new Map();
 const abort=new AbortController(),session=await openPrivateRVT(py,registry,fx.raw,{...opt,signal:abort.signal});
 const verifier=createVerifier(fx.graph,fx.updates),identity=publicIdentity(session.info.identity),init=f1Witness(py),reserve=fx.reserve;
 check(init.total===reserve&&init.capacity===C&&init.graph===fx.graph&&init.requested===opt.maxBytes&&init.status.state==="ready"&&init.status.clock===0&&init.status.committed===0,"F1 initial reservation");
 check(cpKey(identity)===cpKey(init.identity)&&identity.raw_hash===fx.bridge_raw_hash&&identity.typed_hash===fx.typed_hash&&session.softwareDiagnostic===true,"F1 initial exact raw and typed identity");
 const initial=init.status.checkpoint_digest;check(hex(initial),"initial digest");
 let prior=initial,uploads=null,seen=0,lastClock=0,history=[],firstPack=null;
 const boundaries=[],blocks=[];
 let result=null;
 try{
  for(let j=0;j<fx.updates/2;j++){
   block=j;progress("block_start",seen);const timer=setTimeout(()=>abort.abort(),285000);
   try{
    result=await session.trainBlock({
     onProgress:p=>{
      check(registry.activeProxies===0&&p.error===0&&Number.isFinite(p.loss),"reduced progress");
      const w=f1Witness(py);check(w.status.committed===p.updates&&w.status.clock<=p.clock&&w.status.state===(p.updates===fx.updates?"complete":"active")&&cpKey(w.identity)===cpKey(identity),"actual F1 progress");
     },
     onBoundary:async e=>{
      const state=f1Witness(py),full=e.kind==="update",n=full?S:N;
      check(e.ordinal===seen&&e.prior===prior&&e.checkpoint.update===(full?seen+1:fx.updates)&&cpKey(e.checkpoint.identity)===cpKey(identity),"actual boundary");
      check(state.status.checkpoint_digest===e.checkpoint.digest&&state.status.clock===e.checkpoint.clock&&state.status.committed===e.checkpoint.update&&cpKey(state.identity)===cpKey(identity),"F1 actual committed checkpoint");
      check(state.status.state===(e.checkpoint.update===fx.updates?"complete":"ready")&&state.status.generation===e.checkpoint.update,"F1 generation/state");
      const tr=verifier.verify(events,e);events.length=0;
      if(seen===0)uploads=await initialBytes(fx);
      check(e.checkpoint.history.length===e.checkpoint.update&&cpKey(e.checkpoint.history.slice(0,history.length))===cpKey(history),"actual F1 history continuity");
      let historyEntry=null;
      if(full){historyEntry=e.checkpoint.history.at(-1);history.push(historyEntry);check(historyEntry.prior===prior&&historyEntry.permutation_hash===e.permutationHash&&historyEntry.clock===e.checkpoint.clock&&e.progress.clock===lastClock,"actual history entry");}
      else{check(e.checkpoint.digest===prior&&e.checkpoint.clock===lastClock&&e.progress.clock===lastClock,"final frozen checkpoint");}
      check(e.progress.processed===n&&e.progress.error===0&&e.progress.unresolved===0&&e.progress.batches===0&&!e.progress.unchanged,"actual teacher progress");
      if(full){check(e.pack instanceof Uint8Array&&e.pack.byteLength===PACK&&e.permutation instanceof Uint32Array&&e.permutation.length===e.progress.active&&hex(e.permutationHash)&&e.checkpoint.clock===lastClock+Math.ceil(e.progress.active/64),"actual pack/perm");if(seen===0)firstPack=await sha(e.pack);}
      else check(e.pack===null&&e.permutation===null&&e.permutationHash===null,"final no pack/perm");
      finite(e.rows,24*n);finite(e.telemetry,4*n);finite(e.metadata,100*n);check(e.witness instanceof Uint32Array&&e.witness.length===9*n,"actual compact witness");
      const arrays=[...(full?[e.pack,e.permutation]:[]),e.rows,e.telemetry,e.metadata,e.witness];
      const bytes=new Uint8Array(sum(arrays.map(a=>a.byteLength)));let at=0;
      for(const a of arrays){bytes.set(new Uint8Array(a.buffer,a.byteOffset,a.byteLength),at);at+=a.byteLength;}
      const hash=await sha(bytes),historySha=await sha(cpKey(history));
      const metadata={ordinal:seen,kind:e.kind,checkpoint:{identity,digest:e.checkpoint.digest,prior:e.prior,update:e.checkpoint.update,clock:e.checkpoint.clock,history_entry:historyEntry,history_sha:historySha},permutation_hash:e.permutationHash,permutation_count:e.permutation?.length??0,progress:e.progress,sha256:hash};
      check(bytes.byteLength<=2*1024**2&&new TextEncoder().encode(JSON.stringify(metadata)).length<=16*1024,"audit record bound");
      boundaries.push({ordinal:seen,sha256:hash,digest:e.checkpoint.digest,clock:e.checkpoint.clock,progress:e.progress,native:tr,snapshot_hash:history.at(-1)?.snapshot_hash??null,targets_hash:history.at(-1)?.targets_hash??null});
      await transferBoundary(seen,metadata,bytes);
      prior=e.checkpoint.digest;lastClock=e.checkpoint.clock;seen++;committed=e.checkpoint.update;
      progress("boundary_ack",seen);
     }
    });
   }finally{clearTimeout(timer);}
   check(result.status===(j===fx.updates/2-1?"complete":"continue")&&result.reason===null&&result.stopReason==="updates"&&result.completed===2*(j+1),"resident block completed");
   check(result.checkpoint.digest===prior&&result.checkpoint.clock===lastClock&&result.softwareDiagnostic===true,"resident block checkpoint");
   blocks.push({block:j,completed:result.completed,clock:lastClock,digest:prior});progress("block_done",seen);
  }
  check(seen===fx.updates+1&&boundaries.length===seen&&hex(prior),"all boundaries");
 }finally{session.close();}
 const native=verifier.close(events),c=session.counters;
 empty(py);
 check(c.kernel.modelUploads===1&&c.kernel.physicsUploads===1&&c.kernel.dispatches===native.teacherDispatches&&c.kernel.uploadBytes+ c.trainer.uploadBytes===native.uploadBytes,"native kernel counters");
 check(c.kernel.buffersCreated===7&&c.kernel.buffersDestroyed===7&&c.trainer.buffersCreated===14&&c.trainer.buffersDestroyed===14&&c.kernel.allocatedBytes+c.trainer.allocatedBytes===native.allocatedBytes&&c.kernel.pipelineCreates+c.trainer.pipelineCreates===10,"native lifecycle counters");
 for(const k of ["teacherChunks","teacherDispatches","witnessDispatches","validatorDispatches","minibatches","progressPackets","progressBytes","checkpointReads","checkpointBytes","diagnosticReads","diagnosticBytes","witnessDiagnosticReads","witnessDiagnosticBytes","maps","copies","copyBytes","submits","teacherRetentions","frozenCopies","dispatch"])check(c.trainer[k==="dispatch"?"dispatches":k]===native[k],"trainer native counters "+k);
 check(c.trainer.writes+2===native.writes&&native.downloadBytes===native.progressBytes+native.checkpointBytes+native.diagnosticBytes+native.witnessDiagnosticBytes,"native transport counts");
 return {native,counters:c,boundaries,blocks,identity,initial_checkpoint:initial,reservation:reserve,uploads,final_clock:lastClock,final_digest:prior,first_pack_sha:firstPack,first_clock:boundaries[0].clock};
}
const reasons={nan_second_pack:"invalid_readback",timeout_progress:"timeout",loss_commit:"device_lost",cancel_chunks:"cancelled",progress_corrupt:"invalid_readback",teacher_command:"invalid_readback",teacher_mask:"invalid_readback",guard_meta:"invalid_readback",lane_witness:"invalid_readback",unknown_status:"invalid_readback",unresolved:"numerically_uncertain"};
async function fault(py,fx,opt,pos,mode){
 reset();stage="fault_"+mode;progress(stage);
 const abort=new AbortController();arm={mode,hit:false};
 const session=await openPrivateRVT(py,registry,fx.raw,{...opt,signal:abort.signal,runTimeoutMs:mode==="timeout_progress"?1000:runMs});
 const initial=session.status().checkpoint_digest;
 let r,retained=null,retainedHistory=null;
 try{r=await session.trainBlock({onProgress:()=>{if(mode==="cancel_chunks"&&!arm.hit){arm.hit=true;abort.abort();}},
  ...(mode==="nan_second_pack"?{onBoundary:async e=>{
   check(e.ordinal===0&&e.checkpoint.update===1&&await sha(e.pack)===pos.first_pack_sha,"fault reproduced actual first committed pack");
   retained=e.checkpoint.digest;retainedHistory=e.checkpoint.history;
  }}:{})});}
 finally{session.close();}
 const expected=reasons[mode],last=mode==="nan_second_pack"?1:0;
 check(arm.hit&&r.status==="failed"&&r.reason===expected&&r.completed===last,"typed native fault");
 check(r.checkpoint.update===last&&r.checkpoint.clock===(last?pos.first_clock:0)&&r.checkpoint.digest===(last?retained:initial)&&(!last||cpKey(r.checkpoint.history)===cpKey(retainedHistory)),"fault last complete checkpoint");
 if(mode==="unresolved")check(faultEvidence?.error===8&&faultEvidence.unresolved>0&&faultEvidence.processed===1280&&faultEvidence.batches===0&&faultEvidence.clock===0&&!count(events.filter(e=>e[0]==="dispatch"&&["regression","adam","pack"].includes(e[2])),"dispatch"),"actual unresolved native scan");
 if(mode==="unknown_status"){
  const enc=arm.encoder,ordered=events.filter(e=>e[1]===enc&&["dispatch","copy"].includes(e[0]));
  check(ordered.length===4&&ordered[0][0]==="dispatch"&&ordered[0][2]==="validate_meta_rows"&&ordered[1][0]==="copy"&&ordered[1][2]===id(buffers,createdOrder[11])&&ordered[1][3]===0&&ordered[1][4]===id(buffers,createdOrder[13])&&ordered[1][5]===0&&ordered[1][6]===4&&ordered[2][0]==="dispatch"&&ordered[2][2]==="scan"&&ordered[3][0]==="copy","actual noncanonical status injection order");
  check(faultEvidence?.error===16&&faultEvidence.processed===1280&&faultEvidence.batches===0&&faultEvidence.clock===0&&!events.some(e=>e[0]==="dispatch"&&["regression","adam","pack"].includes(e[2])),"actual unknown status native refusal");
 }
 cleanup(py,events);
 return {reason:expected,last_update:last,hit:true,...(["unresolved","unknown_status"].includes(mode)?{scan:faultEvidence}:{}),...(mode==="unknown_status"?{status_copy_bytes:4}:{})};
}
function reason(e){return e?.reason??e?.code??(String(e?.message??"").includes("RESOURCE_LIMIT")?"RESOURCE_LIMIT":null);}
async function refused(fn,allowed){let got=null;try{await fn();}catch(e){got=reason(e);}check(allowed.includes(got),"typed refusal");return got;}
async function refusals(py,fx,opt){
 const out={};
 for(const [label,partial,want] of [["cap0",{maxBytes:0},["resource_limit"]],["capInsufficient",{maxBytes:fx.reserve-1},["resource_limit","RESOURCE_LIMIT"]],["softwareRefused",{allowSoftwareDiagnostic:false,initTimeoutMs:30000},["software_refused"]]]){
  reset();out[label]=await refused(()=>openPrivateRVT(py,registry,fx.raw,{...opt,...partial}),want);check(count(events,"new")===0,"preflight alloc none");empty(py);
 }
 // Real Pyodide/F1 contract negative limits, explicitly structural.
 // Device limits cannot be made falsely physical by overriding WebGPU. No
 // native adapter allocation or dispatch is attempted in these three arms.
 reset();const limitsScript=`def _f9_limit_arms():
 import json
 from control_lab.core import optimal_webgpu_rvi_selective_train_session as _rv
 _raw=json.loads(${JSON.stringify(JSON.stringify(fx.raw))})
 _base=dict(capacity=256,max_bytes=64*1024**2,max_buffer_size=134217728,max_storage_binding=134217728,max_workgroups=65535,max_invocations=256,max_workgroup_size_x=256,max_storage_buffers=8)
 _hits=[]
 for _extra in ({'max_storage_buffers':7},{'max_workgroups':66},{'max_storage_binding':652799}):
  try:
   _rv.begin_rvt_session('f9_limit_negative',_raw,**(_base|_extra))
  except Exception as e:
   _hits.append(str(getattr(e,'code',''))=='RESOURCE_LIMIT' and not _rv._sessions)
 return json.dumps(_hits)
_f9_limit_scalar=_f9_limit_arms()
del _f9_limit_arms
_f9_limit_scalar`;
 eq(JSON.parse(py.runPython(limitsScript)),[true,true,true],"F1 real structural device limit refusals");check(events.length===0,"limit tests no native operations");empty(py);
 out.storageLimitStructural=true;out.groupsLimitStructural=true;out.bindingLimitStructural=true;
 reset();const s=await openPrivateRVT(py,registry,fx.raw,opt);
 try{
  // F1 direct stale/foreign witnesses against an actually ACTIVE ticket.
  // Secret owner/token stay in local Python function and never leave Worker.
  const script=`def _f9_private_negative():
 import json,copy
 from control_lab.core import optimal_webgpu_rvi_selective_train_session as _rv
 _ss=next(iter(_rv._sessions.values()))
 _id=_ss._identity
 _prior=_ss.status()
 _ticket=copy.deepcopy(_ss._pending['ticket'])
 _ticket['generation']+=1
 _ok=[]
 try:
  _rv.rvt_status('wrong',_id['token'])
 except Exception as e:
  _ok.append(str(getattr(e,'code',''))=='VALIDATION_ERROR')
 try:
  _rv.rvt_permutation(_id['owner'],_id['token'],_ticket,1024,96,validation_unchanged=False)
 except Exception as e:
  _ok.append(str(getattr(e,'code',''))=='VALIDATION_ERROR')
 return json.dumps(_ok+[_prior==_ss.status(),_ss._pending['permutation'] is None])
_f9_scalar=_f9_private_negative()
del _f9_private_negative
_f9_scalar`;
  let hit=false;
  const ctl=new AbortController();
  const pending=s.trainBlock({onProgress:()=>{
   const before=events.length;
   eq(JSON.parse(py.runPython(script)),[true,true,true,true],"F1 active stale/foreign direct");check(events.length===before,"invalid capability no native dispatch");
   hit=true;ctl.abort();s.close("cancelled");
  }});
  out.parallel=await refused(()=>s.trainBlock(),["unsupported_profile"]);
  out.stale=true;out.foreign=true;
  const q=await pending;check(q.status==="failed"&&q.completed===0&&ctl.signal.aborted&&hit,"parallel primary native activity");
 }finally{s.close();}
 cleanup(py,events);check(count(events.filter(e=>e[0]==="dispatch"),"dispatch")>0,"parallel valid native call");
 return out;
}
async function continuationFault(py,fx,opt,pos){
 reset();stage="fault_continuation_cancel";progress("continuation_fault_start");
 const ctl=new AbortController(),s=await openPrivateRVT(py,registry,fx.raw,{...opt,signal:ctl.signal});
 let first,second,hit=false;
 try{
  let timer=setTimeout(()=>ctl.abort(),285000);
  try{first=await s.trainBlock();}
  finally{clearTimeout(timer);}
  check(first.status==="continue"&&first.completed===2&&first.checkpoint.clock===48&&s.status().checkpoint_digest===first.checkpoint.digest,"supplemental first two actual commits");
  const h=first.checkpoint.history.at(-1),p=pos.boundaries[1];
  check(h.snapshot_hash===p.snapshot_hash&&h.targets_hash===p.targets_hash,"supplemental same numerical commit");
  progress("continuation_fault_block_done");
  timer=setTimeout(()=>ctl.abort(),285000);
  try{second=await s.trainBlock({onProgress:p=>{check(p.updates===2&&p.clock===48&&p.batches===0&&p.processed===1280,"supplemental third actual teacher");hit=true;ctl.abort();}});}
  finally{clearTimeout(timer);}
  check(hit&&second.status==="failed"&&second.reason==="cancelled"&&second.completed===2&&second.checkpoint.digest===first.checkpoint.digest&&second.checkpoint.clock===48&&cpKey(second.checkpoint.history)===cpKey(first.checkpoint.history),"supplemental preserved last complete");
 }finally{s.close();}
 const dispatch=events.filter(e=>e[0]==="dispatch").map(e=>e[2]);
 check(dispatch.filter(x=>x==="adam").length===48&&dispatch.filter(x=>x==="regression").length===48&&dispatch.filter(x=>x==="pack").length===2&&dispatch.filter(x=>x==="pack_witness").length===19&&dispatch.filter(x=>x==="validate_meta_rows").length===5,"supplemental no partial work");
 cleanup(py,events);
 return {reason:"cancelled",last_update:2,clock:48,teacher_chunks:19,validator_dispatches:5,minibatches:48,checkpoint_reads:2,hit:true};
}
async function q01Refusals(py,fx,opt){
 stage="fault_q01_refusals";progress(stage);const out={};
 for(const [label,extra,allowed] of [["q01CapInsufficient",{maxBytes:fx.reserve-1},["resource_limit","RESOURCE_LIMIT"]],["q01SoftwareRefused",{allowSoftwareDiagnostic:false,initTimeoutMs:30000},["software_refused"]]]){
  reset();out[label]=await refused(()=>openPrivateRVT(py,registry,fx.raw,{...opt,...extra}),allowed);check(count(events,"new")===0,"Q01 refused before allocation");empty(py);
 }
 return out;
}
async function negativeSuite(py,fx,opt,pos){
 if(fx.updates===40){
  if(fx.seed===0)return {continuation_cancel:await continuationFault(py,fx,opt,pos)};
  if(fx.seed===9)return await q01Refusals(py,fx,opt);
  return {};
 }
 const roster={"ring:0":["nan_second_pack"],"ring:9":["timeout_progress","unresolved"],"ring:17":["loss_commit","unknown_status"],"vant:0":["cancel_chunks","progress_corrupt"],"vant:9":["lane_witness"],"vant:17":["teacher_command","teacher_mask","guard_meta"]};
 const key=fx.profile+":"+fx.seed,out={};
 for(const mode of roster[key])out[mode]=await fault(py,fx,opt,pos,mode);
 if(key==="vant:9")Object.assign(out,await refusals(py,fx,opt));
 return out;
}
async function mini(py,fx,opt){
 reset();stage="isolated_minibatch";progress(stage);
 const r=await diagnosePrivateRVTMinibatch(py,registry,fx.raw,opt,fx.diagnostic.scores,fx.diagnostic.rows);
 check(r.softwareDiagnostic===true&&r.clock===1&&Number.isFinite(r.loss),"actual mini diagnostic");
 const dispatch=events.filter(e=>e[0]==="dispatch").map(e=>e[2]),maps=count(events,"map"),bytes=sum(events.filter(e=>e[0]==="map").map(e=>e[4]));
 eq(dispatch,["regression","adam"],"mini real native regression Adam");check(maps===3&&bytes===128+4*P*4,"mini readbacks");
 cleanup(py,events);
 return {data:{loss:r.loss,clock:r.clock,params:pack6(r.params),moments:pack6(r.moments),variances:pack6(r.variances),gradients:pack6(r.gradient)},native:{dispatch,maps,bytes}};
}
self.addEventListener("unhandledrejection",()=>errors++);
let started=false;
self.addEventListener("message",async e=>{
 if(ack(e))return;
 if(started)return;
 started=true;
 try{
  check(e.data==="rvt-gate","private invocation");install();suiteHooks();
  stage="adapter";software=isSoftware(await navigator.gpu.requestAdapter());check(software&&isSecureContext&&(Object.prototype.toString.call(self)==="[object DedicatedWorkerGlobalScope]"||self.constructor?.name==="DedicatedWorkerGlobalScope"),"real dedicated software");progress("adapter");
  stage="pyodide";const {loadPyodide}=await import("/dist/pyodide/pyodide.mjs");const py=await loadPyodide({indexURL:"/dist/pyodide/"});await py.loadPackage(["numpy","scipy","/dist/wheels/control_lab-1.0.0-py3-none-any.whl"]);registry=new PyProxyRegistry();
  const fx=await fetch("/session_fixture.json").then(r=>{check(r.ok,"fixture fetch");return r.json();});
  check([2,40].includes(fx.updates),"worker roster");
  const opt={capacity:C,maxBytes:fx.updates===40?96*1024**2:64*1024**2,allowSoftwareDiagnostic:true,initTimeoutMs:initMs,runTimeoutMs:runMs};
  const pos=await positive(py,fx,opt);const neg=await negativeSuite(py,fx,opt,pos);
  const d=await mini(py,fx,opt);
  let witness=null;
  if(fx.witnesses){reset();const w=await witnessGate(fx);witness=w;empty(py);}
  check(errors===0&&liveProxyAtNative===0,"no native errors or proxy leaks");stage="complete";progress(stage);
  self.postMessage({kind:"complete",success:true,software:true,stage,profile:fx.profile,seed:fx.seed,workload:fx.updates===2?"u2":"u40",...pos,neg,actualDiag:d.native,privateDiag:d.data,privateWitness:witness?.records??null,witnessNative:witness?.reports??null,proxies:registry.activeProxies,remaining_python:0,native_errors:errors,liveProxyAtNative});
 }catch(e){self.postMessage({kind:"complete",success:false,software,stage,reason:reason(e)??"gate_failure",check:e instanceof GateError?e.label:String(e?.message??"").match(/^[A-Za-z0-9 _/-]{1,64}$/)?.[0]??null});}
 finally{for(const f of restore.reverse())f();}
});
