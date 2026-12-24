import test from "node:test";
import assert from "node:assert/strict";
import {MPGpu,prepareMP} from "../../../web/worker/optimal_webgpu_mp_kernel.ts";
import type {WebGpuProbeEnvironment} from "../../../web/worker/optimal_webgpu_capability.ts";
const zeros=(n:number,m:number)=>Array.from({length:n},()=>new Float32Array(m));
function fixture(){
 const nx=6,nu=2;
 return {critic_hash:"a".repeat(64),states:zeros(2,nx),commands:zeros(2,nu),model:{
   ir:{nodes:[{opcode:0,a:-1,b:-1,c:0,op:"const"}],outputs:Array(nx).fill(0),symbols:Array.from({length:nx+nu},(_,i)=>"s"+i),digest:"b".repeat(64)},
   dt:.18,substeps:1,params:[zeros(nx,14),new Float32Array(14),zeros(14,14),new Float32Array(14),zeros(14,1),new Float32Array(1)],
   state_lower:new Float32Array(nx).fill(-1),state_upper:new Float32Array(nx).fill(1),action_lower:new Float32Array(nu).fill(-1),action_upper:new Float32Array(nu).fill(1),
   target_lower:new Float32Array(nx).fill(-.2),target_upper:new Float32Array(nx).fill(.2),center:new Float32Array(nx),scale:new Float32Array(nx).fill(1),
 }};
}

