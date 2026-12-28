/** RVB03 private arbitrary-action score component. All buffers are borrowed.
 * No teacher search, parameter update, upload, map, submission or ownership
 * transfer occurs here. F9 verifies the actual shader with an independent oracle.
 */
import {RVIError,type Buffer,type Device,type Encoder} from "./optimal_webgpu_rvi_kernel.ts";
import {RVSPUncertain,GUARD} from "./optimal_webgpu_rvi_selective.ts";

export const ACTOR_VI_SCORE_CAPACITY=64;
const B=ACTOR_VI_SCORE_CAPACITY, S=24, G=100, STORAGE=128;
const ensure=(ok:unknown,reason:ConstructorParameters<typeof RVIError>[0]="unsupported_profile")=>{if(!ok)throw new RVIError(reason);};
type SizedBuffer=Buffer&{readonly size:number;readonly usage:number};
export type ActorVIScoreResources=Readonly<{
 graphNodes:number;vjp:string;model:Buffer;physics:Buffer;input:Buffer;output:Buffer;guard:Buffer;
}>;
export type ActorVIScoreOptions=Readonly<{maxBytes?:number;signal?:AbortSignal;timeoutMs?:number;check?:()=>void}>;
export function actorVIScoreReservation(graphNodes:number){
 ensure(Number.isSafeInteger(graphNodes)&&graphNodes>=1&&graphNodes<=256);
 const resources=Object.freeze([
  Object.freeze({name:"input" as const,binding:0,size:(1+8*B)*4,access:"read-only-storage"}),
  Object.freeze({name:"model" as const,binding:1,size:(graphNodes+366)*4,access:"read-only-storage"}),
  Object.freeze({name:"output" as const,binding:2,size:S*B*4,access:"storage"}),
  Object.freeze({name:"physics" as const,binding:4,size:2*(graphNodes+46)*4,access:"read-only-storage"}),
  Object.freeze({name:"guard" as const,binding:5,size:G*B*4,access:"storage"}),
 ]);
 return Object.freeze({totalBytes:resources.reduce((sum,r)=>sum+r.size,0),resources});
}
// A source specialization of the accepted selective VJP. Assert every splice
// anchor; the complete stock evaluator and selective precision helper stay intact.
export function prepareActorVIScoreShader(vjp:string,graphNodes:number):string{
 actorVIScoreReservation(graphNodes);
 const routing="fn origin_x(row:u32)->State{",scratch="@group(0) @binding(3) var<storage,read_write> scratch:array<f32>;";
 const signature="fn eval_candidate(x:State,u:Action,gradient:bool,selective:bool,row:u32)->EvalResult{";
 ensure(typeof vjp==="string"&&[routing,scratch,signature,"fn store(row:u32,r:EvalResult,u:Action,failure:bool)","fn ds_hidden(x:State,u:Action)->DSHidden{",
  `alias Tape=array<f32,${graphNodes}>;`].every(anchor=>vjp.split(anchor).length===2));
 const base=vjp.slice(0,vjp.indexOf(routing)).replace(scratch,"");
 ensure(base.includes(signature)&&base.includes("fn store(")&&!base.includes("@compute")&&!base.includes("scratch["));
 const alo=graphNodes+36,ahi=graphNodes+38;
 return base+`
@compute @workgroup_size(64) fn actor_vi_score(@builtin(global_invocation_id) id:vec3u){
 let row=id.x;if(row>=64u){return;}let n=inputs_buf[0];let o=row*100u;
 // A malformed count is a failed packet, not a physical sentinel.
 if(!finite(n)||n<1.||n>64.||floor(n)!=n){
  for(var j=0u;j<100u;j++){guard_meta[o+j]=0.;}
  store(row,bad(zero_state(),false,0.,0.),zero_action(),true);return;
 }
 if(row>=u32(n)){return;}
 for(var j=0u;j<100u;j++){guard_meta[o+j]=0.;}
 let p=1u+8u*row;var x:State;var u:Action;
 for(var i=0u;i<6u;i++){x[i]=inputs_buf[p+i];}
 for(var i=0u;i<2u;i++){u[i]=inputs_buf[p+6u+i];}
 if(!state_finite(x)||!finite(u[0])||!finite(u[1])){
  store(row,bad(zero_state(),false,0.,0.),zero_action(),true);return;
 }
 // Stock actor terminal-origin precedence: admissible x and u first, then
 // target. The teacher-only evaluator intentionally rejects target origins.
 if(inside(x)&&inside_target(x)&&u[0]>=model[${alo}u]&&u[0]<=model[${ahi}u]
    &&u[1]>=model[${alo+1}u]&&u[1]<=model[${ahi+1}u]){
  guard_meta[o]=5.;
  store(row,EvalResult(0.,true,true,true,x,zero_state(),zero_action(),margin(x,false),margin(x,true),0.),u,false);return;
 }
 let r=eval_candidate(x,u,true,true,row);
 let uncertain=guard_meta[o]==4.;
 if(!r.valid&&!uncertain){for(var j=0u;j<100u;j++){guard_meta[o+j]=0.;}}
 store(row,r,u,uncertain);
}
`;
}

