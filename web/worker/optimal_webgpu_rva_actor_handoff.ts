/** RVA05 private GPU→GPU handoff of the actual final RVT Q01 teacher.
 * No teacher/critic upload or numerical recomputation: only native compaction,
 * validation and a bounded passive seal. A source lease and its device must live
 * through both actor epochs and the post-seal.
 */
import {RVIError,type Buffer,type Device,type Encoder,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {r80Roster,type FinalTeacherLease} from "./optimal_webgpu_rvi_selective_train.ts";
const N=1536,A=1534,P=323,K=90;
const STORAGE=128,COPY_SRC=4,COPY_DST=8,MAP_READ=1;
const layoutFor=(A:number)=>Object.freeze({
 rows:N,active:A,teacherBytes:9*A*4,activeBytes:A*4,networkBytes:3*P*4,modelBytes:P*4,statusBytes:32,
 activeOffset:9*A*4,networkOffset:10*A*4,modelOffset:(10*A+3*P)*4,statusOffset:(10*A+4*P)*4,witnessBytes:(10*A+4*P)*4+32,
});
export const COMPOSE_LAYOUT=layoutFor(A);
export const COMPOSE_STATUS=Object.freeze([N,A,A,P,3*P,0,N-A,0]);
export const COMPOSE_RESERVATION=Object.freeze({criticBytes:71437752,actorLeanBytes:3088736,actorAuditBytes:8474336,
 explicitBytes:67884,extraBytes:2504456,leanBytes:77030944,auditBytes:82416544,maximumBytes:96*1024**2});
export function r80HandoffProfile(seed:number){
 const [rows]=r80Roster(seed),L=layoutFor(rows),delta=rows-1534;
 return Object.freeze({layout:L,status:Object.freeze([N,rows,rows,P,3*P,0,N-rows,0]),reservation:Object.freeze({...COMPOSE_RESERVATION,actorLeanBytes:3088736+240*delta,actorAuditBytes:8474336+1968*delta,explicitBytes:67884+40*delta,extraBytes:2504456+240*delta,leanBytes:79128096+480*delta,auditBytes:84513696+2208*delta})});
}
function ensure(ok:unknown,reason:Reason="unsupported_profile"):asserts ok{if(!ok)throw new RVIError(reason);}
const digest=(s:unknown)=>typeof s==="string"&&/^[0-9a-f]{64}$/.test(s);
const finiteWGSL="fn finite(v:f32)->bool{return (bitcast<u32>(v)&0x7f800000u)!=0x7f800000u;}";
const compactShader=(A:number)=>`
@group(0) @binding(0) var<storage,read> split:array<u32>;
@group(0) @binding(1) var<storage,read> current:array<u32>;
@group(0) @binding(2) var<storage,read> active_ids:array<u32>;
@group(0) @binding(3) var<storage,read_write> compact_rows:array<u32>;
@compute @workgroup_size(64) fn rva_compact(@builtin(global_invocation_id) id:vec3u){
 let j=id.x;if(j>=${A}u){return;}let row=active_ids[j];if(row>=${N}u||current[24u*row+1u]!=0x3f800000u){return;}
 let dst=9u*j;let src=24u*row;
 // Frozen Q01 state/action normalizations are exactly identity. Copy bits;
 // no rounding, clipping or second teacher evaluation.
 for(var i=0u;i<6u;i++){compact_rows[dst+i]=split[6u*row+i];}
 compact_rows[dst+6u]=current[src+21u];compact_rows[dst+7u]=current[src+22u];compact_rows[dst+8u]=current[src];
}
`;
const validatorShader=(A:number)=>`
@group(0) @binding(0) var<storage,read> split:array<u32>;
@group(0) @binding(1) var<storage,read> current:array<u32>;
@group(0) @binding(2) var<storage,read> active_ids:array<u32>;
@group(0) @binding(3) var<storage,read> model:array<u32>;
@group(0) @binding(4) var<storage,read> network:array<u32>;
@group(0) @binding(5) var<storage,read> compact_rows:array<u32>;
@group(0) @binding(6) var<storage,read_write> status_buf:array<u32>;
@group(0) @binding(7) var<storage,read_write> model_witness:array<u32>;
${finiteWGSL}
fn bounded(v:u32)->bool{let f=bitcast<f32>(v);return finite(f)&&f>=-1.&&f<=1.;}
@compute @workgroup_size(1) fn rva_validate_source(){
 var errors=0u;var seen=0u;var active_count=0u;var compact_count=0u;var invalid_count=0u;var model_count=0u;var network_count=0u;
 for(var i=0u;i<6u;i++){
  if(bitcast<f32>(model[${K}u+i])!=-1.||bitcast<f32>(model[${K+6}u+i])!=1.
  ||bitcast<f32>(model[${K+24}u+i])!=0.||bitcast<f32>(model[${K+30}u+i])!=1.){errors|=1u;}
 }
 for(var i=0u;i<2u;i++){if(bitcast<f32>(model[${K+36}u+i])!=-1.||bitcast<f32>(model[${K+38}u+i])!=1.){errors|=1u;}}
 for(var row=0u;row<${N}u;row++){
  seen++;let o=24u*row;let mask=current[o+1u];let one=0x3f800000u;
  let score=bitcast<f32>(current[o]);if(!finite(score)||score<0.||score>1.||current[o+23u]!=0u){errors|=2u;}
  if(mask==one){
   let j=active_count;active_count++;var ok=j<${A}u&&current[o+3u]==one;
   if(j<${A}u){
    let d=9u*j;ok=ok&&active_ids[j]==row;
    if(j>0u){ok=ok&&active_ids[j]>active_ids[j-1u];}
    for(var i=0u;i<6u;i++){let b=split[6u*row+i];ok=ok&&bounded(b)&&compact_rows[d+i]==b;}
    let u0=current[o+21u];let u1=current[o+22u];
    ok=ok&&bounded(u0)&&bounded(u1)&&compact_rows[d+6u]==u0&&compact_rows[d+7u]==u1&&compact_rows[d+8u]==current[o];
   }
   if(ok){compact_count++;}else{errors|=4u;}
  }else if(mask==0u){invalid_count++;if(score!=1.||current[o+2u]!=0u){errors|=2u;}}
  else{errors|=2u;}
 }
 if(active_count!=${A}u||compact_count!=${A}u||invalid_count!=${N-A}u){errors|=4u;}
 for(var i=0u;i<${P}u;i++){
  let raw=model[${K+43}u+i];model_witness[i]=raw;
  if(finite(bitcast<f32>(raw))&&raw==network[i]){model_count++;}else{errors|=8u;}
 }
 for(var i=0u;i<${3*P}u;i++){
  let val=bitcast<f32>(network[i]);if(finite(val)&&(i<${2*P}u||val>=0.)){network_count++;}else{errors|=16u;}
 }
 status_buf[0]=seen;status_buf[1]=active_count;status_buf[2]=compact_count;status_buf[3]=model_count;
 status_buf[4]=network_count;status_buf[5]=errors;status_buf[6]=invalid_count;status_buf[7]=0u;
}
`;
export function prepareRVAHandoffShaders(){return {rva_compact:compactShader(A),rva_validate_source:validatorShader(A)};}
export function prepareR80HandoffShaders(seed:number){const [a]=r80Roster(seed);return {rva_compact:compactShader(a),rva_validate_source:validatorShader(a)};}
type Work={pipeline:unknown;bind:unknown};
declare const transferBrand:unique symbol;
export type NativeTeacherTransfer=Readonly<{[transferBrand]:true}>;
type Claim={device:Device;buffer:Buffer;scores:Float32Array;criticHash:string;teacherHash:string;lease:FinalTeacherLease;r80Seed?:number;take:()=>void};
const claims=new WeakMap<object,Claim>();
/** Trusted module-level capability consumption; validates exact device and source lease.
 * The actor receives only native buffer and validation-only score mirror, never X/U. */
export function claimNativeTeacher(ticket:NativeTeacherTransfer,device:Device,criticHash:string,teacherHash:string,r80Seed?:number){
 ensure(ticket!==null&&typeof ticket==="object");const c=claims.get(ticket);ensure(c!==undefined&&c.device===device&&c.criticHash===criticHash&&c.teacherHash===teacherHash&&c.r80Seed===r80Seed);
 c.lease.check();const scores=c.scores.slice();claims.delete(ticket);c.take();return {buffer:c.buffer,scores};
}
export class ResidentTeacherHandoff {
 readonly counters={buffersCreated:0,buffersDestroyed:0,allocatedBytes:0,pipelineCreates:0,dispatches:0,submits:0,copies:0,copyBytes:0,maps:0,downloadBytes:0,writes:0,uploadBytes:0,teacherTransfers:0,seals:0};
 private readonly layout:ReturnType<typeof layoutFor>;private readonly seed?:number;private readonly statusExpected:readonly number[];private readonly lease:FinalTeacherLease;private readonly device:Device;private readonly allocations:Buffer[]=[];
 private readonly teacher:Buffer;private readonly status:Buffer;private readonly modelWitness:Buffer;private readonly sealMap:Buffer;
 private compact?:Work;private validator?:Work;private closed=false;private initialized=false;private moved=false;private busy=false;private before?:Uint8Array;private ticket?:NativeTeacherTransfer;private sealedTeacherHash?:string;private sealedCriticHash?:string;
 constructor(lease:FinalTeacherLease,maxBytes:number,audit:boolean,r80Seed?:number){
  this.lease=lease;this.device=lease.device;lease.check();ensure(lease.r80Seed===r80Seed);
  this.seed=r80Seed;const profile=r80Seed===undefined?{layout:COMPOSE_LAYOUT,status:COMPOSE_STATUS,reservation:COMPOSE_RESERVATION}:r80HandoffProfile(r80Seed);
  this.layout=profile.layout;this.statusExpected=profile.status;const L=this.layout,A=L.active,R=profile.reservation;
  ensure(typeof audit==="boolean"&&Number.isSafeInteger(maxBytes)&&maxBytes<=R.maximumBytes&&maxBytes>=(audit?R.auditBytes:R.leanBytes),"resource_limit");
  const l=this.device.limits;ensure([l.maxBufferSize,l.maxStorageBufferBindingSize,l.maxStorageBuffersPerShaderStage,l.maxComputeInvocationsPerWorkgroup,l.maxComputeWorkgroupSizeX,l.maxComputeWorkgroupsPerDimension].every(Number.isSafeInteger)&&Math.min(l.maxBufferSize,l.maxStorageBufferBindingSize)>=L.witnessBytes&&l.maxStorageBuffersPerShaderStage>=8&&l.maxComputeInvocationsPerWorkgroup>=64&&l.maxComputeWorkgroupSizeX>=64&&l.maxComputeWorkgroupsPerDimension>=24,"resource_limit");
  ensure(lease.progress.processed===N&&lease.progress.active===A&&lease.progress.validation===0&&lease.progress.clock===960&&lease.progress.updates===40&&lease.progress.batches===0&&lease.progress.error===0);
  const alloc=(size:number,usage:number)=>{const b=this.device.createBuffer({size,usage});this.allocations.push(b);this.counters.buffersCreated++;this.counters.allocatedBytes+=size;return b;};
  try{
   // The compact buffer is counted once in the actor reservation. It lacks
   // COPY_DST intentionally; no host or D2D upload can replace its data.
   this.teacher=alloc(L.teacherBytes,STORAGE|COPY_SRC);
   this.status=alloc(L.statusBytes,STORAGE|COPY_SRC);
   this.modelWitness=alloc(L.modelBytes,STORAGE|COPY_SRC);
   this.sealMap=alloc(L.witnessBytes,MAP_READ|COPY_DST);
  }catch(e){this.close();throw e instanceof RVIError?e:new RVIError("compute_failed");}
 }
 private check(){this.lease.check();ensure(!this.closed,"closed");}
 private async operation<T>(work:()=>Promise<T>):Promise<T>{
  this.check();ensure(!this.busy);this.busy=true;try{const out=await work();this.check();return out;}
  catch(e){this.close();throw e instanceof RVIError?e:new RVIError("compute_failed");}finally{this.busy=false;}
 }
 private async pipeline(entry:string,code:string,resources:Buffer[],access:("r"|"w")[]):Promise<Work>{
  this.check();const d=this.device,m=d.createShaderModule({code}),info=await this.lease.wait(m.getCompilationInfo());this.check();
  ensure(!info.messages.some(x=>x.type==="error"),"compute_failed");
  const layout=d.createBindGroupLayout({entries:access.map((a,binding)=>({binding,visibility:4,buffer:{type:a==="r"?"read-only-storage":"storage"}}))});
  const pipelineLayout=d.createPipelineLayout({bindGroupLayouts:[layout]});
  const bind=d.createBindGroup({layout,entries:resources.map((buffer,binding)=>({binding,resource:{buffer}}))});
  const pipeline=await this.lease.wait(d.createComputePipelineAsync({layout:pipelineLayout,compute:{module:m,entryPoint:entry}}));this.check();this.counters.pipelineCreates++;return {pipeline,bind};
 }
 async init(){
  this.check();ensure(!this.initialized);
  await this.operation(async()=>{const l=this.lease,sh=this.seed===undefined?prepareRVAHandoffShaders():prepareR80HandoffShaders(this.seed);
   this.compact=await this.pipeline("rva_compact",sh.rva_compact,[l.split,l.current,l.active,this.teacher],["r","r","r","w"]);
   this.validator=await this.pipeline("rva_validate_source",sh.rva_validate_source,[l.split,l.current,l.active,l.model,l.network,this.teacher,this.status,this.modelWitness],["r","r","r","r","r","r","w","w"]);this.initialized=true;
  });
 }
 private pass(e:Encoder,op:Work,x:number){const p=e.beginComputePass();p.setPipeline(op.pipeline);p.setBindGroup(0,op.bind);p.dispatchWorkgroups(x,1);p.end();this.counters.dispatches++;}
 private copy(e:Encoder,b:Buffer,offset:number,n:number){e.copyBufferToBuffer(b,0,this.sealMap,offset,n);this.counters.copies++;this.counters.copyBytes+=n;}
 private async seal(first:boolean){
  this.check();ensure(this.initialized&&this.compact&&this.validator);const l=this.lease,e=this.device.createCommandEncoder(),L=this.layout,A=L.active;
  if(first)this.pass(e,this.compact,Math.ceil(A/64));this.pass(e,this.validator,1);
  this.copy(e,this.teacher,0,L.teacherBytes);this.copy(e,l.active,L.activeOffset,L.activeBytes);this.copy(e,l.network,L.networkOffset,L.networkBytes);this.copy(e,this.modelWitness,L.modelOffset,L.modelBytes);this.copy(e,this.status,L.statusOffset,L.statusBytes);
  this.device.queue.submit([e.finish()]);this.counters.submits++;
  let mapped=false;
  try{
   const pending=this.sealMap.mapAsync(1,0,L.witnessBytes);
   try{await l.wait(pending);}catch(error){if(error instanceof RVIError)throw error;
    try{await l.wait(this.device.lost);}catch(e){if(e instanceof RVIError&&e.reason!=="timeout")throw e;throw new RVIError("compute_failed");}
    throw new RVIError("device_lost");
   }
   mapped=true;this.check();const bytes=this.sealMap.getMappedRange(0,L.witnessBytes);ensure(bytes.byteLength===L.witnessBytes,"invalid_readback");
   const result=new Uint8Array(bytes.slice(0));this.sealMap.unmap();mapped=false;this.check();this.counters.maps++;this.counters.downloadBytes+=L.witnessBytes;
   const status=new Uint32Array(result.buffer,L.statusOffset,8);ensure(status.every((v,i)=>v===this.statusExpected[i]),"invalid_readback");
   const data=new Float32Array(result.buffer,0,9*A),ids=new Uint32Array(result.buffer,L.activeOffset,A),network=new Float32Array(result.buffer,L.networkOffset,3*P),model=new Uint32Array(result.buffer,L.modelOffset,P),networkBits=new Uint32Array(result.buffer,L.networkOffset,P);
   ensure(data.every((v,i)=>Number.isFinite(v)&&v>=(i%9===8?0:-1)&&v<=1)&&ids.every((v,i)=>v<N&&(i===0||v>ids[i-1]))
     &&network.every((v,i)=>Number.isFinite(v)&&(i<2*P||v>=0))&&model.every((u,i)=>u===networkBits[i]),"invalid_readback");
   this.counters.seals++;return result;
  }finally{if(mapped)try{this.sealMap.unmap();}catch{/* destroyed/lost */}}
 }
 async preseal():Promise<Uint8Array>{
  this.check();ensure(!this.before&&!this.moved);return this.operation(async()=>{const bytes=await this.seal(true),L=this.layout;
   const sha=async(data:Uint8Array)=>Array.from(new Uint8Array(await this.lease.wait(crypto.subtle.digest("SHA-256",data.slice().buffer))),v=>v.toString(16).padStart(2,"0")).join("");
   this.sealedTeacherHash=await sha(bytes.subarray(0,L.teacherBytes));this.sealedCriticHash=await sha(bytes.subarray(L.modelOffset,L.statusOffset));
   this.before=bytes;return bytes.slice();});
 }
 /** After F1 seals the actual witness, issue one same-device capability. */
 transfer(criticHash:string,teacherHash:string):NativeTeacherTransfer{
  this.check();ensure(this.before&&!this.moved&&!this.ticket&&!this.busy&&digest(criticHash)&&digest(teacherHash)&&criticHash===this.sealedCriticHash&&teacherHash===this.sealedTeacherHash);
  const A=this.layout.active,ticket=Object.freeze({}) as NativeTeacherTransfer,data=new Float32Array(this.before.buffer,0,9*A),scores=Float32Array.from({length:A},(_,j)=>data[9*j+8]);
  this.ticket=ticket;claims.set(ticket,{device:this.device,buffer:this.teacher,scores,criticHash,teacherHash,lease:this.lease,r80Seed:this.seed,take:()=>{this.check();ensure(!this.moved&&this.ticket===ticket);this.moved=true;this.counters.teacherTransfers++;}});return ticket;
 }
 async postseal():Promise<Uint8Array>{
  this.check();ensure(this.before&&this.moved&&this.counters.seals===1);
  return this.operation(async()=>{const bytes=await this.seal(false);ensure(bytes.every((v,i)=>v===this.before![i]),"invalid_readback");return bytes;});
 }
 close(){
  if(this.closed)return;this.closed=true;if(this.ticket)claims.delete(this.ticket);
  for(const b of this.allocations){if(this.moved&&b===this.teacher)continue;try{b.destroy();this.counters.buffersDestroyed++;}catch{/* lost */}}
  this.allocations.length=0;this.compact=undefined;this.validator=undefined;this.before=undefined;this.ticket=undefined;this.sealedTeacherHash=undefined;this.sealedCriticHash=undefined;
 }
}
