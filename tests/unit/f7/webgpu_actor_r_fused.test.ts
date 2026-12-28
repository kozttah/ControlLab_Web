import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {ResidentTeacherHandoff,prepareRVAHandoffShaders,COMPOSE_LAYOUT as L,COMPOSE_STATUS,COMPOSE_RESERVATION as R,type NativeTeacherTransfer} from "../../../web/worker/optimal_webgpu_rva_actor_handoff.ts";
import {ResidentActorR,ACTOR_R_LAYOUT as AL,prepareActorRShaders,ACTOR_R_PARAMS as P} from "../../../web/worker/optimal_webgpu_actor_r.ts";
import {trainPrivateRVACompose} from "../../../web/worker/optimal_webgpu_rva_actor_session.ts";
import {SelectiveTrainingResident,type FinalTeacherLease,type Progress} from "../../../web/worker/optimal_webgpu_rvi_selective_train.ts";
import {PrivateRVTSession} from "../../../web/worker/optimal_webgpu_rvi_selective_train_session.ts";
import {RVIError,type Device,type Buffer as GPUBufferLike} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {PyProxyRegistry} from "../../../web/worker/pyproxy_guard.ts";
import type {PyodideInterfaceLike} from "../../../web/worker/pyodide_worker.ts";

const reason=(x:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===x;
const sha=(x:Uint8Array|string)=>createHash("sha256").update(x).digest("hex");
const N=1536;let A=1534;const K=90,PC=323;
let progress:Progress={processed:N,active:A,validation:0,unchanged:false,error:0,initial:7680,descent:3102,initialVjp:A,finalVjp:A,batches:0,updates:40,clock:960,loss:0,noProposal:2,terminal:500,unguarded:1029,resolved:5,unresolved:0,disagreement:0};
type Mem={data:ArrayBuffer;usage:number;destroyCalls:number;destroy:()=>void;mapAsync:()=>Promise<void>;getMappedRange:(o:number,n:number)=>ArrayBuffer;unmap:()=>void};
const u=(b:Mem)=>new Uint32Array(b.data),f=(b:Mem)=>new Float32Array(b.data);
function mem(size:number,usage=140):Mem{
 return {data:new ArrayBuffer(size),usage,destroyCalls:0,destroy(){this.destroyCalls++;},mapAsync:async()=>{},getMappedRange(o,n){return this.data.slice(o,o+n);},unmap(){}};
}
/** Lifecycle/ABI double only. F9 independently runs and observes actual native WGSL. */
function double({allocationFailure=Infinity,compileFailure=false,seed=0,zero=false,invalid=false}:{allocationFailure?:number;compileFailure?:boolean;seed?:number;zero?:boolean;invalid?:boolean}={}){
 const created:Mem[]=[],events:{kind:string;name?:string;buffers?:Mem[];x?:number;dst?:Mem;src?:Mem;offset?:number;bytes?:number}[]=[];
 const bindings=new Map<string,Mem[]>(),groups:Mem[][]=[];
 const source={split:mem(6*1632*4),current:mem(28*1632*4),active:mem(N*4),network:mem((3*PC+64)*4),model:mem((K+366)*4),metadata:mem(400*1632)};
 for(let i=0;i<6;i++){f(source.model)[K+i]=-1;f(source.model)[K+6+i]=1;f(source.model)[K+30+i]=1;}
 for(let i=0;i<2;i++){f(source.model)[K+36+i]=-1;f(source.model)[K+38+i]=1;}
 for(let i=0;i<N;i++){
  f(source.split)[6*i]=i/N;const o=24*i;f(source.current)[o+3]=1;
  if(i>0&&i<=A){u(source.active)[i-1]=i;f(source.current)[o]=.5;f(source.current)[o+1]=1;f(source.current)[o+21]=-.25;f(source.current)[o+22]=.25;}
  else f(source.current)[o]=1;
 }
 let activeLease=true,loss!:()=>void,submitted=0;
 const lost=new Promise<void>(r=>{loss=r;});
 const device={
  limits:{maxBufferSize:96*1024**2,maxStorageBufferBindingSize:96*1024**2,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},lost,
  queue:{writeBuffer:(b:Mem,o:number,a:ArrayBufferView)=>{assert.ok((b.usage&8)!==0);events.push({kind:"write",dst:b,bytes:a.byteLength});new Uint8Array(b.data,o,a.byteLength).set(new Uint8Array(a.buffer,a.byteOffset,a.byteLength));},
   submit:(c:(()=>void)[][])=>{submitted++;events.push({kind:"submit"});c.flat().forEach(fn=>fn());}},
  createBuffer:({size,usage}:{size:number;usage:number})=>{if(created.length===allocationFailure)throw Error("allocation");const b=mem(size,usage);created.push(b);events.push({kind:"new",dst:b,bytes:size});const orig=b.mapAsync;b.mapAsync=async()=>{events.push({kind:"map",src:b});return orig();};return b;},
  createShaderModule:()=>({getCompilationInfo:async()=>({messages:compileFailure?[{type:"error"}]:[]})}),
  createBindGroupLayout:()=>({}),createPipelineLayout:()=>({}),createBindGroup:({entries}:{entries:{resource:{buffer:Mem}}[]})=>{const g=entries.map(e=>e.resource.buffer);groups.push(g);return g;},
  createComputePipelineAsync:async({compute}:{compute:{entryPoint:string}})=>compute.entryPoint,
  createCommandEncoder:()=>{
   const commands:(()=>void)[]=[];
   return {beginComputePass:()=>{let name="",b:Mem[]=[];return {setPipeline:(s:string)=>{name=s;},setBindGroup:(_i:number,group:Mem[])=>{b=group;bindings.set(name,b);},dispatchWorkgroups:(x:number)=>{const op=name,buf=b;commands.push(()=>{
    events.push({kind:"dispatch",name:op,buffers:buf,x});
    if(op==="rva_compact"){
     const [s,c,a,d]=buf.map(u);
     for(let j=0;j<A;j++){const row=a[j],o=24*row,k=9*j;if(row>=N)continue;d.set(s.subarray(6*row,6*row+6),k);d[k+6]=c[o+21];d[k+7]=c[o+22];d[k+8]=c[o];}
    }
    if(op==="rva_validate_source"){
     const [s,c,a,m,n,d,status,w]=buf.map(u);let bad=false,count=0;
     for(let row=0;row<N;row++)if(f(buf[1])[24*row+1]===1){const j=count++,o=24*row,k=9*j;bad=bad||a[j]!==row||!s.subarray(6*row,6*row+6).every((v,i)=>v===d[k+i])||d[k+6]!==c[o+21]||d[k+7]!==c[o+22]||d[k+8]!==c[o];}
     bad=bad||count!==A;for(let i=0;i<PC;i++){w[i]=m[K+43+i];bad=bad||w[i]!==n[i];}
     status.set([N,A,A,PC,3*PC,0,N-A,0]);if(bad)status[5]=4;
    }
    // Structural pack double for clock/epoch boundary tests. Not native math.
    if(op==="actor_audit_pre"){const p=u(buf[1]),a=u(buf[2]),i=p[0]*AL.rowAuditWords+p[5]*AL.batchAuditWords;a[i]=p[2];a.set(u(buf[0]),i+8);}
    if(op==="actor_forward_vjp"&&buf[6]){
     const p=u(buf[5]),len=Math.min(64,p[0]-p[1]),a=u(buf[6]),af=f(buf[6]),order=u(buf[1]),data=f(buf[0]);
     for(let j=0;j<len;j++){const pos=p[1]+j,k=AL.rowAuditWords*pos,row=order[pos];a[k]=row;af[k+7]=data[9*row+8];}
    }
    if(op==="actor_fused_step"){
     // Synthetic ABI/clock double only; not native arithmetic. The gate
     // independently validates every actual gradient/Adam witness.
     const p=u(buf[5]),pf=f(buf[5]),len=Math.min(64,p[0]-p[1]),net=f(buf[3]),grad=f(buf[1]);
     grad.fill(0);if(!zero){p[12]=1;grad[0]=.01;}
     pf[10]=0;p[11]+=28*len;
     if(!zero){p[2]++;pf[14]=.01;pf[9]+=.01*len/p[0];net[0]+=.01;}
     if(invalid){p[4]=4;return;}
     if(buf[6]){
      const a=u(buf[6]),i=p[0]*AL.rowAuditWords+p[5]*AL.batchAuditWords;
      a[i+1]=p[2];a[i+2]=len;a[i+3]=p[1];a[i+4]=p[12];a[i+5]=p[13];a[i+6]=p[14];a[i+7]=p[4];a.set(u(buf[3]),i+8+3*P);a.set(u(buf[1]),i+8+6*P);
     }
     p[1]+=len;p[5]++;p[zero?7:6]++;p[12]=0;
    }
    if(op==="actor_reduce"){const p=u(buf[2]);f(buf[1]).fill(0);p[12]=1;f(buf[1])[0]=.01;}
    if(op==="actor_decide"){const p=u(buf[2]),pf=f(buf[2]),len=Math.min(64,p[0]-p[1]);pf[10]=0;p[11]+=28*len;p[2]++;pf[14]=.01;pf[9]+=.01*len/p[0];}
    if(op==="actor_adam"&&u(buf[3])[12]===1)f(buf[0])[0]+=.01;
    if(op==="actor_advance"){const p=u(buf[0]);p[1]+=Math.min(64,p[0]-p[1]);p[5]++;p[p[12]===1?6:7]++;p[12]=0;}
    if(op==="actor_pack"){const out=u(buf[3]);out.set(u(buf[0]),0);out.set(u(buf[1]),3*P);out.set(u(buf[2]),4*P);}

   });},end:()=>{}};},copyBufferToBuffer:(src:Mem,ao:number,dst:Mem,bo:number,n:number)=>commands.push(()=>{assert.ok((src.usage&4)!==0&&(dst.usage&8)!==0);events.push({kind:"copy",src,dst,offset:bo,bytes:n});new Uint8Array(dst.data,bo,n).set(new Uint8Array(src.data,ao,n));}),finish:()=>commands};
  },destroy:()=>{},
 };
 const d=device as unknown as Device;
 const lease=Object.freeze({device:d,...source,r80Seed:seed,progress:Object.freeze({...progress,active:A,descent:r80Roster(seed)[1],initialVjp:A,finalVjp:A,noProposal:N-A}),check:()=>{if(!activeLease)throw new RVIError("closed");},wait:<T>(p:Promise<T>)=>p}) as unknown as FinalTeacherLease;
 return {device:d,source,created,events,bindings,groups,lease,expire:()=>{activeLease=false;},loss,get submitted(){return submitted;}};
}
function actorInputs(pre:Uint8Array,seed=0){const L=r80HandoffProfile(seed).layout;
 return {rows:A,params:new Float32Array(P),moments:new Float32Array(P),variances:new Float32Array(P),clock:0,criticHash:sha(pre.subarray(L.modelOffset,L.statusOffset)),teacherHash:sha(pre.subarray(0,L.teacherBytes))};
}

import {r80Roster,R80_TOTAL_MS} from "../../../web/worker/optimal_webgpu_rvi_selective_train.ts";
import {actorR80Reservation,actorRReservation} from "../../../web/worker/optimal_webgpu_actor_r.ts";
import {r80HandoffProfile,prepareR80HandoffShaders} from "../../../web/worker/optimal_webgpu_rva_actor_handoff.ts";
import {createR80Handoff} from "../../../web/worker/optimal_webgpu_rva_r80_handoff.ts";
import {trainPrivateRVAR80} from "../../../web/worker/optimal_webgpu_rva_r80_session.ts";
import {prepareActorRFusedShader} from "../../../web/worker/optimal_webgpu_actor_r_fused.ts";
test("fused WGSL retains exact stock scalar bodies and uniform barriers",()=>{
 for(const audit of [false,true]){
 const stock=prepareActorRShaders(audit),fused=prepareActorRFusedShader(stock,audit);
 const body=(v:string)=>v.slice(v.indexOf("{",v.indexOf("@compute"))+1,v.lastIndexOf("}"));
 for(const k of ["actor_reduce","actor_decide","actor_adam","actor_advance"] as const)assert.ok(fused.includes(body(stock[k])),k);
 if(audit)assert.ok(fused.includes(body(stock.actor_audit_post!)));
 assert.equal((fused.match(/@compute/g)??[]).length,1);
 assert.equal((fused.match(/storageBarrier\(\)/g)??[]).length,audit?4:3);
 assert.match(fused,/@workgroup_size\(64\) fn actor_fused_step/);
 const entry=fused.slice(fused.indexOf("@compute"));
 assert.ok(!entry.includes("return;")&&entry.indexOf("reduce_one")<entry.indexOf("decide_once")&&entry.indexOf("decide_once")<entry.indexOf("adam_one")&&entry.indexOf("adam_one")<entry.indexOf("advance_once"));
 }
});
test("fused private opt-in mocked lean/audit, both row counts and exact roster",async()=>{
 for(const seed of [0,9])for(const audit of [false,true]){
  A=r80Roster(seed)[0];const R=r80HandoffProfile(seed).reservation,g=double({seed}),h=createR80Handoff(g.lease,seed,audit?R.auditBytes:R.leanBytes,audit);
  await h.init();const pre=await h.preseal(),input=actorInputs(pre,seed),ticket=h.transfer(input.criticHash,input.teacherHash);
  const actor=ResidentActorR.fromResidentTeacherR80Fused(seed,g.device,input,{maxBytes:16*1024**2,audit},ticket);await actor.init();
  assert.equal(actor.experimentalFusedR80,true);assert.equal(actor.reservation.totalBytes,actorR80Reservation(seed,audit).totalBytes);
  const order=Uint32Array.from({length:A},(_,i)=>i);
  for(let e=1;e<=2;e++){const r=await actor.trainEpoch(order);assert.equal(r.epoch,e);assert.equal(r.clock,24*e);assert.equal(r.batches,24);}
  assert.equal(actor.counters.dispatches,2*(audit?73:49));assert.equal(actor.counters.pipelineCreates,audit?4:3);assert.equal(actor.counters.maps,audit?4:2);
  assert.equal(actor.counters.submits,audit?4:2);assert.equal(actor.counters.teacherUploads,0);
  assert.equal(g.events.filter(e=>e.kind==="dispatch"&&e.name==="actor_fused_step").length,48);assert.ok(g.events.every(e=>e.kind!=="dispatch"||!["actor_reduce","actor_decide","actor_adam","actor_advance","actor_audit_post"].includes(e.name!)));
  assert.deepEqual(await h.postseal(),pre);actor.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
 }
 A=1534;
});
test("fused mocked zero skip leaves old nonzero moments unchanged; invalid readback closes",async()=>{
 for(const invalid of [false,true]){
  const seed=0;A=r80Roster(seed)[0];const R=r80HandoffProfile(seed).reservation,g=double({seed,zero:true,invalid}),h=createR80Handoff(g.lease,seed,R.leanBytes,false);
  await h.init();const pre=await h.preseal(),input=actorInputs(pre,seed);input.moments.fill(.1);input.variances.fill(.2);
  const ticket=h.transfer(input.criticHash,input.teacherHash),actor=ResidentActorR.fromResidentTeacherR80Fused(seed,g.device,input,{maxBytes:16*1024**2},ticket);await actor.init();
  const order=Uint32Array.from({length:A},(_,i)=>i);
  if(invalid){await assert.rejects(actor.trainEpoch(order),reason("invalid_readback"));assert.equal(actor.counters.epochs,0);}
  else{const r=await actor.trainEpoch(order);assert.equal(r.clock,0);assert.equal(r.skipped,24);assert.deepEqual(r.params,input.params);assert.deepEqual(r.moments,input.moments);assert.deepEqual(r.variances,input.variances);assert.deepEqual(await h.postseal(),pre);}
  actor.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
 }
});

// Experimental fused route: reverse only exact hashed edits to the accepted bytes.
const FusedPins=[{"path":"web/worker/optimal_webgpu_actor_r.ts","oldSHA":"d0d886f27e19fd000df535b611856d07ee6b0e62ab6a0e5bd68a2039403f3efe","revisedSHA":"74256c0913d412caf4ba59a3445c827f430bf30486f3f9cfbf6e03e8deec08b2","edits":[{"start":546,"newLength":76,"newSHA":"33696d6f131cc21b6cd7b57f850d6ecdc29f4ddb73d2fe6057f3f312e98f174b","oldBase64":""},{"start":15161,"newLength":167,"newSHA":"46f55ab93b12dc65a55268e4e3da608ffe97c99754a1f69f85ee9b5c347447a9","oldBase64":"IHByaXZhdGUgcmVhZG9ubHkgbWF4Q2xvY2s6bnVtYmVyO3ByaXZhdGUgcmVhZG9ubHkgbWF4RXBvY2hzOm51bWJlcjtwcml2YXRlIGNsb2NrOm51bWJlcjtwcml2YXRlIGVwb2NoPTA7cHJpdmF0ZSBsYXN0U3RhdGU6VWludDMyQXJyYXk7Cg=="},{"start":15948,"newLength":415,"newSHA":"c0cf120b36e4cf5ae208076ce7ac322cfbe73e4435d2559c1e1e0d616b96d55e","oldBase64":""},{"start":16471,"newLength":155,"newSHA":"b95f486bd6c43fe331fc067abe57efca5504f98dc316bdce55691a49b2ab6ce5","oldBase64":"IGNvbnN0cnVjdG9yKGRldmljZTpEZXZpY2UsaW5wdXRzOkFjdG9yUklucHV0c3xBY3RvclJUcmFuc2ZlcnJlZElucHV0cyxvcHRpb25zOkFjdG9yUk9wdGlvbnMsdHJhbnNmZXI/Ok5hdGl2ZVRlYWNoZXJUcmFuc2ZlcixyODBTZWVkPzpudW1iZXIpewo="},{"start":16788,"newLength":111,"newSHA":"45178e88b2d13f98a2368de928e6374b55562816a5d36c5e6be88471eddd1f5b","oldBase64":""},{"start":22705,"newLength":72,"newSHA":"72fc753e2cd2ef290ee4e61021d0508371f788988a682d822e987b492229d214","oldBase64":"ICAgY29uc3Qgc2hhZGVyPXByZXBhcmVBY3RvclJTaGFkZXJzKHRoaXMuYXVkaXQpOwo="},{"start":23531,"newLength":478,"newSHA":"533615843b532544bdd4fb7005038e0076755d38a0b8c591aca3cfaadc57f77f","oldBase64":""},{"start":29014,"newLength":344,"newSHA":"7294ddb5e7bcb88f5c1c84afcb983b5f89952dd53e0563caec9f40705f190c11","oldBase64":"ICAgIHRoaXMucGFzcyhlLCJhY3Rvcl9mb3J3YXJkX3ZqcCIsMSk7dGhpcy5wYXNzKGUsImFjdG9yX3JlZHVjZSIsTWF0aC5jZWlsKFAvNjQpKTsKICAgIHRoaXMucGFzcyhlLCJhY3Rvcl9kZWNpZGUiLDEpO3RoaXMucGFzcyhlLCJhY3Rvcl9hZGFtIixNYXRoLmNlaWwoUC82NCkpOwogICAgaWYodGhpcy5hdWRpdCl0aGlzLnBhc3MoZSwiYWN0b3JfYXVkaXRfcG9zdCIsTWF0aC5jZWlsKDMqUC82NCkpOwogICAgdGhpcy5wYXNzKGUsImFjdG9yX2FkdmFuY2UiLDEpOwo="}]},{"path":"web/worker/optimal_webgpu_rva_r80_session.ts","oldSHA":"f3db4f33cf825756ad1da313a78dda266b1c8d68d3dcc31d087c93ea6093f3a4","revisedSHA":"d5e19c4727cee35fcf818fe8a9fccf0a17140067f2c566f15bbdbfab10bb4fac","edits":[{"start":7970,"newLength":139,"newSHA":"c39eb3607248dad44b73f15e5c46193f9ef96b81b81a2103699c41dc0ea74f4a","oldBase64":"IGF1ZGl0OmJvb2xlYW47b25Dcml0aWNQcm9ncmVzcz86KHA6UHJvZ3Jlc3MpPT52b2lkO29uQ3JpdGljQm91bmRhcnk/OihwOkJvdW5kYXJ5RXZlbnQpPT52b2lkfFByb21pc2U8dm9pZD47Cg=="},{"start":10408,"newLength":186,"newSHA":"ce080abe24dd98e47d501e86e1d3e1b8745d7e544d181c41305914443d919093","oldBase64":"ICBpZihhY3Rvcil7YWN0b3IuY2xvc2UoKTtjb3VudGVycy5hY3Rvcj17Li4uYWN0b3IuY291bnRlcnMsdGVhY2hlclRyYW5zZmVycmVkOmFjdG9yLnRlYWNoZXJUcmFuc2ZlcnJlZH07YWN0b3I9dW5kZWZpbmVkO30K"},{"start":10693,"newLength":314,"newSHA":"e541998011aa8cdcaf8ddcf9bbe822798420ef645be4efd379f2e501cba2bda1","oldBase64":"ICBsaXZlKCk7ZW5zdXJlKHBsYWluKHJhdykmJnBsYWluKHJhdy50cmFpbmluZykmJlswLDksMTcsNywyMyw0MV0uaW5jbHVkZXMocmF3LnRyYWluaW5nLnNlZWQgYXMgbnVtYmVyKSYmcmF3LnRyYWluaW5nLnVwZGF0ZXM9PT00MCYmcmF3LnByb2ZpbGU9PT0ibW9iaWxlIiYmb3B0LmNhcGFjaXR5PT09MjU2JiZ0eXBlb2Ygb3B0LmF1ZGl0PT09ImJvb2xlYW4iLCJ1bnN1cHBvcnRlZF9wcm9maWxlIik7Cg=="},{"start":15617,"newLength":419,"newSHA":"4ed508461dd39b998a067387a85ec725b373b83954e462928409fe551db7563c","oldBase64":"ICAgYWN0b3I9UmVzaWRlbnRBY3RvclIuZnJvbVJlc2lkZW50VGVhY2hlclI4MChzZWVkLGxlYXNlLmRldmljZSx7cm93czpBLHBhcmFtczppbml0aWFsLnBhcmFtcyxtb21lbnRzOmluaXRpYWwubW9tZW50cyx2YXJpYW5jZXM6aW5pdGlhbC52YXJpYW5jZXMsY2xvY2s6MCxjcml0aWNIYXNoOmlkZW50aXR5LmNyaXRpY19oYXNoIGFzIHN0cmluZyx0ZWFjaGVySGFzaDppZGVudGl0eS50ZWFjaGVyX2hhc2ggYXMgc3RyaW5nfSx7bWF4Qnl0ZXM6QUNUT1JfQ0FQLGF1ZGl0Om9wdC5hdWRpdCxzaWduYWw6b3B0LnNpZ25hbCx0aW1lb3V0TXM6b3B0LnJ1blRpbWVvdXRNcz8/MzAwMDB9LHRyYW5zZmVyKTsK"},{"start":18678,"newLength":377,"newSHA":"5deff7d3af79561f4b003715f6674ef6fe657461872725e762fdbe6caea9a3b2","oldBase64":"ICAgIGlmKG9wdC5vbkFjdG9yQm91bmRhcnkpYXdhaXQgbGVhc2Uud2FpdChQcm9taXNlLnJlc29sdmUob3B0Lm9uQWN0b3JCb3VuZGFyeSh7ZXBvY2gsc3RhZ2VkOmVwb2NoPT09ODAsb3JkZXI6b3JkZXIuc2xpY2UoKSxjaGVja3BvaW50OnNhbml0aXplZChjb21taXR0ZWQpLGFjdG9yU3RhdHVzOnNhbml0aXplZChzdGF0ZSkscGFjazpsYXN0LmJ5dGVzLnNsaWNlKCksLi4uKGxhc3QuYXVkaXQ/e2F1ZGl0Omxhc3QuYXVkaXQuc2xpY2UoKX06e30pLGNvdW50ZXJzOnsuLi5hY3Rvci5jb3VudGVycyx0ZWFjaGVyVHJhbnNmZXJyZWQ6dHJ1ZX19KSkpOwo="}]},{"path":"tests/unit/f7/webgpu_actor_r_session.test.ts","oldSHA":"286361abd0948b18f48c034d5ecfb188d1869ae51b37a7a1ed3c65b9987911b1","revisedSHA":"5ec9d2a4dfe84725ad0f0d64f7266e74a9518e490320d6ac29a53369a06a552c","edits":[{"start":20610,"newLength":40,"newSHA":"a28d940e48cce387ba1917f5ec60ed6ffb960411017a0761fadd2f41de440590","oldBase64":""},{"start":30779,"newLength":2807,"newSHA":"7993dba9629d7401dfbbe775f4f56675f1351a6ad27d207c84e334601461d94c","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r80_session.test.ts","oldSHA":"9fa66c5cccb41381d46e77bade33571a9a2f63015237c96f26609a98f91df1c6","revisedSHA":"9bfa8684c526c9dfbd37dad0aed1dd24f77d4852c0a56c3d89dfc2434dbf6988","edits":[{"start":22951,"newLength":3533,"newSHA":"b83346c9a6665bd2be62b002ccc395b1881b19cfa38c1ad2f9db76bdd57a39b8","oldBase64":"dGVzdCgiUjgwIHNjb3BlZCBlZGl0cyByZXZlcnNlIGV4YWN0bHkgdG8gYWxsIHNpeCBwcmlvciBmdWxsIFNIQSBwaW5zIiwoKT0+e2Zvcihjb25zdCBwIG9mIFI4MFBpbnMpe2NvbnN0IHJhdz1uZXcgVGV4dEVuY29kZXIoKS5lbmNvZGUocmVhZEZpbGVTeW5jKG5ldyBVUkwoIi4uLy4uLy4uLyIrcC5wYXRoLGltcG9ydC5tZXRhLnVybCkucGF0aG5hbWUsInV0ZjgiKSk7cmVzdG9yZVIyKHJhdyxwLnBhdGgpO319KTsK"}]}] as const;
function restoreFused(source:Uint8Array,path:string){
 const pin=FusedPins.find(p=>p.path===path);if(!pin)return source;
 assert.equal(sha(source),pin.revisedSHA,path);
 for(const edit of [...pin.edits].reverse()){
  assert.equal(sha(source.subarray(edit.start,edit.start+edit.newLength)),edit.newSHA,path);
  const previous=Uint8Array.from(atob(edit.oldBase64),c=>c.charCodeAt(0)),restored=new Uint8Array(source.length-edit.newLength+previous.length);
  restored.set(source.subarray(0,edit.start));restored.set(previous,edit.start);
  restored.set(source.subarray(edit.start+edit.newLength),edit.start+previous.length);source=restored;
 }
 assert.equal(sha(source),pin.oldSHA,path);return source;
}
test("fused candidate exact reverse preserves all four accepted source/test SHA pins",()=>{
 for(const p of FusedPins){const raw=new TextEncoder().encode(readFileSync(new URL("../../../"+p.path,import.meta.url).pathname,"utf8"));restoreFused(restoreSetup(raw,p.path),p.path);}
});

// Private setup experiment: reverse only exact hashed edits to accepted bytes.
const SetupPins=[{"path":"tests/unit/f7/webgpu_actor_r_session.test.ts","oldSHA":"5ec9d2a4dfe84725ad0f0d64f7266e74a9518e490320d6ac29a53369a06a552c","revisedSHA":"3bc5ea04eb7cd0d33353d9110e29abb882ed7321857d2779824153e49e70b935","edits":[{"start":20610,"newLength":40,"newSHA":"b71494a1adfea85690aace9f5004e7debaa5b62464b82ce492dd54b24a966bab","oldBase64":""},{"start":33626,"newLength":8078,"newSHA":"2ea29e7a4d029719a969e2042ef1e0b6b6173d4b2abe399bce60a2a133c212b4","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r80_session.test.ts","oldSHA":"9bfa8684c526c9dfbd37dad0aed1dd24f77d4852c0a56c3d89dfc2434dbf6988","revisedSHA":"13c2c4a546001ad56a247efe4f9eb7d7de699e7ebd860124de59522de696fd0e","edits":[{"start":22951,"newLength":279,"newSHA":"ee1bbf930f444c4e3b3b9c18eade9561a613f56f278265571a77553985dc16f0","oldBase64":"dGVzdCgiUjgwIHNjb3BlZCBlZGl0cyByZXZlcnNlIGV4YWN0bHkgdG8gYWxsIHNpeCBwcmlvciBmdWxsIFNIQSBwaW5zIiwoKT0+e2Zvcihjb25zdCBwIG9mIFI4MFBpbnMpe2NvbnN0IHJhdz1uZXcgVGV4dEVuY29kZXIoKS5lbmNvZGUocmVhZEZpbGVTeW5jKG5ldyBVUkwoIi4uLy4uLy4uLyIrcC5wYXRoLGltcG9ydC5tZXRhLnVybCkucGF0aG5hbWUsInV0ZjgiKSk7cmVzdG9yZVIyKHJlc3RvcmVGdXNlZChyYXcscC5wYXRoKSxwLnBhdGgpO319KTsK"},{"start":26505,"newLength":8546,"newSHA":"177d22a00528633f23e436c6f3c7c01f253882fdf3b4df0e19bcfd8ba699f696","oldBase64":""}]}] as const;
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

// RVB03: exact byte-level reversal before historical setup/fused/R80 pins.
const RBScorePins=[{"path":"web/worker/optimal_webgpu_rvi_selective_train.ts","oldSHA":"a5a340d53b13af38b8d8cebc9faead2df10083aec0f2c05d51cdd51712f192e0","revisedSHA":"fed4d1782ef8257d4a6a9beacb2636fa46b01909e2c16fa99e399656b77ca5a4","edits":[{"start":11554,"newLength":60,"newSHA":"7dda7df2de8b005494418f8bca64606d070f26585e3659807ea5d584d3ac9ef7","oldBase64":""},{"start":18576,"newLength":340,"newSHA":"63b54ec24b4eb16666466dbaff8a78fba1d3891b64c113419205f708bed841d2","oldBase64":""},{"start":22023,"newLength":206,"newSHA":"088e0315273246c8b996249a1bb7d60972149aaf0fbcc871b06b55a178ed29cf","oldBase64":""},{"start":39821,"newLength":718,"newSHA":"77f954a18575c64190c52f88dd48bd7da37c780e01e40679b88eaff8cf043c69","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"dd8a8c4f56186c8a0e3546fe96abfc2cbe789d29b59a589559ee31deba26ba46","revisedSHA":"8cdd42d9b8756733d220ba56dd5b5382eff426a13998c41748adc0d7eec248d8","edits":[{"start":21573,"newLength":1064,"newSHA":"85d7bb84e1e2c69001a172925cc62ad37fda9ec3842987ed27825d90c155d95f","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_rvi_physical_session.test.ts","oldSHA":"798b675ec11bfb3910da3a06ca94ea58e1e0058468cf8f09edc5f932898a7cae","revisedSHA":"4f4a489cf1e2cc713d82af811bf0c396a8454933e707d005b01fc6c7fb88cb7e","edits":[{"start":31385,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":32142,"newLength":1963,"newSHA":"526b31827c4f5f4ae2c37f273f1248705f955ecd46361788639d555c1b9e6a09","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r_session.test.ts","oldSHA":"3bc5ea04eb7cd0d33353d9110e29abb882ed7321857d2779824153e49e70b935","revisedSHA":"4e01babfa4264110ca3e07e7fb4c2236a2104162f591b60fdd919ec966900d53","edits":[{"start":40984,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":41741,"newLength":2436,"newSHA":"3ae7364a158a5890cacee7c2f3d94e340da7e551f0500ae18164eb2bc8b3c73d","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r80_session.test.ts","oldSHA":"13c2c4a546001ad56a247efe4f9eb7d7de699e7ebd860124de59522de696fd0e","revisedSHA":"5f0caa0cd06f45a49ada9e32fbec7d8484d7b75f1be4054c5280144a8c007e37","edits":[{"start":34331,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":35088,"newLength":2904,"newSHA":"4777fe9222b78be0f3fb3979b96e085cbe00e12cd90be8f5f04e2c678b8805e3","oldBase64":""}]}] as const;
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