/** Structural validation only; F9 compares scores, flags and gradients to an
 * independent numerical reference. Status 4 is a refusal, never a usable row.
 */
export function validateActorVIScoreReadback(input:Float32Array,output:Float32Array,guard:Float32Array){
 const ok=(v:unknown)=>ensure(v,"invalid_readback");
 ok(input instanceof Float32Array&&output instanceof Float32Array&&guard instanceof Float32Array);
 const n=input[0];ok(Number.isSafeInteger(n)&&n>=1&&n<=B
  &&input.length===1+8*n&&output.length===S*n&&guard.length===G*n&&input.every(Number.isFinite)&&output.every(Number.isFinite)&&guard.every(Number.isFinite));
 const zero=(v:Float32Array)=>v.every(x=>x===0);
 const mask=(v:Float32Array)=>v.reduce((m,x,j)=>m+(x>0?2**j:0),0);
 const count={valid:0,invalid:0,terminalOrigin:0,terminalEndpoint:0,unguarded:0,resolved:0};
 for(let i=0;i<n;i++){
  const q=output.subarray(i*S,(i+1)*S),m=guard.subarray(i*G,(i+1)*G),x=input.subarray(1+i*8,1+i*8+6),u=input.subarray(7+i*8,9+i*8);
  const st=m[0],valid=q[1]===1,terminal=q[2]===1;
  ok(Number.isInteger(st)&&st>=0&&st<=5&&zero(m.subarray(97,100))&&[1,2,3,23].every(j=>q[j]===0||q[j]===1)
   &&q[0]>=0&&q[0]<=1&&q[18]>=0&&q[19]>=0&&q[20]>=0&&q.subarray(21,23).every((v,j)=>v===u[j])
   &&(!valid||q[3]===1)&&(!terminal||valid));
  if(st===4){ok(q[23]===1&&!valid&&!terminal&&q[0]===1&&zero(q.subarray(10,18))&&q.subarray(4,10).every((v,j)=>v===x[j]));throw new RVSPUncertain();}
  ok(q[23]===0);
  if(!valid){
   ok(st===0&&q[0]===1&&zero(m)&&zero(q.subarray(10,18))&&q[20]===0&&q.subarray(4,10).every((v,j)=>v===x[j]));
   count.invalid++;continue;
  }
  count.valid++;
  if(st===5){
   ok(terminal&&q[0]===0&&q[20]===0&&zero(m.subarray(1))&&zero(q.subarray(10,18))&&q.subarray(4,10).every((v,j)=>v===x[j]));
   count.terminalOrigin++;continue;
  }
  ok([1,2,3].includes(st)&&terminal===(st===1)&&m[1]===q[20]&&m[2]===q[0]
   &&m.subarray(3,5).every((v,j)=>v===u[j])&&m.subarray(7,9).every((v,j)=>v===q[16+j])
   &&m[1]===Math.min(...m.subarray(13,41).map(Math.abs))
   &&m[9]===mask(m.subarray(13,27))&&m[10]===mask(m.subarray(27,41))&&[11,12].every(j=>Number.isInteger(m[j])&&m[j]>=0&&m[j]<16384));
  if(st===1){ok(zero(m.subarray(5,9))&&zero(q.subarray(10,18)));count.terminalEndpoint++;}
  if(st===2){ok(m[1]>Math.fround(GUARD));count.unguarded++;}
  if(st===3){
   const h=Array.from({length:28},(_,j)=>m[41+j]+m[69+j]);
   ok(m[1]<=Math.fround(GUARD)&&m[11]===h.slice(0,14).reduce((a,v,j)=>a+(v>0?2**j:0),0)
    &&m[12]===h.slice(14).reduce((a,v,j)=>a+(v>0?2**j:0),0));count.resolved++;
  }else ok(zero(m.subarray(41,97))&&m[9]===m[11]&&m[10]===m[12]&&m[5]===m[7]&&m[6]===m[8]);
 }
 return count;
}

