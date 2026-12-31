import test from "node:test";
import assert from "node:assert/strict";
import {prepareSelective} from "../../../web/worker/optimal_webgpu_rvi_selective.ts";
import {RVIError,type Device,type Model,type Encoder} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {prepareActorVIScoreShader} from "../../../web/worker/optimal_webgpu_actor_vi_score.ts";
import {ACTOR_C_TERM_LAYOUT as L,actorCTermReservation,actorCTermBindings,prepareActorCScoreShader,prepareActorCTermShaders,createActorCTerm,type ActorCTermResources} from "../../../web/worker/optimal_webgpu_actor_c_term.ts";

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
test("RVC04 score exact reverse derivation: accepted arbitrary score with only new entry/zero/no-error routing",()=>{
 const vjp=fixture(),score=prepareActorCScoreShader(vjp,2);
 assert.equal(score.split('if(!finite(n)){atomicOr(&pr[4],1u);return;}').length,2);
 const reversed=score.replace("@group(0) @binding(3) var<storage,read_write> pr:array<atomic<u32>>;@group(0) @binding(6) var<storage,read> c_ctl:array<u32>;\n@compute @workgroup_size(64) fn actor_c_score","@compute @workgroup_size(64) fn actor_vi_score")
  .replace("let row=id.x;if(row>=64u||atomicLoad(&pr[4])!=0u){return;}let n=inputs_buf[0];if(!finite(n)){atomicOr(&pr[4],1u);return;}let base=c_ctl[65]*64u;let expected=min(64u,c_ctl[64]-min(base,c_ctl[64]));if(c_ctl[65]>=16u||c_ctl[67]!=min(base,c_ctl[64])||n!=f32(expected)){atomicOr(&pr[4],1u);return;}if(n==0.){return;}let o=row*100u;","let row=id.x;if(row>=64u){return;}let n=inputs_buf[0];let o=row*100u;");
 assert.equal(reversed,prepareActorVIScoreShader(vjp,2));assert.throws(()=>prepareActorCScoreShader(vjp,3),reason("unsupported_profile"));
});
test("RVC04 native rank, true denominator, zero tiles and serial accumulation, no hinge/trajectory/Adam",()=>{
 const sh=prepareActorCTermShaders(fixture(),2,64,true);
 assert.deepEqual(Object.keys(sh),["actor_c_init","actor_c_forward","actor_c_score","actor_c_vjp","actor_c_accumulate","actor_c_stats","actor_c_finish"]);
 assert.ok(sh.actor_c_init.includes("if(total==0u){atomicOr(&pr[4],256u);return;}"));
 assert.ok(sh.actor_c_forward.includes("if(remaining<size){origin=i;found=true;break;}remaining-=size;"));
 assert.ok(sh.actor_c_forward.includes("score_in[0]=f32(n)")&&sh.actor_c_forward.includes("if(j>=n){return;}")&&sh.actor_c_forward.includes("x[i]=(physical_x[i]-model[26u+i])/model[32u+i]"));
 assert.ok(sh.actor_c_forward.includes("bitcast<u32>(physical)==rollout[slot+12u+k]"));
 assert.ok(sh.actor_c_vjp.includes("score_out[q+16u+k]*cache[50u+k]/f32(total)")&&sh.actor_c_vjp.includes("atomicAdd(&pr[51],1u);atomicOr(&pr[4],128u)")&&sh.actor_c_vjp.includes("flags==u32(valid)+2u*u32(terminal)")&&sh.actor_c_vjp.includes("st<=3."));
 assert.ok(!/\b(?:hinge|teacher|gap|actor_adam|actor_advance)\b/.test(sh.actor_c_vjp.replace(/\/\/[^\n]*/g,"")));
 assert.ok(sh.actor_c_accumulate.includes("var g=acc[i];for(var j=0u;j<n;j++){g+=grad[j*338u+i];}")&&sh.actor_c_accumulate.includes("n==0u"));
 assert.ok(sh.actor_c_stats.includes("q+=v;")&&sh.actor_c_stats.includes("if(n==0u){ctl[65]=chunk+1u;return;}"));
 assert.ok(sh.actor_c_finish.includes("bitcast<f32>(ctl[66])/f32(total)")&&sh.actor_c_finish.includes("reduced[1014u+i]=acc[i]")&&sh.actor_c_finish.includes("ctl[67]!=total"));
 for(const code of Object.values(sh)){assert.equal((code.match(/@compute/g)??[]).length,1);}
 // Audit changes only witness writes and binding; math snippets stay identical.
 const lean=prepareActorCTermShaders(fixture(),2,64,false);
 for(const k of ["actor_c_init","actor_c_score","actor_c_accumulate","actor_c_stats","actor_c_finish"] as const)assert.equal(sh[k],lean[k]);
 assert.ok(!lean.actor_c_forward.includes("witness[")&&!lean.actor_c_vjp.includes("witness["));
 const reserved=new Set("active abstract alignas as asm async attribute auto await cast class const_cast constexpr crate explicit export extends filter final finally from get implicit import inline interface layout match meta module namespace new null of operator package pass private public readonly resource return_type self shared static target template this throw trait type typedef typeof union use using varying virtual volatile wgsl where with writeonly yield".split(" "));
 for(const v of Object.values(sh)){const ids=v.replace(/\/\/[^\n]*/g,"").match(/\b[A-Za-z_][A-Za-z_0-9]*\b/g)??[];assert.deepEqual(ids.filter(id=>reserved.has(id)),[]);}
});
test("RVC04 fixed F1 capacities, one two-minibatch audit buffer, no new allocation",()=>{
 assert.equal(L.auditBytes,1661728);assert.equal(L.visitAuditWords,189);assert.equal(L.batchAuditWords,3428);assert.equal(L.blockWords,207716);
 for(const rows of [1,62,63,64,1534,1535]){
  const a=actorCTermReservation(90,rows,true),b=actorCTermReservation(90,rows,false);
  assert.equal(a.totalBytes-b.totalBytes,L.auditBytes);assert.equal(a.newBytes,0);assert.equal(b.newBytes,0);
  assert.deepEqual(b.resources.map(r=>[r.name,r.size]),[["progress",224],["rolloutControl",272],["rollout",86016],["network",4056],["rowGB",86528],["rowStats",3072],["cAccumulator",1352],["reduced",5408],["scoreInput",2052],["scoreOut",6144],["guardMeta",25600],["model",1824],["physics",1088]]);
 }
 for(const rows of [0,65,1533,1536,NaN])assert.throws(()=>actorCTermReservation(90,rows),reason("unsupported_profile"));
 for(const audit of [false,true])assert.ok(Object.values(actorCTermBindings(audit)).every(v=>v.length<=(audit?8:7)));
 // Last dense rank fits each fixed block; no overlap with RB rows/batch header.
 assert.equal(64*168+1024*189+L.batchAuditWords,L.blockWords);
});
test("RVC04 82 passes fixed on each tail profile; borrowed buffers never mapped, uploaded or destroyed",async()=>{
 for(const [rows,audit] of [[1,false],[62,true],[63,false],[64,true],[1534,false],[1535,true]] as const){
  const d=double(rows,audit),c=await createActorCTerm(d.typed,d.input,{maxBytes:d.plan.totalBytes});
  const spec=actorCTermBindings(audit);
  assert.deepEqual(d.layouts,Object.values(spec).map(rs=>({entries:rs.map(r=>({binding:r.binding,visibility:4,buffer:{type:r.access}}))})));
  assert.deepEqual(d.groups.map(x=>(x as {entries:unknown[]}).entries),Object.values(spec).map(rs=>rs.map(r=>({binding:r.binding,resource:{buffer:d.resources[r.name]}}))));
  c.encode(d.encoder);const expected=[{name:"actor_c_init",n:6}];
  for(let i=0;i<16;i++)expected.push({name:"actor_c_forward",n:1},{name:"actor_c_score",n:1},{name:"actor_c_vjp",n:1},{name:"actor_c_accumulate",n:6},{name:"actor_c_stats",n:1});
  expected.push({name:"actor_c_finish",n:1});assert.deepEqual(d.dispatches,expected);
  assert.deepEqual(c.counters,{pipelineCreates:7,dispatches:82,allocatedBytes:0,uploads:0,submits:0,maps:0,copies:0});
  c.close();c.close();assert.throws(()=>c.encode(d.encoder),reason("closed"));assert.ok(Object.values(d.resources).every(b=>b.destroyCount===0));
 }
});
test("RVC04 cap minus one, aliased buffers, size, storage limits refuse before native compile",async()=>{
 const d=double(64,true);
 await assert.rejects(createActorCTerm(d.typed,d.input,{maxBytes:d.plan.totalBytes-1}),reason("resource_limit"));
 await assert.rejects(createActorCTerm(d.typed,{...d.input,rollout:d.input.rowGB}),reason("resource_limit"));
 await assert.rejects(createActorCTerm(d.typed,{...d.input,audit:memory(L.auditBytes-4)}),reason("resource_limit"));
 await assert.rejects(createActorCTerm(d.typed,{...d.input,scoreInput:memory(2052,4)}),reason("resource_limit"));
 for(const [k,v] of [["maxStorageBufferBindingSize",L.auditBytes-1],["maxBufferSize",L.auditBytes-1],["maxStorageBuffersPerShaderStage",7],["maxComputeWorkgroupsPerDimension",5],["maxComputeWorkgroupSizeX",63],["maxComputeInvocationsPerWorkgroup",63]] as const){
  const old=d.device.limits[k];d.device.limits[k]=v;await assert.rejects(createActorCTerm(d.typed,d.input),reason("resource_limit"));d.device.limits[k]=old;
 }
 assert.deepEqual(d.events,[]);
});
test("RVC04 timeout, loss, close, cancellation before encoding or between passes; no partial submission",async()=>{
 const e=double(64,false,"compile_error");await assert.rejects(createActorCTerm(e.typed,e.input),reason("compute_failed"));
 const h=double(64,false,"hang");await assert.rejects(createActorCTerm(h.typed,h.input,{timeoutMs:5}),reason("timeout"));
 const a=double(64,false,"hang"),sig=new AbortController(),opening=createActorCTerm(a.typed,a.input,{signal:sig.signal});sig.abort();await assert.rejects(opening,reason("cancelled"));
 const l=double(64,false,"hang"),p=createActorCTerm(l.typed,l.input);l.resolveLoss();await assert.rejects(p,reason("device_lost"));
 const d=double(),s=new AbortController(),c=await createActorCTerm(d.typed,d.input,{signal:s.signal});s.abort();assert.throws(()=>c.encode(d.encoder),reason("cancelled"));c.close();
 const z=double();let armed=false;const r=await createActorCTerm(z.typed,z.input,{check(){if(armed&&z.dispatches.length===2)throw new RVIError("closed");}});
 armed=true;assert.throws(()=>r.encode(z.encoder),reason("closed"));assert.equal(z.dispatches.length,2);r.close();
 assert.ok([e,h,a,l,d,z].every(x=>Object.values(x.resources).every(b=>b.destroyCount===0)));
});
