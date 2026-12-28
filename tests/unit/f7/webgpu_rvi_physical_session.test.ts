/** Admission and lifecycle doubles only; no GPU hardware or numerical result claimed. */
import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {openPhysicalRVT,classifyPhysicalRVTAdapter,type PhysicalRVTOptions} from "../../../web/worker/optimal_webgpu_rvi_physical_session.ts";
import {PrivateRVTSession,openPrivateRVT} from "../../../web/worker/optimal_webgpu_rvi_selective_train_session.ts";
import {RVIError,prepare,type Model,type Device} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {PACK_BYTES,rvtiSizes,type Progress} from "../../../web/worker/optimal_webgpu_rvi_selective_train.ts";
import {PyProxyRegistry} from "../../../web/worker/pyproxy_guard.ts";
import type {PyodideInterfaceLike} from "../../../web/worker/pyodide_worker.ts";
const options:PhysicalRVTOptions={physicalBenchmark:true,capacity:256,maxBytes:96*1024**2};
const N=1536,V=96,S=N+V,C=256,P=323,K=90;
const reason=(reason:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===reason;
const read=(filename:string)=>new TextDecoder().decode(restoreSetup(new TextEncoder().encode(readFileSync(new URL("../../../web/worker/"+filename,import.meta.url).pathname,"utf8")),"web/worker/"+filename));
const slice=(s:string,a:string,b:string)=>s.slice(s.indexOf(a),s.indexOf(b)).trim();
// RVA05 prospectively pinned exact additive seam. Recover the full historic
// source by reversing ONLY these four literal byte-ranges with fixed hashes.
function historicalRVTSource(candidate:string):string{
 const pins:readonly [string,string,string][]=[
  ["RVA05_COMPOSE_CONTEXT","","e9781752a56493a802bb0db3d8adb4db7fa4f231ccb1d59f6a8f4d5ee457a989"],
  ["RVA05_COMPOSE_SESSION_STATE"," ","d420f4fe1837d2e6657e91cb68b1880a26e981f8cc1172e743c5e62f617e8dfa"],
  ["RVA05_COMPOSE_FINAL_P","    ","86e7c0e2224310a1e0983e5ac11aca937db6167eb26e93e913888378b85194b1"],
  ["RVA05_COMPOSE_CONSUME"," ","2ca72e097653df5042c7e3bcfab865070c568b343c6dc1d73804d089da714145"],
 ];
 let old=candidate;
 const marker=" async consumeFinalTeacherR80(",start=old.indexOf(marker),end=old.indexOf(" async diagnose(",start);
 assert.ok(start>=0&&end>start);
 const extra=old.slice(start,end);assert.equal(createHash("sha256").update(extra).digest("hex"),"d9db0cfde8888e629a1c5da120726b7702d39b3f8000b448ba55d64453a6518d");
 old=old.slice(0,start)+old.slice(end);
 for(const [name,space,sha] of pins){
  const begin=space+"// "+name+"_BEGIN\n",end=space+"// "+name+"_END\n";
  assert.equal(old.split(begin).length,2);assert.equal(old.split(end).length,2);
  const a=old.indexOf(begin),b=old.indexOf(end)+end.length;assert.ok(a<b);
  const block=old.slice(a,b);assert.equal(createHash("sha256").update(block).digest("hex"),sha);
  old=old.slice(0,a)+old.slice(b);
 }
 return old;
}
test("frozen RVT05 helpers and native opening mechanics identical outside explicit physical admission",()=>{
 const old=historicalRVTSource(read("optimal_webgpu_rvi_selective_train_session.ts")),now=read("optimal_webgpu_rvi_physical_session.ts");
 assert.equal(createHash("sha256").update(old).digest("hex"),"c800ed81199b0549b8b6cc19afc730e91271d4489f9a841cd5c07f7180332c17");
 assert.equal(slice(now,"const version=","const ensure="),slice(old,"const version=","type FailReason="));
 const actual=slice(now,"const ensure=","/**\n * These are admission signals,");
 const historic=slice(old,"const ensure=","function reasonOf(")
 .replace("opt:RVIOptions,l:Limits):2|40","opt:PhysicalRVTOptions,l:Limits):40")
 .replace('ensure((u===2&&!q&&(i.profile==="ring"||i.profile==="vant")&&[0,9,17].includes(i.seed as number)&&k===(i.profile==="ring"?79:70))||(q&&i.profile==="q01"&&[0,9,17,7,23,41].includes(i.seed as number)&&k===90&&opt.allowSoftwareDiagnostic===true));','ensure(q&&i.profile==="q01"&&[0,9,17,7,23,41].includes(i.seed as number)&&k===90&&opt.physicalBenchmark===true);')
 .replace("return u as 2|40;","return u as 40;");
 assert.equal(actual,historic);
 const normalizedOpening=slice(old,"export async function openPrivateRVT","/** Private u2 convenience;")
 .replace('export async function openPrivateRVT(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,opt:RVIOptions):Promise<PrivateRVTSession>{','export async function openPhysicalRVT(py:PyodideInterfaceLike,registry:PyProxyRegistry,raw:Obj,opt:PhysicalRVTOptions):Promise<{session:PrivateRVTSession;adapterEvidence:PhysicalAdapterEvidence}>{')
 .replace('opt={...opt};check(opt.signal);','opt={...opt};ensure(opt.physicalBenchmark===true&&!("allowSoftwareDiagnostic" in opt));check(opt.signal);')
 .replace("timeout<=(opt.allowSoftwareDiagnostic?75000:30000)","timeout<=30000")
 .replace(/ const info=adapter\.info,software=.*?\n if\(software.*?\n/," const adapterEvidence=classifyPhysicalRVTAdapter(adapter);\n")
 .replace("success=true;return new PrivateRVTSession(py,registry,device,pair,d,owner,token!,opt,software,updates);","success=true;return {session:new PrivateRVTSession(py,registry,device,pair,d,owner,token!,opt,false,updates),adapterEvidence};");
 assert.equal(now.slice(now.indexOf("export async function openPhysicalRVT")).trim(),normalizedOpening);
 assert.equal(read("pyodide_worker.ts").includes("optimal_webgpu_rvi_physical_session"),false,"no public import");
});
test("adapter metadata is fail-closed, privacy-preserving candidate evidence only",()=>{
 const expected={classification:"hardware_candidate",fallbackFlag:"info",vendorFamily:"apple",physicalAttestationRequired:true};
 for(const vendor of ["apple","APPLE","apple-family","0x106b"]){
  const e=classifyPhysicalRVTAdapter({info:{vendor,device:"PRIVATE ID",description:"PRIVATE DESCRIPTION",isFallbackAdapter:false}});
  assert.deepEqual(e,expected);assert.ok(Object.isFrozen(e));assert.ok(!JSON.stringify(e).includes("PRIVATE"));
 }
 assert.deepEqual(classifyPhysicalRVTAdapter({info:{vendor:"intel"},isFallbackAdapter:false}),{...expected,vendorFamily:"intel",fallbackFlag:"adapter"});
 assert.deepEqual(classifyPhysicalRVTAdapter({info:{vendor:"nvidia",isFallbackAdapter:false},isFallbackAdapter:false}),{...expected,vendorFamily:"nvidia",fallbackFlag:"both"});
 for(const name of ["SwiftShader","llvmpipe","lavapipe","softpipe","WARP","software rasterizer","Microsoft Basic Render Driver","VirtualBox","VirGL","VMware"]){
  assert.throws(()=>classifyPhysicalRVTAdapter({info:{vendor:"apple",description:name,isFallbackAdapter:false}}),reason("software_refused"));
 }
 assert.throws(()=>classifyPhysicalRVTAdapter({info:{vendor:"apple",isFallbackAdapter:true},isFallbackAdapter:false}),reason("software_refused"));
 assert.throws(()=>classifyPhysicalRVTAdapter({info:{vendor:"apple",isFallbackAdapter:false},isFallbackAdapter:true}),reason("software_refused"));
 for(const adapter of [{},{info:{vendor:"apple"}},{info:{vendor:"",isFallbackAdapter:false}},{info:{vendor:"unknown",isFallbackAdapter:false}},{info:{vendor:0x106b,isFallbackAdapter:false}},{info:{vendor:"apple",isFallbackAdapter:"false"}},{info:{vendor:"apple",isFallbackAdapter:null},isFallbackAdapter:false}]){
  assert.throws(()=>classifyPhysicalRVTAdapter(adapter as never),reason("adapter_unavailable"));
 }
});
async function withWorker<T>(adapter:()=>Promise<unknown>,work:()=>Promise<T>){
 const props=new Map(["constructor","isSecureContext","navigator"].map(k=>[k,Object.getOwnPropertyDescriptor(globalThis,k)]));
 try{
  Object.defineProperty(globalThis,"constructor",{value:class DedicatedWorkerGlobalScope{},configurable:true});
  Object.defineProperty(globalThis,"isSecureContext",{value:true,configurable:true});
  Object.defineProperty(globalThis,"navigator",{value:{gpu:{requestAdapter:adapter}},configurable:true});
  return await work();
 }finally{for(const [k,d] of props){if(d)Object.defineProperty(globalThis,k,d);else Reflect.deleteProperty(globalThis,k);}}
}
test("only explicit physical opt-in, no historical software flag, before adapter/Python",async()=>{
 let calls=0;const py={pyimport:()=>{calls++;throw Error("unexpected Python access");}} as unknown as PyodideInterfaceLike,registry=new PyProxyRegistry();
 await withWorker(async()=>{calls++;throw Error("unexpected adapter access");},async()=>{
  for(const wrong of [undefined,false,"true",1,null]){
   await assert.rejects(openPhysicalRVT(py,registry,{}, {...options,physicalBenchmark:wrong} as never),reason("unsupported_profile"));
  }
  for(const flag of [undefined,false,true]){
   await assert.rejects(openPhysicalRVT(py,registry,{}, {...options,allowSoftwareDiagnostic:flag} as never),reason("unsupported_profile"));
  }
  await assert.rejects(openPhysicalRVT(py,registry,{nominal:[-0,0]},options),reason("unsupported_profile"));
  await assert.rejects(openPhysicalRVT(py,registry,{}, {...options,maxBytes:96*1024**2+1}),reason("resource_limit"));
  await assert.rejects(openPhysicalRVT(py,registry,{}, {...options,capacity:128}),reason("resource_limit"));
  await assert.rejects(openPhysicalRVT(py,registry,{}, {...options,initTimeoutMs:75000}),reason("timeout"));
  await assert.rejects(openPhysicalRVT(py,registry,{}, {...options,runTimeoutMs:30001}),reason("timeout"));
  const controller=new AbortController();controller.abort();
  await assert.rejects(openPhysicalRVT(py,registry,{}, {...options,signal:controller.signal}),reason("cancelled"));
 });
 assert.equal(calls,0);assert.equal(registry.activeProxies,0);
});
test("software and unknown never request device/Python; old software-only admission unchanged",async()=>{
 let requests=0,calls=0;const py={pyimport:()=>{calls++;throw Error("unexpected Python access");}} as unknown as PyodideInterfaceLike,registry=new PyProxyRegistry();
 for(const [info,error] of [[{vendor:"apple",description:"SwiftShader",isFallbackAdapter:false},"software_refused"],[{vendor:"apple"},"adapter_unavailable"]] as const){
  await withWorker(async()=>({info,requestDevice:async()=>{requests++;throw Error("unexpected device");}}),async()=>{
   await assert.rejects(openPhysicalRVT(py,registry,{},options),reason(error));
  });
 }
 await withWorker(async()=>({info:{vendor:"apple",isFallbackAdapter:false},requestDevice:async()=>{requests++;throw Error("unexpected device");}}),async()=>{
  await assert.rejects(openPrivateRVT(py,registry,{},{capacity:C,maxBytes:96*1024**2,allowSoftwareDiagnostic:true}),reason("unsupported_profile"));
 });
 assert.equal(requests,0);assert.equal(calls,0);assert.equal(registry.activeProxies,0);
});
const limits={
 maxBufferSize:128*1024**2,maxStorageBufferBindingSize:128*1024**2,maxStorageBuffersPerShaderStage:8,
 maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535
};
const deviceLimits:Record<string,number>= {max_buffer_size:limits.maxBufferSize,max_storage_binding:limits.maxStorageBufferBindingSize,max_workgroups:limits.maxComputeWorkgroupsPerDimension,max_invocations:limits.maxComputeInvocationsPerWorkgroup,max_workgroup_size_x:limits.maxComputeWorkgroupSizeX,max_storage_buffers:limits.maxStorageBuffersPerShaderStage};
const hash=(n:number)=>n.toString(16).padStart(64,"0");
function shellDouble(seed=0,updates=40){
 const registry=new PyProxyRegistry(),token=hash(1),raw={profile:"mobile",training:{seed,updates}},allocations:{destroy:()=>void}[]=[];
 let started=0,closed=0,destroyed=0,deviceDestroyed=0,seen:unknown,owner="";
 const zeros=(n:number)=>Array(n).fill(0) as number[];
 const model:Model={ir:{nodes:Array.from({length:K},()=>({opcode:0,a:-1,b:-1,c:0})),outputs:zeros(6),symbols:Array.from({length:8},(_,i)=>"s"+i)},dt:.18,substeps:1,
  params:[Array.from({length:6},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(1)),zeros(1)],
  state_lower:Array(6).fill(-1),state_upper:Array(6).fill(1),target_lower:Array(6).fill(-.2),target_upper:Array(6).fill(.2),center:zeros(6),scale:Array(6).fill(1),action_lower:[-1,-1],action_upper:[1,1]};
 const physical=8*(K+46),e=physical+800*C,retained=436*S,L=4*(K+128)*8*C,device=2*(e+L+retained),host=4*(e+retained)+2*physical+2*1024**2,s=rvtiSizes(K);
 const names=["greedy_input","model","greedy_output","greedy_staging","greedy_scratch","splits","teacher_current","teacher_previous","active_indices","permutation","network_state","regression_gradients","regression_reduction","progress","checkpoint_staging"];
 const sizes=[s[0],s[1],s[2],112*C,s[4],s[7],s[8],s[9],s[10],s[11],s[12],s[13],s[14],2*s[15],2*s[17]];
 const reservation={capacity:C,graph_nodes:K,requested_cap:options.maxBytes,profile_cap:96*1024**2,policy:"q01_private_research_96mib",total_bytes:71437752,
  base_reservation:{total_bytes:71437752-device-host,device_limits:Object.entries(deviceLimits),gpu_buffers:names.map((n,i)=>[n,sizes[i]])},
  extra_explicit:[["physics_hi_lo",physical],["guard_metadata",400*C],["terminal_staging_delta",400*C],["metadata_current",400*S],["lane_witness",36*S]],
  extra_explicit_bytes:e+retained,ds_local_modeled:L,extra_device_bytes:device,extra_host_bytes:host,staging_bytes:512*C,progress_bytes:128,pack_bytes:PACK_BYTES,audit_boundary_cap:2*1024**2,audit_disk_cap:64*1024**2,boundary_bytes:4*S*137+PACK_BYTES+4*N+16*1024};
 const descriptor=(owner:string)=>{
  const hashes=["raw_hash","typed_hash","split_hash","snapshot_hash","legacy_model_hash","physical_hash","represented_hash","hi_lo_hash","physics_layout_hash","residual_hash","abi_hash","reservation_hash","admission_hash"];
  const identity={version:"optimal-webgpu-rvi-selective-train-session/1",scope:"private_selective_training_structural_unverified",owner,token,mode:"mask_only",precision:"fp32_mask_ds",guard_threshold:1e-4,profile:"q01",updates,seed,...Object.fromEntries(hashes.map((h,i)=>[h,hash(i+10)]))};
  return {identity,raw,model,nominal:[0,0],split:{train:Array.from({length:N},()=>zeros(6)),validation:Array.from({length:V},()=>zeros(6))},checkpoint:{identity,digest:hash(2),update:0,clock:0},reservation,
    admission:{public_profile:"mobile",public_work_cap:4000000,public_status:"resource_limit",private_research:true,work_cap:4817664,estimated_work_units:4817664,estimated_bytes:12430976},
    metadata_words:100,terminal_words:128,physics_binding:4,metadata_binding:5,lane_words:9,lane_layout:[["score_f32_bits",0,8],["presence_valid_initial_final",8,1]],
    metadata_layout:[["status",0,1],["minabs",1,1],["initial_score",2,1],["initial_action",3,2],["original_du",5,2],["used_du",7,2],["original_used_h_k_masks",9,4],["original_h_k",13,28],["ds_hi_h_k",41,28],["ds_lo_h_k",69,28],["reserved_zero",97,3]],status_codes:[["no_proposal",0],["terminal",1],["unguarded",2],["resolved",3],["unresolved",4],["invalid",5]]};
 };
 const physicalFloats=new Float32Array(2*(K+46));physicalFloats.set(prepare(model,[0,0]).buffer.subarray(0,K+43));
 const funcs={begin_rvt_session:Object.assign(()=>{}, {callKwargs:(o:string,x:unknown,kw:unknown)=>{owner=o;seen=[x,kw];started++;return token;}}),
  rvt_descriptor:(o:string,t:string)=>{assert.equal(o,owner);assert.equal(t,token);return descriptor(o);},
  rvt_network_bytes:()=>zeros(12*P),rvt_split_bytes:()=>zeros(24*S),rvt_physics_bytes:()=>Array.from(new Uint8Array(physicalFloats.buffer)),
  rvt_close:()=>{closed++;}};
 const py={pyimport:()=>funcs,toPy:(x:unknown)=>x} as unknown as PyodideInterfaceLike;
 const dev={limits,lost:new Promise(()=>{}),queue:{writeBuffer:()=>{},submit:()=>{}},createBuffer:()=>{const b={destroy:()=>{destroyed++;}};allocations.push(b);return b;},
  createShaderModule:()=>({getCompilationInfo:async()=>({messages:[]})}),createBindGroupLayout:()=>({}),createPipelineLayout:()=>({}),createBindGroup:()=>({}),createComputePipelineAsync:async()=>({}),destroy:()=>{deviceDestroyed++;}} as unknown as Device;
 const adapter={info:{vendor:"apple",isFallbackAdapter:false},requestDevice:async()=>dev};
 return {registry,raw,py,adapter,reservation,funcs,allocations,get started(){return started;},get seen(){return seen;},get destroyed(){return destroyed;},get closed(){return closed;},get deviceDestroyed(){return deviceDestroyed;}};
}
for(const seed of [0,9,17,7,23,41])test("Q01 admitted as exact inherited session, 21 buffers and 10 pipelines, seed "+seed,async()=>{
 const g=shellDouble(seed);
 await withWorker(async()=>g.adapter,async()=>{
  const {session,adapterEvidence}=await openPhysicalRVT(g.py,g.registry,g.raw,options);
  assert.equal(Object.getPrototypeOf(session),PrivateRVTSession.prototype);assert.equal(session.softwareDiagnostic,false);
  assert.equal(adapterEvidence.classification,"hardware_candidate");assert.equal(adapterEvidence.physicalAttestationRequired,true);
  assert.equal(g.started,1);assert.equal(g.allocations.length,21);assert.equal(session.counters.kernel.pipelineCreates,4);assert.equal(session.counters.trainer.pipelineCreates,6);
  assert.deepEqual(g.seen,[g.raw,{mode:"mask_only",capacity:C,max_bytes:options.maxBytes,...deviceLimits}]);
  assert.equal(g.registry.activeProxies,0);session.close();session.close();
 });
 assert.equal(g.closed,1);assert.equal(g.destroyed,21);assert.equal(g.deviceDestroyed,1);
});
for(const [seed,updates] of [[4,40],[0,2]]) test("physical gate rejects outside frozen Q01 roster "+seed+"/"+updates,async()=>{
 const g=shellDouble(seed,updates);
 await withWorker(async()=>g.adapter,async()=>{
  await assert.rejects(openPhysicalRVT(g.py,g.registry,g.raw,options),reason("unsupported_profile"));
 });
 assert.equal(g.closed,1);assert.equal(g.deviceDestroyed,1);assert.equal(g.allocations.length,0);assert.equal(g.registry.activeProxies,0);
});
test("reservation cap refusal tears down opened device and host token",async()=>{
 const g=shellDouble();g.reservation.total_bytes=options.maxBytes+1;
 await withWorker(async()=>g.adapter,async()=>{await assert.rejects(openPhysicalRVT(g.py,g.registry,g.raw,options),reason("resource_limit"));});
 assert.equal(g.closed,1);assert.equal(g.deviceDestroyed,1);assert.equal(g.allocations.length,0);
});
test("raw/options owned synchronously even before adapter promise settles",async()=>{
 const g=shellDouble();let release!:(a:unknown)=>void;const pending=new Promise(resolve=>{release=resolve;});
 // Descriptor refusal is deliberate: mutate source after entry without altering what Python receives.
 g.funcs.rvt_descriptor=()=>{throw new RVIError("unsupported_profile");};
 await withWorker(()=>pending,async()=>{
  const raw={nested:{value:1}},opt={...options};const opening=openPhysicalRVT(g.py,g.registry,raw,opt);raw.nested.value=2;opt.maxBytes=0;
  release(g.adapter);await assert.rejects(opening,reason("unsupported_profile"));
 });
 assert.deepEqual(g.seen,[{nested:{value:1}},{mode:"mask_only",capacity:C,max_bytes:options.maxBytes,...deviceLimits}]);
 assert.equal(g.closed,1);assert.equal(g.deviceDestroyed,1);assert.equal(g.registry.activeProxies,0);
});
test("abandoned device request cleans delayed device exactly once",async()=>{
 const g=shellDouble(),controller=new AbortController();let delayedDestroyed=0;let release!:(d:unknown)=>void,mark!:(v:void)=>void;
 const requested=new Promise<void>(r=>{mark=r;}),promise=new Promise(resolve=>{release=resolve;});
 await withWorker(async()=>({...g.adapter,requestDevice:()=>{mark();return promise;}}),async()=>{
  const p=openPhysicalRVT(g.py,g.registry,g.raw,{...options,signal:controller.signal});await requested;controller.abort();
  await assert.rejects(p,reason("cancelled"));release({destroy:()=>{delayedDestroyed++;}});await promise;await Promise.resolve();
 });
 assert.equal(g.started,0);assert.equal(g.closed,0);assert.equal(delayedDestroyed,1);
});
/** Train state-machine double: only calls/counters, not actual shaders/teacher values. */
function trainingDouble(){
 const registry=new PyProxyRegistry(),identity={owner:"owner",token:hash(1)};
 let committed=0,clock=0,processed=0,batches=0,closed=0;
 const history:Record<string,unknown>[]=[];let checkpoint={identity,digest:hash(10),update:0,clock:0,history:[...history]};
 const counters={teacherChunks:0,frozenCopies:0,teacherRetentions:0,progressPackets:0,minibatches:0,checkpointReads:0,diagnosticReads:0};
 const origins:number[]=[];
 const py={pyimport:(name:string)=>name==="builtins"?{bytes:(a:Uint8Array)=>a.slice()}:{
  rvt_begin_update:()=>({identity,generation:committed+1,update:committed+1,prior:checkpoint.digest}),
  rvt_permutation:Object.assign(()=>{}, {callKwargs:()=>({status:"train",indices:Array.from({length:N},(_,i)=>i),digest:hash(5)})}),
  rvt_commit:Object.assign(()=>{}, {callKwargs:(_owner:string,_token:string,t:{prior:string},pack:Uint8Array)=>{assert.equal(pack.length,PACK_BYTES);committed++;history.push({prior:t.prior,permutation_hash:hash(5),snapshot_hash:hash(committed+80),clock});checkpoint={identity,digest:hash(committed+10),update:committed,clock,history:[...history]};return checkpoint;}}),
  rvt_close:()=>{closed++;},
  rvt_abort:()=>undefined},toPy:(a:unknown)=>a} as unknown as PyodideInterfaceLike;
 const progress=():Progress=>({processed,active:Math.min(processed,N),validation:Math.max(0,processed-N),unchanged:false,error:0,initial:processed,descent:0,initialVjp:processed,finalVjp:processed,batches,updates:committed,clock,loss:0,noProposal:0,terminal:0,unguarded:processed,resolved:0,unresolved:0,disagreement:0});
 const trainer={counters,beginTeacher:async()=>{origins.push(processed);counters.frozenCopies++;processed=0;batches=0;},teacherChunk:async(o:number,n:number)=>{assert.equal(o,processed);processed+=n;counters.teacherChunks++;},progress:async()=>{counters.progressPackets++;return progress();},setPermutation:()=>{},minibatch:async()=>{clock++;batches++;counters.minibatches++;},checkpoint:async()=>{counters.checkpointReads++;return {clock,bytes:new Uint8Array(PACK_BYTES)};},retainTeacher:async()=>{counters.teacherRetentions++;},teacherSnapshot:async(n:number)=>{counters.diagnosticReads+=Math.ceil(n/C);return {rows:new Float32Array(24*n),telemetry:new Float32Array(4*n),metadata:new Float32Array(100*n),witness:new Uint32Array(9*n)};},close:()=>{}};
 const pair={kernel:{counters:{},close:()=>{}},trainer},dev={destroy:()=>{},lost:new Promise(()=>{})};
 const session=new PrivateRVTSession(py,registry,dev as never,pair as never,{identity,reservation:{},admission:{},checkpoint} as never,identity.owner,identity.token,options,false,40);
 return {session,counters,registry,origins,get closed(){return closed;},get processed(){return processed;}};
}
test("same historical trainBlock executes 40 commits/960 clocks/286 chunks; clean path omits only audit maps",async()=>{
 const outcomes=[];
 for(const witness of [false,true]){
  const g=trainingDouble();const boundary:number[]=[],finals:number[]=[];
  try{
   for(let i=0;i<20;i++){
    const opt=witness?{onBoundary:(b:{ordinal:number;kind:string;progress:Progress})=>{boundary.push(b.ordinal);if(b.kind==="final")finals.push(b.progress.processed);}}:{};
    const r=await g.session.trainBlock(opt);assert.equal(r.status,i===19?"complete":"continue");assert.equal(r.completed,2*(i+1));assert.equal(r.checkpoint.clock,48*(i+1));assert.equal(r.softwareDiagnostic,false);
    if(i===19)outcomes.push(r.checkpoint);
   }
   assert.equal(g.processed,N,"fresh final train-only teacher executed even without witness");assert.equal(g.counters.frozenCopies,41);assert.equal(g.counters.teacherChunks,286);
   assert.equal(g.counters.minibatches,960);assert.equal(g.counters.checkpointReads,40);assert.equal(g.counters.teacherRetentions,40);
   assert.equal(g.counters.progressPackets,282);assert.equal(g.counters.diagnosticReads,witness?286:0);
   assert.deepEqual(boundary,witness?Array.from({length:41},(_,i)=>i):[]);assert.deepEqual(finals,witness?[N]:[]);
  }finally{g.session.close();}
  assert.equal(g.closed,1);assert.equal(g.registry.activeProxies,0);
 }
 assert.deepEqual(outcomes[0],outcomes[1]);
});

// Private setup experiment: reverse only exact hashed edits to accepted bytes.
const SetupPins=[{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"45b40dc87ec459f638f99aa86a6504001e55ad308073dbd9d4a96877d84aec7b","revisedSHA":"dd8a8c4f56186c8a0e3546fe96abfc2cbe789d29b59a589559ee31deba26ba46","edits":[{"start":0,"newLength":115,"newSHA":"c0b0e98ecbcaadde02baf05c88d971a2bfaad7705dcc513f38d970a7bf6813ba","oldBase64":""},{"start":1249,"newLength":193,"newSHA":"871b2e49b02ea2257dbb2800b905d6a3e3582b6d74595b2eef6b1d4b42b708d0","oldBase64":"ZXhwb3J0IGludGVyZmFjZSBSVklPcHRpb25ze2NhcGFjaXR5Om51bWJlcjttYXhCeXRlczpudW1iZXI7c2lnbmFsPzpBYm9ydFNpZ25hbDthbGxvd1NvZnR3YXJlRGlhZ25vc3RpYz86Ym9vbGVhbjtpbml0VGltZW91dE1zPzpudW1iZXI7cnVuVGltZW91dE1zPzpudW1iZXJ9Cg=="},{"start":12080,"newLength":81,"newSHA":"3544dd7f511d8bd7ad42a2f43a7e02d51c4d08d7aa37719b5e9e8dd1c9aa0f56","oldBase64":"IHJlYWRvbmx5IHNvZnR3YXJlRGlhZ25vc3RpYzpib29sZWFuOwo="},{"start":12299,"newLength":486,"newSHA":"cf9848a42a3fda60d55c49074c14a96b93eae35ff2487ebf6935ffabe18d63c1","oldBase64":"IGNvbnN0cnVjdG9yKHB5OlB5b2RpZGVJbnRlcmZhY2VMaWtlLHJlZ2lzdHJ5OlB5UHJveHlSZWdpc3RyeSxkZXZpY2U6RGV2aWNlLHBhaXI6VHJhaW5lclBhaXIsZDpEZXNjLG93bmVyOnN0cmluZyx0b2tlbjpzdHJpbmcsb3B0aW9uczpSVklPcHRpb25zLHNvZnR3YXJlOmJvb2xlYW4sdXBkYXRlczoyfDQwKXsKICB0aGlzLnB5PXB5O3RoaXMucmVnaXN0cnk9cmVnaXN0cnk7dGhpcy5kZXZpY2U9ZGV2aWNlO3RoaXMucGFpcj1wYWlyO3RoaXMuaWRlbnRpdHk9ZC5pZGVudGl0eTt0aGlzLm93bmVyPW93bmVyO3RoaXMudG9rZW49dG9rZW47dGhpcy5vcHRpb25zPXsuLi5vcHRpb25zfTt0aGlzLmNoZWNrcG9pbnQ9ZC5jaGVja3BvaW50O3RoaXMuc29mdHdhcmVEaWFnbm9zdGljPXNvZnR3YXJlO3RoaXMudXBkYXRlc0xpbWl0PXVwZGF0ZXM7Cg=="},{"start":22762,"newLength":357,"newSHA":"ab31278d397f88a9983ba1ffb17edfea3dde26a43367dad4d063e099a76a0ae8","oldBase64":""},{"start":23813,"newLength":203,"newSHA":"d1f096519f35ef1c7f9588d68a612a5416bc9a0ba933670c471c39ef82794816","oldBase64":"IGNvbnN0IGRlYWRsaW5lPXBlcmZvcm1hbmNlLm5vdygpK3RpbWVvdXQsYWRhcHRlcj1hd2FpdCBwZW5kaW5nKGdwdS5yZXF1ZXN0QWRhcHRlcigpLG9wdC5zaWduYWwsZGVhZGxpbmUpO2lmKCFhZGFwdGVyKXRocm93IG5ldyBSVklFcnJvcigiYWRhcHRlcl91bmF2YWlsYWJsZSIpOwo="},{"start":24372,"newLength":218,"newSHA":"91a6611608f0081adf95ade3db5ca31150680193c75925c2933661a1a5576053","oldBase64":"IGNvbnN0IGRldmljZT1hd2FpdCBwZW5kaW5nKGFkYXB0ZXIucmVxdWVzdERldmljZSgpLG9wdC5zaWduYWwsZGVhZGxpbmUsZD0+ZC5kZXN0cm95KCkpLG93bmVyPWdlbmVyYXRlVXVpZCgpO2xldCB0b2tlbjpzdHJpbmd8dW5kZWZpbmVkLHBhaXI6VHJhaW5lclBhaXJ8dW5kZWZpbmVkLHN1Y2Nlc3M9ZmFsc2U7Cg=="},{"start":24617,"newLength":367,"newSHA":"c0872b7ef2a7ca7cd1f1ce6ec0376105f4a5a3c018808ec4d169e3da93b22489","oldBase64":"ICBjb25zdCByZXN1bHQ9c3luYyhweSxyZWdpc3RyeSwoZ2V0LGNvbnZlcnQsY29weSk9Pntjb25zdCBmbj1nZXQoImJlZ2luX3J2dF9zZXNzaW9uIik7ZW5zdXJlKGZuLmNhbGxLd2FyZ3MpO2NvbnN0IHZhbHVlPWZuLmNhbGxLd2FyZ3MhKG93bmVyLGNvbnZlcnQocmF3KSx7bW9kZToibWFza19vbmx5IixjYXBhY2l0eTpDQVBBQ0lUWSxtYXhfYnl0ZXM6b3B0Lm1heEJ5dGVzLC4uLmxpbWl0cyhkZXZpY2UubGltaXRzKX0pO2NvbnN0IHQ9dHlwZW9mIHZhbHVlPT09InN0cmluZyI/dmFsdWU6Y29weSh2YWx1ZSk7aWYodHlwZW9mIHQ9PT0ic3RyaW5nIiYmZGlnZXN0KHQpKXRva2VuPXQ7cmV0dXJuIHQ7fSk7Cg=="},{"start":25052,"newLength":396,"newSHA":"b9efce1fac47c49654e909903fb004de32f135d3fd966e0e198ef37012f9258f","oldBase64":"ICBjb25zdCBkPXN5bmMocHkscmVnaXN0cnksKGdldCxfY29udmVydCxjb3B5KT0+Y29weShnZXQoInJ2dF9kZXNjcmlwdG9yIikob3duZXIsdG9rZW4pKSkgYXMgRGVzYztjb25zdCB1cGRhdGVzPXZhbGlkYXRlKGQscmF3LG93bmVyLHRva2VuISxvcHQsZGV2aWNlLmxpbWl0cyksaz1kLm1vZGVsLmlyLm5vZGVzLmxlbmd0aDsKICBjb25zdCByYXdCeXRlcz0obmFtZTpzdHJpbmcsbjpudW1iZXIpPT5zeW5jKHB5LHJlZ2lzdHJ5LChnZXQsX2NvbnZlcnQsY29weSk9PmJ5dGVBcnJheShjb3B5KGdldChuYW1lKShvd25lcix0b2tlbikpLG4pKTsK"},{"start":25789,"newLength":713,"newSHA":"1ba5c7ff83a2c3191ca3f089e97f9a7cde1b7c3fbb8ce0ed9cf26dbca9a1e816","oldBase64":"ICBwYWlyPWNyZWF0ZVNlbGVjdGl2ZVRyYWluZXIoe2RldmljZSxwcmVwYXJlZDpwcmVwYXJlU2VsZWN0aXZlKGQubW9kZWwsZC5ub21pbmFsLHBoeXNpY3MpLHBsYW46ZC5yZXNlcnZhdGlvbixzcGxpdHMsaW5pdGlhbCx1cGRhdGVzLHNpZ25hbDpvcHQuc2lnbmFsLHJ1blRpbWVvdXRNczpydW59KTsKICBlbnN1cmUocmVnaXN0cnkuYWN0aXZlUHJveGllcz09PTApO2F3YWl0IHBhaXIua2VybmVsLmluaXQob3B0LnNpZ25hbCxkZWFkbGluZS1wZXJmb3JtYW5jZS5ub3coKSk7Y2hlY2sob3B0LnNpZ25hbCk7CiAgZW5zdXJlKHJlZ2lzdHJ5LmFjdGl2ZVByb3hpZXM9PT0wKTthd2FpdCBwYWlyLnRyYWluZXIuaW5pdChkZWFkbGluZS1wZXJmb3JtYW5jZS5ub3coKSk7Y2hlY2sob3B0LnNpZ25hbCk7ZW5zdXJlKHJlZ2lzdHJ5LmFjdGl2ZVByb3hpZXM9PT0wKTsKICBzdWNjZXNzPXRydWU7cmV0dXJuIG5ldyBQcml2YXRlUlZUU2Vzc2lvbihweSxyZWdpc3RyeSxkZXZpY2UscGFpcixkLG93bmVyLHRva2VuISxvcHQsc29mdHdhcmUsdXBkYXRlcyk7Cg=="}]},{"path":"web/worker/optimal_webgpu_rvi_physical_session.ts","oldSHA":"cad8a3e754f0e664a71416b729784d47fa37eac94540541c463a258c249c1108","revisedSHA":"8e83c7443f29d16c8e771b3c23de8579ef765fe3513b36b6a00a5d3b5dc5a2ee","edits":[{"start":0,"newLength":68,"newSHA":"5fb4e6ca9f91fdf2a9da40dd9d1e23e8a7bdfc33171e9d91b9f6943ddef20221","oldBase64":""},{"start":12031,"newLength":357,"newSHA":"ab31278d397f88a9983ba1ffb17edfea3dde26a43367dad4d063e099a76a0ae8","oldBase64":""},{"start":13046,"newLength":203,"newSHA":"d1f096519f35ef1c7f9588d68a612a5416bc9a0ba933670c471c39ef82794816","oldBase64":"IGNvbnN0IGRlYWRsaW5lPXBlcmZvcm1hbmNlLm5vdygpK3RpbWVvdXQsYWRhcHRlcj1hd2FpdCBwZW5kaW5nKGdwdS5yZXF1ZXN0QWRhcHRlcigpLG9wdC5zaWduYWwsZGVhZGxpbmUpO2lmKCFhZGFwdGVyKXRocm93IG5ldyBSVklFcnJvcigiYWRhcHRlcl91bmF2YWlsYWJsZSIpOwo="},{"start":13309,"newLength":218,"newSHA":"91a6611608f0081adf95ade3db5ca31150680193c75925c2933661a1a5576053","oldBase64":"IGNvbnN0IGRldmljZT1hd2FpdCBwZW5kaW5nKGFkYXB0ZXIucmVxdWVzdERldmljZSgpLG9wdC5zaWduYWwsZGVhZGxpbmUsZD0+ZC5kZXN0cm95KCkpLG93bmVyPWdlbmVyYXRlVXVpZCgpO2xldCB0b2tlbjpzdHJpbmd8dW5kZWZpbmVkLHBhaXI6VHJhaW5lclBhaXJ8dW5kZWZpbmVkLHN1Y2Nlc3M9ZmFsc2U7Cg=="},{"start":13554,"newLength":367,"newSHA":"c0872b7ef2a7ca7cd1f1ce6ec0376105f4a5a3c018808ec4d169e3da93b22489","oldBase64":"ICBjb25zdCByZXN1bHQ9c3luYyhweSxyZWdpc3RyeSwoZ2V0LGNvbnZlcnQsY29weSk9Pntjb25zdCBmbj1nZXQoImJlZ2luX3J2dF9zZXNzaW9uIik7ZW5zdXJlKGZuLmNhbGxLd2FyZ3MpO2NvbnN0IHZhbHVlPWZuLmNhbGxLd2FyZ3MhKG93bmVyLGNvbnZlcnQocmF3KSx7bW9kZToibWFza19vbmx5IixjYXBhY2l0eTpDQVBBQ0lUWSxtYXhfYnl0ZXM6b3B0Lm1heEJ5dGVzLC4uLmxpbWl0cyhkZXZpY2UubGltaXRzKX0pO2NvbnN0IHQ9dHlwZW9mIHZhbHVlPT09InN0cmluZyI/dmFsdWU6Y29weSh2YWx1ZSk7aWYodHlwZW9mIHQ9PT0ic3RyaW5nIiYmZGlnZXN0KHQpKXRva2VuPXQ7cmV0dXJuIHQ7fSk7Cg=="},{"start":13989,"newLength":396,"newSHA":"b9efce1fac47c49654e909903fb004de32f135d3fd966e0e198ef37012f9258f","oldBase64":"ICBjb25zdCBkPXN5bmMocHkscmVnaXN0cnksKGdldCxfY29udmVydCxjb3B5KT0+Y29weShnZXQoInJ2dF9kZXNjcmlwdG9yIikob3duZXIsdG9rZW4pKSkgYXMgRGVzYztjb25zdCB1cGRhdGVzPXZhbGlkYXRlKGQscmF3LG93bmVyLHRva2VuISxvcHQsZGV2aWNlLmxpbWl0cyksaz1kLm1vZGVsLmlyLm5vZGVzLmxlbmd0aDsKICBjb25zdCByYXdCeXRlcz0obmFtZTpzdHJpbmcsbjpudW1iZXIpPT5zeW5jKHB5LHJlZ2lzdHJ5LChnZXQsX2NvbnZlcnQsY29weSk9PmJ5dGVBcnJheShjb3B5KGdldChuYW1lKShvd25lcix0b2tlbikpLG4pKTsK"},{"start":14726,"newLength":736,"newSHA":"38c871fb5cda17c6d12d4e4e39ae0e2eb1ef1100f22adf45b3ace01bd2304ffb","oldBase64":"ICBwYWlyPWNyZWF0ZVNlbGVjdGl2ZVRyYWluZXIoe2RldmljZSxwcmVwYXJlZDpwcmVwYXJlU2VsZWN0aXZlKGQubW9kZWwsZC5ub21pbmFsLHBoeXNpY3MpLHBsYW46ZC5yZXNlcnZhdGlvbixzcGxpdHMsaW5pdGlhbCx1cGRhdGVzLHNpZ25hbDpvcHQuc2lnbmFsLHJ1blRpbWVvdXRNczpydW59KTsKICBlbnN1cmUocmVnaXN0cnkuYWN0aXZlUHJveGllcz09PTApO2F3YWl0IHBhaXIua2VybmVsLmluaXQob3B0LnNpZ25hbCxkZWFkbGluZS1wZXJmb3JtYW5jZS5ub3coKSk7Y2hlY2sob3B0LnNpZ25hbCk7CiAgZW5zdXJlKHJlZ2lzdHJ5LmFjdGl2ZVByb3hpZXM9PT0wKTthd2FpdCBwYWlyLnRyYWluZXIuaW5pdChkZWFkbGluZS1wZXJmb3JtYW5jZS5ub3coKSk7Y2hlY2sob3B0LnNpZ25hbCk7ZW5zdXJlKHJlZ2lzdHJ5LmFjdGl2ZVByb3hpZXM9PT0wKTsKICBzdWNjZXNzPXRydWU7cmV0dXJuIHtzZXNzaW9uOm5ldyBQcml2YXRlUlZUU2Vzc2lvbihweSxyZWdpc3RyeSxkZXZpY2UscGFpcixkLG93bmVyLHRva2VuISxvcHQsZmFsc2UsdXBkYXRlcyksYWRhcHRlckV2aWRlbmNlfTsK"}]}] as const;
function restoreSetup(source:Uint8Array,path:string){
 source=restoreRBScore(source,path);
 const pin=SetupPins.find(p=>p.path===path);if(!pin)return source;
 const hash=(x:Uint8Array)=>createHash("sha256").update(x).digest("hex");
 assert.equal(hash(source),pin.revisedSHA,path);
 for(const edit of [...pin.edits].reverse()){
  assert.equal(hash(source.subarray(edit.start,edit.start+edit.newLength)),edit.newSHA,path);
  const previous=Uint8Array.from(atob(edit.oldBase64),c=>c.charCodeAt(0)),restored=new Uint8Array(source.length-edit.newLength+previous.length);
  restored.set(source.subarray(0,edit.start));restored.set(previous,edit.start);restored.set(source.subarray(edit.start+edit.newLength),edit.start+previous.length);source=restored;
 }
 assert.equal(hash(source),pin.oldSHA,path);return source;
}

// RVB03: exact byte-level reversal before historical setup/fused/R80 pins.
const RBScorePins=[{"path":"web/worker/optimal_webgpu_rvi_selective_train.ts","oldSHA":"a5a340d53b13af38b8d8cebc9faead2df10083aec0f2c05d51cdd51712f192e0","revisedSHA":"fed4d1782ef8257d4a6a9beacb2636fa46b01909e2c16fa99e399656b77ca5a4","edits":[{"start":11554,"newLength":60,"newSHA":"7dda7df2de8b005494418f8bca64606d070f26585e3659807ea5d584d3ac9ef7","oldBase64":""},{"start":18576,"newLength":340,"newSHA":"63b54ec24b4eb16666466dbaff8a78fba1d3891b64c113419205f708bed841d2","oldBase64":""},{"start":22023,"newLength":206,"newSHA":"088e0315273246c8b996249a1bb7d60972149aaf0fbcc871b06b55a178ed29cf","oldBase64":""},{"start":39821,"newLength":718,"newSHA":"77f954a18575c64190c52f88dd48bd7da37c780e01e40679b88eaff8cf043c69","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"dd8a8c4f56186c8a0e3546fe96abfc2cbe789d29b59a589559ee31deba26ba46","revisedSHA":"8cdd42d9b8756733d220ba56dd5b5382eff426a13998c41748adc0d7eec248d8","edits":[{"start":21573,"newLength":1064,"newSHA":"85d7bb84e1e2c69001a172925cc62ad37fda9ec3842987ed27825d90c155d95f","oldBase64":""}]}] as const;
function restoreRBScore(source:Uint8Array,path:string){
 const pin=RBScorePins.find(p=>p.path===path);if(!pin)return source;
 const hash=(x:Uint8Array)=>createHash("sha256").update(x).digest("hex");
 assert.equal(hash(source),pin.revisedSHA,path);
 for(const edit of [...pin.edits].reverse()){
  assert.equal(hash(source.subarray(edit.start,edit.start+edit.newLength)),edit.newSHA,path);
  const previous=Uint8Array.from(atob(edit.oldBase64),c=>c.charCodeAt(0)),restored=new Uint8Array(source.length-edit.newLength+previous.length);
  restored.set(source.subarray(0,edit.start));restored.set(previous,edit.start);
  restored.set(source.subarray(edit.start+edit.newLength),edit.start+previous.length);source=restored;
 }
 assert.equal(hash(source),pin.oldSHA,path);return source;
}