// A deterministic lifecycle double. This deliberately does not evaluate WGSL
// or claim numerical parity: it checks buffer/layout identity, byte transfers,
// serial marker validation and cleanup as the real Worker does.
function gpuDouble(){
 let next=0, pipelineId=0, bindId=0, closed=false, corrupt=false;
 let loseOnSubmit=false,holdMap=false,cancelMap:(()=>void)|undefined;
 let resolveLoss=()=>{};const lost=new Promise<void>(resolve=>{resolveLoss=resolve;});
 type MockBuffer={id:number;data:ArrayBuffer;destroyed:boolean;mapped:boolean;destroy:()=>void;mapAsync:()=>Promise<void>;getMappedRange:(o:number,n:number)=>ArrayBuffer;unmap:()=>void};
 type MockBind={id:number;layout:number;buffers:MockBuffer[]};
 const receipt={creates:0,destroys:0,binds:0,pipelines:0,submits:0,writes:[] as number[],reads:[] as number[],bound:[] as number[],deviceCloses:0};
 const assertLive=(b:MockBuffer)=>assert.ok(!b.destroyed&&!closed);
 const limits={maxBufferSize:64*1024**2,maxStorageBufferBindingSize:64*1024**2,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:256,maxComputeWorkgroupSizeX:256,maxComputeWorkgroupsPerDimension:65535};
 const dev={limits,lost,
   queue:{writeBuffer:(b:MockBuffer,o:number,input:ArrayBuffer)=>{assertLive(b);new Uint8Array(b.data).set(new Uint8Array(input),o);receipt.writes.push(input.byteLength);},submit:()=>{receipt.submits++;if(loseOnSubmit){loseOnSubmit=false;holdMap=true;resolveLoss();}}},
   pushErrorScope:()=>{},popErrorScope:async()=>null,
   createBuffer:({size}:{size:number})=>{receipt.creates++; const b:MockBuffer={id:++next,data:new ArrayBuffer(size),destroyed:false,mapped:false,
     destroy:()=>{assert.ok(!b.destroyed);b.destroyed=true;receipt.destroys++;},mapAsync:async()=>{assertLive(b);assert.ok(!b.mapped);
       if(cancelMap){const cancel=cancelMap;cancelMap=undefined;queueMicrotask(cancel);return new Promise<void>(()=>{});}
       if(holdMap)return new Promise<void>(()=>{});
       b.mapped=true;
     },
     getMappedRange:(o,n)=>{assertLive(b);assert.ok(b.mapped);receipt.reads.push(n);return b.data.slice(o,o+n);},unmap:()=>{assert.ok(b.mapped);b.mapped=false;}};return b;},
   createShaderModule:({code}:{code:string})=>code,
   createComputePipelineAsync:async()=>{receipt.pipelines++;const id=++pipelineId;return {id,getBindGroupLayout:()=>id};},
   createBindGroup:({layout,entries}:{layout:number;entries:{binding:number;resource:{buffer:MockBuffer}}[]})=>{receipt.binds++;assert.equal(entries.length,3);const buffers=entries.map(e=>e.resource.buffer);buffers.forEach(assertLive);return {id:++bindId,layout,buffers};},
   createCommandEncoder:()=>{let bind:MockBind|undefined,pipeline=0;
     return {beginComputePass:()=>({setPipeline:(p:{id:number})=>{pipeline=p.id;},setBindGroup:(_index:number,b:MockBind)=>{bind=b;assert.equal(b.layout,pipeline);b.buffers.forEach(assertLive);receipt.bound.push(b.id);},dispatchWorkgroups:()=>{
       assert.ok(bind);const input=new Float32Array(bind.buffers[0].data);const output=new Float32Array(bind.buffers[2].data);const n=input[0],serial=input[1];
       // Fixed two-dimensional action, six-dimensional state in this double.
       for(let r=0;r<n;r++){const o=r*14;output.fill(0,o,o+14);output[o]=.5;output[o+3]=1;output[o+4]=1;output[o+5]=corrupt?0:r^serial;output[o+6]=.18;}
     },end:()=>{}}),copyBufferToBuffer:(src:MockBuffer,so:number,dst:MockBuffer,off:number,n:number)=>{assertLive(src);assertLive(dst);new Uint8Array(dst.data).set(new Uint8Array(src.data,so,n),off);},finish:()=>({})};},
   destroy:()=>{closed=true;receipt.deviceCloses++;},
 };
 const environment={dedicatedWorker:true,secureContext:true,gpu:{requestAdapter:async()=>({requestDevice:async()=>dev,limits})}} as unknown as WebGpuProbeEnvironment;
 return {environment,receipt,corrupt:()=>{corrupt=true;},lose:()=>{loseOnSubmit=true;},cancel:(ctl:AbortController)=>{cancelMap=()=>ctl.abort();}};
}
const run=(gpu:MPGpu,f:ReturnType<typeof fixture>,maxBytes=1024**2)=>gpu.run(f,new AbortController().signal,maxBytes);
test("resident bind group reused across exact candidate groups and weight updates; rebind only on geometry or pipeline changes",async()=>{
 const d=gpuDouble(),gpu=new MPGpu(d.environment),f=fixture();const p=prepareMP(f);
 const a=await run(gpu,f),b=await run(gpu,f);assert.equal(a.reason,null);assert.equal(b.reason,null);assert.deepEqual(a.observation,b.observation);
 assert.deepEqual(d.receipt.bound,[1,1]);assert.equal(d.receipt.binds,1);assert.equal(d.receipt.pipelines,1);assert.equal(d.receipt.creates,4);
 assert.deepEqual(d.receipt.writes,[p.model.byteLength,p.input.byteLength,p.input.byteLength]);
 (f.model.params[1] as Float32Array)[0]=.25;const c=await run(gpu,f);assert.equal(c.reason,null);assert.deepEqual(d.receipt.bound,[1,1,1]);
 assert.deepEqual(d.receipt.writes.slice(-2),[p.model.byteLength,p.input.byteLength]);
 f.states.push(new Float32Array(6));f.commands.push(new Float32Array(2));assert.equal((await run(gpu,f)).reason,null);
 assert.deepEqual(d.receipt.bound,[1,1,1,2]);assert.equal(d.receipt.creates,7);assert.equal(d.receipt.destroys,3);
 f.states.pop();f.commands.pop();assert.equal((await run(gpu,f)).reason,null);assert.equal(d.receipt.bound.at(-1),2);
 // Change graph layout at identical size (constant to symbol): pipeline and
 // bind layout must refresh even when the buffers do not grow.
 f.model.ir.nodes[0]={opcode:1,a:0,b:-1,c:0,op:"symbol"};assert.equal((await run(gpu,f)).reason,null);
 assert.equal(d.receipt.pipelines,2);assert.deepEqual(d.receipt.bound,[1,1,1,2,2,3]);assert.equal(d.receipt.creates,7);
 assert.equal(gpu.counters.bindGroupCreates,3);assert.equal(gpu.counters.bindGroupReuses,3);
 assert.equal(gpu.counters.pipelineCreates,2);assert.equal(gpu.counters.pipelineReuses,4);
 assert.equal(gpu.counters.modelUploads,2);assert.equal(gpu.counters.modelReuses,4);
 assert.equal(gpu.counters.submissions,6);assert.equal(gpu.counters.readbacks,6);assert.equal(gpu.counters.rows,13);
 assert.equal(gpu.counters.downloadBytes,d.receipt.reads.reduce((a,b)=>a+b,0));assert.equal(gpu.counters.uploadBytes,d.receipt.writes.reduce((a,b)=>a+b,0));
 gpu.close();assert.equal(d.receipt.creates,d.receipt.destroys);assert.equal(d.receipt.deviceCloses,1);
});
test("invalid readback invalidates residency, closes all buffers, and never reuses a lost session",async()=>{
 const d=gpuDouble(),gpu=new MPGpu(d.environment),f=fixture();assert.equal((await run(gpu,f)).reason,null);
 d.corrupt();const r=await run(gpu,f);assert.equal(r.reason,"invalid_readback");assert.equal(r.observation,null);assert.equal(r.submitted,true);assert.equal(r.readback,false);
 assert.equal(d.receipt.creates,d.receipt.destroys);assert.equal(d.receipt.deviceCloses,1);
 const late=await run(gpu,f);assert.equal(late.reason,"device_lost");assert.equal(late.submitted,false);assert.equal(gpu.counters.readbacks,1);assert.equal(d.receipt.submits,2);
});

