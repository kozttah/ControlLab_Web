// Appended to pinned RVI03A independent native instrumentation; no product code.
import {trainPrivateRVI,diagnosePrivateRVIMinibatch,openPrivateRVI} from "/gate/session.js";
import {PyProxyRegistry} from "/gate/registry.js";

class FaultWitnessError extends GateError{constructor(detail){super("fault typed reached");this.detail=detail;}}
const N=1536,V=96,S=N+V,P=323,PACK=16936,PROGRESS=128;
const shapes=[[6,14],[14],[14,14],[14],[14,1],[1]];
const counts=(trace,op)=>trace.filter(e=>e[0]===op).length;
const sum=(a)=>a.reduce((x,y)=>x+y,0);
const finiteArray=(a,n)=>a instanceof Float32Array&&a.length===n&&a.every(Number.isFinite);
let actualTeacher=null,actualNetwork=null,armFault=null,packMaps=0;
function reset(){events.length=0;actualTeacher=null;actualNetwork=null;armFault=null;packMaps=0;inject=null;}
function extraFaultHooks(){
 wrap("GPUDevice","createBuffer",function(o,a){const b=originalCall(o,this,a);if(a[0].size===28*S*4&&!actualTeacher)actualTeacher=b;if(a[0].size===(3*P+64)*4)actualNetwork=b;return b;});
 wrap("GPUQueue","submit",function(o,a){
  if(armFault&&["teacher_command","teacher_mask"].includes(armFault.mode)&&!armFault.hit){
   const ids=a[0].map(c=>id(commands,c));
   if(events.some(e=>e[0]==="dispatch"&&ids.includes(e[1])&&e[2]==="scan")){
    check(actualTeacher,"teacher native handle");
    this.writeBuffer(actualTeacher,armFault.mode==="teacher_command"?84:4,Float32Array.of(2));
    armFault.hit=true;
   }
  }
  if(armFault?.mode==="nan_second_pack"&&!armFault.hit&&packMaps===1){
   const ids=a[0].map(c=>id(commands,c));
   if(events.some(e=>e[0]==="dispatch"&&ids.includes(e[1])&&e[2]==="pack")){
    check(actualNetwork,"resident network handle");this.writeBuffer(actualNetwork,0,Float32Array.of(NaN));armFault.hit=true;
   }
  }
  return originalCall(o,this,a);
 });
 wrap("GPUBuffer","mapAsync",function(o,a){
  const n=a[2]??-1;if(n===PACK)packMaps++;
  const promise=originalCall(o,this,a);
  if(armFault?.mode==="timeout_progress"&&!armFault.hit&&n===PROGRESS){
   armFault.hit=true;Promise.resolve(promise).catch(()=>{});return new Promise(()=>{});
  }
  if(armFault?.mode==="loss_commit"&&!armFault.hit&&n===PACK){
   armFault.hit=true;nativeDevice.destroy();
  }
  return promise;
 });
 wrap("GPUBuffer","getMappedRange",function(o,a){
  const r=originalCall(o,this,a);
  if(armFault?.mode==="progress_corrupt"&&!armFault.hit&&r.byteLength===PROGRESS){
   armFault.hit=true;new Uint32Array(r)[11]=1;
  }
  return r;
 });
}
function checkCleanup(py,trace,expectAlloc=true){
 const created=trace.filter(e=>e[0]==="new").map(e=>e[1]).sort((a,b)=>a-b);
 const destroyed=trace.filter(e=>e[0]==="destroy").map(e=>e[1]).sort((a,b)=>a-b);
 eq(created,destroyed,"all real buffers destroyed");
 check(!expectAlloc||created.length>0,"real buffers allocated");
 check(registry.activeProxies===0&&liveProxyAtNative===0&&py.runPython("len(__import__('control_lab.core.optimal_webgpu_rvi_session',fromlist=['_sessions'])._sessions)")==0,"proxy session cleanup");
 return created.length;
}
async function rejectTyped(fn,allowed,label){
 let hit=false;try{await fn();}catch(e){let why=e?.reason??e?.code??(String(e?.message??"").includes("RESOURCE_LIMIT")?"RESOURCE_LIMIT":null);check(allowed.includes(why),label+" reason");hit=true;}
 check(hit,label+" refusal");return true;
}
function pack6(a){check(finiteArray(a,P),"diagnostic flat size");let pos=0;return shapes.map(sh=>{
 if(sh.length===1){const b=Array.from(a.slice(pos,pos+sh[0]));pos+=sh[0];return b;}
 const b=[];for(let i=0;i<sh[0];i++){b.push(Array.from(a.slice(pos,pos+sh[1])));pos+=sh[1];}return b;
 });}
