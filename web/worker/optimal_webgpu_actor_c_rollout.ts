/** RVC03 private detached C visitation. Borrowed buffers; no critic, score,
 * parameter gradient, Adam, CPU sampling, upload, map or submit. Only the
 * caller owns the device and the epoch transaction. */
import {RVIError,type Buffer,type Device,type Encoder,type Reason} from "./optimal_webgpu_rvi_kernel.ts";
import {prepareActorRShaders,ACTOR_R_PARAMS as P} from "./optimal_webgpu_actor_r.ts";
import {ACTOR_C_TANH_WGSL} from "./optimal_webgpu_actor_c_tanh.ts";

const B=64,H=16,W=21,MAX=B*H,PROGRESS=56,STORAGE=128;
export const C_ROLLOUT_LAYOUT=Object.freeze({
 batch:B,horizon:H,visitWords:W,maxVisits:MAX,controlWords:B+4,progressWords:PROGRESS,
 // Fixed origin-major slots (origin*16+t); 14..17 are u32 bits.
 state:0,successor:6,action:12,origin:14,step:15,stop:16,flags:17,domainMargin:18,targetMargin:19,kink:20,
 total:B,chunk:B+1,loss:B+2,reserved:B+3,
 stopCodes:Object.freeze({continue:0,originTarget:1,invalid:2,terminal:3,horizon:4}),
 flagBits:Object.freeze({valid:1,terminal:2})
});
const ensure=(ok:unknown,reason:Reason="unsupported_profile"):void=>{if(!ok)throw new RVIError(reason);};
const countOK=(n:number)=>Number.isSafeInteger(n)&&n>=1&&n<=B;
const rowsOK=(n:number)=>countOK(n)||n===1534||n===1535;
type SizedBuffer=Buffer&{readonly size:number;readonly usage:number};
export type ActorCRolloutResources=Readonly<{
 graphNodes:number;rows:number;vjp:string;
 origins:Buffer;permutation:Buffer;network:Buffer;physics:Buffer;
 progress:Buffer;rollout:Buffer;rolloutControl:Buffer;
}>;
export type ActorCRolloutOptions=Readonly<{maxBytes?:number;signal?:AbortSignal;timeoutMs?:number;check?:()=>void}>;
export function actorCRolloutReservation(graphNodes:number,rows:number){
 ensure(Number.isSafeInteger(graphNodes)&&graphNodes>=1&&graphNodes<=256&&rowsOK(rows));
 const resources=Object.freeze([
  Object.freeze({name:"origins" as const,binding:0,size:36*rows,access:"read-only-storage"}),
  Object.freeze({name:"permutation" as const,binding:1,size:4*rows,access:"read-only-storage"}),
  Object.freeze({name:"network" as const,binding:2,size:12*P,access:"read-only-storage"}),
  Object.freeze({name:"physics" as const,binding:3,size:8*(graphNodes+46),access:"read-only-storage"}),
  Object.freeze({name:"progress" as const,binding:4,size:4*PROGRESS,access:"storage"}),
  Object.freeze({name:"rollout" as const,binding:5,size:4*W*MAX,access:"storage"}),
  Object.freeze({name:"rolloutControl" as const,binding:6,size:4*(B+4),access:"storage"})
 ]);
 return Object.freeze({resources,totalBytes:resources.reduce((n,r)=>n+r.size,0),newBytes:4*W*MAX+4*(B+4)});
}
function between(s:string,a:string,b:string){
 ensure(s.split(a).length===2&&s.split(b).length===2&&s.indexOf(a)<s.indexOf(b));return s.slice(s.indexOf(a),s.indexOf(b));
}
function replaceOnce(s:string,a:string,b:string){
 ensure(s.split(a).length===2);return s.replace(a,b);
}
/** Derive the stock physical graph and actor MLP, asserting every splice.
 * All physical words are read from the high half of the existing raw-physics
 * pair buffer. No weight, score or critic word of the source model is bound.
 * Actor normalization is evaluated for every visited physical state.
 */
