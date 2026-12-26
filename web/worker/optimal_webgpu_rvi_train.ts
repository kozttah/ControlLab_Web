/** RVI04 private GPU-only critic training. RVS00 passes preserved; no public route. */
import {Resident,RVIError,type Device,type Buffer,type Encoder} from "./optimal_webgpu_rvi_kernel.ts";

export const RVI_N=1536,RVI_V=96,RVI_S=RVI_N+RVI_V,RVI_P=323,RVI_B=64,RVI_C=256,RVI_BLOCK=5;
const P=RVI_P,N=RVI_N,V=RVI_V,S=RVI_S,B=RVI_B;
const PACK_WORDS=3*P+2*S+1,PROGRESS_WORDS=32;
const STORAGE=128,COPY_SRC=4,COPY_DST=8,MAP_READ=1;
const F=Math.fround;
type LimitsPlan={capacity:number;graph_nodes:number;total_bytes:number;requested_cap:number;profile_cap:number;gpu_buffers:[string,number][]};
type Work={entry:string;pipeline:unknown;bind:unknown};
export type Progress={processed:number;active:number;validation:number;unchanged:boolean;error:number;initial:number;descent:number;initialVjp:number;finalVjp:number;batches:number;updates:number;clock:number;loss:number};
export type PackedCheckpoint={parameters:Float32Array;moments:Float32Array;variances:Float32Array;scores:Float32Array;mask:Uint32Array;clock:number};

