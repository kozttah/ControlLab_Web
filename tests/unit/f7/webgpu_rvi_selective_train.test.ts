import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {prepare,type Model,type Device,RVIError,GREEDY_STAGES} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {prepareSelective,RVSPUncertain} from "../../../web/worker/optimal_webgpu_rvi_selective.ts";
import {prepareRVITrainingShaders} from "../../../web/worker/optimal_webgpu_rvi_train.ts";
import {createSelectiveTrainer,prepareSelectiveTrainingShaders,rvtiSizes,PACK_BYTES,type LimitsPlan,type Progress} from "../../../web/worker/optimal_webgpu_rvi_selective_train.ts";
import {PrivateRVTSession,openPrivateRVT,ownDiagnosticInputs,diagnosePrivateRVTMinibatch} from "../../../web/worker/optimal_webgpu_rvi_selective_train_session.ts";
import {PyProxyRegistry} from "../../../web/worker/pyproxy_guard.ts";
import type {PyodideInterfaceLike} from "../../../web/worker/pyodide_worker.ts";
const C=256,N=1536,V=96,S=N+V,P=323;
const zeros=(n:number)=>Array(n).fill(0) as number[];
function fixture(){
 const model:Model={ir:{nodes:[{opcode:0,a:-1,b:-1,c:0}],outputs:zeros(6),symbols:Array.from({length:8},(_,i)=>"s"+i)},dt:.18,substeps:1,params:[Array.from({length:6},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(1)),zeros(1)],state_lower:Array(6).fill(-1),state_upper:Array(6).fill(1),target_lower:Array(6).fill(-.2),target_upper:Array(6).fill(.2),center:zeros(6),scale:Array(6).fill(1),action_lower:[-1,-1],action_upper:[1,1]};
 const raw=[0,...model.state_lower as number[],...model.state_upper as number[],...model.target_lower as number[],...model.target_upper as number[],...model.center as number[],...model.scale as number[],...model.action_lower as number[],...model.action_upper as number[],0,0,.18,.5,1/3,1/6];
 const hi=raw.map(Math.fround),lo=raw.map((v,i)=>Math.fround(v-hi[i])),prepared=prepareSelective(model,[0,0],Float32Array.from([...hi,...lo]));
 const k=1,s=rvtiSizes(k),names=["greedy_input","model","greedy_output","greedy_staging","greedy_scratch","splits","teacher_current","teacher_previous","active_indices","permutation","network_state","regression_gradients","regression_reduction","progress","checkpoint_staging"];
 const sizes=[s[0],s[1],s[2],112*C,s[4],s[7],s[8],s[9],s[10],s[11],s[12],s[13],s[14],2*s[15],2*s[17]];
 const plan:LimitsPlan={capacity:C,graph_nodes:k,total_bytes:64*1024**2,requested_cap:64*1024**2,profile_cap:64*1024**2,base_reservation:{gpu_buffers:names.map((n,i)=>[n,sizes[i]])},extra_explicit:[["physics_hi_lo",s[5]],["guard_metadata",s[6]],["terminal_staging_delta",400*C],["metadata_current",s[19]],["lane_witness",s[20]]]};
 const initial=new Float32Array(3*P);initial[0]=-0;
 return {prepared,plan,splits:new Float32Array(6*S),initial,model};
}
type Mem={data:ArrayBuffer;destroy:()=>void;mapAsync:()=>Promise<void>;getMappedRange:(o:number,n:number)=>ArrayBuffer;unmap:()=>void};
function deviceDouble(){
 let destroyed=0,maps=0,mode="normal",activeLimit=65,lose!:()=>void;
 const lost=new Promise<void>(r=>{lose=r;}),events:string[]=[],buffers:Mem[]=[],dispatchRoster:{name:string;x:number;y:number;binding:number[]}[]=[],validatorPrefixes:number[]=[],regCounts:number[]=[];
 const device={
  limits:{maxBufferSize:96*1024**2,maxStorageBufferBindingSize:96*1024**2,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},
  lost,
  queue:{writeBuffer:(b:Mem,o:number,a:Float32Array|Uint32Array)=>{events.push("write");new Uint8Array(b.data,o,a.byteLength).set(new Uint8Array(a.buffer,a.byteOffset,a.byteLength));},submit:(ops:(()=>void)[][])=>{events.push("submit");ops.flat().forEach(f=>f());}},
  createBuffer:({size}:{size:number})=>{const b:Mem={data:new ArrayBuffer(size),destroy:()=>{destroyed++;},mapAsync:()=>{maps++;events.push("map");if(mode==="hold")return new Promise<void>(()=>{});return Promise.resolve();},getMappedRange:(o,n)=>b.data.slice(o,o+n),unmap:()=>{events.push("unmap");}};buffers.push(b);return b;},
  createShaderModule:()=>({getCompilationInfo:async()=>({messages:[]})}),createBindGroupLayout:()=>({}),createPipelineLayout:()=>({}),createBindGroup:({entries}:{entries:{resource:{buffer:Mem}}[]})=>entries.map(e=>buffers.indexOf(e.resource.buffer)),createComputePipelineAsync:async({compute}:{compute:{entryPoint:string}})=>compute.entryPoint,
  createCommandEncoder:()=>{const ops:(()=>void)[]=[];return {beginComputePass:()=>{let name="",binding:number[]=[];return {setPipeline:(p:string)=>{name=p;},setBindGroup:(_:number,b:number[])=>{binding=b;},dispatchWorkgroups:(x:number,y=1)=>{ops.push(()=>{events.push(name);dispatchRoster.push({name,x,y,binding});
    // Lifecycle double only: model alias overwrite and progress packets, not native shader/math.
    const p=new Uint32Array(buffers[15].data),codes=new Uint32Array(buffers[13].data);
    if(name==="validate_meta_rows"){
     assert.deepEqual(binding,[8,7,1,19,20,15,13]);assert.equal(x,Math.ceil(p[0]/64));
     validatorPrefixes.push(p[0]);codes.fill(mode==="uncertain"?8:mode==="malformed"?16:mode==="unknown"?7:0,0,p[0]);
    }
    if(name==="scan"){
     assert.deepEqual(binding,[8,9,10,15,7,1,19,13]);const code=mode==="uncertain"?8:mode==="malformed"?16:mode==="unknown"?7:0;
     assert.ok(codes.subarray(0,p[0]).every(v=>v===code),"validator overwrites every prefix row before scan");
     p[18]=p[0];
     if(mode==="active"){
      p[8]=Math.min(activeLimit,p[0]);p[9]=Math.max(0,p[0]-N);p[18]=0;p[20]=p[0];p[12]=p[0];p[14]=p[15]=p[0];
     }
     if(mode==="uncertain"){p[18]=0;p[22]=p[0];p[11]=8;}if(mode==="spoof"){p[11]=8;}if(mode==="bad_counts"){p[18]=0;p[22]=p[0];p[14]=1;p[11]=8;}if(mode==="bad_prefix"){p[18]=0;p[22]=p[0];p[0]--;p[11]=8;}if(mode==="malformed"||mode==="unknown"){p[11]=16;}
    }
    if(name==="regression"){assert.deepEqual(binding,[7,8,10,11,12,1,13,15]);new Float32Array(buffers[13].data).fill(.25,0,p[3]*P);regCounts.push(p[3]);}
    if(name==="adam"){assert.deepEqual(binding,[12,13,14,15]);assert.ok(new Float32Array(buffers[13].data).subarray(0,p[3]*P).every(v=>v===.25),"alias overwritten by regression before Adam reads");p[16]++;}
   });},end:()=>{}};},
   copyBufferToBuffer:(a:Mem,ao:number,b:Mem,bo:number,n:number)=>ops.push(()=>{events.push("copy");new Uint8Array(b.data,bo,n).set(new Uint8Array(a.data,ao,n));}),finish:()=>ops};},destroy:()=>{}
 };
 return {device:device as unknown as Device,events,buffers,dispatchRoster,validatorPrefixes,regCounts,activeLimit:(v:number)=>{activeLimit=v;},get destroyed(){return destroyed;},get maps(){return maps;},mode:(v:string)=>{mode=v;},lose};
}
const reason=(x:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===x;
test("RVT imports exact P03 modules and RVI04 numeric shaders, scan adds only witness validation",()=>{
 const {prepared,model}=fixture();const stock=prepare(model),old=prepareRVITrainingShaders(1),next=prepareSelectiveTrainingShaders(1);
 assert.equal(prepared.modules.score,stock.modules.score);assert.equal(prepared.modules.reduce,stock.modules.reduce);
 for(const k of ["regression","adam","pack"] as const)assert.equal(next[k],old[k]);
 assert.ok(!next.scan.includes("verify_meta")&&next.scan.includes("validation_codes[i]")&&next.scan.includes("if(ms!=0u&&ms!=8u)")&&next.scan.includes("atomicOr(&pr[11],8u)")&&next.scan.includes("gc[5]++"));
 assert.ok(next.validate.includes("validation_codes[id.x]=verify_meta(id.x)")&&next.validate.includes("total>1632u||id.x>=total")&&!next.validate.includes("atomicOr("));
 assert.ok(next.witness.includes("witness[w+j]=bitcast<u32>(score)")&&next.witness.includes("scratch[p+44u]==f32(last_ord)"));
 assert.ok(next.witness.includes("off>1632u||count>1632u-off")&&next.witness.includes("guard_meta[m+3u]==scratch[i+3u]")&&next.witness.includes("teacher_out[q+21u]==scratch[f+3u]"));
 // Lexical canary only: actual retained-command tamper is independently tested on native WebGPU by F9.
 assert.ok(next.validate.includes("let init_u=initial_cmd(initial)")&&next.validate.includes("meta_current[m+3u]==init_u[0]")&&next.validate.includes("cur[o+21u]==last_u[0]"));
 const reserved=new Set(("NULL Self abstract active alignas alignof as asm asm_fragment async attribute auto await become cast catch class co_await co_return co_yield coherent column_major common compile compile_fragment concept const_cast consteval constexpr constinit crate debugger decltype delete demote demote_to_helper do dynamic_cast enum explicit export extends extern external fallthrough filter final finally friend from fxgroup get goto groupshared highp impl implements import inline instanceof interface layout lowp macro macro_rules match mediump meta mod module move mut mutable namespace new nil noexcept noinline nointerpolation non_coherent noncoherent noperspective null nullptr of operator package packoffset partition pass patch pixelfragment precise precision premerge priv protected pub public readonly ref regardless register reinterpret_cast require resource restrict self set shared sizeof smooth snorm static static_assert static_cast std subroutine super target template this thread_local throw trait try type typedef typeid typename typeof union unless unorm unsafe unsized use using varying virtual volatile wgsl where with writeonly yield").split(" "));
 for(const shader of Object.values(next)){const tokens=shader.replace(/\/\*[\s\S]*?\*\//g,"").replace(/\/\/[^\n]*/g,"").match(/\b[A-Za-z_][A-Za-z_0-9]*\b/g)??[];assert.deepEqual(tokens.filter(word=>reserved.has(word)),[]);}
});
async function opened(g:ReturnType<typeof deviceDouble>,signal?:AbortSignal,timeout=30000){
 const r=createSelectiveTrainer({device:g.device,...fixture(),updates:2,signal,runTimeoutMs:timeout});
 await r.kernel.init(signal);await r.trainer.init();return r;
}
test("all allocations, exact signed bits, six selective passes then witness, no teacher chunk map",async()=>{
 const g=deviceDouble(),r=await opened(g);
 try{
  assert.deepEqual(g.buffers.map(b=>b.data.byteLength),rvtiSizes(1));
  assert.equal(new DataView(g.buffers[1].data).getUint32((1+43)*4,true),0x80000000);
  assert.equal(new DataView(g.buffers[12].data).getUint32(0,true),0x80000000);
  await r.trainer.beginTeacher();const start=g.events.length;
  await r.trainer.teacherChunk(0,256);
  assert.deepEqual(g.events.slice(start),["write","write","submit","copy",...GREEDY_STAGES.map(x=>x.name),"pack_witness","copy","copy","copy"]);
  assert.equal(g.maps,0);const ps=g.events.length;const p=await r.trainer.progress(true);assert.equal(p.noProposal,256);assert.equal(p.processed,256);assert.equal(g.maps,1);
  assert.deepEqual(g.events.slice(ps),["write","submit","validate_meta_rows","scan","copy","map","unmap"]);
  assert.deepEqual(g.validatorPrefixes,[256]);assert.equal(r.trainer.counters.validatorDispatches,1);
  assert.equal(r.kernel.counters.pipelineCreates,4);assert.equal(r.trainer.counters.pipelineCreates,6);
  assert.equal(r.trainer.counters.teacherDispatches,6);assert.equal(r.trainer.counters.witnessDispatches,1);
 }finally{r.trainer.close();r.kernel.close();}
 assert.equal(g.destroyed,21);
});
test("RVT04E exact historic validation helper and deterministic scan-body substitution",()=>{
 // SHA256 obtained independently from immutable A1 generated source for each K.
 // The scan hash is A1 original entry body with exactly the code lookup + unknown-code guard substitution.
 const expected=new Map<number,string[]>([
  [70,["cb90a2afeb8862c66d620e78ed721b3034be643fcbd9896d484644c11ffd5c2c","765474915256905a2660033bf680130573dbd009dcbaa2196e7fa30d0f7bc738"]],
  [79,["3184adbd21c721a83b83f334e4f4321471f7af75658118b840ab9ea46c67bf89","747a8af2931b267f6081aae45e85c0ca12484fb31a3aa6739df6bc568b14b664"]],
  [90,["5cb0458920e82d6a0b2bb6f1e7d29b1ec2d60ea468abebc0fd3d093337458bdb","1363db6873fdcd60cf3b95b0f10a3a5c209a58f4511f5ba3cca78574989f46b2"]]
 ]);
 const sha=(text:string)=>createHash("sha256").update(text).digest("hex");
 for(const [k,[h0,h1]] of expected){
  const q=prepareSelectiveTrainingShaders(k),a=q.validate.slice(q.validate.indexOf("fn initial_cmd"),q.validate.indexOf("@compute @workgroup_size(64) fn validate_meta_rows")).trimEnd(),b=q.scan.slice(q.scan.indexOf("@compute @workgroup_size(1) fn scan()"));
  assert.equal(sha(a),h0);assert.equal(sha(b),h1);
  assert.equal(q.regression,prepareRVITrainingShaders(k).regression);assert.equal(q.adam,prepareRVITrainingShaders(k).adam);
 }
});
test("same existing gradient allocation reused for every processed prefix including final train-only",async()=>{
 const g=deviceDouble(),r=await opened(g),codes=new Uint32Array(g.buffers[13].data);
 try{
  codes.fill(0xffffffff);await r.trainer.beginTeacher();
  for(let off=0;off<1280;off+=C)await r.trainer.teacherChunk(off,C);
  await r.trainer.progress(true);assert.ok(codes.subarray(0,1280).every(v=>v===0));assert.equal(codes[1280],0xffffffff);
  codes.fill(0xffffffff);await r.trainer.teacherChunk(1280,C);await r.trainer.teacherChunk(N,V);await r.trainer.progress(true);
  assert.ok(codes.subarray(0,S).every(v=>v===0));assert.equal(codes[S],0xffffffff);
  codes.fill(0xffffffff);await r.trainer.beginTeacher();for(let off=0;off<N;off+=C)await r.trainer.teacherChunk(off,C);
  await r.trainer.progress(true);assert.ok(codes.subarray(0,N).every(v=>v===0));assert.equal(codes[N],0xffffffff);
  assert.deepEqual(g.validatorPrefixes,[1280,S,N]);assert.deepEqual(g.dispatchRoster.filter(x=>x.name==="validate_meta_rows").map(x=>x.x),[20,26,24]);
  assert.equal(r.trainer.counters.validatorDispatches,3);assert.equal(g.maps,3);assert.equal(g.buffers.length,21);
 }finally{r.trainer.close();r.kernel.close();}
 assert.equal(g.destroyed,21);
});
test("sticky prior error still overwrites the entire prefix before ordered scan refuses",async()=>{
 const g=deviceDouble(),r=await opened(g),codes=new Uint32Array(g.buffers[13].data),pr=new Uint32Array(g.buffers[15].data);
 try{
  await r.trainer.beginTeacher();await r.trainer.teacherChunk(0,C);codes.fill(0xffffffff);pr[11]=1;
  await assert.rejects(r.trainer.progress(true),reason("invalid_readback"));
  assert.deepEqual(g.validatorPrefixes,[C]);assert.ok(codes.subarray(0,C).every(x=>x===0));assert.equal(codes[C],0xffffffff);
  assert.equal(r.trainer.counters.minibatches,0);assert.equal(r.trainer.counters.checkpointReads,0);
 }finally{r.trainer.close();r.kernel.close();}
});
for(const limit of [65,127])test("regression overwrites alias before Adam including short batch "+limit,async()=>{
 const g=deviceDouble(),r=await opened(g);g.mode("active");g.activeLimit(limit);
 try{
  await r.trainer.beginTeacher();for(let off=0;off<S;off+=C)await r.trainer.teacherChunk(off,Math.min(C,S-off));
  const p=await r.trainer.progress(true);assert.equal(p.active,limit);r.trainer.setPermutation(Array.from({length:limit},(_,i)=>i));
  const scratch=new Uint32Array(g.buffers[13].data);scratch.fill(0xffffffff);
  await r.trainer.minibatch(0,64);await r.trainer.progress(false);
  scratch.fill(0xffffffff);await r.trainer.minibatch(64,limit-64);await r.trainer.progress(false);
  assert.deepEqual(g.regCounts,[64,limit-64]);assert.equal(g.validatorPrefixes.length,1);assert.equal(r.trainer.counters.validatorDispatches,1);assert.equal(g.maps,3);
  assert.equal(scratch[(limit-64)*P],0xffffffff,"tail untouched and outside Adam read prefix");
 }finally{r.trainer.close();r.kernel.close();}
 assert.equal(g.destroyed,21);
});
test("exact stock regression writes all P slots and ordered Adam reads only count*P",()=>{
 const q=prepareRVITrainingShaders(79);
 for(const fragment of ["grad[off+14u*i+a]","grad[off+84u+a]","grad[off+98u+14u*i+a]","grad[off+294u+a]","grad[off+308u+a]","grad[off+322u]"])assert.ok(q.regression.includes(fragment));
 assert.ok(q.adam.includes("for(var j=0u;j<count;j++){g+=grad[j*323u+i];}")&&q.adam.includes("atomicLoad(&pr[11])!=0u"));
 const indexes=[];for(let a=0;a<14;a++){for(let i=0;i<6;i++)indexes.push(14*i+a);indexes.push(84+a);for(let i=0;i<14;i++)indexes.push(98+14*i+a);indexes.push(294+a,308+a);}indexes.push(322);
 assert.deepEqual(indexes.sort((a,b)=>a-b),Array.from({length:P},(_,i)=>i));
 for(let count=1;count<=64;count++){const written=new Set<number>();for(let j=0;j<count;j++)for(const i of indexes)written.add(j*P+i);assert.equal(written.size,count*P);for(let i=0;i<count*P;i++)assert.ok(written.has(i));}
});
for(const failure of ["bindings","groups","cap"] as const)test("refuse before first allocation "+failure,()=>{
 const g=deviceDouble(),f=fixture();if(failure==="bindings")g.device.limits.maxStorageBuffersPerShaderStage=7;
 if(failure==="groups")g.device.limits.maxComputeWorkgroupsPerDimension=66;if(failure==="cap")f.plan.requested_cap=0;
 assert.throws(()=>createSelectiveTrainer({device:g.device,...f,updates:2,runTimeoutMs:30000}),reason("resource_limit"));
 assert.equal(g.buffers.length,0);
});
for(const mode of ["uncertain","spoof","bad_counts","bad_prefix","malformed","unknown"] as const)test("guard progress rejects before optimizer "+mode,async()=>{
 const g=deviceDouble(),r=await opened(g);
 try{await r.trainer.beginTeacher();await r.trainer.teacherChunk(0,C);g.mode(mode);
  await assert.rejects(r.trainer.progress(true),mode==="uncertain"?(e:unknown)=>e instanceof RVSPUncertain:reason("invalid_readback"));
  assert.equal(r.trainer.counters.minibatches,0);assert.equal(r.trainer.counters.checkpointReads,0);
 }finally{r.trainer.close();r.kernel.close();}
 assert.equal(g.destroyed,21);
});
for(const kind of ["cancelled","device_lost","timeout"] as const)test("pending progress map "+kind,async()=>{
 const g=deviceDouble(),ctl=new AbortController(),r=await opened(g,ctl.signal,kind==="timeout"?5:30000);
 try{await r.trainer.beginTeacher();await r.trainer.teacherChunk(0,C);g.mode("hold");const p=r.trainer.progress(true);
  if(kind==="cancelled")ctl.abort();if(kind==="device_lost")g.lose();await assert.rejects(p,reason(kind));
 }finally{r.trainer.close();r.kernel.close();}
 assert.equal(g.destroyed,21);
});
test("diagnostic teacher maps occur only after full teacher, exact detached arrays",async()=>{
 const g=deviceDouble(),r=await opened(g);
 try{await r.trainer.beginTeacher();for(let o=0;o<N;o+=C)await r.trainer.teacherChunk(o,C);assert.equal(g.maps,0);
  await r.trainer.progress(true);const x=await r.trainer.teacherSnapshot(N);
  assert.deepEqual([x.rows.length,x.telemetry.length,x.metadata.length,x.witness.length],[24*N,4*N,100*N,9*N]);
  assert.equal(r.trainer.counters.diagnosticReads,6);assert.equal(r.trainer.counters.witnessDiagnosticReads,6);
  assert.equal(r.trainer.counters.diagnosticBytes,512*N);assert.equal(r.trainer.counters.witnessDiagnosticBytes,36*N);
 }finally{r.trainer.close();r.kernel.close();}
 assert.equal(g.destroyed,21);
});
test("adapter opening owns DTO/options synchronously, cleanup on descriptor refusal",async()=>{
 const registry=new PyProxyRegistry(),g=deviceDouble();let release!:(v:unknown)=>void,closeCount=0,seen:unknown[]|undefined;
 const adapter=new Promise(resolve=>{release=resolve;}),begin=Object.assign(()=>{}, {callKwargs:(...args:unknown[])=>{seen=args;return "a".repeat(64);}});
 const py={pyimport:()=>({begin_rvt_session:begin,rvt_descriptor:()=>{throw new RVIError("unsupported_profile");},rvt_close:()=>{closeCount++;}}),toPy:(x:unknown)=>x} as unknown as PyodideInterfaceLike;
 const props=new Map(["constructor","isSecureContext","navigator"].map(k=>[k,Object.getOwnPropertyDescriptor(globalThis,k)]));
 try{
  Object.defineProperty(globalThis,"constructor",{value:class DedicatedWorkerGlobalScope{},configurable:true});Object.defineProperty(globalThis,"isSecureContext",{value:true,configurable:true});Object.defineProperty(globalThis,"navigator",{value:{gpu:{requestAdapter:()=>adapter}},configurable:true});
  const raw={nested:{name:"original",signed:0}},options={capacity:C,maxBytes:64*1024**2,allowSoftwareDiagnostic:true,initTimeoutMs:75000};
  const pending=openPrivateRVT(py,registry,raw,options);raw.nested.name="mutated";raw.nested.signed=1;options.maxBytes=0;options.allowSoftwareDiagnostic=false;
  release({info:{isFallbackAdapter:true},requestDevice:async()=>g.device});await assert.rejects(pending,reason("unsupported_profile"));
  assert.deepEqual(seen?.[1],{nested:{name:"original",signed:0}});assert.equal((seen?.[2] as {max_bytes:number}).max_bytes,64*1024**2);
  assert.equal(closeCount,1);assert.equal(registry.activeProxies,0);assert.equal(g.buffers.length,0);
 }finally{for(const [k,d] of props){if(d)Object.defineProperty(globalThis,k,d);else Reflect.deleteProperty(globalThis,k);}}
});
test("negative zero raw DTO refuses before adapter/Python conversion; byte snapshot signed zero remains supported",async()=>{
 const registry=new PyProxyRegistry();let calls=0;
 const py={pyimport:()=>{calls++;throw Error("unexpected Python access");},toPy:()=>{calls++;throw Error("unexpected conversion");}} as unknown as PyodideInterfaceLike;
 const props=new Map(["navigator"].map(k=>[k,Object.getOwnPropertyDescriptor(globalThis,k)]));
 try{
  Object.defineProperty(globalThis,"navigator",{value:{gpu:{requestAdapter:()=>{calls++;throw Error("unexpected adapter access");}}},configurable:true});
  await assert.rejects(openPrivateRVT(py,registry,{nominal_action:[-0,0]},{capacity:C,maxBytes:64*1024**2}),reason("unsupported_profile"));
  assert.equal(calls,0);assert.equal(registry.activeProxies,0);
 }finally{for(const [k,d] of props){if(d)Object.defineProperty(globalThis,k,d);else Reflect.deleteProperty(globalThis,k);}}
});
test("isolated diagnostic owns finite score and unique origin arrays before asynchronous opening",async()=>{
 const scores=[-0,.25],rows=[1,5],x=ownDiagnosticInputs(scores,rows);
 scores[0]=1;scores[1]=.8;rows[0]=3;rows[1]=4;assert.deepEqual(x,{scores:[-0,.25],rows:[1,5]});
 const registry=new PyProxyRegistry(),py={pyimport:()=>{throw Error("unexpected Python access");}} as unknown as PyodideInterfaceLike;
 for(const [s,r] of [[[],[]],[[NaN],[0]],[[.1,.2],[1,1]],[[.5],[N]],[new Array(1),[0]]])await assert.rejects(diagnosePrivateRVTMinibatch(py,registry,{}, {capacity:C,maxBytes:64*1024**2},s,r),reason("unsupported_profile"));
 assert.equal(registry.activeProxies,0);
});
/** State-machine double, separate from the native F9 gate. No numerical teacher or optimizer claim. */
function sessionDouble(updates:2|40){
 const g=deviceDouble(),registry=new PyProxyRegistry(),owner="owner",token="a".repeat(64),identity={owner,token},hash=(n:number)=>n.toString(16).padStart(64,"0");
 let committed=0,clock=0,processed=0,batches=0,freezes=0,retains=0,closed=0,history:Record<string,unknown>[]=[];
 let checkpoint={identity,digest:hash(0),update:0,clock:0,history};
 const fn={
  rvt_begin_update:()=>({identity,generation:committed+1,update:committed+1,prior:checkpoint.digest}),
  rvt_permutation:Object.assign(()=>{}, {callKwargs:()=>({status:"train",indices:Array.from({length:640},(_,i)=>i),digest:hash(100)})}),
  rvt_commit:Object.assign(()=>{}, {callKwargs:(_owner:unknown,_token:unknown,t:{prior:string},bytes:Uint8Array)=>{assert.equal(bytes.length,PACK_BYTES);committed++;history=[...history,{prior:t.prior,permutation_hash:hash(100),clock,snapshot_hash:hash(200)}];checkpoint={identity,digest:hash(committed),update:committed,clock,history};return checkpoint;}}),
  rvt_close:()=>{closed++;},rvt_abort:()=>undefined
 };
 const py={pyimport:(name:string)=>name==="builtins"?{bytes:(a:Uint8Array)=>a.slice()}:fn,toPy:(a:unknown)=>a} as unknown as PyodideInterfaceLike;
 const progress=():Progress=>({processed,active:640,validation:96,unchanged:false,error:0,initial:processed,descent:0,initialVjp:processed,finalVjp:processed,batches,updates:committed,clock,loss:0,noProposal:0,terminal:0,unguarded:processed,resolved:0,unresolved:0,disagreement:0});
 const trainer={counters:{},beginTeacher:async()=>{freezes++;processed=0;batches=0;},teacherChunk:async(o:number,n:number)=>{assert.equal(o,processed);processed+=n;},progress:async()=>progress(),setPermutation:()=>{},minibatch:async()=>{clock++;batches++;},checkpoint:async()=>({clock,bytes:new Uint8Array(PACK_BYTES)}),retainTeacher:async()=>{retains++;},teacherSnapshot:async(n:number)=>({rows:new Float32Array(24*n),telemetry:new Float32Array(4*n),metadata:new Float32Array(100*n),witness:new Uint32Array(9*n)}),close:()=>{}};
 const pair={kernel:{counters:{},close:()=>{}},trainer};
 const session=new PrivateRVTSession(py,registry,g.device,pair as never,{identity,reservation:{},admission:{},checkpoint} as never,owner,token,{capacity:C,maxBytes:64*1024**2},true,updates);
 return {session,get freezes(){return freezes;},get retains(){return retains;},get closed(){return closed;},registry};
}
test("two continuous u40 blocks retain model and clock, callback ordinals actual full teacher",async()=>{
 const g=sessionDouble(40),ord:number[]=[];
 try{const opts={onBoundary:(b:{ordinal:number;kind:string;progress:Progress;pack:Uint8Array|null})=>{assert.equal(b.kind,"update");assert.equal(b.progress.processed,S);assert.equal(b.progress.batches,0);assert.equal(b.pack?.length,PACK_BYTES);ord.push(b.ordinal);}};
  const a=await g.session.trainBlock(opts),b=await g.session.trainBlock(opts);
  assert.equal(a.status,"continue");assert.equal(b.status,"continue");assert.equal(a.completed,2);assert.equal(b.completed,4);assert.equal(b.checkpoint.clock,40);
  assert.deepEqual(ord,[0,1,2,3]);assert.equal(g.freezes,4);assert.equal(g.retains,4);
 }finally{g.session.close();}
 assert.equal(g.closed,1);assert.equal(g.registry.activeProxies,0);
});
test("u2 emits post-commit updates and distinct fresh final, parallel block refuses",async()=>{
 const g=sessionDouble(2),ord:string[]=[];let release!:()=>void,reach!:()=>void;
 const reached=new Promise<void>(r=>{reach=r;}),hold=new Promise<void>(r=>{release=r;});
 try{const p=g.session.trainBlock({onBoundary:async b=>{ord.push(b.kind+":"+b.ordinal);if(b.ordinal===0){reach();await hold;}if(b.kind==="final"){assert.equal(b.progress.processed,N);assert.equal(b.pack,null);}}});
  await reached;await assert.rejects(g.session.trainBlock(),reason("unsupported_profile"));release();const result=await p;
  assert.equal(result.status,"complete");assert.equal(result.completed,2);assert.equal(result.checkpoint.clock,20);
  assert.deepEqual(ord,["update:0","update:1","final:2"]);assert.equal(g.freezes,3);assert.equal(g.retains,2);
 }finally{g.session.close();}
 assert.equal(g.closed,1);
});
