import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {ResidentActorRB,ResidentRBHandoff,actorRBReservation,ACTOR_RB_LAYOUT as ABI,prepareActorRBShaders,validateRBPack,type RBMode} from "../../../web/worker/optimal_webgpu_actor_vi_rb.ts";
import {claimNativeTeacher,r80HandoffProfile} from "../../../web/worker/optimal_webgpu_rva_actor_handoff.ts";
import {prepareActorRShaders,ACTOR_R_PARAMS as P} from "../../../web/worker/optimal_webgpu_actor_r.ts";
import {r80Roster,type FinalTeacherRBLease,type Progress} from "../../../web/worker/optimal_webgpu_rvi_selective_train.ts";
import {prepareSelective,RVSPUncertain} from "../../../web/worker/optimal_webgpu_rvi_selective.ts";
import {RVIError,type Device,type Model} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";

const N=1536,K=90,PC=323,MAX=96*1024**2;
const sha=(x:Uint8Array)=>createHash("sha256").update(x).digest("hex");
const reason=(x:string)=>(e:unknown)=>e instanceof RVIError&&e.reason===x;
type Mem={size:number;data:ArrayBuffer;usage:number;destroyCalls:number;destroy:()=>void;mapAsync:()=>Promise<void>;getMappedRange:(o:number,n:number)=>ArrayBuffer;unmap:()=>void};
const u=(b:Mem)=>new Uint32Array(b.data),f=(b:Mem)=>new Float32Array(b.data);
const mem=(size:number,usage=140):Mem=>({size,data:new ArrayBuffer(size),usage,destroyCalls:0,destroy(){this.destroyCalls++;},mapAsync:async()=>{},getMappedRange(o,n){return this.data.slice(o,o+n);},unmap(){}});
const zeros=(n:number)=>Array(n).fill(0) as number[];
function scoreSource(){
 const model:Model={ir:{nodes:Array.from({length:K},()=>({opcode:0,a:-1,b:-1,c:0})),outputs:zeros(6),symbols:Array.from({length:8},(_,i)=>"s"+i)},dt:.18,substeps:1,
 params:[Array.from({length:6},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(1)),zeros(1)],
 state_lower:Array(6).fill(-1),state_upper:Array(6).fill(1),target_lower:Array(6).fill(-.3),target_upper:Array(6).fill(.3),center:zeros(6),scale:Array(6).fill(1),action_lower:[-1,-1],action_upper:[1,1]};
 const raw=[...zeros(K),...model.state_lower as number[],...model.state_upper as number[],...model.target_lower as number[],...model.target_upper as number[],...model.center as number[],...model.scale as number[],...model.action_lower as number[],...model.action_upper as number[],0,0,.18,.5,1/3,1/6];
 const hi=raw.map(Math.fround),lo=raw.map((v,i)=>Math.fround(v-hi[i]));return prepareSelective(model,[0,0],Float32Array.from([...hi,...lo]));
}
/** Structural transaction fixture only. No GPU mathematical result is mocked
 * as evidence: F9 exercises the actual WGSL separately in RVB06. */
