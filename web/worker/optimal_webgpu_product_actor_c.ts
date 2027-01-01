/**
 * Initial product C-only actor: source-derived stock WGSL, variable actual
 * teacher row count and epoch schedule; no historical roster or same-device
 * source handle required. The physical teacher is copied once at handoff.
 */
import { RVIError, type Device, type Buffer, type Encoder } from "./optimal_webgpu_rvi_kernel.ts";
import { prepareSelective, RVSPUncertain } from "./optimal_webgpu_rvi_selective.ts";
import { prepareActorCRolloutShader } from "./optimal_webgpu_actor_c_rollout.ts";
import { actorCTermBindings, prepareActorCTermShaders } from "./optimal_webgpu_actor_c_term.ts";
import { prepareActorCShaders } from "./optimal_webgpu_actor_vi_rbc.ts";
import { prepareProductViLayout, PRODUCT_VI_SHAPE as SHAPE, type ProductPhysicalInputs, type ProductViSchedule } from "./optimal_webgpu_product_vi_layout.ts";

const P=SHAPE.actorParams,B=SHAPE.batch,W=56,PACK=7*P+W,H=SHAPE.horizon;
const STORAGE=128,COPY_SRC=4,COPY_DST=8,MAP_READ=1;
type Obj=Record<string,unknown>;
type Bind={name:string;binding:number;access:"read-only-storage"|"storage"};
type Program={code:string;bindings:readonly Bind[]};
type Result=Readonly<{epoch:number;clock:number;updates:number;skipped:number;loss:number;params:Float32Array;bytes:Uint8Array}>;
export interface ProductActorCCoordinator<R> {
  order(epoch:number):{epoch:number;indices:number[];digest:string};
  commit(epoch:number,bytes:Uint8Array,orderDigest:string):{epoch:number;clock:number;digest:string;state:string};
  finalize():R;
}
function ensure(ok:unknown,reason:"unsupported_profile"|"resource_limit"|"invalid_readback"|"compute_failed"|"timeout"|"cancelled"|"closed"|"device_lost"="unsupported_profile"):asserts ok {
  if(!ok)throw new RVIError(reason);
}
const hash=(x:unknown):x is string=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
const replaceOnce=(code:string,from:string,to:string)=>{ensure(code.split(from).length===2);return code.replace(from,to);};
const spec=(names:string[],modes:("r"|"w")[]):Bind[]=>names.map((name,binding)=>({name,binding,access:modes[binding]==="r"?"read-only-storage":"storage"}));
export function prepareProductActorCPrograms(vjp:string,graphNodes:number,rows:number){
  ensure(Number.isSafeInteger(rows)&&rows>P&&rows<=SHAPE.train);
  // The imported shader generators reserve rows=64,1534 or1535. Generate a
  // template with 64 rows and alter exactly its three literal admission
  // comparisons. No arithmetic, traversal, gradient or Adam code is altered.
  const r=prepareActorCRolloutShader(vjp,graphNodes,64);
  const c=prepareActorCTermShaders(vjp,graphNodes,64,false);
  const a=prepareActorCShaders(false);
  const programs:Record<string,Program>={
    actor_c_rollout:{code:replaceOnce(r.actor_c_rollout,"if(rows!=64u||",`if(rows!=${rows}u||`),
      bindings:spec(["teacher","permutation","network","physics","progress","rollout","rolloutControl"],["r","r","r","r","w","w","w"])},
    actor_c_scan:{code:replaceOnce(r.actor_c_scan,"atomicLoad(&pr[0])!=64u","atomicLoad(&pr[0])!="+rows+"u"),
      bindings:[{name:"progress",binding:4,access:"storage"},{name:"rolloutControl",binding:6,access:"storage"}]},
    actor_c_zero_rb:{code:a.actor_c_zero_rb,bindings:spec(["progress","reduced"],["w","w"])},
    actor_c_combine:{code:a.actor_c_combine,bindings:spec(["progress","reduced"],["w","w"])},
    actor_adam:{code:a.actor_adam,bindings:spec(["network","reduced","corrections","progress"],["w","r","r","w"])},
    actor_advance:{code:a.actor_advance,bindings:spec(["progress"],["w"])},
    actor_c_pack:{code:a.actor_c_pack,bindings:spec(["progress","network","reduced","pack"],["w","r","r","w"])},
  };
  const bindings=actorCTermBindings(false);
  for(const key of Object.keys(c) as (keyof typeof c)[]){
    const code=key==="actor_c_init"?replaceOnce(c[key],"atomicLoad(&pr[0])!=64u","atomicLoad(&pr[0])!="+rows+"u"):c[key];
    programs[key]={code,bindings:bindings[key]};
  }
  return programs;
}

