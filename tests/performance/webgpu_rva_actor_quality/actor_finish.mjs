 if(["bad_pre","cancel","bad_post"].includes(mode)){
   const expected={bad_pre:"invalid_readback",cancel:"cancelled",bad_post:"invalid_readback"}[mode];
   check(result.status==="failed"&&result.reason===expected&&faultHit,"r80_actual_fault");
   const n=mode==="bad_pre"?0:mode==="cancel"?1:80;check(epochPackets.length===n,"r80_fault_epoch_roster");
   if(mode==="bad_pre"){
    check(!result.actor&&count(events,"dispatch")===2,"r80_pre_no_actor");
    const news=events.filter(e=>e[0]==="new").map(e=>e[1]);
    eq(events.filter(e=>e[0]==="destroy").map(e=>e[1]).sort((a,b)=>a-b),[...sourceIds,...news].sort((a,b)=>a-b),"r80_pre_cleanup");
    check(count(events,"device_destroy")===1&&actualReads.length===1,"r80_pre_actual_fault_read");
   }else{
    const retained=epochPackets[mode==="cancel"?0:78];
    check(result.actor?.checkpoint.epoch===(mode==="cancel"?1:79)&&result.actor.checkpoint.clock===retained.clock&&result.actor.checkpoint.digest===retained.checkpoint_digest,"r80_previous_epoch_retained");
    if(mode==="bad_post")observer.faultFinish(events,actualWrites,actualReads,errors);
    else observer.cancelFinish(events,actualWrites,actualReads,errors);
   }
   const faultWitness=mode==="bad_pre"?actualReads[0].bytes:mode==="bad_post"?actualReads.find(a=>a.bytes.length===witnessSize)?.bytes:null;
   return {...base,fault:{reason:expected,actual:true,retained_epoch:mode==="bad_pre"?0:mode==="cancel"?1:79,clock:result.actor?.checkpoint.clock??0,epochs:n,cleanup:true},raw:{faultWitness:faultWitness?b64(faultWitness):null},cleanup:true};
 }
 check(result.status==="complete"&&result.reason===null&&result.actorStatus.state==="complete"&&result.actorStatus.committed===80&&result.actorStatus.trained_epochs===80&&handoffs.length===2&&epochPackets.length===80,"r80_success_state");
 const proof=observer.finish(events,actualWrites,actualReads,errors);
 check(sameBytes(proof.post,handoffs[1].witness),"r80_post_handoff_callback");
 const final=epochPackets[79],h=result.actor.checkpoint;
 check(h.digest===final.checkpoint_digest&&result.actorStatus.checkpoint_digest===h.digest&&sameBytes(Uint8Array.from(result.actor.network),lastPack.slice(0,4056)),"r80_published_after_seal");
 const a=result.counters.actor,q=result.counters.handoff;
 check(a.teacherTransferred===true&&a.teacherUploads===0&&a.batches===1920&&a.updates+a.skipped===1920&&a.updates===h.clock&&a.writes===241&&a.uploadBytes===4056+80*(4*rows+256)&&a.buffersCreated===(opt.audit?11:9)&&a.buffersDestroyed===(opt.audit?12:10)&&a.maps===proof.native.actorMaps&&a.dispatches===proof.native.actorDispatches,"r80_actor_counts");
 check(q.buffersCreated===4&&q.buffersDestroyed===3&&q.allocatedBytes===36*rows+32+1292+witnessSize&&q.teacherTransfers===1&&q.dispatches===3&&q.pipelineCreates===2&&q.submits===2&&q.copies===10&&q.copyBytes===2*witnessSize&&q.downloadBytes===2*witnessSize&&q.maps===2&&q.writes===0&&q.uploadBytes===0&&q.seals===2,"r80_handoff_counts");
 return {...base,actor:{native:proof.native,epochs:epochPackets,counters:a,handoffCounters:q,identity:handoffs[0].identity,checkpoint:h,reservation:result.reservation},raw:{post:b64(proof.post),network:b64(Uint8Array.from(result.actor.network))},cleanup:true};
