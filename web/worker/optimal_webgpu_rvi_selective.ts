/** P03 private selective sign recovery. Original RVI03 and route remain unchanged. */
import {prepare, RVIError, GREEDY_STAGES, type Model, type Device, type Buffer, type Reason} from "./optimal_webgpu_rvi_kernel.ts";
export const CAPACITY=256,META_WORDS=100,TERMINAL_WORDS=128,GUARD=1e-4;
export class RVSPUncertain extends Error{readonly reason="numerically_uncertain";constructor(){super("numerically_uncertain");}}
const requireThat=(v:unknown,reason:Reason="unsupported_profile")=>{if(!v)throw new RVIError(reason);};
const finite=(v:number)=>Number.isFinite(v)&&Number.isFinite(Math.fround(v));
const DS_SOURCE=`struct DS { hi:f32, lo:f32, }
fn ds_zero()->DS{return DS(0.,0.);}
fn ds_norm(a:f32,b:f32)->DS{
 let s=a+b;let z=s-a;let e=(a-(s-z))+(b-z);return DS(s,e);
}
fn ds_add(a:DS,b:DS)->DS{
 let s=ds_norm(a.hi,b.hi);
 return ds_norm(s.hi,s.lo+(a.lo+b.lo));
}
fn ds_neg(a:DS)->DS{return DS(-a.hi,-a.lo);}
fn ds_sub(a:DS,b:DS)->DS{return ds_add(a,ds_neg(b));}
fn ds_split(a:f32)->DS{
 let c=4097.*a;let h=c-(c-a);return DS(h,a-h);
}
fn ds_prod(a:f32,b:f32)->DS{
 let p=a*b;let x=ds_split(a);let y=ds_split(b);
 let e=(((x.hi*y.hi-p)+x.hi*y.lo)+x.lo*y.hi)+x.lo*y.lo;
 return DS(p,e);
}
fn ds_mul(a:DS,b:DS)->DS{
 let p=ds_prod(a.hi,b.hi);
 let e=p.lo+(a.hi*b.lo+a.lo*b.hi);
 return ds_norm(p.hi,e);
}
fn ds_div(a:DS,b:DS)->DS{
 // Constant or qualified nonzero normalization denominators only.
 let q=a.hi/b.hi;
 let r=ds_sub(a,ds_mul(b,DS(q,0.)));
 let q2=(r.hi+r.lo)/b.hi;
 return ds_norm(q,q2);
}
fn ds_finite(a:DS)->bool{return finite(a.hi)&&finite(a.lo);}
fn ds_non_subnormal(v:f32)->bool{
 let bits=bitcast<u32>(v)&0x7fffffffu;return bits==0u||bits>=0x00800000u;
}
fn ds_qualified(a:DS)->bool{
 return ds_finite(a)&&ds_non_subnormal(a.hi)&&ds_non_subnormal(a.lo)&&abs(a.hi)<=4096.&&abs(a.lo)<=4096.;
}
fn ds_sign(a:DS)->i32{
 // For normalized nonzero expansion; no certificate of original real sign by itself.
 if(a.hi>0.){return 1;}if(a.hi<0.){return -1;}
 if(a.lo>0.){return 1;}if(a.lo<0.){return -1;}return 0;
}
fn ds_abs(a:DS)->DS{return select_ds(a,ds_neg(a),ds_sign(a)<0);}
fn select_ds(a:DS,b:DS,c:bool)->DS{return DS(select(a.hi,b.hi,c),select(a.lo,b.lo,c));}
fn ds_le_one(a:DS)->bool{
 let t=ds_abs(a);return t.hi<1.||(t.hi==1.&&t.lo<=0.);
}
fn ds_resolved_nonzero(a:DS)->bool{
 // Conservative comparison against prereg empirical threshold: CPU high precision oracle
 // and actual native errors still independently required. No formal bound claimed.
 let t=ds_abs(a);let e=ds_sub(t,DS(9.999999717180685e-10,2.8281930491731106e-17));return ds_sign(e)>0;
}
fn sin_coefficient(i:u32)->DS{let a=array<DS,9>(DS(1.0,0.0),DS(-0.1666666716337204,4.967053879312289e-9),DS(0.008333333767950535,-4.34617203337595e-10),DS(-0.00019841270113829523,2.725596874933456e-12),DS(0.0000027557318844628753,3.793571224297229e-14),DS(-2.5052107943679403e-8,-4.4176230446483665e-16),DS(1.6059044372074283e-10,-5.352526511562726e-18),DS(-7.647163609812713e-13,-1.2200710471178288e-20),DS(2.8114573589663704e-15,-1.0462084739763658e-22));return a[i];}
fn ds_sin(a:DS)->DS{
 // Caller must refuse abs(a)>1. Coefficients generated prospectively by host rational
 // reciprocal factorial split at degree17: DS pairs inserted in actual source, exact
 // Taylor remainder <= 1/19!, separate evaluation roundoff measured by native gate.
 // Use odd Horner: a * (1 + a^2*(-1/3! + ... +(a^2)^7*(1/17!))).
 
 let t=ds_mul(a,a);var p=sin_coefficient(8u);
 for(var j=8u;j>0u;j--){p=ds_add(sin_coefficient(j-1u),ds_mul(t,p));}
 return ds_mul(a,p);
}
`;
function replaceOnce(s:string,from:string,to:string){requireThat(s.split(from).length===2);return s.replace(from,to);}
function forwardDS(model:Model){
 const K=model.ir.nodes.length, P=K+46;
 const nodes=model.ir.nodes.map((a,i)=>{
  const x=`v[${a.a}u]`,y=`v[${a.b}u]`;
  const expr:Record<number,string>={0:`physical_pair(${i}u)`,1:a.a<6?`x[${a.a}u]`:`u[${a.a-6}u]`,2:x,3:`ds_neg(${x})`,4:`ds_add(${x},${y})`,5:`ds_sub(${x},${y})`,6:`ds_mul(${x},${y})`,7:`ds_div(${x},${y})`,9:`ds_sin(${x})`};
  const guard=a.opcode===9?`if(!ds_le_one(${x})){return DSFlow(zero_ds_state(),false);}`:a.opcode===7?`if(ds_sign(${y})==0){return DSFlow(zero_ds_state(),false);}`:"";
  return `${guard}v[${i}u]=${expr[a.opcode]};if(!ds_qualified(v[${i}u])){return DSFlow(zero_ds_state(),false);}`;
 }).join("\n");
 const w0=K+43,b0=w0+84,w1=b0+14,b1=w1+196;
 return `
@group(0) @binding(4) var<storage,read> physics:array<f32>;
@group(0) @binding(5) var<storage,read_write> guard_meta:array<f32>;
${DS_SOURCE}
alias DSState=array<DS,6>;alias DSAction=array<DS,2>;alias DSTape=array<DS,${K}>;
struct DSFlow{value:DSState,ok:bool,}
struct DSHidden{h:array<DS,14>,k:array<DS,14>,hm:u32,km:u32,ok:bool,}
fn physical_pair(i:u32)->DS{return DS(physics[i],physics[${P}u+i]);}
fn zero_ds_state()->DSState{var x:DSState;return x;}
fn ds_flow(x:DSState,u:DSAction)->DSFlow{var v:DSTape;${nodes}
 return DSFlow(DSState(${model.ir.outputs.map(i=>`v[${i}u]`).join(",")}),true);}
fn ds_state_inside(x:DSState)->bool{for(var i=0u;i<6u;i++){if(!ds_qualified(x[i])||ds_sign(ds_sub(x[i],physical_pair(${K}u+i)))<0||ds_sign(ds_sub(x[i],physical_pair(${K+6}u+i)))>0){return false;}}return true;}
fn ds_target(x:DSState)->bool{for(var i=0u;i<6u;i++){if(ds_sign(ds_sub(x[i],physical_pair(${K+12}u+i)))<0||ds_sign(ds_sub(x[i],physical_pair(${K+18}u+i)))>0){return false;}}return true;}
fn ds_plus(x:DSState,k:DSState,h:DS)->DSState{var y:DSState;for(var i=0u;i<6u;i++){y[i]=ds_add(x[i],ds_mul(h,k[i]));}return y;}
fn ds_hidden(x:State,u:Action)->DSHidden{
 var h:array<DS,14>;var k:array<DS,14>;var hx:DSState;var hu:DSAction;
 var hm=0u;var km=0u;
 for(var i=0u;i<6u;i++){hx[i]=DS(x[i],0.);}
 for(var i=0u;i<2u;i++){hu[i]=DS(u[i],0.);if(ds_sign(ds_sub(hu[i],physical_pair(${K+36}u+i)))<0||ds_sign(ds_sub(hu[i],physical_pair(${K+38}u+i)))>0){return DSHidden(h,k,0u,0u,false);}}
 if(!ds_state_inside(hx)||ds_target(hx)){return DSHidden(h,k,0u,0u,false);}
 let dt=physical_pair(${K+42}u);let halfstep=ds_mul(dt,physical_pair(${K+43}u));let sixth=physical_pair(${K+45}u);let third=physical_pair(${K+44}u);
 let a=ds_flow(hx,hu);if(!a.ok){return DSHidden(h,k,0u,0u,false);}
 let z2=ds_plus(hx,a.value,halfstep);if(!ds_state_inside(z2)){return DSHidden(h,k,0u,0u,false);}
 let b=ds_flow(z2,hu);if(!b.ok){return DSHidden(h,k,0u,0u,false);}
 let z3=ds_plus(hx,b.value,halfstep);if(!ds_state_inside(z3)){return DSHidden(h,k,0u,0u,false);}
 let c=ds_flow(z3,hu);if(!c.ok){return DSHidden(h,k,0u,0u,false);}
 let z4=ds_plus(hx,c.value,dt);if(!ds_state_inside(z4)){return DSHidden(h,k,0u,0u,false);}
 let d=ds_flow(z4,hu);if(!d.ok){return DSHidden(h,k,0u,0u,false);}
 var y:DSState;var z:DSState;
 for(var i=0u;i<6u;i++){let q=ds_add(ds_add(ds_add(ds_mul(a.value[i],sixth),ds_mul(b.value[i],third)),ds_mul(c.value[i],third)),ds_mul(d.value[i],sixth));y[i]=ds_add(hx[i],ds_mul(dt,q));let sc=physical_pair(${K+30}u+i);if(ds_sign(sc)<=0){return DSHidden(h,k,0u,0u,false);}z[i]=ds_div(ds_sub(y[i],physical_pair(${K+24}u+i)),sc);if(!ds_qualified(z[i])){return DSHidden(h,k,0u,0u,false);}}
 if(!ds_state_inside(y)||ds_target(y)){return DSHidden(h,k,0u,0u,false);}
 for(var j=0u;j<14u;j++){var v=DS(model[${b0}u+j],0.);var proved_zero=ds_sign(v)==0;
  for(var i=0u;i<6u;i++){let w=model[${w0}u+i*14u+j];proved_zero=proved_zero&&w==0.;v=ds_add(v,ds_mul(z[i],DS(w,0.)));}
  h[j]=v;if(!ds_qualified(v)||(!ds_resolved_nonzero(v)&&!proved_zero)){return DSHidden(h,k,0u,0u,false);}
  if(ds_sign(v)>0){hm|=1u<<j;}
 }
 for(var j=0u;j<14u;j++){var v=DS(model[${b1}u+j],0.);var proved_zero=ds_sign(v)==0;
  for(var i=0u;i<14u;i++){let w=model[${w1}u+i*14u+j];let a=select_ds(ds_zero(),h[i],(hm&(1u<<i))!=0u);proved_zero=proved_zero&&(w==0.||(hm&(1u<<i))==0u);v=ds_add(v,ds_mul(a,DS(w,0.)));}
  k[j]=v;if(!ds_qualified(v)||(!ds_resolved_nonzero(v)&&!proved_zero)){return DSHidden(h,k,0u,0u,false);}
  if(ds_sign(v)>0){km|=1u<<j;}
 }
 return DSHidden(h,k,hm,km,true);
}
`;
}
export function prepareSelective(model:Model,nominal:number[],physics:Float32Array){
 const stock=prepare(model,nominal),K=model.ir.nodes.length;
 requireThat(physics instanceof Float32Array&&physics.length===2*(K+46)&&physics.every(Number.isFinite));
 let v=stock.modules.vjp;
 // Insert additional bindings/helper immediately before eval_candidate, leaving stock score/reduce byte-identical.
 const anchor="fn eval_candidate(x:State,u:Action,gradient:bool)->EvalResult{";
 v=replaceOnce(v,anchor,forwardDS(model)+"fn eval_candidate(x:State,u:Action,gradient:bool,selective:bool,row:u32)->EvalResult{");
 const start=v.indexOf(" if(gradient&&!terminal){"),end=v.indexOf(" return EvalResult(value,true,terminal,true,y,dx,du,dm,tm,kink);",start);
 requireThat(start>=0&&end>start);
 const stockBack=v.slice(start,end);
 const patchedBack=stockBack.replace("k[j]>0.","(rec.km&(1u<<j))!=0u").replace("h[i]>0.","(rec.hm&(1u<<i))!=0u");
 requireThat(patchedBack!==stockBack);
 const meta=`
 if(selective){
  let o=row*100u;var hm=0u;var km=0u;
  for(var j=0u;j<14u;j++){guard_meta[o+13u+j]=h[j];guard_meta[o+27u+j]=k[j];if(h[j]>0.){hm|=1u<<j;}if(k[j]>0.){km|=1u<<j;}}
  guard_meta[o]=select(2.,1.,terminal);guard_meta[o+1u]=kink;guard_meta[o+2u]=value;guard_meta[o+3u]=u[0];guard_meta[o+4u]=u[1];
  guard_meta[o+5u]=du[0];guard_meta[o+6u]=du[1];guard_meta[o+7u]=du[0];guard_meta[o+8u]=du[1];
  guard_meta[o+9u]=f32(hm);guard_meta[o+10u]=f32(km);guard_meta[o+11u]=f32(hm);guard_meta[o+12u]=f32(km);
  if(!terminal&&kink<=0.0001){
   let rec=ds_hidden(x,u);
   if(!rec.ok){guard_meta[o]=4.;return bad(x,true,dm,tm);}
   guard_meta[o]=3.;guard_meta[o+11u]=f32(rec.hm);guard_meta[o+12u]=f32(rec.km);
   for(var j=0u;j<14u;j++){guard_meta[o+41u+j]=rec.h[j].hi;guard_meta[o+55u+j]=rec.k[j].hi;guard_meta[o+69u+j]=rec.h[j].lo;guard_meta[o+83u+j]=rec.k[j].lo;}
   ${patchedBack}
   guard_meta[o+7u]=du[0];guard_meta[o+8u]=du[1];
  }
 }
`;
 v=v.slice(0,end)+meta+v.slice(end);
 v=replaceOnce(v,"eval_candidate(x,u,true),u,false)","eval_candidate(x,u,true,false,row),u,false)");
 const target="let initial=status==1.;let winner=u32(scratch[p+select(44u,40u,initial)]);let u=lane_action(row,winner);let r=eval_candidate(x,u,true);";
 v=replaceOnce(v,target,"let initial=status==1.;if(initial){for(var j=0u;j<100u;j++){guard_meta[row*100u+j]=0.;}guard_meta[row*100u]=5.;}let winner=u32(scratch[p+select(44u,40u,initial)]);let u=lane_action(row,winner);let r=eval_candidate(x,u,true,initial,row);");
 v=replaceOnce(v,"if(status==0.){store(row,bad(x,true,0.,0.),nominal_action(),false);return;}","if(status==0.){for(var j=0u;j<100u;j++){guard_meta[row*100u+j]=0.;}store(row,bad(x,true,0.,0.),nominal_action(),false);return;}");
 return {stock,physics:physics.slice(),modules:{...stock.modules,vjp:v},graph:K};
}
export type SelectivePrepared=ReturnType<typeof prepareSelective>;