export function prepareActorCRolloutShader(vjp:string,graphNodes:number,rows:number){
 actorCRolloutReservation(graphNodes,rows);
 ensure(typeof vjp==="string"&&vjp.split(`alias Tape=array<f32,${graphNodes}>;`).length===2);
 const types=between(vjp,"alias State=array<f32,6>;","struct EvalResult");
 const finite=between(vjp,"fn finite(x:f32)->bool","fn flow(");
 let flow=between(vjp,"fn flow(x:State,u:Action)->Flow{","fn vjp(");
 // F6's forward-only physical visitation continues its masked RK stages
 // solely to obtain margins even when the hold is already invalid. Preserve
 // graph expressions; nonfinite node values become zero and invalidate hold.
 flow=replaceOnce(flow,"var v:Tape;","var v:Tape;var ok=true;");
 const badNode=/if\(!finite\(v\[(\d+)u\]\)\)\{return Flow\(zero_state\(\),v,false\);\}/g;
 const matches=[...flow.matchAll(badNode)];ensure(matches.length===graphNodes&&matches.every((m,i)=>Number(m[1])===i));
 flow=flow.replace(badNode,(_s,i)=>`if(!finite(v[${i}u])){v[${i}u]=0.;ok=false;}`);
 flow=replaceOnce(flow,",v,true);}",",v,ok);}");
 const geometry=between(vjp,"fn state_finite(x:State)->bool","fn cot(");
 // F6 takes an uncapped coordinate minimum, replacing a nonfinite final
 // margin by zero. Preserve the stock coordinate expression and handle NaN
 // explicitly (WGSL min's treatment of nonfinite inputs is not an oracle).
 let safeMargin=between(geometry,"fn margin(","fn plus(");
 safeMargin=replaceOnce(safeMargin,"fn margin(","fn safe_margin(");
 safeMargin=replaceOnce(safeMargin,"var d=1e20;","var d=0.;var seen=false;");
 safeMargin=replaceOnce(safeMargin,"d=min(d,min(","if((bitcast<u32>(x[i])&0x7fffffffu)>0x7f800000u){return 0.;}let m=min(");
 safeMargin=replaceOnce(safeMargin,`/model[${graphNodes+30}u+i]);}return d;}`,`/model[${graphNodes+30}u+i];if((bitcast<u32>(m)&0x7fffffffu)>0x7f800000u){return 0.;}if(finite(m)){if(!seen){d=m;seen=true;}else{d=min(d,m);}}}return d;}`);

 const original=prepareActorRShaders(true).actor_forward_vjp;
 let actor=between(original," var x:array<f32,6>;"," var loss=0.;");
 actor=replaceOnce(actor,"x[i]=teacher[9u*row+i];",`x[i]=(state[i]-model[${graphNodes+24}u+i])/model[${graphNodes+30}u+i];`);
 const head=replaceOnce(between(original,"  var raw=net[336u+k];","let target_u=teacher"),"y[k]=tanh(raw);","y[k]=actor_c_tanh(raw);");
 // Keep the exact f32 scalar RK weighted endpoint from the accepted physics.
 const rk=between(vjp," var y:State;for(var i=0u;i<6u;i++){y[i]=x[i]+dt*(","\n dm=min(dm,margin(y,false));");
 const controls=`
@group(0) @binding(4) var<storage,read_write> pr:array<atomic<u32>>;
@group(0) @binding(6) var<storage,read_write> ctl:array<u32>;
fn count()->u32{let n=atomicLoad(&pr[0]);let offset=atomicLoad(&pr[1]);if(offset>=n){return 0u;}return min(64u,n-offset);}
fn fail_rollout(){atomicOr(&pr[4],1u);}
`;
 const hold=`
struct Hold{successor:State,valid:bool,terminal:bool,dm:f32,tm:f32,}
${safeMargin}
fn held(x:State,u:Action)->Hold{
 var valid=inside(x)&&finite(u[0])&&finite(u[1])&&u[0]>=model[${graphNodes+36}u]&&u[0]<=model[${graphNodes+38}u]&&u[1]>=model[${graphNodes+37}u]&&u[1]<=model[${graphNodes+39}u];
 var dm=min(1e20,safe_margin(x,false));let dt=model[${graphNodes+42}u];let halfstep=dt/2.;
 let f1=flow(x,u);valid=valid&&f1.ok;
 let z2=plus(x,f1.value,halfstep);dm=min(dm,safe_margin(z2,false));valid=valid&&inside(z2);
 var p2=x;if(valid){p2=z2;}let f2=flow(p2,u);valid=valid&&f2.ok;
 let z3=plus(x,f2.value,halfstep);dm=min(dm,safe_margin(z3,false));valid=valid&&inside(z3);
 var p3=x;if(valid){p3=z3;}let f3=flow(p3,u);valid=valid&&f3.ok;
 let z4=plus(x,f3.value,dt);dm=min(dm,safe_margin(z4,false));valid=valid&&inside(z4);
 var p4=x;if(valid){p4=z4;}let f4=flow(p4,u);valid=valid&&f4.ok;
 ${rk}
 dm=min(dm,safe_margin(y,false));valid=valid&&inside(y);let tm=safe_margin(y,true);
 if(!valid){return Hold(x,false,false,dm,tm);}
 return Hold(y,true,inside_target(y),dm,tm);
}
struct Command{value:Action,kink:f32,ok:bool,}
fn command(state:State)->Command{
 ${actor}
 var u:Action;
 for(var k=0u;k<2u;k++){${head}
  let low=model[${graphNodes+36}u+k];let high=model[${graphNodes+38}u+k];
  let scale=(high-low)/2.;let center=low/2.+high/2.;
  u[k]=select(select(center+scale*y[k],high,y[k]==1.),low,y[k]==-1.);
  ok=ok&&finite(raw)&&finite(y[k])&&finite(scale)&&scale>0.&&finite(u[k])&&u[k]>=low&&u[k]<=high;
 }
 return Command(u,min_margin,ok&&finite(min_margin));
}
`;
 const rollout=`
@group(0) @binding(0) var<storage,read> origins:array<f32>;
@group(0) @binding(1) var<storage,read> perms:array<u32>;
@group(0) @binding(2) var<storage,read> net:array<f32>;
@group(0) @binding(3) var<storage,read> model:array<f32>;
@group(0) @binding(5) var<storage,read_write> visits:array<u32>;
${controls}
${types}${finite}${ACTOR_C_TANH_WGSL}${flow}${geometry}${hold}
@compute @workgroup_size(64) fn actor_c_rollout(@builtin(global_invocation_id) id:vec3u){
 let j=id.x;if(j>=64u){return;}let n=count();let base=j*336u;
 // Every slot and tail is canonical zero before any new visit.
 for(var k=0u;k<336u;k++){visits[base+k]=0u;}ctl[j]=0u;
 if(j>=n||atomicLoad(&pr[4])!=0u){return;}
 let rows=atomicLoad(&pr[0]);let position=atomicLoad(&pr[1])+j;
 if(rows!=${rows}u||atomicLoad(&pr[1])!=64u*atomicLoad(&pr[5])||(atomicLoad(&pr[38])!=3u&&atomicLoad(&pr[38])!=4u)){fail_rollout();return;}
 let row=perms[position];if(row>=rows){fail_rollout();return;}
 var x:State;for(var k=0u;k<6u;k++){x[k]=origins[9u*row+k];}
 if(!state_finite(x)){fail_rollout();return;}
 if(inside(x)&&inside_target(x)){ctl[j]=256u;return;}
 var taken=0u;var stopped=0u;
 for(var t=0u;t<16u;t++){
  let cmd=command(x);if(!cmd.ok){fail_rollout();return;}
  let step=held(x,cmd.value);if(!finite(step.dm)||!finite(step.tm)||!state_finite(step.successor)){fail_rollout();return;}
  let o=base+t*21u;
  stopped=select(select(select(0u,4u,t==15u),3u,step.terminal),2u,!step.valid);
  for(var k=0u;k<6u;k++){visits[o+k]=bitcast<u32>(x[k]);visits[o+6u+k]=bitcast<u32>(step.successor[k]);}
  for(var k=0u;k<2u;k++){visits[o+12u+k]=bitcast<u32>(cmd.value[k]);}
  visits[o+14u]=j;visits[o+15u]=t;visits[o+16u]=stopped;
  visits[o+17u]=select(0u,1u,step.valid)+select(0u,2u,step.terminal);
  visits[o+18u]=bitcast<u32>(step.dm);visits[o+19u]=bitcast<u32>(step.tm);visits[o+20u]=bitcast<u32>(cmd.kink);
  taken+=1u;if(stopped!=0u){break;}x=step.successor;
 }
 if(stopped==0u||taken==0u){fail_rollout();return;}
 ctl[j]=taken|(stopped<<8u);
}
`;
 // Scan once, with no atomics on the disjoint lane records themselves; this
 // boundary is the resident denominator for all subsequent C chunks.
 const scan=`
${controls}
@compute @workgroup_size(1) fn actor_c_scan(){
 for(var k=64u;k<68u;k++){ctl[k]=0u;}
 if(atomicLoad(&pr[4])!=0u){return;}
 let n=count();if(n==0u||atomicLoad(&pr[0])!=${rows}u){fail_rollout();return;}
 var total=0u;
 for(var j=0u;j<64u;j++){
  let code=ctl[j];let size=code&255u;let stop=code>>8u;
  if(j>=n){if(code!=0u){fail_rollout();return;}}
  else{
   if(!((size==0u&&stop==1u)||(size>0u&&size<=16u&&(stop==2u||stop==3u||(stop==4u&&size==16u))))){fail_rollout();return;}
   total+=size;
  }
 }
 if(total>16u*n||total>1024u){fail_rollout();return;}
 ctl[64]=total;
 // Zero visits is a valid rollout result. The C term must refuse it before
 // any optimizer work: C is undefined for an empty detached distribution.
}
`;
 return Object.freeze({actor_c_rollout:rollout,actor_c_scan:scan});
}