function flatten(x:unknown):number[]{
  if(Array.isArray(x))return x.flatMap(flatten);
  ensure(typeof x==="number"&&Number.isFinite(x)&&Math.fround(x)===x);return [x];
}
function f32Params(x:unknown,count:number){const v=flatten(x);ensure(v.length===count);return Float32Array.from(v);}
function shapeCritic(v:Float32Array):unknown[]{
  const shapes=[[6,14],[14],[14,14],[14],[14,1],[1]],result:unknown[]=[];let pos=0;
  for(const s of shapes){
    if(s.length===1){result.push(Array.from(v.slice(pos,pos+s[0])));pos+=s[0];}
    else{const rows=Array.from({length:s[0]},()=>{const row=Array.from(v.slice(pos,pos+s[1]));pos+=s[1];return row;});result.push(rows);}
  }
  ensure(pos===v.length);return result;
}
function byteArray(x:unknown,count:number){
  ensure(Array.isArray(x)&&x.length===count&&x.every(v=>typeof v==="number"&&Number.isInteger(v)&&v>=0&&v<=255),"invalid_readback");
  return Uint8Array.from(x);
}
const fbits=(x:number)=>new Uint32Array(Float32Array.of(x).buffer)[0];
const metric=(x:number)=>Number.isFinite(x)&&x>=0;
const closeMetric=(a:number,b:number)=>Math.abs(a-b)<=1e-5+1e-4*Math.max(Math.abs(a),Math.abs(b));

/** Dynamic equivalent of the C-only lean epoch-pack checks. */
export function validateProductActorCPack(words:Uint32Array,rows:number,clock:number,prior:Uint32Array,epochs:number) {
  ensure(Number.isSafeInteger(rows)&&rows>P&&rows<=SHAPE.train&&Number.isSafeInteger(epochs)&&epochs>=1&&epochs<=80&&prior.length===3*P);
  const ok=(v:unknown)=>ensure(v,"invalid_readback");
  ok(words.length===PACK);
  const f=new Float32Array(words.buffer,words.byteOffset,words.length),o=7*P,n=Math.ceil(rows/B),tail=rows-(n-1)*B;
  if(words[o+4]===128&&(words[o+31]>0||words[o+51]>0))throw new RVSPUncertain();
  ok(words[o]===rows&&words[o+1]===rows&&words[o+3]===clock&&words[o+4]===0&&words[o+5]===n&&
    words[o+6]+words[o+7]===n&&words[o+2]===clock+words[o+6]&&words[o+2]<=n*epochs&&
    words[o+12]===0&&words[o+31]===0&&words[o+51]===0&&words[o+38]===3&&words[o+39]===0&&
    f.subarray(0,o).every(Number.isFinite)&&f.subarray(2*P,3*P).every(v=>v>=0)&&
    [8,9,10,13,14,15,16,17,18,19,20,21,22,40,41,42,43].every(i=>metric(f[o+i])));
  ok(words[o+45]>0&&words[o+45]<=words[o+47]&&words[o+47]<=words[o+46]&&words[o+46]<=1024&&
    words[o+47]<=16*tail&&words[o+44]<=16*rows&&words[o+48]===words[o+53]&&words[o+49]===words[o+54]&&
    words[o+52]+words[o+53]+words[o+54]+words[o+55]===rows);
  ok(words[o+44]>=rows-words[o+52]+15*words[o+55]&&words[o+44]<=16*(rows-words[o+52])&&
    words[o+48]+words[o+49]+words[o+50]<=words[o+44]&&words[o+44]>=n*words[o+45]&&
    words[o+44]<=n*words[o+46]&&((words[o+48]+words[o+49]!==words[o+44])||(f[o+41]===0&&f[o+43]===0))&&
    ((words[o+6]===0)===(f[o+9]===0)));
  ok(words.subarray(4*P,6*P).every(v=>v===0)&&words.subarray(o+15,o+38).every(v=>v===0));
  ok(words[o+13]===fbits(Math.fround(Math.fround(f[o+19]+f[o+21])+f[o+42]))&&closeMetric(f[o+8],f[o+15]+f[o+17]+f[o+40]));
  for(let i=0;i<P;i++)ok(words[3*P+i]===fbits(Math.fround(Math.fround(f[4*P+i]+f[5*P+i])+f[6*P+i])));
  if(words[o+6]===0)ok(words.subarray(0,3*P).every((v,i)=>v===prior[i])&&f.subarray(3*P,4*P).every(v=>v===0));
  for(const [i,k] of [[3,14],[4,20],[5,22],[6,43]]){
    const norm=Math.sqrt(f.subarray(i*P,(i+1)*P).reduce((s,v)=>s+v*v,0));
    ok((norm===0)===(f[o+k]===0)&&closeMetric(norm,f[o+k]));
  }
  return {f,o,clock:words[o+2],updates:words[o+6],skipped:words[o+7]};
}