export interface SelectiveResult{rows:Float32Array;telemetry:Float32Array;metadata:Float32Array}
export function validateSelectiveResult(output:Float32Array,telemetry:Float32Array,metadata:Float32Array,input:Float32Array,lower:number[],upper:number[],nominal:number[]){
 const n=input[0],stats={resolved:0,unresolved:0,unguarded:0,terminal:0,noProposal:0,telemetry:[0,0,0,0]};
 const good=(ok:unknown)=>requireThat(ok,"invalid_readback");
 good(Number.isSafeInteger(n)&&n>0&&n<=CAPACITY&&input.length===1+6*n&&output.length===24*n&&telemetry.length===4*n&&metadata.length===100*n&&output.every(Number.isFinite)&&telemetry.every(Number.isFinite)&&metadata.every(Number.isFinite));
 const zero=(a:Float32Array)=>a.every(v=>v===0);
 const mask=(a:Float32Array)=>a.reduce((m,v,j)=>m+(v>0?2**j:0),0);
 for(let i=0;i<n;i++){
  const q=output.subarray(24*i,24*(i+1)),m=metadata.subarray(100*i,100*(i+1)),t=telemetry.subarray(4*i,4*(i+1)),st=m[0];
  good(Number.isInteger(st)&&st>=0&&st<=4&&zero(m.subarray(97,100)));
  good(t[0]>=1&&t[0]<=5&&Number.isInteger(t[0])&&t[1]>=0&&t[1]<=3&&Number.isInteger(t[1])&&[0,1].includes(t[2])&&[0,1].includes(t[3]));
  t.forEach((v,j)=>stats.telemetry[j]+=v);
  if(st===4){stats.unresolved++;good(q[23]===1&&t[2]===1&&t[3]===0);continue;}
  const valid=q[1]===1,terminal=q[2]===1;
  good([1,2,3,23].every(j=>q[j]===0||q[j]===1)&&q[23]===0&&q[0]>=0&&q[0]<=1&&(!valid||q[3]===1)&&(!terminal||valid));
  good([0,1].every(j=>q[21+j]>=lower[j]&&q[21+j]<=upper[j]&&(valid||q[21+j]===nominal[j]))&&(!terminal||zero(q.subarray(10,18))));
  if(!valid){stats.noProposal++;good(st===0&&zero(m)&&q[0]===1&&!terminal&&zero(q.subarray(10,18))&&q.subarray(4,10).every((v,j)=>v===input[1+6*i+j])&&t[1]===0&&t[2]===0&&t[3]===0);continue;}
  good(st!==0&&t[2]===1&&t[3]===1&&m[2]>=0&&m[2]<=1&&[0,1].every(j=>m[3+j]>=lower[j]&&m[3+j]<=upper[j])&&m[1]===Math.min(...m.subarray(13,41).map(Math.abs)));
  good(m[9]===mask(m.subarray(13,27))&&m[10]===mask(m.subarray(27,41))&&[11,12].every(j=>Number.isInteger(m[j])&&m[j]>=0&&m[j]<16384));
  if(st===1){stats.terminal++;good(terminal&&zero(m.subarray(5,9))&&t[1]===0&&zero(q.subarray(10,18)));}
  if(st===2){stats.unguarded++;good(m[1]>Math.fround(GUARD));}
  if(st===3){stats.resolved++;good(m[1]<=Math.fround(GUARD));const h=Array.from({length:28},(_,j)=>m[41+j]+m[69+j]);good(m[11]===h.slice(0,14).reduce((a,v,j)=>a+(v>0?2**j:0),0)&&m[12]===h.slice(14).reduce((a,v,j)=>a+(v>0?2**j:0),0));}
  else good(zero(m.subarray(41,97))&&m[9]===m[11]&&m[10]===m[12]&&m[5]===m[7]&&m[6]===m[8]);
 }
 return stats;
}
export class SelectiveResident {
 readonly allocatedBytes:number; readonly maxRows:number;
 readonly counters:Record<string,number>={modelUploads:0,dispatches:0,readbacks:0,submits:0,copies:0,uploadBytes:0,downloadBytes:0,allocatedBytes:0,pipelineCreates:0,physicsUploads:0,guarded:0,resolved:0,unguarded:0,terminal:0,noProposal:0,unresolved:0,greedyCalls:0,greedyInitialScored:0,greedyDescentScored:0,greedyInitialVjps:0,greedyFinalVjps:0,score_initialDispatches:0,reduce_initialDispatches:0,vjp_initialDispatches:0,score_descentDispatches:0,reduce_finalDispatches:0,vjp_finalDispatches:0,all_vjpDispatches:0,score_initialLanes:0,score_descentLanes:0,all_vjpLanes:0};
 readonly diagnostic={stage:'buffers',compilation:{error:0,warning:0,info:0}};
 private readonly device:Device; private readonly buffers:Buffer[]=[]; private readonly modules:SelectivePrepared['modules']; private actionLower:number[];private actionUpper:number[];private nominal:number[];
 private readonly pipelines:Record<string,unknown>={};private bind:unknown; private closed=false;private initialized=false;private busy=false;private lost=false;private stopPending:((reason:Reason)=>void)|undefined;
 constructor(device:Device,p:SelectivePrepared,capBytes=64*1024**2){
  const C=CAPACITY,K=p.graph,modelBytes=p.stock.buffer.byteLength,physicsBytes=p.physics.byteLength;
  const sizes=[[4+32*C,136],[modelBytes,136],[112*C,132],[512*C,9],[180*C,128],[physicsBytes,136],[400*C,132]];
  const bytes=sizes.reduce((n,s)=>n+s[0],0),E=physicsBytes+800*C,L=4*(K+128)*8*C;
  requireThat(Number.isSafeInteger(capBytes)&&capBytes>=bytes+2*(E+L),"resource_limit");
  const l=device.limits;requireThat(Number.isSafeInteger(l.maxStorageBuffersPerShaderStage)&&l.maxStorageBuffersPerShaderStage>=6&&l.maxComputeInvocationsPerWorkgroup>=64&&l.maxComputeWorkgroupSizeX>=64&&l.maxComputeWorkgroupsPerDimension>=5&&sizes.every(([n,u])=>n<=l.maxBufferSize&&(u===9||n<=l.maxStorageBufferBindingSize)),"resource_limit");
  this.device=device;this.maxRows=C;this.allocatedBytes=bytes;this.counters.allocatedBytes=bytes;this.modules={...p.modules};this.actionLower=p.stock.actionLower.slice();this.actionUpper=p.stock.actionUpper.slice();this.nominal=p.stock.nominal.slice();
  try{for(const [size,usage] of sizes)this.buffers.push(device.createBuffer({size,usage}));
   device.queue.writeBuffer(this.buffers[1],0,p.stock.buffer);device.queue.writeBuffer(this.buffers[5],0,p.physics);this.counters.modelUploads=1;this.counters.physicsUploads=1;this.counters.uploadBytes=modelBytes+physicsBytes;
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
 async init(signal?:AbortSignal,timeoutMs=30000){
  if(this.initialized)throw new RVIError('unsupported_profile');
  await this.bounded(signal,timeoutMs,async(wait,check)=>{
   const modules:Record<string,ReturnType<Device['createShaderModule']>>={};
   for(const name of ['vjp','score','reduce'] as const){check();this.diagnostic.stage='shader_module_'+name;const m=this.device.createShaderModule({code:this.modules[name]});modules[name]=m;this.diagnostic.stage='compilation_info_'+name;
    const info=await wait(m.getCompilationInfo());check();
    for(const kind of ['error','warning','info'] as const)this.diagnostic.compilation[kind]+=info.messages.filter(x=>x.type===kind).length;
    if(info.messages.some(x=>x.type==='error'))throw new RVIError('compute_failed');
   }
   check();this.diagnostic.stage='bind_group';
   const layout=this.device.createBindGroupLayout({entries:['read-only-storage','read-only-storage','storage','storage','read-only-storage','storage'].map((type,binding)=>({binding,visibility:4,buffer:{type}}))});
   const pipelineLayout=this.device.createPipelineLayout({bindGroupLayouts:[layout]});
   this.bind=this.device.createBindGroup({layout,entries:[0,1,2,4,5,6].map((i,binding)=>({binding,resource:{buffer:this.buffers[i]}}))});
   for(const [name,moduleName] of [['score_lanes','score'],['reduce_initial','reduce'],['reduce_final','reduce'],['selected_vjp','vjp']]){check();this.diagnostic.stage='pipeline_'+name;const p=await wait(this.device.createComputePipelineAsync({layout:pipelineLayout,compute:{module:modules[moduleName],entryPoint:name}}));check();this.pipelines[name]=p;this.counters.pipelineCreates++;}
   check();this.initialized=true;this.diagnostic.stage='initialized';
  });
 }
 async run(rows:number[][],signal?:AbortSignal,timeoutMs=30000):Promise<SelectiveResult>{
  requireThat(this.initialized&&Array.isArray(rows)&&rows.length>=1&&rows.length<=CAPACITY&&rows.every(r=>Array.isArray(r)&&r.length===6&&r.every(finite)));
  if(timeoutMs>30000)throw new RVIError("timeout");
  const n=rows.length,input=new Float32Array(1+6*n);input[0]=n;rows.forEach((r,i)=>input.set(r,1+6*i));
  return this.bounded(signal,timeoutMs,async(wait,check)=>{
   const [a,,c,d,,,m]=this.buffers;let mapped=false;try{
    check();this.device.queue.writeBuffer(a,0,input);this.counters.uploadBytes+=input.byteLength;
    const e=this.device.createCommandEncoder(),x=Math.ceil(n/64);
    for(const stage of GREEDY_STAGES){const pass=e.beginComputePass();pass.setPipeline(this.pipelines[stage.name]);pass.setBindGroup(0,this.bind);pass.dispatchWorkgroups(x,stage.y);pass.end();}
    const base=112*n,size=512*n;e.copyBufferToBuffer(c,0,d,0,base);e.copyBufferToBuffer(m,0,d,base,400*n);this.counters.copies+=2;this.device.queue.submit([e.finish()]);this.counters.submits++;
    for(const stage of GREEDY_STAGES){this.counters.dispatches++;this.counters[stage.label+"Dispatches"]++;if(stage.name==="score_lanes")this.counters[stage.label+"Lanes"]+=x*64*stage.y;}
    const pending=d.mapAsync(1,0,size);
    try{await wait(pending);}catch(err){if(err instanceof RVIError)throw err;try{await wait(this.device.lost);}catch(loss){if(loss instanceof RVIError){if(loss.reason==="timeout")throw new RVIError("compute_failed");throw loss;}check();throw new RVIError("compute_failed");}throw new RVIError("device_lost");}
    mapped=true;check();const view=new Float32Array(d.getMappedRange(0,size));requireThat(view.length===128*n,"invalid_readback");
    const output=view.slice(0,24*n),telemetry=view.slice(24*n,28*n),metadata=view.slice(28*n);
    d.unmap();mapped=false;check();this.counters.readbacks++;this.counters.downloadBytes+=size;
    const status=validateSelectiveResult(output,telemetry,metadata,input,this.actionLower,this.actionUpper,this.nominal);
    this.counters.guarded+=status.resolved+status.unresolved;this.counters.resolved+=status.resolved;this.counters.unguarded+=status.unguarded;this.counters.terminal+=status.terminal;this.counters.noProposal+=status.noProposal;this.counters.unresolved+=status.unresolved;
    if(status.unresolved)throw new RVSPUncertain();
    this.counters.greedyCalls++;["greedyInitialScored","greedyDescentScored","greedyInitialVjps","greedyFinalVjps"].forEach((k,j)=>this.counters[k]+=status.telemetry[j]);
    return {rows:output,telemetry,metadata};
   }finally{if(mapped)try{d.unmap();}catch{/* destroyed */}}
  });
 }
 close(){if(this.closed)return;this.closed=true;this.stopPending?.(this.lost?'device_lost':'closed');for(const b of this.buffers)try{b.destroy();}catch{/* cleanup */}this.bind=undefined;for(const k of Object.keys(this.pipelines))delete this.pipelines[k];}
}

/** Isolated conformance lane; never invoked by selective teacher. */
export const ARITHMETIC_WORDS=30;
export const ARITHMETIC_SHADER=`
@group(0) @binding(0) var<storage,read> inputs:array<u32>;
@group(0) @binding(1) var<storage,read_write> outputs:array<f32>;
fn finite(v:f32)->bool{return (bitcast<u32>(v)&0x7f800000u)!=0x7f800000u;}
${DS_SOURCE}
@compute @workgroup_size(64) fn arithmetic(@builtin(global_invocation_id) id:vec3u){
 let i=id.x;if(i>=arrayLength(&outputs)/3u){return;}let p=30u*i;let q=3u*i;let op=bitcast<f32>(inputs[p]);var good=true;var z=ds_zero();
 for(var j=0u;j<30u;j++){let bits=inputs[p+j]&0x7fffffffu;let v=bitcast<f32>(inputs[p+j]);good=good&&(bits==0u||bits>=0x00800000u)&&bits<0x7f800000u&&abs(v)<=4096.;}
 if(good&&op==0.){z=DS(bitcast<f32>(inputs[p+29u]),0.);for(var j=0u;j<14u;j++){z=ds_add(z,ds_prod(bitcast<f32>(inputs[p+1u+j]),bitcast<f32>(inputs[p+15u+j])));good=good&&ds_qualified(z);}}
 else if(good&&op==1.){let a=DS(bitcast<f32>(inputs[p+1u]),bitcast<f32>(inputs[p+2u]));good=ds_le_one(a);if(good){z=ds_sin(a);}}
 else if(good&&(op==2.||op==3.||op==4.)){let a=DS(bitcast<f32>(inputs[p+1u]),bitcast<f32>(inputs[p+2u]));let b=DS(bitcast<f32>(inputs[p+3u]),bitcast<f32>(inputs[p+4u]));if(op==2.){z=ds_add(a,b);}else if(op==3.){z=ds_mul(a,b);}else{good=ds_sign(b)!=0&&abs(b.hi)>=0.000001;if(good){z=ds_div(a,b);}}}
 else{good=false;}
 good=good&&ds_qualified(z);
 outputs[q]=select(0.,z.hi,good);outputs[q+1u]=select(0.,z.lo,good);outputs[q+2u]=select(1.,0.,good);
}
`;
export async function runSelectiveArithmetic(device:Device,input:Float32Array,signal?:AbortSignal,timeoutMs=30000):Promise<Float32Array>{
 requireThat(input instanceof Float32Array&&input.length%30===0&&input.length>=30&&input.length<=300000,"resource_limit");
 requireThat(Number.isFinite(timeoutMs)&&timeoutMs>0&&timeoutMs<=30000,"timeout");
 const n=input.length/30,bytes=n*12,l=device.limits;
 requireThat(input.byteLength<=Math.min(l.maxBufferSize,l.maxStorageBufferBindingSize)&&bytes<=Math.min(l.maxBufferSize,l.maxStorageBufferBindingSize)&&l.maxStorageBuffersPerShaderStage>=2&&l.maxComputeInvocationsPerWorkgroup>=64&&l.maxComputeWorkgroupSizeX>=64&&l.maxComputeWorkgroupsPerDimension>=Math.ceil(n/64),"resource_limit");
 const buffers:Buffer[]=[];let mapped=false,stop!:(r:Reason)=>void,timer:ReturnType<typeof setTimeout>|undefined;
 const interrupted=new Promise<never>((_,reject)=>{stop=r=>reject(new RVIError(r));});
 const cancel=()=>stop("cancelled");signal?.addEventListener("abort",cancel,{once:true});
 const lost=device.lost.then(()=>{throw new RVIError("device_lost");},()=>{throw new RVIError("device_lost");});void lost.catch(()=>{});
 const wait=<T>(p:Promise<T>)=>Promise.race([p,interrupted,lost]);timer=setTimeout(()=>stop("timeout"),timeoutMs);
 try{
  if(signal?.aborted)throw new RVIError("cancelled");
  for(const [size,usage] of [[input.byteLength,136],[bytes,132],[bytes,9]])buffers.push(device.createBuffer({size,usage}));
  const [a,b,c]=buffers;device.queue.writeBuffer(a,0,input);
  const module=device.createShaderModule({code:ARITHMETIC_SHADER}),info=await wait(module.getCompilationInfo());
  if(info.messages.some(x=>x.type==="error"))throw new RVIError("compute_failed");
  const layout=device.createBindGroupLayout({entries:["read-only-storage","storage"].map((type,binding)=>({binding,visibility:4,buffer:{type}}))});
  const bind=device.createBindGroup({layout,entries:[a,b].map((buffer,binding)=>({binding,resource:{buffer}}))});
  const pipeline=await wait(device.createComputePipelineAsync({layout:device.createPipelineLayout({bindGroupLayouts:[layout]}),compute:{module,entryPoint:"arithmetic"}}));
  const enc=device.createCommandEncoder(),pass=enc.beginComputePass();pass.setPipeline(pipeline);pass.setBindGroup(0,bind);pass.dispatchWorkgroups(Math.ceil(n/64),1);pass.end();enc.copyBufferToBuffer(b,0,c,0,bytes);device.queue.submit([enc.finish()]);
  const pendingMap=c.mapAsync(1,0,bytes);try{await wait(pendingMap);}catch(err){if(err instanceof RVIError)throw err;try{await wait(device.lost);}catch(loss){if(loss instanceof RVIError){if(loss.reason==="timeout")throw new RVIError("compute_failed");throw loss;}throw new RVIError("device_lost");}throw new RVIError("device_lost");}mapped=true;if(signal?.aborted)throw new RVIError("cancelled");
  const result=new Float32Array(c.getMappedRange(0,bytes)).slice();
  requireThat(result.length===3*n&&result.every(Number.isFinite)&&Array.from({length:n},(_,i)=>[0,1].includes(result[3*i+2])&&(result[3*i+2]===0||result[3*i]===0&&result[3*i+1]===0)).every(Boolean),"invalid_readback");
  return result;
 }catch(e){throw e instanceof RVIError?e:new RVIError("compute_failed");}
 finally{clearTimeout(timer);signal?.removeEventListener("abort",cancel);if(mapped)try{buffers[2].unmap();}catch{/* loss */}for(const b of buffers)try{b.destroy();}catch{/* loss */}}
}