function double(seed=0,options:{allocationFailure?:number;compileFailure?:boolean}={}){
 const [A,descent]=r80Roster(seed),L=r80HandoffProfile(seed).layout,created:Mem[]=[],events:{kind:string;name?:string;buffers?:Mem[];x?:number;dst?:Mem;src?:Mem;bytes?:number}[]=[];
 const source={split:mem(6*1632*4),current:mem(28*1632*4),active:mem(N*4),network:mem((3*PC+64)*4),model:mem((K+366)*4),physics:mem(2*(K+46)*4),metadata:mem(400*1632)};
 const score=scoreSource();f(source.model).set(score.stock.buffer);f(source.physics).set(score.physics);
 for(let i=0;i<N;i++){f(source.split)[6*i]=Math.fround(i/N);const o=24*i;f(source.current)[o+3]=1;
  if(i>0&&i<=A){u(source.active)[i-1]=i;f(source.current)[o]=.5;f(source.current)[o+1]=1;}else f(source.current)[o]=1;}
 let activeLease=true,loss!:()=>void,fail:"none"|"pack"|"uncertain"|"audit"="none";const lost=new Promise<void>(r=>{loss=r;});
 const binding=new Map<string,Mem[]>(),device={
  limits:{maxBufferSize:MAX,maxStorageBufferBindingSize:MAX,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},lost,
  queue:{writeBuffer(b:Mem,o:number,a:ArrayBufferView){assert.ok((b.usage&8)!==0);events.push({kind:"write",dst:b,bytes:a.byteLength});new Uint8Array(b.data,o,a.byteLength).set(new Uint8Array(a.buffer,a.byteOffset,a.byteLength));},submit(c:(()=>void)[][]){events.push({kind:"submit"});c.flat().forEach(fn=>fn());}},
  createBuffer({size,usage}:{size:number;usage:number}){if(created.length===options.allocationFailure)throw Error("allocation");const b=mem(size,usage);created.push(b);events.push({kind:"new",dst:b,bytes:size});b.mapAsync=async()=>{events.push({kind:"map",src:b});};return b;},
  createShaderModule:()=>({getCompilationInfo:async()=>({messages:options.compileFailure?[{type:"error"}]:[]})}),createBindGroupLayout:()=>({}),createPipelineLayout:()=>({}),
  createBindGroup:({entries}:{entries:{resource:{buffer:Mem}}[]})=>entries.map(e=>e.resource.buffer),createComputePipelineAsync:async({compute}:{compute:{entryPoint:string}})=>compute.entryPoint,
  createCommandEncoder(){
   const commands:(()=>void)[]=[];return {beginComputePass(){
    let name="",b:Mem[]=[];return {setPipeline(s:string){name=s;},setBindGroup(_i:number,group:Mem[]){b=group;binding.set(name,b);},dispatchWorkgroups(x:number){
     const op=name,buf=b;commands.push(()=>{events.push({kind:"dispatch",name:op,buffers:buf,x});
      if(op==="rva_compact"){
       const [s,c,a,d]=buf.map(u);for(let j=0;j<A;j++){const row=a[j],o=24*row,k=9*j;d.set(s.subarray(6*row,6*row+6),k);d[k+6]=c[o+21];d[k+7]=c[o+22];d[k+8]=c[o];}
      }
      if(op==="rva_validate_source"){
       const [s,c,a,m,n,d,status,w]=buf.map(u);let bad=false,count=0;for(let row=0;row<N;row++)if(f(buf[1])[24*row+1]===1){
        const j=count++,o=24*row,k=9*j;bad=bad||a[j]!==row||!s.subarray(6*row,6*row+6).every((v,i)=>v===d[k+i])||d[k+6]!==c[o+21]||d[k+7]!==c[o+22]||d[k+8]!==c[o];}
       for(let i=0;i<PC;i++){w[i]=m[K+43+i];bad=bad||w[i]!==n[i];}status.set([N,A,A,PC,3*PC,bad||count!==A?4:0,N-A,0]);
      }
      // Simulated all-zero epoch packets. This exercises only buffer ownership,
      // exact transaction ABI and skip/retention, not the shader math.
      if(op==="actor_rb_reduce"){f(buf[3]).fill(0);}
      if(op==="actor_rb_decide"){const p=u(buf[0]),pf=f(buf[0]),n=Math.min(64,p[0]-p[1]);pf[10]=0;p[11]+=28*n;p[23]+=n;p[28]+=n;p[32]+=n;p[33]=n;p[36]=n;}
      if(op==="actor_advance"){const p=u(buf[0]);p[1]+=Math.min(64,p[0]-p[1]);p[5]++;p[7]++;p[12]=0;}
      if(op==="actor_rb_pack"){
       const [pr,net,reduced,pack]=buf.map(u);pack.set(net,0);pack.set(reduced,3*P);pack.set(pr,6*P);
       if(fail==="pack")pack[6*P+39]=1;if(fail==="uncertain"){pack[6*P+4]=128;pack[6*P+31]=1;}
       if(binding.has("actor_rb_audit_post")){
        const wb=binding.get("actor_rb_audit_post")![4],av=u(wb),af=f(wb);av.fill(0);
        const order=u(binding.get("actor_rb_forward")![2]);
        for(let i=0;i<A;i++){const r=i*ABI.rowAuditWords;av[r]=order[i];av[r+8]=28;af[r+11]=.5;av[r+13]=1;af[r+42]=.5;af[r+43]=1;af[r+45]=1;af[r+66]=2;}
        for(let j=0;j<24;j++){const pos=A*ABI.rowAuditWords+j*ABI.batchAuditWords,n=Math.min(64,A-j*64);av[pos]=av[pos+1]=pr[3];av[pos+2]=n;av[pos+3]=j*64;av[pos+12]=n;av[pos+17]=n;av[pos+22]=28*n;av[pos+23]=n;av.set(net,pos+24);av.set(net,pos+24+3*P);}
        if(fail==="audit")av[0]=A;
       }
      }
     });
    },end(){}};
   },copyBufferToBuffer(src:Mem,ao:number,dst:Mem,bo:number,n:number){commands.push(()=>{assert.ok((src.usage&4)!==0&&(dst.usage&8)!==0);events.push({kind:"copy",src,dst,bytes:n});new Uint8Array(dst.data,bo,n).set(new Uint8Array(src.data,ao,n));});},finish:()=>commands};
  },destroy(){}
 };
 const d=device as unknown as Device,progress:Progress={processed:N,active:A,validation:0,unchanged:false,error:0,initial:7680,descent,initialVjp:A,finalVjp:A,batches:0,updates:40,clock:960,loss:0,noProposal:N-A,terminal:0,unguarded:A,resolved:0,unresolved:0,disagreement:0};
 const lease=Object.freeze({device:d,...source,rbSeed:seed,graphNodes:90,vjp:score.modules.vjp,progress:Object.freeze(progress),check(){if(!activeLease)throw new RVIError("closed");},wait:<T>(p:Promise<T>)=>p}) as unknown as FinalTeacherRBLease;
 return {A,L,device:d,source,lease,created,events,binding,expire:()=>{activeLease=false;},loss,setFail:(x:typeof fail)=>{fail=x;}};
}
function inputs(g:ReturnType<typeof double>,pre:Uint8Array){return {rows:g.A,params:new Float32Array(P),moments:Float32Array.from({length:P},()=>.1),variances:Float32Array.from({length:P},()=>.2),clock:0,criticHash:sha(pre.subarray(g.L.modelOffset,g.L.statusOffset)),teacherHash:sha(pre.subarray(0,g.L.teacherBytes))};}
test("RB exact F1 inventory/ABI and stock Adam, advance, MLP splice",()=>{
 assert.deepEqual(ABI,{progressWords:40,packWords:2068,packBytes:8272,rowAuditWords:168,batchAuditWords:3066,packProgress:2028});
 for(const seed of [0,9])for(const audit of [false,true]){
  const d=seed===9?1:0,plan=actorRBReservation(seed,audit);
  assert.equal(plan.deviceBytes,audit?2946660+1384*d:296292+40*d);
  assert.equal(plan.auditWords*4,audit?1325184+672*d:0);
  assert.equal(71437752+2504456+240*d+plan.totalBytes+2*1024**2,audit?95816472+8544*d:79914264+480*d);
 }
 assert.throws(()=>actorRBReservation(17),reason("unsupported_profile"));
 const old=prepareActorRShaders(true),next=prepareActorRBShaders(true,4);
 assert.equal(next.actor_adam,old.actor_adam);assert.equal(next.actor_advance,old.actor_advance);
 assert.ok(next.actor_rb_forward.includes("y[k]=tanh(raw)")&&next.actor_rb_forward.includes("model[40u+k]")&&next.actor_rb_forward.includes("model[42u+k]"));
 assert.ok(next.actor_rb_r_vjp.includes("2.*err/f32(n*2u)")&&next.actor_rb_b_vjp.includes("score_out[q+16u+k]*cache[48u+k]/f32(n)")&&next.actor_rb_b_vjp.includes("let hinge=gap>0."));
 assert.ok(next.actor_rb_reduce.includes("let g=gr+gb")&&next.actor_rb_decide.includes("if(flag==1u){atomicAdd(&pr[2],1u);}"));
 const reserved=new Set(("NULL Self abstract active alignas alignof as asm asm_fragment async attribute auto await become cast catch class co_await co_return co_yield coherent column_major common compile compile_fragment concept const_cast consteval constexpr constinit crate debugger decltype delete demote demote_to_helper do dynamic_cast enum explicit export extends extern external fallthrough filter final finally friend from fxgroup get goto groupshared highp impl implements import inline instanceof interface layout lowp macro macro_rules match mediump meta mod module move mut mutable namespace new nil noexcept noinline nointerpolation non_coherent noncoherent noperspective null nullptr of operator package packoffset partition pass patch pixelfragment precise precision premerge priv protected pub public readonly ref regardless register reinterpret_cast require resource restrict self set shared sizeof smooth snorm static static_assert static_cast std subroutine super target template this thread_local throw trait try type typedef typeid typename typeof union unless unorm unsafe unsized use using varying virtual volatile wgsl where with writeonly yield").split(" "));
 for(const shader of Object.values(next)){const tokens=shader.replace(/\/\*[\s\S]*?\*\//g,"").replace(/\/\/[^\n]*/g,"").match(/\b[A-Za-z_][A-Za-z_0-9]*\b/g)??[];assert.deepEqual(tokens.filter(t=>reserved.has(t)),[]);}
});
test("RB WGSL decision explicitly groups B-only loss/gradient checks",()=>{
 for(const audit of [false,true]){
  const {actor_rb_decide}=prepareActorRBShaders(audit,K);
  assert.ok(actor_rb_decide.includes("&&(mode!=1u||(rl==0.&&rn==0.))"));
  assert.ok(!actor_rb_decide.includes("(mode!=1u||rl==0.&&rn==0.)"));
 }
});
test("RB structural two epochs B/RB both seeds and modes: one teacher transfer, exact per-epoch roster and audit",async()=>{
 for(const seed of [0,9])for(const mode of ["B","RB"] as const)for(const audit of [false,true]){
  const g=double(seed),h=new ResidentRBHandoff(g.lease,seed,MAX,audit);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),ticket=h.transfer(inp.criticHash,inp.teacherHash);
  assert.throws(()=>claimNativeTeacher(ticket as never,g.device,inp.criticHash,inp.teacherHash,seed),reason("unsupported_profile"));
  const r=ResidentActorRB.fromResidentTeacher(seed,mode,g.device,inp,{maxBytes:MAX,audit},ticket);await r.init();
  assert.throws(()=>ResidentActorRB.fromResidentTeacher(seed,mode,g.device,inp,{maxBytes:MAX,audit},ticket),reason("unsupported_profile"));
  const order=Uint32Array.from({length:g.A},(_,i)=>g.A-1-i),roster=["actor_rb_forward","actor_vi_score","actor_rb_r_vjp","actor_rb_b_vjp","actor_rb_reduce","actor_rb_decide","actor_adam",...(audit?["actor_rb_audit_post"]:[]),"actor_advance"];
  if(audit)roster.unshift("actor_rb_audit_pre");
  for(let ep=1;ep<=2;ep++){
   const start=g.events.length,cp=await r.trainEpoch(order);assert.equal(cp.epoch,ep);assert.equal(cp.clock,0);assert.equal(cp.skipped,24);assert.deepEqual(cp.params,inp.params);assert.deepEqual(cp.moments,inp.moments);assert.deepEqual(cp.variances,inp.variances);
   assert.deepEqual(g.events.slice(start).filter(e=>e.kind==="dispatch").map(e=>e.name),[...Array.from({length:24},()=>roster).flat(),"actor_rb_pack"]);assert.ok(audit?cp.audit?.length===r.reservation.auditWords:cp.audit===undefined);
  }
  await assert.rejects(r.trainEpoch(order),reason("unsupported_profile"));
  const plan=r.reservation;assert.equal(r.counters.dispatches,audit?482:386);assert.equal(r.counters.pipelineCreates,audit?11:9);
  assert.equal(r.counters.maps,audit?4:2);assert.equal(r.counters.copies,audit?4:2);assert.equal(r.counters.submits,audit?4:2);assert.equal(r.counters.writes,7);assert.equal(r.counters.uploadBytes,4056+2*(4*g.A+352));assert.equal(r.counters.teacherUploads,0);
  assert.equal(r.counters.allocatedBytes,plan.deviceBytes-g.L.teacherBytes);
  assert.deepEqual(await h.postseal(),pre);r.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));assert.ok(Object.values(g.source).every(b=>b.destroyCalls===0));
 }
});
test("RB strict invalid/uncertain pack and audit retain prior epoch, close and never publish extra updates",async()=>{
 for(const fail of ["pack","uncertain","audit"] as const){
  const g=double(),h=new ResidentRBHandoff(g.lease,0,MAX,true);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),r=ResidentActorRB.fromResidentTeacher(0,"B",g.device,inp,{maxBytes:MAX,audit:true},h.transfer(inp.criticHash,inp.teacherHash));await r.init();
  const order=Uint32Array.from({length:g.A},(_,i)=>i),cp=await r.trainEpoch(order);assert.equal(cp.epoch,1);g.setFail(fail);
  await assert.rejects(r.trainEpoch(order),fail==="uncertain"?(e:unknown)=>e instanceof RVSPUncertain:reason("invalid_readback"));assert.equal(r.counters.epochs,1);assert.equal(r.counters.batches,24);assert.equal(r.isClosed,true);h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
 }
});
test("RB typed lease/claim and cap refuse forged, foreign, wrong seed or expired before allocation",async()=>{
 const g=double(9),foreign=double(9);assert.throws(()=>new ResidentRBHandoff(g.lease,9,79914743,false),reason("resource_limit"));assert.throws(()=>new ResidentRBHandoff(g.lease,0,MAX,false),reason("unsupported_profile"));
 assert.equal(g.created.length,0);const h=new ResidentRBHandoff(g.lease,9,MAX,false);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),t=h.transfer(inp.criticHash,inp.teacherHash);
 assert.throws(()=>ResidentActorRB.fromResidentTeacher(9,"RB",foreign.device,inp,{maxBytes:MAX,audit:false},t),reason("unsupported_profile"));assert.equal(foreign.created.length,0);
 g.expire();assert.throws(()=>ResidentActorRB.fromResidentTeacher(9,"RB",g.device,inp,{maxBytes:MAX,audit:false},t),reason("closed"));h.close();assert.equal(g.created.length,4);assert.ok(g.created.every(b=>b.destroyCalls===1));
});
test("RB pack exact f32 term sum and canonical absent R, no all-zero state drift",()=>{
 const rows=1534,prior=new Uint32Array(3*P),pack=new Uint32Array(ABI.packWords),o=6*P;pack[o]=pack[o+1]=rows;pack[o+5]=pack[o+7]=24;pack[o+11]=28*rows;pack[o+23]=pack[o+28]=pack[o+32]=rows;pack[o+33]=pack[o+36]=62;pack[o+38]=1;
 validateRBPack(pack,rows,"B",0,prior);
 const wrong=pack.slice();wrong[o+39]=1;assert.throws(()=>validateRBPack(wrong,rows,"B",0,prior),reason("invalid_readback"));
 const r=pack.slice();r[4*P]=0x80000000;assert.throws(()=>validateRBPack(r,rows,"B",0,prior),reason("invalid_readback"));
 const drift=pack.slice();drift[0]=0x3f800000;assert.throws(()=>validateRBPack(drift,rows,"B",0,prior),reason("invalid_readback"));
});
test("RB typed cleanup after claim on partial allocation, compilation, abort or device loss",async()=>{
 for(const mode of ["allocation","compile","abort","loss"] as const){
  const config:{allocationFailure?:number;compileFailure?:boolean}={...(mode==="allocation"?{allocationFailure:6}:{})};
  const g=double(0,config),h=new ResidentRBHandoff(g.lease,0,MAX,false);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),t=h.transfer(inp.criticHash,inp.teacherHash);
  const controller=new AbortController();
  if(mode==="allocation")assert.throws(()=>ResidentActorRB.fromResidentTeacher(0,"RB",g.device,inp,{maxBytes:MAX,audit:false},t),reason("compute_failed"));
  else {
   const r=ResidentActorRB.fromResidentTeacher(0,"RB",g.device,inp,{maxBytes:MAX,audit:false,signal:controller.signal},t);
   if(mode==="compile"){config.compileFailure=true;await assert.rejects(r.init(),reason("compute_failed"));}
   else{
    await r.init();const order=Uint32Array.from({length:g.A},(_,i)=>i);await r.trainEpoch(order);
    if(mode==="abort")controller.abort();else {g.loss();await Promise.resolve();}
    await assert.rejects(r.trainEpoch(order),reason(mode==="abort"?"cancelled":"device_lost"));assert.equal(r.counters.epochs,1);
   }
   assert.ok(r.isClosed);r.close();
  }
  h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));assert.ok(Object.values(g.source).every(b=>b.destroyCalls===0));
 }
});
test("RB postseal detects source mutation; no second teacher ownership",async()=>{
 const g=double(),h=new ResidentRBHandoff(g.lease,0,MAX,false);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),r=ResidentActorRB.fromResidentTeacher(0,"RB",g.device,inp,{maxBytes:MAX,audit:false},h.transfer(inp.criticHash,inp.teacherHash));
 await r.init();const order=Uint32Array.from({length:g.A},(_,i)=>i);await r.trainEpoch(order);
 f(g.source.current)[24+21]=.25;await assert.rejects(h.postseal(),reason("invalid_readback"));r.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
});
test("RB nonzero combined gradient pack validates one clock and refuses mismatched separate terms",()=>{
 const rows=1534,o=6*P,pack=new Uint32Array(ABI.packWords),v=new Float32Array(pack.buffer);
 pack[o]=pack[o+1]=rows;pack[o+2]=pack[o+6]=24;pack[o+5]=24;pack[o+11]=28*rows;pack[o+23]=pack[o+27]=rows;pack[o+33]=pack[o+35]=62;pack[o+38]=2;
 v[0]=.25;v[3*P]=.5;v[4*P]=1;v[5*P]=-.5;
 v[o+8]=v[o+13]=Math.fround(Math.fround(.1)+Math.fround(.2));v[o+9]=v[o+14]=.5;v[o+15]=v[o+19]=.1;v[o+16]=v[o+20]=1;v[o+17]=v[o+21]=.2;v[o+18]=v[o+22]=.5;
 validateRBPack(pack,rows,"RB",0,new Uint32Array(3*P));pack[3*P]=0;assert.throws(()=>validateRBPack(pack,rows,"RB",0,new Uint32Array(3*P)),reason("invalid_readback"));
});