/** Offline diagnostic validator of actual bytes, not a CPU sampler or an
 * oracle. F9 independently checks same-snapshot physical trajectories. */
export function validateActorCRolloutReadback(visits:Uint32Array,control:Uint32Array,n:number){
 const ok=(v:unknown)=>ensure(v,"invalid_readback");
 ok(countOK(n)&&visits instanceof Uint32Array&&control instanceof Uint32Array&&visits.length===W*MAX&&control.length===B+4);
 const f=new Float32Array(visits.buffer,visits.byteOffset,visits.length);
 const counts={visits:0,originTarget:0,invalid:0,terminal:0,horizon:0};
 for(let j=0;j<B;j++){
  const code=control[j],size=code&255,stop=code>>>8;
  ok(j>=n?code===0:((size===0&&stop===1)||(size>=1&&size<=H&&(stop===2||stop===3||(stop===4&&size===H)))));
  for(let t=0;t<H;t++){
   const p=(j*H+t)*W;
   if(t>=size){ok(visits.subarray(p,p+W).every(v=>v===0));continue;}
   const last=t===size-1,flag=visits[p+17],s=visits[p+16];
   ok(visits[p+14]===j&&visits[p+15]===t&&s===(last?stop:0)&&flag===(s===2?0:s===3?3:1));
   ok(f.subarray(p,p+14).every(Number.isFinite)&&f.subarray(p+18,p+21).every(v=>Number.isFinite(v)&&v>=0));
   if(s===2)ok(visits.subarray(p,p+6).every((v,k)=>v===visits[p+6+k]));
   if(t>0)ok(visits.subarray(p,p+6).every((v,k)=>v===visits[p-W+6+k]));
  }
  if(j<n){counts.visits+=size;switch(stop){case 1:counts.originTarget++;break;case 2:counts.invalid++;break;case 3:counts.terminal++;break;case 4:counts.horizon++;break;}}
 }
 ok(control[B]===counts.visits&&counts.visits<=n*H&&control.subarray(B+1).every(v=>v===0));
 return counts;
}

