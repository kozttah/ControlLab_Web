import {compileWaves} from "./optimal_webgpu_compile_wave.ts";
/** RVT03 private integrated selective training. No public route.
 * P03 numerical shaders and RVI04 regression/Adam/pack are imported, not changed.
 * New resident wrapper owns the training buffers and validates native selection.
 */
import {RVIError,GREEDY_STAGES,type Device,type Buffer,type Encoder,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {CAPACITY as C,prepareSelective,RVSPUncertain,type SelectivePrepared} from "./optimal_webgpu_rvi_selective.ts";
import {RVI_N as N,RVI_V as V,RVI_S as S,RVI_P as P,RVI_B as B,prepareRVITrainingShaders,type Progress as OldProgress,type PackedCheckpoint as OldPack} from "./optimal_webgpu_rvi_train.ts";
export const PACK_WORDS=3*P+2*S+1,PACK_BYTES=4*PACK_WORDS,PROGRESS_WORDS=32;
const F=Math.fround;
export type Progress=OldProgress&{noProposal:number;terminal:number;unguarded:number;resolved:number;unresolved:number;disagreement:number};
export type PackedCheckpoint=OldPack&{bytes:Uint8Array};
export type BoundaryTeacher={rows:Float32Array;telemetry:Float32Array;metadata:Float32Array;witness:Uint32Array};
export type LimitsPlan={capacity:number;graph_nodes:number;total_bytes:number;requested_cap:number;profile_cap:number;base_reservation:{gpu_buffers:[string,number][]};extra_explicit:[string,number][]};
type Work={entry:string;pipeline:unknown;bind:unknown};
function requireThat(ok:unknown,reason:Reason="unsupported_profile"):asserts ok{if(!ok)throw new RVIError(reason);}
const finiteWGSL="fn finite(v:f32)->bool{return (bitcast<u32>(v)&0x7f800000u)!=0x7f800000u;}";
function replaceExactly(source:string,anchor:string,replacement:string){requireThat(source.split(anchor).length===2);return source.replace(anchor,replacement);}
function witnessShader(k:number){return `
@group(0) @binding(0) var<storage,read> inputs_buf:array<f32>;
@group(0) @binding(1) var<storage,read> model:array<f32>;
@group(0) @binding(2) var<storage,read> teacher_out:array<f32>;
@group(0) @binding(3) var<storage,read> scratch:array<f32>;
@group(0) @binding(4) var<storage,read> guard_meta:array<f32>;
@group(0) @binding(5) var<storage,read_write> pr:array<atomic<u32>>;
@group(0) @binding(6) var<storage,read_write> witness:array<u32>;
${finiteWGSL}
fn bit(v:f32)->bool{return v==0.||v==1.;}
@compute @workgroup_size(64) fn pack_witness(@builtin(global_invocation_id) id:vec3u){
 let row=id.x;let count=u32(inputs_buf[0]);if(row>=count){return;}
 let off=atomicLoad(&pr[24]);if(count>256u||off>${S}u||count>${S}u-off){atomicOr(&pr[11],16u);return;}
 let p=45u*row;let m=100u*row;let q=24u*row;let w=9u*(off+row);
 var pres=0u;var val=0u;var first_ord=8u;var last_ord=8u;var best=1.;var ok=true;
 for(var j=0u;j<8u;j++){
  let l=p+5u*j;let present=scratch[l];let score=scratch[l+1u];let valid=scratch[l+2u];
  let u0=scratch[l+3u];let u1=scratch[l+4u];
  ok=ok&&bit(present)&&bit(valid)&&finite(score)&&score>=0.&&score<=1.&&finite(u0)&&finite(u1);
  if(present==0.){ok=ok&&valid==0.&&score==1.&&u0==0.&&u1==0.;}
  else{pres|=1u<<j;ok=ok&&u0>=model[${k+36}u]&&u0<=model[${k+38}u]&&u1>=model[${k+37}u]&&u1<=model[${k+39}u];}
  if(valid==1.){ok=ok&&present==1.;val|=1u<<j;if(j<5u&&(first_ord==8u||score<best)){first_ord=j;best=score;}}
  else{ok=ok&&score==1.;}
  witness[w+j]=bitcast<u32>(score);
 }
 ok=ok&&(pres&1u)==1u&&scratch[p+40u]==f32(first_ord);
 let st=guard_meta[m];
 if(first_ord==8u){ok=ok&&st==0.&&scratch[p+41u]==0.&&(pres&224u)==0u;}
 else if(st==4.){ok=ok&&scratch[p+41u]==4.&&(pres&224u)==0u&&teacher_out[q+23u]==1.;}
 else{
  last_ord=first_ord;
  for(var j=5u;j<8u;j++){let l=p+5u*j;if((val&(1u<<j))!=0u&&scratch[l+1u]<best){last_ord=j;best=scratch[l+1u];}}
  let i=p+5u*first_ord;let f=p+5u*last_ord;
  ok=ok&&(st==1.||st==2.||st==3.)&&scratch[p+41u]==3.&&teacher_out[q+1u]==1.&&teacher_out[q+23u]==0.
   &&guard_meta[m+3u]==scratch[i+3u]&&guard_meta[m+4u]==scratch[i+4u]
   &&teacher_out[q+21u]==scratch[f+3u]&&teacher_out[q+22u]==scratch[f+4u];
 }
 ok=ok&&scratch[p+44u]==f32(last_ord);
 witness[w+8u]=pres|(val<<8u)|(first_ord<<16u)|(last_ord<<20u);
 if(!ok){atomicOr(&pr[11],16u);}
}
`;}
/** Metadata validation at the existing reduced progress boundary (prefix), not a CPU teacher read. */
// Exact RVT04 A1 per-row validation body. Decouple it from the long serial scan
// for backend compilation; no mathematical predicate or error order changes.
const verifyMetaBody=(k:number)=>`
fn initial_cmd(i:u32)->vec2<f32>{
 var u=vec2<f32>(model[${k+40}u],model[${k+41}u]);
 if(i>0u){let j=(i-1u)/2u;u[j]=select(model[${k+36}u+j],model[${k+38}u+j],(i-1u)%2u==1u);}
 return u;
}
fn meta_zero(o:u32,lo:u32,hi:u32)->bool{var ok=true;for(var j=lo;j<hi;j++){ok=ok&&meta_current[o+j]==0.;}return ok;}
fn verify_meta(i:u32)->u32{
 let m=100u*i;let o=24u*i;let t=24u*${S}u+4u*i;let w=9u*i;
 var ok=true;for(var j=0u;j<100u;j++){ok=ok&&finite(meta_current[m+j]);}
 let st=meta_current[m];ok=ok&&st>=0.&&st<=4.&&st==floor(st)&&meta_zero(m,97u,100u);
 let lane_bits=witness[w+8u];let pres=lane_bits&255u;let val=(lane_bits>>8u)&255u;let initial=(lane_bits>>16u)&15u;let last_ord=(lane_bits>>20u)&15u;
 ok=ok&&(lane_bits>>24u)==0u&&(pres&1u)==1u&&(val&~pres)==0u&&initial<=8u&&last_ord<=8u;
 ok=ok&&cur[t]==f32(countOneBits(pres&31u))&&cur[t+1u]==f32(countOneBits(pres&224u));
 var bi=8u;var bf=8u;var best=1.;
 for(var j=0u;j<8u;j++){
  let score=bitcast<f32>(witness[w+j]);let p=(pres&(1u<<j))!=0u;let v=(val&(1u<<j))!=0u;
  ok=ok&&finite(score)&&score>=0.&&score<=1.&&(v||score==1.);
  if(j<5u&&p&&v&&(bi==8u||score<best)){bi=j;best=score;}
 }
 ok=ok&&bi==initial;
 if(st==0.){return select(16u,0u,ok&&initial==8u&&last_ord==8u&&(pres&224u)==0u&&meta_zero(m,0u,100u)&&cur[o+1u]==0.&&cur[o+23u]==0.);}
 if(initial>=5u){return 16u;}
 let initialScore=bitcast<f32>(witness[w+initial]);let init_u=initial_cmd(initial);
 ok=ok&&meta_current[m+3u]==init_u[0]&&meta_current[m+4u]==init_u[1];
 ok=ok&&meta_current[m+2u]>=0.&&meta_current[m+2u]<=1.&&abs(meta_current[m+2u]-initialScore)<=0.000001;
 var hm=0u;var km=0u;var usedH=0u;var usedK=0u;var mn=1e30;
 for(var j=0u;j<14u;j++){
  let h=meta_current[m+13u+j];let k=meta_current[m+27u+j];
  mn=min(mn,min(abs(h),abs(k)));
  if(h>0.){hm|=1u<<j;}if(k>0.){km|=1u<<j;}
  let hh=meta_current[m+41u+j];let hl=meta_current[m+69u+j];
  let kh=meta_current[m+55u+j];let kl=meta_current[m+83u+j];
  if(hh>0.||(hh==0.&&hl>0.)){usedH|=1u<<j;}if(kh>0.||(kh==0.&&kl>0.)){usedK|=1u<<j;}
 }
 ok=ok&&meta_current[m+1u]==mn&&meta_current[m+9u]==f32(hm)&&meta_current[m+10u]==f32(km);
 if(st==3.){ok=ok&&mn<=0.0001&&meta_current[m+11u]==f32(usedH)&&meta_current[m+12u]==f32(usedK);}
 else{ok=ok&&meta_zero(m,41u,97u)&&meta_current[m+9u]==meta_current[m+11u]&&meta_current[m+10u]==meta_current[m+12u]&&meta_current[m+5u]==meta_current[m+7u]&&meta_current[m+6u]==meta_current[m+8u];}
 if(st==2.){ok=ok&&mn>0.0001;}
 if(st==4.){
  ok=ok&&mn<=0.0001&&last_ord==8u&&(pres&224u)==0u&&cur[t+2u]==1.&&cur[t+3u]==0.
   &&cur[o]==1.&&cur[o+1u]==0.&&cur[o+2u]==0.&&cur[o+3u]==1.&&cur[o+23u]==1.
   &&cur[o+21u]==meta_current[m+3u]&&cur[o+22u]==meta_current[m+4u];
  for(var j=0u;j<24u;j++){ok=ok&&finite(cur[o+j]);}
  for(var j=0u;j<6u;j++){ok=ok&&cur[o+4u+j]==states[6u*i+j];}
  for(var j=10u;j<18u;j++){ok=ok&&cur[o+j]==0.;}
  return select(16u,8u,ok);
 }
 bf=bi;best=initialScore;
 for(var j=5u;j<8u;j++){let score=bitcast<f32>(witness[w+j]);if((val&(1u<<j))!=0u&&score<best){bf=j;best=score;}}
 ok=ok&&last_ord==bf&&cur[o+1u]==1.&&cur[o+23u]==0.&&cur[t+2u]==1.&&cur[t+3u]==1.&&abs(cur[o]-best)<=0.000001;
 if(last_ord<5u){let last_u=initial_cmd(last_ord);ok=ok&&cur[o+21u]==last_u[0]&&cur[o+22u]==last_u[1];}
 if(st==1.){ok=ok&&cur[o+2u]==1.&&meta_zero(m,5u,9u)&&(pres&224u)==0u&&initial==last_ord;}
 return select(16u,0u,ok);
}
`;
/** Writing codes is independent of sticky pr[11]. The following serial scan
 * consumes only this exact prefix, preserving the first malformed return and
 * coherent unresolved count/continue. No parallel error atomics are allowed.
 */
function validationShader(k:number){return `
@group(0) @binding(0) var<storage,read> cur:array<f32>;
@group(0) @binding(1) var<storage,read> states:array<f32>;
@group(0) @binding(2) var<storage,read> model:array<f32>;
@group(0) @binding(3) var<storage,read> meta_current:array<f32>;
@group(0) @binding(4) var<storage,read> witness:array<u32>;
@group(0) @binding(5) var<storage,read_write> pr:array<atomic<u32>>;
@group(0) @binding(6) var<storage,read_write> validation_codes:array<u32>;
${finiteWGSL}
${verifyMetaBody(k)}
@compute @workgroup_size(64) fn validate_meta_rows(@builtin(global_invocation_id) id:vec3u){
 let total=atomicLoad(&pr[0]);if(total>${S}u||id.x>=total){return;}
 validation_codes[id.x]=verify_meta(id.x);
}
`;}
const validationBindings=`
@group(0) @binding(6) var<storage,read> meta_current:array<f32>;
@group(0) @binding(7) var<storage,read> validation_codes:array<u32>;
`;
export function prepareSelectiveTrainingShaders(k:number){
 const stock=prepareRVITrainingShaders(k);
 let scan=replaceExactly(stock.scan,"@compute @workgroup_size(1) fn scan(){",validationBindings+"\n@compute @workgroup_size(1) fn scan(){");
 scan=replaceExactly(scan," var ni=0u;var nd=0u;var nvi=0u;var nvf=0u;"," var ni=0u;var nd=0u;var nvi=0u;var nvf=0u;var gc:array<u32,6>;");
 scan=replaceExactly(scan,"  if(!ok){atomicOr(&pr[11],1u);return;}","  let ms=validation_codes[i];if(ms!=0u&&ms!=8u){atomicOr(&pr[11],16u);return;}if(ms==8u){gc[4]++;atomicOr(&pr[11],8u);continue;}\n  let st=u32(meta_current[100u*i]);gc[st]++;if(st==3u&&(meta_current[100u*i+9u]!=meta_current[100u*i+11u]||meta_current[100u*i+10u]!=meta_current[100u*i+12u])){gc[5]++;}\n  if(!ok){atomicOr(&pr[11],1u);return;}");
 scan=replaceExactly(scan," atomicStore(&pr[12],ni);"," for(var j=0u;j<6u;j++){atomicStore(&pr[18u+j],gc[j]);}\n atomicStore(&pr[12],ni);");
 return {...stock,scan,witness:witnessShader(k),validate:validationShader(k)};
}
export const rvtiSizes=(k:number)=>[4+32*C,4*(k+366),112*C,512*C,180*C,8*(k+46),400*C,6*S*4,28*S*4,28*S*4,N*4,N*4,(3*P+B)*4,B*P*4,P*4,128,128,PACK_BYTES,PACK_BYTES,400*S,36*S] as const;
function checkPlan(device:Device,plan:LimitsPlan,k:number){
 const l=device.limits,s=rvtiSizes(k),base=new Map(plan.base_reservation.gpu_buffers),extra=new Map(plan.extra_explicit);
 requireThat(plan.capacity===C&&plan.graph_nodes===k&&Number.isSafeInteger(plan.total_bytes)&&plan.total_bytes>0&&plan.total_bytes<=Math.min(plan.requested_cap,plan.profile_cap)&&base.size===plan.base_reservation.gpu_buffers.length&&extra.size===plan.extra_explicit.length,"resource_limit");
 const names=["greedy_input","model","greedy_output","greedy_staging","greedy_scratch","splits","teacher_current","teacher_previous","active_indices","permutation","network_state","regression_gradients","regression_reduction","progress","checkpoint_staging"];
 const expected=[s[0],s[1],s[2],112*C,s[4],s[7],s[8],s[9],s[10],s[11],s[12],s[13],s[14],2*s[15],2*s[17]];
 requireThat(names.every((n,i)=>expected[i]<=(base.get(n)??-1))&&extra.get("physics_hi_lo")===s[5]&&extra.get("guard_metadata")===s[6]&&extra.get("terminal_staging_delta")===400*C&&extra.get("metadata_current")===s[19]&&extra.get("lane_witness")===s[20],"resource_limit");
 const bound=Math.min(l.maxBufferSize,l.maxStorageBufferBindingSize);
 requireThat(Number.isSafeInteger(bound)&&s.every(n=>n<=bound)&&l.maxStorageBuffersPerShaderStage>=8&&l.maxComputeWorkgroupsPerDimension>=Math.ceil(PACK_WORDS/64)&&l.maxComputeInvocationsPerWorkgroup>=64&&l.maxComputeWorkgroupSizeX>=64,"resource_limit");
}
const RB_SCORE_CAPABILITY=Symbol("RVB03 read-only source");
class TrainingKernel {
 readonly allocatedBytes:number; readonly maxRows:number;
 readonly counters={modelUploads:0,physicsUploads:0,uploadBytes:0,dispatches:0,pipelineCreates:0,buffersCreated:0,buffersDestroyed:0,allocatedBytes:0};
 readonly diagnostic={stage:'buffers',compilation:{error:0,warning:0,info:0}};
 private readonly setupParallelSupported:boolean;private readonly device:Device; private readonly buffers:Buffer[]=[]; private readonly modules:SelectivePrepared['modules'];
 private readonly pipelines:Record<string,unknown>={};private bind:unknown; private closed=false;private initialized=false;private busy=false;private lost=false;private stopPending:((reason:Reason)=>void)|undefined;
 constructor(device:Device,p:SelectivePrepared,plan:LimitsPlan,initial:Float32Array){
  const k=p.graph;checkPlan(device,plan,k);requireThat(initial.length===3*P&&initial.every(Number.isFinite)&&p.stock.buffer.length===k+366&&p.physics.length===2*(k+46));
  const sizes=rvtiSizes(k).slice(0,7);const bytes=sizes.reduce((a,b)=>a+b,0);
  this.setupParallelSupported=k===90;this.device=device;this.maxRows=C;this.allocatedBytes=bytes;this.counters.allocatedBytes=bytes;this.modules={...p.modules};
  const model=p.stock.buffer.slice();requireThat(model.subarray(0,k+43).every((v,i)=>v===p.physics[i])&&model.subarray(k+43).every((v,i)=>v===initial[i]));model.set(p.physics.subarray(0,k+43),0);model.set(initial.subarray(0,P),k+43);
  try{
   const usages=[136,136,132,9,128,136,132];
   for(let i=0;i<sizes.length;i++){this.buffers.push(device.createBuffer({size:sizes[i],usage:usages[i]}));this.counters.buffersCreated++;}
   device.queue.writeBuffer(this.buffers[1],0,model);device.queue.writeBuffer(this.buffers[5],0,p.physics);this.counters.modelUploads=1;this.counters.physicsUploads=1;this.counters.uploadBytes=model.byteLength+p.physics.byteLength;
  }catch{this.close();throw new RVIError("compute_failed");}
  const gone=()=>{this.lost=true;this.close();};void device.lost.then(gone,gone);
 }
 get isClosed(){return this.closed;}
 private check(signal?:AbortSignal){if(this.lost)throw new RVIError('device_lost');if(signal?.aborted)throw new RVIError('cancelled');if(this.closed)throw new RVIError('closed');}
 private async bounded<T>(signal:AbortSignal|undefined,timeoutMs:number,work:(wait:<V>(p:Promise<V>)=>Promise<V>,check:()=>void)=>Promise<T>):Promise<T>{
  this.check(signal);if(this.busy)throw new RVIError('unsupported_profile');
  if(!Number.isFinite(timeoutMs)||timeoutMs<=0||timeoutMs>75000)throw new RVIError('timeout');
  const deadline=performance.now()+timeoutMs;
  let stop!:(reason:Reason)=>void;
  const interrupted=new Promise<never>((_,reject)=>{stop=reason=>reject(new RVIError(reason));});
  this.stopPending=stop;this.busy=true;
  const cancel=()=>stop('cancelled');signal?.addEventListener('abort',cancel,{once:true});
  const timer=setTimeout(()=>stop('timeout'),timeoutMs);
  const check=()=>{this.check(signal);if(performance.now()>=deadline)throw new RVIError('timeout');};
  const wait=<V>(p:Promise<V>)=>Promise.race([p,interrupted]);
  try{check();return await work(wait,check);}catch(err){this.stopPending=undefined;this.close();throw err instanceof RVIError||err instanceof RVSPUncertain?err:new RVIError('compute_failed');}
  finally{this.stopPending=undefined;clearTimeout(timer);signal?.removeEventListener('abort',cancel);this.busy=false;}
 }
 async init(signal?:AbortSignal,timeoutMs=30000,parallel=false){
  if(typeof parallel!=="boolean"||parallel&&!this.setupParallelSupported)throw new RVIError("unsupported_profile");
  if(this.initialized)throw new RVIError('unsupported_profile');
  await this.bounded(signal,timeoutMs,async(wait,check)=>{
   const modules:Record<string,ReturnType<Device['createShaderModule']>>={};
   if(parallel){
    this.diagnostic.stage='compilation_info_wave';
    const names=['vjp','score','reduce'] as const;
    const diagnostics:Partial<Record<(typeof names)[number],{error:number;warning:number;info:number}>>={};
    try{await compileWaves(names,async name=>{check();const m=this.device.createShaderModule({code:this.modules[name]});const info=await wait(m.getCompilationInfo());check();
      diagnostics[name]={error:info.messages.filter(x=>x.type==='error').length,warning:info.messages.filter(x=>x.type==='warning').length,info:info.messages.filter(x=>x.type==='info').length};
      if(diagnostics[name]!.error)throw new RVIError('compute_failed');return m;
     },(name,m)=>{modules[name]=m;},check);
    }finally{for(const name of names){const d=diagnostics[name];if(d)for(const kind of ['error','warning','info'] as const)this.diagnostic.compilation[kind]+=d[kind];}}
   }else{
   for(const name of ['vjp','score','reduce'] as const){check();this.diagnostic.stage='shader_module_'+name;const m=this.device.createShaderModule({code:this.modules[name]});modules[name]=m;this.diagnostic.stage='compilation_info_'+name;
    const info=await wait(m.getCompilationInfo());check();
    for(const kind of ['error','warning','info'] as const)this.diagnostic.compilation[kind]+=info.messages.filter(x=>x.type===kind).length;
    if(info.messages.some(x=>x.type==='error'))throw new RVIError('compute_failed');
   }
   }
   check();this.diagnostic.stage='bind_group';
   const layout=this.device.createBindGroupLayout({entries:['read-only-storage','read-only-storage','storage','storage','read-only-storage','storage'].map((type,binding)=>({binding,visibility:4,buffer:{type}}))});
   const pipelineLayout=this.device.createPipelineLayout({bindGroupLayouts:[layout]});
   this.bind=this.device.createBindGroup({layout,entries:[0,1,2,4,5,6].map((i,binding)=>({binding,resource:{buffer:this.buffers[i]}}))});
   if(parallel){
    this.diagnostic.stage='pipeline_wave';
    await compileWaves([['score_lanes','score'],['reduce_initial','reduce'],['reduce_final','reduce'],['selected_vjp','vjp']],async ([name,moduleName])=>{check();const p=await wait(this.device.createComputePipelineAsync({layout:pipelineLayout,compute:{module:modules[moduleName],entryPoint:name}}));check();return p;},([name],p)=>{this.pipelines[name]=p;this.counters.pipelineCreates++;},check);
   }else{
   for(const [name,moduleName] of [['score_lanes','score'],['reduce_initial','reduce'],['reduce_final','reduce'],['selected_vjp','vjp']]){check();this.diagnostic.stage='pipeline_'+name;const p=await wait(this.device.createComputePipelineAsync({layout:pipelineLayout,compute:{module:modules[moduleName],entryPoint:name}}));check();this.pipelines[name]=p;this.counters.pipelineCreates++;}
   }
   check();this.initialized=true;this.diagnostic.stage='initialized';
  });
 }
 trainingBuffers():Readonly<{input:Buffer;model:Buffer;output:Buffer;staging:Buffer;scratch:Buffer;metadata:Buffer}>{
  this.check();requireThat(this.initialized);
  return Object.freeze({input:this.buffers[0],model:this.buffers[1],output:this.buffers[2],staging:this.buffers[3],scratch:this.buffers[4],metadata:this.buffers[6]});
 }
 /** Borrowed immutable score resources, available only during the explicit RB lease. */
 actorScoreResources(capability:typeof RB_SCORE_CAPABILITY):Readonly<{physics:Buffer;vjp:string}>{
  this.check();requireThat(this.initialized&&capability===RB_SCORE_CAPABILITY);return Object.freeze({physics:this.buffers[5],vjp:this.modules.vjp});
 }
 encodeTrainingGreedy(e:Encoder,count:number){
  this.check();requireThat(this.initialized&&this.busy&&Number.isSafeInteger(count)&&count>=1&&count<=C);
  const x=Math.ceil(count/64);
  for(const stage of GREEDY_STAGES){const pass=e.beginComputePass();pass.setPipeline(this.pipelines[stage.name]);pass.setBindGroup(0,this.bind);pass.dispatchWorkgroups(x,stage.y);pass.end();this.counters.dispatches++;}
 }
 async trainingOperation<T>(signal:AbortSignal|undefined,timeoutMs:number,work:(wait:<V>(p:Promise<V>)=>Promise<V>,check:()=>void)=>Promise<T>):Promise<T>{
  return this.bounded(signal,timeoutMs,work);
 }
 close(){if(this.closed)return;this.closed=true;this.stopPending?.(this.lost?'device_lost':'closed');for(const b of this.buffers)try{b.destroy();this.counters.buffersDestroyed++;}catch{/* cleanup */}this.bind=undefined;for(const k of Object.keys(this.pipelines))delete this.pipelines[k];}
}

const STORAGE=128,COPY_SRC=4,COPY_DST=8,MAP_READ=1;
type PrivateCriticArgs={device:Device;prepared:SelectivePrepared;plan:LimitsPlan;splits:Float32Array;initial:Float32Array;updates:2|40;signal?:AbortSignal;runTimeoutMs:number};
/** Owns all 21 buffers through one kernel and trainer pair. Constructors validate the full plan before first allocation. */
export function createSelectiveTrainer(args:PrivateCriticArgs){
 const {device,prepared,plan,splits,initial,updates,signal,runTimeoutMs}=args;
 requireThat(splits.length===6*S&&splits.every(Number.isFinite)&&initial.length===3*P&&initial.every(Number.isFinite)&&[2,40].includes(updates)&&Number.isFinite(runTimeoutMs)&&runTimeoutMs>0&&runTimeoutMs<=30000);
 const kernel=new TrainingKernel(device,prepared,plan,initial);
 let trainer:SelectiveTrainingResident;
 try{trainer=new SelectiveTrainingResident(device,kernel,plan,splits,initial,updates,signal,runTimeoutMs);}
 catch(e){kernel.close();throw e;}
 return {kernel,trainer};
}
type Buffers={split:Buffer;current:Buffer;previous:Buffer;active:Buffer;perm:Buffer;network:Buffer;gradient:Buffer;sum:Buffer;progress:Buffer;progressMap:Buffer;pack:Buffer;packMap:Buffer;metadata:Buffer;witness:Buffer};

// RVA05_COMPOSE_LEASE_TYPES_BEGIN
/** Scoped native read-only source handles. Only the composition module consumes them. */
// RVA07C private profile roster (historical RVT05 final teacher, not new outputs).
export const R80_FINAL_ROSTER=Object.freeze({0:Object.freeze([1534,3102] as const),9:Object.freeze([1535,3138] as const),17:Object.freeze([1534,3141] as const),7:Object.freeze([1534,3126] as const),23:Object.freeze([1535,3126] as const),41:Object.freeze([1535,3138] as const)});
export const R80_TOTAL_MS=84*75000;
export function r80Roster(seed:number){requireThat(Number.isSafeInteger(seed)&&Object.prototype.hasOwnProperty.call(R80_FINAL_ROSTER,seed));return R80_FINAL_ROSTER[seed as keyof typeof R80_FINAL_ROSTER];}
export type FinalTeacherLease=Readonly<{
 r80Seed?:number;
 device:Device;split:Buffer;current:Buffer;active:Buffer;network:Buffer;model:Buffer;metadata:Buffer;
 progress:Readonly<Progress>;signal?:AbortSignal;
 check:()=>void;wait:<T>(p:Promise<T>)=>Promise<T>;
}>;
/** Unlike R80, the RB capability adds immutable objective resources. */
export type FinalTeacherRBLease=Readonly<Omit<FinalTeacherLease,"r80Seed">&{rbSeed:number;graphNodes:90;physics:Buffer;vjp:string}>;
// RVA05_COMPOSE_LEASE_TYPES_END
export class SelectiveTrainingResident {
 private readonly device:Device;private readonly kernel:TrainingKernel;private readonly signal?:AbortSignal;private readonly timeoutMs:number;private readonly graphNodes:number;private readonly updatesLimit:number;private readonly allocations:Buffer[]=[];private buffers!:Buffers;private readonly ops:Record<string,Work>={};private closed=false;private initialized=false;
 private clock=0;private committed=0;private processed=0;private batches=0;private active=0;
 // RVA05_COMPOSE_LEASE_STATE_BEGIN
 private finalLeaseConsumed=false;
 // RVA05_COMPOSE_LEASE_STATE_END
 readonly counters={allocatedBytes:0,buffersCreated:0,buffersDestroyed:0,pipelineCreates:0,writes:0,uploadBytes:0,submits:0,dispatches:0,copies:0,copyBytes:0,teacherChunks:0,teacherDispatches:0,witnessDispatches:0,validatorDispatches:0,witnessDiagnosticReads:0,witnessDiagnosticBytes:0,frozenCopies:0,teacherRetentions:0,minibatches:0,progressPackets:0,progressBytes:0,checkpointReads:0,checkpointBytes:0,diagnosticReads:0,diagnosticBytes:0,maps:0};
 constructor(device:Device,kernel:TrainingKernel,plan:LimitsPlan,splits:Float32Array,initial:Float32Array,updatesLimit:2|40,signal?:AbortSignal,timeoutMs=30000){
  this.device=device;this.kernel=kernel;this.signal=signal;this.timeoutMs=timeoutMs;this.graphNodes=plan.graph_nodes;this.updatesLimit=updatesLimit;
  checkPlan(device,plan,this.graphNodes);requireThat(kernel.maxRows===C&&[2,40].includes(updatesLimit)&&splits instanceof Float32Array&&splits.length===6*S&&splits.every(Number.isFinite)&&initial instanceof Float32Array&&initial.length===3*P&&initial.every(Number.isFinite));
  if(!Number.isFinite(timeoutMs)||timeoutMs<=0||timeoutMs>30000)throw new RVIError("timeout");
  const state=new Float32Array(3*P+B);state.set(initial);
  const alloc=(n:number,usage:number)=>{const b=device.createBuffer({size:n,usage});this.allocations.push(b);this.counters.allocatedBytes+=n;this.counters.buffersCreated++;return b;};
  try{
   const rw=STORAGE|COPY_SRC|COPY_DST;
   this.buffers={split:alloc(splits.byteLength,rw),current:alloc(28*S*4,rw),previous:alloc(28*S*4,rw),active:alloc(N*4,rw),perm:alloc(N*4,rw),network:alloc(state.byteLength,rw),gradient:alloc(B*P*4,rw),sum:alloc(P*4,rw),progress:alloc(PROGRESS_WORDS*4,rw),progressMap:alloc(PROGRESS_WORDS*4,MAP_READ|COPY_DST),pack:alloc(PACK_WORDS*4,rw),packMap:alloc(PACK_WORDS*4,MAP_READ|COPY_DST),metadata:alloc(400*S,rw),witness:alloc(36*S,rw)};
   this.write(this.buffers.split,0,splits);this.write(this.buffers.network,0,state);this.write(this.buffers.progress,0,new Uint32Array(PROGRESS_WORDS));
  }catch(e){this.close();throw e;}
 }
 private check(){if(this.closed)throw new RVIError("closed");if(this.signal?.aborted)throw new RVIError("cancelled");if(this.kernel.isClosed)throw new RVIError("device_lost");}
 private write(b:Buffer,offset:number,a:Float32Array|Uint32Array){this.device.queue.writeBuffer(b,offset,a);this.counters.writes++;this.counters.uploadBytes+=a.byteLength;}
 private copy(e:Encoder,a:Buffer,ao:number,b:Buffer,bo:number,n:number){e.copyBufferToBuffer(a,ao,b,bo,n);this.counters.copies++;this.counters.copyBytes+=n;}
 private submit(e:Encoder){this.device.queue.submit([e.finish()]);this.counters.submits++;}
 private pass(e:Encoder,name:string,x:number){const op=this.ops[name];requireThat(op);const p=e.beginComputePass();p.setPipeline(op.pipeline);p.setBindGroup(0,op.bind);p.dispatchWorkgroups(x,1);p.end();this.counters.dispatches++;}
 async init(timeoutMs=75000,parallel=false){
  this.check();requireThat(!this.initialized&&typeof parallel==="boolean"&&(!parallel||this.graphNodes===90&&this.updatesLimit===40));const b=this.buffers,g=this.kernel.trainingBuffers(),shaders=prepareSelectiveTrainingShaders(this.graphNodes);
  const entries:[string,string,Buffer[],string[]][]=[
   ["pack_witness",shaders.witness,[g.input,g.model,g.output,g.scratch,g.metadata,b.progress,b.witness],["r","r","r","r","r","w","w"]],
   // Teacher validation uses the first S words of the existing regression scratch.
   // Regression subsequently overwrites every count*P word before Adam reads.
   ["validate_meta_rows",shaders.validate,[b.current,b.split,g.model,b.metadata,b.witness,b.progress,b.gradient],["r","r","r","r","r","w","w"]],
   ["scan",shaders.scan,[b.current,b.previous,b.active,b.progress,b.split,g.model,b.metadata,b.gradient],["r","r","w","w","r","r","r","r"]],
   ["regression",shaders.regression,[b.split,b.current,b.active,b.perm,b.network,g.model,b.gradient,b.progress],["r","r","r","r","w","r","w","w"]],
   ["adam",shaders.adam,[b.network,b.gradient,b.sum,b.progress],["w","r","w","w"]],
   ["pack",shaders.pack,[b.network,b.current,b.pack,b.progress],["r","r","w","w"]]];
  await this.kernel.trainingOperation(this.signal,timeoutMs,async(wait,check)=>{
   if(parallel){
   await compileWaves(entries,async ([entry,code,buffers,access])=>{check();const module=this.device.createShaderModule({code});const info=await wait(module.getCompilationInfo());check();if(info.messages.some(x=>x.type==="error"))throw new RVIError("compute_failed");
    const layout=this.device.createBindGroupLayout({entries:access.map((v,binding)=>({binding,visibility:4,buffer:{type:v==="r"?"read-only-storage":"storage"}}))});
    const pipelineLayout=this.device.createPipelineLayout({bindGroupLayouts:[layout]});
    const bind=this.device.createBindGroup({layout,entries:buffers.map((buffer,binding)=>({binding,resource:{buffer}}))});
    const pipeline=await wait(this.device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}}));check();return {entry,pipeline,bind};
   },([entry],op)=>{this.ops[entry]=op;this.counters.pipelineCreates++;},check);
   }else{
   for(const [entry,code,buffers,access] of entries){check();const module=this.device.createShaderModule({code});const info=await wait(module.getCompilationInfo());check();if(info.messages.some(x=>x.type==="error"))throw new RVIError("compute_failed");
    const layout=this.device.createBindGroupLayout({entries:access.map((v,binding)=>({binding,visibility:4,buffer:{type:v==="r"?"read-only-storage":"storage"}}))});
    const pipelineLayout=this.device.createPipelineLayout({bindGroupLayouts:[layout]});
    const bind=this.device.createBindGroup({layout,entries:buffers.map((buffer,binding)=>({binding,resource:{buffer}}))});
    const pipeline=await wait(this.device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}}));check();this.ops[entry]={entry,pipeline,bind};this.counters.pipelineCreates++;
   }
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
  this.check();requireThat(offset===this.processed&&Number.isSafeInteger(count)&&count>0&&count<=C&&offset+count<=S);
  const b=this.buffers,g=this.kernel.trainingBuffers();
  await this.kernel.trainingOperation(this.signal,this.timeoutMs,async(_wait,check)=>{
   check();this.write(g.input,0,Float32Array.of(count));this.write(b.progress,96,Uint32Array.of(offset));const e=this.device.createCommandEncoder();
   this.copy(e,b.split,offset*6*4,g.input,4,count*6*4);this.kernel.encodeTrainingGreedy(e,count);
   this.counters.dispatches+=6;this.counters.teacherDispatches+=6;this.pass(e,"pack_witness",Math.ceil(count/64));this.counters.witnessDispatches++;
   this.copy(e,g.output,0,b.current,offset*24*4,count*24*4);this.copy(e,g.output,count*24*4,b.current,(24*S+4*offset)*4,count*4*4);this.copy(e,g.metadata,0,b.metadata,400*offset,400*count);this.submit(e);this.counters.teacherChunks++;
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
   if(scan){
    this.write(b.progress,0,Uint32Array.of(this.processed,Number(this.committed>0)));
    this.pass(e,"validate_meta_rows",Math.ceil(this.processed/64));this.counters.validatorDispatches++;
    this.pass(e,"scan",1);
   }
   this.copy(e,b.progress,0,b.progressMap,0,PROGRESS_WORDS*4);this.submit(e);
   const bytes=await this.map(wait,check,b.progressMap,PROGRESS_WORDS*4);this.counters.progressPackets++;this.counters.progressBytes+=bytes.byteLength;
   const p=new Uint32Array(bytes),f=new Float32Array(bytes);
   const r={processed:p[0],active:p[8],validation:p[9],unchanged:p[10]===1,error:p[11],initial:p[12],descent:p[13],initialVjp:p[14],finalVjp:p[15],batches:p[16],updates:this.committed,clock:this.clock,loss:f[17],noProposal:p[18],terminal:p[19],unguarded:p[20],resolved:p[21],unresolved:p[22],disagreement:p[23]};
   if(r.error===8){
    requireThat(scan&&r.processed===this.processed&&r.unresolved>0&&r.noProposal+r.terminal+r.unguarded+r.resolved+r.unresolved===r.processed&&r.disagreement<=r.resolved&&r.initialVjp===r.terminal+r.unguarded+r.resolved&&r.finalVjp===r.initialVjp&&r.active<=N&&r.validation<=V&&r.batches===this.batches&&p[10]<=1&&Number.isFinite(r.loss),"invalid_readback");
    throw new RVSPUncertain();
   }
   requireThat(r.error===0&&r.processed===this.processed&&r.active<=N&&r.validation<=V&&p[10]<=1&&r.batches===this.batches&&Number.isFinite(r.loss)&&r.noProposal+r.terminal+r.unguarded+r.resolved===r.processed&&r.unresolved===0&&r.disagreement<=r.resolved&&r.initialVjp===r.terminal+r.unguarded+r.resolved&&r.finalVjp===r.initialVjp,"invalid_readback");
   this.active=r.active;return r;
  });
 }
 setPermutation(indices:number[]){
  this.check();requireThat(this.processed===S&&indices.length===this.active&&indices.every(x=>Number.isSafeInteger(x)&&x>=0&&x<this.active)&&new Set(indices).size===indices.length);
  this.write(this.buffers.perm,0,Uint32Array.from(indices));
 }
 async minibatch(start:number,count:number){
  this.check();requireThat(Number.isSafeInteger(start)&&start===this.batches*B&&Number.isSafeInteger(count)&&count===Math.min(B,this.active-start)&&count>0&&this.clock<this.updatesLimit*Math.ceil(N/B));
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
   return {parameters,moments,variances,scores,mask,clock,bytes:new Uint8Array(bytes)};
  });
 }
 /** Call only after F1 confirms a complete checkpoint. */
 async retainTeacher(){
  this.check();requireThat(this.processed===S&&this.batches===Math.ceil(this.active/B));
  await this.kernel.trainingOperation(this.signal,this.timeoutMs,async(_wait,check)=>{check();const b=this.buffers,e=this.device.createCommandEncoder();this.copy(e,b.current,0,b.previous,0,28*S*4);this.submit(e);this.counters.teacherRetentions++;this.committed++;});
 }
 // RVA05_COMPOSE_LEASE_METHOD_BEGIN
 /** One-shot lease of the fresh final teacher. The enclosing source operation stays
  * busy until the consumer has finalized or failed; the lease expires on return.
  * No teacher computation, source mutation or additional scan is performed. */
 async withFinalTeacherBuffers(p:Progress,consume:(lease:FinalTeacherLease)=>Promise<void>):Promise<void>{
  this.check();requireThat(!this.finalLeaseConsumed&&this.initialized&&this.graphNodes===90&&this.updatesLimit===40
   &&this.committed===40&&this.clock===960&&this.processed===N&&this.active===1534&&this.batches===0
   &&p.processed===N&&p.active===1534&&p.validation===0&&p.batches===0&&p.updates===40&&p.clock===960
   &&p.error===0&&p.initial===7680&&p.descent===3102&&p.initialVjp===1534&&p.finalVjp===1534&&p.noProposal===2&&p.unresolved===0&&p.disagreement===0
   &&typeof consume==="function");
  this.finalLeaseConsumed=true;
  await this.kernel.trainingOperation(this.signal,75000,async(wait,check)=>{
   check();const b=this.buffers,g=this.kernel.trainingBuffers();let alive=true;
   const checkLease=()=>{requireThat(alive,"closed");check();this.check();};
   const waitLease=<T>(pending:Promise<T>)=>{checkLease();return wait(pending);};
   const lease=Object.freeze({device:this.device,split:b.split,current:b.current,active:b.active,network:b.network,model:g.model,metadata:b.metadata,
    progress:Object.freeze({...p}),signal:this.signal,check:checkLease,wait:waitLease});
   try{await wait(consume(lease));checkLease();}finally{alive=false;}
  });
 }
 // RVA05_COMPOSE_LEASE_METHOD_END
 /** R80 exclusively locks the completed source at the enclosing session. The
  * original per-native-operation limits remain; this passive lease has finite
  * total and per-await deadline, cancellation and actual device-loss race. */
 async withFinalTeacherR80(p:Progress,seed:number,consume:(lease:FinalTeacherLease)=>Promise<void>):Promise<void>{
  this.check();const [a,descent]=r80Roster(seed);
  requireThat(!this.finalLeaseConsumed&&this.initialized&&this.graphNodes===90&&this.updatesLimit===40&&this.committed===40&&this.clock===960&&this.processed===N&&this.active===a&&this.batches===0
   &&p.processed===N&&p.active===a&&p.validation===0&&p.batches===0&&p.updates===40&&p.clock===960&&p.error===0&&p.initial===7680&&p.descent===descent&&p.initialVjp===a&&p.finalVjp===a&&p.noProposal===N-a&&p.unresolved===0&&p.disagreement===0&&typeof consume==="function");
  this.finalLeaseConsumed=true;const b=this.buffers,g=this.kernel.trainingBuffers(),deadline=performance.now()+R80_TOTAL_MS;
  let alive=true,stopped:Reason|undefined,stop!:(reason:Reason)=>void;const interrupted=new Promise<never>((_,reject)=>{stop=reason=>{if(alive&&!stopped){stopped=reason;reject(new RVIError(reason));}};});
  const cancel=()=>stop("cancelled");this.signal?.addEventListener("abort",cancel,{once:true});
  const lost=()=>{if(alive)stop("device_lost");};void this.device.lost.then(lost,lost);
  const total=setTimeout(()=>stop("timeout"),R80_TOTAL_MS);
  const check=()=>{requireThat(alive,"closed");if(stopped)throw new RVIError(stopped);this.check();requireThat(performance.now()<deadline,"timeout");};
  const wait=<T>(pending:Promise<T>):Promise<T>=>{check();const timer=setTimeout(()=>stop("timeout"),Math.min(75000,Math.max(1,deadline-performance.now())));return Promise.race([pending,interrupted]).finally(()=>clearTimeout(timer));};
  const lease=Object.freeze({device:this.device,split:b.split,current:b.current,active:b.active,network:b.network,model:g.model,metadata:b.metadata,progress:Object.freeze({...p}),r80Seed:seed,signal:this.signal,check,wait});
  try{await Promise.race([consume(lease),interrupted]);check();}finally{alive=false;clearTimeout(total);this.signal?.removeEventListener("abort",cancel);}
 }

 /** RB shares the existing one-shot final lease lifecycle, not its R80 capability. */
 async withFinalTeacherRB(p:Progress,seed:number,consume:(lease:FinalTeacherRBLease)=>Promise<void>):Promise<void>{
  requireThat([0,9].includes(seed)&&typeof consume==="function");
  await this.withFinalTeacherR80(p,seed,async l=>{
   l.check();const g=this.kernel.actorScoreResources(RB_SCORE_CAPABILITY);
   const lease=Object.freeze({device:l.device,split:l.split,current:l.current,active:l.active,network:l.network,model:l.model,metadata:l.metadata,
    progress:l.progress,signal:l.signal,check:l.check,wait:l.wait,rbSeed:seed,graphNodes:90 as const,physics:g.physics,vjp:g.vjp});
   await consume(lease);l.check();
  });
 }
 /** Bounded diagnostic readback at confirmed checkpoint/final boundary; no training reads. */
 async teacherSnapshot(count:number):Promise<BoundaryTeacher>{
  this.check();requireThat(count===this.processed&&(count===N||count===S)&&this.initialized);
  const rows=new Float32Array(count*24),telemetry=new Float32Array(count*4),metadata=new Float32Array(count*100),witness=new Uint32Array(count*9),g=this.kernel.trainingBuffers(),b=this.buffers;
  for(let offset=0;offset<count;offset+=C){const n=Math.min(C,count-offset);
   const all=await this.kernel.trainingOperation(this.signal,this.timeoutMs,async(wait,check)=>{
    check();const e=this.device.createCommandEncoder();
    this.copy(e,b.current,offset*96,g.staging,0,n*96);this.copy(e,b.current,(24*S+4*offset)*4,g.staging,n*96,n*16);
    this.copy(e,b.metadata,400*offset,g.staging,112*n,400*n);this.submit(e);const bytes=await this.map(wait,check,g.staging,512*n);this.counters.diagnosticReads++;this.counters.diagnosticBytes+=bytes.byteLength;return new Float32Array(bytes);
   });
   rows.set(all.subarray(0,24*n),offset*24);telemetry.set(all.subarray(24*n,28*n),offset*4);metadata.set(all.subarray(28*n),offset*100);
   const lanes=await this.kernel.trainingOperation(this.signal,this.timeoutMs,async(wait,check)=>{
    check();const e=this.device.createCommandEncoder();this.copy(e,b.witness,offset*36,g.staging,0,n*36);this.submit(e);const bytes=await this.map(wait,check,g.staging,n*36);this.counters.witnessDiagnosticReads++;this.counters.witnessDiagnosticBytes+=bytes.byteLength;return new Uint32Array(bytes);
   });
   witness.set(lanes,offset*9);
  }
  requireThat(rows.every(Number.isFinite)&&telemetry.every(Number.isFinite)&&metadata.every(Number.isFinite),"invalid_readback");
  return {rows,telemetry,metadata,witness};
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
