import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {ResidentTeacherHandoff,prepareRVAHandoffShaders,COMPOSE_LAYOUT as L,COMPOSE_STATUS,COMPOSE_RESERVATION as R,type NativeTeacherTransfer} from "../../../web/worker/optimal_webgpu_rva_actor_handoff.ts";
import {ResidentActorR,ACTOR_R_PARAMS as P} from "../../../web/worker/optimal_webgpu_actor_r.ts";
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
function double({allocationFailure=Infinity,compileFailure=false,seed=0}:{allocationFailure?:number;compileFailure?:boolean;seed?:number}={}){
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
test("R80 exact six-seed reservations, tail and immutable roster, old R2 unchanged",()=>{
 for(const seed of [0,9,17,7,23,41]){
  const {layout:L,reservation:R}=r80HandoffProfile(seed),A=r80Roster(seed)[0],delta=A-1534;
  assert.equal(L.witnessBytes,66560+40*delta);
  assert.equal(R.leanBytes,79128096+480*delta);assert.equal(R.auditBytes,84513696+2208*delta);
  assert.equal(actorR80Reservation(seed,true).auditWords*4,448800+144*delta);
  assert.equal(actorR80Reservation(seed,false).totalBytes,3088736+240*delta);
  assert.ok(Object.isFrozen(r80Roster(seed)));
  assert.match(prepareR80HandoffShaders(seed).rva_compact,new RegExp("j>="+A+"u"));
 }
 assert.throws(()=>r80Roster(1));assert.throws(()=>actorRReservation(1535));assert.equal(R80_TOTAL_MS,6300000);
 assert.deepEqual(prepareR80HandoffShaders(0),prepareRVAHandoffShaders());
});
test("R80 native double: same teacher, one transfer, exact two seals and no H2D, both row counts",async()=>{
 for(const seed of [0,9]){
  A=r80Roster(seed)[0];const {layout:L,reservation:R}=r80HandoffProfile(seed),g=double({seed});
  assert.throws(()=>createR80Handoff(g.lease,seed,R.leanBytes-1,false),reason("resource_limit"));
  assert.throws(()=>createR80Handoff(g.lease,seed===0?9:0,R.leanBytes,false),reason("unsupported_profile"));
  const h=createR80Handoff(g.lease,seed,R.leanBytes,false);await h.init();const pre=await h.preseal(),input=actorInputs(pre,seed),ticket=h.transfer(input.criticHash,input.teacherHash);
  assert.throws(()=>ResidentActorR.fromResidentTeacher(g.device,input,{maxBytes:16*1024**2},ticket),reason("unsupported_profile"));
  const actor=ResidentActorR.fromResidentTeacherR80(seed,g.device,input,{maxBytes:16*1024**2},ticket);await actor.init();
  assert.equal(actor.counters.teacherUploads,0);assert.equal(actor.counters.uploadBytes,4056);assert.equal(g.created[0].data.byteLength,L.teacherBytes);
  assert.throws(()=>ResidentActorR.fromResidentTeacherR80(seed,g.device,input,{maxBytes:16*1024**2},ticket),reason("unsupported_profile"));
  assert.deepEqual(await h.postseal(),pre);actor.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
 }
 A=1534;
});
test("R80 source lease exclusive, expires and checks six-seed final roster",async()=>{
 // A pure structural double, no native execution.
 const g=double(),trainer=Object.create(SelectiveTrainingResident.prototype);
 Object.assign(trainer,{device:g.device,kernel:{isClosed:false,trainingBuffers:()=>({model:g.source.model})},initialized:true,graphNodes:90,updatesLimit:40,committed:40,clock:960,processed:1536,active:1534,batches:0,buffers:g.source});
 let retained:FinalTeacherLease|undefined;
 await trainer.withFinalTeacherR80(progress,0,async(l:FinalTeacherLease)=>{retained=l;await l.wait(Promise.resolve());assert.equal(l.r80Seed,0);});
 assert.throws(()=>retained!.check(),reason("closed"));await assert.rejects(trainer.withFinalTeacherR80(progress,0,async()=>{}),reason("unsupported_profile"));
});

test("R80 invalid seed/cap refuses before adapter/Python",async()=>{
 for(const [seed,maxBytes,expected] of [[2,96*1024**2,"unsupported_profile"],[9,79128575,"resource_limit"]] as const){
  const registry=new PyProxyRegistry(),raw={profile:"mobile",training:{seed,updates:40}},py={} as PyodideInterfaceLike;
  const result=await trainPrivateRVAR80(py,registry,raw,{capacity:256,maxBytes,audit:false});
  assert.equal(result.status,"failed");assert.equal(result.reason,expected);assert.equal(registry.activeProxies,0);
 }
});
test("R80 timed lease cancellation expires source without escaping callback",async()=>{
 const g=double(),controller=new AbortController(),trainer=Object.create(SelectiveTrainingResident.prototype);
 Object.assign(trainer,{device:g.device,signal:controller.signal,kernel:{isClosed:false,trainingBuffers:()=>({model:g.source.model})},initialized:true,graphNodes:90,updatesLimit:40,committed:40,clock:960,processed:1536,active:1534,batches:0,buffers:g.source});
 let retained:FinalTeacherLease|undefined;
 await assert.rejects(trainer.withFinalTeacherR80(progress,0,async(l:FinalTeacherLease)=>{retained=l;const p=l.wait(new Promise<void>(()=>{}));controller.abort();await p;}),reason("cancelled"));
 assert.throws(()=>retained!.check(),reason("closed"));
});
test("R80 mocked 80 epochs preserve clock and bounded native roster, both row counts",async()=>{
 for(const seed of [0,9]){
  A=r80Roster(seed)[0];const R=r80HandoffProfile(seed).reservation,g=double({seed}),h=createR80Handoff(g.lease,seed,R.leanBytes,false);
  await h.init();const pre=await h.preseal(),input=actorInputs(pre,seed),ticket=h.transfer(input.criticHash,input.teacherHash);
  const actor=ResidentActorR.fromResidentTeacherR80(seed,g.device,input,{maxBytes:16*1024**2},ticket);await actor.init();
  const order=Uint32Array.from({length:A},(_,i)=>i);
  for(let epoch=1;epoch<=80;epoch++){const r=await actor.trainEpoch(order);assert.equal(r.epoch,epoch);assert.equal(r.clock,24*epoch);assert.equal(r.batches,24);}
  await assert.rejects(actor.trainEpoch(order),reason("unsupported_profile"));
  assert.equal(actor.counters.epochs,80);assert.equal(actor.counters.batches,1920);assert.equal(actor.counters.maps,80);assert.equal(actor.counters.writes,241);
  assert.equal(actor.counters.uploadBytes,4056+80*(4*A+64+192));assert.equal(actor.counters.teacherUploads,0);
  assert.deepEqual(await h.postseal(),pre);actor.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
 }
 A=1534;
});
const R80Pins=[{"path":"web/worker/optimal_webgpu_rvi_selective_train.ts","oldSHA":"2080f22369304f5614f2ebe10826b829964552244150eb91590e0909b21ac708","revisedSHA":"8ddc779b5210b2151be7d6d37929d74965e786ccdc7c99dbf4bc439a094832d6","edits":[{"start":19099,"newLength":604,"newSHA":"7462a3f2f5510377f02cfe67c33aac16efeea06cfd61a7c9b58b59bd2265449e","oldBase64":""},{"start":19744,"newLength":18,"newSHA":"319a04975886475ccf611983ce32ad7655e5c88526ad183bc56e945eb9a8801f","oldBase64":""},{"start":34317,"newLength":2218,"newSHA":"c989be7a331d0f2ed338b566ebccd01d2611aef4d462befd68f9345c7290fdbc","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"f434da7113202611ec6ca25401f8be82ea4848122b164fd93c3cc50aa17d3043","revisedSHA":"45b40dc87ec459f638f99aa86a6504001e55ad308073dbd9d4a96877d84aec7b","edits":[{"start":20320,"newLength":994,"newSHA":"d9db0cfde8888e629a1c5da120726b7702d39b3f8000b448ba55d64453a6518d","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_actor_r.ts","oldSHA":"71cf4f0558a6593c27a99ce284fe850ed7c08e1fccd2caac7cda2f59af2d690a","revisedSHA":"d0d886f27e19fd000df535b611856d07ee6b0e62ab6a0e5bd68a2039403f3efe","edits":[{"start":546,"newLength":67,"newSHA":"acd41114f9023d6437726c1589adb76afe15d44a76cd9c924dcaf70257d70ea0","oldBase64":""},{"start":2563,"newLength":319,"newSHA":"f803306f7bce0cd92054e63246809e7ed10dc2f09fef799904dd8b84ed9063ff","oldBase64":"IHJlcXVpcmVUaGF0KE51bWJlci5pc1NhZmVJbnRlZ2VyKHJvd3MpJiZyb3dzPj0xJiZyb3dzPD1OJiZ0eXBlb2YgYXVkaXQ9PT0iYm9vbGVhbiIpOwo="},{"start":15085,"newLength":136,"newSHA":"701d0a0e0fbb0f69bde7b5278e3b7ecee201b5efa2786abe46dd160f03fdeadf","oldBase64":"IHByaXZhdGUgY2xvY2s6bnVtYmVyO3ByaXZhdGUgZXBvY2g9MDtwcml2YXRlIGxhc3RTdGF0ZTpVaW50MzJBcnJheTsK"},{"start":15557,"newLength":284,"newSHA":"387b021a8d3baac48b87c2c36fe9990dd38cbf8a4039e6795b79ff904ec0aeea","oldBase64":""},{"start":15949,"newLength":143,"newSHA":"27c2f4dc56f6fc8f67b75e4091cf6531835b2b604105e92a690610b0caf3f712","oldBase64":"IGNvbnN0cnVjdG9yKGRldmljZTpEZXZpY2UsaW5wdXRzOkFjdG9yUklucHV0c3xBY3RvclJUcmFuc2ZlcnJlZElucHV0cyxvcHRpb25zOkFjdG9yUk9wdGlvbnMsdHJhbnNmZXI/Ok5hdGl2ZVRlYWNoZXJUcmFuc2Zlcil7Cg=="},{"start":16254,"newLength":368,"newSHA":"105e7987015774b3999a36343008571dee2e4d53247cc3f491cc2e86660193c2","oldBase64":"ICB0aGlzLnJvd3M9aW5wdXRzLnJvd3M7dGhpcy5hdWRpdD1vcHRpb25zLmF1ZGl0PT09dHJ1ZTt0aGlzLnJlc2VydmF0aW9uPWFjdG9yUlJlc2VydmF0aW9uKHRoaXMucm93cyx0aGlzLmF1ZGl0KTsK"},{"start":17633,"newLength":154,"newSHA":"5d0b89a259b29f0271ac4e6280fdb5a3c6b610beec395848e5dddf3db3cadccd","oldBase64":"ICByZXF1aXJlVGhhdChoYXNoKGlucHV0cy5jcml0aWNIYXNoKSYmaGFzaChpbnB1dHMudGVhY2hlckhhc2gpJiZOdW1iZXIuaXNTYWZlSW50ZWdlcihpbnB1dHMuY2xvY2spJiZpbnB1dHMuY2xvY2s+PTAmJmlucHV0cy5jbG9jaytiYXRjaGVzPD1NQVhfQ0xPQ0sK"},{"start":18210,"newLength":89,"newSHA":"bdc119b131d77ba084c71f9366c9a4423cfd5454ea8144a12ddde5d99f1a1cbf","oldBase64":"ICBlbHNlIHJlcXVpcmVUaGF0KG49PT1OJiZpbnB1dHMuY2xvY2s9PT0wKTsK"},{"start":18744,"newLength":94,"newSHA":"e8d08b52fe2b51ab8ca99255104f59c1a5a109b1847e97ab7f3e6698d7b33580","oldBase64":"ICAgIGNvbnN0IG93bmVkPWNsYWltTmF0aXZlVGVhY2hlcih0cmFuc2ZlcixkZXZpY2UsdGhpcy5jcml0aWNIYXNoLHRoaXMudGVhY2hlckhhc2gpOwo="},{"start":26903,"newLength":77,"newSHA":"bbcbb6cab37e28f0139c1f125aa71945c0619da5c364593c8d507a44694f1af9","oldBase64":"ICByZXF1aXJlVGhhdCh0aGlzLmNsb2NrK2JhdGNoZXM8PU1BWF9DTE9DSyYmdGhpcy5lcG9jaDxNQVhfRVBPQ0hTKTsK"}]},{"path":"web/worker/optimal_webgpu_rva_actor_handoff.ts","oldSHA":"d77d80bdbbc3f51f51c9b523151641f049c4c20245d34ccb250d7eb4799e9ab9","revisedSHA":"dfa9f5db0c03ec9b89b26e5420275d17c0d0e303858164d3ff6b90b063d1738f","edits":[{"start":393,"newLength":90,"newSHA":"b0ef52aac791131956595cb5f1f1c8c6bbefb5042ea5d5102823dc229170e8e6","oldBase64":"aW1wb3J0IHR5cGUge0ZpbmFsVGVhY2hlckxlYXNlfSBmcm9tICIuL29wdGltYWxfd2ViZ3B1X3J2aV9zZWxlY3RpdmVfdHJhaW4udHMiOwo="},{"start":567,"newLength":44,"newSHA":"3b2280bfe436b756d5d5d562a871cf2aeef26ade748b3c1a4f2d4c554d3dc430","oldBase64":"ZXhwb3J0IGNvbnN0IENPTVBPU0VfTEFZT1VUPU9iamVjdC5mcmVlemUoewo="},{"start":839,"newLength":42,"newSHA":"5bf19124c88b7fc8beaffc225e277be29bdf91641afbadd7c40aa087caba4df0","oldBase64":""},{"start":1170,"newLength":441,"newSHA":"77cac22d68ab37be33c6572573a3495dffb6964573bef950900c9860fa9594cf","oldBase64":"Y29uc3QgTD1DT01QT1NFX0xBWU9VVDsK"},{"start":1890,"newLength":34,"newSHA":"b52f9a333d163d022e7fd5c73ed5da8ac93aaee2e32c110b51f2e8643b19d655","oldBase64":"Y29uc3QgY29tcGFjdFNoYWRlcj1gCg=="},{"start":2717,"newLength":36,"newSHA":"f09dbaee1bf8eaab8f64705718d6412ea905a1f246f6818a78279db145f0bda9","oldBase64":"Y29uc3QgdmFsaWRhdG9yU2hhZGVyPWAK"},{"start":5263,"newLength":281,"newSHA":"8356502587a6fb003e9d48c1cc1884fb94a50227f1cc08475eddbf06bc0c48bf","oldBase64":"ZXhwb3J0IGZ1bmN0aW9uIHByZXBhcmVSVkFIYW5kb2ZmU2hhZGVycygpe3JldHVybiB7cnZhX2NvbXBhY3Q6Y29tcGFjdFNoYWRlcixydmFfdmFsaWRhdGVfc291cmNlOnZhbGlkYXRvclNoYWRlcn07fQo="},{"start":5698,"newLength":153,"newSHA":"86884ceeb5cc231391e5373455cba4e5e3da39c2c72086cbae97c55804ca11d8","oldBase64":"dHlwZSBDbGFpbT17ZGV2aWNlOkRldmljZTtidWZmZXI6QnVmZmVyO3Njb3JlczpGbG9hdDMyQXJyYXk7Y3JpdGljSGFzaDpzdHJpbmc7dGVhY2hlckhhc2g6c3RyaW5nO2xlYXNlOkZpbmFsVGVhY2hlckxlYXNlO3Rha2U6KCk9PnZvaWR9Owo="},{"start":6072,"newLength":328,"newSHA":"a9a4b7904ca5f99fcdd859a95c4bff46219217eb78b8958299eaa09be520a312","oldBase64":"ZXhwb3J0IGZ1bmN0aW9uIGNsYWltTmF0aXZlVGVhY2hlcih0aWNrZXQ6TmF0aXZlVGVhY2hlclRyYW5zZmVyLGRldmljZTpEZXZpY2UsY3JpdGljSGFzaDpzdHJpbmcsdGVhY2hlckhhc2g6c3RyaW5nKXsKIGVuc3VyZSh0aWNrZXQhPT1udWxsJiZ0eXBlb2YgdGlja2V0PT09Im9iamVjdCIpO2NvbnN0IGM9Y2xhaW1zLmdldCh0aWNrZXQpO2Vuc3VyZShjIT09dW5kZWZpbmVkJiZjLmRldmljZT09PWRldmljZSYmYy5jcml0aWNIYXNoPT09Y3JpdGljSGFzaCYmYy50ZWFjaGVySGFzaD09PXRlYWNoZXJIYXNoKTsK"},{"start":6761,"newLength":248,"newSHA":"20e7f9c500a3025e4bf16f2923a4589f33c3063f372450dfca865f2efbbd9df4","oldBase64":"IHByaXZhdGUgcmVhZG9ubHkgbGVhc2U6RmluYWxUZWFjaGVyTGVhc2U7cHJpdmF0ZSByZWFkb25seSBkZXZpY2U6RGV2aWNlO3ByaXZhdGUgcmVhZG9ubHkgYWxsb2NhdGlvbnM6QnVmZmVyW109W107Cg=="},{"start":7409,"newLength":609,"newSHA":"015a3064c30b2afa8c6c5b92f471a7a03469cad49982d95db571eccf4ff66b09","oldBase64":"IGNvbnN0cnVjdG9yKGxlYXNlOkZpbmFsVGVhY2hlckxlYXNlLG1heEJ5dGVzOm51bWJlcixhdWRpdDpib29sZWFuKXsKICB0aGlzLmxlYXNlPWxlYXNlO3RoaXMuZGV2aWNlPWxlYXNlLmRldmljZTtsZWFzZS5jaGVjaygpOwogIGVuc3VyZSh0eXBlb2YgYXVkaXQ9PT0iYm9vbGVhbiImJk51bWJlci5pc1NhZmVJbnRlZ2VyKG1heEJ5dGVzKSYmbWF4Qnl0ZXM8PUNPTVBPU0VfUkVTRVJWQVRJT04ubWF4aW11bUJ5dGVzJiZtYXhCeXRlcz49KGF1ZGl0P0NPTVBPU0VfUkVTRVJWQVRJT04uYXVkaXRCeXRlczpDT01QT1NFX1JFU0VSVkFUSU9OLmxlYW5CeXRlcyksInJlc291cmNlX2xpbWl0Iik7Cg=="},{"start":10631,"newLength":141,"newSHA":"038fbb436a802443bc771f243eaa402b6e7c23fe8526d8b46b518dd5d9d7306e","oldBase64":"ICBhd2FpdCB0aGlzLm9wZXJhdGlvbihhc3luYygpPT57Y29uc3QgbD10aGlzLmxlYXNlLHNoPXByZXBhcmVSVkFIYW5kb2ZmU2hhZGVycygpOwo="},{"start":11519,"newLength":152,"newSHA":"f5f7bd867ed52258a60e356f6134c8b536cafc44df3c1585b8a247c7ef0f6f28","oldBase64":"ICB0aGlzLmNoZWNrKCk7ZW5zdXJlKHRoaXMuaW5pdGlhbGl6ZWQmJnRoaXMuY29tcGFjdCYmdGhpcy52YWxpZGF0b3IpO2NvbnN0IGw9dGhpcy5sZWFzZSxlPXRoaXMuZGV2aWNlLmNyZWF0ZUNvbW1hbmRFbmNvZGVyKCk7Cg=="},{"start":12751,"newLength":140,"newSHA":"45ecd3d1726bdb6f8dcf6448ce159f5cf7ac19c28f59d8b245565f6b5e02641b","oldBase64":"ICAgY29uc3Qgc3RhdHVzPW5ldyBVaW50MzJBcnJheShyZXN1bHQuYnVmZmVyLEwuc3RhdHVzT2Zmc2V0LDgpO2Vuc3VyZShzdGF0dXMuZXZlcnkoKHYsaSk9PnY9PT1DT01QT1NFX1NUQVRVU1tpXSksImludmFsaWRfcmVhZGJhY2siKTsK"},{"start":13568,"newLength":130,"newSHA":"663f9f9c34a9df60d46c34ac4cafe669d713ffdb6dd6b6aad89d1829f3ebbad8","oldBase64":"ICB0aGlzLmNoZWNrKCk7ZW5zdXJlKCF0aGlzLmJlZm9yZSYmIXRoaXMubW92ZWQpO3JldHVybiB0aGlzLm9wZXJhdGlvbihhc3luYygpPT57Y29uc3QgYnl0ZXM9YXdhaXQgdGhpcy5zZWFsKHRydWUpOwo="},{"start":14418,"newLength":461,"newSHA":"9068b4259530a9896c41b7a04776f6ea9ea6ccfdacfe235c8d479ff209659bb9","oldBase64":"ICBjb25zdCB0aWNrZXQ9T2JqZWN0LmZyZWV6ZSh7fSkgYXMgTmF0aXZlVGVhY2hlclRyYW5zZmVyLGRhdGE9bmV3IEZsb2F0MzJBcnJheSh0aGlzLmJlZm9yZS5idWZmZXIsMCw5KkEpLHNjb3Jlcz1GbG9hdDMyQXJyYXkuZnJvbSh7bGVuZ3RoOkF9LChfLGopPT5kYXRhWzkqais4XSk7CiAgdGhpcy50aWNrZXQ9dGlja2V0O2NsYWltcy5zZXQodGlja2V0LHtkZXZpY2U6dGhpcy5kZXZpY2UsYnVmZmVyOnRoaXMudGVhY2hlcixzY29yZXMsY3JpdGljSGFzaCx0ZWFjaGVySGFzaCxsZWFzZTp0aGlzLmxlYXNlLHRha2U6KCk9Pnt0aGlzLmNoZWNrKCk7ZW5zdXJlKCF0aGlzLm1vdmVkJiZ0aGlzLnRpY2tldD09PXRpY2tldCk7dGhpcy5tb3ZlZD10cnVlO3RoaXMuY291bnRlcnMudGVhY2hlclRyYW5zZmVycysrO319KTtyZXR1cm4gdGlja2V0Owo="}]},{"path":"tests/unit/f7/webgpu_rvi_physical_session.test.ts","oldSHA":"54fc29e6f128430d615a50cc59ee50658dce3434117f45add5288d67d3adebe3","revisedSHA":"306ca8fac7687f3027e9ecaf129c11f95d25463e9c22b18b42dd415d30ad4791","edits":[{"start":1977,"newLength":354,"newSHA":"651465382ee557691ee0ccd3b05bea163ec27f8b74a8ceb75b27bbc4caf586a0","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_actor_r_session.test.ts","oldSHA":"22e7d9e59a6d91ac054ef8c20c7fbe287370d9c70d561c03f125729615cf8e58","revisedSHA":"286361abd0948b18f48c034d5ecfb188d1869ae51b37a7a1ed3c65b9987911b1","edits":[{"start":20610,"newLength":37,"newSHA":"8ff4983319a86762eae7034c7082e4b887188cec8069bfe0ceecbe27d92865f5","oldBase64":""},{"start":21247,"newLength":9492,"newSHA":"cdf38f327f7e6c19af8b8707edb1713da3c6dcd41a1b6201b7954c6ee84e32fc","oldBase64":""}]}] as const;
function restoreR2(source:Uint8Array,path:string){
 const pin=R80Pins.find(p=>p.path===path);if(!pin)return source;
 assert.equal(sha(source),pin.revisedSHA,path);
 for(const edit of [...pin.edits].reverse()){
  assert.equal(sha(source.subarray(edit.start,edit.start+edit.newLength)),edit.newSHA,path);
  const previous=Uint8Array.from(atob(edit.oldBase64),c=>c.charCodeAt(0)),restored=new Uint8Array(source.length-edit.newLength+previous.length);
  restored.set(source.subarray(0,edit.start));restored.set(previous,edit.start);restored.set(source.subarray(edit.start+edit.newLength),edit.start+previous.length);source=restored;
 }
 assert.equal(sha(source),pin.oldSHA,path);return source;
}
test("R80 scoped edits reverse exactly to all six prior full SHA pins",()=>{for(const p of R80Pins){const raw=new TextEncoder().encode(readFileSync(new URL("../../../"+p.path,import.meta.url).pathname,"utf8"));restoreR2(restoreFused(raw,p.path),p.path);}});

// Experimental fused route: reverse only exact hashed edits to the accepted bytes.
const FusedPins=[{"path":"web/worker/optimal_webgpu_actor_r.ts","oldSHA":"d0d886f27e19fd000df535b611856d07ee6b0e62ab6a0e5bd68a2039403f3efe","revisedSHA":"74256c0913d412caf4ba59a3445c827f430bf30486f3f9cfbf6e03e8deec08b2","edits":[{"start":546,"newLength":76,"newSHA":"33696d6f131cc21b6cd7b57f850d6ecdc29f4ddb73d2fe6057f3f312e98f174b","oldBase64":""},{"start":15161,"newLength":167,"newSHA":"46f55ab93b12dc65a55268e4e3da608ffe97c99754a1f69f85ee9b5c347447a9","oldBase64":"IHByaXZhdGUgcmVhZG9ubHkgbWF4Q2xvY2s6bnVtYmVyO3ByaXZhdGUgcmVhZG9ubHkgbWF4RXBvY2hzOm51bWJlcjtwcml2YXRlIGNsb2NrOm51bWJlcjtwcml2YXRlIGVwb2NoPTA7cHJpdmF0ZSBsYXN0U3RhdGU6VWludDMyQXJyYXk7Cg=="},{"start":15948,"newLength":415,"newSHA":"c0cf120b36e4cf5ae208076ce7ac322cfbe73e4435d2559c1e1e0d616b96d55e","oldBase64":""},{"start":16471,"newLength":155,"newSHA":"b95f486bd6c43fe331fc067abe57efca5504f98dc316bdce55691a49b2ab6ce5","oldBase64":"IGNvbnN0cnVjdG9yKGRldmljZTpEZXZpY2UsaW5wdXRzOkFjdG9yUklucHV0c3xBY3RvclJUcmFuc2ZlcnJlZElucHV0cyxvcHRpb25zOkFjdG9yUk9wdGlvbnMsdHJhbnNmZXI/Ok5hdGl2ZVRlYWNoZXJUcmFuc2ZlcixyODBTZWVkPzpudW1iZXIpewo="},{"start":16788,"newLength":111,"newSHA":"45178e88b2d13f98a2368de928e6374b55562816a5d36c5e6be88471eddd1f5b","oldBase64":""},{"start":22705,"newLength":72,"newSHA":"72fc753e2cd2ef290ee4e61021d0508371f788988a682d822e987b492229d214","oldBase64":"ICAgY29uc3Qgc2hhZGVyPXByZXBhcmVBY3RvclJTaGFkZXJzKHRoaXMuYXVkaXQpOwo="},{"start":23531,"newLength":478,"newSHA":"533615843b532544bdd4fb7005038e0076755d38a0b8c591aca3cfaadc57f77f","oldBase64":""},{"start":29014,"newLength":344,"newSHA":"7294ddb5e7bcb88f5c1c84afcb983b5f89952dd53e0563caec9f40705f190c11","oldBase64":"ICAgIHRoaXMucGFzcyhlLCJhY3Rvcl9mb3J3YXJkX3ZqcCIsMSk7dGhpcy5wYXNzKGUsImFjdG9yX3JlZHVjZSIsTWF0aC5jZWlsKFAvNjQpKTsKICAgIHRoaXMucGFzcyhlLCJhY3Rvcl9kZWNpZGUiLDEpO3RoaXMucGFzcyhlLCJhY3Rvcl9hZGFtIixNYXRoLmNlaWwoUC82NCkpOwogICAgaWYodGhpcy5hdWRpdCl0aGlzLnBhc3MoZSwiYWN0b3JfYXVkaXRfcG9zdCIsTWF0aC5jZWlsKDMqUC82NCkpOwogICAgdGhpcy5wYXNzKGUsImFjdG9yX2FkdmFuY2UiLDEpOwo="}]},{"path":"tests/unit/f7/webgpu_actor_r_session.test.ts","oldSHA":"286361abd0948b18f48c034d5ecfb188d1869ae51b37a7a1ed3c65b9987911b1","revisedSHA":"5ec9d2a4dfe84725ad0f0d64f7266e74a9518e490320d6ac29a53369a06a552c","edits":[{"start":20610,"newLength":40,"newSHA":"a28d940e48cce387ba1917f5ec60ed6ffb960411017a0761fadd2f41de440590","oldBase64":""},{"start":30779,"newLength":2807,"newSHA":"7993dba9629d7401dfbbe775f4f56675f1351a6ad27d207c84e334601461d94c","oldBase64":""}]}] as const;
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