/** Compile both borrowed-buffer passes; no allocation, upload, submit, map or
 * buffer/device destroy. Actual admission of the whole composition is F1/F7
 * session responsibility. Local cap here covers only bindings. */
export async function createActorCRollout(device:Device,resources:ActorCRolloutResources,opt:ActorCRolloutOptions={}){
 ensure(resources!==null&&typeof resources==="object"&&opt!==null&&typeof opt==="object");
 const reservation=actorCRolloutReservation(resources.graphNodes,resources.rows),limits=device.limits;
 ensure(Number.isSafeInteger(opt.maxBytes??reservation.totalBytes)&&(opt.maxBytes??reservation.totalBytes)>=reservation.totalBytes,"resource_limit");
 ensure([limits.maxBufferSize,limits.maxStorageBufferBindingSize,limits.maxStorageBuffersPerShaderStage,limits.maxComputeInvocationsPerWorkgroup,limits.maxComputeWorkgroupSizeX,limits.maxComputeWorkgroupsPerDimension].every(Number.isSafeInteger)
 &&limits.maxStorageBuffersPerShaderStage>=7&&limits.maxComputeInvocationsPerWorkgroup>=64&&limits.maxComputeWorkgroupSizeX>=64&&limits.maxComputeWorkgroupsPerDimension>=1
 &&reservation.resources.every(r=>r.size%4===0&&r.size<=limits.maxBufferSize&&r.size<=limits.maxStorageBufferBindingSize),"resource_limit");
 const buffers=reservation.resources.map(r=>resources[r.name] as SizedBuffer);
 ensure(new Set(buffers).size===buffers.length&&buffers.every((b,i)=>b&&b.size===reservation.resources[i].size&&Number.isSafeInteger(b.usage)&&(b.usage&STORAGE)!==0),"resource_limit");
 const timeout=opt.timeoutMs??30000;
 ensure(Number.isFinite(timeout)&&timeout>0&&timeout<=75000,"timeout");
 let closed=false,lost=false;const ops=new Map<string,{pipeline:unknown;bind:unknown}>();
 const counters={pipelineCreates:0,dispatches:0,allocatedBytes:0,uploads:0,submits:0,maps:0,copies:0};
 const check=()=>{ensure(!lost,"device_lost");ensure(!opt.signal?.aborted,"cancelled");ensure(!closed,"closed");opt.check?.();};
 check();const deadline=performance.now()+timeout;
 let stop!:(reason:Reason)=>void;
 const interrupted=new Promise<never>((_,reject)=>{stop=reason=>reject(new RVIError(reason));});void interrupted.catch(()=>{});
 const gone=()=>{lost=true;stop("device_lost");};void device.lost.then(gone,gone);
 const abort=()=>stop("cancelled");opt.signal?.addEventListener("abort",abort,{once:true});
 const timer=setTimeout(()=>stop("timeout"),timeout);
 const compiling=()=>{check();ensure(performance.now()<deadline,"timeout");};
 const wait=<T>(p:Promise<T>)=>Promise.race([p,interrupted]);
 const close=()=>{closed=true;ops.clear();opt.signal?.removeEventListener("abort",abort);};
 try{
  const shaders=prepareActorCRolloutShader(resources.vjp,resources.graphNodes,resources.rows);
  for(const [entry,code] of Object.entries(shaders)){
   const spec=entry==="actor_c_scan"?reservation.resources.filter(r=>r.name==="progress"||r.name==="rolloutControl"):reservation.resources;
   const module=device.createShaderModule({code});const info=await wait(module.getCompilationInfo());compiling();
   ensure(!info.messages.some(m=>m.type==="error"),"compute_failed");
   const layout=device.createBindGroupLayout({entries:spec.map(r=>({binding:r.binding,visibility:4,buffer:{type:r.access}}))});
   const pipelineLayout=device.createPipelineLayout({bindGroupLayouts:[layout]});
   const bind=device.createBindGroup({layout,entries:spec.map(r=>({binding:r.binding,resource:{buffer:resources[r.name]}}))});
   const pipeline=await wait(device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}}));compiling();
   ops.set(entry,{pipeline,bind});counters.pipelineCreates++;
  }
  return {reservation,counters,close,encode(encoder:Encoder){
   check();for(const entry of ["actor_c_rollout","actor_c_scan"]){check();const op=ops.get(entry);if(!op)throw new RVIError("closed");
    const pass=encoder.beginComputePass();pass.setPipeline(op.pipeline);pass.setBindGroup(0,op.bind);pass.dispatchWorkgroups(1,1);pass.end();counters.dispatches++;
   }check();
  }};
 }catch(e){close();throw e instanceof RVIError?e:new RVIError("compute_failed");}
 finally{clearTimeout(timer);opt.signal?.removeEventListener("abort",abort);}
}
