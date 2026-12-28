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
const read=(filename:string)=>readFileSync(new URL("../../../web/worker/"+filename,import.meta.url).pathname,"utf8");
async function withWorker<T>(adapter:()=>Promise<unknown>,work:()=>Promise<T>){
 const props=new Map(["constructor","isSecureContext","navigator"].map(k=>[k,Object.getOwnPropertyDescriptor(globalThis,k)]));
 try{
  Object.defineProperty(globalThis,"constructor",{value:class DedicatedWorkerGlobalScope{},configurable:true});
  Object.defineProperty(globalThis,"isSecureContext",{value:true,configurable:true});
  Object.defineProperty(globalThis,"navigator",{value:{gpu:{requestAdapter:adapter}},configurable:true});
  return await work();
 }finally{for(const [k,d] of props){if(d)Object.defineProperty(globalThis,k,d);else Reflect.deleteProperty(globalThis,k);}}
}
const limits={
 maxBufferSize:128*1024**2,maxStorageBufferBindingSize:128*1024**2,maxStorageBuffersPerShaderStage:8,
 maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535
};
const deviceLimits:Record<string,number>= {max_buffer_size:limits.maxBufferSize,max_storage_binding:limits.maxStorageBufferBindingSize,max_workgroups:limits.maxComputeWorkgroupsPerDimension,max_invocations:limits.maxComputeInvocationsPerWorkgroup,max_workgroup_size_x:limits.maxComputeWorkgroupSizeX,max_storage_buffers:limits.maxStorageBuffersPerShaderStage};
const hash=(n:number)=>n.toString(16).padStart(64,"0");
function shellDouble(seed=0,updates=40,failInfo=0,failPipeline=0,holdPipeline=false){
 const registry=new PyProxyRegistry(),token=hash(1),raw={profile:"mobile",training:{seed,updates}},allocations:{destroy:()=>void}[]=[];
 let started=0,closed=0,destroyed=0,deviceDestroyed=0,seen:unknown,owner="";
 let infos=0,pipelines=0,inFlight=0,maxFlight=0,dispatch=0,submits=0,releaseHeld:(()=>void)[]=[],pipelineNames:string[]=[];
 const observe=async<T>(v:T,hold=false)=>{inFlight++;maxFlight=Math.max(maxFlight,inFlight);try{
  if(hold)await new Promise<void>(r=>releaseHeld.push(r));else await new Promise(r=>setTimeout(r,1));return v;
 }finally{inFlight--;}};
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
 const dev={limits,lost:new Promise(()=>{}),queue:{writeBuffer:()=>{},submit:()=>{submits++;}},createBuffer:()=>{const b={destroy:()=>{destroyed++;}};allocations.push(b);return b;},
  createShaderModule:()=>({getCompilationInfo:async()=>{const i=++infos;return observe({messages:i===failInfo?[{type:"error"}]:[]});}}),createBindGroupLayout:()=>({}),createPipelineLayout:()=>({}),createBindGroup:()=>({}),createComputePipelineAsync:async({compute}:{compute:{entryPoint:string}})=>{const i=++pipelines;pipelineNames.push(compute.entryPoint);const r=await observe({},holdPipeline);if(i===failPipeline)throw Error("fake pipeline failure");return r;},createCommandEncoder:()=>{dispatch++;throw Error("opening-only");},destroy:()=>{deviceDestroyed++;}} as unknown as Device;
 const adapter={info:{vendor:"apple",isFallbackAdapter:false},requestDevice:async()=>dev};
 return {registry,raw,py,adapter,reservation,funcs,allocations,get started(){return started;},get seen(){return seen;},get destroyed(){return destroyed;},get closed(){return closed;},get deviceDestroyed(){return deviceDestroyed;},get infos(){return infos;},get pipelines(){return pipelines;},get inFlight(){return inFlight;},get maxFlight(){return maxFlight;},get dispatch(){return dispatch;},get submits(){return submits;},pipelineNames,release:()=>{for(const r of releaseHeld)r();}};
}
import {compileWaves,privateSetupTimer} from "../../../web/worker/optimal_webgpu_compile_wave.ts";
function deferred(){let resolve!:(v:number)=>void,reject!:(e:Error)=>void;const p=new Promise<number>((a,b)=>{resolve=a;reject=b;});return {p,resolve,reject};}
const tick=()=>new Promise(r=>setTimeout(r,0));
test("width2 full-group transaction: no publication until all ordered waves succeed",async()=>{
 const ds=Array.from({length:5},deferred),started:number[]=[],published:number[]=[];
 const r=compileWaves([0,1,2,3,4],i=>{started.push(i);return ds[i].p;},(_i,v)=>published.push(v),()=>{});
 await tick();assert.deepEqual(started,[0,1]);ds[1].resolve(1);ds[0].resolve(0);await tick();assert.deepEqual(started,[0,1,2,3]);assert.deepEqual(published,[]);
 ds[3].resolve(3);ds[2].resolve(2);await tick();assert.deepEqual(started,[0,1,2,3,4]);assert.deepEqual(published,[]);ds[4].resolve(4);await r;assert.deepEqual(published,[0,1,2,3,4]);
});
test("later wave failure drains bounded sibling, no previous-wave publication",async()=>{
 const ds=Array.from({length:5},deferred),started:number[]=[],published:number[]=[];let settled=false;
 const r=compileWaves([0,1,2,3,4],i=>{started.push(i);return ds[i].p;},i=>published.push(i),()=>{}).then(()=>assert.fail("must fail"),e=>{settled=true;assert.match(e.message,/rejected/);});
 ds[0].resolve(0);ds[1].resolve(1);await tick();ds[2].reject(Error("rejected"));await tick();assert.equal(settled,false);ds[3].resolve(3);await r;
 assert.deepEqual(started,[0,1,2,3]);assert.deepEqual(published,[]);
});
test("cancel at wave resolution suppresses whole-group publication",async()=>{
 const a=deferred(),b=deferred(),published:number[]=[];let cancel=false;
 const r=compileWaves([0,1],i=>[a,b][i].p,i=>published.push(i),()=>{if(cancel)throw Error("cancelled");});
 cancel=true;a.resolve(0);b.resolve(1);await assert.rejects(r,/cancelled/);assert.deepEqual(published,[]);
});
test("private Q01 opening serial/width2 same inventory and marks, only max in-flight changes",async()=>{
 for(const mode of [undefined,"serial","width2"] as const){
 const g=shellDouble();
 await withWorker(async()=>g.adapter,async()=>{
 const {session}=await openPhysicalRVT(g.py,g.registry,g.raw,{...options,...(mode===undefined?{}:{experimentalSetup:mode})});
 assert.equal(g.infos,9);assert.equal(g.pipelines,10);assert.equal(g.maxFlight,mode==="width2"?2:1);
 assert.deepEqual(g.pipelineNames,["score_lanes","reduce_initial","reduce_final","selected_vjp","pack_witness","validate_meta_rows","scan","regression","adam","pack"]);
 assert.equal(g.allocations.length,21);assert.equal(g.dispatch,0);assert.equal(g.submits,0);
 assert.equal(session.counters.kernel.pipelineCreates,4);assert.equal(session.counters.trainer.pipelineCreates,6);
 assert.equal(session.setupProfile?.mode,mode);
 if(mode){const p=session.setupProfile!;assert.ok(Object.isFrozen(p)&&Object.isFrozen(p.marks));const values=Object.values(p.marks);assert.equal(values.length,18);assert.ok(values.every((v,i)=>Number.isFinite(v)&&(i===0||v>=values[i-1])));}
 session.close();session.close();
 });assert.equal(g.closed,1);assert.equal(g.destroyed,21);assert.equal(g.deviceDestroyed,1);assert.equal(g.registry.activeProxies,0);
 }
});
test("experimental setup only explicit Q01 roster, invalid modes before allocation",async()=>{
 let requests=0;for(const [seed,updates,mode] of [[4,40,"width2"],[0,2,"width2"],[0,40,"width3"]] as const){
 const g=shellDouble(seed,updates);await withWorker(async()=>{requests++;return g.adapter;},async()=>{await assert.rejects(openPhysicalRVT(g.py,g.registry,g.raw,{...options,experimentalSetup:mode} as never),reason("unsupported_profile"));});
 assert.equal(g.allocations.length,0);
 }assert.equal(requests,0);
});
test("parallel compile-info error drains same wave, no later pipeline work, cleanup",async()=>{
 const g=shellDouble(0,40,1);
 await withWorker(async()=>g.adapter,async()=>{await assert.rejects(openPhysicalRVT(g.py,g.registry,g.raw,{...options,experimentalSetup:"width2"}),reason("compute_failed"));});
 assert.equal(g.infos,2);assert.equal(g.pipelines,0);assert.equal(g.inFlight,0);assert.equal(g.closed,1);assert.equal(g.destroyed,21);assert.equal(g.deviceDestroyed,1);
});
test("parallel later pipeline error drains sibling, no next wave, cleanup exact",async()=>{
 const g=shellDouble(0,40,0,3);
 await withWorker(async()=>g.adapter,async()=>{await assert.rejects(openPhysicalRVT(g.py,g.registry,g.raw,{...options,experimentalSetup:"width2"}),reason("compute_failed"));});
 assert.equal(g.infos,3);assert.equal(g.pipelines,4);assert.equal(g.inFlight,0);assert.equal(g.closed,1);assert.equal(g.destroyed,21);assert.equal(g.deviceDestroyed,1);
});
test("cancel during native compile permits late native settlement but never next wave or publication",async()=>{
 const g=shellDouble(0,40,0,0,true),ctl=new AbortController();
 await withWorker(async()=>g.adapter,async()=>{
 const p=openPhysicalRVT(g.py,g.registry,g.raw,{...options,experimentalSetup:"width2",signal:ctl.signal});
 const rejected=assert.rejects(p,reason("cancelled"));
 for(let i=0;i<100&&g.pipelines<2;i++)await tick();assert.equal(g.pipelines,2);ctl.abort();await rejected;
 g.release();await tick();assert.equal(g.pipelines,2);assert.equal(g.inFlight,0);
 });
 assert.equal(g.closed,1);assert.equal(g.destroyed,21);assert.equal(g.deviceDestroyed,1);assert.equal(g.registry.activeProxies,0);
});