export async function runProductActorC<R>(device:Device,inputs:ProductPhysicalInputs,schedule:ProductViSchedule,receipt:Obj,
  reservation:{total_bytes:number;requested_cap:number;profile_cap:number;actor_bytes:number;source_bytes:number;device_limits_checked:boolean;sequential_source_release_required:boolean},
  coordinator:ProductActorCCoordinator<R>,options:{signal?:AbortSignal;initTimeoutMs?:number;runTimeoutMs?:number;onStage?:(stage:"actor_epoch"|"actor_finalize")=>void;onEpoch?:(r:Result)=>void}={}){
  if(options.signal?.aborted)throw new RVIError("cancelled");
  const layout=prepareProductViLayout(inputs,schedule);
  ensure(schedule.mode==="C"); // RBC must validate its own normalized R/B views.
  const rows=receipt.active_rows;
  ensure(typeof rows==="number"&&Number.isSafeInteger(rows)&&rows>P&&rows<=SHAPE.train&&
    receipt.actor_epochs===schedule.epochs&&hash(receipt.teacher_hash)&&hash(receipt.source_network_sha256)&&
    receipt.handoff==="validated_host_readback");
  const teacherBytes=byteArray(receipt.teacher_le,36*rows),teacher=new Float32Array(teacherBytes.buffer);
  const sha=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",teacherBytes.buffer)),x=>x.toString(16).padStart(2,"0")).join("");
  ensure(sha===receipt.teacher_hash&&teacher.every(Number.isFinite),"invalid_readback");
  const finalCritic=f32Params(receipt.critic_params,SHAPE.criticParams),initialActor=f32Params(receipt.actor_params,P);
  const expectedActor=f32Params(inputs.actor_params,P);
  ensure(initialActor.every((v,i)=>v===expectedActor[i]),"invalid_readback");
  const model={...inputs.model,params:shapeCritic(finalCritic)};
  const phys=Float32Array.from(flatten(inputs.physics_hi_lo));
  const prepared=prepareSelective(model,flatten(inputs.nominal),phys);
  ensure(prepared.graph===layout.graphNodes);
  const programs=prepareProductActorCPrograms(prepared.modules.vjp,prepared.graph,rows),batches=Math.ceil(rows/B);
  // All rows, frozen final critic, physics and actor network reside on device.
  // Source GPU buffers are closed; the conservative joint reservation still
  // includes source/handoff bounds. Extra model/physics fit its source bytes.
  const inventory:[string,number,number][]=[
    ["teacher",36*rows,STORAGE|COPY_DST],["permutation",4*rows,STORAGE|COPY_DST],["network",12*P,STORAGE|COPY_DST],
    ["rowGB",4*B*P,STORAGE],["rowStats",4*B*12,STORAGE],["reduced",16*P,STORAGE],["cAccumulator",4*P,STORAGE],
    ["rollout",4*1024*21,STORAGE],["rolloutControl",4*68,STORAGE],["progress",4*W,STORAGE|COPY_DST],
    ["corrections",8*batches,STORAGE|COPY_DST],["pack",4*PACK,STORAGE|COPY_SRC],["packMap",4*PACK,MAP_READ|COPY_DST],
    ["scoreInput",4*(1+8*B),STORAGE|COPY_DST],["scoreOut",4*24*B,STORAGE],["guardMeta",4*100*B,STORAGE],
    ["model",prepared.stock.buffer.byteLength,STORAGE|COPY_DST],["physics",phys.byteLength,STORAGE|COPY_DST],
  ];
  const modelBytes=prepared.stock.buffer.byteLength+phys.byteLength;
  const arena=inventory.reduce((s,[_n,b])=>s+b,0),l=device.limits;
  ensure(reservation.device_limits_checked===true&&reservation.sequential_source_release_required===true&&reservation.total_bytes<=reservation.requested_cap&&
    reservation.requested_cap<=reservation.profile_cap&&arena-modelBytes<=reservation.actor_bytes&&modelBytes<=reservation.source_bytes&&
    arena<=reservation.total_bytes&&inventory.every(([_n,b])=>b<=Math.min(l.maxBufferSize,l.maxStorageBufferBindingSize))&&
    l.maxStorageBuffersPerShaderStage>=7&&l.maxComputeInvocationsPerWorkgroup>=64&&l.maxComputeWorkgroupSizeX>=64&&
    l.maxComputeWorkgroupsPerDimension>=Math.ceil(PACK/64),"resource_limit");
  const timeout=options.runTimeoutMs??30000,initTime=options.initTimeoutMs??75000;
  ensure(Number.isFinite(timeout)&&timeout>0&&timeout<=30000&&Number.isFinite(initTime)&&initTime>0&&initTime<=75000);
  const buffers=new Map<string,Buffer>(),ops=new Map<string,{pipeline:unknown;bind:unknown}>();
  const counters={buffersCreated:0,buffersDestroyed:0,allocatedBytes:0,pipelineCreates:0,submits:0,dispatches:0,writes:0,uploadBytes:0,copies:0,copyBytes:0,maps:0,teacherUploads:0,epochs:0,batches:0,updates:0,skipped:0};
  let lost=false,closed=false,stopPending:((reason:"device_lost"|"cancelled")=>void)|undefined;
  const gone=()=>{lost=true;stopPending?.("device_lost");};void device.lost.then(gone,gone);
  const abort=()=>stopPending?.("cancelled"); options.signal?.addEventListener("abort",abort,{once:true});
  const check=()=>{ensure(!lost,"device_lost");ensure(!options.signal?.aborted,"cancelled");ensure(!closed,"closed");};
  async function bounded<T>(ms:number,work:(wait:<U>(p:Promise<U>)=>Promise<U>,checkBounded:()=>void)=>Promise<T>){
    check();let stop!:(reason:"device_lost"|"cancelled"|"timeout")=>void;
    const interrupted=new Promise<never>((_r,reject)=>{stop=reason=>reject(new RVIError(reason));});void interrupted.catch(()=>undefined);
    stopPending=stop;const deadline=performance.now()+ms,timer=setTimeout(()=>stop("timeout"),ms);
    const verify=()=>{check();ensure(performance.now()<deadline,"timeout");};
    try{return await work(p=>Promise.race([p,interrupted]),verify);}
    finally{clearTimeout(timer);stopPending=undefined;}
  }
  const b=(name:string)=>{const result=buffers.get(name);ensure(result);return result;};
  const write=(name:string,data:Float32Array|Uint32Array)=>{device.queue.writeBuffer(b(name),0,data);counters.writes++;counters.uploadBytes+=data.byteLength;};
  const dispatch=(encoder:Encoder,key:string,n:number)=>{const op=ops.get(key);ensure(op);const pass=encoder.beginComputePass();pass.setPipeline(op.pipeline);pass.setBindGroup(0,op.bind);pass.dispatchWorkgroups(n,1);pass.end();counters.dispatches++;};
  let clock=0,prior=new Uint32Array(3*P);
  try{
    check();
    for(const [name,size,usage] of inventory){buffers.set(name,device.createBuffer({size,usage}));counters.buffersCreated++;counters.allocatedBytes+=size;}
    const network=new Float32Array(3*P);network.set(initialActor);prior=new Uint32Array(network.buffer.slice(0));
    write("teacher",teacher);counters.teacherUploads++;
    write("model",prepared.stock.buffer);write("physics",phys);write("network",network);
    await bounded(initTime,async(wait,verify)=>{
      for(const [entry,program] of Object.entries(programs)){
        verify();const module=device.createShaderModule({code:program.code});
        const info=await wait(module.getCompilationInfo());verify();ensure(!info.messages.some(m=>m.type==="error"),"compute_failed");
        const bindLayout=device.createBindGroupLayout({entries:program.bindings.map(v=>({binding:v.binding,visibility:4,buffer:{type:v.access}}))});
        const pipelineLayout=device.createPipelineLayout({bindGroupLayouts:[bindLayout]});
        const bind=device.createBindGroup({layout:bindLayout,entries:program.bindings.map(v=>({binding:v.binding,resource:{buffer:b(v.name)}}))});
        const pipeline=await wait(device.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}}));
        verify();ops.set(entry,{pipeline,bind});counters.pipelineCreates++;
      }
    });
    for(let epoch=0;epoch<schedule.epochs;epoch++){
      check();options.onStage?.("actor_epoch");const order=coordinator.order(epoch);
      ensure(order.epoch===epoch&&hash(order.digest)&&Array.isArray(order.indices)&&order.indices.length===rows&&
        order.indices.every(v=>Number.isSafeInteger(v)&&v>=0&&v<rows)&&new Set(order.indices).size===rows,"invalid_readback");
      const epochResult=await bounded(timeout,async(wait,verify)=>{
        const progress=new Uint32Array(W),f=new Float32Array(progress.buffer);
        progress[0]=rows;progress[2]=progress[3]=clock;f[10]=1e30;progress[38]=3;
        const correction=new Float32Array(2*batches);
        for(let i=0;i<batches;i++){const t=clock+i+1;correction[2*i]=1-.9**t;correction[2*i+1]=1-.999**t;}
        write("permutation",Uint32Array.from(order.indices));write("progress",progress);write("corrections",correction);
        const encoder=device.createCommandEncoder(),g=Math.ceil(P/64);
        for(let i=0;i<batches;i++){
          verify();dispatch(encoder,"actor_c_zero_rb",Math.ceil(3*P/64));dispatch(encoder,"actor_c_rollout",1);dispatch(encoder,"actor_c_scan",1);
          dispatch(encoder,"actor_c_init",g);
          for(let tile=0;tile<H;tile++){
            dispatch(encoder,"actor_c_forward",1);dispatch(encoder,"actor_c_score",1);dispatch(encoder,"actor_c_vjp",1);
            dispatch(encoder,"actor_c_accumulate",g);dispatch(encoder,"actor_c_stats",1);
          }
          dispatch(encoder,"actor_c_finish",1);dispatch(encoder,"actor_c_combine",1);dispatch(encoder,"actor_adam",g);dispatch(encoder,"actor_advance",1);
        }
        dispatch(encoder,"actor_c_pack",Math.ceil(PACK/64));
        encoder.copyBufferToBuffer(b("pack"),0,b("packMap"),0,PACK*4);counters.copies++;counters.copyBytes+=PACK*4;
        device.queue.submit([encoder.finish()]);counters.submits++;
        let data:ArrayBuffer,mapped=false;
        try{
          const pending=b("packMap").mapAsync(1,0,PACK*4);
          await wait(pending);mapped=true;verify();const range=b("packMap").getMappedRange(0,PACK*4);
          ensure(range.byteLength===PACK*4,"invalid_readback");data=range.slice(0);counters.maps++;
        }finally{if(mapped)b("packMap").unmap();}
        verify();
        const words=new Uint32Array(data),v=validateProductActorCPack(words,rows,clock,prior,schedule.epochs);
        prior=words.slice(0,3*P);clock=v.clock;
        return Object.freeze({epoch,clock,updates:v.updates,skipped:v.skipped,loss:v.f[v.o+8],params:v.f.slice(0,P),bytes:new Uint8Array(data)});
      });
      check();const committed=coordinator.commit(epoch,epochResult.bytes.slice(),order.digest);
      ensure(committed?.epoch===epoch&&committed.clock===epochResult.clock&&hash(committed.digest),"invalid_readback");
      check();
      counters.epochs++;counters.batches+=batches;counters.updates+=epochResult.updates;counters.skipped+=epochResult.skipped;
      options.onEpoch?.(epochResult);check();
    }
  }finally{
    closed=true;options.signal?.removeEventListener("abort",abort);
    for(const buffer of buffers.values())try{buffer.destroy();counters.buffersDestroyed++;}catch{/* device lost */}
    buffers.clear();ops.clear();
  }
  ensure(counters.buffersCreated===counters.buffersDestroyed,"closed");
  if(options.signal?.aborted)throw new RVIError("cancelled");
  if(lost)throw new RVIError("device_lost");
  options.onStage?.("actor_finalize");
  const result=coordinator.finalize();
  return {result,counters,clock,handoff:"validated_host_readback" as const};
}
