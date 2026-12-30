// Independent exact observer of C-only/RBC resident actor. No product code.
const CP=338, PACK=9688, AUD=1661728;
const roleSpecs=(a,audit,profile)=>[
 ["permutation",4*a,136],["network",4056,136],["rowGR",86528,128],["rowGB",86528,128],["rowStats",3072,128],
 ["reduced",5408,128],["cAccumulator",1352,128],["rollout",86016,128],["rolloutControl",272,128],
 ["progress",224,136],["corrections",192,136],["pack",PACK,132],["packMap",PACK,9],
 ["scoreInput",2052,136],["scoreOut",6144,128],["guardMeta",25600,128],
 ...(profile==="RBC"?[["scorePhaseRB",4,136],["scorePhaseC",4,136]]:[]),
 ...(audit?[["audit",AUD,132],["auditMap",AUD,9]]:[]),
];
const pipelineSpecs=(audit,profile)=>[
 ["actor_rb_forward",["progress","teacher","permutation","network","rowGR","rowGB","scoreInput","sourceModel"]],
 ["actor_rb_r_vjp",["progress","network","rowGR","rowStats",...(audit?["audit"]:[])]],
 ["actor_rb_b_vjp",["progress","network","rowGB","rowStats","scoreOut","guardMeta",...(audit?["audit"]:[])]],
 ["actor_rb_reduce",["progress","rowGR","rowGB","reduced"]],["actor_rb_decide",["progress","reduced","rowStats"]],
 ["actor_adam",["network","reduced","corrections","progress"]],["actor_advance",["progress"]],
 ["actor_c_pack",["progress","network","reduced","pack"]],["actor_c_zero_rb",["progress","reduced"]],["actor_c_combine",["progress","reduced"]],
 ...(audit?[["actor_c_clear",["audit"]],["actor_c_pre",["progress","network","audit"]],["actor_c_post",["progress","network","reduced","audit"]]]:[]),
 ["actor_c_rollout",["teacher","permutation","network","sourcePhysics","progress","rollout","rolloutControl"]],
 ["actor_c_scan",[[4,"progress"],[6,"rolloutControl"]]],
 ["actor_c_init",["progress","rolloutControl","cAccumulator"]],
 ["actor_c_forward",["progress","rolloutControl","rollout","network","rowGB","scoreInput","sourceModel",...(audit?["audit"]:[])]],
 ["actor_c_score",["scoreInput","sourceModel","scoreOut","progress","sourcePhysics","guardMeta","rolloutControl",...(profile==="RBC"?["scorePhaseC"]:[])]],
 ...(profile==="RBC"?[["actor_rb_shared_score",["scoreInput","sourceModel","scoreOut","progress","sourcePhysics","guardMeta","rolloutControl","scorePhaseRB"]]]:[]),
 ["actor_c_vjp",["progress","rolloutControl","network","rowGB","rowStats","scoreOut","guardMeta",...(audit?["audit"]:[])]],
 ["actor_c_accumulate",["progress","rolloutControl","rowGB","cAccumulator"]],
 ["actor_c_stats",["progress","rolloutControl","rowStats"]],
 ["actor_c_finish",["progress","rolloutControl","cAccumulator","reduced"]],
];
export function createCObserver(rows,layout,audit,sourceIds,expectedInit,orderHashes,profile){
 need([1534,1535].includes(rows)&&orderHashes.length===2&&["C","RBC"].includes(profile),"c_roster");
 const witnessSize=40*rows+5200,immutable=new Set(sourceIds),tag=profile==="C"?3:4,shared=profile==="RBC",phaseIds=new Set();
 const eventEntry=n=>shared&&["actor_rb_shared_score","actor_c_score"].includes(n)?"actor_shared_score":n;
 let roles,pipelines,newIds,preBytes,epoch=0,clock=0,offset=0,blocks=[];
 const metrics={actorDispatches:0,actorMaps:0,actorDownloaded:0,actorUploads:4056+(shared?8:0),actorCopies:0,actorSubmits:0,phase0Dispatches:0,phase1Dispatches:0};
 const epochs=[];
 function sealed(events){need(select(events,"write").every(e=>!immutable.has(e[1])&&(!phaseIds.has(e[1])||(epoch===0&&events.indexOf(e)<offset)))&&select(events,"copy").every(e=>!immutable.has(e[4])&&!phaseIds.has(e[4])),"c_immutable");}
 async function init(events,writes,reads){
  if(roles)return;
  const spec=layout.allocations.concat(roleSpecs(rows,audit,profile)),news=select(events,"new");
  eq(sourceIds.length,21,"c_source_ids");eq(news.length,spec.length,"c_alloc_count");
  roles=Object.fromEntries(sourceRoles.map((r,i)=>[r,sourceIds[i]]));
  for(let i=0;i<spec.length;i++){const [r,n,u]=spec[i];need(!(r in roles),"c_role");eq(news[i].slice(2),[n,u,false],"c_alloc");roles[r]=news[i][1];}
  newIds=news.map(e=>e[1]);immutable.add(roles.teacher);
  const ps=pipelineSpecs(audit,profile),bs=select(events,"bind"),bind=a=>a.map((r,i)=>Array.isArray(r)?[r[0],roles[r[1]],0,-1]:[i,roles[r],0,-1]);
  eq(bs.map(e=>e[2]),[...layout.bindings.map(bind),...ps.map(x=>bind(x[1]))],"c_binds");
  const names=[...layout.pipelines,...ps.map(x=>x[0])],compiled=names.filter(n=>n!=="actor_rb_shared_score").map(eventEntry);
  eq(select(events,"pipeline").map(e=>e[1]),compiled,"c_pipelines");
  need(count(events,"module")===compiled.length&&count(events,"compile_info")===compiled.length&&count(events,"device")===0&&count(events,"sync_pipeline")===0&&count(events,"indirect")===0,"c_compile");
  pipelines=Object.fromEntries(names.map((n,i)=>[n,bs[i][1]]));
  if(shared){
   const cb=bs[names.indexOf("actor_c_score")],rb=bs[names.indexOf("actor_rb_shared_score")],p=select(events,"pipeline").find(e=>e[1]==="actor_shared_score");
   need(cb[1]!==rb[1]&&events.indexOf(cb)<events.indexOf(p)&&events.indexOf(p)<events.indexOf(rb),"c_phase_bind_order");
   phaseIds.add(roles.scorePhaseRB);phaseIds.add(roles.scorePhaseC);
  }
  const ow=select(events,"write").filter(e=>e[1]===roles.permutation);eq(ow.length,1,"c_order");
  offset=events.indexOf(ow[0]);const iw=writes.filter(w=>w.index<offset);
  need(iw.length===(shared?3:1)&&iw[0].buffer===roles.network&&iw[0].bytes.length===4056&&await sha(iw[0].bytes)===expectedInit,"c_init");
  const initWrites=[["write",roles.network,0,4056,0]];
  if(shared){
   for(const [i,r] of ["scorePhaseRB","scorePhaseC"].entries()){
    initWrites.push(["write",roles[r],0,4,0]);
    const w=iw[i+1];need(w.buffer===roles[r]&&w.bytes.length===4&&new DataView(w.bytes.buffer,w.bytes.byteOffset,4).getUint32(0,true)===i,"c_phase_write");
   }
  }
  eq(select(events.slice(0,offset),"write"),initWrites,"c_init_write");
  if(shared){const sharedPipeline=select(events,"pipeline").find(e=>e[1]==="actor_shared_score");need(iw[2].index<events.indexOf(sharedPipeline),"c_phase_immutable");}
  const pre=events.slice(0,offset).filter(e=>!["new","module","compile_info","pipeline","bind","write"].includes(e[0]));
  preBytes=checkSeal(pre,reads.filter(x=>x.index<offset),[],roles,layout.pipelines.map(x=>pipelines[x]),layout,false,witnessSize).bytes;
 }
 function roster(enc,first,last){
  const out=[],add=(entry,n)=>out.push(["dispatch",enc,eventEntry(entry),pipelines[entry],n,1,1]);
  for(let b=first;b<last;b++){
   if(audit&&b%2===0)add("actor_c_clear",64);
   if(audit)add("actor_c_pre",16);
   if(profile==="RBC")for(const [e,n] of [["actor_rb_forward",1],["actor_rb_shared_score",1],["actor_rb_r_vjp",1],["actor_rb_b_vjp",1],["actor_rb_reduce",6],["actor_rb_decide",1]])add(e,n);
   else add("actor_c_zero_rb",16);
   add("actor_c_rollout",1);add("actor_c_scan",1);add("actor_c_init",6);
   for(let t=0;t<16;t++)for(const [e,n] of [["actor_c_forward",1],["actor_c_score",1],["actor_c_vjp",1],["actor_c_accumulate",6],["actor_c_stats",1]])add(e,n);
   add("actor_c_finish",1);add("actor_c_combine",1);add("actor_adam",6);
   if(audit)add("actor_c_post",22);add("actor_advance",1);
  }
  return out;
 }
 const tail=(enc,src,dst,n)=>[["copy",enc,roles[src],0,roles[dst],0,n],["submit",enc],["map",roles[dst],1,0,n],["range",roles[dst],0,n],["unmap",roles[dst]]];
 function checkWrites(segment,ws,packet){
  eq(select(segment,"write"),[["write",roles.permutation,0,4*rows,0],["write",roles.progress,0,224,0],["write",roles.corrections,0,192,0]],"c_writes");
  need(ws.length===3&&(!packet||equal(ws[0].bytes,packet)),"c_order_write");
  const p=new Uint32Array(56);p[0]=rows;p[2]=p[3]=clock;p[38]=tag;new Float32Array(p.buffer)[10]=1e30;
  need(equal(ws[1].bytes,new Uint8Array(p.buffer)),"c_progress");
  const bc=new Float32Array(ws[2].bytes.buffer);
  need(bc.length===48&&bc.every((v,i)=>Object.is(v,Math.fround(1-(i%2?.999:.9)**(clock+Math.floor(i/2)+1)))),"c_bias");
 }
 function exactSegment(segment,partial=false){
  need(segment.every(e=>!["new","pipeline","bind","module","compile_info","device","destroy","device_destroy","indirect","sync_pipeline"].includes(e[0])),"c_resident");
  const encs=select(segment,"encoder"),wanted=[];
  eq(encs.length,audit?(partial?blocks.length+1:13):1,"c_encoders");
  if(audit)for(let j=0;j<(partial?blocks.length+1:12);j++){const enc=encs[j][1];wanted.push(...roster(enc,2*j,2*j+2),...tail(enc,"audit","auditMap",AUD));}
  if(!partial){const enc=encs.at(-1)[1];if(!audit)wanted.push(...roster(enc,0,24));wanted.push(["dispatch",enc,"actor_c_pack",pipelines.actor_c_pack,38,1,1],...tail(enc,"pack","packMap",PACK));}
  eq(segment.filter(e=>["dispatch","copy","submit","map","range","unmap"].includes(e[0])),wanted,"c_chronology");
 }
 return {
  async block(events,writes,reads,e,b,raw,errors){
   need(audit&&errors===0&&e===epoch+1&&b===blocks.length&&b<12&&raw instanceof Uint8Array&&raw.length===AUD,"c_block");
   await init(events,writes,reads);sealed(events);exactSegment(events.slice(offset),true);
   const last=reads.at(-1);need(last.buffer===roles.auditMap&&equal(last.bytes,raw),"c_actual_audit");
   const h=await sha(raw);blocks.push(h);
   // discard only verified block bytes (trace stays, ACK before next block).
   reads.pop();return h;
  },
  async epoch(events,writes,reads,packet,errors){
   need(errors===0&&packet.epoch===epoch+1&&epoch<2,"c_epoch");
   await init(events,writes,reads);sealed(events);const segment=events.slice(offset);
   checkWrites(segment,writes.filter(w=>w.index>=offset),packet.order);
   need(await sha(packet.order)===orderHashes[epoch],"c_order_hash");
   exactSegment(segment);const rs=reads.filter(r=>r.index>=offset);
   need(rs.length===1&&rs[0].buffer===roles.packMap&&equal(rs[0].bytes,packet.pack)&&packet.pack.length===PACK,"c_pack");
   eq(blocks.length,audit?12:0,"c_blocks_count");
   const pr=new Uint32Array(packet.pack.buffer,packet.pack.byteOffset+7*CP*4,56);
   need(pr[0]===rows&&pr[1]===rows&&pr[2]===clock+pr[6]&&pr[3]===clock&&pr[4]===0&&pr[5]===24&&pr[6]+pr[7]===24&&pr[38]===tag,"c_clock");
   clock=pr[2];epoch++;
   const d=select(segment,"dispatch"),phase0Dispatches=shared?d.filter(e=>e[2]==="actor_shared_score"&&e[3]===pipelines.actor_rb_shared_score).length:0,phase1Dispatches=d.filter(e=>e[2]===eventEntry("actor_c_score")&&e[3]===pipelines.actor_c_score).length;
   eq(phase0Dispatches,shared?24:0,"c_phase_zero");eq(phase1Dispatches,384,"c_phase_one");
   const proof={phase0Dispatches,phase1Dispatches,dispatches:count(segment,"dispatch"),copies:count(segment,"copy"),maps:count(segment,"map"),submits:count(segment,"submit"),uploaded:4*rows+416,downloaded:PACK+(audit?12*AUD:0),pack_sha:await sha(packet.pack),audit_hashes:audit?blocks.slice():null};
   metrics.phase0Dispatches+=phase0Dispatches;metrics.phase1Dispatches+=phase1Dispatches;metrics.actorDispatches+=proof.dispatches;metrics.actorMaps+=proof.maps;metrics.actorDownloaded+=proof.downloaded;metrics.actorUploads+=proof.uploaded;metrics.actorCopies+=proof.copies;metrics.actorSubmits+=proof.submits;
   blocks=[];offset=0;epochs.push(proof);return {proof,pre:epoch===1?preBytes:null,clock};
  },
  async fault(events,writes,reads,errors,mode){
   need(epoch===1&&!audit&&profile==="C"&&roles&&errors===0&&["cancel","device_loss","bad_pack"].includes(mode),"c_fault");sealed(events);
   const target=events.filter(e=>!["destroy","device_destroy"].includes(e[0]));
   if(mode==="cancel")need(target.length===0&&writes.length===0&&reads.length===0,"c_cancel");
   else {
    checkWrites(target,writes,null);need(await sha(writes[0].bytes)===orderHashes[1],"c_fault_order");
    const encs=select(target,"encoder");eq(encs.length,1,"c_fault_enc");const enc=encs[0][1];
    const full=[...roster(enc,0,24),["dispatch",enc,"actor_c_pack",pipelines.actor_c_pack,38,1,1],...tail(enc,"pack","packMap",PACK)];
    const actual=target.filter(e=>["dispatch","copy","submit","map","range","unmap"].includes(e[0]));
    if(mode==="bad_pack"){eq(actual,full,"c_fault_trace");need(reads.length===1&&reads[0].buffer===roles.packMap&&Number.isNaN(new Float32Array(reads[0].bytes.buffer)[0]),"c_nan");}
    else {need(JSON.stringify(actual)===JSON.stringify(full.slice(0,-3))||JSON.stringify(actual)===JSON.stringify(full.slice(0,-2)),"c_lost_trace");need(reads.length===0,"c_lost_read");}
   }
   eq(select(events,"destroy").map(e=>e[1]).sort((a,b)=>a-b),[...sourceIds,...newIds].sort((a,b)=>a-b),"c_fault_cleanup");
   eq(count(events,"device_destroy"),mode==="device_loss"?2:1,"c_fault_destroy");
   return {priorDispatches:metrics.actorDispatches,attemptedNextDispatches:count(target,"dispatch"),nextReadbacks:reads.length,actualNaN:mode==="bad_pack",deviceDestroys:count(events,"device_destroy"),sourceFrozen:true,cleanup:true};
  },
  finish(events,writes,reads,errors){
   need(epoch===2&&errors===0&&roles,"c_two_epoch");sealed(events);
   const post=checkSeal(events.filter(e=>!["destroy","device_destroy"].includes(e[0])),reads,writes,roles,layout.pipelines.map(p=>pipelines[p]),layout,true,witnessSize);
   need(equal(preBytes,post.bytes),"c_seals");eq(select(events,"destroy").map(e=>e[1]).sort((a,b)=>a-b),[...sourceIds,...newIds].sort((a,b)=>a-b),"c_cleanup");eq(count(events,"device_destroy"),1,"c_destroy");
   return {post:post.bytes,native:{...metrics,allocations:newIds.length,phaseBuffers:phaseIds.size,phaseWrites:shared?2:0,sharedPipeline:shared,deviceDestroyed:1,teacherUploads:0,transferredTeacher:1},epochs};
  }
 };
}
