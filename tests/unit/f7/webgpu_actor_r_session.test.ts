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
const N=1536,A=1534,K=90,PC=323;
const progress:Progress={processed:N,active:A,validation:0,unchanged:false,error:0,initial:7680,descent:3102,initialVjp:A,finalVjp:A,batches:0,updates:40,clock:960,loss:0,noProposal:2,terminal:500,unguarded:1029,resolved:5,unresolved:0,disagreement:0};
type Mem={data:ArrayBuffer;usage:number;destroyCalls:number;destroy:()=>void;mapAsync:()=>Promise<void>;getMappedRange:(o:number,n:number)=>ArrayBuffer;unmap:()=>void};
const u=(b:Mem)=>new Uint32Array(b.data),f=(b:Mem)=>new Float32Array(b.data);
function mem(size:number,usage=140):Mem{
 return {data:new ArrayBuffer(size),usage,destroyCalls:0,destroy(){this.destroyCalls++;},mapAsync:async()=>{},getMappedRange(o,n){return this.data.slice(o,o+n);},unmap(){}};
}
/** Lifecycle/ABI double only. F9 independently runs and observes actual native WGSL. */
function double({allocationFailure=Infinity,compileFailure=false}:{allocationFailure?:number;compileFailure?:boolean}={}){
 const created:Mem[]=[],events:{kind:string;name?:string;buffers?:Mem[];x?:number;dst?:Mem;src?:Mem;offset?:number;bytes?:number}[]=[];
 const bindings=new Map<string,Mem[]>(),groups:Mem[][]=[];
 const source={split:mem(6*1632*4),current:mem(28*1632*4),active:mem(N*4),network:mem((3*PC+64)*4),model:mem((K+366)*4),metadata:mem(400*1632)};
 for(let i=0;i<6;i++){f(source.model)[K+i]=-1;f(source.model)[K+6+i]=1;f(source.model)[K+30+i]=1;}
 for(let i=0;i<2;i++){f(source.model)[K+36+i]=-1;f(source.model)[K+38+i]=1;}
 for(let i=0;i<N;i++){
  f(source.split)[6*i]=i/N;const o=24*i;f(source.current)[o+3]=1;
  if(i>0&&i<N-1){u(source.active)[i-1]=i;f(source.current)[o]=.5;f(source.current)[o+1]=1;f(source.current)[o+21]=-.25;f(source.current)[o+22]=.25;}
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
     status.set(COMPOSE_STATUS);if(bad)status[5]=4;
    }
   });},end:()=>{}};},copyBufferToBuffer:(src:Mem,ao:number,dst:Mem,bo:number,n:number)=>commands.push(()=>{assert.ok((src.usage&4)!==0&&(dst.usage&8)!==0);events.push({kind:"copy",src,dst,offset:bo,bytes:n});new Uint8Array(dst.data,bo,n).set(new Uint8Array(src.data,ao,n));}),finish:()=>commands};
  },destroy:()=>{},
 };
 const d=device as unknown as Device;
 const lease=Object.freeze({device:d,...source,progress:Object.freeze({...progress}),check:()=>{if(!activeLease)throw new RVIError("closed");},wait:<T>(p:Promise<T>)=>p}) as unknown as FinalTeacherLease;
 return {device:d,source,created,events,bindings,groups,lease,expire:()=>{activeLease=false;},loss,get submitted(){return submitted;}};
}
function actorInputs(pre:Uint8Array){
 return {rows:A,params:new Float32Array(P),moments:new Float32Array(P),variances:new Float32Array(P),clock:0,criticHash:sha(pre.subarray(L.modelOffset,L.statusOffset)),teacherHash:sha(pre.subarray(0,L.teacherBytes))};
}
test("RVA exact combined modeled reservation and witness schema",()=>{
 assert.equal(L.witnessBytes,66560);assert.deepEqual([L.activeOffset,L.networkOffset,L.modelOffset,L.statusOffset],[55224,61360,65236,66528]);
 assert.deepEqual(COMPOSE_STATUS,[1536,1534,1534,323,969,0,2,0]);assert.equal(R.leanBytes,R.criticBytes+R.actorLeanBytes+R.extraBytes);assert.equal(R.auditBytes,R.criticBytes+R.actorAuditBytes+R.extraBytes);assert.equal(R.extraBytes,6*(L.statusBytes+L.modelBytes+L.witnessBytes)+2*1024**2);
 const sh=prepareRVAHandoffShaders();assert.ok(sh.rva_compact.includes("24u*row")&&sh.rva_compact.includes("compact_rows[dst+6u]=current[src+21u]")&&sh.rva_validate_source.includes("active_ids[j]==row")&&sh.rva_validate_source.includes("raw==network[i]"));
 // Lexical canary, not compilation or native numerical evidence.
 const reserved=new Set("active abstract alignas as asm async attribute auto await cast class const_cast constexpr crate explicit export extends filter final finally from get implicit import inline interface layout match meta module namespace new null of operator package pass private public readonly resource return_type self shared static target template this throw trait try type typedef typeof union use using varying virtual volatile wgsl where with writeonly yield".split(" "));
 // 'private' is legal address-space keyword only; none of these new strings declares it.
 for(const shader of Object.values(sh)){const ids=shader.replace(/\/\/[^\n]*/g,"").match(/\b[A-Za-z_][A-Za-z_0-9]*\b/g)??[];assert.deepEqual(ids.filter(id=>reserved.has(id)),[]);}
});
test("cap-minus-one lean/audit rejects before any composition allocation",()=>{
 const g=double();
 for(const audit of [false,true])assert.throws(()=>new ResidentTeacherHandoff(g.lease,(audit?R.auditBytes:R.leanBytes)-1,audit),reason("resource_limit"));
 assert.equal(g.created.length,0);
});
test("one native compact buffer transferred to actor without teacher upload; postseal no repack",async()=>{
 const g=double(),h=new ResidentTeacherHandoff(g.lease,R.leanBytes,false);await h.init();
 const pre=await h.preseal(),input=actorInputs(pre),teacher=g.created[0];
 assert.deepEqual(g.created.map(b=>[b.data.byteLength,b.usage]),[[55224,132],[32,132],[1292,132],[66560,9]]);
 assert.throws(()=>h.transfer("a".repeat(64),input.teacherHash),reason("unsupported_profile"));
 const ticket=h.transfer(input.criticHash,input.teacherHash);
 const r=ResidentActorR.fromResidentTeacher(g.device,input,{maxBytes:16*1024**2},ticket);await r.init();
 assert.ok(r.teacherTransferred);assert.equal(r.counters.teacherUploads,0);assert.equal(r.counters.buffersCreated,9);assert.equal(r.counters.uploadBytes,4056);
 assert.ok(g.groups.some(group=>group[0]===teacher));
 assert.equal(g.events.filter(e=>e.kind==="write"&&e.dst===teacher).length,0);
 assert.throws(()=>ResidentActorR.fromResidentTeacher(g.device,input,{maxBytes:16*1024**2},ticket),reason("unsupported_profile"));
 const post=await h.postseal();assert.deepEqual(post,pre);
 assert.deepEqual(g.events.filter(e=>e.kind==="dispatch").map(e=>e.name),["rva_compact","rva_validate_source","rva_validate_source"]);
 assert.deepEqual(g.events.filter(e=>e.kind==="copy").map(e=>[e.offset,e.bytes]),[[0,55224],[55224,6136],[61360,3876],[65236,1292],[66528,32],[0,55224],[55224,6136],[61360,3876],[65236,1292],[66528,32]]);
 assert.equal(h.counters.maps,2);assert.equal(h.counters.uploadBytes,0);assert.equal(h.counters.teacherTransfers,1);
 r.close();h.close();assert.equal(teacher.destroyCalls,1);assert.equal(h.counters.buffersDestroyed,3);assert.equal(r.counters.buffersDestroyed,10);assert.ok(g.created.every(b=>b.destroyCalls===1));
});
test("forged/foreign/expired transfer never creates actor or double-destroys compact",async()=>{
 const g=double(),foreign=double(),h=new ResidentTeacherHandoff(g.lease,R.leanBytes,false);await h.init();const input=actorInputs(await h.preseal());
 assert.throws(()=>ResidentActorR.fromResidentTeacher(g.device,input,{maxBytes:16*1024**2},{} as NativeTeacherTransfer),reason("unsupported_profile"));
 const ticket=h.transfer(input.criticHash,input.teacherHash);
 assert.throws(()=>ResidentActorR.fromResidentTeacher(foreign.device,input,{maxBytes:16*1024**2},ticket),reason("unsupported_profile"));assert.equal(foreign.created.length,0);
 g.expire();assert.throws(()=>ResidentActorR.fromResidentTeacher(g.device,input,{maxBytes:16*1024**2},ticket),reason("closed"));
 h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
});
test("source or compact mutation after transfer prevents postseal and cleans owned buffers",async()=>{
 for(const change of ["source","compact","model"]){
  const g=double(),h=new ResidentTeacherHandoff(g.lease,R.leanBytes,false);await h.init();const input=actorInputs(await h.preseal());
  const r=ResidentActorR.fromResidentTeacher(g.device,input,{maxBytes:16*1024**2},h.transfer(input.criticHash,input.teacherHash));
  if(change==="source")f(g.source.current)[24+21]=.75;else if(change==="compact")f(g.created[0])[0]=.75;else f(g.source.model)[K+43]=.75;
  await assert.rejects(h.postseal(),reason("invalid_readback"));r.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));assert.equal(h.counters.teacherTransfers,1);
 }
});
test("refuse preseal invalid source mask/active order, compile/partial allocation cleanup",async()=>{
 const g=double(),h=new ResidentTeacherHandoff(g.lease,R.leanBytes,false);
 await h.init();u(g.source.active)[0]=u(g.source.active)[1];await assert.rejects(h.preseal(),reason("invalid_readback"));assert.ok(g.created.every(b=>b.destroyCalls===1));
 const a=double({allocationFailure:2});assert.throws(()=>new ResidentTeacherHandoff(a.lease,R.leanBytes,false),reason("compute_failed"));assert.ok(a.created.every(b=>b.destroyCalls===1));
 const c=double({compileFailure:true}),hc=new ResidentTeacherHandoff(c.lease,R.leanBytes,false);await assert.rejects(hc.init(),reason("compute_failed"));assert.ok(c.created.every(b=>b.destroyCalls===1));
});
test("one-shot trainer lease validates fresh final progress, keeps kernel busy and expires",async()=>{
 const g=double();let busy=false;const fake={
  check(){},initialized:true,graphNodes:90,updatesLimit:40,committed:40,clock:960,processed:N,active:A,batches:0,finalLeaseConsumed:false,device:g.device,buffers:g.source,
  kernel:{trainingBuffers:()=>({model:g.source.model}),trainingOperation:async(_signal:unknown,_timeout:number,work:(wait:<T>(p:Promise<T>)=>Promise<T>,check:()=>void)=>Promise<void>)=>{assert.equal(busy,false);busy=true;try{await work(p=>p,()=>assert.equal(busy,true));}finally{busy=false;}}}
 };
 const borrow=(p:Progress,consume:(lease:FinalTeacherLease)=>Promise<void>)=>SelectiveTrainingResident.prototype.withFinalTeacherBuffers.call(fake as never,p,consume);
 for(const bad of [{...progress,processed:1280},{...progress,clock:959},{...progress,active:1533},{...progress,batches:1}])await assert.rejects(borrow(bad,async()=>{throw Error("unexpected");}),reason("unsupported_profile"));
 let captured:FinalTeacherLease|undefined;await borrow(progress,async lease=>{captured=lease;assert.equal(lease.current,g.source.current as unknown as GPUBufferLike);assert.equal(busy,true);lease.check();});
 assert.equal(busy,false);assert.throws(()=>captured!.check(),reason("closed"));await assert.rejects(borrow(progress,async()=>{}),reason("unsupported_profile"));
});
test("source session cannot consume before complete; state-machine double checks one-shot scope",async()=>{
 const g=double(),registry=new PyProxyRegistry(),owner="owner",token="a".repeat(64),identity={owner,token,profile:"q01",seed:0};
 const py={pyimport:()=>({rvt_close:()=>undefined}),toPy:(x:unknown)=>x} as unknown as PyodideInterfaceLike;
 const pair={kernel:{counters:{},close(){}},trainer:{counters:{},close(){},withFinalTeacherBuffers:async(p:Progress,cb:(l:FinalTeacherLease)=>Promise<void>)=>{assert.deepEqual(p,progress);await cb(g.lease);}}};
 const session=new PrivateRVTSession(py,registry,g.device,pair as never,{identity,reservation:{},admission:{},checkpoint:{identity,update:0,clock:0,digest:"0".repeat(64)}} as never,owner,token,{capacity:256,maxBytes:R.maximumBytes},true,40);
 await assert.rejects(session.consumeFinalTeacher(async()=>{}),reason("unsupported_profile"));
 // Explicit state-machine double, not a trained-critic assertion. Full real
 // u40 source progress/counters and final lease are independently gated by F9.
 Object.assign(session,{done:true,generation:40,finalProgress:{...progress},checkpoint:{identity,update:40,clock:960,digest:"f".repeat(64)}});
 await session.consumeFinalTeacher(async(l,ctx)=>{assert.equal(l.device,g.device);assert.equal(ctx.owner,owner);assert.equal(ctx.sourceToken,token);assert.equal(ctx.checkpointDigest,"f".repeat(64));await assert.rejects(session.consumeFinalTeacher(async()=>{}),reason("unsupported_profile"));});
 await assert.rejects(session.consumeFinalTeacher(async()=>{}),reason("unsupported_profile"));session.close();
});
test("compose cap/profile preflight refuses before adapter/Python",async()=>{
 const registry=new PyProxyRegistry();let calls=0;const py={pyimport:()=>{calls++;throw Error("unexpected");}} as unknown as PyodideInterfaceLike;
 const raw={profile:"mobile",training:{seed:0,updates:40}},options={capacity:256,maxBytes:R.leanBytes-1,audit:false};
 const cap=await trainPrivateRVACompose(py,registry,raw,options);assert.equal(cap.status,"failed");assert.equal(cap.reason,"resource_limit");assert.equal(cap.cleanup,true);
 const profile=await trainPrivateRVACompose(py,registry,{...raw,training:{seed:9,updates:40}},{...options,maxBytes:R.maximumBytes});assert.equal(profile.reason,"unsupported_profile");assert.equal(calls,0);
});