function requireThat(ok:unknown,reason:"resource_limit"|"unsupported_profile"|"invalid_readback"="unsupported_profile"):asserts ok{
 if(!ok)throw new RVIError(reason);
}
const finiteWGSL="fn finite(v:f32)->bool{return (bitcast<u32>(v)&0x7f800000u)!=0x7f800000u;}";
function scanShader(k:number){return `
@group(0) @binding(0) var<storage,read> cur:array<f32>;
@group(0) @binding(1) var<storage,read> prev:array<f32>;
@group(0) @binding(2) var<storage,read_write> indices:array<u32>;
@group(0) @binding(3) var<storage,read_write> pr:array<atomic<u32>>;
@group(0) @binding(4) var<storage,read> states:array<f32>;
@group(0) @binding(5) var<storage,read> model:array<f32>;
${finiteWGSL}
fn bit(v:f32)->bool{return v==0.||v==1.;}
@compute @workgroup_size(1) fn scan(){
 let total=atomicLoad(&pr[0]);let hasPrev=atomicLoad(&pr[1])==1u;var nt=0u;var nv=0u;var same=hasPrev&&total==${S}u;
 var ni=0u;var nd=0u;var nvi=0u;var nvf=0u;
 if(total>${S}u){atomicOr(&pr[11],1u);return;}
 for(var i=0u;i<total;i++){
  let o=24u*i;let q=24u*${S}u+4u*i;let good=cur[o+1u]==1.;let term=cur[o+2u]==1.;let fin=cur[o+3u]==1.;
  var ok=true;
  for(var j=0u;j<24u;j++){ok=ok&&finite(cur[o+j]);}
  ok=ok&&bit(cur[o+1u])&&bit(cur[o+2u])&&bit(cur[o+3u])&&cur[o+23u]==0.&&cur[o]>=0.&&cur[o]<=1.;
  if(good){ok=ok&&fin;for(var j=0u;j<2u;j++){let u=cur[o+21u+j];ok=ok&&u>=model[${k+36}u+j]&&u<=model[${k+38}u+j];}}
  else{ok=ok&&!term&&cur[o]==1.;for(var j=0u;j<6u;j++){ok=ok&&cur[o+4u+j]==states[6u*i+j];}for(var j=0u;j<2u;j++){ok=ok&&cur[o+21u+j]==model[${k+40}u+j];}}
  if(!good||term){for(var j=10u;j<18u;j++){ok=ok&&cur[o+j]==0.;}}
  let a=cur[q];let b=cur[q+1u];let c=cur[q+2u];let d=cur[q+3u];
  ok=ok&&finite(a)&&finite(b)&&finite(c)&&finite(d)&&a>=1.&&a<=5.&&a==floor(a)&&b>=0.&&b<=3.&&b==floor(b)&&bit(c)&&bit(d)&&c==select(0.,1.,good)&&d==c;
  if(!ok){atomicOr(&pr[11],1u);return;}
  ni+=u32(a);nd+=u32(b);nvi+=u32(c);nvf+=u32(d);
  if(i<${N}u){if(good){indices[nt]=i;nt++;}}
  else{if(good){nv++;}if(hasPrev){same=same&&cur[o+1u]==prev[o+1u]&&(!good||cur[o]==prev[o]);}}
 }
 atomicStore(&pr[8],nt);atomicStore(&pr[9],nv);atomicStore(&pr[10],select(0u,1u,same));
 atomicStore(&pr[12],ni);atomicStore(&pr[13],nd);atomicStore(&pr[14],nvi);atomicStore(&pr[15],nvf);
}
`;}
function regressionShader(k:number){return `
@group(0) @binding(0) var<storage,read> states:array<f32>;
@group(0) @binding(1) var<storage,read> teach:array<f32>;
@group(0) @binding(2) var<storage,read> indices:array<u32>;
@group(0) @binding(3) var<storage,read> perm:array<u32>;
@group(0) @binding(4) var<storage,read_write> net:array<f32>;
@group(0) @binding(5) var<storage,read> model:array<f32>;
@group(0) @binding(6) var<storage,read_write> grad:array<f32>;
@group(0) @binding(7) var<storage,read_write> pr:array<atomic<u32>>;
${finiteWGSL}
@compute @workgroup_size(64) fn regression(@builtin(global_invocation_id) id:vec3u){
 let j=id.x;let count=atomicLoad(&pr[3]);if(j>=count||atomicLoad(&pr[11])!=0u){return;}
 let position=atomicLoad(&pr[2])+j;let activeCount=atomicLoad(&pr[8]);
 if(count==0u||count>64u||position>=activeCount){atomicOr(&pr[11],2u);return;}
 let pi=perm[position];if(pi>=activeCount){atomicOr(&pr[11],2u);return;}let row=indices[pi];if(row>=${N}u||teach[24u*row+1u]!=1.){atomicOr(&pr[11],2u);return;}
 var x:array<f32,6>;var h:array<f32,14>;var z:array<f32,14>;var dh:array<f32,14>;var dz:array<f32,14>;
 for(var i=0u;i<6u;i++){x[i]=(states[row*6u+i]-model[${k+24}u+i])/model[${k+30}u+i];}
 for(var a=0u;a<14u;a++){var s=net[84u+a];for(var i=0u;i<6u;i++){s+=x[i]*net[14u*i+a];}h[a]=max(0.,s);}
 for(var a=0u;a<14u;a++){var s=net[294u+a];for(var i=0u;i<14u;i++){s+=h[i]*net[98u+14u*i+a];}z[a]=max(0.,s);}
 var raw=net[322u];for(var a=0u;a<14u;a++){raw+=z[a]*net[308u+a];}
 let e=exp(-abs(raw));let y=select(e/(1.+e),1./(1.+e),raw>=0.);let error=y-teach[24u*row];let delta=2.*error/f32(count)*(y*(1.-y));
 for(var a=0u;a<14u;a++){dz[a]=select(0.,delta*net[308u+a],z[a]>0.);}
 for(var a=0u;a<14u;a++){var sum=0.;for(var i=0u;i<14u;i++){sum+=dz[i]*net[98u+14u*a+i];}dh[a]=select(0.,sum,h[a]>0.);}
 let off=j*${P}u;
 for(var a=0u;a<14u;a++){for(var i=0u;i<6u;i++){grad[off+14u*i+a]=x[i]*dh[a];}grad[off+84u+a]=dh[a];for(var i=0u;i<14u;i++){grad[off+98u+14u*i+a]=h[i]*dz[a];}grad[off+294u+a]=dz[a];grad[off+308u+a]=z[a]*delta;}
 grad[off+322u]=delta;net[3u*${P}u+j]=error*error;
 var ok=finite(raw)&&finite(delta)&&finite(net[3u*${P}u+j]);for(var a=0u;a<${P}u;a++){ok=ok&&finite(grad[off+a]);}
 if(!ok){atomicOr(&pr[11],2u);}
}
`;}
const adamShader=`
@group(0) @binding(0) var<storage,read_write> net:array<f32>;
@group(0) @binding(1) var<storage,read> grad:array<f32>;
@group(0) @binding(2) var<storage,read_write> summed:array<f32>;
@group(0) @binding(3) var<storage,read_write> pr:array<atomic<u32>>;
${finiteWGSL}
@compute @workgroup_size(64) fn adam(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;let count=atomicLoad(&pr[3]);if(i>=${P}u||atomicLoad(&pr[11])!=0u){return;}
 if(count==0u||count>64u){atomicOr(&pr[11],4u);return;}
 let c1=bitcast<f32>(atomicLoad(&pr[4]));let c2=bitcast<f32>(atomicLoad(&pr[5]));if(!finite(c1)||!finite(c2)||c1<=0.||c2<=0.){atomicOr(&pr[11],4u);return;}
 var g=0.;for(var j=0u;j<count;j++){g+=grad[j*${P}u+i];}
 let m=.9*net[${P}u+i]+.1*g;let v=.999*net[2u*${P}u+i]+.001*g*g;
 let p=net[i]-.001*(m/c1)/(sqrt(v/c2)+1e-8);
 if(!finite(g)||!finite(m)||!finite(v)||v<0.||!finite(p)){atomicOr(&pr[11],4u);return;}
 summed[i]=g;net[i]=p;net[${P}u+i]=m;net[2u*${P}u+i]=v;
 if(i==0u){var loss=0.;for(var j=0u;j<count;j++){loss+=net[3u*${P}u+j];}loss/=f32(count);if(!finite(loss)){atomicOr(&pr[11],4u);}else{atomicStore(&pr[17],bitcast<u32>(loss));atomicAdd(&pr[16],1u);}}
}
`;
const packShader=`
@group(0) @binding(0) var<storage,read> net:array<f32>;
@group(0) @binding(1) var<storage,read> teach:array<f32>;
@group(0) @binding(2) var<storage,read_write> packed_out:array<u32>;
@group(0) @binding(3) var<storage,read_write> pr:array<atomic<u32>>;
@compute @workgroup_size(64) fn pack(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;
 if(i<3u*${P}u){packed_out[i]=bitcast<u32>(net[i]);}
 else if(i<3u*${P}u+${S}u){let j=i-3u*${P}u;packed_out[i]=bitcast<u32>(teach[24u*j]);}
 else if(i<3u*${P}u+2u*${S}u){let j=i-3u*${P}u-${S}u;packed_out[i]=u32(teach[24u*j+1u]);}
 else if(i==3u*${P}u+2u*${S}u){packed_out[i]=atomicLoad(&pr[6]);}
}
`;
export function prepareRVITrainingShaders(graphNodes:number){
 requireThat(Number.isSafeInteger(graphNodes)&&graphNodes>=1&&graphNodes<=256);
 return {scan:scanShader(graphNodes),regression:regressionShader(graphNodes),adam:adamShader,pack:packShader};
}
function flatten(input:unknown):number[]{
 if(Array.isArray(input))return input.flatMap(flatten);
 requireThat(typeof input==="number"&&Number.isFinite(input)&&Number.isFinite(F(input)));
 return [input];
}
function packed(input:unknown,count:number):Float32Array{const x=flatten(input);requireThat(x.length===count);return Float32Array.from(x);}
type Buffers={split:Buffer;current:Buffer;previous:Buffer;active:Buffer;perm:Buffer;network:Buffer;gradient:Buffer;sum:Buffer;progress:Buffer;progressMap:Buffer;pack:Buffer;packMap:Buffer};