// Same assertions also pass on the pre-cache kernel: demonstrate preserved
// native failure/cancel semantics, not a claim that WebGPU was executed here.
test("resident device loss and cancel discard pending observations; fresh retry matches pre-failure output",async()=>{
 for(const mode of ["loss","cancel"] as const){
   const d=gpuDouble(),gpu=new MPGpu(d.environment),f=fixture();const first=await run(gpu,f);
   assert.ok(first.observation);assert.equal(first.reason,null);
   const ctl=new AbortController();if(mode==="loss")d.lose();else d.cancel(ctl);
   const interrupted=await gpu.run(f,ctl.signal,1024**2);
   assert.equal(interrupted.reason,mode==="loss"?"device_lost":"timeout");
   assert.equal(interrupted.submitted,true);assert.equal(interrupted.readback,false);assert.equal(interrupted.observation,null);
   assert.equal(d.receipt.submits,2);assert.equal(d.receipt.reads.length,1);
   assert.equal(d.receipt.creates,d.receipt.destroys);assert.equal(d.receipt.deviceCloses,1);
   assert.equal((await run(gpu,f)).reason,"device_lost");assert.equal(d.receipt.submits,2);
   const next=gpuDouble(),retry=new MPGpu(next.environment);const after=await run(retry,f);
   assert.equal(after.reason,null);assert.deepEqual(after.observation,first.observation);retry.close();
   assert.equal(next.receipt.creates,next.receipt.destroys);assert.equal(next.receipt.deviceCloses,1);
 }
});

// Direct packing is an independent exact-byte regression in the same WP.
function packingFixture(nx:number,nu:number,rows:number){
 const states=Array.from({length:rows},(_,i)=>Array.from({length:nx},(_,j)=>i+j===0?-0:Math.sin((i+1)*(j+1))));
 const commands=Array.from({length:rows},(_,i)=>Array.from({length:nu},(_,j)=>i+j===0?-0:Math.cos((i+1)*(j+1))));
 return {critic_hash:"a".repeat(64),states,commands,model:{
   ir:{nodes:[{opcode:0,a:-1,b:-1,c:0,op:"const"}],outputs:Array(nx).fill(0),symbols:Array.from({length:nx+nu},(_,i)=>"s"+i),digest:"b".repeat(64)},
   dt:.18,substeps:1,params:[zeros(nx,14),new Float32Array(14),zeros(14,14),new Float32Array(14),zeros(14,1),new Float32Array(1)],
   state_lower:new Float32Array(nx).fill(-1),state_upper:new Float32Array(nx).fill(1),action_lower:new Float32Array(nu).fill(-1),action_upper:new Float32Array(nu).fill(1),
   target_lower:new Float32Array(nx).fill(-.2),target_upper:new Float32Array(nx).fill(.2),center:new Float32Array(nx),scale:new Float32Array(nx).fill(1),
 }};
}
test("direct interleaved input is exact f32 row-major layout and detached from all source arrays",()=>{
 for(const [nx,nu] of [[6,2],[12,4],[20,8]])for(const rows of [1,7,256]){
   const f=packingFixture(nx,nu,rows),p=prepareMP(f);
   const expected=Float32Array.from([rows,0,...f.states.flatMap((x,i)=>[...x,...f.commands[i]])]);
   assert.equal(p.input.byteLength,4*(2+rows*(nx+nu)));
   assert.equal(p.outputBytes,4*rows*(8+nx));
   assert.deepEqual(new Uint8Array(p.input.buffer),new Uint8Array(expected.buffer));
   assert.ok(Object.is(p.input[2],-0));assert.ok(Object.is(p.input[2+nx],-0));
   const copiedModel=p.model.slice();f.states[0][0]=.1;f.commands[0][0]=.2;(f.model.params[1] as Float32Array)[0]=.25;
   assert.deepEqual(new Uint8Array(p.input.buffer),new Uint8Array(expected.buffer));assert.deepEqual(p.model,copiedModel);
   assert.notEqual(prepareMP(f).modelKey,p.modelKey);
 }
});
test("row count, shape, nonfinite and FP32-overflow validations remain fail-closed",()=>{
 for(const [nx,nu] of [[6,2],[12,4],[20,8]]){
   const f=packingFixture(nx,nu,2);f.commands.pop();assert.throws(()=>prepareMP(f));
   const g=packingFixture(nx,nu,2);g.states[0].pop();assert.throws(()=>prepareMP(g));
   const h=packingFixture(nx,nu,2);h.commands[1].push(0);assert.throws(()=>prepareMP(h));
   for(const bad of [NaN,Infinity,-Infinity,1e40]){
     const i=packingFixture(nx,nu,2);i.states[0][0]=bad;assert.throws(()=>prepareMP(i));
     const j=packingFixture(nx,nu,2);j.commands[0][0]=bad;assert.throws(()=>prepareMP(j));
   }
 }
});