// Exact byte-level reverse delta for all historical source amendments.
const reverseRanges=[{"path":"web/worker/optimal_webgpu_rvi_selective_train.ts","oldSHA":"2bb03989fe17b28200fbfc9ed16edb8f919c82cbdaf29ce888343562e5606a99","revisedSHA":"2080f22369304f5614f2ebe10826b829964552244150eb91590e0909b21ac708","edits":[{"start":18974,"newLength":407,"newSHA":"846e4b498a5c3b9e0fcf73ed56224867f0710b4a9f9db8a3424c87c0108fddea","oldBase64":""},{"start":19887,"newLength":105,"newSHA":"ef081be49c6a40000d41c95f6bd861fbc39f758b90f9be0e2d38bc5fba464d9d","oldBase64":""},{"start":32100,"newLength":1595,"newSHA":"a6cd825cd56054b9ed0595971886e8eb2aae5f3c233fc9b1854b7a2e7085d767","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"c800ed81199b0549b8b6cc19afc730e91271d4489f9a841cd5c07f7180332c17","revisedSHA":"f434da7113202611ec6ca25401f8be82ea4848122b164fd93c3cc50aa17d3043","edits":[{"start":10620,"newLength":190,"newSHA":"e9781752a56493a802bb0db3d8adb4db7fa4f231ccb1d59f6a8f4d5ee457a989","oldBase64":""},{"start":11967,"newLength":138,"newSHA":"d420f4fe1837d2e6657e91cb68b1880a26e981f8cc1172e743c5e62f617e8dfa","oldBase64":""},{"start":18707,"newLength":99,"newSHA":"86e7c0e2224310a1e0983e5ac11aca937db6167eb26e93e913888378b85194b1","oldBase64":""},{"start":19158,"newLength":1162,"newSHA":"2ca72e097653df5042c7e3bcfab865070c568b343c6dc1d73804d089da714145","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_actor_r.ts","oldSHA":"3148e95ae9514184a69e2e0c52178ddc3c9322b0e2307ae29fcb9a66160bf89d","revisedSHA":"71cf4f0558a6593c27a99ce284fe850ed7c08e1fccd2caac7cda2f59af2d690a","edits":[{"start":509,"newLength":173,"newSHA":"c705cd23768c8c8f90ca178c408f905343d53dc642060c88b443077eafdb84b5","oldBase64":""},{"start":1592,"newLength":154,"newSHA":"06f280812b6ac2721a71f1e5f6ca8beaf63c3d1de593a561434b4eb8c2becfff","oldBase64":""},{"start":14896,"newLength":529,"newSHA":"995147c90112082b83a59181215d055cea7ca0b4dc3c1f5cd084ba9f11f92698","oldBase64":"IGNvbnN0cnVjdG9yKGRldmljZTpEZXZpY2UsaW5wdXRzOkFjdG9yUklucHV0cyxvcHRpb25zOkFjdG9yUk9wdGlvbnMpewo="},{"start":16862,"newLength":508,"newSHA":"303d4c6db155f9e1db581d93ed0bf5811c6df49f202791d5398c3b32fb3ae1c4","oldBase64":"ICAgICYmZ29vZChpbnB1dHMuc3RhdGVzLG4qNikmJmlucHV0cy5zdGF0ZXMuZXZlcnkoeD0+eD49LTEmJng8PTEpJiZnb29kKGlucHV0cy5hY3Rpb25zLG4qMikmJmlucHV0cy5hY3Rpb25zLmV2ZXJ5KHg9Png+PS0xJiZ4PD0xKQogICAgJiZnb29kKGlucHV0cy5zY29yZXMsbikmJmlucHV0cy5zY29yZXMuZXZlcnkoeD0+eD49MCYmeDw9MSkmJmdvb2QoaW5wdXRzLnBhcmFtcyxQKSYmZ29vZChpbnB1dHMubW9tZW50cyxQKSYmZ29vZChpbnB1dHMudmFyaWFuY2VzLFApJiZpbnB1dHMudmFyaWFuY2VzLmV2ZXJ5KHg9Png+PTApKTsK"},{"start":17467,"newLength":0,"newSHA":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855","oldBase64":"ICBjb25zdCB0ZWFjaGVyPW5ldyBGbG9hdDMyQXJyYXkoOSpuKTsKICB0aGlzLmZyb3plblNjb3Jlcz1pbnB1dHMuc2NvcmVzLnNsaWNlKCk7CiAgZm9yKGxldCBpPTA7aTxuO2krKyl7dGVhY2hlci5zZXQoaW5wdXRzLnN0YXRlcy5zdWJhcnJheSg2KmksNippKzYpLDkqaSk7dGVhY2hlci5zZXQoaW5wdXRzLmFjdGlvbnMuc3ViYXJyYXkoMippLDIqaSsyKSw5KmkrNik7dGVhY2hlcls5KmkrOF09dGhpcy5mcm96ZW5TY29yZXNbaV07fQo="},{"start":17663,"newLength":1203,"newSHA":"0eca6bcfd8099daa7e9c0935c1ef957f5cc87e777147b5e5fa0aa2da4257103b","oldBase64":"ICAgZm9yKGNvbnN0IHNwZWMgb2YgdGhpcy5yZXNlcnZhdGlvbi5idWZmZXJzKXtjb25zdCBiPWRldmljZS5jcmVhdGVCdWZmZXIoe3NpemU6c3BlYy5zaXplLHVzYWdlOnNwZWMudXNhZ2V9KTt0aGlzLmJ1ZmZlcnMuc2V0KHNwZWMubmFtZSxiKTt0aGlzLmNvdW50ZXJzLmJ1ZmZlcnNDcmVhdGVkKys7dGhpcy5jb3VudGVycy5hbGxvY2F0ZWRCeXRlcys9c3BlYy5zaXplO30KICAgdGhpcy53cml0ZSgidGVhY2hlciIsdGVhY2hlcik7dGhpcy5jb3VudGVycy50ZWFjaGVyVXBsb2FkcysrO3RoaXMud3JpdGUoIm5ldHdvcmsiLG5ldHdvcmspOwogIH1jYXRjaHt0aGlzLmNsb3NlKCk7dGhyb3cgbmV3IFJWSUVycm9yKCJjb21wdXRlX2ZhaWxlZCIpO30K"}]},{"path":"tests/unit/f7/webgpu_rvi_physical_session.test.ts","oldSHA":"bfa9f9a9fac38e21081044e1e8388dc8ee2b89ee5e4670510c6d9255e08b3455","revisedSHA":"54fc29e6f128430d615a50cc59ee50658dce3434117f45add5288d67d3adebe3","edits":[{"start":1287,"newLength":1107,"newSHA":"2cac86d02bcb83f9e418968c737686302396e07d4c050c773ebe3e4e3434765f","oldBase64":""},{"start":2503,"newLength":138,"newSHA":"453a7d07fa23707deb205e596b61eb603c8f7f5db6a7ec8b4a74ea16eb9d1b4d","oldBase64":"IGNvbnN0IG9sZD1yZWFkKCJvcHRpbWFsX3dlYmdwdV9ydmlfc2VsZWN0aXZlX3RyYWluX3Nlc3Npb24udHMiKSxub3c9cmVhZCgib3B0aW1hbF93ZWJncHVfcnZpX3BoeXNpY2FsX3Nlc3Npb24udHMiKTsK"}]}] as const;
test("RVA05 additive seams reverse exactly to all four historical SHA pins",()=>{
 for(const pin of reverseRanges){
  let source=new TextEncoder().encode(readFileSync(new URL("../../../"+pin.path,import.meta.url).pathname,"utf8"));
  assert.equal(sha(source),pin.revisedSHA,pin.path);
  for(const edit of [...pin.edits].reverse()){
   assert.equal(sha(source.subarray(edit.start,edit.start+edit.newLength)),edit.newSHA,pin.path);
   const previous=Uint8Array.from(atob(edit.oldBase64),c=>c.charCodeAt(0));
   const restored=new Uint8Array(source.length-edit.newLength+previous.length);
   restored.set(source.subarray(0,edit.start));restored.set(previous,edit.start);
   restored.set(source.subarray(edit.start+edit.newLength),edit.start+previous.length);source=restored;
  }
  assert.equal(sha(source),pin.oldSHA,pin.path);
 }
});
