import test from "node:test";
import assert from "node:assert/strict";
import {ACTOR_R_PARAMS as P,ACTOR_R_ROWS as N,ACTOR_R_LAYOUT as L,ResidentActorR,actorRReservation,prepareActorRShaders,type ActorRInputs} from "../../../web/worker/optimal_webgpu_actor_r.ts";
import {RVIError,type Device} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
const reason=(x:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===x;
function inputs(rows=N):ActorRInputs{
 return {rows,states:new Float32Array(6*rows),actions:new Float32Array(2*rows),scores:new Float32Array(rows).fill(.25),
  params:new Float32Array(P),moments:new Float32Array(P).fill(.1),variances:new Float32Array(P).fill(.2),clock:4,criticHash:"a".repeat(64),teacherHash:"b".repeat(64)};
}
const perm=(n:number)=>Uint32Array.from({length:n},(_,i)=>n-i-1);
type Mem={data:ArrayBuffer;destroy:()=>void;mapAsync:()=>Promise<void>;getMappedRange:(o:number,n:number)=>ArrayBuffer;unmap:()=>void};
const u=(b:Mem)=>new Uint32Array(b.data),f=(b:Mem)=>new Float32Array(b.data);
// Lifecycle/ABI double only (not shader execution and not a numerical oracle).
function mock({nonzero=false,invalid=false,corruptAudit=false,allocationFailure=Infinity,compilationFailure=false}:{
 nonzero?:boolean;invalid?:boolean;corruptAudit?:boolean;allocationFailure?:number;compilationFailure?:boolean;
}={}){
 const events:string[]=[],buffers:Mem[]=[],sizes:number[]=[];let destroyed=0,maps=0,unmaps=0;let lose!:()=>void;
 let mapMode:"normal"|"pending"|"reject"|"throw"="normal",failMapAt=1;
 const lost=new Promise<void>(resolve=>{lose=resolve;});
 const device={
  limits:{maxBufferSize:64*1024**2,maxStorageBufferBindingSize:64*1024**2,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},lost,
  queue:{writeBuffer:(b:Mem,o:number,a:ArrayBufferView)=>{events.push("write");new Uint8Array(b.data,o,a.byteLength).set(new Uint8Array(a.buffer,a.byteOffset,a.byteLength));},
   submit:(c:(()=>void)[][])=>{events.push("submit");c.flat().forEach(fn=>fn());}},
  createBuffer:({size}:{size:number})=>{
   if(buffers.length===allocationFailure)throw Error("reproducible allocation failure");
   const b:Mem={data:new ArrayBuffer(size),destroy:()=>{destroyed++;},mapAsync:()=>{maps++;events.push("map");if(maps===failMapAt){if(mapMode==="throw")throw Error("native map throw");if(mapMode==="reject")return Promise.reject(Error("native map reject"));if(mapMode==="pending")return new Promise<void>(()=>{});}return Promise.resolve();},
    getMappedRange:(o,n)=>b.data.slice(o,o+n),unmap:()=>{unmaps++;}};
   buffers.push(b);sizes.push(size);return b;
  },
  createShaderModule:()=>({getCompilationInfo:async()=>({messages:compilationFailure?[{type:"error"}]:[]})}),
  createBindGroupLayout:()=>({}),createPipelineLayout:()=>({}),
  createBindGroup:({entries}:{entries:{resource:{buffer:Mem}}[]})=>entries.map(e=>e.resource.buffer),
  createComputePipelineAsync:async({compute}:{compute:{entryPoint:string}})=>compute.entryPoint,
  createCommandEncoder:()=>{
   const actions:(()=>void)[]=[];
   return {beginComputePass:()=>{let name="",bound:Mem[]=[];return {setPipeline:(x:string)=>{name=x;},setBindGroup:(_i:number,g:Mem[])=>{bound=g;},dispatchWorkgroups:()=>{const op=name,b=bound;
    actions.push(()=>{events.push(op);
     if(op==="actor_audit_pre"){const p=u(b[1]),a=u(b[2]),i=p[0]*L.rowAuditWords+p[5]*L.batchAuditWords;a[i]=p[2];a.set(u(b[0]),i+8);}
     else if(op==="actor_forward_vjp"){
      const p=u(b[5]),len=Math.min(64,p[0]-p[1]);if(b[6]){
       const a=u(b[6]),af=f(b[6]),order=u(b[1]),data=f(b[0]);
       for(let j=0;j<len;j++){const pos=p[1]+j,k=L.rowAuditWords*pos,row=order[pos];a[k]=row;af[k+7]=data[9*row+8];}
      }
     }
     else if(op==="actor_reduce"){const p=u(b[2]);f(b[1]).fill(0);if(nonzero){p[12]=1;f(b[1])[0]=.01;}}
     else if(op==="actor_decide"){const p=u(b[2]),pf=f(b[2]),len=Math.min(64,p[0]-p[1]);pf[10]=0;p[11]+=28*len;
      if(p[12]===1){p[2]++;pf[14]=.01;pf[9]+=.01*len/p[0];}if(invalid)p[4]=4;}
     else if(op==="actor_adam"&&u(b[3])[12]===1)f(b[0])[0]+=.01;
     else if(op==="actor_audit_post"){
      const p=u(b[2]),a=u(b[3]),i=p[0]*L.rowAuditWords+p[5]*L.batchAuditWords;
      a[i+1]=p[2];a[i+2]=Math.min(64,p[0]-p[1]);a[i+3]=p[1];a[i+4]=p[12];a[i+5]=p[13];a[i+6]=p[14];a[i+7]=p[4];a.set(u(b[0]),i+8+3*P);a.set(u(b[1]),i+8+6*P);
      if(corruptAudit)a[i+3]++;
     }
     else if(op==="actor_advance"){const p=u(b[0]);p[1]+=Math.min(64,p[0]-p[1]);p[5]++;p[p[12]===1?6:7]++;p[12]=0;}
     else if(op==="actor_pack"){const a=u(b[3]);a.set(u(b[0]));a.set(u(b[1]),3*P);a.set(u(b[2]),4*P);}
    });},end:()=>{}};},
    copyBufferToBuffer:(a:Mem,ao:number,b:Mem,bo:number,n:number)=>actions.push(()=>{events.push("copy");new Uint8Array(b.data,bo,n).set(new Uint8Array(a.data,ao,n));}),finish:()=>actions};
  },destroy:()=>{},
 };
 return {device:device as unknown as Device,events,buffers,sizes,get destroyed(){return destroyed;},get maps(){return maps;},get unmaps(){return unmaps;},lose,mapMode:(v:typeof mapMode,at=1)=>{mapMode=v;failMapAt=at;}};
}
test("R-only topology and exact private reservation inventory",()=>{
 const lean=actorRReservation(N),audit=actorRReservation(N,true);
 assert.equal(lean.buffers.length,10);assert.equal(audit.buffers.length,12);assert.equal(audit.auditWords,N*36+24*(7*P+8));
 assert.equal(lean.totalBytes,6*lean.deviceBytes+2*1024**2);assert.equal(audit.totalBytes,6*audit.deviceBytes+2*1024**2);
 assert.equal(P,338);assert.equal(L.packWords,1368);
 const s=prepareActorRShaders();assert.equal(Object.keys(s).length,6);assert.ok(s.actor_forward_vjp.includes("2.*err/f32(n*2u)")&&s.actor_forward_vjp.includes("tanh(raw)")&&s.actor_forward_vjp.includes("z[k]>0."));
 assert.ok(s.actor_adam.includes("if(flag==0u){return;}")&&s.actor_decide.includes("flag==select(0u,1u,actual_nonzero)")&&s.actor_decide.includes("flag<=1u")&&s.actor_advance.includes("flag>1u"));assert.equal(Object.keys(prepareActorRShaders(true)).length,8);
});
test("invalid dimensions, unsealed-looking provenance and cap-minus-one refuse before allocation",()=>{
 const g=mock(),cap=actorRReservation(N).totalBytes;
 assert.throws(()=>new ResidentActorR(g.device,inputs(),{maxBytes:cap-1}),reason("resource_limit"));
 assert.throws(()=>new ResidentActorR(g.device,inputs(),{maxBytes:actorRReservation(N,true).totalBytes-1,audit:true}),reason("resource_limit"));
 assert.throws(()=>new ResidentActorR(g.device,{...inputs(),criticHash:"wrong"},{maxBytes:cap}),reason("unsupported_profile"));
 assert.throws(()=>new ResidentActorR(g.device,{...inputs(),actions:new Float32Array(2)},{maxBytes:cap}),reason("unsupported_profile"));
 assert.throws(()=>new ResidentActorR(g.device,{...inputs(),variances:new Float32Array(P).fill(-1)},{maxBytes:cap}),reason("unsupported_profile"));
 g.device.limits.maxStorageBuffersPerShaderStage=5;
 assert.throws(()=>new ResidentActorR(g.device,inputs(),{maxBytes:cap}),reason("resource_limit"));assert.equal(g.buffers.length,0);
});
test("lean epoch exact roster, tail62, immutable teacher, no per-batch map",async()=>{
 const g=mock({nonzero:true}),src={...inputs(),clock:0},cap=actorRReservation(N).totalBytes;
 const a=new ResidentActorR(g.device,src,{maxBytes:cap});await a.init();
 src.states.fill(1);src.scores.fill(1);const r=await a.trainEpoch(perm(N));
 assert.equal(r.clock,24);assert.equal(r.epoch,1);assert.equal(r.batches,24);assert.equal(r.updates,24);assert.equal(r.skipped,0);
 assert.equal(a.counters.teacherUploads,1);assert.equal(a.counters.writes,5);assert.equal(a.counters.maps,1);assert.equal(a.counters.submits,1);assert.equal(a.counters.dispatches,121);assert.equal(a.counters.copies,1);assert.equal(a.counters.pipelineCreates,6);
 assert.equal(new Float32Array(g.buffers[0].data)[8],.25);
 assert.equal(g.events.filter(x=>x==="actor_forward_vjp").length,24);assert.equal(g.events[g.events.length-1],"map");
 r.params.fill(99);const second=await a.trainEpoch(perm(N));assert.equal(second.clock,48);assert.equal(second.epoch,2);assert.ok(second.params[0]<1);assert.equal(a.counters.teacherUploads,1);assert.equal(g.maps,2);
 await assert.rejects(a.trainEpoch(perm(N)),reason("unsupported_profile"));assert.equal(g.maps,2);
 a.close();a.close();assert.equal(g.destroyed,g.buffers.length);assert.equal(g.maps,g.unmaps);
});
test("all-zero skip preserves old nonzero moments, short 63 tail and still maps one boundary",async()=>{
 const g=mock(),src=inputs(63),a=new ResidentActorR(g.device,src,{maxBytes:actorRReservation(63).totalBytes});await a.init();const r=await a.trainEpoch(perm(63));
 assert.equal(r.clock,4);assert.equal(r.skipped,1);assert.equal(r.updates,0);assert.deepEqual(r.moments,src.moments);assert.deepEqual(r.variances,src.variances);assert.deepEqual(r.params,src.params);a.close();
});
test("audit produces complete bounded two-map witness and exact pass roster",async()=>{
 const g=mock({nonzero:true}),src=inputs(),a=new ResidentActorR(g.device,src,{maxBytes:actorRReservation(N,true).totalBytes,audit:true});await a.init();
 const r=await a.trainEpoch(perm(N));assert.equal(r.audit?.length,actorRReservation(N,true).auditWords);
 assert.equal(a.counters.dispatches,169);assert.equal(a.counters.pipelineCreates,8);assert.equal(a.counters.submits,2);assert.equal(g.maps,2);assert.equal(a.counters.auditReads,1);
 a.close();assert.equal(g.destroyed,12);assert.equal(g.maps,g.unmaps);
});
test("malformed order refuses without modifying network or losing ability to retry",async()=>{
 const g=mock(),a=new ResidentActorR(g.device,inputs(2),{maxBytes:actorRReservation(2).totalBytes});await a.init();
 await assert.rejects(a.trainEpoch(Uint32Array.of(1,1)),reason("unsupported_profile"));assert.equal(g.maps,0);assert.equal(a.counters.submits,0);
 await a.trainEpoch(Uint32Array.of(1,0));a.close();
});
test("GPU sticky error suppresses checkpoint publication and destroys inventory",async()=>{
 const g=mock({invalid:true}),a=new ResidentActorR(g.device,inputs(1),{maxBytes:actorRReservation(1).totalBytes});await a.init();
 await assert.rejects(a.trainEpoch(Uint32Array.of(0)),reason("invalid_readback"));assert.equal(a.counters.epochs,0);assert.equal(a.counters.checkpointReads,0);assert.equal(g.destroyed,10);
});
test("invalid audit suppresses even otherwise well-formed checkpoint",async()=>{
 const g=mock({corruptAudit:true}),a=new ResidentActorR(g.device,inputs(1),{maxBytes:actorRReservation(1,true).totalBytes,audit:true});await a.init();
 await assert.rejects(a.trainEpoch(Uint32Array.of(0)),reason("invalid_readback"));assert.equal(a.counters.epochs,0);assert.equal(a.counters.auditReads,0);assert.equal(g.destroyed,12);
});
test("constructor partial allocation and compilation failures release buffers",async()=>{
 const g=mock({allocationFailure:3});
 assert.throws(()=>new ResidentActorR(g.device,inputs(1),{maxBytes:actorRReservation(1).totalBytes}),reason("compute_failed"));assert.equal(g.destroyed,3);
 const h=mock({compilationFailure:true}),a=new ResidentActorR(h.device,inputs(1),{maxBytes:actorRReservation(1).totalBytes});await assert.rejects(a.init(),reason("compute_failed"));assert.equal(h.destroyed,10);
});
test("abort at a committed boundary closes and leaves checkpoint untouched",async()=>{
 const ctl=new AbortController(),g=mock(),a=new ResidentActorR(g.device,inputs(1),{maxBytes:actorRReservation(1).totalBytes,signal:ctl.signal});await a.init();
 const r=await a.trainEpoch(Uint32Array.of(0));ctl.abort();
 await assert.rejects(a.trainEpoch(Uint32Array.of(0)),reason("cancelled"));assert.equal(a.counters.epochs,1);assert.equal(r.clock,4);assert.equal(g.destroyed,10);
});
test("cancel while audit map pending suppresses entire epoch and closes",async()=>{
 const ctl=new AbortController(),g=mock(),a=new ResidentActorR(g.device,inputs(1),{maxBytes:actorRReservation(1,true).totalBytes,audit:true,signal:ctl.signal});await a.init();
 g.mapMode("pending",2);const pending=a.trainEpoch(Uint32Array.of(0));const timer=setTimeout(()=>ctl.abort(),3);
 try{await assert.rejects(pending,reason("cancelled"));}finally{clearTimeout(timer);}
 assert.equal(a.counters.epochs,0);assert.equal(a.counters.checkpointReads,0);assert.equal(g.destroyed,12);
});
test("native rejection then actual lost event is classified as device_lost",async()=>{
 const g=mock(),a=new ResidentActorR(g.device,inputs(1),{maxBytes:actorRReservation(1).totalBytes,timeoutMs:100});await a.init();
 g.mapMode("reject");const pending=a.trainEpoch(Uint32Array.of(0));const timer=setTimeout(()=>g.lose(),3);
 try{await assert.rejects(pending,reason("device_lost"));}finally{clearTimeout(timer);}
 assert.equal(a.counters.epochs,0);assert.equal(g.destroyed,10);
});
for(const [mode,expected] of [["pending","timeout"],["reject","compute_failed"],["throw","compute_failed"]] as const)test("native map "+mode+" fails closed as "+expected,async()=>{
 const g=mock(),a=new ResidentActorR(g.device,inputs(1),{maxBytes:actorRReservation(1).totalBytes,timeoutMs:20});await a.init();g.mapMode(mode);
 await assert.rejects(a.trainEpoch(Uint32Array.of(0)),reason(expected));assert.equal(a.counters.epochs,0);assert.equal(g.destroyed,10);
});
