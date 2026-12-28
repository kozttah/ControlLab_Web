import test from "node:test";
import assert from "node:assert/strict";
import {prepareSelective} from "../../../web/worker/optimal_webgpu_rvi_selective.ts";
import {RVIError,type Device,type Model,type Encoder} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {actorCRolloutReservation,prepareActorCRolloutShader,createActorCRollout,validateActorCRolloutReadback,C_ROLLOUT_LAYOUT as L,type ActorCRolloutResources} from "../../../web/worker/optimal_webgpu_actor_c_rollout.ts";

const reason=(v:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===v;
const zeros=(n:number)=>Array(n).fill(0) as number[];
function fixture(){
 // Structural shader extraction only, not numerical evidence from a GPU.
 const model:Model={
  ir:{nodes:[{opcode:0,a:-1,b:-1,c:0},{opcode:1,a:6,b:-1,c:0}],outputs:[1,0,0,0,0,0],symbols:Array.from({length:8},(_,i)=>"s"+i)},dt:.18,substeps:1,
  params:[Array.from({length:6},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(1)),zeros(1)],
  state_lower:Array(6).fill(-1),state_upper:Array(6).fill(1),target_lower:Array(6).fill(-.2),target_upper:Array(6).fill(.2),center:zeros(6),scale:Array(6).fill(1),action_lower:[-1,-.4],action_upper:[.6,1]
 };
 const raw=[0,0,...model.state_lower as number[],...model.state_upper as number[],...model.target_lower as number[],...model.target_upper as number[],...model.center as number[],...model.scale as number[],...model.action_lower as number[],...model.action_upper as number[],0,0,.18,.5,1/3,1/6],hi=raw.map(Math.fround);
 return prepareSelective(model,[0,0],Float32Array.from([...hi,...raw.map((v,i)=>Math.fround(v-hi[i]))])).modules.vjp;
}
function memory(size:number,usage=128){
 return {size,usage,destroyCount:0,destroy(){this.destroyCount++;},mapAsync:async()=>{throw Error("unexpected map");},getMappedRange:()=>{throw Error("unexpected map");},unmap(){throw Error("unexpected unmap");}};
}
function double(rows=64,mode:"ok"|"compile_error"|"hang"="ok"){
 const plan=actorCRolloutReservation(2,rows),resources=Object.fromEntries(plan.resources.map(r=>[r.name,memory(r.size)])) as Record<string,ReturnType<typeof memory>>;
 const vjp=fixture(),input={...resources,graphNodes:2,rows,vjp} as unknown as ActorCRolloutResources;
 const events:string[]=[],layouts:unknown[]=[],groups:unknown[]=[],dispatches:number[][]=[];let resolveLoss!:()=>void;
 const lost=new Promise<void>(r=>{resolveLoss=r;});
 const device={
  limits:{maxBufferSize:96*1024**2,maxStorageBufferBindingSize:96*1024**2,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},lost,
  queue:{writeBuffer(){throw Error("unexpected upload");},submit(){throw Error("unexpected submit");}},createBuffer(){throw Error("unexpected allocation");},
  createShaderModule({code}:{code:string}){assert.ok(Object.values(prepareActorCRolloutShader(vjp,2,rows)).includes(code));events.push("module");return {getCompilationInfo:()=>mode==="hang"?new Promise(()=>{}):Promise.resolve({messages:mode==="compile_error"?[{type:"error"}]:[]})};},
  createBindGroupLayout(d:unknown){layouts.push(d);return d;},createPipelineLayout:()=>({}),createBindGroup(d:unknown){groups.push(d);return d;},
  createComputePipelineAsync:async(d:{compute:{entryPoint:string}})=>{events.push(d.compute.entryPoint);return d;},destroy(){throw Error("unexpected device destroy");}
 };
 const encoder={beginComputePass:()=>({setPipeline(){},setBindGroup(){},dispatchWorkgroups(x:number,y:number){dispatches.push([x,y]);},end(){events.push("end");}}),copyBufferToBuffer(){throw Error("unexpected copy");},finish(){throw Error("unexpected submission");}} as Encoder;
 return {plan,input,resources,device,typed:device as unknown as Device,events,layouts,groups,dispatches,encoder,resolveLoss};
}
test("RVC03 source-derived forward-only physical graph and fixed actor snapshot",()=>{
 const source=fixture(),sh=prepareActorCRolloutShader(source,2,64),code=sh.actor_c_rollout;
 assert.deepEqual(Object.keys(sh),["actor_c_rollout","actor_c_scan"]);
 assert.equal((code.match(/@compute/g)??[]).length,1);
 assert.ok(code.includes("v[0u]=model[0u];")&&code.includes("v[1u]=u[0u];"));
 assert.ok(code.includes("v[0u]=0.;ok=false;")&&code.includes("v[1u]=0.;ok=false;"));
 assert.ok(code.includes("f1.value[i]/6.+f2.value[i]/3.+f3.value[i]/3.+f4.value[i]/6."));
 assert.ok(code.includes("x[i]=(state[i]-model[26u+i])/model[32u+i]")&&code.includes("raw+=z[i]*net[308u+2u*i+k]"));
 assert.ok(code.includes("if(inside(x)&&inside_target(x)){ctl[j]=256u;return;}")&&code.includes("if(!valid){return Hold(x,false,false,dm,tm);}")&&code.includes("taken+=1u;if(stopped!=0u){break;}"));
 assert.ok(code.includes("let base=j*336u")&&code.includes("let o=base+t*21u")&&code.includes("t<16u")&&code.includes("total>16u*n||total>1024u")===false);
 assert.ok(sh.actor_c_scan.includes("total>16u*n||total>1024u")&&sh.actor_c_scan.includes("ctl[64]=total"));
 assert.ok(!/\b(?:eval_candidate|vjp|teacher|guard_meta|scratch|ds_hidden|actor_adam)\b/.test(code));
 assert.throws(()=>prepareActorCRolloutShader(source,3,64),reason("unsupported_profile"));
 assert.throws(()=>prepareActorCRolloutShader(source.replace("fn flow(","fn altered("),2,64),reason("unsupported_profile"));
 assert.throws(()=>prepareActorCRolloutShader(source.replace("v[0u]=model[0u]; if(!finite(v[0u]))","v[0u]=model[0u]; if(!finite(v[1u]))"),2,64),reason("unsupported_profile"));
 const reserved=new Set("active abstract alignas as asm async attribute auto await cast class const_cast constexpr crate explicit export extends filter final finally from get implicit import inline interface layout match meta module namespace new null of operator package pass private public readonly resource return_type self shared static target template this throw trait type typedef typeof union use using varying virtual volatile wgsl where with writeonly yield".split(" "));
 for(const v of Object.values(sh)){const ids=v.replace(/\/\/[^\n]*/g,"").match(/\b[A-Za-z_][A-Za-z_0-9]*\b/g)??[];assert.deepEqual(ids.filter(id=>reserved.has(id)),[]);}
});
test("RVC03 inventory exactly F1 borrowed rollout buffers, two passes, no owning allocation or transfer",async()=>{
 assert.equal(actorCRolloutReservation(90,1534).newBytes,86288);
 assert.deepEqual(actorCRolloutReservation(90,1534).resources.map(r=>[r.name,r.size,r.binding]),[
  ["origins",55224,0],["permutation",6136,1],["network",4056,2],["physics",1088,3],["progress",224,4],["rollout",86016,5],["rolloutControl",272,6]]);
 for(const rows of [1,62,63,64,1534,1535]){
  const d=double(rows),c=await createActorCRollout(d.typed,d.input,{maxBytes:d.plan.totalBytes});
  assert.deepEqual(d.layouts,[{entries:d.plan.resources.map(r=>({binding:r.binding,visibility:4,buffer:{type:r.access}}))},{entries:d.plan.resources.filter(r=>r.name==="progress"||r.name==="rolloutControl").map(r=>({binding:r.binding,visibility:4,buffer:{type:r.access}}))}]);
  c.encode(d.encoder);assert.deepEqual(d.dispatches,[[1,1],[1,1]]);
  assert.deepEqual(c.counters,{pipelineCreates:2,dispatches:2,allocatedBytes:0,uploads:0,submits:0,maps:0,copies:0});
  c.close();c.close();assert.throws(()=>c.encode(d.encoder),reason("closed"));
  assert.ok(Object.values(d.resources).every(b=>b.destroyCount===0));
 }
});
test("RVC03 rejects cap minus one, alias/size/usage, malformed rows and each device limit before compile",async()=>{
 const d=double();
 for(const rows of [0,65,1533,1536,NaN,1.25])assert.throws(()=>actorCRolloutReservation(2,rows),reason("unsupported_profile"));
 await assert.rejects(createActorCRollout(d.typed,d.input,{maxBytes:d.plan.totalBytes-1}),reason("resource_limit"));
 await assert.rejects(createActorCRollout(d.typed,{...d.input,rollout:d.input.network}),reason("resource_limit"));
 await assert.rejects(createActorCRollout(d.typed,{...d.input,rollout:memory(86016,4)}),reason("resource_limit"));
 await assert.rejects(createActorCRollout(d.typed,{...d.input,rolloutControl:memory(268)}),reason("resource_limit"));
 for(const [name,value] of [["maxBufferSize",86015],["maxStorageBufferBindingSize",86015],["maxStorageBuffersPerShaderStage",6],["maxComputeInvocationsPerWorkgroup",63],["maxComputeWorkgroupSizeX",63],["maxComputeWorkgroupsPerDimension",0]] as const){
  const prior=d.device.limits[name];d.device.limits[name]=value;
  await assert.rejects(createActorCRollout(d.typed,d.input),reason("resource_limit"));d.device.limits[name]=prior;
 }
 assert.deepEqual(d.events,[]);
});
test("RVC03 timeout, compile failure, cancel, loss and borrowed lease lifetime",async()=>{
 const e=double(64,"compile_error");await assert.rejects(createActorCRollout(e.typed,e.input),reason("compute_failed"));
 const h=double(64,"hang");await assert.rejects(createActorCRollout(h.typed,h.input,{timeoutMs:5}),reason("timeout"));
 const a=double(64,"hang"),sig=new AbortController(),opening=createActorCRollout(a.typed,a.input,{signal:sig.signal});sig.abort();await assert.rejects(opening,reason("cancelled"));
 const l=double(64,"hang"),p=createActorCRollout(l.typed,l.input);l.resolveLoss();await assert.rejects(p,reason("device_lost"));
 const d=double(),s=new AbortController(),c=await createActorCRollout(d.typed,d.input,{signal:s.signal});s.abort();assert.throws(()=>c.encode(d.encoder),reason("cancelled"));c.close();
 let alive=true;const z=double(),r=await createActorCRollout(z.typed,z.input,{check(){if(!alive)throw new RVIError("closed");}});alive=false;assert.throws(()=>r.encode(z.encoder),reason("closed"));r.close();
 assert.ok([e,h,a,l,d,z].every(x=>Object.values(x.resources).every(b=>b.destroyCount===0)));
});
// Structural fixture: these are intentionally hand-assembled packet witnesses,
// not numerical trajectory expected values derived from the shader.
function packet(codes:number[]){
 const visits=new Uint32Array(L.maxVisits*L.visitWords),f=new Float32Array(visits.buffer),ctl=new Uint32Array(L.controlWords);
 for(let j=0;j<codes.length;j++){
  const code=codes[j],n=code&255,stop=code>>>8;ctl[j]=code;ctl[64]+=n;
  for(let t=0;t<n;t++){
   const p=(j*16+t)*21,s=t===n-1?stop:0;
   for(let k=0;k<6;k++){f[p+k]=.5;f[p+6+k]=.5;}
   f[p+12]=-.2;f[p+13]=.3;visits[p+14]=j;visits[p+15]=t;visits[p+16]=s;visits[p+17]=s===2?0:s===3?3:1;
   f[p+18]=.5;f[p+19]=.25;f[p+20]=0;
  }
 }
 return {visits,ctl,n:codes.length};
}
test("RVC03 fixed-slot layout, zero visits and mixed stops retain deterministic origin/time order",()=>{
 for(const n of [1,62,63,64]){
  const full=packet(Array(n).fill(4*256+16));assert.deepEqual(validateActorCRolloutReadback(full.visits,full.ctl,n),{visits:n*16,originTarget:0,invalid:0,terminal:0,horizon:n});
  const zero=packet(Array(n).fill(256));assert.deepEqual(validateActorCRolloutReadback(zero.visits,zero.ctl,n),{visits:0,originTarget:n,invalid:0,terminal:0,horizon:0});
 }
 const v=packet([256,2*256+1,3*256+3,4*256+16,2*256+7]);
 assert.deepEqual(validateActorCRolloutReadback(v.visits,v.ctl,v.n),{visits:27,originTarget:1,invalid:2,terminal:1,horizon:1});
});
test("RVC03 adversarial packet drift is refusal, not padding/stop repair",()=>{
 for(const mutate of [
  (p:ReturnType<typeof packet>)=>{p.ctl[64]++;},
  (p:ReturnType<typeof packet>)=>{p.ctl[65]=1;},
  (p:ReturnType<typeof packet>)=>{p.ctl[2]=4*256+15;},
  (p:ReturnType<typeof packet>)=>{p.ctl[63]=1;},
  (p:ReturnType<typeof packet>)=>{p.visits[14]=1;},
  (p:ReturnType<typeof packet>)=>{p.visits[15]=5;},
  (p:ReturnType<typeof packet>)=>{p.visits[16]=3;},
  (p:ReturnType<typeof packet>)=>{p.visits[17]=3;},
  (p:ReturnType<typeof packet>)=>{p.visits[6]=1;},
  (p:ReturnType<typeof packet>)=>{p.visits[21]=9;},
  (p:ReturnType<typeof packet>)=>{p.visits[336+21]=1;},
  (p:ReturnType<typeof packet>)=>{p.visits[18]=0x7fc00000;},
  (p:ReturnType<typeof packet>)=>{p.visits[20]=0xbf800000;}
 ]){
  const p=packet([2*256+1,3*256+2]);mutate(p);assert.throws(()=>validateActorCRolloutReadback(p.visits,p.ctl,p.n),reason("invalid_readback"));
 }
});
