import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {ResidentActorC,ResidentCHandoff,actorCReservation,ACTOR_C_LAYOUT as ABI,prepareActorCShaders,validateCPack,type CMode} from "../../../web/worker/optimal_webgpu_actor_vi_rbc.ts";
import {ACTOR_C_TERM_LAYOUT as CL} from "../../../web/worker/optimal_webgpu_actor_c_term.ts";
import {prepareActorRBShaders} from "../../../web/worker/optimal_webgpu_actor_vi_rb.ts";
import {combinedCReservation} from "../../../web/worker/optimal_webgpu_actor_vi_rbc.ts";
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
function double(seed=0,options:{allocationFailure?:number;compileFailure?:boolean;pipelineFailure?:string}={}){
 const [A,descent]=r80Roster(seed),L=r80HandoffProfile(seed).layout,created:Mem[]=[],events:{kind:string;name?:string;buffers?:Mem[];x?:number;dst?:Mem;src?:Mem;bytes?:number;pipeline?:object;phase?:number}[]=[];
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
  createBindGroup:({entries}:{entries:{resource:{buffer:Mem}}[]})=>entries.map(e=>e.resource.buffer),createComputePipelineAsync:async({compute}:{compute:{entryPoint:string}})=>{const pipeline={entryPoint:compute.entryPoint};events.push({kind:"compile",name:compute.entryPoint,pipeline});if(compute.entryPoint===options.pipelineFailure)throw Error("pipeline");return pipeline;},
  createCommandEncoder(){
   const commands:(()=>void)[]=[];return {beginComputePass(){
    let name="",b:Mem[]=[],pipeline:object;return {setPipeline(s:{entryPoint:string}){name=s.entryPoint;pipeline=s;},setBindGroup(_i:number,group:Mem[]){b=group;binding.set(name,b);},dispatchWorkgroups(x:number){
     const phase=name==="actor_shared_score"?u(b[7])[0]:undefined;
     assert.ok(phase===undefined||phase===0||phase===1);
     const op=name==="actor_shared_score"?(phase===0?"actor_vi_score":"actor_c_score"):name,buf=b,sharedPipeline=pipeline;commands.push(()=>{events.push({kind:"dispatch",name:op,buffers:buf,x,pipeline:sharedPipeline,phase});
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
      if(op==="actor_rb_reduce"||op==="actor_c_zero_rb"){f(buf[op==="actor_rb_reduce"?3:1]).fill(0);}
      if(op==="actor_rb_decide"){const p=u(buf[0]),n=Math.min(64,p[0]-p[1]);p[23]+=n;p[28]+=n;p[32]+=n;p[33]=n;p[36]=n;}
      if(op==="actor_c_finish"){const p=u(buf[0]),pf=f(buf[0]),n=Math.min(64,p[0]-p[1]);p[44]+=n;p[45]=p[5]?Math.min(p[45],n):n;p[46]=Math.max(p[46],n);p[47]=n;p[49]+=n;p[54]+=n;pf[10]=1;}
      if(op==="actor_c_clear")u(buf[0]).fill(0);
      if(op==="actor_c_pre"){const p=u(buf[0]),w=u(buf[2]),a=(p[5]%2)*CL.blockWords+64*168+1024*189;w[a]=p[2];w.set(u(buf[1]),a+48);}
      if(op==="actor_c_post"){const p=u(buf[0]),w=u(buf[3]),base=(p[5]%2)*CL.blockWords,a=base+64*168+1024*189,n=Math.min(64,p[0]-p[1]);w[a+1]=p[2];w[a+2]=n;w[a+3]=p[1];w[a+38]=n;
       w.set(u(buf[1]),a+48+3*P);w.set(u(buf[2]),a+48+6*P);
       for(let j=0;j<n;j++){const r=base+64*168+j*189;w[r+14]=j;w[r+16]=3;w[r+17]=3;w[r+21]=j;
        if(p[38]===4){const i=base+j*168,order=u(binding.get("actor_rb_forward")![2]);w[i]=order[p[1]+j];f(buf[3])[i+11]=.5;}
       }
       if(fail==="audit")w[a+38]=0;
      }
      if(op==="actor_advance"){const p=u(buf[0]);p[1]+=Math.min(64,p[0]-p[1]);p[5]++;p[7]++;p[12]=0;}
      if(op==="actor_c_pack"){
       const [pr,net,reduced,pack]=buf.map(u);pack.set(net,0);pack.set(reduced,3*P);pack.set(pr,7*P);
       if(fail==="pack")pack[7*P+39]=1;if(fail==="uncertain"){pack[7*P+4]=128;pack[7*P+51]=1;}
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
test("RVC F1 reservation and pure stock Adam/advance, ordered sum and distinct C denominator",()=>{
 for(const seed of [0,9])for(const audit of [false,true]){
  const p=actorCReservation(seed,audit);assert.ok(combinedCReservation(seed,audit)<=MAX);
  assert.equal(combinedCReservation(seed,audit),audit?(seed===0?100406328:100406808):(seed===0?80465592:80466072));
  assert.equal(p.auditWords*4,audit?CL.auditBytes:0);
 }
 const old=prepareActorRBShaders(true,90),next=prepareActorCShaders(true);
 assert.equal(next.actor_adam,old.actor_adam);assert.equal(next.actor_advance,old.actor_advance);
 assert.ok(next.actor_c_combine.includes("(g[338u+i]+g[676u+i])+g[1014u+i]"));
 assert.ok(!next.actor_rb_decide.includes("atomicAdd(&pr[2],1u)"));
 assert.ok(next.actor_rb_r_vjp.includes("mode==4u")&&next.actor_rb_r_vjp.includes("%2u"));
});
test("RVC structural zero epoch, both seeds and losses, one Adam and no minibatch maps",async()=>{
 for(const seed of [0,9])for(const mode of ["C","RBC"] as const)for(const audit of [false,true]){
  const g=double(seed),h=new ResidentCHandoff(g.lease,seed,MAX,audit,mode);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),ticket=h.transfer(inp.criticHash,inp.teacherHash);
  assert.throws(()=>claimNativeTeacher(ticket as never,g.device,inp.criticHash,inp.teacherHash,seed),reason("unsupported_profile"));
  let blocks=0;const opt={maxBytes:MAX,audit,...(audit?{onAuditBlock:async(_epoch:number,_block:number,w:Uint32Array)=>{assert.equal(w.byteLength,CL.auditBytes);blocks++;}}:{})};
  const r=ResidentActorC.fromResidentTeacher(seed,mode,g.device,inp,opt,ticket);
  const compileStart=g.events.length;await r.init();
  const compiled=g.events.slice(compileStart).filter(e=>e.kind==="compile").map(e=>e.name);
  assert.equal(compiled.length,audit?22:19);
  assert.equal(r.counters.pipelineCreates,compiled.length);
  assert.equal(compiled.filter(name=>name==="actor_vi_score").length,0);
  assert.equal(compiled.filter(name=>name==="actor_shared_score").length,mode==="RBC"?1:0);
  assert.equal(compiled.filter(name=>name==="actor_c_score").length,mode==="C"?1:0);
  const sharedPipeline=g.events.slice(compileStart).find(e=>e.kind==="compile"&&e.name==="actor_shared_score")?.pipeline;
  assert.throws(()=>ResidentActorC.fromResidentTeacher(seed,mode,g.device,inp,opt,ticket),reason("unsupported_profile"));
  const order=Uint32Array.from({length:g.A},(_,i)=>i);
  for(let ep=1;ep<=2;ep++){
   const start=g.events.length,cp=await r.trainEpoch(order),events=g.events.slice(start);
   assert.equal(cp.epoch,ep);assert.equal(cp.clock,0);assert.equal(cp.skipped,24);assert.deepEqual(cp.params,inp.params);assert.deepEqual(cp.moments,inp.moments);assert.deepEqual(cp.variances,inp.variances);
   for(const name of ["actor_adam","actor_advance","actor_c_combine","actor_c_rollout","actor_c_finish"])assert.equal(events.filter(e=>e.name===name).length,24);
   assert.equal(events.filter(e=>e.kind==="map").length,audit?13:1);assert.equal(events.filter(e=>e.name==="actor_rb_forward").length,mode==="RBC"?24:0);
   assert.equal(cp.auditHashes?.length,audit?12:undefined);
   const scoreEvents=events.filter(e=>e.name==="actor_vi_score"||e.name==="actor_c_score");
   if(mode==="RBC"){
    assert.equal(scoreEvents.length,24*17);assert.ok(scoreEvents.every(e=>e.pipeline===sharedPipeline));
    assert.equal(scoreEvents.filter(e=>e.phase===0).length,24);assert.equal(scoreEvents.filter(e=>e.phase===1).length,24*16);
    const bp=scoreEvents.find(e=>e.phase===0)!.buffers![7],cp=scoreEvents.find(e=>e.phase===1)!.buffers![7];assert.notEqual(bp,cp);
    assert.ok(scoreEvents.every(e=>e.buffers![7]===(e.phase===0?bp:cp)));
    assert.ok(!events.some(e=>e.kind==="write"&&(e.dst===bp||e.dst===cp)));
   }else{assert.equal(scoreEvents.length,24*16);assert.ok(scoreEvents.every(e=>e.phase===undefined));}
  }
  assert.equal(blocks,audit?24:0);assert.equal(r.counters.teacherUploads,0);assert.equal(r.counters.writes,mode==="RBC"?9:7);assert.equal(r.counters.uploadBytes,4056+2*(4*g.A+416)+(mode==="RBC"?8:0));
  if(mode==="RBC"){
   const phaseDispatch=g.events.filter(e=>e.kind==="dispatch"&&e.phase!==undefined);
   const rb=phaseDispatch.find(e=>e.phase===0)!.buffers![7],c=phaseDispatch.find(e=>e.phase===1)!.buffers![7];
   assert.deepEqual(g.events.filter(e=>e.kind==="write"&&(e.dst===rb||e.dst===c)).map(e=>e.bytes),[4,4]);
   assert.equal(u(rb)[0],0);assert.equal(u(c)[0],1);
  }assert.equal(r.counters.allocatedBytes,r.reservation.deviceBytes-g.L.teacherBytes);
  assert.deepEqual(await h.postseal(),pre);r.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));assert.ok(Object.values(g.source).every(b=>b.destroyCalls===0));
 }
});
test("RVC exact cap and malformed packet, uncertainty, audit, cancellation and loss preserve previous epoch",async()=>{
 for(const failure of ["pack","uncertain","audit","cancel","loss"] as const){
  const g=double(),audit=failure==="audit",cap=combinedCReservation(0,audit);
  assert.throws(()=>new ResidentCHandoff(g.lease,0,cap-1,audit),reason("resource_limit"));
  const h=new ResidentCHandoff(g.lease,0,cap,audit);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),controller=new AbortController();
  const r=ResidentActorC.fromResidentTeacher(0,"C",g.device,inp,{maxBytes:cap,audit,signal:controller.signal,...(audit?{onAuditBlock:async()=>{}}:{})},h.transfer(inp.criticHash,inp.teacherHash));await r.init();
  const order=Uint32Array.from({length:g.A},(_,i)=>i);await r.trainEpoch(order);
  if(failure==="cancel")controller.abort();else if(failure==="loss"){g.loss();await Promise.resolve();}else g.setFail(failure);
  await assert.rejects(r.trainEpoch(order),failure==="uncertain"?(e:unknown)=>e instanceof RVSPUncertain:reason(failure==="cancel"?"cancelled":failure==="loss"?"device_lost":"invalid_readback"));
  assert.equal(r.counters.epochs,1);assert.ok(r.isClosed);h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));
 }
});
test("RVC pack ordered three-term cancellation differs from two-term flag and rejects zero visits",()=>{
 const rows=1534,o=7*P,pack=new Uint32Array(ABI.packWords),f=new Float32Array(pack.buffer),prior=new Uint32Array(3*P);
 pack[o]=pack[o+1]=rows;pack[o+5]=pack[o+7]=24;pack[o+38]=4;
 pack[o+23]=pack[o+28]=rows;
 pack[o+44]=16*rows;pack[o+45]=pack[o+47]=16*62;pack[o+46]=1024;pack[o+55]=rows;
 // R+B nonzero, but cancellation by C means a canonical no-Adam epoch.
 f[4*P]=1;f[5*P]=2;f[6*P]=-3;f[o+20]=1;f[o+22]=2;f[o+43]=3;
 validateCPack(pack,rows,"RBC",0,prior);
 const long=pack.slice();long[o+2]=long[o+3]=1896;validateCPack(long,rows,"RBC",1896,prior,80);
 assert.throws(()=>validateCPack(long,rows,"RBC",1896,prior),reason("invalid_readback"));
 long[o+2]=long[o+3]=1921;assert.throws(()=>validateCPack(long,rows,"RBC",1921,prior,80),reason("invalid_readback"));
 assert.equal(combinedCReservation(0,false,"RBC",80),combinedCReservation(0,false,"RBC")+2*1024**2);
 assert.throws(()=>combinedCReservation(0,true,"RBC",80),reason("unsupported_profile"));
 const bad=pack.slice();bad[o+44]=bad[o+45]=bad[o+47]=0;assert.throws(()=>validateCPack(bad,rows,"RBC",0,prior),reason("invalid_readback"));
 const mismatch=pack.slice();new Float32Array(mismatch.buffer)[3*P]=3;assert.throws(()=>validateCPack(mismatch,rows,"RBC",0,prior),reason("invalid_readback"));
 const drift=pack.slice();drift[0]=0x3f800000;assert.throws(()=>validateCPack(drift,rows,"RBC",0,prior),reason("invalid_readback"));
});
test("RVC typed claim closes partially allocated/compiled buffers, rejects duplicate or stale lease",async()=>{
 for(const fail of ["allocation","compile","stale"] as const){
  const cfg:{allocationFailure?:number;compileFailure?:boolean}=fail==="allocation"?{allocationFailure:6}:{};
  const g=double(0,cfg),h=new ResidentCHandoff(g.lease,0,MAX,false);await h.init();const pre=await h.preseal(),inp=inputs(g,pre),ticket=h.transfer(inp.criticHash,inp.teacherHash);
  if(fail==="allocation")assert.throws(()=>ResidentActorC.fromResidentTeacher(0,"C",g.device,inp,{maxBytes:MAX,audit:false},ticket),reason("compute_failed"));
  else if(fail==="stale"){g.expire();assert.throws(()=>ResidentActorC.fromResidentTeacher(0,"C",g.device,inp,{maxBytes:MAX,audit:false},ticket),reason("closed"));}
  else{const r=ResidentActorC.fromResidentTeacher(0,"C",g.device,inp,{maxBytes:MAX,audit:false},ticket);cfg.compileFailure=true;await assert.rejects(r.init(),reason("compute_failed"));assert.ok(r.isClosed);}
  h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));assert.ok(Object.values(g.source).every(b=>b.destroyCalls===0));
 }
});

test("C omission does not depend on the VI evaluator and preserves cleanup on relevant pipeline failures",async()=>{
 for(const [mode,failure,success] of [["C","actor_vi_score",true],["RBC","actor_vi_score",true],["C","actor_c_score",false],["RBC","actor_shared_score",false]] as const){
  const g=double(0,{pipelineFailure:failure}),h=new ResidentCHandoff(g.lease,0,MAX,false,mode);await h.init();
  const pre=await h.preseal(),inp=inputs(g,pre);
  const r=ResidentActorC.fromResidentTeacher(0,mode,g.device,inp,{maxBytes:MAX,audit:false},h.transfer(inp.criticHash,inp.teacherHash));
  if(success){await r.init();assert.equal(r.counters.pipelineCreates,19);await r.trainEpoch(Uint32Array.from({length:g.A},(_,i)=>i));}
  else{await assert.rejects(r.init(),reason("compute_failed"));assert.ok(r.isClosed);}
  r.close();h.close();assert.ok(g.created.every(b=>b.destroyCalls===1));assert.ok(Object.values(g.source).every(b=>b.destroyCalls===0));
 }
});

test("RBC phase inventory is mode-bound and adds exactly 48 reserved bytes",async()=>{
 for(const seed of [0,9])for(const audit of [false,true]){
  const c=actorCReservation(seed,audit,"C"),r=actorCReservation(seed,audit,"RBC");
  assert.equal(r.deviceBytes-c.deviceBytes,8);assert.equal(r.hostBytes-c.hostBytes,32);assert.equal(r.totalBytes-c.totalBytes,48);
  assert.equal(combinedCReservation(seed,audit,"RBC")-combinedCReservation(seed,audit,"C"),48);
  assert.deepEqual(r.buffers.filter(b=>b.name.startsWith("scorePhase")),[{name:"scorePhaseRB",size:4,usage:136},{name:"scorePhaseC",size:4,usage:136}]);
 }
 const g=double(),cap=combinedCReservation(0,false,"RBC");
 assert.throws(()=>new ResidentCHandoff(g.lease,0,cap-1,false,"RBC"),reason("resource_limit"));
 const h=new ResidentCHandoff(g.lease,0,cap,false,"RBC");await h.init();const pre=await h.preseal(),inp=inputs(g,pre),ticket=h.transfer(inp.criticHash,inp.teacherHash);
 assert.throws(()=>ResidentActorC.fromResidentTeacher(0,"C",g.device,inp,{maxBytes:cap,audit:false},ticket),reason("unsupported_profile"));
 const r=ResidentActorC.fromResidentTeacher(0,"RBC",g.device,inp,{maxBytes:cap,audit:false},ticket);await r.init();r.close();h.close();
 assert.ok(g.created.every(b=>b.destroyCalls===1));
});
