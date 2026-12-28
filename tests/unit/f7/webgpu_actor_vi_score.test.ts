import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {prepareSelective,RVSPUncertain} from "../../../web/worker/optimal_webgpu_rvi_selective.ts";
import {RVIError,type Device,type Model,type Encoder} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {actorVIScoreReservation,prepareActorVIScoreShader,createActorVIScore,validateActorVIScoreReadback,type ActorVIScoreResources} from "../../../web/worker/optimal_webgpu_actor_vi_score.ts";
import {SelectiveTrainingResident,type FinalTeacherRBLease,type FinalTeacherLease,type Progress} from "../../../web/worker/optimal_webgpu_rvi_selective_train.ts";
import {PrivateRVTSession} from "../../../web/worker/optimal_webgpu_rvi_selective_train_session.ts";
import {PyProxyRegistry} from "../../../web/worker/pyproxy_guard.ts";
import type {PyodideInterfaceLike} from "../../../web/worker/pyodide_worker.ts";

const reason=(value:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===value;
const zeros=(n:number)=>Array(n).fill(0) as number[];
function fixture(){
 const model:Model={ir:{nodes:[{opcode:0,a:-1,b:-1,c:0}],outputs:zeros(6),symbols:Array.from({length:8},(_,i)=>"s"+i)},dt:.18,substeps:1,
 params:[Array.from({length:6},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(1)),zeros(1)],
 state_lower:Array(6).fill(-1),state_upper:Array(6).fill(1),target_lower:Array(6).fill(-.2),target_upper:Array(6).fill(.2),center:zeros(6),scale:Array(6).fill(1),action_lower:[-1,-.4],action_upper:[.6,1]};
 const raw=[0,...model.state_lower as number[],...model.state_upper as number[],...model.target_lower as number[],...model.target_upper as number[],...model.center as number[],...model.scale as number[],...model.action_lower as number[],...model.action_upper as number[],0,0,.18,.5,1/3,1/6];
 const hi=raw.map(Math.fround),lo=raw.map((v,i)=>Math.fround(v-hi[i]));
 return prepareSelective(model,[0,0],Float32Array.from([...hi,...lo]));
}
function memory(size:number,usage=128){
 return {size,usage,destroyCount:0,destroy(){this.destroyCount++;},mapAsync:async()=>{throw Error("unexpected map");},getMappedRange:()=>{throw Error("unexpected mapped range");},unmap(){throw Error("unexpected unmap");}};
}
function double(mode:"ok"|"compile_error"|"hang"="ok"){
 const plan=actorVIScoreReservation(1),resources=Object.fromEntries(plan.resources.map(r=>[r.name,memory(r.size)])) as Record<string,ReturnType<typeof memory>>;
 const prepared=fixture(),input={...resources,graphNodes:1,vjp:prepared.modules.vjp} as unknown as ActorVIScoreResources;
 const events:string[]=[],layouts:unknown[]=[],groups:unknown[]=[],dispatches:number[][]=[];
 let resolveLoss!:()=>void;const lost=new Promise<void>(r=>{resolveLoss=r;});
 const device={
  limits:{maxBufferSize:96*1024**2,maxStorageBufferBindingSize:96*1024**2,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},lost,
  queue:{writeBuffer(){throw Error("unexpected upload");},submit(){throw Error("unexpected submit");}},
  createBuffer(){throw Error("unexpected allocation");},
  createShaderModule({code}:{code:string}){assert.equal(code,prepareActorVIScoreShader(prepared.modules.vjp,1));events.push("module");return {getCompilationInfo:()=>mode==="hang"?new Promise(()=>{}):Promise.resolve({messages:mode==="compile_error"?[{type:"error"}]:[]})};},
  createBindGroupLayout(d:unknown){layouts.push(d);return d;},createPipelineLayout:()=>({}),
  createBindGroup(d:unknown){groups.push(d);return d;},
  createComputePipelineAsync:async(d:{compute:{entryPoint:string}})=>{events.push(d.compute.entryPoint);return d;},
  destroy(){throw Error("unexpected device destroy");}
 };
 const encoder={beginComputePass:()=>({setPipeline(){},setBindGroup(){},dispatchWorkgroups(x:number,y:number){dispatches.push([x,y]);},end(){events.push("end");}}),copyBufferToBuffer(){throw Error("unexpected copy");},finish(){throw Error("unexpected submit");}} as Encoder;
 return {plan,input,resources,device,typed:device as unknown as Device,events,layouts,groups,dispatches,encoder,resolveLoss};
}
test("RVB03 exact stock and selective evaluator retained; one arbitrary-action entry only",()=>{
 const source=fixture().modules.vjp,shader=prepareActorVIScoreShader(source,1),prefix=source.slice(0,source.indexOf("fn origin_x(row:u32)->State{")).replace("@group(0) @binding(3) var<storage,read_write> scratch:array<f32>;","");
 assert.ok(shader.startsWith(prefix));assert.equal((shader.match(/@compute/g)??[]).length,1);
 assert.ok(shader.includes("fn actor_vi_score(")&&shader.includes("eval_candidate(x,u,true,true,row)")&&shader.includes("guard_meta[o]=5.")&&shader.includes("store(row,r,u,uncertain)"));
 assert.ok(!shader.includes("selected_vjp(")&&!shader.includes("all_vjp(")&&!shader.includes("lane_action(")&&!shader.includes("scratch["));
 assert.throws(()=>prepareActorVIScoreShader(source,2),reason("unsupported_profile"));
 assert.throws(()=>prepareActorVIScoreShader(source.replace("fn origin_x","fn altered"),1),reason("unsupported_profile"));
 const reserved=new Set("active abstract alignas as asm async attribute auto await cast class const_cast constexpr crate explicit export extends filter final finally from get implicit import inline interface layout match meta module namespace new null of operator package pass private public readonly resource return_type self shared static target template this throw trait try type typedef typeof union use using varying virtual volatile wgsl where with writeonly yield".split(" "));
 const tokens=shader.replace(/\/\/[^\n]*/g,"").match(/\b[A-Za-z_][A-Za-z_0-9]*\b/g)??[];assert.deepEqual(tokens.filter(id=>reserved.has(id)),[]);
});
test("RVB03 exact borrowed sizes, sparse ABI, one pass and no device allocation/upload/readback",async()=>{
 const g=double(),c=await createActorVIScore(g.typed,g.input,{maxBytes:g.plan.totalBytes});
 assert.deepEqual(actorVIScoreReservation(90).resources.map(r=>[r.name,r.size,r.binding]),[["input",2052,0],["model",1824,1],["output",6144,2],["physics",1088,4],["guard",25600,5]]);
 assert.deepEqual(g.layouts,[{entries:g.plan.resources.map(r=>({binding:r.binding,visibility:4,buffer:{type:r.access}}))}]);
 assert.deepEqual((g.groups[0] as {entries:unknown[]}).entries,g.plan.resources.map(r=>({binding:r.binding,resource:{buffer:g.resources[r.name]}})));
 for(const count of [1,62,63,64])c.encode(g.encoder,count);
 assert.deepEqual(g.dispatches,Array(4).fill([1,1]));assert.deepEqual(c.counters,{pipelineCreates:1,dispatches:4,allocatedBytes:0,uploads:0,submits:0,maps:0,copies:0});c.close();c.close();
 assert.throws(()=>c.encode(g.encoder,1),reason("closed"));
 assert.ok(Object.values(g.resources).every(b=>b.destroyCount===0));
});
test("RVB03 rejects cap, malformed or aliased resources, limits and invalid row counts",async()=>{
 const g=double();
 await assert.rejects(createActorVIScore(g.typed,g.input,{maxBytes:g.plan.totalBytes-1}),reason("resource_limit"));
 await assert.rejects(createActorVIScore(g.typed,{...g.input,input:g.input.output}),reason("resource_limit"));
 await assert.rejects(createActorVIScore(g.typed,{...g.input,input:memory(2052,4)}),reason("resource_limit"));
 g.device.limits.maxStorageBuffersPerShaderStage=4;
 await assert.rejects(createActorVIScore(g.typed,g.input),reason("resource_limit"));g.device.limits.maxStorageBuffersPerShaderStage=8;
 g.device.limits.maxStorageBufferBindingSize=25599;
 await assert.rejects(createActorVIScore(g.typed,g.input),reason("resource_limit"));g.device.limits.maxStorageBufferBindingSize=96*1024**2;
 assert.deepEqual(g.events,[]);
 const c=await createActorVIScore(g.typed,g.input);
 for(const n of [0,65,-1,1.5,NaN])assert.throws(()=>c.encode(g.encoder,n),reason("unsupported_profile"));
 c.close();assert.deepEqual(g.dispatches,[]);
});
test("RVB03 bounded compilation and lease/cancel/device-loss lifecycle do not destroy borrowed resources",async()=>{
 const g=double("compile_error");await assert.rejects(createActorVIScore(g.typed,g.input),reason("compute_failed"));
 const h=double("hang");await assert.rejects(createActorVIScore(h.typed,h.input,{timeoutMs:5}),reason("timeout"));
 const a=double("hang"),sig=new AbortController(),opening=createActorVIScore(a.typed,a.input,{signal:sig.signal});sig.abort();
 await assert.rejects(opening,reason("cancelled"));
 const l=double("hang"),p=createActorVIScore(l.typed,l.input);l.resolveLoss();await assert.rejects(p,reason("device_lost"));
 const d=double(),s=new AbortController(),c=await createActorVIScore(d.typed,d.input,{signal:s.signal});s.abort();assert.throws(()=>c.encode(d.encoder,1),reason("cancelled"));c.close();
 let alive=true;const z=double(),sc=await createActorVIScore(z.typed,z.input,{check(){if(!alive)throw new RVIError("closed");}});alive=false;assert.throws(()=>sc.encode(z.encoder,1),reason("closed"));sc.close();
 assert.ok([g,h,a,l,d,z].every(x=>Object.values(x.resources).every(b=>b.destroyCount===0)));
});
// Structural readback fixtures only: deliberately not an expected GPU result.
function row(status:number){
 const x=[.4,.4,.4,.4,.4,.4],u=[-.25,.5],input=Float32Array.of(1,...x,...u),out=new Float32Array(24),guard=new Float32Array(100);
 out.set(x,4);out.set(u,21);out[3]=1;out[18]=.1;out[19]=.1;guard[0]=status;
 if(status===0){out[0]=1;return {input,out,guard};}
 if(status===4){out[0]=1;out[23]=1;return {input,out,guard};}
 out[1]=1;out[2]=Number(status===1||status===5);out[0]=status===5?0:.5;
 if(status===5)return {input,out,guard};
 const m=status===2?.25:0;
 guard[1]=out[20]=m;guard[2]=out[0];guard.set(u,3);guard.subarray(13,41).fill(m);
 guard[9]=guard[10]=guard[11]=guard[12]=m>0?16383:0;
 if(status===2||status===3){out.set([.1,-.2],16);guard.set(out.subarray(16,18),5);guard.set(out.subarray(16,18),7);}
 return {input,out,guard};
}
test("RVB03 structural readback keeps all valid/invalid/terminal/guard branches distinct and refuses uncertainty",()=>{
 for(const st of [0,1,2,3,5]){const a=row(st),c=validateActorVIScoreReadback(a.input,a.out,a.guard);assert.equal(c.valid,Number(st!==0));assert.equal(c.invalid,Number(st===0));assert.equal(c.terminalOrigin,Number(st===5));assert.equal(c.terminalEndpoint,Number(st===1));assert.equal(c.unguarded,Number(st===2));assert.equal(c.resolved,Number(st===3));}
 const a=row(4);assert.throws(()=>validateActorVIScoreReadback(a.input,a.out,a.guard),(e:unknown)=>e instanceof RVSPUncertain);
 for(const alter of [(a:ReturnType<typeof row>)=>{a.out[23]=1;},(a:ReturnType<typeof row>)=>{a.guard[99]=1;},(a:ReturnType<typeof row>)=>{a.out[16]=NaN;},(a:ReturnType<typeof row>)=>{a.guard[0]=7;},(a:ReturnType<typeof row>)=>{a.out[21]=.3;},(a:ReturnType<typeof row>)=>{a.guard[7]=.3;}]){const a=row(2);alter(a);assert.throws(()=>validateActorVIScoreReadback(a.input,a.out,a.guard),reason("invalid_readback"));}
 const b=row(5);b.guard[1]=1;assert.throws(()=>validateActorVIScoreReadback(b.input,b.out,b.guard),reason("invalid_readback"));
 const c=row(0);c.out[16]=1;assert.throws(()=>validateActorVIScoreReadback(c.input,c.out,c.guard),reason("invalid_readback"));
 assert.throws(()=>validateActorVIScoreReadback(null as never,new Float32Array(24),new Float32Array(100)),reason("invalid_readback"));
});
test("RVB03 RB lease delegates exactly one locked final lifetime, adds borrowed resources, excludes old R80 capability",async()=>{
 const g=double(),progress={processed:1536,active:1534,updates:40,clock:960} as Progress;let busy=false,used=false;
 const base={device:g.typed,split:g.input.input,current:g.input.output,active:g.input.guard,network:g.input.model,model:g.input.model,metadata:g.input.guard,
  progress,check(){if(!busy)throw new RVIError("closed");},wait:<T>(p:Promise<T>)=>p,r80Seed:0} as FinalTeacherLease;
 const fake={kernel:{actorScoreResources(key:symbol){assert.equal(typeof key,"symbol");assert.ok(busy);return Object.freeze({physics:g.input.physics,vjp:g.input.vjp});}},
  async withFinalTeacherR80(p:Progress,seed:number,cb:(l:FinalTeacherLease)=>Promise<void>){assert.equal(p,progress);assert.ok([0,9].includes(seed));if(used)throw new RVIError("unsupported_profile");used=true;busy=true;try{await cb(base);}finally{busy=false;}}};
 const borrow=(seed:number,cb:(lease:FinalTeacherRBLease)=>Promise<void>)=>SelectiveTrainingResident.prototype.withFinalTeacherRB.call(fake as never,progress,seed,cb);
 for(const seed of [7,17,23,41,1])await assert.rejects(borrow(seed,async()=>{throw Error("unexpected");}),reason("unsupported_profile"));
 assert.equal(used,false);let captured:FinalTeacherRBLease|undefined;
 await borrow(0,async l=>{captured=l;assert.ok(busy&&Object.isFrozen(l));assert.ok(!("r80Seed" in l));assert.equal(l.rbSeed,0);assert.equal(l.graphNodes,90);assert.equal(l.model,base.model);assert.equal(l.physics,g.input.physics);assert.equal(l.vjp,g.input.vjp);l.check();});
 assert.throws(()=>captured!.check(),reason("closed"));await assert.rejects(borrow(0,async()=>{}),reason("unsupported_profile"));
});
test("RVB03 source session RB refuses incomplete, wrong seed and duplicate one-shot capability",async()=>{
 const g=double(),registry=new PyProxyRegistry(),owner="owner",token="a".repeat(64),identity={owner,token,profile:"q01",seed:9};
 const py={pyimport:()=>({rvt_close:()=>undefined}),toPy:(x:unknown)=>x} as unknown as PyodideInterfaceLike;
 const progress={processed:1536,active:1535,clock:960,updates:40} as Progress;
 const lease=Object.freeze({device:g.typed,rbSeed:9,physics:g.input.physics,vjp:g.input.vjp}) as FinalTeacherRBLease;
 const pair={kernel:{counters:{},close(){}},trainer:{counters:{},close(){},withFinalTeacherRB:async(p:Progress,seed:number,cb:(v:FinalTeacherRBLease)=>Promise<void>)=>{assert.deepEqual(p,progress);assert.equal(seed,9);await cb(lease);}}};
 const session=new PrivateRVTSession(py,registry,g.typed,pair as never,{identity,reservation:{},admission:{},checkpoint:{identity,update:0,clock:0,digest:"0".repeat(64)}} as never,owner,token,{capacity:256,maxBytes:96*1024**2},true,40);
 await assert.rejects(session.consumeFinalTeacherRB(9,async()=>{}),reason("unsupported_profile"));
 Object.assign(session,{done:true,generation:40,finalProgress:{...progress},checkpoint:{identity,update:40,clock:960,digest:"f".repeat(64)}});
 await assert.rejects(session.consumeFinalTeacherRB(0,async()=>{}),reason("unsupported_profile"));
 await session.consumeFinalTeacherRB(9,async(l,ctx)=>{assert.equal(l,lease);assert.equal(ctx.owner,owner);assert.equal(ctx.sourceToken,token);await assert.rejects(session.consumeFinalTeacherRB(9,async()=>{}),reason("unsupported_profile"));});
 await assert.rejects(session.consumeFinalTeacherRB(9,async()=>{}),reason("unsupported_profile"));session.close();assert.equal(registry.activeProxies,0);
});

// RVB03: exact byte-level reversal before historical setup/fused/R80 pins.
const RBScorePins=[{"path":"web/worker/optimal_webgpu_rvi_selective_train.ts","oldSHA":"a5a340d53b13af38b8d8cebc9faead2df10083aec0f2c05d51cdd51712f192e0","revisedSHA":"fed4d1782ef8257d4a6a9beacb2636fa46b01909e2c16fa99e399656b77ca5a4","edits":[{"start":11554,"newLength":60,"newSHA":"7dda7df2de8b005494418f8bca64606d070f26585e3659807ea5d584d3ac9ef7","oldBase64":""},{"start":18576,"newLength":340,"newSHA":"63b54ec24b4eb16666466dbaff8a78fba1d3891b64c113419205f708bed841d2","oldBase64":""},{"start":22023,"newLength":206,"newSHA":"088e0315273246c8b996249a1bb7d60972149aaf0fbcc871b06b55a178ed29cf","oldBase64":""},{"start":39821,"newLength":718,"newSHA":"77f954a18575c64190c52f88dd48bd7da37c780e01e40679b88eaff8cf043c69","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"dd8a8c4f56186c8a0e3546fe96abfc2cbe789d29b59a589559ee31deba26ba46","revisedSHA":"8cdd42d9b8756733d220ba56dd5b5382eff426a13998c41748adc0d7eec248d8","edits":[{"start":21573,"newLength":1064,"newSHA":"85d7bb84e1e2c69001a172925cc62ad37fda9ec3842987ed27825d90c155d95f","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_rvi_physical_session.test.ts","oldSHA":"798b675ec11bfb3910da3a06ca94ea58e1e0058468cf8f09edc5f932898a7cae","revisedSHA":"4f4a489cf1e2cc713d82af811bf0c396a8454933e707d005b01fc6c7fb88cb7e","edits":[{"start":31385,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":32142,"newLength":1963,"newSHA":"526b31827c4f5f4ae2c37f273f1248705f955ecd46361788639d555c1b9e6a09","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r_session.test.ts","oldSHA":"3bc5ea04eb7cd0d33353d9110e29abb882ed7321857d2779824153e49e70b935","revisedSHA":"4e01babfa4264110ca3e07e7fb4c2236a2104162f591b60fdd919ec966900d53","edits":[{"start":40984,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":41741,"newLength":2436,"newSHA":"3ae7364a158a5890cacee7c2f3d94e340da7e551f0500ae18164eb2bc8b3c73d","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r80_session.test.ts","oldSHA":"13c2c4a546001ad56a247efe4f9eb7d7de699e7ebd860124de59522de696fd0e","revisedSHA":"5f0caa0cd06f45a49ada9e32fbec7d8484d7b75f1be4054c5280144a8c007e37","edits":[{"start":34331,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":35088,"newLength":2904,"newSHA":"4777fe9222b78be0f3fb3979b96e085cbe00e12cd90be8f5f04e2c678b8805e3","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r_fused.test.ts","oldSHA":"e9acb2f7e7419f6d4fd59d52638aea9e9a32ac4809d9f9edef4ff8b93852f2e0","revisedSHA":"27889adf7aab5c7cc5626d976415588459e5c42622521f9eb75fa9bdf0a20d15","edits":[{"start":20589,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":21346,"newLength":3374,"newSHA":"7e4773d1b78051563dbdff4bfadd8f2c6c979f28d993db527a63dc68419603d0","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_rvi_setup_wave.test.ts","oldSHA":"de76cc9eb405414c4898d06c913a4a74b5c89045a93fc9987478b572bde85208","revisedSHA":"242fb67cf3f6c8f6ddc50e6c614d772ffec1dbed070b99aef94207c872a4ccbf","edits":[{"start":27035,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":28053,"newLength":3840,"newSHA":"13376d9b0a0590bab920af45166852cbbf7930ced86f7f2fbdcc06396a884f20","oldBase64":""}]}] as const;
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
test("RVB03 all seven amended source/test files reverse exactly to the accepted byte pins",()=>{
 for(const p of RBScorePins){
  const raw=new TextEncoder().encode(readFileSync(new URL("../../../"+p.path,import.meta.url).pathname,"utf8"));
  restoreRBScore(raw,p.path);
 }
});