test("software-only private Q01 opener supports explicit width2 with seven old admission guards",async()=>{
 const g=shellDouble();
 await withWorker(async()=>({...g.adapter,info:{vendor:"unknown",description:"SwiftShader",isFallbackAdapter:true}}),async()=>{
  const session=await openPrivateRVT(g.py,g.registry,g.raw,{capacity:256,maxBytes:96*1024**2,allowSoftwareDiagnostic:true,experimentalSetup:"width2"});
  assert.equal(session.softwareDiagnostic,true);assert.equal(session.setupProfile?.mode,"width2");assert.equal(g.maxFlight,2);assert.equal(g.infos,9);assert.equal(g.pipelines,10);session.close();
 });
 assert.equal(g.closed,1);assert.equal(g.destroyed,21);assert.equal(g.deviceDestroyed,1);
});
// Private setup experiment: reverse only exact hashed edits to accepted bytes.
const SetupPins=[{"path":"web/worker/optimal_webgpu_rvi_selective_train.ts","oldSHA":"8ddc779b5210b2151be7d6d37929d74965e786ccdc7c99dbf4bc439a094832d6","revisedSHA":"a5a340d53b13af38b8d8cebc9faead2df10083aec0f2c05d51cdd51712f192e0","edits":[{"start":0,"newLength":63,"newSHA":"73eec13cba68e927b6e5f17b6a705a7e28eff207b756e746c3bd2b2b2b53bf97","oldBase64":""},{"start":11866,"newLength":174,"newSHA":"7d200f2470d908b1c55dbe9c8f4ed5f4bbfe66cd7b17fbf97ae71b7dd8320787","oldBase64":"IHByaXZhdGUgcmVhZG9ubHkgZGV2aWNlOkRldmljZTsgcHJpdmF0ZSByZWFkb25seSBidWZmZXJzOkJ1ZmZlcltdPVtdOyBwcml2YXRlIHJlYWRvbmx5IG1vZHVsZXM6U2VsZWN0aXZlUHJlcGFyZWRbJ21vZHVsZXMnXTsK"},{"start":12590,"newLength":161,"newSHA":"a13c28959557583f444df01737f8884a010639b22c0bc8e7cd8623b8c358bea2","oldBase64":"ICB0aGlzLmRldmljZT1kZXZpY2U7dGhpcy5tYXhSb3dzPUM7dGhpcy5hbGxvY2F0ZWRCeXRlcz1ieXRlczt0aGlzLmNvdW50ZXJzLmFsbG9jYXRlZEJ5dGVzPWJ5dGVzO3RoaXMubW9kdWxlcz17Li4ucC5tb2R1bGVzfTsK"},{"start":14945,"newLength":181,"newSHA":"f7567f41ee1469b92a4f45ad132c7d0960d0d32cd617be792515312c4606f5cf","oldBase64":"IGFzeW5jIGluaXQoc2lnbmFsPzpBYm9ydFNpZ25hbCx0aW1lb3V0TXM9MzAwMDApewo="},{"start":15327,"newLength":900,"newSHA":"2a8cf13ff705fd3b4f135491582aff8b0bca7a4970ce2568ae8fcf7b715fb76a","oldBase64":""},{"start":16754,"newLength":5,"newSHA":"c41c47a088a77750b348024fd7eb4420d0097a573aebaf26a604c1176febae76","oldBase64":""},{"start":17245,"newLength":466,"newSHA":"e13340bba045076347f3009fdc4cc7163cb25690367cf5728f79b66d9970ecb1","oldBase64":""},{"start":18098,"newLength":5,"newSHA":"c41c47a088a77750b348024fd7eb4420d0097a573aebaf26a604c1176febae76","oldBase64":""},{"start":25143,"newLength":290,"newSHA":"03b4ee6f7ffa926934108b7b48d2a75cd39323b4361e60da950191bb814cef36","oldBase64":"IGFzeW5jIGluaXQodGltZW91dE1zPTc1MDAwKXsKICB0aGlzLmNoZWNrKCk7cmVxdWlyZVRoYXQoIXRoaXMuaW5pdGlhbGl6ZWQpO2NvbnN0IGI9dGhpcy5idWZmZXJzLGc9dGhpcy5rZXJuZWwudHJhaW5pbmdCdWZmZXJzKCksc2hhZGVycz1wcmVwYXJlU2VsZWN0aXZlVHJhaW5pbmdTaGFkZXJzKHRoaXMuZ3JhcGhOb2Rlcyk7Cg=="},{"start":26470,"newLength":919,"newSHA":"6a46f99d864ac666c04939aa116f93e86dda862d17dfb54e479fe9f36606886a","oldBase64":""},{"start":28226,"newLength":5,"newSHA":"c41c47a088a77750b348024fd7eb4420d0097a573aebaf26a604c1176febae76","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"45b40dc87ec459f638f99aa86a6504001e55ad308073dbd9d4a96877d84aec7b","revisedSHA":"dd8a8c4f56186c8a0e3546fe96abfc2cbe789d29b59a589559ee31deba26ba46","edits":[{"start":0,"newLength":115,"newSHA":"c0b0e98ecbcaadde02baf05c88d971a2bfaad7705dcc513f38d970a7bf6813ba","oldBase64":""},{"start":1249,"newLength":193,"newSHA":"871b2e49b02ea2257dbb2800b905d6a3e3582b6d74595b2eef6b1d4b42b708d0","oldBase64":"ZXhwb3J0IGludGVyZmFjZSBSVklPcHRpb25ze2NhcGFjaXR5Om51bWJlcjttYXhCeXRlczpudW1iZXI7c2lnbmFsPzpBYm9ydFNpZ25hbDthbGxvd1NvZnR3YXJlRGlhZ25vc3RpYz86Ym9vbGVhbjtpbml0VGltZW91dE1zPzpudW1iZXI7cnVuVGltZW91dE1zPzpudW1iZXJ9Cg=="},{"start":12080,"newLength":81,"newSHA":"3544dd7f511d8bd7ad42a2f43a7e02d51c4d08d7aa37719b5e9e8dd1c9aa0f56","oldBase64":"IHJlYWRvbmx5IHNvZnR3YXJlRGlhZ25vc3RpYzpib29sZWFuOwo="},{"start":12299,"newLength":486,"newSHA":"cf9848a42a3fda60d55c49074c14a96b93eae35ff2487ebf6935ffabe18d63c1","oldBase64":"IGNvbnN0cnVjdG9yKHB5OlB5b2RpZGVJbnRlcmZhY2VMaWtlLHJlZ2lzdHJ5OlB5UHJveHlSZWdpc3RyeSxkZXZpY2U6RGV2aWNlLHBhaXI6VHJhaW5lclBhaXIsZDpEZXNjLG93bmVyOnN0cmluZyx0b2tlbjpzdHJpbmcsb3B0aW9uczpSVklPcHRpb25zLHNvZnR3YXJlOmJvb2xlYW4sdXBkYXRlczoyfDQwKXsKICB0aGlzLnB5PXB5O3RoaXMucmVnaXN0cnk9cmVnaXN0cnk7dGhpcy5kZXZpY2U9ZGV2aWNlO3RoaXMucGFpcj1wYWlyO3RoaXMuaWRlbnRpdHk9ZC5pZGVudGl0eTt0aGlzLm93bmVyPW93bmVyO3RoaXMudG9rZW49dG9rZW47dGhpcy5vcHRpb25zPXsuLi5vcHRpb25zfTt0aGlzLmNoZWNrcG9pbnQ9ZC5jaGVja3BvaW50O3RoaXMuc29mdHdhcmVEaWFnbm9zdGljPXNvZnR3YXJlO3RoaXMudXBkYXRlc0xpbWl0PXVwZGF0ZXM7Cg=="},{"start":22762,"newLength":357,"newSHA":"ab31278d397f88a9983ba1ffb17edfea3dde26a43367dad4d063e099a76a0ae8","oldBase64":""},{"start":23813,"newLength":203,"newSHA":"d1f096519f35ef1c7f9588d68a612a5416bc9a0ba933670c471c39ef82794816","oldBase64":"IGNvbnN0IGRlYWRsaW5lPXBlcmZvcm1hbmNlLm5vdygpK3RpbWVvdXQsYWRhcHRlcj1hd2FpdCBwZW5kaW5nKGdwdS5yZXF1ZXN0QWRhcHRlcigpLG9wdC5zaWduYWwsZGVhZGxpbmUpO2lmKCFhZGFwdGVyKXRocm93IG5ldyBSVklFcnJvcigiYWRhcHRlcl91bmF2YWlsYWJsZSIpOwo="},{"start":24372,"newLength":218,"newSHA":"91a6611608f0081adf95ade3db5ca31150680193c75925c2933661a1a5576053","oldBase64":"IGNvbnN0IGRldmljZT1hd2FpdCBwZW5kaW5nKGFkYXB0ZXIucmVxdWVzdERldmljZSgpLG9wdC5zaWduYWwsZGVhZGxpbmUsZD0+ZC5kZXN0cm95KCkpLG93bmVyPWdlbmVyYXRlVXVpZCgpO2xldCB0b2tlbjpzdHJpbmd8dW5kZWZpbmVkLHBhaXI6VHJhaW5lclBhaXJ8dW5kZWZpbmVkLHN1Y2Nlc3M9ZmFsc2U7Cg=="},{"start":24617,"newLength":367,"newSHA":"c0872b7ef2a7ca7cd1f1ce6ec0376105f4a5a3c018808ec4d169e3da93b22489","oldBase64":"ICBjb25zdCByZXN1bHQ9c3luYyhweSxyZWdpc3RyeSwoZ2V0LGNvbnZlcnQsY29weSk9Pntjb25zdCBmbj1nZXQoImJlZ2luX3J2dF9zZXNzaW9uIik7ZW5zdXJlKGZuLmNhbGxLd2FyZ3MpO2NvbnN0IHZhbHVlPWZuLmNhbGxLd2FyZ3MhKG93bmVyLGNvbnZlcnQocmF3KSx7bW9kZToibWFza19vbmx5IixjYXBhY2l0eTpDQVBBQ0lUWSxtYXhfYnl0ZXM6b3B0Lm1heEJ5dGVzLC4uLmxpbWl0cyhkZXZpY2UubGltaXRzKX0pO2NvbnN0IHQ9dHlwZW9mIHZhbHVlPT09InN0cmluZyI/dmFsdWU6Y29weSh2YWx1ZSk7aWYodHlwZW9mIHQ9PT0ic3RyaW5nIiYmZGlnZXN0KHQpKXRva2VuPXQ7cmV0dXJuIHQ7fSk7Cg=="},{"start":25052,"newLength":396,"newSHA":"b9efce1fac47c49654e909903fb004de32f135d3fd966e0e198ef37012f9258f","oldBase64":"ICBjb25zdCBkPXN5bmMocHkscmVnaXN0cnksKGdldCxfY29udmVydCxjb3B5KT0+Y29weShnZXQoInJ2dF9kZXNjcmlwdG9yIikob3duZXIsdG9rZW4pKSkgYXMgRGVzYztjb25zdCB1cGRhdGVzPXZhbGlkYXRlKGQscmF3LG93bmVyLHRva2VuISxvcHQsZGV2aWNlLmxpbWl0cyksaz1kLm1vZGVsLmlyLm5vZGVzLmxlbmd0aDsKICBjb25zdCByYXdCeXRlcz0obmFtZTpzdHJpbmcsbjpudW1iZXIpPT5zeW5jKHB5LHJlZ2lzdHJ5LChnZXQsX2NvbnZlcnQsY29weSk9PmJ5dGVBcnJheShjb3B5KGdldChuYW1lKShvd25lcix0b2tlbikpLG4pKTsK"},{"start":25789,"newLength":713,"newSHA":"1ba5c7ff83a2c3191ca3f089e97f9a7cde1b7c3fbb8ce0ed9cf26dbca9a1e816","oldBase64":"ICBwYWlyPWNyZWF0ZVNlbGVjdGl2ZVRyYWluZXIoe2RldmljZSxwcmVwYXJlZDpwcmVwYXJlU2VsZWN0aXZlKGQubW9kZWwsZC5ub21pbmFsLHBoeXNpY3MpLHBsYW46ZC5yZXNlcnZhdGlvbixzcGxpdHMsaW5pdGlhbCx1cGRhdGVzLHNpZ25hbDpvcHQuc2lnbmFsLHJ1blRpbWVvdXRNczpydW59KTsKICBlbnN1cmUocmVnaXN0cnkuYWN0aXZlUHJveGllcz09PTApO2F3YWl0IHBhaXIua2VybmVsLmluaXQob3B0LnNpZ25hbCxkZWFkbGluZS1wZXJmb3JtYW5jZS5ub3coKSk7Y2hlY2sob3B0LnNpZ25hbCk7CiAgZW5zdXJlKHJlZ2lzdHJ5LmFjdGl2ZVByb3hpZXM9PT0wKTthd2FpdCBwYWlyLnRyYWluZXIuaW5pdChkZWFkbGluZS1wZXJmb3JtYW5jZS5ub3coKSk7Y2hlY2sob3B0LnNpZ25hbCk7ZW5zdXJlKHJlZ2lzdHJ5LmFjdGl2ZVByb3hpZXM9PT0wKTsKICBzdWNjZXNzPXRydWU7cmV0dXJuIG5ldyBQcml2YXRlUlZUU2Vzc2lvbihweSxyZWdpc3RyeSxkZXZpY2UscGFpcixkLG93bmVyLHRva2VuISxvcHQsc29mdHdhcmUsdXBkYXRlcyk7Cg=="}]},{"path":"web/worker/optimal_webgpu_rvi_physical_session.ts","oldSHA":"cad8a3e754f0e664a71416b729784d47fa37eac94540541c463a258c249c1108","revisedSHA":"8e83c7443f29d16c8e771b3c23de8579ef765fe3513b36b6a00a5d3b5dc5a2ee","edits":[{"start":0,"newLength":68,"newSHA":"5fb4e6ca9f91fdf2a9da40dd9d1e23e8a7bdfc33171e9d91b9f6943ddef20221","oldBase64":""},{"start":12031,"newLength":357,"newSHA":"ab31278d397f88a9983ba1ffb17edfea3dde26a43367dad4d063e099a76a0ae8","oldBase64":""},{"start":13046,"newLength":203,"newSHA":"d1f096519f35ef1c7f9588d68a612a5416bc9a0ba933670c471c39ef82794816","oldBase64":"IGNvbnN0IGRlYWRsaW5lPXBlcmZvcm1hbmNlLm5vdygpK3RpbWVvdXQsYWRhcHRlcj1hd2FpdCBwZW5kaW5nKGdwdS5yZXF1ZXN0QWRhcHRlcigpLG9wdC5zaWduYWwsZGVhZGxpbmUpO2lmKCFhZGFwdGVyKXRocm93IG5ldyBSVklFcnJvcigiYWRhcHRlcl91bmF2YWlsYWJsZSIpOwo="},{"start":13309,"newLength":218,"newSHA":"91a6611608f0081adf95ade3db5ca31150680193c75925c2933661a1a5576053","oldBase64":"IGNvbnN0IGRldmljZT1hd2FpdCBwZW5kaW5nKGFkYXB0ZXIucmVxdWVzdERldmljZSgpLG9wdC5zaWduYWwsZGVhZGxpbmUsZD0+ZC5kZXN0cm95KCkpLG93bmVyPWdlbmVyYXRlVXVpZCgpO2xldCB0b2tlbjpzdHJpbmd8dW5kZWZpbmVkLHBhaXI6VHJhaW5lclBhaXJ8dW5kZWZpbmVkLHN1Y2Nlc3M9ZmFsc2U7Cg=="},{"start":13554,"newLength":367,"newSHA":"c0872b7ef2a7ca7cd1f1ce6ec0376105f4a5a3c018808ec4d169e3da93b22489","oldBase64":"ICBjb25zdCByZXN1bHQ9c3luYyhweSxyZWdpc3RyeSwoZ2V0LGNvbnZlcnQsY29weSk9Pntjb25zdCBmbj1nZXQoImJlZ2luX3J2dF9zZXNzaW9uIik7ZW5zdXJlKGZuLmNhbGxLd2FyZ3MpO2NvbnN0IHZhbHVlPWZuLmNhbGxLd2FyZ3MhKG93bmVyLGNvbnZlcnQocmF3KSx7bW9kZToibWFza19vbmx5IixjYXBhY2l0eTpDQVBBQ0lUWSxtYXhfYnl0ZXM6b3B0Lm1heEJ5dGVzLC4uLmxpbWl0cyhkZXZpY2UubGltaXRzKX0pO2NvbnN0IHQ9dHlwZW9mIHZhbHVlPT09InN0cmluZyI/dmFsdWU6Y29weSh2YWx1ZSk7aWYodHlwZW9mIHQ9PT0ic3RyaW5nIiYmZGlnZXN0KHQpKXRva2VuPXQ7cmV0dXJuIHQ7fSk7Cg=="},{"start":13989,"newLength":396,"newSHA":"b9efce1fac47c49654e909903fb004de32f135d3fd966e0e198ef37012f9258f","oldBase64":"ICBjb25zdCBkPXN5bmMocHkscmVnaXN0cnksKGdldCxfY29udmVydCxjb3B5KT0+Y29weShnZXQoInJ2dF9kZXNjcmlwdG9yIikob3duZXIsdG9rZW4pKSkgYXMgRGVzYztjb25zdCB1cGRhdGVzPXZhbGlkYXRlKGQscmF3LG93bmVyLHRva2VuISxvcHQsZGV2aWNlLmxpbWl0cyksaz1kLm1vZGVsLmlyLm5vZGVzLmxlbmd0aDsKICBjb25zdCByYXdCeXRlcz0obmFtZTpzdHJpbmcsbjpudW1iZXIpPT5zeW5jKHB5LHJlZ2lzdHJ5LChnZXQsX2NvbnZlcnQsY29weSk9PmJ5dGVBcnJheShjb3B5KGdldChuYW1lKShvd25lcix0b2tlbikpLG4pKTsK"},{"start":14726,"newLength":736,"newSHA":"38c871fb5cda17c6d12d4e4e39ae0e2eb1ef1100f22adf45b3ace01bd2304ffb","oldBase64":"ICBwYWlyPWNyZWF0ZVNlbGVjdGl2ZVRyYWluZXIoe2RldmljZSxwcmVwYXJlZDpwcmVwYXJlU2VsZWN0aXZlKGQubW9kZWwsZC5ub21pbmFsLHBoeXNpY3MpLHBsYW46ZC5yZXNlcnZhdGlvbixzcGxpdHMsaW5pdGlhbCx1cGRhdGVzLHNpZ25hbDpvcHQuc2lnbmFsLHJ1blRpbWVvdXRNczpydW59KTsKICBlbnN1cmUocmVnaXN0cnkuYWN0aXZlUHJveGllcz09PTApO2F3YWl0IHBhaXIua2VybmVsLmluaXQob3B0LnNpZ25hbCxkZWFkbGluZS1wZXJmb3JtYW5jZS5ub3coKSk7Y2hlY2sob3B0LnNpZ25hbCk7CiAgZW5zdXJlKHJlZ2lzdHJ5LmFjdGl2ZVByb3hpZXM9PT0wKTthd2FpdCBwYWlyLnRyYWluZXIuaW5pdChkZWFkbGluZS1wZXJmb3JtYW5jZS5ub3coKSk7Y2hlY2sob3B0LnNpZ25hbCk7ZW5zdXJlKHJlZ2lzdHJ5LmFjdGl2ZVByb3hpZXM9PT0wKTsKICBzdWNjZXNzPXRydWU7cmV0dXJuIHtzZXNzaW9uOm5ldyBQcml2YXRlUlZUU2Vzc2lvbihweSxyZWdpc3RyeSxkZXZpY2UscGFpcixkLG93bmVyLHRva2VuISxvcHQsZmFsc2UsdXBkYXRlcyksYWRhcHRlckV2aWRlbmNlfTsK"}]},{"path":"tests/unit/f7/webgpu_rvi_physical_session.test.ts","oldSHA":"306ca8fac7687f3027e9ecaf129c11f95d25463e9c22b18b42dd415d30ad4791","revisedSHA":"798b675ec11bfb3910da3a06ca94ea58e1e0058468cf8f09edc5f932898a7cae","edits":[{"start":1084,"newLength":207,"newSHA":"ee0bc335059182351f66446dadf791eaa1d8cbd43c2bd8ba49600555acf6423b","oldBase64":"Y29uc3QgcmVhZD0oZmlsZW5hbWU6c3RyaW5nKT0+cmVhZEZpbGVTeW5jKG5ldyBVUkwoIi4uLy4uLy4uL3dlYi93b3JrZXIvIitmaWxlbmFtZSxpbXBvcnQubWV0YS51cmwpLnBhdGhuYW1lLCJ1dGY4Iik7Cg=="},{"start":23721,"newLength":8384,"newSHA":"11c42dfe079b20d26a38b840cd2cd8951488328c83ed351fc1a7f58a2462c09d","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r_session.test.ts","oldSHA":"5ec9d2a4dfe84725ad0f0d64f7266e74a9518e490320d6ac29a53369a06a552c","revisedSHA":"3bc5ea04eb7cd0d33353d9110e29abb882ed7321857d2779824153e49e70b935","edits":[{"start":20610,"newLength":40,"newSHA":"b71494a1adfea85690aace9f5004e7debaa5b62464b82ce492dd54b24a966bab","oldBase64":""},{"start":33626,"newLength":8078,"newSHA":"2ea29e7a4d029719a969e2042ef1e0b6b6173d4b2abe399bce60a2a133c212b4","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r80_session.test.ts","oldSHA":"9bfa8684c526c9dfbd37dad0aed1dd24f77d4852c0a56c3d89dfc2434dbf6988","revisedSHA":"13c2c4a546001ad56a247efe4f9eb7d7de699e7ebd860124de59522de696fd0e","edits":[{"start":22951,"newLength":279,"newSHA":"ee1bbf930f444c4e3b3b9c18eade9561a613f56f278265571a77553985dc16f0","oldBase64":"dGVzdCgiUjgwIHNjb3BlZCBlZGl0cyByZXZlcnNlIGV4YWN0bHkgdG8gYWxsIHNpeCBwcmlvciBmdWxsIFNIQSBwaW5zIiwoKT0+e2Zvcihjb25zdCBwIG9mIFI4MFBpbnMpe2NvbnN0IHJhdz1uZXcgVGV4dEVuY29kZXIoKS5lbmNvZGUocmVhZEZpbGVTeW5jKG5ldyBVUkwoIi4uLy4uLy4uLyIrcC5wYXRoLGltcG9ydC5tZXRhLnVybCkucGF0aG5hbWUsInV0ZjgiKSk7cmVzdG9yZVIyKHJlc3RvcmVGdXNlZChyYXcscC5wYXRoKSxwLnBhdGgpO319KTsK"},{"start":26505,"newLength":8546,"newSHA":"177d22a00528633f23e436c6f3c7c01f253882fdf3b4df0e19bcfd8ba699f696","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r_fused.test.ts","oldSHA":"a8fdbf2f3e3170943fe908412c78200b81739b11b4611e1a2a5abbd4326c7b1c","revisedSHA":"e9acb2f7e7419f6d4fd59d52638aea9e9a32ac4809d9f9edef4ff8b93852f2e0","edits":[{"start":18954,"newLength":185,"newSHA":"3a554a57e9b0c155aeb109af5fb65561f8cc257f462a34cee8a96698bd0f1281","oldBase64":"IGZvcihjb25zdCBwIG9mIEZ1c2VkUGlucyl7Y29uc3QgcmF3PW5ldyBUZXh0RW5jb2RlcigpLmVuY29kZShyZWFkRmlsZVN5bmMobmV3IFVSTCgiLi4vLi4vLi4vIitwLnBhdGgsaW1wb3J0Lm1ldGEudXJsKS5wYXRobmFtZSwidXRmOCIpKTtyZXN0b3JlRnVzZWQocmF3LHAucGF0aCk7fQo="},{"start":19143,"newLength":2166,"newSHA":"9fc5ce05bb6bb57eee81f8ad64ffbc05a717aee203a69fc79bdaaa9bf2978087","oldBase64":""}]}] as const;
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
test("setup candidate exact reverse preserves all seven accepted source/test SHA pins",()=>{
 for(const p of SetupPins){const raw=new TextEncoder().encode(readFileSync(new URL("../../../"+p.path,import.meta.url).pathname,"utf8"));restoreSetup(raw,p.path);}
});

// RVB03: exact byte-level reversal before historical setup/fused/R80 pins.
const RBScorePins=[{"path":"web/worker/optimal_webgpu_rvi_selective_train.ts","oldSHA":"a5a340d53b13af38b8d8cebc9faead2df10083aec0f2c05d51cdd51712f192e0","revisedSHA":"fed4d1782ef8257d4a6a9beacb2636fa46b01909e2c16fa99e399656b77ca5a4","edits":[{"start":11554,"newLength":60,"newSHA":"7dda7df2de8b005494418f8bca64606d070f26585e3659807ea5d584d3ac9ef7","oldBase64":""},{"start":18576,"newLength":340,"newSHA":"63b54ec24b4eb16666466dbaff8a78fba1d3891b64c113419205f708bed841d2","oldBase64":""},{"start":22023,"newLength":206,"newSHA":"088e0315273246c8b996249a1bb7d60972149aaf0fbcc871b06b55a178ed29cf","oldBase64":""},{"start":39821,"newLength":718,"newSHA":"77f954a18575c64190c52f88dd48bd7da37c780e01e40679b88eaff8cf043c69","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"dd8a8c4f56186c8a0e3546fe96abfc2cbe789d29b59a589559ee31deba26ba46","revisedSHA":"8cdd42d9b8756733d220ba56dd5b5382eff426a13998c41748adc0d7eec248d8","edits":[{"start":21573,"newLength":1064,"newSHA":"85d7bb84e1e2c69001a172925cc62ad37fda9ec3842987ed27825d90c155d95f","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_rvi_physical_session.test.ts","oldSHA":"798b675ec11bfb3910da3a06ca94ea58e1e0058468cf8f09edc5f932898a7cae","revisedSHA":"4f4a489cf1e2cc713d82af811bf0c396a8454933e707d005b01fc6c7fb88cb7e","edits":[{"start":31385,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":32142,"newLength":1963,"newSHA":"526b31827c4f5f4ae2c37f273f1248705f955ecd46361788639d555c1b9e6a09","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r_session.test.ts","oldSHA":"3bc5ea04eb7cd0d33353d9110e29abb882ed7321857d2779824153e49e70b935","revisedSHA":"4e01babfa4264110ca3e07e7fb4c2236a2104162f591b60fdd919ec966900d53","edits":[{"start":40984,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":41741,"newLength":2436,"newSHA":"3ae7364a158a5890cacee7c2f3d94e340da7e551f0500ae18164eb2bc8b3c73d","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r80_session.test.ts","oldSHA":"13c2c4a546001ad56a247efe4f9eb7d7de699e7ebd860124de59522de696fd0e","revisedSHA":"5f0caa0cd06f45a49ada9e32fbec7d8484d7b75f1be4054c5280144a8c007e37","edits":[{"start":34331,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":35088,"newLength":2904,"newSHA":"4777fe9222b78be0f3fb3979b96e085cbe00e12cd90be8f5f04e2c678b8805e3","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r_fused.test.ts","oldSHA":"e9acb2f7e7419f6d4fd59d52638aea9e9a32ac4809d9f9edef4ff8b93852f2e0","revisedSHA":"27889adf7aab5c7cc5626d976415588459e5c42622521f9eb75fa9bdf0a20d15","edits":[{"start":20589,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":21346,"newLength":3374,"newSHA":"7e4773d1b78051563dbdff4bfadd8f2c6c979f28d993db527a63dc68419603d0","oldBase64":""}]}] as const;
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
