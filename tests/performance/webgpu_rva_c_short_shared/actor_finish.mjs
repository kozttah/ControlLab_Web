 if(["cancel","device_loss","bad_pack"].includes(mode)){
   const expected={cancel:"cancelled",device_loss:"device_lost",bad_pack:"invalid_readback"}[mode];
   check(result.status==="failed"&&result.reason===expected&&faultHit&&epochPackets.length===1&&handoffs.length===1,"rb_actual_fault");
   const retained=epochPackets[0],h=result.actor?.checkpoint;
   check(h?.epoch===1&&h.clock===retained.clock&&h.digest===retained.checkpoint_digest&&sameBytes(Uint8Array.from(result.actor.network),lastPack.slice(0,4056)),"rb_fault_prior_retained");
   const proof=await observer.fault(events,actualWrites,actualReads,errors,mode);
   return {...base,loss_profile:fx.lossProfile,fault:{mode,reason:expected,actual:true,retained_epoch:1,clock:h.clock,cleanup:true,proof},actor:{checkpoint:h},raw:{network:b64(Uint8Array.from(result.actor.network))},cleanup:true};
 }
 check(result.status==="complete"&&result.reason===null&&result.actorStatus.state==="complete"&&result.actorStatus.committed===2&&result.actorStatus.trained_epochs===2&&handoffs.length===2&&epochPackets.length===2,"rb_success_state");
 const proof=observer.finish(events,actualWrites,actualReads,errors);
 check(sameBytes(proof.post,handoffs[1].witness),"rb_post_handoff_callback");
 const final=epochPackets[1],h=result.actor.checkpoint;
 check(h.digest===final.checkpoint_digest&&result.actorStatus.checkpoint_digest===h.digest&&sameBytes(Uint8Array.from(result.actor.network),lastPack.slice(0,4056)),"rb_published_after_seal");
 const a=result.counters.actor,q=result.counters.handoff,shared=fx.lossProfile==="RBC";
 const perBatch=fx.lossProfile==="C"?88:93,expectedDispatch=2*(24*perBatch+1+(opt.audit?60:0));
 check(a.teacherTransferred===true&&a.teacherUploads===0&&a.batches===48&&a.updates+a.skipped===48&&a.updates===h.clock&&a.writes===7+(shared?2:0)&&a.uploadBytes===4056+2*(4*rows+416)+(shared?8:0)&&a.buffersCreated===(opt.audit?18:16)+(shared?2:0)&&a.buffersDestroyed===(opt.audit?19:17)+(shared?2:0)&&a.pipelineCreates===(opt.audit?22:19)&&a.maps===proof.native.actorMaps&&a.dispatches===proof.native.actorDispatches&&a.dispatches===expectedDispatch&&a.copies===proof.native.actorCopies&&a.submits===proof.native.actorSubmits&&a.copyBytes===proof.native.actorDownloaded&&a.auditReads===(opt.audit?24:0)&&a.auditBytes===(opt.audit?24*1661728:0),"rb_actor_counts");
 check(q.buffersCreated===4&&q.buffersDestroyed===3&&q.allocatedBytes===36*rows+32+1292+witnessSize&&q.teacherTransfers===1&&q.dispatches===3&&q.pipelineCreates===2&&q.submits===2&&q.copies===10&&q.copyBytes===2*witnessSize&&q.downloadBytes===2*witnessSize&&q.maps===2&&q.writes===0&&q.uploadBytes===0&&q.seals===2,"rb_handoff_counts");
 return {...base,loss_profile:fx.lossProfile,actor:{native:proof.native,epochs:epochPackets,counters:a,handoffCounters:q,identity:handoffs[0].identity,checkpoint:h,reservation:result.reservation},raw:{post:b64(proof.post),network:b64(Uint8Array.from(result.actor.network))},cleanup:true};
