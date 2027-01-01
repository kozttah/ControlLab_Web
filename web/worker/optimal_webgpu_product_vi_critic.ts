/**
 * First configurable product critic. Runs the exact resident selective VI
 * kernel/trainer already used by C80; does not use a historical fixture
 * session, private roster, GPU attestation or the old hard-coded final lease.
 * F1 owns admission, permutation and transactional checkpoints. No automatic
 * fallback and no public engine selector are introduced by this module.
 */
import { RVIError, type Device } from "./optimal_webgpu_rvi_kernel.ts";
import { prepareSelective } from "./optimal_webgpu_rvi_selective.ts";
import { createSelectiveTrainer, rvtiSizes, type BoundaryTeacher, type LimitsPlan, type Progress } from "./optimal_webgpu_rvi_selective_train.ts";
import { prepareProductViLayout, PRODUCT_VI_SHAPE as SHAPE, type ProductPhysicalInputs, type ProductViSchedule } from "./optimal_webgpu_product_vi_layout.ts";

type Ticket = Readonly<{generation:number;update:number;prior:string;identity_digest:string}>;
type Checkpoint = Readonly<{update:number;clock:number;digest:string}>;
type Decision = Readonly<{status:"train";indices:number[];digest:string}> |
  Readonly<{status:"validation_stop_pending";indices:null;digest:null}>;
export interface ProductCriticCoordinator<Receipt> {
  beginUpdate(): Ticket;
  permutation(ticket:Ticket,progress:Readonly<Progress>):Decision;
  commit(ticket:Ticket,packed:Uint8Array,permutationHash:string):Checkpoint;
  stop(ticket:Ticket,boundary:BoundaryTeacher):Checkpoint;
  finish(progress:Readonly<Progress>,boundary:BoundaryTeacher,network:Float32Array):Receipt;
}
export interface ProductCriticDescriptor {
  inputs: ProductPhysicalInputs;
  schedule: ProductViSchedule;
  admission: {graph_nodes:number;mode:string;critic_updates:number;actor_epochs:number;horizon:number;runtime_available:false;
    resource_plan:{total_bytes:number;requested_cap:number;profile_cap:number;device_limits_checked:boolean}};
  reservation: LimitsPlan;
  checkpoint:Checkpoint;
}
export interface ProductCriticOptions {
  signal?:AbortSignal;
  initTimeoutMs?:number;
  runTimeoutMs?:number;
  onStage?:(stage:"teacher"|"regression"|"critic_commit"|"final_teacher"|"critic_finalize",update:number)=>void;
  onProgress?:(event:Readonly<{stage:"teacher"|"regression"|"final_teacher";update:number;progress:Progress}>)=>void;
}
const requireThat=(ok:unknown,reason:"unsupported_profile"|"resource_limit"|"invalid_readback"="unsupported_profile")=>{
  if(!ok)throw new RVIError(reason);
};
const digest=(x:unknown)=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
function flatten(x:unknown):number[]{
  if(Array.isArray(x))return x.flatMap(flatten);
  requireThat(typeof x==="number"&&Number.isFinite(x)&&Math.fround(x as number)===x);
  return [x as number];
}
function readCheckpoint(value:Checkpoint,update:number,clock:number) {
  requireThat(value?.update===update&&value.clock===clock&&digest(value.digest),"invalid_readback");
  return Object.freeze({update,clock,digest:value.digest});
}
function copyTeacher(boundary:BoundaryTeacher,rows:number):BoundaryTeacher {
  const length=boundary.rows.length/24;
  requireThat(Number.isSafeInteger(length)&&length>=rows&&boundary.telemetry.length===length*4&&
    boundary.metadata.length===length*100&&boundary.witness.length===length*9,"invalid_readback");
  return {rows:boundary.rows.slice(0,24*rows),telemetry:boundary.telemetry.slice(0,4*rows),
    metadata:boundary.metadata.slice(0,100*rows),witness:boundary.witness.slice(0,9*rows)};
}

