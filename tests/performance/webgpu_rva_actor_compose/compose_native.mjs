/* F9 actual native API observer over the pinned RVT observer. No training. */
import {verifyEpoch as verifyR2} from "./r2_native.mjs";
const need=(p,l)=>{if(!p)throw Error(l);};
const eq=(a,b,l)=>need(JSON.stringify(a)===JSON.stringify(b),l);
const count=(t,k)=>t.filter(e=>e[0]===k).length;
const select=(t,k)=>t.filter(e=>e[0]===k);
const equal=(a,b)=>a instanceof Uint8Array&&b instanceof Uint8Array&&a.length===b.length&&a.every((v,i)=>v===b[i]);
const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),x=>x.toString(16).padStart(2,"0")).join("");
const actorRoles=["teacher","order","network","sampleGradient","sampleLoss","gradient","progress","bias","pack","read","audit","auditRead"];
const actorSizes=[55224,6136,4056,86528,768,1352,64,192,5472,5472,448800,448800];
const actorUsages=[136,136,136,128,128,128,136,136,140,9,132,9];
const entries=["actor_forward_vjp","actor_reduce","actor_decide","actor_adam","actor_advance","actor_pack","actor_audit_pre","actor_audit_post"];
const bindIndices=[[1,2,3,4,5,7],[4,6,7],[6,5,7],[3,6,8,7],[7],[3,6,7,9],[3,7,11],[3,6,7,11]];
export const R2_ORDER=["5fddcba0059af339ebc812e9b9f616f582b26f531e46e80d9562fdd01e225747","177d1f470db8c34cda050b2e12f5699a11dc7da70f4f25fc769f12f555731014"];
const R2_INIT="95031820c450597e6cc346601c25eab8832da4f91fda4b63629b142b519c6bba";
const sourceRoles=["sourceInput","sourceModel","sourceKernel","sourceRead","sourceScratch","sourcePhysics","sourceMetadata","sourceSplit","sourceCurrent","sourcePrevious","sourceActive","sourceOrder","sourceNetwork","sourceSampleGradient","sourceGradient","sourceProgress","sourceProgressRead","sourcePack","sourcePackRead","sourceFullMeta","sourceWitness"];
function convertEpoch(events,writes,reads,buffers,binds,actorEnd){
 const getB=id=>{const i=buffers.indexOf(id);need(i>=0,"native_actor_buffer");return i+1;};
 const getBind=id=>{const i=binds.indexOf(id);need(i>=0,"native_actor_binding");return i+1;};
 const mapped=events.map(e=>{
  let x=e.slice();
  if(["write","map","range","unmap","destroy"].includes(e[0]))x[1]=getB(e[1]);
  else if(e[0]==="dispatch")x[3]=getBind(e[3]);
  else if(e[0]==="copy"){x[2]=getB(e[2]);x[4]=getB(e[4]);}
  return x;
 });
 const last=select(events,"encoder").at(-1)?.[1];
 need(Number.isSafeInteger(last)&&actorEnd,"actor_epoch_encoder");
 return {events:mapped,writes:writes.map(w=>({buffer:getB(w.buffer),bytes:w.bytes})),
         reads:reads.map(w=>({buffer:getB(w.buffer),bytes:w.bytes})),nextEncoder:last,errors:0};
}
function rolesFor(sourceIds,events,layout,audit){
 eq(sourceIds.length,21,"source_ids");
 const names=actorRoles.slice(0,audit?12:10),spec=layout.allocations.concat(names.slice(1).map((role,i)=>[role,actorSizes[i+1],actorUsages[i+1]]));
 const news=select(events,"new");eq(news.length,spec.length,"compose_new_count");
 const roles=Object.fromEntries(sourceRoles.map((r,i)=>[r,sourceIds[i]]));
 for(let i=0;i<spec.length;i++){const [r,n,u]=spec[i];need(!(r in roles),"duplicate_role");eq(news[i].slice(2),[n,u,false],"compose_allocation_roster");roles[r]=news[i][1];}
 need(names.every(a=>a in roles),"actor_roles");
 return {roles,actorIds:names.map(a=>roles[a]),newIds:news.map(e=>e[1])};
}
function checkBindings(events,roles,actorIds,layout,audit){
 const b=select(events,"bind"),h=layout.bindings;
 const bind=(a)=>a.map((role,i)=>[i,roles[role],0,-1]);
 const actorB=bindIndices.slice(0,audit?8:6).map((a,i)=>(audit&&i===0?[...a,11]:a).map((j,k)=>[k,actorIds[j-1],0,-1]));
 eq(b.map(e=>e[2]),[...h.map(bind),...actorB],"compose_exact_bindings");
 return {handoff:b.slice(0,h.length).map(e=>e[1]),actor:b.slice(h.length).map(e=>e[1])};
}
function checkSeal(events,reads,writes,roles,bindings,layout,post){
 const n=post?layout.post:layout.pre;
 const sub=select(events,"submit"),enc=select(events,"encoder"),ds=select(events,"dispatch"),cp=select(events,"copy");
 // Exact chronological ordered slots prospectively chosen after F7 design.
 eq(enc.length,n.transactions.length,"handoff_encoder_count");
 eq(sub,enc.map(e=>["submit",e[1]]),"handoff_submit_order");
 let pos=0,totalCopies=0;
 for(let i=0;i<n.transactions.length;i++){
  const id=enc[i][1],tx=n.transactions[i],at=events.indexOf(sub[i]);
  const ops=events.slice(pos,at).filter(e=>e[0]==="dispatch"||e[0]==="copy");
  const wanted=tx.map(a=>a[0]==="dispatch"?["dispatch",id,a[1],bindings[a[2]],a[3],a[4],a[5]]:
    ["copy",id,roles[a[1]],a[2],roles[a[3]],a[4],a[5]]);
  eq(ops,wanted,"handoff_native_ops");
  totalCopies+=wanted.filter(a=>a[0]==="copy").length;pos=at+1;
 }
 eq(ds.length,n.transactions.flat().filter(a=>a[0]==="dispatch").length,"handoff_dispatch_count");
 eq(cp.length,totalCopies,"handoff_copy_count");
 const map=roles[layout.sealRole];
 eq(select(events,"map"),[["map",map,1,0,66560]],"handoff_map");
 eq(select(events,"range"),[["range",map,0,66560]],"handoff_range");
 eq(select(events,"unmap"),[["unmap",map]],"handoff_unmap");
 need(reads.length===1&&reads[0].buffer===map&&reads[0].bytes.length===66560,"handoff_real_bytes");
 eq(writes.length,0,"handoff_no_host_data_upload");
 return {bytes:reads[0].bytes,dispatches:ds.length,copies:cp.length,copyBytes:cp.reduce((s,x)=>s+x[6],0),maps:1,submits:sub.length};
}
export async function verifyComposition({events,writes,reads,sourceIds,epochPackets,layout,audit,errors}) {
 need(errors===0,"compose_native_errors");
 const {roles,actorIds,newIds}=rolesFor(sourceIds,events,layout,audit);
 const b=checkBindings(events,roles,actorIds,layout,audit);
 const pipes=[...layout.pipelines,...entries.slice(0,audit?8:6)];
 eq(select(events,"pipeline").map(e=>e[1]),pipes,"compose_pipeline_roster");
 need(count(events,"module")===pipes.length&&count(events,"compile_info")===pipes.length
      &&count(events,"sync_pipeline")===0&&count(events,"indirect")===0&&count(events,"device")===0,"same_device_native_compiles");
 const orderWrites=select(events,"write").filter(e=>e[1]===roles.order);
 eq(orderWrites.length,2,"actual_order_uploads");
 const start=events.indexOf(orderWrites[0]);
 const initWrites=writes.filter(w=>w.index<start);
 need(initWrites.length===1&&initWrites[0].buffer===roles.network&&initWrites[0].bytes.length===4056,"actor_init_upload_only");
 need(await sha(initWrites[0].bytes)===R2_INIT,"actor_init_original_rng");
 // Init contains handoff, then actor resources; exclude only alloc/compile/bind
 // and the single validated actor initial state upload from seal operations.
 const pre=events.slice(0,start).filter(e=>!["new","module","compile_info","pipeline","bind","write"].includes(e[0]));
 const preReads=reads.filter(r=>r.index<start);
 const first=checkSeal(pre,preReads,[],roles,b.handoff,layout,false);
 let cursor=start,epochs=[];
 need(epochPackets.length===2,"actual_actor_epochs");
 for(let i=0;i<2;i++){
  const p=epochPackets[i],end=p.end;
  need(Number.isSafeInteger(end)&&cursor<end&&end<=events.length,"epoch_event_boundary");
  const segment=events.slice(cursor,end),w=writes.filter(a=>a.index>=cursor&&a.index<end),r=reads.filter(a=>a.index>=cursor&&a.index<end);
  need(segment.every(e=>!["new","pipeline","bind","module","compile_info","device","destroy","device_destroy"].includes(e[0])),"actor_resident_epoch");
  need(p.order instanceof Uint8Array&&p.pack instanceof Uint8Array&&p.pack.length===5472&&await sha(p.order)===R2_ORDER[i],"actor_actual_order");
  need(w.length===3&&equal(w[0].bytes,p.order),"actual_order_bytes");
  const pr=new Uint32Array(p.pack.buffer,p.pack.byteOffset+4*338*4,16);
  const result={epoch:i+1,clock:pr[2],updates:pr[6],skipped:pr[7],batches:pr[5],bytes:p.pack,
                audit:audit?new Uint32Array(p.audit.buffer,p.audit.byteOffset,p.audit.byteLength/4):undefined};
  const trace=convertEpoch(segment,w,r,actorIds,b.actor,true);
  const proof=await verifyR2(trace,audit,i+1,result,R2_ORDER[i],i*24);
  epochs.push(proof);cursor=end;
 }
 const tail=events.slice(cursor).filter(e=>!["destroy","device_destroy"].includes(e[0]));
 const second=checkSeal(tail,reads.filter(a=>a.index>=cursor),writes.filter(a=>a.index>=cursor),roles,b.handoff,layout,true);
 need(equal(first.bytes,second.bytes),"teacher_native_pre_post");
 // A source is frozen throughout composition; compact teacher is produced by
 // one compaction dispatch only and never receives host or D2D writes.
 const immutable=new Set([...sourceIds,roles.teacher]);
 need(select(events,"write").every(e=>!immutable.has(e[1]))&&select(events,"copy").every(e=>!immutable.has(e[4])),"no_source_or_teacher_host_write");
 const all=[...sourceIds,...newIds].sort((a,b)=>a-b),destroy=select(events,"destroy").map(e=>e[1]).sort((a,b)=>a-b);
 eq(destroy,all,"compose_cleanup_exact");need(count(events,"device_destroy")===1,"one_device_close");
 return {pre:first.bytes,post:second.bytes,epochs,handoff:{pre:{...first,bytes:undefined},post:{...second,bytes:undefined}},
         native:{allocations:newIds.length,allocatedBytes:select(events,"new").reduce((s,e)=>s+e[2],0),deviceDestroyed:1,
                 actorUploads:4056+epochs.reduce((s,e)=>s+e.uploaded,0),teacherUploads:0,transferredTeacher:1,
                 actorDispatches:epochs.reduce((s,e)=>s+e.dispatches,0),actorMaps:epochs.reduce((s,e)=>s+e.maps,0),
                 actorDownloaded:epochs.reduce((s,e)=>s+e.downloaded,0)},sourceDestroyEvents:events.filter(e=>e[0]==="device_destroy"||(e[0]==="destroy"&&sourceIds.includes(e[1])))};
}
