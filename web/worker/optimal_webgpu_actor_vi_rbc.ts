/** RVC06 private frozen-critic resident C/R+B+C actor. Experimental only.
 * GPU holds the actual compact teacher, actor parameters, moments and variance.
 * Only bounded confirmed epoch packs (and opt-in witnesses) leave the device.
 */
import {RVIError,type Buffer,type Device,type Encoder,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {RVSPUncertain} from "./optimal_webgpu_rvi_selective.ts";
import {prepareActorRShaders,ACTOR_R_PARAMS as P} from "./optimal_webgpu_actor_r.ts";
import {createActorCRollout} from "./optimal_webgpu_actor_c_rollout.ts";
import {createActorSharedCTerm} from "./optimal_webgpu_actor_c_term_shared.ts";
import {createActorCTerm,ACTOR_C_TERM_LAYOUT as CL} from "./optimal_webgpu_actor_c_term.ts";
import {prepareActorRBShaders} from "./optimal_webgpu_actor_vi_rb.ts";
import {r80Roster} from "./optimal_webgpu_rvi_selective_train.ts";
import {claimNativeTeacher,ResidentTeacherHandoff,r80HandoffProfile,type NativeTeacherTransfer} from "./optimal_webgpu_rva_actor_handoff.ts";

const B=64,W=56,PACK=7*P+W, ROW=168, BAT=CL.batchAuditWords, STORAGE=128,COPY_SRC=4,COPY_DST=8,MAP_READ=1;
const CAP=96*1024**2, EPOCHS=2;
export type CEpochs=2|80;
export type CMode="C"|"RBC";
const tag=(mode:CMode)=>mode==="C"?3:4;
function ensure(ok:unknown,reason:Reason="unsupported_profile"):asserts ok{if(!ok)throw new RVIError(reason);}
const digest=(x:unknown):x is string=>typeof x==="string"&&/^[0-9a-f]{64}$/.test(x);
/** RVC06 distinct private typed transfer. The old R80 handoff implementation
 * is reused internally, but neither its lease tag nor its ticket is exposed to
 * an RB consumer. Both claims share the original underlying one-shot move.
 */
declare const cTransferBrand:unique symbol;
export type NativeCTeacherTransfer=Readonly<{[cTransferBrand]:true}>;
type CClaim={mode:CMode;lease:import("./optimal_webgpu_rvi_selective_train.ts").FinalTeacherRBLease;inner:NativeTeacherTransfer;criticHash:string;teacherHash:string};
const cClaims=new WeakMap<object,CClaim>();
function claimNativeCTeacher(ticket:NativeCTeacherTransfer,device:Device,seed:number,mode:CMode,criticHash:string,teacherHash:string){
 ensure(ticket!==null&&typeof ticket==="object");const c=cClaims.get(ticket);
 ensure(c!==undefined&&c.lease.rbSeed===seed&&c.mode===mode&&c.lease.device===device&&c.criticHash===criticHash&&c.teacherHash===teacherHash);
 c.lease.check();const own=claimNativeTeacher(c.inner,device,criticHash,teacherHash,seed);cClaims.delete(ticket);
 return {...own,physics:c.lease.physics,model:c.lease.model,vjp:c.lease.vjp,graphNodes:c.lease.graphNodes,check:c.lease.check};
}
export class ResidentCHandoff {
 private readonly inner:ResidentTeacherHandoff;
 private readonly lease:import("./optimal_webgpu_rvi_selective_train.ts").FinalTeacherRBLease;
 private ticket?:NativeCTeacherTransfer;private readonly mode:CMode;
 constructor(lease:import("./optimal_webgpu_rvi_selective_train.ts").FinalTeacherRBLease,seed:number,maxBytes:number,audit:boolean,mode:CMode="C",epochs:CEpochs=2){
  lease.check();ensure([0,9].includes(seed)&&lease.rbSeed===seed&&lease.graphNodes===90&&!("r80Seed" in lease)&&lease.physics!==lease.model&&typeof lease.vjp==="string");
  // Exact prospective RVC02 reservation, also independently cross-checked
  // against named inventory and actual device limits by the composition session.
  const minimum=combinedCReservation(seed,audit,mode,epochs);this.mode=mode;
  ensure(typeof audit==="boolean"&&Number.isSafeInteger(maxBytes)&&maxBytes>=minimum&&maxBytes<=96*1024**2,"resource_limit");
  this.lease=lease;
  const {rbSeed:_seed,graphNodes:_nodes,physics:_physics,vjp:_vjp,...rest}=lease;
  this.inner=new ResidentTeacherHandoff(Object.freeze({...rest,r80Seed:seed}),maxBytes,audit,seed);
 }
 get counters(){return this.inner.counters;}
 async init(){await this.inner.init();}
 async preseal(){return this.inner.preseal();}
 transfer(criticHash:string,teacherHash:string):NativeCTeacherTransfer{
  this.lease.check();ensure(!this.ticket);
  const inner=this.inner.transfer(criticHash,teacherHash),ticket=Object.freeze({}) as NativeCTeacherTransfer;
  cClaims.set(ticket,{mode:this.mode,lease:this.lease,inner,criticHash,teacherHash});this.ticket=ticket;return ticket;
 }
 async postseal(){return this.inner.postseal();}
 close(){if(this.ticket)cClaims.delete(this.ticket);this.inner.close();}
}

type Inventory=Readonly<{name:string;size:number;usage:number}>;
type Work={pipeline:unknown;bind:unknown};
export const ACTOR_C_LAYOUT=Object.freeze({progressWords:W,packWords:PACK,packBytes:PACK*4,rowAuditWords:ROW,batchAuditWords:BAT,packProgress:7*P});
export function actorCReservation(seed:number,audit=false,mode:CMode="C"){
 ensure([0,9].includes(seed)&&typeof audit==="boolean"&&(mode==="C"||mode==="RBC"));const [rows]=r80Roster(seed),auditWords=audit?CL.auditBytes/4:0;
 const buffers:Inventory[]=[
  {name:"teacher",size:36*rows,usage:STORAGE|COPY_SRC},
  {name:"permutation",size:4*rows,usage:STORAGE|COPY_DST},
  {name:"network",size:12*P,usage:STORAGE|COPY_DST},
  {name:"rowGR",size:4*B*P,usage:STORAGE},{name:"rowGB",size:4*B*P,usage:STORAGE},
  {name:"rowStats",size:4*B*12,usage:STORAGE},{name:"reduced",size:16*P,usage:STORAGE},{name:"cAccumulator",size:4*P,usage:STORAGE},{name:"rollout",size:4*1024*21,usage:STORAGE},{name:"rolloutControl",size:4*68,usage:STORAGE},
  {name:"progress",size:4*W,usage:STORAGE|COPY_DST},{name:"corrections",size:8*24,usage:STORAGE|COPY_DST},
  {name:"pack",size:4*PACK,usage:STORAGE|COPY_SRC},{name:"packMap",size:4*PACK,usage:MAP_READ|COPY_DST},
  {name:"scoreInput",size:4*(1+8*B),usage:STORAGE|COPY_DST},
  {name:"scoreOut",size:4*24*B,usage:STORAGE},{name:"guardMeta",size:4*100*B,usage:STORAGE}
 ];
 if(mode==="RBC")buffers.push({name:"scorePhaseRB",size:4,usage:STORAGE|COPY_DST},{name:"scorePhaseC",size:4,usage:STORAGE|COPY_DST});
 if(audit)buffers.push({name:"audit",size:4*auditWords,usage:STORAGE|COPY_SRC},{name:"auditMap",size:4*auditWords,usage:MAP_READ|COPY_DST});
 const deviceBytes=buffers.reduce((n,b)=>n+b.size,0),hostBytes=4*deviceBytes+2*1024**2;
 return Object.freeze({rows,deviceBytes,hostBytes,totalBytes:2*deviceBytes+hostBytes,buffers:Object.freeze(buffers.map(v=>Object.freeze(v))),auditWords});
}
export function cHistoryReserve(epochs:CEpochs,audit:boolean){ensure(epochs===2||(epochs===80&&!audit));return (epochs===80?4:2)*1024**2;}
export function combinedCReservation(seed:number,audit=false,mode:CMode="C",epochs:CEpochs=2){const {reservation:r}=r80HandoffProfile(seed);return r.criticBytes+r.extraBytes+actorCReservation(seed,audit,mode).totalBytes+cHistoryReserve(epochs,audit);}
const finite="fn finite(v:f32)->bool{return (bitcast<u32>(v)&0x7f800000u)!=0x7f800000u;}";
const pr="@group(0) @binding(0) var<storage,read_write> pr:array<atomic<u32>>;";
const store=(i:number,name:string,access:string,type="f32")=>`@group(0) @binding(${i}) var<storage,${access}> ${name}:array<${type}>;`;
const block=CL.blockWords, batchOff=B*ROW+1024*CL.visitAuditWords;
function replace(s:string,a:string,b:string){ensure(s.split(a).length===2);return s.replace(a,b);}
export function prepareActorCShaders(audit=false){
 const old=prepareActorRBShaders(audit,90);
 const r=replace(old.actor_rb_r_vjp,"mode==2u","mode==4u");
 const shift=(s:string)=>audit?replace(s,"let a=position*168u;",`let a=(atomicLoad(&pr[5])%2u)*${block}u+j*168u;`):s;
 let rb=replace(old.actor_rb_decide,"(mode==1u||mode==2u)","mode==4u");
 rb=rb.replaceAll("var k=0u;k<6u;k++","var k=2u;k<6u;k++");
 rb=replace(rb,"if(flag==1u){atomicAdd(&pr[2],1u);}","atomicStore(&pr[12],0u);");
 const reset=`${pr}${store(1,"g","read_write")}
 @compute @workgroup_size(64) fn actor_c_zero_rb(@builtin(global_invocation_id) id:vec3u){let i=id.x;if(i>=${3*P}u||atomicLoad(&pr[4])!=0u){return;}g[i]=0.;}`;
 const combine=`${pr}${store(1,"g","read_write")}${finite}
 @compute @workgroup_size(1) fn actor_c_combine(){
 if(atomicLoad(&pr[4])!=0u){return;}
 let n=min(64u,atomicLoad(&pr[0])-atomicLoad(&pr[1]));let mode=atomicLoad(&pr[38]);
 if(n==0u||atomicLoad(&pr[47])==0u||atomicLoad(&pr[12])!=0u||(mode!=3u&&mode!=4u)||atomicLoad(&pr[2])!=atomicLoad(&pr[3])+atomicLoad(&pr[6])){atomicOr(&pr[4],4u);return;}
 var norm2=0.;var nonzero=false;
 for(var i=0u;i<${P}u;i++){let v=(g[${P}u+i]+g[${2*P}u+i])+g[${3*P}u+i];if(!finite(v)){atomicOr(&pr[4],4u);return;}g[i]=v;norm2+=v*v;nonzero=nonzero||v!=0.;}
 let v=(bitcast<f32>(atomicLoad(&pr[19]))+bitcast<f32>(atomicLoad(&pr[21])))+bitcast<f32>(atomicLoad(&pr[42]));
 let norm=sqrt(norm2);let frac=f32(n)/f32(atomicLoad(&pr[0]));let ev=bitcast<f32>(atomicLoad(&pr[8]))+v*frac;let en=bitcast<f32>(atomicLoad(&pr[9]))+norm*frac;
 if(!finite(v)||!finite(norm)||!finite(ev)||!finite(en)){atomicOr(&pr[4],4u);return;}
 atomicStore(&pr[8],bitcast<u32>(ev));atomicStore(&pr[9],bitcast<u32>(en));atomicStore(&pr[13],bitcast<u32>(v));atomicStore(&pr[14],bitcast<u32>(norm));
 if(nonzero){atomicStore(&pr[12],1u);atomicAdd(&pr[2],1u);}
 }`;
 const pack=`${pr}${store(1,"net","read")}${store(2,"g","read")}${store(3,"packed_out","read_write","u32")}
 @compute @workgroup_size(64) fn actor_c_pack(@builtin(global_invocation_id) id:vec3u){let i=id.x;if(i<${3*P}u){packed_out[i]=bitcast<u32>(net[i]);}else if(i<${7*P}u){packed_out[i]=bitcast<u32>(g[i-${3*P}u]);}else if(i<${PACK}u){packed_out[i]=atomicLoad(&pr[i-${7*P}u]);}}`;
 const clear=`${store(0,"w","read_write","u32")} @compute @workgroup_size(64) fn actor_c_clear(@builtin(global_invocation_id) id:vec3u){for(var i=id.x;i<${CL.auditBytes/4}u;i+=4096u){w[i]=0u;}}`;
 const pre=`${pr}${store(1,"net","read")}${store(2,"w","read_write","u32")} @compute @workgroup_size(64) fn actor_c_pre(@builtin(global_invocation_id) id:vec3u){let i=id.x;let a=(atomicLoad(&pr[5])%2u)*${block}u+${batchOff}u;if(atomicLoad(&pr[4])!=0u){return;}if(i<${3*P}u){w[a+48u+i]=bitcast<u32>(net[i]);}if(i==0u){w[a]=atomicLoad(&pr[2]);}}`;
 const post=`${pr}${store(1,"net","read")}${store(2,"g","read")}${store(3,"w","read_write","u32")}
 @compute @workgroup_size(64) fn actor_c_post(@builtin(global_invocation_id) id:vec3u){let i=id.x;let a=(atomicLoad(&pr[5])%2u)*${block}u+${batchOff}u;if(i<${3*P}u){w[a+48u+${3*P}u+i]=bitcast<u32>(net[i]);}if(i<${4*P}u){w[a+48u+${6*P}u+i]=bitcast<u32>(g[i]);}
 if(i==0u){w[a+1u]=atomicLoad(&pr[2]);w[a+2u]=min(64u,atomicLoad(&pr[0])-atomicLoad(&pr[1]));w[a+3u]=atomicLoad(&pr[1]);w[a+4u]=atomicLoad(&pr[12]);w[a+5u]=atomicLoad(&pr[13]);w[a+6u]=atomicLoad(&pr[14]);w[a+7u]=atomicLoad(&pr[4]);for(var k=0u;k<23u;k++){w[a+8u+k]=atomicLoad(&pr[15u+k]);}for(var k=0u;k<16u;k++){w[a+31u+k]=atomicLoad(&pr[40u+k]);}}}`;
 return {actor_rb_forward:old.actor_rb_forward,actor_rb_r_vjp:shift(r),actor_rb_b_vjp:shift(old.actor_rb_b_vjp),actor_rb_reduce:old.actor_rb_reduce,actor_rb_decide:rb,actor_c_zero_rb:reset,actor_c_combine:combine,actor_adam:old.actor_adam,actor_advance:old.actor_advance,actor_c_pack:pack,...(audit?{actor_c_clear:clear,actor_c_pre:pre,actor_c_post:post}:{})};
}
export type CInputs=Readonly<{rows:number;params:Float32Array;moments:Float32Array;variances:Float32Array;clock:number;criticHash:string;teacherHash:string}>;
// Separate the already-admitted software initialization envelope from each
// epoch's runtime deadline; do not grant more runtime because compilation is slow.
type COptions=Readonly<{maxBytes:number;audit:boolean;epochs?:CEpochs;signal?:AbortSignal;timeoutMs?:number;initTimeoutMs?:number;softwareDiagnostic?:boolean;onAuditBlock?:(epoch:number,block:number,words:Uint32Array)=>Promise<void>}>;
export type ActorCCheckpoint={epoch:number;clock:number;batches:number;updates:number;skipped:number;value:number;weighted:number;gradientNorm:number;minMargin:number;nearKinks:number;
 params:Float32Array;moments:Float32Array;variances:Float32Array;lastGradient:Float32Array;rGradient:Float32Array;bGradient:Float32Array;
 criticHash:string;teacherHash:string;bytes:Uint8Array;cGradient:Float32Array;auditHashes?:string[]};
const good=(v:unknown,n:number):v is Float32Array=>v instanceof Float32Array&&v.length===n&&v.every(Number.isFinite);
const positiveZero=(a:Uint32Array)=>a.every(v=>v===0);
const floatBits=(x:number)=>new Uint32Array(Float32Array.of(x).buffer)[0];
const metric=(x:number)=>Number.isFinite(x)&&x>=0;
const closeMetric=(a:number,b:number)=>Math.abs(a-b)<=1e-5+1e-4*Math.max(Math.abs(a),Math.abs(b));

export function validateCPack(u:Uint32Array,rows:number,mode:CMode,clock:number,prior:Uint32Array,epochs:CEpochs=2){
 const reject=(v:unknown)=>ensure(v,"invalid_readback");reject(u.length===PACK&&(epochs===2||epochs===80));
 const f=new Float32Array(u.buffer,u.byteOffset,u.length),o=7*P,tail=rows%64;
 if(u[o+4]===128&&(u[o+31]>0||u[o+51]>0))throw new RVSPUncertain();
 reject(u[o]===rows&&u[o+1]===rows&&u[o+3]===clock&&u[o+4]===0&&u[o+5]===24&&u[o+6]+u[o+7]===24&&u[o+2]===clock+u[o+6]&&u[o+2]<=24*epochs&&u[o+12]===0&&u[o+31]===0&&u[o+51]===0&&u[o+38]===tag(mode)&&u[o+39]===0&&f.subarray(0,o).every(Number.isFinite)&&f.subarray(2*P,3*P).every(v=>v>=0)&&[8,9,10,13,14,15,16,17,18,19,20,21,22,40,41,42,43].every(i=>metric(f[o+i])));
 reject(u[o+45]>0&&u[o+45]<=u[o+47]&&u[o+47]<=u[o+46]&&u[o+46]<=1024&&u[o+47]<=16*tail&&u[o+44]<=16*rows&&u[o+48]===u[o+53]&&u[o+49]===u[o+54]&&u[o+52]+u[o+53]+u[o+54]+u[o+55]===rows);
 reject(u[o+44]>=rows-u[o+52]+15*u[o+55]&&u[o+44]<=16*(rows-u[o+52])&&u[o+48]+u[o+49]+u[o+50]<=u[o+44]&&u[o+44]>=24*u[o+45]&&u[o+44]<=24*u[o+46]&&((u[o+48]+u[o+49]!==u[o+44])||(f[o+41]===0&&f[o+43]===0))&&((u[o+6]===0)===(f[o+9]===0)));
 if(mode==="C")reject(positiveZero(u.subarray(4*P,6*P))&&positiveZero(u.subarray(o+15,o+38)));
 else reject(u[o+23]+u[o+24]===rows&&u[o+27]+u[o+28]+u[o+29]===rows);
 reject(u[o+13]===floatBits(Math.fround(Math.fround(f[o+19]+f[o+21])+f[o+42]))&&closeMetric(f[o+8],f[o+15]+f[o+17]+f[o+40]));
 for(let i=0;i<P;i++)reject(u[3*P+i]===floatBits(Math.fround(Math.fround(f[4*P+i]+f[5*P+i])+f[6*P+i])));
 if(u[o+6]===0)reject(u.subarray(0,3*P).every((v,i)=>v===prior[i])&&f.subarray(3*P,4*P).every(v=>v===0));
 for(const [i,k] of [[3,14],[4,20],[5,22],[6,43]]){const n=Math.sqrt(f.subarray(i*P,(i+1)*P).reduce((s,v)=>s+v*v,0));reject((n===0)===(f[o+k]===0)&&closeMetric(n,f[o+k]));}
 return {u,f,o};
}
export class ResidentActorC {
 readonly reservation:ReturnType<typeof actorCReservation>;readonly rows:number;readonly mode:CMode;readonly criticHash:string;readonly teacherHash:string;
 readonly counters={allocatedBytes:0,buffersCreated:0,buffersDestroyed:0,pipelineCreates:0,writes:0,uploadBytes:0,submits:0,dispatches:0,copies:0,copyBytes:0,maps:0,checkpointReads:0,checkpointBytes:0,auditReads:0,auditBytes:0,batches:0,updates:0,skipped:0,epochs:0,teacherUploads:0};
 private readonly device:Device;private readonly audit:boolean;private readonly epochs:CEpochs;private readonly signal?:AbortSignal;private readonly timeoutMs:number;private readonly initTimeoutMs:number;
 private readonly buffers=new Map<string,Buffer>();private readonly ops=new Map<string,Work>();private readonly source:ReturnType<typeof claimNativeCTeacher>;
 private rollout?:Awaited<ReturnType<typeof createActorCRollout>>;private term?:Awaited<ReturnType<typeof createActorCTerm>|ReturnType<typeof createActorSharedCTerm>>;private readonly sink?:COptions["onAuditBlock"];private initialized=false;private closed=false;private lost=false;private busy=false;private stopPending?:(reason:Reason)=>void;
 private clock=0;private epoch=0;private lastState:Uint32Array;private readonly abort=()=>this.close();
 readonly teacherTransferred=true;
 static fromResidentTeacher(seed:number,mode:CMode,device:Device,input:CInputs,opt:COptions,ticket:NativeCTeacherTransfer){
  return new ResidentActorC(seed,mode,device,input,opt,ticket);
 }
 private constructor(seed:number,mode:CMode,device:Device,input:CInputs,opt:COptions,ticket:NativeCTeacherTransfer){
  ensure((mode==="C"||mode==="RBC")&&[0,9].includes(seed)&&input!==null&&typeof input==="object"&&opt!==null&&typeof opt==="object"&&typeof opt.audit==="boolean");
  this.device=device;this.signal=opt.signal;this.timeoutMs=opt.timeoutMs??30000;this.initTimeoutMs=opt.initTimeoutMs??30000;this.audit=opt.audit;this.epochs=opt.epochs??EPOCHS;ensure(this.epochs===EPOCHS||(this.epochs===80&&!this.audit));this.mode=mode;this.sink=opt.onAuditBlock;ensure(this.audit===Boolean(this.sink));
  this.reservation=actorCReservation(seed,this.audit,mode);this.rows=this.reservation.rows;
  ensure(!this.signal?.aborted,"cancelled");ensure(Number.isFinite(this.timeoutMs)&&this.timeoutMs>0&&this.timeoutMs<=30000
   &&Number.isFinite(this.initTimeoutMs)&&this.initTimeoutMs>0&&this.initTimeoutMs<=(opt.softwareDiagnostic===true?75000:30000),"timeout");
  const l=device.limits;ensure(Number.isSafeInteger(opt.maxBytes)&&opt.maxBytes<=CAP&&opt.maxBytes>=combinedCReservation(seed,this.audit,mode,this.epochs)
   &&[l.maxBufferSize,l.maxStorageBufferBindingSize,l.maxStorageBuffersPerShaderStage,l.maxComputeInvocationsPerWorkgroup,l.maxComputeWorkgroupSizeX,l.maxComputeWorkgroupsPerDimension].every(Number.isSafeInteger)
   &&this.reservation.buffers.every(b=>b.size<=Math.min(l.maxBufferSize,l.maxStorageBufferBindingSize))&&l.maxStorageBuffersPerShaderStage>=8
   &&l.maxComputeInvocationsPerWorkgroup>=64&&l.maxComputeWorkgroupSizeX>=64&&l.maxComputeWorkgroupsPerDimension>=Math.ceil(PACK/64),"resource_limit");
  ensure(input.rows===this.rows&&input.clock===0&&digest(input.criticHash)&&digest(input.teacherHash)&&good(input.params,P)&&good(input.moments,P)&&good(input.variances,P)&&input.variances.every(v=>v>=0));
  this.criticHash=input.criticHash;this.teacherHash=input.teacherHash;
  const network=new Float32Array(3*P);network.set(input.params);network.set(input.moments,P);network.set(input.variances,2*P);this.lastState=new Uint32Array(network.buffer.slice(0));
  this.source=claimNativeCTeacher(ticket,device,seed,mode,this.criticHash,this.teacherHash);
  this.buffers.set("teacher",this.source.buffer);
  try{
   ensure(this.source.graphNodes===90&&good(this.source.scores,this.rows)&&this.source.scores.every(v=>v>=0&&v<=1));
   for(const spec of this.reservation.buffers){
    if(spec.name==="teacher")continue;
    this.buffers.set(spec.name,device.createBuffer({size:spec.size,usage:spec.usage}));this.counters.buffersCreated++;this.counters.allocatedBytes+=spec.size;
   }
   this.write("network",network);
   if(mode==="RBC"){this.write("scorePhaseRB",Uint32Array.of(0));this.write("scorePhaseC",Uint32Array.of(1));}
  }catch(e){this.close();throw e instanceof RVIError?e:new RVIError("compute_failed");}
  const gone=()=>{this.lost=true;this.close();};void device.lost.then(gone,gone);this.signal?.addEventListener("abort",this.abort,{once:true});
 }
 get isClosed(){return this.closed;}
 private check(){if(this.lost)throw new RVIError("device_lost");if(this.signal?.aborted)throw new RVIError("cancelled");ensure(!this.closed,"closed");this.source.check();}
 private buffer(n:string){const b=this.buffers.get(n);ensure(b);return b;}
 private write(n:string,data:Float32Array|Uint32Array){this.device.queue.writeBuffer(this.buffer(n),0,data);this.counters.writes++;this.counters.uploadBytes+=data.byteLength;}
 private pass(e:Encoder,n:string,x:number){const op=this.ops.get(n);ensure(op);const p=e.beginComputePass();p.setPipeline(op.pipeline);p.setBindGroup(0,op.bind);p.dispatchWorkgroups(x,1);p.end();this.counters.dispatches++;}
 private copy(e:Encoder,from:string,to:string,n:number){e.copyBufferToBuffer(this.buffer(from),0,this.buffer(to),0,n);this.counters.copies++;this.counters.copyBytes+=n;}
 private submit(e:Encoder){this.device.queue.submit([e.finish()]);this.counters.submits++;}
 private async bounded<T>(timeoutMs:number,work:(wait:<V>(p:Promise<V>)=>Promise<V>,check:()=>void)=>Promise<T>):Promise<T>{
  this.check();ensure(!this.busy);this.busy=true;
  let stop!:(reason:Reason)=>void;const interrupted=new Promise<never>((_,reject)=>{stop=reason=>reject(new RVIError(reason));});void interrupted.catch(()=>{});
  this.stopPending=stop;const cancel=()=>stop("cancelled");this.signal?.addEventListener("abort",cancel,{once:true});const deadline=performance.now()+timeoutMs,timer=setTimeout(()=>stop("timeout"),timeoutMs);
  const check=()=>{this.check();ensure(performance.now()<deadline,"timeout");},wait=<V>(p:Promise<V>)=>Promise.race([p,interrupted]);
  try{check();return await work(wait,check);}
  catch(e){this.stopPending=undefined;this.close();throw e instanceof RVIError||e instanceof RVSPUncertain?e:new RVIError("compute_failed");}
  finally{this.stopPending=undefined;clearTimeout(timer);this.signal?.removeEventListener("abort",cancel);this.busy=false;}
 }
 async init(){
  this.check();ensure(!this.initialized);await this.bounded(this.initTimeoutMs,async(wait,check)=>{
   const shaders:Record<string,string>=prepareActorCShaders(this.audit);
   const specs:[string,string[],string[]][]=[
    ["actor_rb_forward",["progress","teacher","permutation","network","rowGR","rowGB","scoreInput","model"],["w","r","r","r","w","w","w","r"]],
    ["actor_rb_r_vjp",["progress","network","rowGR","rowStats",...(this.audit?["audit"]:[])],["w","r","w","w",...(this.audit?["w"]:[])]],
    ["actor_rb_b_vjp",["progress","network","rowGB","rowStats","scoreOut","guardMeta",...(this.audit?["audit"]:[])],["w","r","w","w","r","r",...(this.audit?["w"]:[])]],
    ["actor_rb_reduce",["progress","rowGR","rowGB","reduced"],["w","r","r","w"]],
    ["actor_rb_decide",["progress","reduced","rowStats"],["w","r","r"]],
    ["actor_adam",["network","reduced","corrections","progress"],["w","r","r","w"]],
    ["actor_advance",["progress"],["w"]],["actor_c_pack",["progress","network","reduced","pack"],["w","r","r","w"]],["actor_c_zero_rb",["progress","reduced"],["w","w"]],["actor_c_combine",["progress","reduced"],["w","w"]]
   ];
   if(this.audit)specs.push(["actor_c_clear",["audit"],["w"]],["actor_c_pre",["progress","network","audit"],["w","r","w"]],["actor_c_post",["progress","network","reduced","audit"],["w","r","r","w"]]);
   for(const [entry,names,access] of specs){
    check();const module=this.device.createShaderModule({code:shaders[entry]});
    const info=await wait(module.getCompilationInfo());check();ensure(!info.messages.some(m=>m.type==="error"),"compute_failed");
    const layout=this.device.createBindGroupLayout({entries:access.map((a,binding)=>({binding,visibility:4,buffer:{type:a==="r"?"read-only-storage":"storage"}}))});
    const pipelineLayout=this.device.createPipelineLayout({bindGroupLayouts:[layout]});
    const bind=this.device.createBindGroup({layout,entries:names.map((name,binding)=>({binding,resource:{buffer:name==="model"?this.source.model:this.buffer(name)}}))});
    const pipeline=await wait(this.device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}}));check();this.ops.set(entry,{pipeline,bind});this.counters.pipelineCreates++;
   }
   const b=(name:string)=>this.buffer(name),base={graphNodes:90,rows:this.rows,vjp:this.source.vjp,model:this.source.model,physics:this.source.physics,progress:b("progress"),network:b("network"),rollout:b("rollout"),rolloutControl:b("rolloutControl")},opt={signal:this.signal,timeoutMs:this.initTimeoutMs,check:()=>this.check()};
   this.rollout=await wait(createActorCRollout(this.device,{...base,origins:b("teacher"),permutation:b("permutation")},opt));check();
   const termResources={...base,rowGB:b("rowGB"),rowStats:b("rowStats"),cAccumulator:b("cAccumulator"),reduced:b("reduced"),scoreInput:b("scoreInput"),scoreOut:b("scoreOut"),guardMeta:b("guardMeta"),...(this.audit?{audit:b("audit")}:{})};
   if(this.mode==="RBC")this.term=await wait(createActorSharedCTerm(this.device,{...termResources,scorePhaseRB:b("scorePhaseRB"),scorePhaseC:b("scorePhaseC")},opt));
   else this.term=await wait(createActorCTerm(this.device,termResources,opt));check();
   this.counters.pipelineCreates+=this.rollout.counters.pipelineCreates+this.term.counters.pipelineCreates;this.initialized=true;
  });
 }
 private async map(wait:<T>(p:Promise<T>)=>Promise<T>,check:()=>void,name:string,n:number):Promise<ArrayBuffer>{
  const b=this.buffer(name);let mapped=false;
  try{
   const pending=b.mapAsync(1,0,n);
   try{await wait(pending);}catch(e){if(e instanceof RVIError)throw e;
    try{await wait(this.device.lost);}catch(error){if(error instanceof RVIError&&error.reason!=="timeout")throw error;throw new RVIError("compute_failed");}throw new RVIError("device_lost");}
   mapped=true;check();const r=b.getMappedRange(0,n);ensure(r.byteLength===n,"invalid_readback");const result=r.slice(0);b.unmap();mapped=false;check();this.counters.maps++;return result;
  }finally{if(mapped)try{b.unmap();}catch{/* device unavailable */}}
 }
 /** Structural witness validation only; independent F9 compares exact raw
  * trajectory and VJP values. No witness values are fed to computation. */
 private validateAuditBlock(words:Uint32Array,batch:number,order:Uint32Array,previous:Uint32Array,clock:number){
  const reject=(v:unknown)=>ensure(v,"invalid_readback");reject(words.length===CL.auditBytes/4);
  const f=new Float32Array(words.buffer,words.byteOffset,words.length);
  for(let slot=0;slot<2;slot++){
   const base=slot*block,a=base+batchOff,off=a+48,n=Math.min(B,this.rows-(batch+slot)*B),v=words[a+38];
   if(words[a+7]===128)throw new RVSPUncertain();
   reject(words[a+7]===0&&words[a]===clock&&words[a+2]===n&&words[a+3]===(batch+slot)*B&&words[a+4]<=1&&words[a+1]===clock+words[a+4]&&v>0&&v<=16*n);
   reject(words.subarray(off,off+3*P).every((x,i)=>x===previous[i])&&f.subarray(off,off+10*P).every(Number.isFinite)&&f.subarray(off+5*P,off+6*P).every(x=>x>=0));
   const post=words.subarray(off+3*P,off+6*P);if(words[a+4]===0)reject(post.every((x,i)=>x===previous[i]));
   let nonzero=false;for(let i=0;i<P;i++){const g=off+6*P+i;reject(words[g]===floatBits(Math.fround(Math.fround(f[g+P]+f[g+2*P])+f[g+3*P])));nonzero||=f[g]!==0;}
   reject(Number(nonzero)===words[a+4]);
   if(this.mode==="C")reject(positiveZero(words.subarray(base,base+B*ROW))&&positiveZero(words.subarray(off+7*P,off+9*P)));
   else for(let j=0;j<n;j++){const r=base+j*ROW;reject(words[r]===order[(batch+slot)*B+j]&&f[r+11]===this.source.scores[words[r]]);}
   reject(positiveZero(words.subarray(base+n*ROW,base+B*ROW)));
   let origin=-1,step=-1,stop=0;
   for(let j=0;j<v;j++){
    const r=base+B*ROW+j*CL.visitAuditWords,oi=words[r+14],t=words[r+15],st=words[r+16],flags=words[r+17];
    reject(oi<n&&t<16&&st<=4&&st!==1&&flags===(st===2?0:st===3?3:1)&&f.subarray(r,r+14).every(Number.isFinite)&&f.subarray(r+18,r+21).every(Number.isFinite));
    reject(oi===origin?(stop===0&&t===step+1):(oi>origin&&t===0&&(origin===-1||stop!==0)));
    reject(words[r+21]===j&&f.subarray(r+22,r+CL.visitAuditWords).every(Number.isFinite));
    origin=oi;step=t;stop=st;
   }
   reject(stop!==0&&positiveZero(words.subarray(base+B*ROW+v*CL.visitAuditWords,a)));
   clock=words[a+1];previous=post.slice();
  }
  return {previous,clock};
 }
 async trainEpoch(order:Uint32Array):Promise<ActorCCheckpoint>{
  this.check();ensure(this.initialized&&!this.busy&&this.rollout&&this.term&&order instanceof Uint32Array&&order.length===this.rows&&order.every(v=>v<this.rows)&&new Set(order).size===this.rows);
  ensure(this.clock+24<=24*this.epochs&&this.epoch<this.epochs);const permutation=order.slice();
  return this.bounded(this.timeoutMs,async(wait,check)=>{
   const p=new Uint32Array(W),f=new Float32Array(p.buffer);p[0]=this.rows;p[2]=p[3]=this.clock;f[10]=1e30;p[38]=tag(this.mode);
   const corrections=new Float32Array(48);for(let i=0;i<24;i++){const t=this.clock+i+1;corrections[2*i]=1-.9**t;corrections[2*i+1]=1-.999**t;}
   check();this.write("permutation",permutation);this.write("progress",p);this.write("corrections",corrections);
   const auditHashes:string[]=[];let auditState=this.lastState,auditClock=this.clock;
   let e=this.device.createCommandEncoder();
   for(let b=0;b<24;b++){
    check();if(this.audit&&b%2===0)this.pass(e,"actor_c_clear",64);
    if(this.audit)this.pass(e,"actor_c_pre",Math.ceil(3*P/64));
    if(this.mode==="RBC"){
     ensure(this.term&&"encodeRBScore" in this.term);this.pass(e,"actor_rb_forward",1);this.term.encodeRBScore(e,Math.min(B,this.rows-b*B));this.counters.dispatches++;
     this.pass(e,"actor_rb_r_vjp",1);this.pass(e,"actor_rb_b_vjp",1);this.pass(e,"actor_rb_reduce",Math.ceil(P/64));this.pass(e,"actor_rb_decide",1);
    }else this.pass(e,"actor_c_zero_rb",Math.ceil(3*P/64));
    this.rollout!.encode(e);this.term!.encode(e);this.counters.dispatches+=84;
    this.pass(e,"actor_c_combine",1);this.pass(e,"actor_adam",Math.ceil(P/64));
    if(this.audit)this.pass(e,"actor_c_post",Math.ceil(4*P/64));this.pass(e,"actor_advance",1);
    if(this.audit&&b%2===1){
     this.copy(e,"audit","auditMap",CL.auditBytes);this.submit(e);
     const words=new Uint32Array(await this.map(wait,check,"auditMap",CL.auditBytes));
     const v=this.validateAuditBlock(words,b-1,permutation,auditState,auditClock);auditState=v.previous;auditClock=v.clock;
     const h=await wait(crypto.subtle.digest("SHA-256",words.buffer as ArrayBuffer));check();
     auditHashes.push(Array.from(new Uint8Array(h),v=>v.toString(16).padStart(2,"0")).join(""));
     await wait(this.sink!(this.epoch+1,(b-1)/2,words));check();
     this.counters.auditReads++;this.counters.auditBytes+=CL.auditBytes;e=this.device.createCommandEncoder();
    }
   }
   this.pass(e,"actor_c_pack",Math.ceil(PACK/64));this.copy(e,"pack","packMap",4*PACK);this.submit(e);
   const bytes=await this.map(wait,check,"packMap",4*PACK),{u,f:v,o}=validateCPack(new Uint32Array(bytes),this.rows,this.mode,this.clock,this.lastState,this.epochs);
   check();if(this.audit)ensure(auditClock===u[o+2]&&auditState.every((x,i)=>x===u[i]),"invalid_readback");this.clock=u[o+2];this.epoch++;this.lastState=u.slice(0,3*P);this.counters.checkpointReads++;this.counters.checkpointBytes+=bytes.byteLength;
   this.counters.batches+=24;this.counters.updates+=u[o+6];this.counters.skipped+=u[o+7];this.counters.epochs++;
   return {epoch:this.epoch,clock:this.clock,batches:24,updates:u[o+6],skipped:u[o+7],value:v[o+8],weighted:v[o+8],gradientNorm:v[o+9],minMargin:v[o+10],nearKinks:u[o+11],
    params:v.slice(0,P),moments:v.slice(P,2*P),variances:v.slice(2*P,3*P),lastGradient:v.slice(3*P,4*P),rGradient:v.slice(4*P,5*P),bGradient:v.slice(5*P,6*P),cGradient:v.slice(6*P,7*P),
    criticHash:this.criticHash,teacherHash:this.teacherHash,bytes:new Uint8Array(bytes),...(this.audit?{auditHashes}:{})};
  });
 }
 close(){if(this.closed)return;this.closed=true;this.stopPending?.(this.lost?"device_lost":this.signal?.aborted?"cancelled":"closed");this.signal?.removeEventListener("abort",this.abort);this.rollout?.close();this.term?.close();this.rollout=undefined;this.term=undefined;
  for(const b of this.buffers.values())try{b.destroy();this.counters.buffersDestroyed++;}catch{/* device loss */}this.buffers.clear();this.ops.clear();
 }
}
