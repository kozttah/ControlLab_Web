import test from "node:test";
import assert from "node:assert/strict";
import {prepare,Resident,STRIDE,GREEDY_STAGES,RVIError,type Device,type Model} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {openPrivateRVI,copyRVIValue} from "../../../web/worker/optimal_webgpu_rvi_session.ts";
import {PyProxyRegistry} from "../../../web/worker/pyproxy_guard.ts";
import type {PyodideInterfaceLike} from "../../../web/worker/pyodide_worker.ts";
const zeros=(n:number)=>Array(n).fill(0) as number[];
function model():Model{
 return {ir:{nodes:[{opcode:0,a:-1,b:-1,c:0}],outputs:zeros(6),symbols:Array.from({length:8},(_,i)=>"s"+i)},dt:.18,substeps:1,params:[Array.from({length:6},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(1)),zeros(1)],state_lower:Array(6).fill(-1),state_upper:Array(6).fill(1),target_lower:Array(6).fill(-.2),target_upper:Array(6).fill(.2),center:zeros(6),scale:Array(6).fill(1),action_lower:[-1,-1],action_upper:[1,1]};
}
type MockBuffer={data:ArrayBuffer;destroy:()=>void;mapAsync:()=>Promise<void>;getMappedRange:(o:number,n:number)=>ArrayBuffer;unmap:()=>void};
function mock(){
 const events:string[]=[],buffers:MockBuffer[]=[];let destroyed=0,readbacks=0,unmaps=0,stuck=false,stuckInit=false,malformed=false,badCommand=false,mapped=false,lose=()=>{};
 const lost=new Promise<void>(resolve=>{lose=resolve;});
 const device={
  limits:{maxBufferSize:64*1024**2,maxStorageBufferBindingSize:64*1024**2,maxStorageBuffersPerShaderStage:4,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},
  lost,
  queue:{writeBuffer:(b:MockBuffer,o:number,a:Float32Array)=>{events.push("write");new Float32Array(b.data,o,a.length).set(a);},submit:()=>events.push("submit")},
  createBuffer:({size}:{size:number})=>{const b={data:new ArrayBuffer(size),destroy:()=>{destroyed++;},mapAsync:()=>{events.push("map");if(stuck)return new Promise<void>(()=>{});mapped=true;return Promise.resolve();},getMappedRange:(o:number,n:number)=>{assert.ok(mapped);readbacks++;events.push("range");return b.data.slice(o,o+n);},unmap:()=>{mapped=false;unmaps++;events.push("unmap");}};buffers.push(b);return b;},
  createShaderModule:()=>({getCompilationInfo:()=>stuckInit?new Promise(()=>{}):Promise.resolve({messages:[]})}),
  createBindGroupLayout:()=>({}),createPipelineLayout:()=>({}),createBindGroup:()=>({}),
  createComputePipelineAsync:async({compute}:{compute:{entryPoint:string}})=>compute.entryPoint,
  createCommandEncoder:()=>({beginComputePass:()=>{let stage="";return {setPipeline:(p:string)=>{stage=p;},setBindGroup:()=>{},dispatchWorkgroups:(x:number,y:number)=>events.push(stage+":"+x+":"+y),end:()=>{}};},
   copyBufferToBuffer:(_a:MockBuffer,_ao:number,b:MockBuffer,bo:number,n:number)=>{
    events.push("copy");const count=new Float32Array(buffers[0].data)[0],v=new Float32Array(b.data,bo,n/4);v.fill(0);
    for(let i=0;i<count;i++){v[i*STRIDE]=malformed?NaN:.25;v[i*STRIDE+1]=1;v[i*STRIDE+3]=1;v[i*STRIDE+21]=badCommand ? .5 : 0;}
    if(n===count*(STRIDE+4)*4)for(let i=0;i<count;i++)v.set([5,1,1,1],count*STRIDE+i*4);
   },finish:()=>({})}),destroy:()=>{},
 };
 return {device:device as unknown as Device,events,buffers,get destroyed(){return destroyed;},get readbacks(){return readbacks;},get unmaps(){return unmaps;},hold:()=>{stuck=true;},holdInit:()=>{stuckInit=true;},invalid:()=>{malformed=true;},corruptCommand:()=>{badCommand=true;},lose};
}
const why=(reason:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===reason;
test("private modular fixed allocation and exact six-pass encoder order; one terminal map/copy",async()=>{
 const g=mock(),p=prepare(model()),r=new Resident(g.device,p,64);
 assert.equal(r.allocatedBytes,4+436*64+p.buffer.byteLength);assert.equal(g.buffers.length,5);
 assert.ok(!p.modules.score.includes("fn vjp("));assert.ok(p.modules.vjp.includes("fn vjp("));
 await r.init();const afterInit=g.events.length;
 const out=await r.run([zeros(6)],"greedy");assert.equal(out.length,STRIDE);assert.deepEqual(g.events.slice(afterInit),["write",...GREEDY_STAGES.map(s=>s.name+":1:"+s.y),"copy","submit","map","range","unmap"]);
 assert.equal(r.counters.dispatches,6);assert.equal(r.counters.greedyInitialScored,5);assert.equal(r.counters.greedyDescentScored,1);assert.equal(r.counters.greedyInitialVjps,1);assert.equal(r.counters.greedyFinalVjps,1);
 r.updateModel(p);await r.run([zeros(8)]);assert.equal(g.buffers.length,5);assert.equal(g.readbacks,2);assert.equal(g.unmaps,2);assert.equal(r.counters.pipelineCreates,5);assert.equal(r.counters.modelUploads,2);
 r.close();r.close();assert.equal(g.destroyed,5);await assert.rejects(r.run([zeros(8)]),why("closed"));
});
test("capacity and device limits refused before allocation",()=>{
 const g=mock(),p=prepare(model());assert.throws(()=>new Resident(g.device,p,513),why("resource_limit"));assert.throws(()=>new Resident(g.device,p,64,0),why("resource_limit"));
 g.device.limits.maxStorageBuffersPerShaderStage=3;assert.throws(()=>new Resident(g.device,p,64),why("resource_limit"));assert.equal(g.buffers.length,0);
});
test("cancel during init and recovery new device",async()=>{
 const g=mock(),r=new Resident(g.device,prepare(model()),64),c=new AbortController();g.holdInit();const p=r.init(c.signal);c.abort();await assert.rejects(p,why("cancelled"));assert.equal(g.destroyed,5);assert.equal(r.isClosed,true);
 const h=mock(),fresh=new Resident(h.device,prepare(model()),64);await fresh.init();await fresh.run([zeros(8)]);fresh.close();assert.equal(h.destroyed,5);
});
for(const reason of ["cancelled","timeout","closed","device_lost"] as const)test("reject pending map: "+reason,async()=>{
 const g=mock(),r=new Resident(g.device,prepare(model()),64),c=new AbortController();await r.init();g.hold();
 const p=r.run([zeros(6)],"greedy",c.signal,reason==="timeout"?5:30000);
 if(reason==="cancelled")c.abort();else if(reason==="closed")r.close();else if(reason==="device_lost")g.lose();
 await assert.rejects(p,why(reason));assert.equal(g.destroyed,5);assert.equal(g.readbacks,0);assert.equal(r.counters.readbacks,0);
});
test("invalid readback cannot publish output; cleanup",async()=>{
 const g=mock(),r=new Resident(g.device,prepare(model()),64);await r.init();g.invalid();
 await assert.rejects(r.run([zeros(8)]),why("invalid_readback"));assert.equal(r.counters.readbacks,0);assert.equal(g.unmaps,1);assert.equal(g.destroyed,5);
});
test("non-worker cannot open private Python session",async()=>{
 const registry=new PyProxyRegistry();
 await assert.rejects(openPrivateRVI({} as PyodideInterfaceLike,registry,{}, {capacity:64,maxBytes:64*1024**2}),why("unsupported_profile"));assert.equal(registry.activeProxies,0);
});
test("finite corrupted all_vjp command cannot pass the canary",async()=>{const g=mock(),r=new Resident(g.device,prepare(model()),64);await r.init();g.corruptCommand();await assert.rejects(r.run([zeros(8)]),why("invalid_readback"));assert.equal(r.counters.readbacks,0);assert.equal(g.destroyed,5);});
test("Python None decoded as undefined retains explicit null checkpoint fields",()=>{
 const value={raw:{cost:undefined},typed:{cost:undefined},checkpoint:{targets:undefined},rows:[new Float32Array([.25,0]),undefined]};
 assert.deepEqual(copyRVIValue(value,true),{raw:{cost:null},typed:{cost:null},checkpoint:{targets:null},rows:[[.25,0],null]});
 assert.throws(()=>copyRVIValue({cost:NaN},true),why("unsupported_profile"));
 assert.throws(()=>copyRVIValue(value),why("unsupported_profile"));
});