/**
 * Device is caller-owned; every source allocation is destroyed before return
 * or throw. F1 receives exactly one final bounded teacher readback (two only
 * if plateau validation needs the validation rows). Its output is a
 * serializable teacher/critic receipt for future actor handoff.
 */
export async function runProductViCritic<Receipt>(
  device:Device,descriptor:ProductCriticDescriptor,coordinator:ProductCriticCoordinator<Receipt>,
  options:ProductCriticOptions={}
):Promise<{checkpoint:Checkpoint;receipt:Receipt;stopReason:"updates"|"validation_target_tolerance";counters:Record<string,unknown>}> {
  if(options.signal?.aborted)throw new RVIError("cancelled");
  const d=structuredClone(descriptor);
  const layout=prepareProductViLayout(d.inputs,d.schedule);
  const {admission:a,reservation:plan}=d, resource=a.resource_plan;
  requireThat(a.runtime_available===false&&a.graph_nodes===layout.graphNodes&&a.mode===d.schedule.mode&&
    a.critic_updates===d.schedule.updates&&a.actor_epochs===d.schedule.epochs&&a.horizon===d.schedule.horizon);
  requireThat(resource.device_limits_checked===true&&Number.isSafeInteger(resource.total_bytes)&&
    resource.total_bytes<=resource.requested_cap&&resource.requested_cap<=resource.profile_cap&&
    plan.graph_nodes===layout.graphNodes&&plan.total_bytes===resource.total_bytes&&
    plan.requested_cap===resource.requested_cap&&plan.profile_cap===resource.profile_cap&&
    plan.total_bytes>=rvtiSizes(layout.graphNodes).reduce((sum,n)=>sum+n,0),"resource_limit");
  let checkpoint=readCheckpoint(d.checkpoint,0,0);
  const sourceParams=flatten(d.inputs.model.params);
  requireThat(sourceParams.length===SHAPE.criticParams);
  const initial=new Float32Array(3*SHAPE.criticParams);
  initial.set(sourceParams);
  let network=initial.slice();
  const splits=Float32Array.from(flatten([d.inputs.split.train,d.inputs.split.validation]));
  const prepared=prepareSelective(d.inputs.model,flatten(d.inputs.nominal),Float32Array.from(flatten(d.inputs.physics_hi_lo)));
  const limit=d.schedule.updates, time=options.runTimeoutMs??30000;
  const initTime=options.initTimeoutMs??75000;
  requireThat(Number.isFinite(initTime)&&initTime>0&&initTime<=75000);
  // The imported constructor only accepts 2 or 40. Use 40 solely as its
  // internal clock upper bound; the loop below enforces the admitted limit
  // exactly and no caller can access the underlying trainer.
  const pair=createSelectiveTrainer({device,prepared,plan,splits,initial,updates:40,signal:options.signal,runTimeoutMs:time});
  const {kernel,trainer}=pair;
  let stopped=false;
  let output: {checkpoint:Checkpoint;receipt:Receipt;stopReason:"updates"|"validation_target_tolerance"} | undefined;
  const check=()=>{if(options.signal?.aborted)throw new RVIError("cancelled");if(kernel.isClosed)throw new RVIError("device_lost");};
  const notify=(stage:"teacher"|"regression"|"final_teacher",update:number,p:Progress)=>{
    check();options.onProgress?.(Object.freeze({stage,update,progress:{...p}}));check();
  };
  const teach=async(full:boolean,ordinal:number)=>{
    check();options.onStage?.(full?"teacher":"final_teacher",ordinal);await trainer.beginTeacher();
    const n=SHAPE.train,s=n+SHAPE.validation,c=SHAPE.capacity;
    let progress:Progress|undefined,chunks=0;
    for(const [start,end] of full?[[0,n],[n,s]]:[[0,n]]){
      for(let off=start;off<end;off+=c){
        check();await trainer.teacherChunk(off,Math.min(c,end-off));chunks++;
        if(chunks%5===0||(off+c>=end&&end===(full?s:n))){
          progress=await trainer.progress(true);notify(full?"teacher":"final_teacher",ordinal,progress);
        }
      }
    }
    requireThat(progress?.processed===(full?s:n)&&progress.updates===checkpoint.update&&progress.clock===checkpoint.clock&&progress.batches===0&&progress.error===0&&progress.unresolved===0,"invalid_readback");
    return progress!;
  };
  try{
    await kernel.init(options.signal,initTime);
    await trainer.init(initTime);
    let finalProgress:Progress|undefined,finalBoundary:BoundaryTeacher|undefined;
    for(let ordinal=1;ordinal<=limit;ordinal++){
      check();const ticket=coordinator.beginUpdate();
      requireThat(ticket?.generation===ordinal&&ticket.update===ordinal&&ticket.prior===checkpoint.digest&&digest(ticket.identity_digest),"invalid_readback");
      const p=await teach(true,ordinal);
      requireThat(p.active>SHAPE.criticParams&&p.validation>0,"invalid_readback");
      const decision=coordinator.permutation(ticket,Object.freeze({...p}));
      if(decision.status==="validation_stop_pending"){
        requireThat(checkpoint.update>0&&p.unchanged,"invalid_readback");
        const boundary=await trainer.teacherSnapshot(SHAPE.train+SHAPE.validation);
        checkpoint=readCheckpoint(coordinator.stop(ticket,boundary),ordinal-1,checkpoint.clock);
        // Re-read no extra rows: stop uses the full validated teacher. Its
        // training prefix has the final critic and exact actual active count.
        finalProgress={...p};finalBoundary=boundary;stopped=true;
        break;
      }
      requireThat(decision.status==="train"&&digest(decision.digest)&&Array.isArray(decision.indices)&&decision.indices.length===p.active,"invalid_readback");
      options.onStage?.("regression",ordinal);trainer.setPermutation([...decision.indices]);
      const batches=Math.ceil(p.active/SHAPE.batch);
      for(let j=0,b=0;j<p.active;j+=SHAPE.batch){
        check();await trainer.minibatch(j,Math.min(SHAPE.batch,p.active-j));b++;
        if(b%5===0||b===batches)notify("regression",ordinal,await trainer.progress(false));
      }
      options.onStage?.("critic_commit",ordinal);const pack=await trainer.checkpoint();check();
      requireThat(pack.clock===checkpoint.clock+batches,"invalid_readback");
      checkpoint=readCheckpoint(coordinator.commit(ticket,pack.bytes.slice(),decision.digest),ordinal,pack.clock);
      network=new Float32Array(3*SHAPE.criticParams);
      network.set(pack.parameters,0); network.set(pack.moments,SHAPE.criticParams); network.set(pack.variances,2*SHAPE.criticParams);
      await trainer.retainTeacher();
    }
    if(!stopped){finalProgress=await teach(false,checkpoint.update);finalBoundary=await trainer.teacherSnapshot(SHAPE.train);}
    check();
    requireThat(finalProgress&&finalBoundary&&finalProgress.active>SHAPE.actorParams,"invalid_readback");
    const final=finalProgress!;
    // F1 validates actual progress against the original raw teacher. On
    // plateau it must retain S-row progress, rather than fabricating a scan.
    const boundary=copyTeacher(finalBoundary!,final.processed);
    options.onStage?.("critic_finalize",checkpoint.update);
    const receipt=coordinator.finish(Object.freeze({...final}),boundary,network.slice());
    check();
    output={checkpoint,receipt,stopReason:stopped?"validation_target_tolerance":"updates"};
  }finally{try{trainer.close();}finally{kernel.close();}}
  return {...output!,counters:{kernel:{...kernel.counters},critic:{...trainer.counters}}};
}
