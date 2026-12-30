import test from "node:test";
import assert from "node:assert/strict";
import {prepareSelective} from "../../../web/worker/optimal_webgpu_rvi_selective.ts";
import {RVIError,type Device,type Model,type Encoder} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {prepareActorVIScoreShader} from "../../../web/worker/optimal_webgpu_actor_vi_score.ts";
import {ACTOR_C_TERM_LAYOUT as L,actorCTermReservation,actorCTermBindings,prepareActorCScoreShader,prepareActorCTermShaders,createActorCTerm,type ActorCTermResources} from "../../../web/worker/optimal_webgpu_actor_c_term.ts";

import {createActorSharedCTerm,prepareActorSharedScoreShader,type ActorSharedCTermResources} from "../../../web/worker/optimal_webgpu_actor_c_term_shared.ts";

const reason=(v:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===v;
const zeros=(n:number)=>Array(n).fill(0) as number[];
function fixture(){
 const model:Model={ir:{nodes:[{opcode:0,a:-1,b:-1,c:0},{opcode:1,a:6,b:-1,c:0}],outputs:[1,0,0,0,0,0],symbols:Array.from({length:8},(_,i)=>"s"+i)},dt:.18,substeps:1,
 params:[Array.from({length:6},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(1)),zeros(1)],
 state_lower:Array(6).fill(-1),state_upper:Array(6).fill(1),target_lower:Array(6).fill(-.2),target_upper:Array(6).fill(.2),center:zeros(6),scale:Array(6).fill(1),action_lower:[-1,-.4],action_upper:[.6,1]};
 const raw=[0,0,...model.state_lower as number[],...model.state_upper as number[],...model.target_lower as number[],...model.target_upper as number[],...model.center as number[],...model.scale as number[],...model.action_lower as number[],...model.action_upper as number[],0,0,.18,.5,1/3,1/6],hi=raw.map(Math.fround);
 return prepareSelective(model,[0,0],Float32Array.from([...hi,...raw.map((v,i)=>Math.fround(v-hi[i]))])).modules.vjp;
}
function memory(size:number,usage=128){
 return {size,usage,destroyCount:0,destroy(){this.destroyCount++;},mapAsync:async()=>{throw Error("unexpected map");},getMappedRange:()=>{throw Error("unexpected map");},unmap(){throw Error("unexpected unmap");}};
}
function double(rows=64,audit=false,mode:"ok"|"compile_error"|"hang"="ok"){
 const plan=actorCTermReservation(2,rows,audit),resources=Object.fromEntries(plan.resources.map(r=>[r.name,memory(r.size)])) as Record<string,ReturnType<typeof memory>>;
 const vjp=fixture(),input={...resources,graphNodes:2,rows,vjp} as unknown as ActorCTermResources;
 const events:string[]=[],layouts:unknown[]=[],groups:unknown[]=[],dispatches:{name:string,n:number}[]=[];let resolveLoss!:()=>void;
 const lost=new Promise<void>(r=>{resolveLoss=r;});
 const device={
  limits:{maxBufferSize:96*1024**2,maxStorageBufferBindingSize:96*1024**2,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},lost,
  queue:{writeBuffer(){throw Error("unexpected upload");},submit(){throw Error("unexpected submit");}},createBuffer(){throw Error("unexpected allocation");},
  createShaderModule({code}:{code:string}){assert.ok(Object.values(prepareActorCTermShaders(vjp,2,rows,audit)).includes(code));events.push("module");return {getCompilationInfo:()=>mode==="hang"?new Promise(()=>{}):Promise.resolve({messages:mode==="compile_error"?[{type:"error"}]:[]})};},
  createBindGroupLayout(d:unknown){layouts.push(d);return d;},createPipelineLayout:()=>({}),createBindGroup(d:unknown){groups.push(d);return d;},
  createComputePipelineAsync:async(d:{compute:{entryPoint:string}})=>{events.push(d.compute.entryPoint);return d;},destroy(){throw Error("unexpected device destroy");}
 };
 const encoder={beginComputePass:()=>{let name="";return {setPipeline(p:{compute:{entryPoint:string}}){name=p.compute.entryPoint;},setBindGroup(){},dispatchWorkgroups(x:number,y:number){assert.equal(y,1);dispatches.push({name,n:x});},end(){events.push("end");}};},copyBufferToBuffer(){throw Error("unexpected copy");},finish(){throw Error("unexpected submission");}} as Encoder;
 return {plan,input,resources,device,typed:device as unknown as Device,events,layouts,groups,dispatches,encoder,resolveLoss};
}
test("Shared score retains numerical body and separates exact RB and C admission",()=>{
 const vjp=fixture(),score=prepareActorSharedScoreShader(vjp,2),rb=prepareActorVIScoreShader(vjp,2),c=prepareActorCScoreShader(vjp,2);
 const marker="// A malformed count is a failed packet, not a physical sentinel.";
 assert.equal(score.slice(score.indexOf(marker)),rb.slice(rb.indexOf(marker)));
 assert.equal(score.slice(score.indexOf(marker)),c.slice(c.indexOf(marker)));
 assert.ok(score.includes("@binding(7) var<storage,read> score_phase:array<u32>;"));
 assert.ok(score.includes("let phase=score_phase[0];if(phase==1u){if(atomicLoad(&pr[4])!=0u){return;}"));
 assert.ok(score.includes("if(n==0.){return;}}else if(phase!=0u){atomicOr(&pr[4],1u);return;}"));
 const guard="let base=c_ctl[65]*64u;let expected=min(64u,c_ctl[64]-min(base,c_ctl[64]));if(c_ctl[65]>=16u||c_ctl[67]!=min(base,c_ctl[64])||n!=f32(expected)){atomicOr(&pr[4],1u);return;}if(n==0.){return;}";
 assert.ok(c.includes(guard)&&score.includes(guard));
 assert.equal((score.match(/@compute/g)??[]).length,1);
 assert.ok(!score.includes("override ")&&!score.includes("pr[38]"));
});
test("Shared phase pair resource guard is fail-closed",async()=>{
 const d=double(),rb=memory(4,136),c=memory(4,136),phases={...d.input,scorePhaseRB:rb,scorePhaseC:c} as unknown as ActorSharedCTermResources;
 await assert.rejects(createActorSharedCTerm(d.typed,{...phases,scorePhaseC:undefined} as unknown as ActorSharedCTermResources),reason("resource_limit"));
 await assert.rejects(createActorSharedCTerm(d.typed,{...phases,scorePhaseRB:c} as unknown as ActorSharedCTermResources),reason("resource_limit"));
 await assert.rejects(createActorSharedCTerm(d.typed,{...phases,scorePhaseC:memory(8,136)} as unknown as ActorSharedCTermResources),reason("resource_limit"));
 await assert.rejects(createActorSharedCTerm(d.typed,phases,{maxBytes:d.plan.totalBytes+7}),reason("resource_limit"));
 d.device.limits.maxStorageBuffersPerShaderStage=7;
 await assert.rejects(createActorSharedCTerm(d.typed,phases),reason("resource_limit"));
 assert.deepEqual(d.events,[]);

 assert.deepEqual(d.dispatches,[]);assert.equal(rb.destroyCount,0);assert.equal(c.destroyCount,0);
});
