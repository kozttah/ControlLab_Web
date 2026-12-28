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
  source=restoreSetup(source,pin.path);
  source=restoreFused(source,pin.path);
  source=restoreR2(source,pin.path);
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

// RVA07C exact pre-R80 source normalization; old R2 byte reversal unchanged.
const R80Pins=[{"path":"web/worker/optimal_webgpu_rvi_selective_train.ts","oldSHA":"2080f22369304f5614f2ebe10826b829964552244150eb91590e0909b21ac708","revisedSHA":"8ddc779b5210b2151be7d6d37929d74965e786ccdc7c99dbf4bc439a094832d6","edits":[{"start":19099,"newLength":604,"newSHA":"7462a3f2f5510377f02cfe67c33aac16efeea06cfd61a7c9b58b59bd2265449e","oldBase64":""},{"start":19744,"newLength":18,"newSHA":"319a04975886475ccf611983ce32ad7655e5c88526ad183bc56e945eb9a8801f","oldBase64":""},{"start":34317,"newLength":2218,"newSHA":"c989be7a331d0f2ed338b566ebccd01d2611aef4d462befd68f9345c7290fdbc","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"f434da7113202611ec6ca25401f8be82ea4848122b164fd93c3cc50aa17d3043","revisedSHA":"45b40dc87ec459f638f99aa86a6504001e55ad308073dbd9d4a96877d84aec7b","edits":[{"start":20320,"newLength":994,"newSHA":"d9db0cfde8888e629a1c5da120726b7702d39b3f8000b448ba55d64453a6518d","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_actor_r.ts","oldSHA":"71cf4f0558a6593c27a99ce284fe850ed7c08e1fccd2caac7cda2f59af2d690a","revisedSHA":"d0d886f27e19fd000df535b611856d07ee6b0e62ab6a0e5bd68a2039403f3efe","edits":[{"start":546,"newLength":67,"newSHA":"acd41114f9023d6437726c1589adb76afe15d44a76cd9c924dcaf70257d70ea0","oldBase64":""},{"start":2563,"newLength":319,"newSHA":"f803306f7bce0cd92054e63246809e7ed10dc2f09fef799904dd8b84ed9063ff","oldBase64":"IHJlcXVpcmVUaGF0KE51bWJlci5pc1NhZmVJbnRlZ2VyKHJvd3MpJiZyb3dzPj0xJiZyb3dzPD1OJiZ0eXBlb2YgYXVkaXQ9PT0iYm9vbGVhbiIpOwo="},{"start":15085,"newLength":136,"newSHA":"701d0a0e0fbb0f69bde7b5278e3b7ecee201b5efa2786abe46dd160f03fdeadf","oldBase64":"IHByaXZhdGUgY2xvY2s6bnVtYmVyO3ByaXZhdGUgZXBvY2g9MDtwcml2YXRlIGxhc3RTdGF0ZTpVaW50MzJBcnJheTsK"},{"start":15557,"newLength":284,"newSHA":"387b021a8d3baac48b87c2c36fe9990dd38cbf8a4039e6795b79ff904ec0aeea","oldBase64":""},{"start":15949,"newLength":143,"newSHA":"27c2f4dc56f6fc8f67b75e4091cf6531835b2b604105e92a690610b0caf3f712","oldBase64":"IGNvbnN0cnVjdG9yKGRldmljZTpEZXZpY2UsaW5wdXRzOkFjdG9yUklucHV0c3xBY3RvclJUcmFuc2ZlcnJlZElucHV0cyxvcHRpb25zOkFjdG9yUk9wdGlvbnMsdHJhbnNmZXI/Ok5hdGl2ZVRlYWNoZXJUcmFuc2Zlcil7Cg=="},{"start":16254,"newLength":368,"newSHA":"105e7987015774b3999a36343008571dee2e4d53247cc3f491cc2e86660193c2","oldBase64":"ICB0aGlzLnJvd3M9aW5wdXRzLnJvd3M7dGhpcy5hdWRpdD1vcHRpb25zLmF1ZGl0PT09dHJ1ZTt0aGlzLnJlc2VydmF0aW9uPWFjdG9yUlJlc2VydmF0aW9uKHRoaXMucm93cyx0aGlzLmF1ZGl0KTsK"},{"start":17633,"newLength":154,"newSHA":"5d0b89a259b29f0271ac4e6280fdb5a3c6b610beec395848e5dddf3db3cadccd","oldBase64":"ICByZXF1aXJlVGhhdChoYXNoKGlucHV0cy5jcml0aWNIYXNoKSYmaGFzaChpbnB1dHMudGVhY2hlckhhc2gpJiZOdW1iZXIuaXNTYWZlSW50ZWdlcihpbnB1dHMuY2xvY2spJiZpbnB1dHMuY2xvY2s+PTAmJmlucHV0cy5jbG9jaytiYXRjaGVzPD1NQVhfQ0xPQ0sK"},{"start":18210,"newLength":89,"newSHA":"bdc119b131d77ba084c71f9366c9a4423cfd5454ea8144a12ddde5d99f1a1cbf","oldBase64":"ICBlbHNlIHJlcXVpcmVUaGF0KG49PT1OJiZpbnB1dHMuY2xvY2s9PT0wKTsK"},{"start":18744,"newLength":94,"newSHA":"e8d08b52fe2b51ab8ca99255104f59c1a5a109b1847e97ab7f3e6698d7b33580","oldBase64":"ICAgIGNvbnN0IG93bmVkPWNsYWltTmF0aXZlVGVhY2hlcih0cmFuc2ZlcixkZXZpY2UsdGhpcy5jcml0aWNIYXNoLHRoaXMudGVhY2hlckhhc2gpOwo="},{"start":26903,"newLength":77,"newSHA":"bbcbb6cab37e28f0139c1f125aa71945c0619da5c364593c8d507a44694f1af9","oldBase64":"ICByZXF1aXJlVGhhdCh0aGlzLmNsb2NrK2JhdGNoZXM8PU1BWF9DTE9DSyYmdGhpcy5lcG9jaDxNQVhfRVBPQ0hTKTsK"}]},{"path":"web/worker/optimal_webgpu_rva_actor_handoff.ts","oldSHA":"d77d80bdbbc3f51f51c9b523151641f049c4c20245d34ccb250d7eb4799e9ab9","revisedSHA":"dfa9f5db0c03ec9b89b26e5420275d17c0d0e303858164d3ff6b90b063d1738f","edits":[{"start":393,"newLength":90,"newSHA":"b0ef52aac791131956595cb5f1f1c8c6bbefb5042ea5d5102823dc229170e8e6","oldBase64":"aW1wb3J0IHR5cGUge0ZpbmFsVGVhY2hlckxlYXNlfSBmcm9tICIuL29wdGltYWxfd2ViZ3B1X3J2aV9zZWxlY3RpdmVfdHJhaW4udHMiOwo="},{"start":567,"newLength":44,"newSHA":"3b2280bfe436b756d5d5d562a871cf2aeef26ade748b3c1a4f2d4c554d3dc430","oldBase64":"ZXhwb3J0IGNvbnN0IENPTVBPU0VfTEFZT1VUPU9iamVjdC5mcmVlemUoewo="},{"start":839,"newLength":42,"newSHA":"5bf19124c88b7fc8beaffc225e277be29bdf91641afbadd7c40aa087caba4df0","oldBase64":""},{"start":1170,"newLength":441,"newSHA":"77cac22d68ab37be33c6572573a3495dffb6964573bef950900c9860fa9594cf","oldBase64":"Y29uc3QgTD1DT01QT1NFX0xBWU9VVDsK"},{"start":1890,"newLength":34,"newSHA":"b52f9a333d163d022e7fd5c73ed5da8ac93aaee2e32c110b51f2e8643b19d655","oldBase64":"Y29uc3QgY29tcGFjdFNoYWRlcj1gCg=="},{"start":2717,"newLength":36,"newSHA":"f09dbaee1bf8eaab8f64705718d6412ea905a1f246f6818a78279db145f0bda9","oldBase64":"Y29uc3QgdmFsaWRhdG9yU2hhZGVyPWAK"},{"start":5263,"newLength":281,"newSHA":"8356502587a6fb003e9d48c1cc1884fb94a50227f1cc08475eddbf06bc0c48bf","oldBase64":"ZXhwb3J0IGZ1bmN0aW9uIHByZXBhcmVSVkFIYW5kb2ZmU2hhZGVycygpe3JldHVybiB7cnZhX2NvbXBhY3Q6Y29tcGFjdFNoYWRlcixydmFfdmFsaWRhdGVfc291cmNlOnZhbGlkYXRvclNoYWRlcn07fQo="},{"start":5698,"newLength":153,"newSHA":"86884ceeb5cc231391e5373455cba4e5e3da39c2c72086cbae97c55804ca11d8","oldBase64":"dHlwZSBDbGFpbT17ZGV2aWNlOkRldmljZTtidWZmZXI6QnVmZmVyO3Njb3JlczpGbG9hdDMyQXJyYXk7Y3JpdGljSGFzaDpzdHJpbmc7dGVhY2hlckhhc2g6c3RyaW5nO2xlYXNlOkZpbmFsVGVhY2hlckxlYXNlO3Rha2U6KCk9PnZvaWR9Owo="},{"start":6072,"newLength":328,"newSHA":"a9a4b7904ca5f99fcdd859a95c4bff46219217eb78b8958299eaa09be520a312","oldBase64":"ZXhwb3J0IGZ1bmN0aW9uIGNsYWltTmF0aXZlVGVhY2hlcih0aWNrZXQ6TmF0aXZlVGVhY2hlclRyYW5zZmVyLGRldmljZTpEZXZpY2UsY3JpdGljSGFzaDpzdHJpbmcsdGVhY2hlckhhc2g6c3RyaW5nKXsKIGVuc3VyZSh0aWNrZXQhPT1udWxsJiZ0eXBlb2YgdGlja2V0PT09Im9iamVjdCIpO2NvbnN0IGM9Y2xhaW1zLmdldCh0aWNrZXQpO2Vuc3VyZShjIT09dW5kZWZpbmVkJiZjLmRldmljZT09PWRldmljZSYmYy5jcml0aWNIYXNoPT09Y3JpdGljSGFzaCYmYy50ZWFjaGVySGFzaD09PXRlYWNoZXJIYXNoKTsK"},{"start":6761,"newLength":248,"newSHA":"20e7f9c500a3025e4bf16f2923a4589f33c3063f372450dfca865f2efbbd9df4","oldBase64":"IHByaXZhdGUgcmVhZG9ubHkgbGVhc2U6RmluYWxUZWFjaGVyTGVhc2U7cHJpdmF0ZSByZWFkb25seSBkZXZpY2U6RGV2aWNlO3ByaXZhdGUgcmVhZG9ubHkgYWxsb2NhdGlvbnM6QnVmZmVyW109W107Cg=="},{"start":7409,"newLength":609,"newSHA":"015a3064c30b2afa8c6c5b92f471a7a03469cad49982d95db571eccf4ff66b09","oldBase64":"IGNvbnN0cnVjdG9yKGxlYXNlOkZpbmFsVGVhY2hlckxlYXNlLG1heEJ5dGVzOm51bWJlcixhdWRpdDpib29sZWFuKXsKICB0aGlzLmxlYXNlPWxlYXNlO3RoaXMuZGV2aWNlPWxlYXNlLmRldmljZTtsZWFzZS5jaGVjaygpOwogIGVuc3VyZSh0eXBlb2YgYXVkaXQ9PT0iYm9vbGVhbiImJk51bWJlci5pc1NhZmVJbnRlZ2VyKG1heEJ5dGVzKSYmbWF4Qnl0ZXM8PUNPTVBPU0VfUkVTRVJWQVRJT04ubWF4aW11bUJ5dGVzJiZtYXhCeXRlcz49KGF1ZGl0P0NPTVBPU0VfUkVTRVJWQVRJT04uYXVkaXRCeXRlczpDT01QT1NFX1JFU0VSVkFUSU9OLmxlYW5CeXRlcyksInJlc291cmNlX2xpbWl0Iik7Cg=="},{"start":10631,"newLength":141,"newSHA":"038fbb436a802443bc771f243eaa402b6e7c23fe8526d8b46b518dd5d9d7306e","oldBase64":"ICBhd2FpdCB0aGlzLm9wZXJhdGlvbihhc3luYygpPT57Y29uc3QgbD10aGlzLmxlYXNlLHNoPXByZXBhcmVSVkFIYW5kb2ZmU2hhZGVycygpOwo="},{"start":11519,"newLength":152,"newSHA":"f5f7bd867ed52258a60e356f6134c8b536cafc44df3c1585b8a247c7ef0f6f28","oldBase64":"ICB0aGlzLmNoZWNrKCk7ZW5zdXJlKHRoaXMuaW5pdGlhbGl6ZWQmJnRoaXMuY29tcGFjdCYmdGhpcy52YWxpZGF0b3IpO2NvbnN0IGw9dGhpcy5sZWFzZSxlPXRoaXMuZGV2aWNlLmNyZWF0ZUNvbW1hbmRFbmNvZGVyKCk7Cg=="},{"start":12751,"newLength":140,"newSHA":"45ecd3d1726bdb6f8dcf6448ce159f5cf7ac19c28f59d8b245565f6b5e02641b","oldBase64":"ICAgY29uc3Qgc3RhdHVzPW5ldyBVaW50MzJBcnJheShyZXN1bHQuYnVmZmVyLEwuc3RhdHVzT2Zmc2V0LDgpO2Vuc3VyZShzdGF0dXMuZXZlcnkoKHYsaSk9PnY9PT1DT01QT1NFX1NUQVRVU1tpXSksImludmFsaWRfcmVhZGJhY2siKTsK"},{"start":13568,"newLength":130,"newSHA":"663f9f9c34a9df60d46c34ac4cafe669d713ffdb6dd6b6aad89d1829f3ebbad8","oldBase64":"ICB0aGlzLmNoZWNrKCk7ZW5zdXJlKCF0aGlzLmJlZm9yZSYmIXRoaXMubW92ZWQpO3JldHVybiB0aGlzLm9wZXJhdGlvbihhc3luYygpPT57Y29uc3QgYnl0ZXM9YXdhaXQgdGhpcy5zZWFsKHRydWUpOwo="},{"start":14418,"newLength":461,"newSHA":"9068b4259530a9896c41b7a04776f6ea9ea6ccfdacfe235c8d479ff209659bb9","oldBase64":"ICBjb25zdCB0aWNrZXQ9T2JqZWN0LmZyZWV6ZSh7fSkgYXMgTmF0aXZlVGVhY2hlclRyYW5zZmVyLGRhdGE9bmV3IEZsb2F0MzJBcnJheSh0aGlzLmJlZm9yZS5idWZmZXIsMCw5KkEpLHNjb3Jlcz1GbG9hdDMyQXJyYXkuZnJvbSh7bGVuZ3RoOkF9LChfLGopPT5kYXRhWzkqais4XSk7CiAgdGhpcy50aWNrZXQ9dGlja2V0O2NsYWltcy5zZXQodGlja2V0LHtkZXZpY2U6dGhpcy5kZXZpY2UsYnVmZmVyOnRoaXMudGVhY2hlcixzY29yZXMsY3JpdGljSGFzaCx0ZWFjaGVySGFzaCxsZWFzZTp0aGlzLmxlYXNlLHRha2U6KCk9Pnt0aGlzLmNoZWNrKCk7ZW5zdXJlKCF0aGlzLm1vdmVkJiZ0aGlzLnRpY2tldD09PXRpY2tldCk7dGhpcy5tb3ZlZD10cnVlO3RoaXMuY291bnRlcnMudGVhY2hlclRyYW5zZmVycysrO319KTtyZXR1cm4gdGlja2V0Owo="}]},{"path":"tests/unit/f7/webgpu_rvi_physical_session.test.ts","oldSHA":"54fc29e6f128430d615a50cc59ee50658dce3434117f45add5288d67d3adebe3","revisedSHA":"306ca8fac7687f3027e9ecaf129c11f95d25463e9c22b18b42dd415d30ad4791","edits":[{"start":1977,"newLength":354,"newSHA":"651465382ee557691ee0ccd3b05bea163ec27f8b74a8ceb75b27bbc4caf586a0","oldBase64":""}]}] as const;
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

// Experimental fused route: reverse only exact hashed edits to the accepted bytes.
const FusedPins=[{"path":"web/worker/optimal_webgpu_actor_r.ts","oldSHA":"d0d886f27e19fd000df535b611856d07ee6b0e62ab6a0e5bd68a2039403f3efe","revisedSHA":"74256c0913d412caf4ba59a3445c827f430bf30486f3f9cfbf6e03e8deec08b2","edits":[{"start":546,"newLength":76,"newSHA":"33696d6f131cc21b6cd7b57f850d6ecdc29f4ddb73d2fe6057f3f312e98f174b","oldBase64":""},{"start":15161,"newLength":167,"newSHA":"46f55ab93b12dc65a55268e4e3da608ffe97c99754a1f69f85ee9b5c347447a9","oldBase64":"IHByaXZhdGUgcmVhZG9ubHkgbWF4Q2xvY2s6bnVtYmVyO3ByaXZhdGUgcmVhZG9ubHkgbWF4RXBvY2hzOm51bWJlcjtwcml2YXRlIGNsb2NrOm51bWJlcjtwcml2YXRlIGVwb2NoPTA7cHJpdmF0ZSBsYXN0U3RhdGU6VWludDMyQXJyYXk7Cg=="},{"start":15948,"newLength":415,"newSHA":"c0cf120b36e4cf5ae208076ce7ac322cfbe73e4435d2559c1e1e0d616b96d55e","oldBase64":""},{"start":16471,"newLength":155,"newSHA":"b95f486bd6c43fe331fc067abe57efca5504f98dc316bdce55691a49b2ab6ce5","oldBase64":"IGNvbnN0cnVjdG9yKGRldmljZTpEZXZpY2UsaW5wdXRzOkFjdG9yUklucHV0c3xBY3RvclJUcmFuc2ZlcnJlZElucHV0cyxvcHRpb25zOkFjdG9yUk9wdGlvbnMsdHJhbnNmZXI/Ok5hdGl2ZVRlYWNoZXJUcmFuc2ZlcixyODBTZWVkPzpudW1iZXIpewo="},{"start":16788,"newLength":111,"newSHA":"45178e88b2d13f98a2368de928e6374b55562816a5d36c5e6be88471eddd1f5b","oldBase64":""},{"start":22705,"newLength":72,"newSHA":"72fc753e2cd2ef290ee4e61021d0508371f788988a682d822e987b492229d214","oldBase64":"ICAgY29uc3Qgc2hhZGVyPXByZXBhcmVBY3RvclJTaGFkZXJzKHRoaXMuYXVkaXQpOwo="},{"start":23531,"newLength":478,"newSHA":"533615843b532544bdd4fb7005038e0076755d38a0b8c591aca3cfaadc57f77f","oldBase64":""},{"start":29014,"newLength":344,"newSHA":"7294ddb5e7bcb88f5c1c84afcb983b5f89952dd53e0563caec9f40705f190c11","oldBase64":"ICAgIHRoaXMucGFzcyhlLCJhY3Rvcl9mb3J3YXJkX3ZqcCIsMSk7dGhpcy5wYXNzKGUsImFjdG9yX3JlZHVjZSIsTWF0aC5jZWlsKFAvNjQpKTsKICAgIHRoaXMucGFzcyhlLCJhY3Rvcl9kZWNpZGUiLDEpO3RoaXMucGFzcyhlLCJhY3Rvcl9hZGFtIixNYXRoLmNlaWwoUC82NCkpOwogICAgaWYodGhpcy5hdWRpdCl0aGlzLnBhc3MoZSwiYWN0b3JfYXVkaXRfcG9zdCIsTWF0aC5jZWlsKDMqUC82NCkpOwogICAgdGhpcy5wYXNzKGUsImFjdG9yX2FkdmFuY2UiLDEpOwo="}]}] as const;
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

// Private setup experiment: reverse only exact hashed edits to accepted bytes.
const SetupPins=[{"path":"web/worker/optimal_webgpu_rvi_selective_train.ts","oldSHA":"8ddc779b5210b2151be7d6d37929d74965e786ccdc7c99dbf4bc439a094832d6","revisedSHA":"a5a340d53b13af38b8d8cebc9faead2df10083aec0f2c05d51cdd51712f192e0","edits":[{"start":0,"newLength":63,"newSHA":"73eec13cba68e927b6e5f17b6a705a7e28eff207b756e746c3bd2b2b2b53bf97","oldBase64":""},{"start":11866,"newLength":174,"newSHA":"7d200f2470d908b1c55dbe9c8f4ed5f4bbfe66cd7b17fbf97ae71b7dd8320787","oldBase64":"IHByaXZhdGUgcmVhZG9ubHkgZGV2aWNlOkRldmljZTsgcHJpdmF0ZSByZWFkb25seSBidWZmZXJzOkJ1ZmZlcltdPVtdOyBwcml2YXRlIHJlYWRvbmx5IG1vZHVsZXM6U2VsZWN0aXZlUHJlcGFyZWRbJ21vZHVsZXMnXTsK"},{"start":12590,"newLength":161,"newSHA":"a13c28959557583f444df01737f8884a010639b22c0bc8e7cd8623b8c358bea2","oldBase64":"ICB0aGlzLmRldmljZT1kZXZpY2U7dGhpcy5tYXhSb3dzPUM7dGhpcy5hbGxvY2F0ZWRCeXRlcz1ieXRlczt0aGlzLmNvdW50ZXJzLmFsbG9jYXRlZEJ5dGVzPWJ5dGVzO3RoaXMubW9kdWxlcz17Li4ucC5tb2R1bGVzfTsK"},{"start":14945,"newLength":181,"newSHA":"f7567f41ee1469b92a4f45ad132c7d0960d0d32cd617be792515312c4606f5cf","oldBase64":"IGFzeW5jIGluaXQoc2lnbmFsPzpBYm9ydFNpZ25hbCx0aW1lb3V0TXM9MzAwMDApewo="},{"start":15327,"newLength":900,"newSHA":"2a8cf13ff705fd3b4f135491582aff8b0bca7a4970ce2568ae8fcf7b715fb76a","oldBase64":""},{"start":16754,"newLength":5,"newSHA":"c41c47a088a77750b348024fd7eb4420d0097a573aebaf26a604c1176febae76","oldBase64":""},{"start":17245,"newLength":466,"newSHA":"e13340bba045076347f3009fdc4cc7163cb25690367cf5728f79b66d9970ecb1","oldBase64":""},{"start":18098,"newLength":5,"newSHA":"c41c47a088a77750b348024fd7eb4420d0097a573aebaf26a604c1176febae76","oldBase64":""},{"start":25143,"newLength":290,"newSHA":"03b4ee6f7ffa926934108b7b48d2a75cd39323b4361e60da950191bb814cef36","oldBase64":"IGFzeW5jIGluaXQodGltZW91dE1zPTc1MDAwKXsKICB0aGlzLmNoZWNrKCk7cmVxdWlyZVRoYXQoIXRoaXMuaW5pdGlhbGl6ZWQpO2NvbnN0IGI9dGhpcy5idWZmZXJzLGc9dGhpcy5rZXJuZWwudHJhaW5pbmdCdWZmZXJzKCksc2hhZGVycz1wcmVwYXJlU2VsZWN0aXZlVHJhaW5pbmdTaGFkZXJzKHRoaXMuZ3JhcGhOb2Rlcyk7Cg=="},{"start":26470,"newLength":919,"newSHA":"6a46f99d864ac666c04939aa116f93e86dda862d17dfb54e479fe9f36606886a","oldBase64":""},{"start":28226,"newLength":5,"newSHA":"c41c47a088a77750b348024fd7eb4420d0097a573aebaf26a604c1176febae76","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"45b40dc87ec459f638f99aa86a6504001e55ad308073dbd9d4a96877d84aec7b","revisedSHA":"dd8a8c4f56186c8a0e3546fe96abfc2cbe789d29b59a589559ee31deba26ba46","edits":[{"start":0,"newLength":115,"newSHA":"c0b0e98ecbcaadde02baf05c88d971a2bfaad7705dcc513f38d970a7bf6813ba","oldBase64":""},{"start":1249,"newLength":193,"newSHA":"871b2e49b02ea2257dbb2800b905d6a3e3582b6d74595b2eef6b1d4b42b708d0","oldBase64":"ZXhwb3J0IGludGVyZmFjZSBSVklPcHRpb25ze2NhcGFjaXR5Om51bWJlcjttYXhCeXRlczpudW1iZXI7c2lnbmFsPzpBYm9ydFNpZ25hbDthbGxvd1NvZnR3YXJlRGlhZ25vc3RpYz86Ym9vbGVhbjtpbml0VGltZW91dE1zPzpudW1iZXI7cnVuVGltZW91dE1zPzpudW1iZXJ9Cg=="},{"start":12080,"newLength":81,"newSHA":"3544dd7f511d8bd7ad42a2f43a7e02d51c4d08d7aa37719b5e9e8dd1c9aa0f56","oldBase64":"IHJlYWRvbmx5IHNvZnR3YXJlRGlhZ25vc3RpYzpib29sZWFuOwo="},{"start":12299,"newLength":486,"newSHA":"cf9848a42a3fda60d55c49074c14a96b93eae35ff2487ebf6935ffabe18d63c1","oldBase64":"IGNvbnN0cnVjdG9yKHB5OlB5b2RpZGVJbnRlcmZhY2VMaWtlLHJlZ2lzdHJ5OlB5UHJveHlSZWdpc3RyeSxkZXZpY2U6RGV2aWNlLHBhaXI6VHJhaW5lclBhaXIsZDpEZXNjLG93bmVyOnN0cmluZyx0b2tlbjpzdHJpbmcsb3B0aW9uczpSVklPcHRpb25zLHNvZnR3YXJlOmJvb2xlYW4sdXBkYXRlczoyfDQwKXsKICB0aGlzLnB5PXB5O3RoaXMucmVnaXN0cnk9cmVnaXN0cnk7dGhpcy5kZXZpY2U9ZGV2aWNlO3RoaXMucGFpcj1wYWlyO3RoaXMuaWRlbnRpdHk9ZC5pZGVudGl0eTt0aGlzLm93bmVyPW93bmVyO3RoaXMudG9rZW49dG9rZW47dGhpcy5vcHRpb25zPXsuLi5vcHRpb25zfTt0aGlzLmNoZWNrcG9pbnQ9ZC5jaGVja3BvaW50O3RoaXMuc29mdHdhcmVEaWFnbm9zdGljPXNvZnR3YXJlO3RoaXMudXBkYXRlc0xpbWl0PXVwZGF0ZXM7Cg=="},{"start":22762,"newLength":357,"newSHA":"ab31278d397f88a9983ba1ffb17edfea3dde26a43367dad4d063e099a76a0ae8","oldBase64":""},{"start":23813,"newLength":203,"newSHA":"d1f096519f35ef1c7f9588d68a612a5416bc9a0ba933670c471c39ef82794816","oldBase64":"IGNvbnN0IGRlYWRsaW5lPXBlcmZvcm1hbmNlLm5vdygpK3RpbWVvdXQsYWRhcHRlcj1hd2FpdCBwZW5kaW5nKGdwdS5yZXF1ZXN0QWRhcHRlcigpLG9wdC5zaWduYWwsZGVhZGxpbmUpO2lmKCFhZGFwdGVyKXRocm93IG5ldyBSVklFcnJvcigiYWRhcHRlcl91bmF2YWlsYWJsZSIpOwo="},{"start":24372,"newLength":218,"newSHA":"91a6611608f0081adf95ade3db5ca31150680193c75925c2933661a1a5576053","oldBase64":"IGNvbnN0IGRldmljZT1hd2FpdCBwZW5kaW5nKGFkYXB0ZXIucmVxdWVzdERldmljZSgpLG9wdC5zaWduYWwsZGVhZGxpbmUsZD0+ZC5kZXN0cm95KCkpLG93bmVyPWdlbmVyYXRlVXVpZCgpO2xldCB0b2tlbjpzdHJpbmd8dW5kZWZpbmVkLHBhaXI6VHJhaW5lclBhaXJ8dW5kZWZpbmVkLHN1Y2Nlc3M9ZmFsc2U7Cg=="},{"start":24617,"newLength":367,"newSHA":"c0872b7ef2a7ca7cd1f1ce6ec0376105f4a5a3c018808ec4d169e3da93b22489","oldBase64":"ICBjb25zdCByZXN1bHQ9c3luYyhweSxyZWdpc3RyeSwoZ2V0LGNvbnZlcnQsY29weSk9Pntjb25zdCBmbj1nZXQoImJlZ2luX3J2dF9zZXNzaW9uIik7ZW5zdXJlKGZuLmNhbGxLd2FyZ3MpO2NvbnN0IHZhbHVlPWZuLmNhbGxLd2FyZ3MhKG93bmVyLGNvbnZlcnQocmF3KSx7bW9kZToibWFza19vbmx5IixjYXBhY2l0eTpDQVBBQ0lUWSxtYXhfYnl0ZXM6b3B0Lm1heEJ5dGVzLC4uLmxpbWl0cyhkZXZpY2UubGltaXRzKX0pO2NvbnN0IHQ9dHlwZW9mIHZhbHVlPT09InN0cmluZyI/dmFsdWU6Y29weSh2YWx1ZSk7aWYodHlwZW9mIHQ9PT0ic3RyaW5nIiYmZGlnZXN0KHQpKXRva2VuPXQ7cmV0dXJuIHQ7fSk7Cg=="},{"start":25052,"newLength":396,"newSHA":"b9efce1fac47c49654e909903fb004de32f135d3fd966e0e198ef37012f9258f","oldBase64":"ICBjb25zdCBkPXN5bmMocHkscmVnaXN0cnksKGdldCxfY29udmVydCxjb3B5KT0+Y29weShnZXQoInJ2dF9kZXNjcmlwdG9yIikob3duZXIsdG9rZW4pKSkgYXMgRGVzYztjb25zdCB1cGRhdGVzPXZhbGlkYXRlKGQscmF3LG93bmVyLHRva2VuISxvcHQsZGV2aWNlLmxpbWl0cyksaz1kLm1vZGVsLmlyLm5vZGVzLmxlbmd0aDsKICBjb25zdCByYXdCeXRlcz0obmFtZTpzdHJpbmcsbjpudW1iZXIpPT5zeW5jKHB5LHJlZ2lzdHJ5LChnZXQsX2NvbnZlcnQsY29weSk9PmJ5dGVBcnJheShjb3B5KGdldChuYW1lKShvd25lcix0b2tlbikpLG4pKTsK"},{"start":25789,"newLength":713,"newSHA":"1ba5c7ff83a2c3191ca3f089e97f9a7cde1b7c3fbb8ce0ed9cf26dbca9a1e816","oldBase64":"ICBwYWlyPWNyZWF0ZVNlbGVjdGl2ZVRyYWluZXIoe2RldmljZSxwcmVwYXJlZDpwcmVwYXJlU2VsZWN0aXZlKGQubW9kZWwsZC5ub21pbmFsLHBoeXNpY3MpLHBsYW46ZC5yZXNlcnZhdGlvbixzcGxpdHMsaW5pdGlhbCx1cGRhdGVzLHNpZ25hbDpvcHQuc2lnbmFsLHJ1blRpbWVvdXRNczpydW59KTsKICBlbnN1cmUocmVnaXN0cnkuYWN0aXZlUHJveGllcz09PTApO2F3YWl0IHBhaXIua2VybmVsLmluaXQob3B0LnNpZ25hbCxkZWFkbGluZS1wZXJmb3JtYW5jZS5ub3coKSk7Y2hlY2sob3B0LnNpZ25hbCk7CiAgZW5zdXJlKHJlZ2lzdHJ5LmFjdGl2ZVByb3hpZXM9PT0wKTthd2FpdCBwYWlyLnRyYWluZXIuaW5pdChkZWFkbGluZS1wZXJmb3JtYW5jZS5ub3coKSk7Y2hlY2sob3B0LnNpZ25hbCk7ZW5zdXJlKHJlZ2lzdHJ5LmFjdGl2ZVByb3hpZXM9PT0wKTsKICBzdWNjZXNzPXRydWU7cmV0dXJuIG5ldyBQcml2YXRlUlZUU2Vzc2lvbihweSxyZWdpc3RyeSxkZXZpY2UscGFpcixkLG93bmVyLHRva2VuISxvcHQsc29mdHdhcmUsdXBkYXRlcyk7Cg=="}]},{"path":"tests/unit/f7/webgpu_rvi_physical_session.test.ts","oldSHA":"306ca8fac7687f3027e9ecaf129c11f95d25463e9c22b18b42dd415d30ad4791","revisedSHA":"798b675ec11bfb3910da3a06ca94ea58e1e0058468cf8f09edc5f932898a7cae","edits":[{"start":1084,"newLength":207,"newSHA":"ee0bc335059182351f66446dadf791eaa1d8cbd43c2bd8ba49600555acf6423b","oldBase64":"Y29uc3QgcmVhZD0oZmlsZW5hbWU6c3RyaW5nKT0+cmVhZEZpbGVTeW5jKG5ldyBVUkwoIi4uLy4uLy4uL3dlYi93b3JrZXIvIitmaWxlbmFtZSxpbXBvcnQubWV0YS51cmwpLnBhdGhuYW1lLCJ1dGY4Iik7Cg=="},{"start":23721,"newLength":8384,"newSHA":"11c42dfe079b20d26a38b840cd2cd8951488328c83ed351fc1a7f58a2462c09d","oldBase64":""}]}] as const;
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
const RBScorePins=[{"path":"web/worker/optimal_webgpu_rvi_selective_train.ts","oldSHA":"a5a340d53b13af38b8d8cebc9faead2df10083aec0f2c05d51cdd51712f192e0","revisedSHA":"fed4d1782ef8257d4a6a9beacb2636fa46b01909e2c16fa99e399656b77ca5a4","edits":[{"start":11554,"newLength":60,"newSHA":"7dda7df2de8b005494418f8bca64606d070f26585e3659807ea5d584d3ac9ef7","oldBase64":""},{"start":18576,"newLength":340,"newSHA":"63b54ec24b4eb16666466dbaff8a78fba1d3891b64c113419205f708bed841d2","oldBase64":""},{"start":22023,"newLength":206,"newSHA":"088e0315273246c8b996249a1bb7d60972149aaf0fbcc871b06b55a178ed29cf","oldBase64":""},{"start":39821,"newLength":718,"newSHA":"77f954a18575c64190c52f88dd48bd7da37c780e01e40679b88eaff8cf043c69","oldBase64":""}]},{"path":"web/worker/optimal_webgpu_rvi_selective_train_session.ts","oldSHA":"dd8a8c4f56186c8a0e3546fe96abfc2cbe789d29b59a589559ee31deba26ba46","revisedSHA":"8cdd42d9b8756733d220ba56dd5b5382eff426a13998c41748adc0d7eec248d8","edits":[{"start":21573,"newLength":1064,"newSHA":"85d7bb84e1e2c69001a172925cc62ad37fda9ec3842987ed27825d90c155d95f","oldBase64":""}]},{"path":"tests/unit/f7/webgpu_rvi_physical_session.test.ts","oldSHA":"798b675ec11bfb3910da3a06ca94ea58e1e0058468cf8f09edc5f932898a7cae","revisedSHA":"4f4a489cf1e2cc713d82af811bf0c396a8454933e707d005b01fc6c7fb88cb7e","edits":[{"start":31385,"newLength":37,"newSHA":"13007136b39df94ae794a3d2b3b3fd7f36432375e31a94b02dcfee7a2773ab77","oldBase64":""},{"start":32142,"newLength":1963,"newSHA":"526b31827c4f5f4ae2c37f273f1248705f955ecd46361788639d555c1b9e6a09","oldBase64":""}]}] as const;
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