/** Compile a single storage-bound pass. Owned buffers, command submission and
 * readback are exclusively the caller's responsibility. No scratch allocation.
 */
export async function createActorVIScore(device:Device,resources:ActorVIScoreResources,opt:ActorVIScoreOptions={}){
 ensure(resources!==null&&typeof resources==="object"&&opt!==null&&typeof opt==="object");
 const reservation=actorVIScoreReservation(resources.graphNodes),limits=device.limits;
 ensure(Number.isSafeInteger(opt.maxBytes??reservation.totalBytes)&&(opt.maxBytes??reservation.totalBytes)>=reservation.totalBytes,"resource_limit");
 ensure([limits.maxBufferSize,limits.maxStorageBufferBindingSize,limits.maxStorageBuffersPerShaderStage,
  limits.maxComputeInvocationsPerWorkgroup,limits.maxComputeWorkgroupSizeX,limits.maxComputeWorkgroupsPerDimension].every(Number.isSafeInteger)
  &&limits.maxStorageBuffersPerShaderStage>=5&&limits.maxComputeInvocationsPerWorkgroup>=64&&limits.maxComputeWorkgroupSizeX>=64
  &&limits.maxComputeWorkgroupsPerDimension>=1&&reservation.resources.every(r=>r.size<=limits.maxBufferSize&&r.size<=limits.maxStorageBufferBindingSize),"resource_limit");
 const buffers=reservation.resources.map(r=>resources[r.name] as SizedBuffer);
 ensure(new Set(buffers).size===buffers.length&&buffers.every((b,i)=>b&&b.size===reservation.resources[i].size
  &&Number.isSafeInteger(b.usage)&&(b.usage&STORAGE)!==0),"resource_limit");
 const timeout=opt.timeoutMs??30000;
 ensure(Number.isFinite(timeout)&&timeout>0&&timeout<=75000,"timeout");
 let closed=false,lost=false;
 const counters={pipelineCreates:0,dispatches:0,allocatedBytes:0,uploads:0,submits:0,maps:0,copies:0};
 const check=()=>{ensure(!lost,"device_lost");ensure(!opt.signal?.aborted,"cancelled");ensure(!closed,"closed");opt.check?.();};
 check();const deadline=performance.now()+timeout;
 let stop!:(reason:ConstructorParameters<typeof RVIError>[0])=>void;
 const interrupted=new Promise<never>((_,reject)=>{stop=reason=>reject(new RVIError(reason));});void interrupted.catch(()=>{});
 const gone=()=>{lost=true;stop("device_lost");};void device.lost.then(gone,gone);
 const abort=()=>stop("cancelled");opt.signal?.addEventListener("abort",abort,{once:true});
 const timer=setTimeout(()=>stop("timeout"),timeout);
 const compiling=()=>{check();ensure(performance.now()<deadline,"timeout");};
 const wait=<T>(p:Promise<T>)=>Promise.race([p,interrupted]);
 const close=()=>{closed=true;opt.signal?.removeEventListener("abort",abort);};
 try{
  const module=device.createShaderModule({code:prepareActorVIScoreShader(resources.vjp,resources.graphNodes)});
  const info=await wait(module.getCompilationInfo());compiling();ensure(!info.messages.some(m=>m.type==="error"),"compute_failed");
  const layout=device.createBindGroupLayout({entries:reservation.resources.map(r=>({binding:r.binding,visibility:4,buffer:{type:r.access}}))});
  const pipelineLayout=device.createPipelineLayout({bindGroupLayouts:[layout]});
  const bind=device.createBindGroup({layout,entries:reservation.resources.map((r,i)=>({binding:r.binding,resource:{buffer:buffers[i]}}))});
  const pipeline=await wait(device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:"actor_vi_score"}}));
  compiling();counters.pipelineCreates++;
  return {reservation,counters,close,encode(encoder:Encoder,count:number){
   check();ensure(Number.isSafeInteger(count)&&count>=1&&count<=B);
   const pass=encoder.beginComputePass();pass.setPipeline(pipeline);pass.setBindGroup(0,bind);pass.dispatchWorkgroups(1,1);pass.end();counters.dispatches++;check();
  }};
 }catch(e){close();throw e instanceof RVIError?e:new RVIError("compute_failed");}
 finally{clearTimeout(timer);opt.signal?.removeEventListener("abort",abort);}
}
