/** RVA03. Private, isolated resident R-only actor. No public route.
 *
 * Inputs are already normalized and detached by the stock frozen critic teacher.
 * F1 owns profile admission, teacher/critic identities and permutation provenance.
 * This module owns only f32 MLP regression, the original Adam state machine, and
 * bounded GPU lifetime. Neither the critic nor the teacher is retrained here.
 */
import {RVIError,type Buffer,type Device,type Encoder,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
// RVA05_ACTOR_TRANSFER_IMPORT_BEGIN
import {prepareActorRFusedShader} from "./optimal_webgpu_actor_r_fused.ts";
import {r80Roster} from "./optimal_webgpu_rvi_selective_train.ts";
import {claimNativeTeacher,type NativeTeacherTransfer} from "./optimal_webgpu_rva_actor_handoff.ts";
// RVA05_ACTOR_TRANSFER_IMPORT_END

export const ACTOR_R_ROWS=1534,ACTOR_R_BATCH=64,ACTOR_R_PARAMS=338;
const N=ACTOR_R_ROWS,B=ACTOR_R_BATCH,P=ACTOR_R_PARAMS;
const W=16, PACK=4*P+W, ROW_AUDIT=36, BATCH_AUDIT=7*P+8,MAX_CLOCK=48,MAX_EPOCHS=2;
const STORAGE=128,COPY_SRC=4,COPY_DST=8,MAP_READ=1,MAX=16*1024*1024;
const finiteWGSL="fn finite(x:f32)->bool{return (bitcast<u32>(x)&0x7f800000u)!=0x7f800000u;}";
const hash=(v:unknown)=>typeof v==="string"&&/^[0-9a-f]{64}$/.test(v);
function requireThat(ok:unknown,reason:Reason="unsupported_profile"):asserts ok {
 if(!ok)throw new RVIError(reason);
}
const good=(x:unknown,n:number):x is Float32Array=>x instanceof Float32Array&&x.length===n&&x.every(Number.isFinite);
export type ActorRInputs={
 rows:number; states:Float32Array; actions:Float32Array; scores:Float32Array;
 params:Float32Array; moments:Float32Array; variances:Float32Array; clock:number;
 criticHash:string; teacherHash:string;
};
// RVA05_ACTOR_TRANSFER_TYPES_BEGIN
export type ActorRTransferredInputs=Omit<ActorRInputs,"states"|"actions"|"scores">;
// RVA05_ACTOR_TRANSFER_TYPES_END
export type ActorROptions={maxBytes:number;audit?:boolean;signal?:AbortSignal;timeoutMs?:number};
export type ActorRCheckpoint={
 epoch:number;clock:number;batches:number;updates:number;skipped:number;
 value:number;weighted:number;gradientNorm:number;minMargin:number;nearKinks:number;
 params:Float32Array;moments:Float32Array;variances:Float32Array;
 lastGradient:Float32Array;criticHash:string;teacherHash:string;bytes:Uint8Array;
 audit?:Uint32Array;
};
type Inventory=Readonly<{name:string;size:number;usage:number}>;
type Plan=Readonly<{totalBytes:number;deviceBytes:number;hostBytes:number;buffers:readonly Inventory[];auditWords:number}>;
const rw=STORAGE|COPY_DST|COPY_SRC;
export function actorRReservation(rows:number,audit=false):Plan {
 requireThat(Number.isSafeInteger(rows)&&rows>=1&&rows<=N&&typeof audit==="boolean");return actorPlan(rows,audit);
}
export function actorR80Reservation(seed:number,audit=false):Plan{requireThat(typeof audit==="boolean");return actorPlan(r80Roster(seed)[0],audit);}
function actorPlan(rows:number,audit:boolean):Plan {
 const batches=Math.ceil(rows/B), auditWords=audit?rows*ROW_AUDIT+batches*BATCH_AUDIT:0;
 const buffers:Inventory[]=[
  {name:"teacher",size:9*rows*4,usage:STORAGE|COPY_DST},
  {name:"permutation",size:rows*4,usage:STORAGE|COPY_DST},
  {name:"network",size:3*P*4,usage:STORAGE|COPY_DST},
  {name:"rowGradient",size:B*P*4,usage:STORAGE},
  {name:"rowStats",size:3*B*4,usage:STORAGE},
  {name:"reduced",size:P*4,usage:STORAGE},
  {name:"progress",size:W*4,usage:STORAGE|COPY_DST},
  {name:"corrections",size:2*batches*4,usage:STORAGE|COPY_DST},
  {name:"pack",size:PACK*4,usage:rw},
  {name:"packMap",size:PACK*4,usage:MAP_READ|COPY_DST},
 ];
 if(audit)buffers.push({name:"audit",size:auditWords*4,usage:STORAGE|COPY_SRC},{name:"auditMap",size:auditWords*4,usage:MAP_READ|COPY_DST});
 const deviceBytes=buffers.reduce((n,b)=>n+b.size,0);
 // Conservative private engineering reservation, not a claim about physical RSS.
 // Duplicate explicit inventory for driver/queue overlap; local arrays, input
 // copies, epoch map/detached copies and interpreter slop bounded separately.
 const hostBytes=4*deviceBytes+2*1024*1024;
 return Object.freeze({totalBytes:2*deviceBytes+hostBytes,deviceBytes,hostBytes,buffers:Object.freeze(buffers.map(b=>Object.freeze(b))),auditWords});
}

const batchPrelude=`
fn count()->u32{let n=atomicLoad(&pr[0]);let base=atomicLoad(&pr[1]);if(base>=n){return 0u;}return min(${B}u,n-base);}
${finiteWGSL}
`;
function forwardShader(audit:boolean){return `
@group(0) @binding(0) var<storage,read> teacher:array<f32>;
@group(0) @binding(1) var<storage,read> perms:array<u32>;
@group(0) @binding(2) var<storage,read> net:array<f32>;
@group(0) @binding(3) var<storage,read_write> grad:array<f32>;
@group(0) @binding(4) var<storage,read_write> row_stats:array<f32>;
@group(0) @binding(5) var<storage,read_write> pr:array<atomic<u32>>;
${audit?"@group(0) @binding(6) var<storage,read_write> witness:array<u32>;":""}
${batchPrelude}
@compute @workgroup_size(64) fn actor_forward_vjp(@builtin(global_invocation_id) id:vec3u){
 let j=id.x;let n=count();if(j>=n||atomicLoad(&pr[4])!=0u){return;}
 let position=atomicLoad(&pr[1])+j;let row=perms[position];
 if(row>=atomicLoad(&pr[0])){atomicOr(&pr[4],1u);return;}
 var x:array<f32,6>;var h:array<f32,14>;var z:array<f32,14>;var dh:array<f32,14>;var dz:array<f32,14>;
 ${audit?"var hraw:array<f32,14>;var zraw:array<f32,14>;var hm=0u;var zm=0u;":""}
 var y:array<f32,2>;var delta:array<f32,2>;
 var min_margin=1e30;var kink_count=0u;var ok=true;
 for(var i=0u;i<6u;i++){x[i]=teacher[9u*row+i];ok=ok&&finite(x[i]);}
 for(var k=0u;k<14u;k++){
  var v=net[84u+k];for(var i=0u;i<6u;i++){v+=x[i]*net[14u*i+k];}
  ok=ok&&finite(v);h[k]=max(0.,v);min_margin=min(min_margin,abs(v));kink_count+=select(0u,1u,abs(v)<=0.0001);
  ${audit?"hraw[k]=v;if(v>0.){hm|=1u<<k;}":""}
 }
 for(var k=0u;k<14u;k++){
  var v=net[294u+k];for(var i=0u;i<14u;i++){v+=h[i]*net[98u+14u*i+k];}
  ok=ok&&finite(v);z[k]=max(0.,v);min_margin=min(min_margin,abs(v));kink_count+=select(0u,1u,abs(v)<=0.0001);
  ${audit?"zraw[k]=v;if(v>0.){zm|=1u<<k;}":""}
 }
 var loss=0.;
 for(var k=0u;k<2u;k++){
  var raw=net[336u+k];for(var i=0u;i<14u;i++){raw+=z[i]*net[308u+2u*i+k];}
  y[k]=tanh(raw);let target_u=teacher[9u*row+6u+k];let err=y[k]-target_u;
  // one_step_terms(R): mean squared error over both actions on actual batch.
  delta[k]=(2.*err/f32(n*2u))*(1.-y[k]*y[k]);loss+=err*err;
  ok=ok&&finite(raw)&&finite(y[k])&&finite(delta[k])&&finite(target_u)&&target_u>=-1.&&target_u<=1.;
 }
 loss/=2.;let score=teacher[9u*row+8u];ok=ok&&finite(score)&&score>=0.&&score<=1.;
 let off=j*${P}u;
 for(var k=0u;k<14u;k++){var v=0.;for(var i=0u;i<2u;i++){v+=delta[i]*net[308u+2u*k+i];}dz[k]=select(0.,v,z[k]>0.);}
 for(var k=0u;k<14u;k++){var v=0.;for(var i=0u;i<14u;i++){v+=dz[i]*net[98u+14u*k+i];}dh[k]=select(0.,v,h[k]>0.);}
 for(var k=0u;k<14u;k++){
  for(var i=0u;i<6u;i++){grad[off+14u*i+k]=x[i]*dh[k];}
  grad[off+84u+k]=dh[k];for(var i=0u;i<14u;i++){grad[off+98u+14u*i+k]=h[i]*dz[k];}
  grad[off+294u+k]=dz[k];for(var i=0u;i<2u;i++){grad[off+308u+2u*k+i]=z[k]*delta[i];}
 }
 grad[off+336u]=delta[0];grad[off+337u]=delta[1];
 for(var k=0u;k<${P}u;k++){ok=ok&&finite(grad[off+k]);}
 if(!ok||!finite(loss)||!finite(min_margin)){atomicOr(&pr[4],1u);return;}
 row_stats[3u*j]=loss;row_stats[3u*j+1u]=min_margin;row_stats[3u*j+2u]=f32(kink_count);
 ${audit?`let a=position*${ROW_AUDIT}u;witness[a]=row;witness[a+1u]=bitcast<u32>(y[0]);witness[a+2u]=bitcast<u32>(y[1]);
 witness[a+3u]=hm;witness[a+4u]=zm;witness[a+5u]=bitcast<u32>(min_margin);witness[a+6u]=bitcast<u32>(loss);witness[a+7u]=bitcast<u32>(score);
 for(var k=0u;k<14u;k++){witness[a+8u+k]=bitcast<u32>(hraw[k]);witness[a+22u+k]=bitcast<u32>(zraw[k]);}`:""}
}
`;}
const reduceShader=`
@group(0) @binding(0) var<storage,read> grad:array<f32>;
@group(0) @binding(1) var<storage,read_write> summed:array<f32>;
@group(0) @binding(2) var<storage,read_write> pr:array<atomic<u32>>;
${batchPrelude}
@compute @workgroup_size(64) fn actor_reduce(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(i>=${P}u||atomicLoad(&pr[4])!=0u){return;}
 let n=count();if(n==0u){atomicOr(&pr[4],2u);return;}
 var g=0.;for(var j=0u;j<n;j++){g+=grad[j*${P}u+i];}
 if(!finite(g)){atomicOr(&pr[4],2u);return;}
 summed[i]=g;if(g!=0.){atomicOr(&pr[12],1u);}
}
`;
const decideShader=`
@group(0) @binding(0) var<storage,read> summed:array<f32>;
@group(0) @binding(1) var<storage,read> row_stats:array<f32>;
@group(0) @binding(2) var<storage,read_write> pr:array<atomic<u32>>;
${batchPrelude}
@compute @workgroup_size(1) fn actor_decide(){
 if(atomicLoad(&pr[4])!=0u){return;}
 let n=count();var loss=0.;var norm2=0.;var min_margin=bitcast<f32>(atomicLoad(&pr[10]));var kink_count=atomicLoad(&pr[11]);
 let flag=atomicLoad(&pr[12]);let batches=atomicLoad(&pr[5]);let accepted=atomicLoad(&pr[6]);
 var ok=n>0u&&flag<=1u&&atomicLoad(&pr[1])==batches*${B}u&&accepted+atomicLoad(&pr[7])==batches&&atomicLoad(&pr[2])==atomicLoad(&pr[3])+accepted;
 var actual_nonzero=false;
 for(var i=0u;i<n;i++){let l=row_stats[3u*i];let margin=row_stats[3u*i+1u];let k=row_stats[3u*i+2u];
  ok=ok&&finite(l)&&l>=0.&&finite(margin)&&margin>=0.&&finite(k)&&k>=0.&&k<=28.&&floor(k)==k;
  loss+=l;min_margin=min(min_margin,margin);kink_count+=u32(k);
 }
 for(var i=0u;i<${P}u;i++){let g=summed[i];ok=ok&&finite(g);actual_nonzero=actual_nonzero||g!=0.;norm2+=g*g;}
 ok=ok&&flag==select(0u,1u,actual_nonzero);
 loss/=f32(n);let norm=sqrt(norm2);let frac=f32(n)/f32(atomicLoad(&pr[0]));
 let epoch_loss=bitcast<f32>(atomicLoad(&pr[8]))+loss*frac;
 let epoch_norm=bitcast<f32>(atomicLoad(&pr[9]))+norm*frac;
 if(!ok||!finite(loss)||!finite(norm)||!finite(epoch_loss)||!finite(epoch_norm)){atomicOr(&pr[4],4u);return;}
 atomicStore(&pr[8],bitcast<u32>(epoch_loss));atomicStore(&pr[9],bitcast<u32>(epoch_norm));
 atomicStore(&pr[10],bitcast<u32>(min_margin));atomicStore(&pr[11],kink_count);atomicStore(&pr[13],bitcast<u32>(loss));atomicStore(&pr[14],bitcast<u32>(norm));
 // Stock batch rule: all-zero gradients leave every param, moment and clock unchanged.
 if(atomicLoad(&pr[12])==1u){atomicAdd(&pr[2],1u);}
}
`;
const adamShader=`
@group(0) @binding(0) var<storage,read_write> net:array<f32>;
@group(0) @binding(1) var<storage,read> summed:array<f32>;
@group(0) @binding(2) var<storage,read> corrections:array<f32>;
@group(0) @binding(3) var<storage,read_write> pr:array<atomic<u32>>;
${batchPrelude}
@compute @workgroup_size(64) fn actor_adam(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(i>=${P}u||atomicLoad(&pr[4])!=0u){return;}
 let flag=atomicLoad(&pr[12]);let clock=atomicLoad(&pr[2]);let start=atomicLoad(&pr[3]);let batches=(atomicLoad(&pr[0])+${B-1}u)/${B}u;
 if(flag>1u||clock!=start+atomicLoad(&pr[6])+flag){atomicOr(&pr[4],8u);return;}
 if(flag==0u){return;}
 if(clock<=start||clock-start>batches){atomicOr(&pr[4],8u);return;}
 let c1=corrections[2u*(clock-start-1u)];let c2=corrections[2u*(clock-start-1u)+1u];
 let g=summed[i];let m=.9*net[${P}u+i]+.1*g;let v=.999*net[2u*${P}u+i]+.001*g*g;
 let p=net[i]-.001*(m/c1)/(sqrt(v/c2)+1e-8);
 if(!finite(c1)||!finite(c2)||c1<=0.||c2<=0.||!finite(g)||!finite(m)||!finite(v)||v<0.||!finite(p)){atomicOr(&pr[4],8u);return;}
 net[i]=p;net[${P}u+i]=m;net[2u*${P}u+i]=v;
}
`;
const advanceShader=`
@group(0) @binding(0) var<storage,read_write> pr:array<atomic<u32>>;
${batchPrelude}
@compute @workgroup_size(1) fn actor_advance(){
 if(atomicLoad(&pr[4])!=0u){return;}let n=count();let flag=atomicLoad(&pr[12]);let batches=atomicLoad(&pr[5]);let accepted=atomicLoad(&pr[6]);
 if(n==0u||flag>1u||atomicLoad(&pr[1])!=batches*${B}u||accepted+atomicLoad(&pr[7])!=batches||atomicLoad(&pr[2])!=atomicLoad(&pr[3])+accepted+flag){atomicOr(&pr[4],16u);return;}
 atomicAdd(&pr[1],n);atomicAdd(&pr[5],1u);if(flag==1u){atomicAdd(&pr[6],1u);}else{atomicAdd(&pr[7],1u);}
 atomicStore(&pr[12],0u);
}
`;
const packShader=`
@group(0) @binding(0) var<storage,read> net:array<f32>;
@group(0) @binding(1) var<storage,read> summed:array<f32>;
@group(0) @binding(2) var<storage,read_write> pr:array<atomic<u32>>;
@group(0) @binding(3) var<storage,read_write> packed_out:array<u32>;
@compute @workgroup_size(64) fn actor_pack(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(i<3u*${P}u){packed_out[i]=bitcast<u32>(net[i]);}
 else if(i<4u*${P}u){packed_out[i]=bitcast<u32>(summed[i-3u*${P}u]);}
 else if(i<${PACK}u){packed_out[i]=atomicLoad(&pr[i-4u*${P}u]);}
}
`;
const auditPrefix=`
fn cell()->u32{return atomicLoad(&pr[0])*${ROW_AUDIT}u+atomicLoad(&pr[5])*${BATCH_AUDIT}u;}
`;
const auditPre=`
@group(0) @binding(0) var<storage,read> net:array<f32>;
@group(0) @binding(1) var<storage,read_write> pr:array<atomic<u32>>;
@group(0) @binding(2) var<storage,read_write> witness:array<u32>;
${auditPrefix}
@compute @workgroup_size(64) fn actor_audit_pre(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(atomicLoad(&pr[4])!=0u){return;}let a=cell();
 if(i<3u*${P}u){witness[a+8u+i]=bitcast<u32>(net[i]);}
 if(i==0u){witness[a]=atomicLoad(&pr[2]);}
}
`;
const auditPost=`
@group(0) @binding(0) var<storage,read> net:array<f32>;
@group(0) @binding(1) var<storage,read> summed:array<f32>;
@group(0) @binding(2) var<storage,read_write> pr:array<atomic<u32>>;
@group(0) @binding(3) var<storage,read_write> witness:array<u32>;
${batchPrelude}
${auditPrefix}
@compute @workgroup_size(64) fn actor_audit_post(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(atomicLoad(&pr[4])!=0u){return;}let a=cell();
 if(i<3u*${P}u){witness[a+8u+3u*${P}u+i]=bitcast<u32>(net[i]);}
 if(i<${P}u){witness[a+8u+6u*${P}u+i]=bitcast<u32>(summed[i]);}
 if(i==0u){witness[a+1u]=atomicLoad(&pr[2]);witness[a+2u]=count();witness[a+3u]=atomicLoad(&pr[1]);witness[a+4u]=atomicLoad(&pr[12]);witness[a+5u]=atomicLoad(&pr[13]);witness[a+6u]=atomicLoad(&pr[14]);witness[a+7u]=atomicLoad(&pr[4]);}
}
`;
export function prepareActorRShaders(audit=false){
 requireThat(typeof audit==="boolean");
 return {actor_forward_vjp:forwardShader(audit),actor_reduce:reduceShader,actor_decide:decideShader,actor_adam:adamShader,actor_advance:advanceShader,actor_pack:packShader,...(audit?{actor_audit_pre:auditPre,actor_audit_post:auditPost}:{})};
}
type Work={pipeline:unknown;bind:unknown};
export const ACTOR_R_LAYOUT=Object.freeze({progressWords:W,packWords:PACK,rowAuditWords:ROW_AUDIT,batchAuditWords:BATCH_AUDIT,packProgress:4*P});
export class ResidentActorR {
 readonly reservation:Plan;readonly rows:number;readonly criticHash:string;readonly teacherHash:string;
 readonly counters={allocatedBytes:0,buffersCreated:0,buffersDestroyed:0,pipelineCreates:0,writes:0,uploadBytes:0,submits:0,dispatches:0,copies:0,copyBytes:0,maps:0,checkpointReads:0,checkpointBytes:0,auditReads:0,auditBytes:0,batches:0,updates:0,skipped:0,epochs:0,teacherUploads:0};
 private readonly device:Device;private readonly audit:boolean;private readonly signal?:AbortSignal;private readonly timeoutMs:number;
 private readonly frozenScores:Float32Array;private readonly buffers=new Map<string,Buffer>();private readonly ops=new Map<string,Work>();
 private initialized=false;private closed=false;private lost=false;private busy=false;private stopPending?:((reason:Reason)=>void);
 private readonly fused:boolean;private readonly maxClock:number;private readonly maxEpochs:number;private clock:number;private epoch=0;private lastState:Uint32Array;
 private readonly abort=()=>this.close();
 // RVA05_ACTOR_FACTORY_BEGIN
 static fromResidentTeacher(device:Device,inputs:ActorRTransferredInputs,options:ActorROptions,transfer:NativeTeacherTransfer):ResidentActorR{
  requireThat(transfer!==null&&typeof transfer==="object");return new ResidentActorR(device,inputs,options,transfer);
 }
 static fromResidentTeacherR80(seed:number,device:Device,inputs:ActorRTransferredInputs,options:ActorROptions,transfer:NativeTeacherTransfer):ResidentActorR{
  requireThat(transfer!==null&&typeof transfer==="object");return new ResidentActorR(device,inputs,options,transfer,seed);
 }
 /** Experimental opt-in only; legacy R2/R80 factory remains modular. */
 static fromResidentTeacherR80Fused(seed:number,device:Device,inputs:ActorRTransferredInputs,options:ActorROptions,transfer:NativeTeacherTransfer):ResidentActorR{
  requireThat(transfer!==null&&typeof transfer==="object");return new ResidentActorR(device,inputs,options,transfer,seed,true);
 }
 get experimentalFusedR80(){return this.fused;}
 private transferred=false;
 get teacherTransferred(){return this.transferred;}
 // RVA05_ACTOR_FACTORY_END
 constructor(device:Device,inputs:ActorRInputs|ActorRTransferredInputs,options:ActorROptions,transfer?:NativeTeacherTransfer,r80Seed?:number,fused=false){
  requireThat(inputs!==null&&typeof inputs==="object"&&options!==null&&typeof options==="object"&&(options.audit===undefined||typeof options.audit==="boolean"));
  requireThat(typeof fused==="boolean"&&(!fused||r80Seed!==undefined&&transfer!==undefined));this.fused=fused;
  this.rows=inputs.rows;this.audit=options.audit===true;this.maxClock=r80Seed===undefined?MAX_CLOCK:1920;this.maxEpochs=r80Seed===undefined?MAX_EPOCHS:80;
  requireThat(r80Seed===undefined||transfer!==undefined&&this.rows===r80Roster(r80Seed)[0]);
  this.reservation=r80Seed===undefined?actorRReservation(this.rows,this.audit):actorR80Reservation(r80Seed,this.audit);
  this.signal=options.signal;this.timeoutMs=options.timeoutMs??30000;this.device=device;
  const {rows:n}=this,batches=Math.ceil(n/B),l=device.limits;
  requireThat(!this.signal?.aborted,"cancelled");
  requireThat(Number.isFinite(this.timeoutMs)&&this.timeoutMs>0&&this.timeoutMs<=75000,"timeout");
  requireThat(Number.isSafeInteger(options.maxBytes)&&this.reservation.totalBytes<=Math.min(options.maxBytes,MAX),"resource_limit");
  const limit=Math.min(l.maxBufferSize,l.maxStorageBufferBindingSize);
  requireThat(Number.isSafeInteger(limit)&&[l.maxBufferSize,l.maxStorageBufferBindingSize,l.maxStorageBuffersPerShaderStage,l.maxComputeInvocationsPerWorkgroup,l.maxComputeWorkgroupSizeX,l.maxComputeWorkgroupsPerDimension].every(Number.isSafeInteger)&&this.reservation.buffers.every(b=>b.size<=limit)
    &&l.maxStorageBuffersPerShaderStage>=(this.audit?7:6)&&l.maxComputeInvocationsPerWorkgroup>=64&&l.maxComputeWorkgroupSizeX>=64&&l.maxComputeWorkgroupsPerDimension>=Math.ceil(PACK/64),"resource_limit");
  requireThat(hash(inputs.criticHash)&&hash(inputs.teacherHash)&&Number.isSafeInteger(inputs.clock)&&inputs.clock>=0&&inputs.clock+batches<=this.maxClock
    &&good(inputs.params,P)&&good(inputs.moments,P)&&good(inputs.variances,P)&&inputs.variances.every(x=>x>=0));
  // RVA05_ACTOR_TEACHER_VALIDATION_BEGIN
  const legacy=inputs as ActorRInputs;
  if(transfer===undefined)requireThat(good(legacy.states,n*6)&&legacy.states.every(x=>x>=-1&&x<=1)&&good(legacy.actions,n*2)&&legacy.actions.every(x=>x>=-1&&x<=1)
    &&good(legacy.scores,n)&&legacy.scores.every(x=>x>=0&&x<=1));
  else requireThat(n===(r80Seed===undefined?N:r80Roster(r80Seed)[0])&&inputs.clock===0);
  // RVA05_ACTOR_TEACHER_VALIDATION_END
  this.clock=inputs.clock;this.criticHash=inputs.criticHash;this.teacherHash=inputs.teacherHash;
  const network=new Float32Array(3*P);network.set(inputs.params);network.set(inputs.moments,P);network.set(inputs.variances,2*P);
  this.lastState=new Uint32Array(network.buffer.slice(0));
  try{
   // RVA05_ACTOR_TRANSFER_ALLOCATION_BEGIN
   let teacher:Float32Array|undefined;
   if(transfer!==undefined){
    const owned=claimNativeTeacher(transfer,device,this.criticHash,this.teacherHash,r80Seed);
    this.buffers.set("teacher",owned.buffer);this.transferred=true;
    this.frozenScores=owned.scores;requireThat(good(this.frozenScores,n)&&this.frozenScores.every(x=>x>=0&&x<=1));
   }else{
    teacher=new Float32Array(9*n);this.frozenScores=legacy.scores.slice();
    for(let i=0;i<n;i++){teacher.set(legacy.states.subarray(6*i,6*i+6),9*i);teacher.set(legacy.actions.subarray(2*i,2*i+2),9*i+6);teacher[9*i+8]=this.frozenScores[i];}
   }
   for(const spec of this.reservation.buffers){
    if(this.transferred&&spec.name==="teacher")continue;
    const b=device.createBuffer({size:spec.size,usage:spec.usage});this.buffers.set(spec.name,b);this.counters.buffersCreated++;this.counters.allocatedBytes+=spec.size;
   }
   if(teacher!==undefined){this.write("teacher",teacher);this.counters.teacherUploads++;}
   this.write("network",network);
   // RVA05_ACTOR_TRANSFER_ALLOCATION_END
  }catch(e){this.close();if(transfer!==undefined&&e instanceof RVIError)throw e;throw new RVIError("compute_failed");}
  const gone=()=>{this.lost=true;this.close();};void device.lost.then(gone,gone);this.signal?.addEventListener("abort",this.abort,{once:true});
 }
 get isClosed(){return this.closed;}
 private check(){if(this.lost)throw new RVIError("device_lost");if(this.signal?.aborted)throw new RVIError("cancelled");if(this.closed)throw new RVIError("closed");}
 private buffer(name:string){const b=this.buffers.get(name);requireThat(b);return b;}
 private write(name:string,data:Float32Array|Uint32Array){this.device.queue.writeBuffer(this.buffer(name),0,data);this.counters.writes++;this.counters.uploadBytes+=data.byteLength;}
 private pass(e:Encoder,name:string,x:number){const op=this.ops.get(name);requireThat(op);const p=e.beginComputePass();p.setPipeline(op.pipeline);p.setBindGroup(0,op.bind);p.dispatchWorkgroups(x,1);p.end();this.counters.dispatches++;}
 private copy(e:Encoder,src:string,dst:string,n:number){e.copyBufferToBuffer(this.buffer(src),0,this.buffer(dst),0,n);this.counters.copies++;this.counters.copyBytes+=n;}
 private submit(e:Encoder){this.device.queue.submit([e.finish()]);this.counters.submits++;}
 private async bounded<T>(work:(wait:<V>(p:Promise<V>)=>Promise<V>,check:()=>void)=>Promise<T>):Promise<T>{
  this.check();requireThat(!this.busy);this.busy=true;
  let stop!:(reason:Reason)=>void;
  const interrupted=new Promise<never>((_,reject)=>{stop=reason=>reject(new RVIError(reason));});void interrupted.catch(()=>{});
  this.stopPending=stop;const cancel=()=>stop("cancelled");
  this.signal?.addEventListener("abort",cancel,{once:true});const deadline=performance.now()+this.timeoutMs;const timer=setTimeout(()=>stop("timeout"),this.timeoutMs);
  const check=()=>{this.check();if(performance.now()>=deadline)throw new RVIError("timeout");};
  const wait=<V>(p:Promise<V>)=>Promise.race([p,interrupted]);
  try{check();return await work(wait,check);}catch(e){this.stopPending=undefined;this.close();throw e instanceof RVIError?e:new RVIError("compute_failed");}
  finally{this.stopPending=undefined;clearTimeout(timer);this.signal?.removeEventListener("abort",cancel);this.busy=false;}
 }
 async init(){
  this.check();requireThat(!this.initialized);
  await this.bounded(async(wait,check)=>{
   const shader:Record<string,string>=prepareActorRShaders(this.audit);
   const specs:[string,string[],string[]][]=[
    ["actor_forward_vjp",["teacher","permutation","network","rowGradient","rowStats","progress",...(this.audit?["audit"]:[])],["r","r","r","w","w","w",...(this.audit?["w"]:[])]],
    ["actor_reduce",["rowGradient","reduced","progress"],["r","w","w"]],
    ["actor_decide",["reduced","rowStats","progress"],["r","r","w"]],
    ["actor_adam",["network","reduced","corrections","progress"],["w","r","r","w"]],
    ["actor_advance",["progress"],["w"]],
    ["actor_pack",["network","reduced","progress","pack"],["r","r","w","w"]],
   ];
   if(this.audit)specs.push(["actor_audit_pre",["network","progress","audit"],["r","w","w"]],["actor_audit_post",["network","reduced","progress","audit"],["r","r","w","w"]]);
   if(this.fused){
    shader.actor_fused_step=prepareActorRFusedShader(shader,this.audit);
    const remove=new Set(["actor_reduce","actor_decide","actor_adam","actor_advance","actor_audit_post"]);
    for(let i=specs.length-1;i>=0;i--)if(remove.has(specs[i][0]))specs.splice(i,1);
    specs.push(["actor_fused_step",["rowGradient","reduced","rowStats","network","corrections","progress",...(this.audit?["audit"]:[])],["r","w","r","w","r","w",...(this.audit?["w"]:[])]]);
   }
   for(const [entry,names,access] of specs){
    check();const module=this.device.createShaderModule({code:(shader as Record<string,string>)[entry]});
    const info=await wait(module.getCompilationInfo());check();if(info.messages.some(m=>m.type==="error"))throw new RVIError("compute_failed");
    const layout=this.device.createBindGroupLayout({entries:access.map((a,binding)=>({binding,visibility:4,buffer:{type:a==="r"?"read-only-storage":"storage"}}))});
    const pipelineLayout=this.device.createPipelineLayout({bindGroupLayouts:[layout]});
    const bind=this.device.createBindGroup({layout,entries:names.map((name,binding)=>({binding,resource:{buffer:this.buffer(name)}}))});
    const pipeline=await wait(this.device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}}));check();this.ops.set(entry,{pipeline,bind});this.counters.pipelineCreates++;
   }
   this.initialized=true;
  });
 }
 private async map(wait:<T>(p:Promise<T>)=>Promise<T>,check:()=>void,name:string,n:number):Promise<ArrayBuffer>{
  const b=this.buffer(name);let mapped=false;
  try{
   const pending=b.mapAsync(1,0,n);
   try{await wait(pending);}catch(e){
    if(e instanceof RVIError)throw e;
    // Observe actual device.lost, not a guessed error string, within original deadline.
    try{await wait(this.device.lost);}catch(error){if(error instanceof RVIError&&error.reason!=="timeout")throw error;throw new RVIError("compute_failed");}
    throw new RVIError("device_lost");
   }
   mapped=true;check();const range=b.getMappedRange(0,n);requireThat(range.byteLength===n,"invalid_readback");
   const out=range.slice(0);b.unmap();mapped=false;check();this.counters.maps++;return out;
  }finally{if(mapped)try{b.unmap();}catch{/* destroyed or lost */}}
 }
 private validateAudit(a:Uint32Array,u:Uint32Array,order:Uint32Array,batches:number){
  const f=new Float32Array(a.buffer,a.byteOffset,a.length);
  const reject=(ok:unknown)=>requireThat(ok,"invalid_readback");
  reject(a.length===this.reservation.auditWords);
  const rowCount=this.rows;let globalMargin=Infinity,near=0;
  for(let i=0;i<rowCount;i++){
   const base=ROW_AUDIT*i;let hm=0,zm=0,margin=Infinity;
   reject(a[base]===order[i]&&f[base+7]===this.frozenScores[order[i]]&&f[base+1]>=-1&&f[base+1]<=1&&f[base+2]>=-1&&f[base+2]<=1&&Number.isFinite(f[base+6])&&f[base+6]>=0);
   for(let k=0;k<14;k++){const h=f[base+8+k],z=f[base+22+k];reject(Number.isFinite(h)&&Number.isFinite(z));if(h>0)hm|=1<<k;if(z>0)zm|=1<<k;margin=Math.min(margin,Math.abs(h),Math.abs(z));near+=Number(Math.abs(h)<=Math.fround(1e-4))+Number(Math.abs(z)<=Math.fround(1e-4));}
   reject(a[base+3]===hm&&a[base+4]===zm&&f[base+5]===margin);globalMargin=Math.min(globalMargin,margin);
  }
  reject(u[4*P+10]===new Uint32Array(Float32Array.of(globalMargin).buffer)[0]&&u[4*P+11]===near);
  let previous=this.lastState,clock=this.clock;
  for(let b=0;b<batches;b++){
   const pos=rowCount*ROW_AUDIT+b*BATCH_AUDIT,off=8+pos;
   const pre=a.subarray(off,off+3*P),post=a.subarray(off+3*P,off+6*P),g=f.subarray(off+6*P,off+7*P);
   const nonzero=Number(g.some(x=>x!==0));
   reject(a[pos]===clock&&a[pos+1]===clock+nonzero&&a[pos+2]===Math.min(B,rowCount-b*B)&&a[pos+3]===b*B&&a[pos+4]===nonzero&&a[pos+7]===0
     &&Number.isFinite(f[pos+5])&&f[pos+5]>=0&&Number.isFinite(f[pos+6])&&f[pos+6]>=0&&g.every(Number.isFinite)&&pre.every((x,i)=>x===previous[i]));
   reject(f.subarray(off+3*P,off+6*P).every(Number.isFinite)&&f.subarray(off+5*P,off+6*P).every(v=>v>=0));
   if(nonzero===0)reject(post.every((x,i)=>x===pre[i]));
   clock+=nonzero;previous=post;
  }
  reject(clock===u[4*P+2]&&previous.every((x,i)=>x===u[i])&&a.subarray(a.length-P).every((x,i)=>x===u[3*P+i]));
 }
 async trainEpoch(order:Uint32Array):Promise<ActorRCheckpoint>{
  this.check();requireThat(this.initialized&&!this.busy);
  requireThat(order instanceof Uint32Array&&order.length===this.rows&&order.every(v=>v<this.rows)&&new Set(order).size===this.rows);
  const permutation=order.slice(),batches=Math.ceil(this.rows/B);
  requireThat(this.clock+batches<=this.maxClock&&this.epoch<this.maxEpochs);
  return this.bounded(async(wait,check)=>{
   const p=new Uint32Array(W),f=new Float32Array(p.buffer);
   p[0]=this.rows;p[2]=p[3]=this.clock;f[10]=1e30;
   // Supply stock host-double bias factors once per epoch, indexed by actual
   // device clock, not by attempted batches (skipped Adam must not advance).
   const corrections=new Float32Array(2*batches);
   for(let i=0;i<batches;i++){const t=this.clock+i+1;corrections[2*i]=1-.9**t;corrections[2*i+1]=1-.999**t;}
   check();this.write("permutation",permutation);this.write("progress",p);this.write("corrections",corrections);
   // Separate dispatches are global synchronization boundaries. The queue
   // executes a whole epoch without host copies or callbacks within batches.
   const e=this.device.createCommandEncoder();
   for(let b=0;b<batches;b++){
    check();if(this.audit)this.pass(e,"actor_audit_pre",Math.ceil(3*P/64));
    this.pass(e,"actor_forward_vjp",1);
    if(this.fused)this.pass(e,"actor_fused_step",1);
    else{
     this.pass(e,"actor_reduce",Math.ceil(P/64));
     this.pass(e,"actor_decide",1);this.pass(e,"actor_adam",Math.ceil(P/64));
     if(this.audit)this.pass(e,"actor_audit_post",Math.ceil(3*P/64));
     this.pass(e,"actor_advance",1);
    }
   }
   this.pass(e,"actor_pack",Math.ceil(PACK/64));this.copy(e,"pack","packMap",4*PACK);this.submit(e);
   const bytes=await this.map(wait,check,"packMap",4*PACK);
   const u=new Uint32Array(bytes),v=new Float32Array(bytes),off=4*P;
   requireThat(u[off]===this.rows&&u[off+1]===this.rows&&u[off+3]===this.clock&&u[off+4]===0&&u[off+5]===batches
    &&u[off+6]+u[off+7]===batches&&u[off+2]===this.clock+u[off+6]&&u[off+11]<=28*this.rows&&u[off+12]===0&&u[off+15]===0
    &&v.subarray(0,4*P).every(Number.isFinite)&&v.subarray(2*P,3*P).every(x=>x>=0)
    &&[8,9,10,13,14].every(i=>Number.isFinite(v[off+i])&&v[off+i]>=0),"invalid_readback");
   if(u[off+6]===0)requireThat(u.subarray(0,3*P).every((x,i)=>x===this.lastState[i])&&v.subarray(3*P,4*P).every(x=>x===0),"invalid_readback");
   let audit:Uint32Array|undefined;
   if(this.audit){
    check();const n=4*this.reservation.auditWords,enc=this.device.createCommandEncoder();this.copy(enc,"audit","auditMap",n);this.submit(enc);
    audit=new Uint32Array(await this.map(wait,check,"auditMap",n));this.validateAudit(audit,u,permutation,batches);
    this.counters.auditReads++;this.counters.auditBytes+=n;
   }
   check();
   // Commit only after every map and validation succeeded. Any failure destroys
   // this candidate's buffers; the caller can retain its last verified checkpoint.
   this.clock=u[off+2];this.epoch++;this.lastState=u.slice(0,3*P);
   this.counters.checkpointReads++;this.counters.checkpointBytes+=bytes.byteLength;
   this.counters.batches+=batches;this.counters.updates+=u[off+6];this.counters.skipped+=u[off+7];this.counters.epochs++;
   return {epoch:this.epoch,clock:this.clock,batches,updates:u[off+6],skipped:u[off+7],value:v[off+8],weighted:v[off+8],gradientNorm:v[off+9],minMargin:v[off+10],nearKinks:u[off+11],
    params:v.slice(0,P),moments:v.slice(P,2*P),variances:v.slice(2*P,3*P),lastGradient:v.slice(3*P,4*P),criticHash:this.criticHash,teacherHash:this.teacherHash,bytes:new Uint8Array(bytes),...(audit?{audit}:{})};
  });
 }
 close(){if(this.closed)return;this.closed=true;this.stopPending?.(this.lost?"device_lost":this.signal?.aborted?"cancelled":"closed");this.signal?.removeEventListener("abort",this.abort);for(const b of this.buffers.values()){try{b.destroy();this.counters.buffersDestroyed++;}catch{/* device loss */}}this.buffers.clear();this.ops.clear();}
}