export class ResidentCritic {
 private readonly device:Device;private readonly kernel:Resident;private readonly signal?:AbortSignal;private readonly timeoutMs:number;private readonly graphNodes:number;private readonly inventory:Map<string,number>;private readonly allocations:Buffer[]=[];private buffers!:Buffers;private readonly ops:Record<string,Work>={};private closed=false;private initialized=false;
 private clock=0;private committed=0;private processed=0;private batches=0;private active=0;
 readonly counters={allocatedBytes:0,buffersCreated:0,buffersDestroyed:0,pipelineCreates:0,writes:0,uploadBytes:0,submits:0,dispatches:0,copies:0,copyBytes:0,teacherChunks:0,teacherDispatches:0,frozenCopies:0,teacherRetentions:0,minibatches:0,progressPackets:0,progressBytes:0,checkpointReads:0,checkpointBytes:0,diagnosticReads:0,diagnosticBytes:0,maps:0};
 constructor(device:Device,kernel:Resident,plan:LimitsPlan,split:unknown,checkpoint:{params:unknown;moments:unknown;variances:unknown},signal?:AbortSignal,timeoutMs=30000){
  this.device=device;this.kernel=kernel;this.signal=signal;this.timeoutMs=timeoutMs;this.graphNodes=plan.graph_nodes;this.inventory=new Map(plan.gpu_buffers);
  requireThat(plan.capacity===RVI_C&&kernel.maxRows===RVI_C&&Number.isSafeInteger(plan.graph_nodes)&&plan.graph_nodes>=1&&plan.graph_nodes<=256&&Number.isSafeInteger(plan.total_bytes)&&plan.total_bytes>0&&plan.total_bytes<=Math.min(plan.requested_cap,plan.profile_cap)&&this.inventory.size===plan.gpu_buffers.length,"resource_limit");
  if(!Number.isFinite(timeoutMs)||timeoutMs<=0||timeoutMs>30000)throw new RVIError("timeout");
  requireThat(Number.isSafeInteger(device.limits.maxStorageBuffersPerShaderStage)&&device.limits.maxStorageBuffersPerShaderStage>=8&&Number.isSafeInteger(device.limits.maxComputeWorkgroupsPerDimension)&&device.limits.maxComputeWorkgroupsPerDimension>=Math.ceil(PACK_WORDS/64),"resource_limit");
  const splits=packed(split,6*S);const state=new Float32Array(3*P+B);state.set(packed(checkpoint.params,P));state.set(packed(checkpoint.moments,P),P);state.set(packed(checkpoint.variances,P),2*P);
  const sizes=[["splits",splits.byteLength],["teacher_current",28*S*4],["teacher_previous",28*S*4],["active_indices",N*4],["permutation",N*4],["network_state",state.byteLength],["regression_gradients",B*P*4],["regression_reduction",P*4],["progress",2*PROGRESS_WORDS*4],["checkpoint_staging",2*PACK_WORDS*4]] as [string,number][];
  for(const [name,n] of sizes)requireThat(n<=(this.inventory.get(name)??-1),"resource_limit");
  const bound=Math.min(device.limits.maxBufferSize,device.limits.maxStorageBufferBindingSize);requireThat(Number.isSafeInteger(bound)&&sizes.every(([,n])=>n<=bound),"resource_limit");
  const alloc=(n:number,usage:number)=>{const b=device.createBuffer({size:n,usage});this.allocations.push(b);this.counters.allocatedBytes+=n;this.counters.buffersCreated++;return b;};
  try{
   const rw=STORAGE|COPY_SRC|COPY_DST;
   this.buffers={split:alloc(splits.byteLength,rw),current:alloc(28*S*4,rw),previous:alloc(28*S*4,rw),active:alloc(N*4,rw),perm:alloc(N*4,rw),network:alloc(state.byteLength,rw),gradient:alloc(B*P*4,rw),sum:alloc(P*4,rw),progress:alloc(PROGRESS_WORDS*4,rw),progressMap:alloc(PROGRESS_WORDS*4,MAP_READ|COPY_DST),pack:alloc(PACK_WORDS*4,rw),packMap:alloc(PACK_WORDS*4,MAP_READ|COPY_DST)};
   this.write(this.buffers.split,0,splits);this.write(this.buffers.network,0,state);this.write(this.buffers.progress,0,new Uint32Array(PROGRESS_WORDS));
  }catch(e){this.close();throw e;}
 }
 private check(){if(this.closed)throw new RVIError("closed");if(this.signal?.aborted)throw new RVIError("cancelled");if(this.kernel.isClosed)throw new RVIError("device_lost");}
 private write(b:Buffer,offset:number,a:Float32Array|Uint32Array){this.device.queue.writeBuffer(b,offset,a);this.counters.writes++;this.counters.uploadBytes+=a.byteLength;}
 private copy(e:Encoder,a:Buffer,ao:number,b:Buffer,bo:number,n:number){e.copyBufferToBuffer(a,ao,b,bo,n);this.counters.copies++;this.counters.copyBytes+=n;}
 private submit(e:Encoder){this.device.queue.submit([e.finish()]);this.counters.submits++;}
 private pass(e:Encoder,name:string,x:number){const op=this.ops[name];requireThat(op);const p=e.beginComputePass();p.setPipeline(op.pipeline);p.setBindGroup(0,op.bind);p.dispatchWorkgroups(x,1);p.end();this.counters.dispatches++;}
 async init(timeoutMs=75000){
  this.check();requireThat(!this.initialized);const b=this.buffers,g=this.kernel.trainingBuffers(),shaders=prepareRVITrainingShaders(this.graphNodes);
  const entries:[string,string,Buffer[],string[]][]=[
   ["scan",shaders.scan,[b.current,b.previous,b.active,b.progress,b.split,g.model],["r","r","w","w","r","r"]],
   ["regression",shaders.regression,[b.split,b.current,b.active,b.perm,b.network,g.model,b.gradient,b.progress],["r","r","r","r","w","r","w","w"]],
   ["adam",shaders.adam,[b.network,b.gradient,b.sum,b.progress],["w","r","w","w"]],
   ["pack",shaders.pack,[b.network,b.current,b.pack,b.progress],["r","r","w","w"]]];
  await this.kernel.trainingOperation(this.signal,timeoutMs,async(wait,check)=>{
   for(const [entry,code,buffers,access] of entries){check();const module=this.device.createShaderModule({code});const info=await wait(module.getCompilationInfo());check();if(info.messages.some(x=>x.type==="error"))throw new RVIError("compute_failed");
    const layout=this.device.createBindGroupLayout({entries:access.map((v,binding)=>({binding,visibility:4,buffer:{type:v==="r"?"read-only-storage":"storage"}}))});
    const pipelineLayout=this.device.createPipelineLayout({bindGroupLayouts:[layout]});
    const bind=this.device.createBindGroup({layout,entries:buffers.map((buffer,binding)=>({binding,resource:{buffer}}))});
    const pipeline=await wait(this.device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}}));check();this.ops[entry]={entry,pipeline,bind};this.counters.pipelineCreates++;
   }
   this.initialized=true;
  });
 }
 async beginTeacher(){
  this.check();requireThat(this.initialized);this.processed=0;this.active=0;this.batches=0;
  await this.kernel.trainingOperation(this.signal,this.timeoutMs,async(_wait,check)=>{
   const b=this.buffers,g=this.kernel.trainingBuffers();check();this.write(b.progress,0,new Uint32Array(PROGRESS_WORDS));
   const e=this.device.createCommandEncoder();this.copy(e,b.network,0,g.model,(this.graphNodes+43)*4,P*4);this.counters.frozenCopies++;this.submit(e);
  });
 }
 async teacherChunk(offset:number,count:number){
  this.check();requireThat(offset===this.processed&&Number.isSafeInteger(count)&&count>0&&count<=RVI_C&&offset+count<=S);
  const b=this.buffers,g=this.kernel.trainingBuffers();
  await this.kernel.trainingOperation(this.signal,this.timeoutMs,async(_wait,check)=>{
   check();this.write(g.input,0,Float32Array.of(count));const e=this.device.createCommandEncoder();
   this.copy(e,b.split,offset*6*4,g.input,4,count*6*4);this.kernel.encodeTrainingGreedy(e,count);
   this.counters.dispatches+=6;this.counters.teacherDispatches+=6;
   this.copy(e,g.output,0,b.current,offset*24*4,count*24*4);this.copy(e,g.output,count*24*4,b.current,(24*S+4*offset)*4,count*4*4);this.submit(e);this.counters.teacherChunks++;
   this.processed+=count;
  });
 }
 private async map(wait:<T>(p:Promise<T>)=>Promise<T>,check:()=>void,b:Buffer,n:number):Promise<ArrayBuffer>{
  let mapped=false;
  try{
   // A native map rejection can precede delivery of GPUDevice.lost.
   // A synchronous invocation error has no pending map and remains compute_failed.
   const pending=b.mapAsync(1,0,n);
   try{await wait(pending);}
   catch(error){
    if(error instanceof RVIError)throw error;
    // Only the actual lost promise may establish device loss. Reuse the
    // operation's original bounded wait; never grant a new timeout.
    try{await wait(this.device.lost);}
    catch(lossError){
     if(lossError instanceof RVIError){
      if(lossError.reason==="timeout")throw new RVIError("compute_failed");
      throw lossError;
     }
     check();throw new RVIError("compute_failed");
    }
    throw new RVIError("device_lost");
   }
   mapped=true;check();const range=b.getMappedRange(0,n);requireThat(range.byteLength===n,"invalid_readback");const copy=range.slice(0);b.unmap();mapped=false;check();this.counters.maps++;return copy;
  }finally{if(mapped)try{b.unmap();}catch{/* device lost */}}
 }
 async progress(scan:boolean):Promise<Progress>{
  this.check();const b=this.buffers;
  return this.kernel.trainingOperation(this.signal,this.timeoutMs,async(wait,check)=>{
   check();const e=this.device.createCommandEncoder();
   if(scan){this.write(b.progress,0,Uint32Array.of(this.processed,Number(this.committed>0)));this.pass(e,"scan",1);}
   this.copy(e,b.progress,0,b.progressMap,0,PROGRESS_WORDS*4);this.submit(e);
   const bytes=await this.map(wait,check,b.progressMap,PROGRESS_WORDS*4);this.counters.progressPackets++;this.counters.progressBytes+=bytes.byteLength;
   const p=new Uint32Array(bytes),f=new Float32Array(bytes);
   const r={processed:p[0],active:p[8],validation:p[9],unchanged:p[10]===1,error:p[11],initial:p[12],descent:p[13],initialVjp:p[14],finalVjp:p[15],batches:p[16],updates:this.committed,clock:this.clock,loss:f[17]};
   requireThat(r.error===0&&r.processed===this.processed&&r.active<=N&&r.validation<=V&&p[10]<=1&&r.batches===this.batches&&Number.isFinite(r.loss),"invalid_readback");
   this.active=r.active;return r;
  });
 }
 setPermutation(indices:number[]){
  this.check();requireThat(this.processed===S&&indices.length===this.active&&indices.every(x=>Number.isSafeInteger(x)&&x>=0&&x<this.active)&&new Set(indices).size===indices.length);
  this.write(this.buffers.perm,0,Uint32Array.from(indices));
 }
 async minibatch(start:number,count:number){
  this.check();requireThat(Number.isSafeInteger(start)&&start===this.batches*B&&Number.isSafeInteger(count)&&count===Math.min(B,this.active-start)&&count>0&&this.clock<48);
  await this.kernel.trainingOperation(this.signal,this.timeoutMs,async(_wait,check)=>{
   const b=this.buffers,clock=this.clock+1;check();
   const header=new Uint32Array(5);header[0]=start;header[1]=count;const scalars=new Float32Array(header.buffer);scalars[2]=F(1-.9**clock);scalars[3]=F(1-.999**clock);header[4]=clock;
   this.write(b.progress,2*4,header);const e=this.device.createCommandEncoder();this.pass(e,"regression",1);this.pass(e,"adam",Math.ceil(P/64));this.submit(e);
   this.clock=clock;this.batches++;this.counters.minibatches++;
  });
 }
 async checkpoint():Promise<PackedCheckpoint>{
  this.check();requireThat(this.processed===S&&this.batches===Math.ceil(this.active/B)&&this.active>P);
  return this.kernel.trainingOperation(this.signal,this.timeoutMs,async(wait,check)=>{
   const b=this.buffers,e=this.device.createCommandEncoder();check();this.pass(e,"pack",Math.ceil(PACK_WORDS/64));this.copy(e,b.pack,0,b.packMap,0,PACK_WORDS*4);this.submit(e);
   const bytes=await this.map(wait,check,b.packMap,PACK_WORDS*4);this.counters.checkpointReads++;this.counters.checkpointBytes+=bytes.byteLength;
   const f=new Float32Array(bytes),u=new Uint32Array(bytes);const parameters=f.slice(0,P),moments=f.slice(P,2*P),variances=f.slice(2*P,3*P),scores=f.slice(3*P,3*P+S),mask=u.slice(3*P+S,3*P+2*S),clock=u[PACK_WORDS-1];
   requireThat(clock===this.clock&&parameters.every(Number.isFinite)&&moments.every(Number.isFinite)&&variances.every(x=>Number.isFinite(x)&&x>=0)&&scores.every((x,i)=>Number.isFinite(x)&&x>=0&&x<=1&&(mask[i]===1||mask[i]===0&&x===1)),"invalid_readback");
   return {parameters,moments,variances,scores,mask,clock};
  });
 }
 /** Call only after F1 confirms a complete checkpoint. */
 async retainTeacher(){
  this.check();requireThat(this.processed===S&&this.batches===Math.ceil(this.active/B));
  await this.kernel.trainingOperation(this.signal,this.timeoutMs,async(_wait,check)=>{check();const b=this.buffers,e=this.device.createCommandEncoder();this.copy(e,b.current,0,b.previous,0,28*S*4);this.submit(e);this.counters.teacherRetentions++;this.committed++;});
 }
 /** Bounded diagnostic readback at confirmed checkpoint/final boundary; no training reads. */
 async teacherSnapshot(rows:number):Promise<Float32Array>{
  this.check();requireThat(rows===this.processed&&(rows===N||rows===S)&&this.initialized);
  const result=new Float32Array(rows*28),g=this.kernel.trainingBuffers(),b=this.buffers;
  for(let offset=0;offset<rows;offset+=RVI_C){const n=Math.min(RVI_C,rows-offset);
   const data=await this.kernel.trainingOperation(this.signal,this.timeoutMs,async(wait,check)=>{check();const e=this.device.createCommandEncoder();this.copy(e,b.current,offset*24*4,g.staging,0,n*24*4);this.copy(e,b.current,(24*S+4*offset)*4,g.staging,n*24*4,n*4*4);this.submit(e);const bytes=await this.map(wait,check,g.staging,n*28*4);this.counters.diagnosticReads++;this.counters.diagnosticBytes+=bytes.byteLength;return new Float32Array(bytes);});
   result.set(data.subarray(0,n*24),offset*24);result.set(data.subarray(n*24),rows*24+offset*4);
  }
  return result;
 }
 /** Isolated one-minibatch diagnostic; not used by resident training. */
 async diagnose(scores:number[],rows:number[]){
  this.check();requireThat(Array.isArray(scores)&&Array.isArray(rows)&&this.initialized&&this.processed===0&&this.clock===0&&scores.length>=1&&scores.length<=B&&scores.every(x=>typeof x==="number"&&Number.isFinite(x)&&x>=0&&x<=1));
  const n=scores.length,b=this.buffers,g=this.kernel.trainingBuffers(),teach=new Float32Array(N*24);
  requireThat(rows.length===n&&rows.every(i=>Number.isSafeInteger(i)&&i>=0&&i<N)&&new Set(rows).size===n);
  for(let i=0;i<n;i++){teach[rows[i]*24]=scores[i];teach[rows[i]*24+1]=1;}
  this.write(b.current,0,teach);this.write(b.active,0,Uint32Array.from(rows));this.write(b.perm,0,Uint32Array.from(scores,(_,i)=>i));this.write(b.progress,8*4,Uint32Array.of(n));this.active=n;
  await this.minibatch(0,n);
  const pr=await this.progress(false);
  const read=async(source:Buffer,nBytes:number)=>this.kernel.trainingOperation(this.signal,this.timeoutMs,async(wait,check)=>{check();const e=this.device.createCommandEncoder();this.copy(e,source,0,g.staging,0,nBytes);this.submit(e);const bytes=await this.map(wait,check,g.staging,nBytes);this.counters.diagnosticReads++;this.counters.diagnosticBytes+=nBytes;return new Float32Array(bytes);});
  const state=await read(b.network,3*P*4),gradient=await read(b.sum,P*4);
  requireThat(state.every(Number.isFinite)&&gradient.every(Number.isFinite),"invalid_readback");
  return {params:state.slice(0,P),moments:state.slice(P,2*P),variances:state.slice(2*P),gradient,clock:this.clock,loss:pr.loss};
 }
 close(){if(this.closed)return;this.closed=true;for(const b of this.allocations)try{b.destroy();this.counters.buffersDestroyed++;}catch{/* device loss */}for(const k of Object.keys(this.ops))delete this.ops[k];}
}
