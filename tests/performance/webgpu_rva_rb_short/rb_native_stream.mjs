// F9 independent native composition observer. Reuses only pinned source/seal prefix.
const RB_P=338,RB_PACK=8272,RB_BATCHES=24;
const roleSpecs=(a,audit)=>[
 ["permutation",4*a,136],["network",4056,136],["rowGR",86528,128],["rowGB",86528,128],["rowStats",3072,128],
 ["reduced",4056,128],["progress",160,136],["corrections",192,136],["pack",8272,132],["packMap",8272,9],
 ["scoreInput",2052,136],["scoreOut",6144,128],["guardMeta",25600,128],
 ...(audit?[["audit",4*(168*a+24*(24+9*RB_P)),132],["auditMap",4*(168*a+24*(24+9*RB_P)),9]]:[])
];
const rbPipelineSpecs=(audit)=>[
 ["actor_rb_forward",["progress","teacher","permutation","network","rowGR","rowGB","scoreInput","sourceModel"]],
 ["actor_rb_r_vjp",["progress","network","rowGR","rowStats",...(audit?["audit"]:[])]],
 ["actor_rb_b_vjp",["progress","network","rowGB","rowStats","scoreOut","guardMeta",...(audit?["audit"]:[])]],
 ["actor_rb_reduce",["progress","rowGR","rowGB","reduced"]],
 ["actor_rb_decide",["progress","reduced","rowStats"]],
 ["actor_adam",["network","reduced","corrections","progress"]],
 ["actor_advance",["progress"]],
 ["actor_rb_pack",["progress","network","reduced","pack"]],
 ...(audit?[["actor_rb_audit_pre",["progress","network","audit"]],["actor_rb_audit_post",["progress","network","reduced","rowStats","audit"]]]:[]),
 ["actor_vi_score",[[0,"scoreInput"],[1,"sourceModel"],[2,"scoreOut"],[4,"sourcePhysics"],[5,"guardMeta"]]],
];
export function createRBObserver(rows,layout,audit,sourceIds,expectedInit,orderHashes,profile){
 need([1534,1535].includes(rows)&&orderHashes.length===2&&["B","RB"].includes(profile),"rb_native_roster");
 const witnessSize=40*rows+5200,auditSize=4*(168*rows+24*(24+9*RB_P));
 let roles=null,newIds=null,pipelines=null,preBytes=null,epoch=0,clock=0;
 const metrics={actorDispatches:0,actorMaps:0,actorDownloaded:0,actorUploads:4056,actorCopies:0,actorSubmits:0};
 const epochs=[],immutable=new Set(sourceIds);
 function sealed(events){need(select(events,"write").every(e=>!immutable.has(e[1]))&&select(events,"copy").every(e=>!immutable.has(e[4])),"rb_source_teacher_immutable");}
 return {
  async epoch(events,writes,reads,packet,errors){
   need(errors===0&&packet.epoch===epoch+1&&epoch<2,"rb_native_epoch");
   let at=0;
   if(!roles){
    need(sourceIds.length===21,"rb_source_ids");
    const spec=layout.allocations.concat(roleSpecs(rows,audit)),news=select(events,"new");
    eq(news.length,spec.length,"rb_allocation_count");
    roles=Object.fromEntries(sourceRoles.map((r,i)=>[r,sourceIds[i]]));
    for(let i=0;i<spec.length;i++){
     const [r,n,u]=spec[i];need(!(r in roles),"rb_role_unique");
     eq(news[i].slice(2),[n,u,false],"rb_allocation_exact");roles[r]=news[i][1];
    }
    newIds=news.map(e=>e[1]);immutable.add(roles.teacher);
    const ps=rbPipelineSpecs(audit),bs=select(events,"bind");
    const bind=a=>a.map((r,i)=>Array.isArray(r)?[r[0],roles[r[1]],0,-1]:[i,roles[r],0,-1]);
    eq(bs.map(e=>e[2]),[...layout.bindings.map(bind),...ps.map(p=>bind(p[1]))],"rb_exact_bindings");
    const names=[...layout.pipelines,...ps.map(p=>p[0])];
    eq(select(events,"pipeline").map(e=>e[1]),names,"rb_pipeline_order");
    need(count(events,"module")===names.length&&count(events,"compile_info")===names.length&&count(events,"device")===0&&count(events,"sync_pipeline")===0&&count(events,"indirect")===0,"rb_native_compiles");
    pipelines=Object.fromEntries(names.map((p,i)=>[p,bs[i][1]]));
    const orderWrites=select(events,"write").filter(e=>e[1]===roles.permutation);
    need(orderWrites.length===1,"rb_initial_order");at=events.indexOf(orderWrites[0]);
    const initWrites=writes.filter(w=>w.index<at);
    need(initWrites.length===1&&initWrites[0].buffer===roles.network&&initWrites[0].bytes.length===4056&&await sha(initWrites[0].bytes)===expectedInit,"rb_initial_network");
    const pre=events.slice(0,at).filter(e=>!["new","module","compile_info","pipeline","bind","write"].includes(e[0]));
    preBytes=checkSeal(pre,reads.filter(r=>r.index<at),[],roles,layout.pipelines.map(p=>pipelines[p]),layout,false,witnessSize).bytes;
   }
   sealed(events);
   const segment=events.slice(at),ws=writes.filter(e=>e.index>=at),rs=reads.filter(e=>e.index>=at);
   need(segment.every(e=>!["new","pipeline","bind","module","compile_info","device","destroy","device_destroy","indirect"].includes(e[0])),"rb_no_epoch_allocation");
   const encs=select(segment,"encoder"),enc=encs[0][1],second=audit?encs[1][1]:null;eq(encs.length,audit?2:1,"rb_epoch_encoder_count");
   const lift=(entry,x)=>["dispatch",enc,entry,pipelines[entry],x,1,1];
   const expect=[];
   for(let b=0;b<RB_BATCHES;b++){
    if(audit)expect.push(lift("actor_rb_audit_pre",16));
    for(const [name,x] of [["actor_rb_forward",1],["actor_vi_score",1],["actor_rb_r_vjp",1],["actor_rb_b_vjp",1],["actor_rb_reduce",6],["actor_rb_decide",1],["actor_adam",6]])expect.push(lift(name,x));
    if(audit)expect.push(lift("actor_rb_audit_post",16));
    expect.push(lift("actor_advance",1));
   }
   expect.push(lift("actor_rb_pack",33));
   const writesExpected=[["write",roles.permutation,0,4*rows,0],["write",roles.progress,0,160,0],["write",roles.corrections,0,192,0]];
   const maps=[[roles.pack,roles.packMap,RB_PACK,enc],...(audit?[[roles.audit,roles.auditMap,auditSize,second]]:[])];
   const tail=maps.flatMap(([src,dst,size,id])=>[["copy",id,src,0,dst,0,size],["submit",id],["map",dst,1,0,size],["range",dst,0,size],["unmap",dst]]);
   eq(segment.filter(e=>["write","dispatch","copy","submit","map","range","unmap"].includes(e[0])),[...writesExpected,...expect,...tail],"rb_exact_epoch_chronology");
   need(packet.order instanceof Uint8Array&&packet.order.length===4*rows&&packet.pack instanceof Uint8Array&&packet.pack.length===RB_PACK&&await sha(packet.order)===orderHashes[epoch],"rb_order_packet");
   need(ws.length===3&&equal(ws[0].bytes,packet.order),"rb_native_order");
   const expectedProgress=new Uint32Array(40);expectedProgress[0]=rows;expectedProgress[2]=expectedProgress[3]=clock;expectedProgress[38]=profile==="B"?1:2;new Float32Array(expectedProgress.buffer)[10]=1e30;
   need(equal(ws[1].bytes,new Uint8Array(expectedProgress.buffer)),"rb_progress_initial");
   const bc=new Float32Array(ws[2].bytes.buffer);need(bc.length===48&&bc.every((v,i)=>Object.is(v,Math.fround(1-(i%2?.999:.9)**(clock+Math.floor(i/2)+1)))),"rb_bias_correction");
   need(rs.length===maps.length&&rs[0].buffer===roles.packMap&&equal(rs[0].bytes,packet.pack),"rb_actual_pack");
   if(audit)need(packet.audit instanceof Uint8Array&&packet.audit.length===auditSize&&rs[1].buffer===roles.auditMap&&equal(rs[1].bytes,packet.audit),"rb_actual_audit");
   const pr=new Uint32Array(packet.pack.buffer,packet.pack.byteOffset+6*RB_P*4,40);
   need(pr[0]===rows&&pr[1]===rows&&pr[2]===clock+pr[6]&&pr[3]===clock&&pr[4]===0&&pr[5]===24&&pr[6]+pr[7]===24&&pr[38]===(profile==="B"?1:2)&&pr[39]===0,"rb_native_progress");
   clock=pr[2];epoch++;
   const proof={dispatches:expect.length,copies:maps.length,maps:maps.length,submits:maps.length,uploaded:ws.reduce((s,w)=>s+w.bytes.length,0),downloaded:rs.reduce((s,r)=>s+r.bytes.length,0),pack_sha:await sha(packet.pack),audit_sha:audit?await sha(packet.audit):null};
   metrics.actorDispatches+=proof.dispatches;metrics.actorMaps+=proof.maps;metrics.actorDownloaded+=proof.downloaded;metrics.actorUploads+=proof.uploaded;metrics.actorCopies+=proof.copies;metrics.actorSubmits+=proof.submits;
   epochs.push(proof);return {proof,pre:epoch===1?preBytes:null,clock};
  },
  async fault(events,writes,reads,errors,mode){
   need(epoch===1&&!audit&&profile==="B"&&roles&&["cancel","device_loss","bad_pack"].includes(mode),"rb_negative_lane");
   need(errors===0,"rb_negative_device_error");sealed(events);
   const target=events.filter(e=>!["destroy","device_destroy"].includes(e[0]));
   if(mode==="cancel"){
     need(target.length===0&&writes.length===0&&reads.length===0,"rb_no_next_cancel_epoch");
   }else{
     need(target.every(e=>!["new","pipeline","bind","module","compile_info","device","indirect"].includes(e[0])),"rb_negative_resident");
     const encs=select(target,"encoder");need(encs.length===1,"rb_negative_encoder");const enc=encs[0][1];
     const ds=[];
     for(let b=0;b<24;b++)for(const [entry,x] of [["actor_rb_forward",1],["actor_vi_score",1],["actor_rb_r_vjp",1],["actor_rb_b_vjp",1],["actor_rb_reduce",6],["actor_rb_decide",1],["actor_adam",6],["actor_advance",1]])ds.push(["dispatch",enc,entry,pipelines[entry],x,1,1]);
     ds.push(["dispatch",enc,"actor_rb_pack",pipelines.actor_rb_pack,33,1,1]);
     eq(select(target,"dispatch"),ds,"rb_negative_dispatch");
     eq(select(target,"write"),[["write",roles.permutation,0,4*rows,0],["write",roles.progress,0,160,0],["write",roles.corrections,0,192,0]],"rb_negative_writes");
     need(writes.length===3&&writes[0].bytes.length===4*rows&&writes[1].bytes.length===160&&writes[2].bytes.length===192&&await sha(writes[0].bytes)===orderHashes[1],"rb_negative_native_writes");
     const expectedProgress=new Uint32Array(40);expectedProgress[0]=rows;expectedProgress[2]=expectedProgress[3]=clock;expectedProgress[38]=1;new Float32Array(expectedProgress.buffer)[10]=1e30;
     need(equal(writes[1].bytes,new Uint8Array(expectedProgress.buffer)),"rb_negative_progress");
     const bc=new Float32Array(writes[2].bytes.buffer);need(bc.length===48&&bc.every((v,i)=>Object.is(v,Math.fround(1-(i%2?.999:.9)**(clock+Math.floor(i/2)+1)))),"rb_negative_corrections");
     eq(select(target,"copy"),[["copy",enc,roles.pack,0,roles.packMap,0,RB_PACK]],"rb_negative_copy");
     eq(select(target,"submit"),[["submit",enc]],"rb_negative_submit");
     if(mode==="bad_pack")need(reads.length===1&&reads[0].buffer===roles.packMap&&reads[0].bytes.length===RB_PACK&&Number.isNaN(new Float32Array(reads[0].bytes.buffer)[0]),"rb_negative_actual_nan");
     else need(reads.length===0&&select(target,"range").length===0,"rb_no_lost_readback");
   }
   eq(select(events,"destroy").map(e=>e[1]).sort((a,b)=>a-b),[...sourceIds,...newIds].sort((a,b)=>a-b),"rb_negative_cleanup");
   need(count(events,"device_destroy")===(mode==="device_loss"?2:1),"rb_negative_device_destroy");
   return {priorDispatches:metrics.actorDispatches,attemptedNextDispatches:count(target,"dispatch"),nextReadbacks:reads.length,actualNaN:mode==="bad_pack",deviceDestroys:count(events,"device_destroy"),sourceFrozen:true,cleanup:true};
  },
  finish(events,writes,reads,errors){
   need(epoch===2&&errors===0&&roles,"rb_natural_two_epoch");
   sealed(events);
   const tail=events.filter(e=>!["destroy","device_destroy"].includes(e[0]));
   const post=checkSeal(tail,reads,writes,roles,layout.pipelines.map(p=>pipelines[p]),layout,true,witnessSize);
   need(equal(preBytes,post.bytes),"rb_pre_post_seal_exact");
   eq(select(events,"destroy").map(e=>e[1]).sort((a,b)=>a-b),[...sourceIds,...newIds].sort((a,b)=>a-b),"rb_cleanup_exact");
   need(count(events,"device_destroy")===1,"rb_one_device_close");
   return {post:post.bytes,native:{...metrics,allocations:newIds.length,deviceDestroyed:1,teacherUploads:0,transferredTeacher:1},epochs};
  }
 };
}
