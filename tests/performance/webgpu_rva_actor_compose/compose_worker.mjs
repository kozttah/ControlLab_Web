// Appended to exact accepted RVT native prelude and worker helpers before positive().
import {trainPrivateRVACompose} from "/gate/compose.js";
import {verifyComposition} from "/gate/compose_native.mjs";
const bytes=x=>new Uint8Array(x.buffer,x.byteOffset,x.byteLength).slice();
const sameBytes=(a,b)=>a instanceof Uint8Array&&b instanceof Uint8Array&&a.length===b.length&&a.every((v,i)=>v===b[i]);
const CAP=96*1024**2;
let composeTrace=false,actualWrites=[],actualReads=[],mode="lean",faultHit=false,actorFirst=false,layout=null;
function captureHooks(){
 wrap("GPUDevice","createBuffer",function(o,a){if(composeTrace)check(this===nativeDevice,"same_device_allocation");return originalCall(o,this,a);});
 wrap("GPUDevice","createCommandEncoder",function(o,a){if(composeTrace)check(this===nativeDevice,"same_device_encoder");return originalCall(o,this,a);});
 wrap("GPUQueue","writeBuffer",function(o,a){
  if(composeTrace){
   check(this===nativeDevice.queue,"same_device_write");const data=a[2],scale=ArrayBuffer.isView(data)?data.BYTES_PER_ELEMENT:1;
   const off=(a[3]??0)*scale,n=a[4]===undefined?data.byteLength-off:a[4]*scale;
   const view=ArrayBuffer.isView(data)?new Uint8Array(data.buffer,data.byteOffset+off,n):new Uint8Array(data,off,n);
   actualWrites.push({index:events.length,buffer:id(buffers,a[0]),bytes:view.slice()});
  }
  return originalCall(o,this,a);
 });
 wrap("GPUQueue","submit",function(o,a){
  if(composeTrace)check(this===nativeDevice.queue,"same_device_submit");
  const r=originalCall(o,this,a);
  if(composeTrace&&actorFirst&&mode==="device_loss"&&!faultHit){faultHit=true;nativeDevice.destroy();}
  return r;
 });
 wrap("GPUBuffer","mapAsync",function(o,a){
  const p=originalCall(o,this,a);
  if(composeTrace&&actorFirst&&mode==="timeout"&&!faultHit&&a[2]===5472){
   faultHit=true;Promise.resolve(p).catch(()=>{});return new Promise(()=>{});
  }
  return p;
 });
 wrap("GPUBuffer","getMappedRange",function(o,a){
  const v=originalCall(o,this,a);
  if(composeTrace){
   if(!faultHit&&mode==="bad_pre"&&v.byteLength===66560){faultHit=true;new Uint32Array(v)[66528/4+5]=1;}
   if(!faultHit&&mode==="bad_post"&&v.byteLength===66560&&actualReads.filter(r=>r.bytes.length===66560).length===1){faultHit=true;new Uint32Array(v)[66528/4+5]=1;}
   if(!faultHit&&mode==="bad_pack"&&actorFirst&&v.byteLength===5472){faultHit=true;new Float32Array(v)[0]=NaN;}
   // Underlying pinned observer records range before returning; index of
   // that event, not a self-reported candidate counter.
   actualReads.push({index:events.length-1,buffer:id(buffers,this),bytes:new Uint8Array(v).slice()});
  }
  return v;
 });
}
function primitive(py,code){
 check(registry.activeProxies===0,"python_before_scalar");
 const v=py.runPython(code);
 if(typeof v!=="string"&&typeof v!=="boolean"){v?.destroy?.();throw Error("python_scalar_required");}
 check(registry.activeProxies===0,"python_after_scalar");return v;
}
function setupPrivate(py){
 return primitive(py,`import json as _f9json
from control_lab.core import optimal_webgpu_rva_compose_session as _f9c
from control_lab.core import optimal_webgpu_rvi_selective_train_session as _f9s
from control_lab.core import optimal_webgpu_rva_session as _f9a
from control_lab.diagnostics import ValidationError, ResourceLimitError
def _f9reject(f):
 try:
  f()
 except (ValidationError,ResourceLimitError):
  return True
 return False
def _f9incomplete():
 global _f9_owner,_f9_source
 src=next(iter(_f9s._sessions.values()))
 i=src._identity
 _f9_owner,_f9_source=i["owner"],i["token"]
 _kwargs=dict(max_bytes=96*1024**2,max_buffer_size=134217728,max_storage_binding=134217728,max_workgroups=65535,max_invocations=256,max_workgroup_size_x=256,max_storage_buffers=8,audit=False)
 before=src.status()
 rejected=_f9reject(lambda:_f9c.begin_rva_compose(i["owner"],i["token"],b"",{},**_kwargs))
 return rejected and src.status()==before and not _f9c._sessions and _f9c._consumed_source_hash is None
def _f9live():
 global _f9_actor
 src=next(iter(_f9s._sessions.values()))
 a=next(iter(_f9c._sessions.values()))
 i=src._identity
 t=a.token
 _f9_actor=t
 own=i["owner"]
 before=_f9c.rva_compose_status(own,t)
 _kwargs=dict(max_bytes=96*1024**2,max_buffer_size=134217728,max_storage_binding=134217728,max_workgroups=65535,max_invocations=256,max_workgroup_size_x=256,max_storage_buffers=8,audit=False)
 foreign=_f9reject(lambda:_f9c.rva_compose_status("foreign",t))
 duplicate=_f9reject(lambda:_f9c.begin_rva_compose(own,i["token"],b"",{},**_kwargs))
 stale=_f9reject(lambda:_f9c.rva_compose_order_bytes(own,t,{}))
 return _f9json.dumps(dict(foreign=foreign,duplicate=duplicate,stale=stale,unchanged=_f9c.rva_compose_status(own,t)==before))
def _f9empty():
 return not _f9s._sessions and not _f9c._sessions and not _f9a._sessions
def _f9closed():
 _kwargs=dict(max_bytes=96*1024**2,max_buffer_size=134217728,max_storage_binding=134217728,max_workgroups=65535,max_invocations=256,max_workgroup_size_x=256,max_storage_buffers=8,audit=False)
 src=_f9reject(lambda:_f9s.rvt_status(_f9_owner,_f9_source))
 dup=_f9reject(lambda:_f9c.begin_rva_compose(_f9_owner,_f9_source,b"",{},**_kwargs))
 actor=True if "_f9_actor" not in globals() else _f9reject(lambda:_f9c.rva_compose_status(_f9_owner,_f9_actor))
 return src and dup and actor and _f9empty()
True`);
}
async function admissions(py,fx,opt){
 const out={};
 for(const [name,extra,expected] of [["soft",{allowSoftwareDiagnostic:false,initTimeoutMs:30000},"software_refused"],["zero",{maxBytes:0},"resource_limit"],
   ["lean_cap",{audit:false,maxBytes:77030943},"resource_limit"],["audit_cap",{audit:true,maxBytes:82416543},"resource_limit"]]){
  reset();const result=await trainPrivateRVACompose(py,registry,fx.raw,{...opt,...extra});
  check(result.status==="failed"&&result.reason===expected&&result.cleanup&&count(events,"device")===0&&count(events,"new")===0&&primitive(py,"_f9empty()")===true,"actual_compose_admission");
  out[name]=expected;
 }
 return out;
}
async function compose(py,fx,opt){
 reset();stage="resident_training";capture=new Map();composeTrace=false;actualWrites=[];actualReads=[];faultHit=false;actorFirst=false;
 const verifier=createVerifier(fx.graph,fx.updates),ctl=new AbortController();
 let initial=null,identity=null,uploads=null,prior=null,lastClock=0,seen=0,history=[],firstPack=null,sourceIds=null,sourceFinal=null,refs=null,incomplete=false;
 const boundaries=[],blocks=[],epochPackets=[],handoffs=[];
 let result=null;
 const sourceCheck=()=>{
  const w=f1Witness(py);check(registry.activeProxies===0&&w.total===fx.reserve&&w.capacity===C&&w.graph===fx.graph&&w.requested===opt.maxBytes,"compose_source_reservation");
  check(w.identity.raw_hash===fx.bridge_raw_hash&&w.identity.typed_hash===fx.typed_hash,"compose_source_identity");
  if(identity)check(cpKey(w.identity)===cpKey(identity),"compose_source_identity_immutable");
  return w;
 };
 result=await trainPrivateRVACompose(py,registry,fx.raw,{
  ...opt,signal:ctl.signal,
  onCriticProgress:p=>{
   const w=sourceCheck();
   if(initial===null){
    check(w.status.committed===0&&w.status.clock===0&&hex(w.status.checkpoint_digest),"source_initial");
    identity=publicIdentity(w.identity);initial=prior=w.status.checkpoint_digest;
    const before=events.length;incomplete=primitive(py,"_f9incomplete()")===true;
    check(incomplete&&events.length===before,"actual_incomplete_source_refusal");
   }
   check(p.error===0&&Number.isFinite(p.loss)&&w.status.committed===p.updates&&w.status.clock<=p.clock,"compose_critic_progress");
   const b=Math.min(19,Math.floor(p.updates/2));
   if(p.updates<40&&p.updates%2===0&&p.updates===committed&&blocks.length===b&&lastBlockStart!==b){
    block=b;lastBlockStart=b;progress("block_start",seen);
   }
  },
  onCriticBoundary:async e=>{
   const w=sourceCheck(),full=e.kind==="update",n=full?S:N;
   check(e.ordinal===seen&&e.prior===prior&&e.checkpoint.update===(full?seen+1:40)&&cpKey(e.checkpoint.identity)===cpKey(identity),"compose_critic_boundary");
   check(w.status.checkpoint_digest===e.checkpoint.digest&&w.status.clock===e.checkpoint.clock&&w.status.committed===e.checkpoint.update&&w.status.generation===e.checkpoint.update,"compose_committed_source");
   check(w.status.state===(e.checkpoint.update===40?"complete":"ready"),"compose_source_state");
   const tr=verifier.verify(events,e);events.length=0;
   if(seen===0)uploads=await initialBytes(fx);
   check(e.checkpoint.history.length===e.checkpoint.update&&cpKey(e.checkpoint.history.slice(0,history.length))===cpKey(history),"source_history");
   let he=null;
   if(full){
    he=e.checkpoint.history.at(-1);history.push(he);
    check(he.prior===prior&&he.permutation_hash===e.permutationHash&&he.clock===e.checkpoint.clock&&e.progress.clock===lastClock,"source_history_entry");
    check(e.pack instanceof Uint8Array&&e.pack.byteLength===PACK&&e.permutation instanceof Uint32Array&&e.permutation.length===e.progress.active&&hex(e.permutationHash)&&e.checkpoint.clock===lastClock+Math.ceil(e.progress.active/64),"source_native_pack");
    if(seen===0)firstPack=await sha(e.pack);
   }else{
    check(e.checkpoint.digest===prior&&e.checkpoint.clock===lastClock&&e.progress.clock===lastClock&&e.pack===null&&e.permutation===null&&e.permutationHash===null,"source_final_frozen");
    sourceFinal={digest:prior,clock:lastClock,progress:{...e.progress}};sourceIds=verifier.ids();
   }
   check(e.progress.processed===n&&e.progress.error===0&&e.progress.unresolved===0&&e.progress.batches===0&&!e.progress.unchanged,"source_teacher_progress");
   finite(e.rows,24*n);finite(e.telemetry,4*n);finite(e.metadata,100*n);check(e.witness instanceof Uint32Array&&e.witness.length===9*n,"source_native_witness");
   const arrays=[...(full?[e.pack,e.permutation]:[]),e.rows,e.telemetry,e.metadata,e.witness];
   const raw=new Uint8Array(sum(arrays.map(a=>a.byteLength)));let at=0;
   for(const a of arrays){raw.set(bytes(a),at);at+=a.byteLength;}
   const h=await sha(raw),historySha=await sha(cpKey(history));
   const meta={ordinal:seen,kind:e.kind,checkpoint:{identity,digest:e.checkpoint.digest,prior:e.prior,update:e.checkpoint.update,clock:e.checkpoint.clock,history_entry:he,history_sha:historySha},permutation_hash:e.permutationHash,permutation_count:e.permutation?.length??0,progress:e.progress,sha256:h};
   boundaries.push({ordinal:seen,sha256:h,digest:e.checkpoint.digest,clock:e.checkpoint.clock,progress:e.progress,native:tr,snapshot_hash:history.at(-1)?.snapshot_hash??null,targets_hash:history.at(-1)?.targets_hash??null});
   await transferBoundary(seen,meta,raw);prior=e.checkpoint.digest;lastClock=e.checkpoint.clock;seen++;committed=e.checkpoint.update;
   progress("boundary_ack",seen);
   if(full&&seen%2===0){
    blocks.push({block:Math.floor(seen/2)-1,completed:seen,clock:lastClock,digest:prior});
    progress("block_done",seen);
   }
   if(!full){check(seen===41&&sourceFinal.clock===960,"full_source_before_composition");composeTrace=true;stage="compose";}
  },
  onHandoff:e=>{
   const w=sourceCheck();
   check(w.status.committed===40&&w.status.clock===960&&w.status.checkpoint_digest===sourceFinal.digest,"live_frozen_source");
   check(e.phase===(handoffs.length===0?"pre":"post")&&e.witness instanceof Uint8Array&&e.witness.byteLength===66560&&e.identity.source_checkpoint_digest===sourceFinal.digest,"handoff_event");
   const observed=actualReads.filter(r=>r.bytes.length===66560).at(-1);
   check(observed&&sameBytes(observed.bytes,e.witness),"handoff_real_map_bytes");
   check(e.reservation.total_bytes===(opt.audit?82416544:77030944),"composed_modeled_reserve");
   handoffs.push({phase:e.phase,witness:bytes(e.witness),identity:e.identity,reservation:e.reservation,counters:e.counters});
   if(e.phase==="pre"){const before=events.length;refs=JSON.parse(primitive(py,"_f9live()"));check(Object.values(refs).every(v=>v===true)&&events.length===before,"actual_live_refusals");}
  },
  onActorBoundary:e=>{
   const w=sourceCheck();
   check(w.status.checkpoint_digest===sourceFinal.digest&&w.status.clock===960,"source_unchanged_during_actor");
   check(e.epoch===epochPackets.length+1&&e.order instanceof Uint32Array&&e.order.length===1534&&e.pack instanceof Uint8Array&&e.pack.length===5472&&e.staged===(e.epoch===2),"actual_actor_boundary");
   check(e.actorStatus.committed===1&&e.actorStatus.trained_epochs===e.epoch&&e.actorStatus.state===(e.epoch===2?"awaiting_post_seal":"ready")&&e.checkpoint.clock===24*e.epoch,"actor_staged_checkpoint");
   check(opt.audit?e.audit instanceof Uint32Array&&e.audit.byteLength===448800:e.audit===undefined,"actor_audit_mode");
   epochPackets.push({epoch:e.epoch,end:events.length,order:bytes(e.order),pack:bytes(e.pack),audit:e.audit?bytes(e.audit):null,checkpoint:e.checkpoint,status:e.actorStatus,counters:e.counters});
   actorFirst=true;
  },
  onActorProgress:p=>{if(mode==="cancel"&&p.epoch===1){faultHit=true;ctl.abort();}},
 });
 check(seen===41&&sourceIds&&initial&&uploads&&sourceFinal&&lastClock===960,"complete_critic_for_actor");
 const destroy=events.filter(e=>e[0]==="destroy"&&sourceIds.includes(e[1]));
 const ownerDestroy=events.filter(e=>e[0]==="device_destroy").slice(-1);
 const native=verifier.close([...destroy,...ownerDestroy]); // filter only original source close; whole lifecycle independently checked below.
 check(native.dispatch===4126&&native.submits===2221&&native.maps===894&&native.copies===2691&&native.copyBytes===80506412&&native.allocatedBytes===1570148&&native.uploadBytes===319172&&native.downloadBytes===37328704,"exact_composed_source_work");
 const c0=result.counters.critic;
 check(c0.kernel.modelUploads===1&&c0.kernel.physicsUploads===1&&c0.kernel.dispatches===native.teacherDispatches&&c0.kernel.uploadBytes+c0.trainer.uploadBytes===native.uploadBytes,"composed_source_kernel_counts");
 check(c0.kernel.buffersCreated===7&&c0.kernel.buffersDestroyed===7&&c0.trainer.buffersCreated===14&&c0.trainer.buffersDestroyed===14&&c0.kernel.allocatedBytes+c0.trainer.allocatedBytes===native.allocatedBytes,"source_buffer_cleanup");
 for(const k of ["teacherChunks","teacherDispatches","witnessDispatches","validatorDispatches","minibatches","progressPackets","progressBytes","checkpointReads","checkpointBytes","diagnosticReads","diagnosticBytes","witnessDiagnosticReads","witnessDiagnosticBytes","maps","copies","copyBytes","submits","teacherRetentions","frozenCopies","dispatch"])
  check(c0.trainer[k==="dispatch"?"dispatches":k]===native[k],"source_trainer_counts");
 check(result.cleanup&&registry.activeProxies===0&&liveProxyAtNative===0&&primitive(py,"_f9closed()")===true,"compose_cleanup_and_closed_source");
 check(result.critic.completed===40&&result.critic.checkpoint.digest===sourceFinal.digest&&result.critic.checkpoint.clock===960,"actual_composed_source_result");
 check(result.softwareDiagnostic===true,"actual_software_opt_in");
 const base={native,boundaries,blocks,identity,initial_checkpoint:initial,reservation:fx.reserve,uploads,final_clock:lastClock,final_digest:prior,first_pack_sha:firstPack,first_clock:boundaries[0].clock,
             incomplete,closedSourceRefused:true,refusals:refs,sourceFinal,criticCounters:result.counters.critic,remaining_python:0,proxies:registry.activeProxies,native_errors:errors,liveProxyAtNative};
 if(mode==="lean"||mode==="audit"){
  check(result.status==="complete"&&result.reason===null&&result.actorStatus.state==="complete"&&result.actorStatus.committed===2&&result.actorStatus.trained_epochs===2&&handoffs.length===2&&epochPackets.length===2,"compose_success_state");
  const proof=await verifyComposition({events,writes:actualWrites,reads:actualReads,sourceIds,epochPackets,layout,audit:opt.audit,errors});
  check(sameBytes(proof.pre,handoffs[0].witness)&&sameBytes(proof.post,handoffs[1].witness),"native_handoff_callback");
  const final=epochPackets[1],h=result.actor.checkpoint;
  check(h.digest===final.checkpoint.digest&&result.actorStatus.checkpoint_digest===h.digest&&sameBytes(Uint8Array.from(result.actor.network),final.pack.slice(0,4056)),"actual_final_published_after_seal");
  const c=result.counters.actor, q=result.counters.handoff;
  check(c.teacherTransferred===true&&c.teacherUploads===0&&c.uploadBytes===16840&&c.writes===7&&c.batches===48&&c.updates===48&&c.skipped===0&&c.buffersCreated===(opt.audit?11:9)&&c.buffersDestroyed===(opt.audit?12:10)&&c.maps===proof.native.actorMaps&&c.dispatches===proof.native.actorDispatches,"actual_actor_counters");
  check(q.buffersCreated===4&&q.buffersDestroyed===3&&q.allocatedBytes===123108&&q.teacherTransfers===1&&q.dispatches===3&&q.pipelineCreates===2&&q.submits===2&&q.copies===10&&q.copyBytes===133120&&q.downloadBytes===133120&&q.maps===2&&q.writes===0&&q.uploadBytes===0&&q.seals===2,"actual_handoff_counters");
  for(let i=0;i<2;i++){
   const h=epochPackets[i].checkpoint.history[i],p=proof.epochs[i];
   check(h.pack_sha256===p.pack_sha&&h.audit_sha256===p.audit_sha,"actual_actor_commit_link");
  }
  return {...base,actor:{native:proof.native,handoff:proof.handoff,epochs:proof.epochs,counters:result.counters.actor,handoffCounters:q,identity:handoffs[0].identity,checkpoint:h,reservation:result.reservation},
          raw:{pre:b64(proof.pre),post:b64(proof.post),packets:epochPackets.map(p=>({order:b64(p.order),pack:b64(p.pack),audit:p.audit?b64(p.audit):null}))},cleanup:true};
 }
 const expected={bad_pre:"invalid_readback",bad_post:"invalid_readback",bad_pack:"invalid_readback",cancel:"cancelled",timeout:"timeout",device_loss:"device_lost"}[mode];
 check(result.status==="failed"&&result.reason===expected&&faultHit,"actual_composed_fault");
 const news=events.filter(e=>e[0]==="new").map(e=>e[1]);
 const imm=new Set([...sourceIds,news[0]]);
 check(events.filter(e=>e[0]==="write").every(e=>!imm.has(e[1]))&&events.filter(e=>e[0]==="copy").every(e=>!imm.has(e[4])),"fault_no_source_teacher_write");
 const actorDispatches=events.filter(e=>e[0]==="dispatch"&&String(e[2]).startsWith("actor_")).length;
 if(mode==="bad_pre")check(actorDispatches===0,"no_actor_pre_fault");
 if(mode==="cancel")check(actorDispatches===121,"cancel_no_second_epoch");
 eq(events.filter(e=>e[0]==="destroy").map(e=>e[1]).sort((a,b)=>a-b),[...sourceIds,...news].sort((a,b)=>a-b),"fault_full_cleanup");
 check(count(events,"device_destroy")===(mode==="device_loss"?2:1),"fault_device_close_count"); // one external injected destroy + one app close.
 if(mode==="bad_pre")check(epochPackets.length===0&&!result.actor,"preseal_fail_before_actor");
 else{
  const first=epochPackets[0];
  check(first&&result.actor?.checkpoint.epoch===1&&result.actor.checkpoint.clock===24&&result.actor.checkpoint.digest===first.checkpoint.digest&&sameBytes(Uint8Array.from(result.actor.network),first.pack.slice(0,4056)),"fault_prior_actor_checkpoint");
  check(epochPackets.length===(mode==="bad_post"?2:1),"fault_no_partial_commit");
 }
 const evidence={reason:expected,actual_fault:true,retained_epoch:mode==="bad_pre"?0:1,clock:mode==="bad_pre"?0:24,cleanup:true,native_new:news.length,actor_dispatches:actorDispatches,external_device_destroy:mode==="device_loss"?1:0,app_device_destroy:1};
 const faultPacket=mode==="bad_post"?actualReads.filter(r=>r.bytes.length===66560).at(-1)?.bytes:
  mode==="bad_pack"?actualReads.filter(r=>r.bytes.length===5472).at(-1)?.bytes:null;
 return {...base,fault:evidence,raw:{pre:actualReads.find(r=>r.bytes.length===66560)?b64(actualReads.find(r=>r.bytes.length===66560).bytes):null,
  fault_packet:faultPacket?b64(faultPacket):null},cleanup:true};
}
let lastBlockStart=-1;
self.addEventListener("unhandledrejection",()=>errors++);
let started=false;
self.addEventListener("message",async e=>{
 if(ack(e))return;
 if(started)return;started=true;
 try{
  check(e.data==="rvt-gate","private_invocation");install();suiteHooks();captureHooks();
  stage="adapter";software=isSoftware(await navigator.gpu.requestAdapter());check(software&&isSecureContext&&(Object.prototype.toString.call(self)==="[object DedicatedWorkerGlobalScope]"||self.constructor?.name==="DedicatedWorkerGlobalScope"),"dedicated_software");
  progress("adapter");
  stage="pyodide";const {loadPyodide}=await import("/dist/pyodide/pyodide.mjs");const py=await loadPyodide({indexURL:"/dist/pyodide/"});await py.loadPackage(["numpy","scipy","/dist/wheels/control_lab-1.0.0-py3-none-any.whl"]);registry=new PyProxyRegistry();setupPrivate(py);
  const fx=await fetch("/session_fixture.json").then(r=>r.json());mode=fx.compose_mode;layout=await fetch("/gate/COMPOSE_LAYOUT.json").then(r=>r.json());
  check(fx.profile==="q01"&&fx.seed===0&&fx.updates===40&&["lean","audit","bad_pre","bad_post","bad_pack","cancel","timeout","device_loss"].includes(mode),"frozen_composed_roster");
  const opt={capacity:C,maxBytes:CAP,allowSoftwareDiagnostic:true,initTimeoutMs:initMs,runTimeoutMs:runMs,audit:mode==="audit"};
  const admit=mode==="lean"?await admissions(py,fx,opt):null;
  const result=await compose(py,fx,opt);
  check(registry.activeProxies===0&&liveProxyAtNative===0&&primitive(py,"_f9empty()")===true,"last_cleanup");
  stage="complete";progress(stage);self.postMessage({kind:"complete",success:true,software:true,stage,profile:"q01",seed:0,workload:"u40",mode,admission:admit,...result});
 }catch(e){self.postMessage({kind:"complete",success:false,software,stage,reason:e?.reason??"gate_failure",check:e instanceof GateError?e.label:String(e?.message??"").match(/^[A-Za-z0-9 _/-]{1,64}$/)?.[0]??null});}
 finally{for(const f of restore.reverse())f();}
});