function safeCheckpoint(cp){
 check(cp&&cp.identity?.scope==="private_structural_unverified"&&!("owner" in cp.identity)&&!("token" in cp.identity),"checkpoint private");
 check(typeof cp.digest==="string"&&/^[a-f0-9]{64}$/.test(cp.digest),"checkpoint digest");
 check(Number.isSafeInteger(cp.update)&&Number.isSafeInteger(cp.clock)&&cp.history.length===cp.update,"checkpoint history");
 const history=cp.history[cp.update-1];check(history&&history.clock===cp.clock&&history.update===cp.update,"history clock");
 const tr=cp.targets.train,va=cp.targets.validation;
 check(tr.scores.length===N&&tr.mask.length===N&&va.scores.length===V&&va.mask.length===V,"checkpoint shapes");
 return {params:cp.params,moments:cp.moments,variances:cp.variances,clock:cp.clock,update:cp.update,
 digest:cp.digest,permutation_hash:history.permutation_hash,train_scores:tr.scores,train_mask:tr.mask,val_scores:va.scores,val_mask:va.mask};
}
function nativePositive(trace,result,progress,profile){
 const graph=profile==="ring"?79:70,mb=4*(graph+366),created=trace.filter(e=>e[0]==="new"),ids=created.map(e=>e[1]);
 const sizes=[4+32*C,mb,112*C,112*C,180*C,6*S*4,28*S*4,28*S*4,N*4,N*4,(3*P+64)*4,64*P*4,P*4,128,128,PACK,PACK];
 const usages=[136,136,132,9,128,140,140,140,140,140,140,140,140,140,9,140,9];
 eq(created.map(e=>e.slice(2)),sizes.map((n,i)=>[n,usages[i],false]),"train buffer allocation roster");
 const b=trace.filter(e=>e[0]==="bind"),bb=b.map(e=>e[1]);
 const bind=(list)=>list.map((j,k)=>[k,ids[j],0,-1]);
 eq(b.map(e=>e[2]),[[0,1,2,4],[6,7,8,13,5,1],[5,6,8,9,10,1,11,13],[10,11,12,13],[10,6,15,13]].map(bind),"train actual binds");
 check(counts(trace,"pipeline")===9&&counts(trace,"module")===7&&counts(trace,"compile_info")===7&&counts(trace,"device")===1&&!counts(trace,"sync_pipeline")&&!counts(trace,"indirect"),"train pipeline roster");
 const expected=[],writes=[ [ids[1],0,mb,0],[ids[5],0,6*S*4,0],[ids[10],0,(3*P+64)*4,0],[ids[13],0,128,0] ];
 function add(kind,dispatch,copies,map=null){expected.push({kind,dispatch,copies,map});}
 const cp=(src,so,dst,off,n)=>[ids[src],so,ids[dst],off,n];
 const d=(entry,binding,x,y=1)=>[entry,bb[binding],x,y,1];
 function progressStep(scan){if(scan)writes.push([ids[13],0,8,0]);add(scan?"teacher_progress":"reg_progress",scan?[d("scan",1,1)]:[],[cp(13,0,14,0,128)],[ids[14],128]);}
 function teacher(full){
  writes.push([ids[13],0,128,0]);
  add("freeze",[],[cp(10,0,1,(graph+43)*4,4*P)]);
  let chunks=0,end=full?S:N;
  for(let off=0;off<end;off+=C){
   let n=Math.min(C,end-off);writes.push([ids[0],0,4,0]);chunks++;
   add("teacher",GREEDY.map(([entry,y])=>d(entry,0,Math.ceil(n/64),y)),
       [cp(5,off*24,0,4,n*24),cp(2,0,6,off*96,n*96),cp(2,n*96,6,(24*S+4*off)*4,n*16)]);
   if(chunks%5===0||off+n===end)progressStep(true);
  }
 }
 function diag(n){
  for(let off=0;off<n;off+=C){let k=Math.min(C,n-off);
   add("boundary",[],[cp(6,off*96,3,0,k*96),cp(6,(24*S+4*off)*4,3,k*96,k*16)],[ids[3],k*112]);
  }
 }
 check(result.updates.length===2&&result.stopReason==="updates"&&result.checkpoint.update===2,"complete two updates");
 let minibatches=0,regProgress=0;
 for(const u of result.updates){
  teacher(true);
  const active=u.progress.active;
  check(Number.isSafeInteger(active)&&active>P&&active<=N&&u.permutation.length===active&&u.progress.validation>=1&&u.progress.validation<=V,"actual active");
  writes.push([ids[9],0,active*4,0]);
  let batches=Math.ceil(active/64);minibatches+=batches;
  for(let j=0;j<batches;j++){
   writes.push([ids[13],8,20,0]);
   add("minibatch",[d("regression",2,1),d("adam",3,Math.ceil(P/64))],[]);
   if((j+1)%5===0||j+1===batches){progressStep(false);regProgress++;}
  }
  add("checkpoint",[d("pack",4,Math.ceil(PACK/4/64))],[cp(15,0,16,0,PACK)],[ids[16],PACK]);
  add("retain",[],[cp(6,0,7,0,28*S*4)]);
  diag(S);
 }
 teacher(false);diag(N);
 eq(trace.filter(e=>e[0]==="write").map(e=>e.slice(1)),writes,"train host writes exact");
 // Exact encoder order, dispatch bindings and internal copies per transaction.
 const submits=trace.filter(e=>e[0]==="submit");eq(submits.map(e=>e.length),expected.map(()=>2),"one encoder per submit");
 const allTx=[];let prev=-1;
 for(let i=0;i<submits.length;i++){
  const sub=submits[i],idx=trace.indexOf(sub),enc=sub[1],start=prev+1;
  check(i<expected.length&&idx>prev,"ordered submit");
  // All dispatch/copies must belong to this encoder (and exactly once).
  const ops=trace.slice(start,idx).filter(e=>e[0]==="dispatch"||e[0]==="copy");
  check(ops.every(e=>e[1]===enc),"encoder isolation");
  const gotD=ops.filter(e=>e[0]==="dispatch").map(e=>e.slice(2));
  const gotC=ops.filter(e=>e[0]==="copy").map(e=>e.slice(2));
  const ex=expected[i];eq(gotD,ex.dispatch,"train dispatch exact");eq(gotC,ex.copies,"train copies exact");
  // Teacher split copy BEFORE all six dispatches, output copies AFTER all six.
  if(ex.kind==="teacher")eq(ops.map(e=>e[0]),["copy",...Array(6).fill("dispatch"),"copy","copy"],"resident teacher copy order");
  if(ex.kind==="minibatch")eq(ops.map(e=>e[0]),["dispatch","dispatch"],"regression Adam order");
  const next=submits[i+1]?trace.indexOf(submits[i+1]):trace.length;
  const maps=trace.slice(idx+1,next).filter(e=>["map","range","unmap"].includes(e[0]));
  const want=ex.map? [["map",ex.map[0],1,0,ex.map[1]],["range",ex.map[0],0,ex.map[1]],["unmap",ex.map[0]]]:[];
  eq(maps,want,"no intermediate readback");
  allTx.push({kind:ex.kind,maps:maps.length/3,bytes:ex.map?ex.map[1]:0,dispatch:gotD.length,copies:gotC.length,copyBytes:sum(gotC.map(e=>e[4]))});
  prev=idx;
 }
 check(submits.length===expected.length&&counts(trace,"encoder")===submits.length,"transaction count");
 const native={buffers:created.length,allocatedBytes:sum(sizes),pipelines:9,submits:submits.length,
   dispatch:sum(allTx.map(t=>t.dispatch)),copies:sum(allTx.map(t=>t.copies)),copyBytes:sum(allTx.map(t=>t.copyBytes)),
   maps:sum(allTx.map(t=>t.maps)),downloadBytes:sum(allTx.map(t=>t.bytes)),writes:writes.length,uploadBytes:sum(writes.map(w=>w[2])),
   teacherChunks:20,teacherDispatches:120,minibatches,progressPackets:6+regProgress,
   progressBytes:(6+regProgress)*128,checkpointReads:2,checkpointBytes:2*PACK,
   diagnosticReads:20,diagnosticBytes:28*(2*S+N)*4,transactions:allTx.map(t=>t.kind)};
 const tc=result.counters;check(tc&&tc.teacherChunks===20&&tc.teacherDispatches===120&&tc.frozenCopies===3&&tc.teacherRetentions===2,"resident counters");
 for(const k of ["minibatches","progressPackets","progressBytes","checkpointReads","checkpointBytes","diagnosticReads","diagnosticBytes","maps","copies","copyBytes","submits"])check(tc[k]===native[k],"train counter "+k);
 check(tc.dispatches===native.dispatch&&tc.buffersCreated===12&&tc.buffersDestroyed===12&&tc.pipelineCreates===4,"trainer lifecycle");
 check(tc.allocatedBytes===sum(sizes.slice(5)),"trainer allocation");
 // Trainer counters exclude only the kernel-owned model initial upload.
 check(tc.writes===native.writes-1&&tc.uploadBytes===native.uploadBytes-mb,"trainer host upload counter");
 check(progress.length===native.progressPackets&&progress.every(p=>p.error===0&&Number.isFinite(p.loss)),"reduced progress count");
 return native;
}
async function failure(py,fx,opts,positive,mode){
 reset();stage="fault_"+mode;
 const abort=new AbortController();armFault={mode,hit:false};
 const out=await trainPrivateRVI(py,registry,fx.raw,{...opts,signal:abort.signal,runTimeoutMs:mode==="timeout_progress"?100:runMs,diagnosticBoundary:false,
  onProgress:()=>{if(mode==="cancel_chunks"&&!armFault.hit){armFault.hit=true;abort.abort();}}});
 check(out.status==="failed"&&out.final===null&&out.plateauValidation===null,"fault no final");
 const expected=mode==="timeout_progress"?"timeout":mode==="loss_commit"?"device_lost":mode==="cancel_chunks"?"cancelled":"invalid_readback";
 if(!(out.reason===expected&&armFault.hit))throw new FaultWitnessError({mode,expected,observed:out.reason,hit:armFault.hit===true,last_update:out.checkpoint.update,clock:out.checkpoint.clock,status:out.status});
 const prior=mode==="nan_second_pack"?1:0;
 check(out.checkpoint.update===prior&&out.updates.length===prior,"fault last checkpoint");
 if(prior){
  check(out.checkpoint.digest===out.updates[0].checkpoint.digest&&out.checkpoint.clock===positive.updates[0].checkpoint.clock,"retained digest");
  for(const k of ["params","moments","variances","targets"])eq(out.checkpoint[k],positive.updates[0].checkpoint[k],"retained checkpoint data");
 }else check(out.checkpoint.clock===0,"no partial clock");
 checkCleanup(py,events);
 return {reason:expected,last_update:prior,hit:true};
}
async function negatives(py,fx,opts,positive){
 const key=fx.profile+":"+fx.seed,neg={};
 const arms={"ring:0":["nan_second_pack"],"ring:9":["timeout_progress"],"ring:17":["loss_commit"],
             "vant:0":["cancel_chunks","progress_corrupt"],"vant:9":[],"vant:17":["teacher_command","teacher_mask"]}[key];
 for(const mode of arms)neg[mode]=await failure(py,fx,opts,positive,mode);
 if(key==="vant:9"){
  reset();stage="refusals";neg.cap0=await rejectTyped(()=>openPrivateRVI(py,registry,fx.raw,{...opts,maxBytes:0}),["resource_limit"],"cap zero");check(counts(events,"new")===0,"cap zero allocation");checkCleanup(py,events,false);
  reset();neg.capInsufficient=await rejectTyped(()=>openPrivateRVI(py,registry,fx.raw,{...opts,maxBytes:1}),["resource_limit","RESOURCE_LIMIT"],"cap insufficient");check(counts(events,"new")===0,"cap insufficient allocation");checkCleanup(py,events,false);
  reset();neg.softwareRefused=await rejectTyped(()=>openPrivateRVI(py,registry,fx.raw,{...opts,allowSoftwareDiagnostic:false,initTimeoutMs:30000}),["software_refused"],"software refusal");check(counts(events,"new")===0,"software allocation");checkCleanup(py,events,false);
  stage="stale_foreign_parallel";reset();const s=await openPrivateRVI(py,registry,fx.raw,opts);
  try{const ticket=s.beginUpdate(),before=events.length;
   neg.stale=await rejectTyped(()=>s.runSplit({...ticket,generation:ticket.generation+1},"train",0,1),["unsupported_profile"],"stale");
   neg.foreign=await rejectTyped(()=>s.runSplit({...ticket,identity:{...ticket.identity,owner:"wrong"}},"train",0,1),["unsupported_profile"],"foreign");check(events.length===before,"bad ticket no dispatch");
   const p=s.runSplit(ticket,"train",0,1);neg.parallel=await rejectTyped(()=>s.runSplit(ticket,"train",1,1),["unsupported_profile"],"parallel");check(finiteArray(await p,24),"actual one row");
  }finally{s.close();}checkCleanup(py,events);
 }
 return neg;
}
self.addEventListener("unhandledrejection",()=>errors++);
self.addEventListener("message",async event=>{
 try{
  check(event.data==="rvi04-gate","private invocation");install();extraFaultHooks();
  stage="adapter";software=isSoftware(await navigator.gpu.requestAdapter());check(software&&isSecureContext&&(Object.prototype.toString.call(self)==="[object DedicatedWorkerGlobalScope]"||self.constructor?.name==="DedicatedWorkerGlobalScope"),"software dedicated");
  stage="pyodide";const {loadPyodide}=await import("/dist/pyodide/pyodide.mjs");
  const py=await loadPyodide({indexURL:"/dist/pyodide/"});await py.loadPackage(["numpy","scipy","/dist/wheels/control_lab-1.0.0-py3-none-any.whl"]);registry=new PyProxyRegistry();
  const fx=await fetch("/session_fixture.json").then(r=>{check(r.ok,"fixture fetch");return r.json();});
  check(["ring","vant"].includes(fx.profile)&&[0,9,17].includes(fx.seed),"cell roster");
  const opts={capacity:C,maxBytes:64*1024**2,allowSoftwareDiagnostic:true,initTimeoutMs:initMs,runTimeoutMs:runMs};
  stage="resident_training";reset();const progress=[];let reserved=0,initialDigest=null;
  const positive=await trainPrivateRVI(py,registry,fx.raw,{...opts,diagnosticBoundary:true,onProgress:p=>{
   check(progress.length<64&&registry.activeProxies===0,"progress bound");
   // Actual read-only F1 registry checkpoint witness, synchronous and detached, no GPU data transfer.
   const witness=JSON.parse(py.runPython("(__import__('json').dumps([{'capacity':s.reservation.capacity,'total':s.reservation.total_bytes,'graph':s.reservation.graph_nodes,'requested':s.reservation.requested_cap,'limits':dict(s.reservation.device_limits),'seed':s._identity['seed'],'scope':s._identity['scope'],'update':s._checkpoint['update'],'clock':s._checkpoint['clock'],'digest':s._checkpoint['digest'],'state':s._state} for s in __import__('control_lab.core.optimal_webgpu_rvi_session',fromlist=['_sessions'])._sessions.values()]))"));
   check(witness.length===1,"actual F1 live");const w=witness[0];
   check(w.capacity===C&&w.total===(fx.profile==="ring"?56008432:52486872)&&w.graph===(fx.profile==="ring"?79:70)&&w.requested===64*1024**2&&w.seed===fx.seed&&w.scope==="private_structural_unverified","actual F1 reserve identity");
   const l=nativeDevice.limits;const limits={max_buffer_size:l.maxBufferSize,max_storage_binding:l.maxStorageBufferBindingSize,max_workgroups:l.maxComputeWorkgroupsPerDimension,max_invocations:l.maxComputeInvocationsPerWorkgroup,max_workgroup_size_x:l.maxComputeWorkgroupSizeX,max_storage_buffers:l.maxStorageBuffersPerShaderStage};check(Object.keys(w.limits).length===6&&Object.keys(limits).every(k=>w.limits[k]===limits[k]),"actual F1 device limits");
   check(l.maxComputeWorkgroupsPerDimension>=67&&l.maxStorageBuffersPerShaderStage>=8,"actual trainer device limits");
   check(w.update===p.updates&&w.clock<=p.clock&&w.state===(p.updates<2?"active":"ready"),"actual F1 checkpoint boundary");
   if(initialDigest===null){check(w.update===0&&w.clock===0,"initial F1 checkpoint");initialDigest=w.digest;}
   reserved=w.total;progress.push(p);
  }});
  check(positive.status==="complete"&&positive.reason===null&&positive.softwareDiagnostic===true&&positive.stopReason==="updates","resident completed");
  check(finiteArray(positive.final,28*N)&&positive.plateauValidation===null,"fresh final teacher");
  check(positive.updates.length===2&&positive.updates.every(u=>finiteArray(u.teacher,28*S)),"complete teacher checkpoints");
  const native=nativePositive(events,positive,progress,fx.profile);check(positive.updates[0].prior===initialDigest,"initial checkpoint witness");native.reservationBytes=reserved;checkCleanup(py,events);
  const neg=await negatives(py,fx,opts,positive);
  stage="isolated_minibatch_recovery";reset();
  const diagnostic=await diagnosePrivateRVIMinibatch(py,registry,fx.raw,opts,fx.diagnostic.scores,fx.diagnostic.rows);
  check(diagnostic.softwareDiagnostic===true&&diagnostic.clock===1&&Number.isFinite(diagnostic.loss),"real minibatch diagnostic");
  check(diagnostic.counters.minibatches===1&&diagnostic.counters.diagnosticReads===2&&diagnostic.counters.progressPackets===1,"diagnostic counts");
  const actualDiag={dispatch:events.filter(e=>e[0]==="dispatch").map(e=>e[2]),maps:counts(events,"map"),bytes:sum(events.filter(e=>e[0]==="map").map(e=>e[4]))};
  eq(actualDiag.dispatch,["regression","adam"],"diagnostic actual dispatch");check(actualDiag.maps===3&&actualDiag.bytes===128+4*P*4,"diagnostic actual maps");
  checkCleanup(py,events);check(errors===0&&liveProxyAtNative===0,"worker errors proxies");
  const updates=positive.updates.map(u=>({checkpoint:safeCheckpoint(u.checkpoint),teacher:Array.from(u.teacher),prior:u.prior,permutation:u.permutation}));
  const privateData={profile:fx.profile,seed:fx.seed,status:"epoch_limit",updates,final:Array.from(positive.final),
   diagnostic:{loss:diagnostic.loss,clock:diagnostic.clock,params:pack6(diagnostic.params),moments:pack6(diagnostic.moments),variances:pack6(diagnostic.variances),gradients:pack6(diagnostic.gradient)}};
  // Only detached bounded private data goes to ephemeral CPU checker, never artifact or log.
  self.postMessage({success:true,software:true,stage:"complete",profile:fx.profile,seed:fx.seed,native,neg,progress,
   counters:positive.counters,diagCounters:diagnostic.counters,actualDiag,proxies:registry.activeProxies,
   remaining_python:py.runPython("len(__import__('control_lab.core.optimal_webgpu_rvi_session',fromlist=['_sessions'])._sessions)"),
   errors,privateData});
 }catch(e){self.postMessage({success:false,software,stage,reason:e?.reason??"gate_failure",check:e instanceof GateError?e.label:null,fault:e instanceof FaultWitnessError?e.detail:null});}
 finally{for(const f of restore.reverse())f();}
},{once:true});
