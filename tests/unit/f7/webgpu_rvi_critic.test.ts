import test from "node:test";
import assert from "node:assert/strict";
import {Resident,prepare,RVIError,type Device,type Model} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {ResidentCritic,prepareRVITrainingShaders,RVI_N,RVI_V,RVI_S,RVI_P,RVI_C,RVI_B} from "../../../web/worker/optimal_webgpu_rvi_train.ts";
const zeros=(n:number)=>Array(n).fill(0) as number[];
const P=RVI_P,S=RVI_S,N=RVI_N,C=RVI_C,B=RVI_B;
const reason=(x:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===x;
function model():Model{return {ir:{nodes:[{opcode:0,a:-1,b:-1,c:0}],outputs:zeros(6),symbols:Array.from({length:8},(_,i)=>"s"+i)},dt:.18,substeps:1,params:[Array.from({length:6},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(1),),zeros(1)],state_lower:Array(6).fill(-1),state_upper:Array(6).fill(1),target_lower:Array(6).fill(-.2),target_upper:Array(6).fill(.2),center:zeros(6),scale:Array(6).fill(1),action_lower:[-1,-1],action_upper:[1,1]};}
function plan(){const a:[string,number][]=[["greedy_input",4+32*C],["model",4*367],["greedy_output",112*C],["greedy_staging",112*C],["greedy_scratch",180*C],["splits",6*S*4],["teacher_current",28*S*4],["teacher_previous",28*S*4],["active_indices",N*4],["permutation",N*4],["network_state",8*P*4],["regression_gradients",B*P*4],["regression_reduction",P*4],["progress",256],["checkpoint_staging",4*(3*P+4*S)+4096]];return {capacity:C,graph_nodes:1,total_bytes:24*1024**2,profile_cap:64*1024**2,requested_cap:64*1024**2,gpu_buffers:a};}
type Mem={data:ArrayBuffer;destroy:()=>void;mapAsync:()=>Promise<void>;getMappedRange:(o:number,n:number)=>ArrayBuffer;unmap:()=>void};
function mock(){
 const events:string[]=[],buffers:Mem[]=[];let destroyed=0,maps=0,unmaps=0,selected=0,invalid=false;let mapMode:"normal"|"reject"|"throw"|"pending"="normal",lose!:()=>void;
 const lost=new Promise<void>(resolve=>{lose=resolve;});
 const device={
  limits:{maxBufferSize:64*1024**2,maxStorageBufferBindingSize:64*1024**2,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},lost,
  queue:{writeBuffer:(b:Mem,o:number,a:ArrayBufferView)=>{events.push("write");new Uint8Array(b.data,o,a.byteLength).set(new Uint8Array(a.buffer,a.byteOffset,a.byteLength));},submit:(commands:(()=>void)[][])=>{events.push("submit");commands.flat().forEach(fn=>fn());}},
  createBuffer:({size}:{size:number})=>{const b:Mem={data:new ArrayBuffer(size),destroy:()=>{destroyed++;},mapAsync:()=>{maps++;events.push("map");if(mapMode==="throw")throw new DOMException("native synchronous map error","OperationError");if(mapMode==="reject")return Promise.reject(new DOMException("native map rejected","AbortError"));if(mapMode==="pending")return new Promise<void>(()=>{});return Promise.resolve();},getMappedRange:(o,n)=>b.data.slice(o,o+n),unmap:()=>{unmaps++;}};buffers.push(b);return b;},
  createShaderModule:()=>({getCompilationInfo:async()=>({messages:[]})}),createBindGroupLayout:()=>({}),createPipelineLayout:()=>({}),
  createBindGroup:({entries}:{entries:{resource:{buffer:Mem}}[]})=>entries.map(e=>e.resource.buffer),
  createComputePipelineAsync:async({compute}:{compute:{entryPoint:string}})=>compute.entryPoint,
  createCommandEncoder:()=>{const actions:(()=>void)[]=[];return {beginComputePass:()=>{let name="",bound:Mem[]=[];return {setPipeline:(x:string)=>{name=x;},setBindGroup:(_i:number,group:Mem[])=>{bound=group;},dispatchWorkgroups:()=>{actions.push(()=>{
   events.push(name);
   // Lifecycle double only: no numerical shader emulation/qualification.
   if(name==="selected_vjp"&&++selected%2===0){const x=new Float32Array(bound[0].data),o=new Float32Array(bound[2].data),n=x[0];for(let i=0;i<n;i++){o.fill(0,i*24,i*24+24);o[i*24]=.25;o[i*24+1]=1;o[i*24+3]=1;for(let j=0;j<6;j++)o[i*24+4+j]=x[1+i*6+j];o.set([5,0,1,1],24*n+4*i);}}
   else if(name==="scan"){const pr=new Uint32Array(bound[3].data),n=pr[0],a=new Uint32Array(bound[2].data);pr[8]=Math.min(N,n);pr[9]=Math.max(0,n-N);pr[10]=0;pr[11]=invalid?1:0;pr[12]=5*n;pr[13]=0;pr[14]=n;pr[15]=n;for(let i=0;i<pr[8];i++)a[i]=i;}
   else if(name==="adam"){const pr=new Uint32Array(bound[3].data),net=new Float32Array(bound[0].data);pr[16]++;net[0]+=.01;new Float32Array(bound[3].data)[17]=.125;}
   else if(name==="pack"){const net=new Float32Array(bound[0].data),teacher=new Float32Array(bound[1].data),pr=new Uint32Array(bound[3].data),u=new Uint32Array(bound[2].data),f=new Float32Array(bound[2].data);f.set(net.subarray(0,3*P));for(let i=0;i<S;i++){f[3*P+i]=teacher[i*24];u[3*P+S+i]=teacher[i*24+1];}u[3*P+2*S]=pr[6];}
  });},end:()=>{}};},copyBufferToBuffer:(a:Mem,ao:number,b:Mem,bo:number,n:number)=>actions.push(()=>{events.push("copy");new Uint8Array(b.data,bo,n).set(new Uint8Array(a.data,ao,n));}),finish:()=>actions};},
  destroy:()=>{},
 };
 return {device:device as unknown as Device,buffers,events,get destroyed(){return destroyed;},get maps(){return maps;},get unmaps(){return unmaps;},invalid:()=>{invalid=true;},mapMode:(mode:typeof mapMode)=>{mapMode=mode;},lose};
}
async function setup(signal?:AbortSignal,timeoutMs=30000){
 const g=mock(),p=prepare(model()),kernel=new Resident(g.device,p,C,32*1024**2);await kernel.init();
 const trainer=new ResidentCritic(g.device,kernel,plan(),Array.from({length:S},()=>zeros(6)),{params:zeros(P),moments:zeros(P),variances:zeros(P)},signal,timeoutMs);
 await trainer.init();return {g,kernel,trainer};
}
test("training shader topology and exact fixed roster constants",()=>{
 const s=prepareRVITrainingShaders(79);assert.ok(s.regression.includes("model[103u+i]"));assert.ok(s.regression.includes("model[109u+i]"));assert.ok(s.adam.includes("for(var j=0u;j<count;j++)"));assert.equal(RVI_V,96);assert.equal(RVI_N,1536);assert.equal(RVI_C,256);
});
test("resident teacher no readback per chunk, reduced progress only, full complete checkpoint",async()=>{
 const {g,kernel,trainer}=await setup();try{
  await trainer.beginTeacher();
  for(let i=0;i<N;i+=C)await trainer.teacherChunk(i,C);
  await trainer.teacherChunk(N,RVI_V);assert.equal(g.maps,0);
  const counts=await trainer.progress(true);assert.equal(counts.active,N);assert.equal(counts.validation,RVI_V);assert.equal(g.maps,1);
  assert.equal(trainer.counters.teacherDispatches,42);assert.equal(trainer.counters.teacherChunks,7);
  trainer.setPermutation(Array.from({length:N},(_,i)=>i));
  for(let i=0;i<N;i+=B)await trainer.minibatch(i,B);
  assert.equal(g.maps,1);const p=await trainer.progress(false);assert.equal(p.batches,24);
  const cp=await trainer.checkpoint();assert.equal(cp.clock,24);assert.equal(cp.scores.length,S);assert.ok(cp.mask.every(x=>x===1));assert.equal(trainer.counters.checkpointReads,1);
  await trainer.retainTeacher();const snapshot=await trainer.teacherSnapshot(S);assert.equal(snapshot.length,28*S);assert.ok(snapshot[0]===.25);
  assert.equal(trainer.counters.diagnosticReads,7);assert.equal(g.maps,g.unmaps);
 }finally{trainer.close();kernel.close();}
 assert.equal(g.destroyed,g.buffers.length);
});
test("binding refusal occurs before allocating trainer inventory",async()=>{
 const g=mock(),k=new Resident(g.device,prepare(model()),C);await k.init();g.device.limits.maxStorageBuffersPerShaderStage=7;
 assert.throws(()=>new ResidentCritic(g.device,k,plan(),Array.from({length:S},()=>zeros(6)),{params:zeros(P),moments:zeros(P),variances:zeros(P)}),reason("resource_limit"));assert.equal(g.buffers.length,5);g.device.limits.maxStorageBuffersPerShaderStage=8;g.device.limits.maxComputeWorkgroupsPerDimension=66;
 assert.throws(()=>new ResidentCritic(g.device,k,plan(),Array.from({length:S},()=>zeros(6)),{params:zeros(P),moments:zeros(P),variances:zeros(P)}),reason("resource_limit"));assert.equal(g.buffers.length,5);g.device.limits.maxComputeWorkgroupsPerDimension=65535;
 assert.throws(()=>new ResidentCritic(g.device,k,plan(),Array.from({length:S},()=>zeros(6)),{params:zeros(P),moments:zeros(P),variances:zeros(P)},undefined,30001),reason("timeout"));assert.equal(g.buffers.length,5);k.close();
});
test("cancellation between teacher chunks cannot submit further work",async()=>{
 const ctl=new AbortController(),{trainer,kernel,g}=await setup(ctl.signal);await trainer.beginTeacher();await trainer.teacherChunk(0,C);const n=trainer.counters.submits;ctl.abort();
 await assert.rejects(trainer.teacherChunk(C,C),reason("cancelled"));assert.equal(trainer.counters.submits,n);assert.equal(g.maps,0);trainer.close();kernel.close();assert.equal(g.destroyed,g.buffers.length);
});
test("GPU progress error refuses checkpoint publication",async()=>{
 const {trainer,kernel,g}=await setup();await trainer.beginTeacher();await trainer.teacherChunk(0,C);g.invalid();
 await assert.rejects(trainer.progress(true),reason("invalid_readback"));assert.equal(trainer.counters.checkpointReads,0);trainer.close();kernel.close();assert.equal(g.destroyed,g.buffers.length);
});
test("isolated diagnostic uses same regression/adam pipelines",async()=>{
 const {trainer,kernel,g}=await setup();try{const r=await trainer.diagnose([.25,.5],[17,4]);assert.equal(r.clock,1);assert.equal(r.gradient.length,P);assert.equal(r.params.length,P);assert.equal(r.loss,.125);assert.ok(g.events.includes("regression")&&g.events.includes("adam"));assert.equal(trainer.counters.minibatches,1);assert.equal(trainer.counters.teacherChunks,0);assert.equal(trainer.counters.diagnosticReads,2);}finally{trainer.close();kernel.close();}assert.equal(g.destroyed,g.buffers.length);
});

// These lifecycle doubles reproduce actual promise ordering, not GPU science.
test("native map rejection before the confirmed lost promise refuses atomic checkpoint as device_lost",async()=>{
 const {g,kernel,trainer}=await setup(undefined,100);
 try{
  await trainer.beginTeacher();for(let i=0;i<N;i+=C)await trainer.teacherChunk(i,C);
  await trainer.teacherChunk(N,RVI_V);await trainer.progress(true);
  trainer.setPermutation(Array.from({length:N},(_,i)=>i));
  for(let i=0;i<N;i+=B)await trainer.minibatch(i,B);
  await trainer.progress(false);g.mapMode("reject");
  const p=trainer.checkpoint();const timer=setTimeout(()=>g.lose(),5);
  try{await assert.rejects(p,reason("device_lost"));}finally{clearTimeout(timer);}
  assert.equal(trainer.counters.checkpointReads,0);assert.equal(trainer.counters.teacherRetentions,0);
 }finally{trainer.close();kernel.close();}
 assert.equal(g.destroyed,g.buffers.length);assert.equal(g.unmaps,2);
});
for(const [mode,expect] of [["throw","compute_failed"],["reject","compute_failed"],["pending","timeout"]] as const)test("ordinary native map "+mode+" without lost notification remains "+expect,async()=>{
 const {g,kernel,trainer}=await setup(undefined,20);
 try{await trainer.beginTeacher();await trainer.teacherChunk(0,C);g.mapMode(mode);
  await assert.rejects(trainer.progress(true),reason(expect));
  assert.equal(trainer.counters.progressPackets,0);assert.equal(trainer.counters.maps,0);
 }finally{trainer.close();kernel.close();}
 assert.equal(g.destroyed,g.buffers.length);assert.equal(g.unmaps,0);
});
test("cancel while classifying native map rejection remains cancelled without waiting for loss",async()=>{
 const ctl=new AbortController(),{g,kernel,trainer}=await setup(ctl.signal,100);
 try{await trainer.beginTeacher();await trainer.teacherChunk(0,C);g.mapMode("reject");
  const p=trainer.progress(true);const timer=setTimeout(()=>ctl.abort(),5);
  try{await assert.rejects(p,reason("cancelled"));}finally{clearTimeout(timer);}
  assert.equal(trainer.counters.progressPackets,0);
 }finally{trainer.close();kernel.close();}
 assert.equal(g.destroyed,g.buffers.length);assert.equal(g.unmaps,0);
});

test("close during classification interrupts pending native loss observation as closed",async()=>{
 const {g,kernel,trainer}=await setup(undefined,100);
 try{await trainer.beginTeacher();await trainer.teacherChunk(0,C);g.mapMode("reject");
  const p=trainer.progress(true);const timer=setTimeout(()=>kernel.close(),5);
  try{await assert.rejects(p,reason("closed"));}finally{clearTimeout(timer);}
  assert.equal(trainer.counters.progressPackets,0);
 }finally{trainer.close();kernel.close();}
 assert.equal(g.destroyed,g.buffers.length);assert.equal(g.unmaps,0);
});
