import test from "node:test";
import assert from "node:assert/strict";
import {openPrivateRVSP,PrivateRVSPSession} from "../../../web/worker/optimal_webgpu_rvi_selective_session.ts";
import {PyProxyRegistry} from "../../../web/worker/pyproxy_guard.ts";
import type {PyodideInterfaceLike} from "../../../web/worker/pyodide_worker.ts";
import {prepare,type Model,type Device,RVIError} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {prepareSelective,SelectiveResident,validateSelectiveResult,ARITHMETIC_SHADER,RVSPUncertain} from "../../../web/worker/optimal_webgpu_rvi_selective.ts";
const zeros=(n:number)=>Array(n).fill(0) as number[];
function fixture(){
 const model:Model={ir:{nodes:[{opcode:0,a:-1,b:-1,c:0}],outputs:zeros(6),symbols:Array.from({length:8},(_,i)=>"s"+i)},dt:.18,substeps:1,params:[Array.from({length:6},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(1)),zeros(1)],state_lower:Array(6).fill(-1),state_upper:Array(6).fill(1),target_lower:Array(6).fill(-.2),target_upper:Array(6).fill(.2),center:zeros(6),scale:Array(6).fill(1),action_lower:[-1,-1],action_upper:[1,1]};
 const stock=prepare(model);
 const raw=[0,...model.state_lower as number[],...model.state_upper as number[],...model.target_lower as number[],...model.target_upper as number[],...model.center as number[],...model.scale as number[],...model.action_lower as number[],...model.action_upper as number[],0,0,.18,.5,1/3,1/6];
 const hi=raw.map(Math.fround),lo=raw.map((v,i)=>Math.fround(v-hi[i]));
 return {stock,p:prepareSelective(model,[0,0],Float32Array.from([...hi,...lo]))};
}
type Mem={data:ArrayBuffer;destroy:()=>void;mapAsync:()=>Promise<void>;getMappedRange:(o:number,n:number)=>ArrayBuffer;unmap:()=>void};
function mock(){
 let destroyed=0,maps=0,nomode="normal",lose!:()=>void;
 const lost=new Promise<void>(r=>{lose=r;}),events:string[]=[],buffers:Mem[]=[];
 const device={
  limits:{maxBufferSize:64*1024**2,maxStorageBufferBindingSize:64*1024**2,maxStorageBuffersPerShaderStage:6,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},
  lost,
  queue:{writeBuffer:(b:Mem,o:number,a:Float32Array)=>{events.push("write");new Float32Array(b.data,o,a.length).set(a);},submit:(ops:(()=>void)[][])=>{events.push("submit");ops.flat().forEach(f=>f());}},
  createBuffer:({size}:{size:number})=>{const b:Mem={data:new ArrayBuffer(size),destroy:()=>{destroyed++;},mapAsync:()=>{maps++;events.push("map");if(nomode==="hold")return new Promise<void>(()=>{});return Promise.resolve();},getMappedRange:(o,n)=>b.data.slice(o,o+n),unmap:()=>{events.push("unmap");}};buffers.push(b);return b;},
  createShaderModule:()=>({getCompilationInfo:async()=>({messages:[]})}),createBindGroupLayout:()=>({}),createPipelineLayout:()=>({}),createBindGroup:()=>({}),createComputePipelineAsync:async({compute}:{compute:{entryPoint:string}})=>compute.entryPoint,
  createCommandEncoder:()=>{const ops:(()=>void)[]=[];return {beginComputePass:()=>{let name="";return {setPipeline:(p:string)=>{name=p;},setBindGroup:()=>{},dispatchWorkgroups:()=>{ops.push(()=>events.push(name));},end:()=>{}};},
   copyBufferToBuffer:(a:Mem,ao:number,b:Mem,bo:number,n:number)=>ops.push(()=>{
    events.push("copy");const inp=new Float32Array(buffers[0].data),q=new Float32Array(buffers[2].data),meta=new Float32Array(buffers[6].data),size=inp[0];
    // Only structural lifecycle double, no numerical shader emulation.
    for(let i=0;i<size;i++){q[24*i]=1;q[24*i+3]=1;for(let j=0;j<6;j++)q[24*i+4+j]=inp[1+6*i+j];q.set([5,0,0,0],24*size+4*i);if(nomode==="uncertain"){q[24*i+23]=1;q[24*size+4*i+2]=1;meta[100*i]=4;}if(nomode==="corrupt")meta[100*i+97]=1;}
    new Uint8Array(b.data,bo,n).set(new Uint8Array(a.data,ao,n));
   }),finish:()=>ops};},destroy:()=>{}
 };
 return {device:device as unknown as Device,events,buffers,get destroyed(){return destroyed;},get maps(){return maps;},mode:(v:string)=>{nomode=v;},lose};
}
const reason=(x:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===x;
test("selective generated shader preserves score/reduce and strict projected order",()=>{
 const {stock,p}=fixture();assert.equal(p.modules.score,stock.modules.score);assert.equal(p.modules.reduce,stock.modules.reduce);
 assert.ok(p.modules.vjp.includes("kink<=0.0001")&&p.modules.vjp.includes("rec.km")&&p.modules.vjp.includes("rec.hm"));
 assert.ok(p.modules.vjp.includes("ds_flow")&&p.modules.vjp.includes("physics_pair")===false&&p.modules.vjp.includes("physical_pair"));
 assert.ok(ARITHMETIC_SHADER.includes("4097.")&&ARITHMETIC_SHADER.includes("sin_coefficient")&&!ARITHMETIC_SHADER.includes("fma("));
 assert.ok(p.modules.vjp.includes("eval_candidate(x,u,true,initial,row)"));
});
test("fixed resident allocation and six passes, two terminal copies one map",async()=>{
 const g=mock(),r=new SelectiveResident(g.device,fixture().p);await r.init();
 try{const begin=g.events.length;const o=await r.run([zeros(6),zeros(6)]);assert.equal(o.rows.length,48);assert.equal(o.telemetry.length,8);assert.equal(o.metadata.length,200);
 assert.deepEqual(g.events.slice(begin),["write","score_lanes","reduce_initial","selected_vjp","score_lanes","reduce_final","selected_vjp","copy","copy","submit","map","unmap"].filter(x=>x!=="submit").reduce<string[]>((a,v,i)=>{if(i===1)a.push("submit");a.push(v);return a;},[]));
 assert.equal(r.counters.dispatches,6);assert.equal(r.counters.copies,2);assert.equal(r.counters.readbacks,1);assert.equal(r.counters.downloadBytes,1024);assert.equal(r.counters.noProposal,2);assert.equal(g.buffers.length,7);assert.equal(r.counters.pipelineCreates,4);
 }finally{r.close();}
 assert.equal(g.destroyed,7);
});
test("refuse cap and storage binding before allocation",()=>{
 const g=mock();assert.throws(()=>new SelectiveResident(g.device,fixture().p,0),reason("resource_limit"));g.device.limits.maxStorageBuffersPerShaderStage=5;assert.throws(()=>new SelectiveResident(g.device,fixture().p),reason("resource_limit"));assert.equal(g.buffers.length,0);
});
for(const mode of ["uncertain","corrupt"] as const)test("typed failure and no teacher result "+mode,async()=>{
 const g=mock(),r=new SelectiveResident(g.device,fixture().p);await r.init();g.mode(mode);
 await assert.rejects(r.run([zeros(6)]),mode==="uncertain"?(e:unknown)=>e instanceof RVSPUncertain:reason("invalid_readback"));assert.equal(r.isClosed,true);assert.equal(g.destroyed,7);assert.equal(r.counters.greedyCalls,0);
});
for(const why of ["cancelled","device_lost","timeout"] as const)test("pending terminal map "+why,async()=>{
 const g=mock(),r=new SelectiveResident(g.device,fixture().p),ctl=new AbortController();await r.init();g.mode("hold");
 const p=r.run([zeros(6)],ctl.signal,why==="timeout"?5:30000);
 if(why==="cancelled")ctl.abort();if(why==="device_lost")g.lose();await assert.rejects(p,reason(why));assert.equal(g.destroyed,7);assert.equal(r.counters.greedyCalls,0);
});
test("metadata validates ordinary signs and disallows altered guard status",()=>{
 const q=new Float32Array(24);q[0]=.5;q[1]=q[3]=1;const t=Float32Array.of(5,0,1,1),m=new Float32Array(100);
 m[0]=2;m[1]=1;m[2]=.5;m.fill(16383,9,13);m.fill(1,13,41);const inp=Float32Array.of(1,0,0,0,0,0,0);
 assert.equal(validateSelectiveResult(q,t,m,inp,[-1,-1],[1,1],[0,0]).unguarded,1);
 m[0]=3;assert.throws(()=>validateSelectiveResult(q,t,m,inp,[-1,-1],[1,1],[0,0]),reason("invalid_readback"));
});

test("final terminal derivative must be zero even when initial VJP was ordinary nonterminal",()=>{
 const q=new Float32Array(24);q[0]=.2;q[1]=q[2]=q[3]=1;
 const t=Float32Array.of(5,1,1,1),m=new Float32Array(100);m[0]=2;m[1]=1;m[2]=.5;m.fill(16383,9,13);m.fill(1,13,41);
 const inp=Float32Array.of(1,0,0,0,0,0,0);
 assert.equal(validateSelectiveResult(q,t,m,inp,[-1,-1],[1,1],[0,0]).unguarded,1);
 q[10]=.1;assert.throws(()=>validateSelectiveResult(q,t,m,inp,[-1,-1],[1,1],[0,0]),reason("invalid_readback"));
});
test("arithmetic refusal checks raw IEEE bits before conversion, not flushed float value",()=>{
 assert.ok(ARITHMETIC_SHADER.includes("inputs:array<u32>"));
 assert.ok(ARITHMETIC_SHADER.includes("let bits=inputs[p+j]&0x7fffffffu"));
 assert.ok(ARITHMETIC_SHADER.includes("(bits==0u||bits>=0x00800000u)&&bits<0x7f800000u"));
 assert.ok(ARITHMETIC_SHADER.includes("abs(b.hi)>=0.000001"));
});

test("async adapter cannot observe caller-mutated raw DTO, f32 snapshot or options",async()=>{
 const registry=new PyProxyRegistry(),device=mock().device;let release!: (value:unknown)=>void,destroyed=0,closed=0,seen:unknown[]|undefined;
 device.destroy=()=>{destroyed++;};
 const adapter=new Promise(resolve=>{release=resolve;});
 const begin=Object.assign(()=>{}, {callKwargs:(...args:unknown[])=>{seen=args;return "a".repeat(64);}});
 const py={pyimport:(name:string)=>name==="builtins"?{bytes:(v:Uint8Array)=>v.slice()}:{begin_rvsp_session:begin,rvsp_descriptor:()=>{throw new RVIError("unsupported_profile");},rvsp_close:()=>{closed++;}},toPy:(v:unknown)=>v} as unknown as PyodideInterfaceLike;
 const props=new Map(["constructor","isSecureContext","navigator"].map(k=>[k,Object.getOwnPropertyDescriptor(globalThis,k)]));
 try{
  Object.defineProperty(globalThis,"constructor",{value:class DedicatedWorkerGlobalScope{},configurable:true});
  Object.defineProperty(globalThis,"isSecureContext",{value:true,configurable:true});
  Object.defineProperty(globalThis,"navigator",{value:{gpu:{requestAdapter:()=>adapter}},configurable:true});
  const raw={states:[{lower:-1,name:"original"}],nested:{signed:-0}},frozen=new Float32Array(323);frozen[0]=-0;frozen[1]=.25;
  const ctl=new AbortController(),opt={capacity:256,maxBytes:64*1024**2,allowSoftwareDiagnostic:true,initTimeoutMs:75000,signal:ctl.signal};
  const p=openPrivateRVSP(py,registry,raw,frozen,0,opt);
  raw.states[0].lower=-2;raw.states[0].name="mutated";raw.nested.signed=1;frozen[0]=1;frozen[1]=.75;
  opt.capacity=512;opt.maxBytes=0;opt.allowSoftwareDiagnostic=false;const replacement=new AbortController();replacement.abort();opt.signal=replacement.signal;
  release({info:{isFallbackAdapter:true},requestDevice:async()=>device});
  await assert.rejects(p,reason("unsupported_profile"));
  assert.ok(seen);const got=seen as [unknown,typeof raw,Uint8Array,Record<string,unknown>];
  assert.deepEqual(got[1],{states:[{lower:-1,name:"original"}],nested:{signed:-0}});
  assert.equal(got[2].length,1292);const view=new DataView(got[2].buffer,got[2].byteOffset,got[2].byteLength);assert.equal(view.getUint32(0,true),0x80000000);assert.equal(view.getFloat32(4,true),.25);
  assert.equal(got[3].capacity,256);assert.equal(got[3].max_bytes,64*1024**2);assert.equal(got[3].snapshot_ordinal,0);
  assert.equal(destroyed,1);assert.equal(closed,1);assert.equal(registry.activeProxies,0);
 }finally{for(const [k,d] of props){if(d)Object.defineProperty(globalThis,k,d);else Reflect.deleteProperty(globalThis,k);}}
});
test("close drops bulky descriptor but preserves compact passive info",()=>{
 const g=mock(),resident=new SelectiveResident(g.device,fixture().p),registry=new PyProxyRegistry();let closed=0;
 const py={pyimport:()=>({rvsp_close:()=>{closed++;}})} as unknown as PyodideInterfaceLike;
 const descriptor={identity:{owner:"owner"},reservation:{total_bytes:1},split:{train:[zeros(6)]}};
 const session=new PrivateRVSPSession(py,registry,g.device,resident,descriptor as never,"owner","token",{capacity:256,maxBytes:64*1024**2},true);
 session.close();session.close();
 assert.equal((session as unknown as {descriptor?:unknown}).descriptor,undefined);
 assert.deepEqual(session.info,{identity:{owner:"owner"},reservation:{total_bytes:1}});assert.throws(()=>session.status(),reason("closed"));
 assert.equal(closed,1);assert.equal(g.destroyed,7);
});

test("emitted selective and arithmetic shaders contain no WGSL reserved word",()=>{
 // Grammar token list: https://www.w3.org/TR/2026/CRD-WGSL-20260714/#reserved-words
 // This is a lexical canary, not a substitute for actual WGSL compilation.
 const reserved=new Set(("NULL Self abstract active alignas alignof as asm asm_fragment async attribute auto await become cast catch class co_await co_return co_yield coherent column_major common compile compile_fragment concept const_cast consteval constexpr constinit crate debugger decltype delete demote demote_to_helper do dynamic_cast enum explicit export extends extern external fallthrough filter final finally friend from fxgroup get goto groupshared highp impl implements import inline instanceof interface layout lowp macro macro_rules match mediump meta mod module move mut mutable namespace new nil noexcept noinline nointerpolation non_coherent noncoherent noperspective null nullptr of operator package packoffset partition pass patch pixelfragment precise precision premerge priv protected pub public readonly ref regardless register reinterpret_cast require resource restrict self set shared sizeof smooth snorm static static_assert static_cast std subroutine super target template this thread_local throw trait try type typedef typeid typename typeof union unless unorm unsafe unsized use using varying virtual volatile wgsl where with writeonly yield").split(" "));
 const {p}=fixture();
 for(const code of [...Object.values(p.modules),ARITHMETIC_SHADER]){
  const tokens=code.replace(/\/\*[\s\S]*?\*\//g,"").replace(/\/\/[^\n]*/g,"").match(/\b[A-Za-z_][A-Za-z_0-9]*\b/g)??[];
  assert.deepEqual(tokens.filter(word=>reserved.has(word)),[]);
 }
 assert.ok(p.modules.vjp.includes("@binding(5) var<storage,read_write> guard_meta:array<f32>"));
});