/** Deliberately deferred native promises: test only timer/ownership behavior,
 * not GPU mathematics or physical compilation speed. */
function deferPromise<T>(){
 let resolve!:(value:T)=>void;
 const promise=new Promise<T>(done=>{resolve=done;});
 return {promise,resolve};
}
// The project intentionally uses minimal Node test declarations and ES2022.
// Adapt just the Node24 fake timer used by these tests; no production typing.
function fakeTimers(t:unknown){
 const timers=(t as {mock:{timers:{enable:(opt:{apis:["setTimeout"]})=>void;tick:(ms:number)=>void}}}).mock.timers;
 timers.enable({apis:["setTimeout"]});return timers;
}
async function drainPromises(){for(let i=0;i<30;i++)await Promise.resolve();}
async function pendingScore(g:ReturnType<typeof double>){
 const original=g.device.createComputePipelineAsync.bind(g.device);
 const later=deferPromise<unknown>();let started=false;
 g.device.createComputePipelineAsync=async opts=>{
  const entry=(opts as {compute:{entryPoint:string}}).compute.entryPoint;
  if(entry==="actor_vi_score"){started=true;return later.promise;}
  return original(opts);
 };
 return {later,started:()=>started};
}
async function spinUntil(predicate:()=>boolean){
 for(let i=0;i<200&&!predicate();i++)await Promise.resolve();
 assert.ok(predicate(),"deferred native stage reached");
}
test("RB constructor independently caps init and epoch deadlines before consuming teacher or allocating",async()=>{
 const g=double(),h=new ResidentRBHandoff(g.lease,0,MAX,false);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),ticket=h.transfer(inp.criticHash,inp.teacherHash);
 const normal={maxBytes:MAX,audit:false};
 for(const options of [
  {...normal,initTimeoutMs:0},
  {...normal,initTimeoutMs:NaN},
  {...normal,initTimeoutMs:30001},
  {...normal,initTimeoutMs:75001,softwareDiagnostic:true},
  {...normal,initTimeoutMs:75000,softwareDiagnostic:false},
  {...normal,timeoutMs:30001,initTimeoutMs:75000,softwareDiagnostic:true},
 ])assert.throws(()=>ResidentActorRB.fromResidentTeacher(0,"B",g.device,inp,options,ticket),reason("timeout"));
 assert.equal(g.created.length,4);assert.equal(h.counters.teacherTransfers,0);
 const r=ResidentActorRB.fromResidentTeacher(0,"B",g.device,inp,{...normal,initTimeoutMs:75000,softwareDiagnostic:true},ticket);
 await r.init();assert.equal(r.counters.pipelineCreates,9);r.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
});
test("RB explicit software init may cross 30s but epoch timeout remains 30s",async t=>{
 const g=double(),h=new ResidentRBHandoff(g.lease,0,MAX,false);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),ticket=h.transfer(inp.criticHash,inp.teacherHash),deferred=await pendingScore(g);
 const r=ResidentActorRB.fromResidentTeacher(0,"B",g.device,inp,{maxBytes:MAX,audit:false,initTimeoutMs:75000,softwareDiagnostic:true,timeoutMs:30000},ticket);
 const timers=fakeTimers(t);
 const init=r.init();await spinUntil(deferred.started);
 assert.equal(r.counters.pipelineCreates,8);timers.tick(60000);
 assert.equal(r.isClosed,false);deferred.later.resolve("actor_vi_score");
 await init;assert.equal(r.counters.pipelineCreates,9);assert.equal(r.isClosed,false);
 const packMap=g.created.find(b=>b.size===ABI.packBytes&&b.usage===9)!;assert.ok(packMap);
 const lateMap=deferPromise<void>();let mapStarted=false;
 packMap.mapAsync=()=>{mapStarted=true;return lateMap.promise;};
 const ep=r.trainEpoch(Uint32Array.from({length:g.A},(_,i)=>i)),failure=assert.rejects(ep,reason("timeout"));
 await spinUntil(()=>mapStarted);timers.tick(30000);await failure;
 assert.equal(r.isClosed,true);assert.equal(r.counters.epochs,0);assert.equal(r.counters.batches,0);
 lateMap.resolve(undefined);await drainPromises();r.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
 assert.equal(r.counters.pipelineCreates,9);
});
test("RB default init times out at 30s and late native score cannot publish",async t=>{
 const g=double(),h=new ResidentRBHandoff(g.lease,0,MAX,false);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),ticket=h.transfer(inp.criticHash,inp.teacherHash),deferred=await pendingScore(g);
 const r=ResidentActorRB.fromResidentTeacher(0,"B",g.device,inp,{maxBytes:MAX,audit:false,softwareDiagnostic:true},ticket);
 const timers=fakeTimers(t);
 const init=r.init(),failure=assert.rejects(init,reason("timeout"));await spinUntil(deferred.started);
 assert.equal(r.counters.pipelineCreates,8);timers.tick(30000);await failure;
 assert.equal(r.isClosed,true);deferred.later.resolve("actor_vi_score");await drainPromises();
 assert.equal(r.counters.pipelineCreates,8);assert.equal(r.counters.epochs,0);
 r.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
});
test("RB extended software init times out at 75s and late native score cannot publish",async t=>{
 const g=double(),h=new ResidentRBHandoff(g.lease,0,MAX,false);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),ticket=h.transfer(inp.criticHash,inp.teacherHash),deferred=await pendingScore(g);
 const r=ResidentActorRB.fromResidentTeacher(0,"B",g.device,inp,{maxBytes:MAX,audit:false,initTimeoutMs:75000,softwareDiagnostic:true},ticket);
 const timers=fakeTimers(t);
 const init=r.init(),failure=assert.rejects(init,reason("timeout"));await spinUntil(deferred.started);
 timers.tick(74999);assert.equal(r.isClosed,false);
 timers.tick(1);await failure;assert.ok(r.isClosed);
 deferred.later.resolve("actor_vi_score");await drainPromises();
 assert.equal(r.counters.pipelineCreates,8);assert.equal(r.counters.epochs,0);
 r.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
});
test("RB extended init cancellation and device loss close once without late pipeline publication",async()=>{
 for(const mode of ["cancelled","device_lost"] as const){
  const g=double(),h=new ResidentRBHandoff(g.lease,0,MAX,false);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),ticket=h.transfer(inp.criticHash,inp.teacherHash),deferred=await pendingScore(g);
  const controller=new AbortController();
  const r=ResidentActorRB.fromResidentTeacher(0,"B",g.device,inp,{maxBytes:MAX,audit:false,initTimeoutMs:75000,softwareDiagnostic:true,signal:controller.signal},ticket);
  const init=r.init(),failure=assert.rejects(init,reason(mode));await spinUntil(deferred.started);
  if(mode==="cancelled")controller.abort();else g.loss();
  await failure;assert.equal(r.isClosed,true);deferred.later.resolve("actor_vi_score");
  await drainPromises();assert.equal(r.counters.pipelineCreates,8);assert.equal(r.counters.epochs,0);
  r.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
  assert.ok(Object.values(g.source).every(b=>b.destroyCalls===0));
 }
});
