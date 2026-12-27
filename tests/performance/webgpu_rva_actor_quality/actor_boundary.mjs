  onActorBoundary:async e=>{
   const w=sourceCheck();
   check(w.status.checkpoint_digest===sourceFinal.digest&&w.status.clock===960,"source_unchanged_during_actor");
   check(e.epoch===epochPackets.length+1&&e.order instanceof Uint32Array&&e.order.length===rows&&e.pack instanceof Uint8Array&&e.pack.length===5472&&e.staged===(e.epoch===80),"actual_r80_boundary");
   check(e.actorStatus.committed===(e.epoch===80?79:e.epoch)&&e.actorStatus.trained_epochs===e.epoch&&e.actorStatus.state===(e.epoch===80?"awaiting_post_seal":"ready"),"r80_staged");
   check(opt.audit?e.audit instanceof Uint32Array&&e.audit.byteLength===auditBytes:e.audit===undefined,"actor_audit_mode");
   const packet={epoch:e.epoch,order:bytes(e.order),pack:bytes(e.pack),audit:e.audit?bytes(e.audit):null};
   const native=await observer.epoch(events,actualWrites,actualReads,packet,errors);
   check(native.clock===e.checkpoint.clock,"r80_native_clock");
   const h=e.checkpoint.history[e.epoch-1];
   check(h.pack_sha256===native.proof.pack_sha&&h.audit_sha256===native.proof.audit_sha,"r80_actual_commit_link");
   if(e.epoch===1)check(sameBytes(native.pre,handoffs[0].witness),"r80_native_pre_callback");
   const arrays=[...(native.pre?[native.pre]:[]),packet.order,packet.pack,...(packet.audit?[packet.audit]:[])];
   const raw=new Uint8Array(arrays.reduce((s,a)=>s+a.byteLength,0));let offset=0;
   for(const a of arrays){raw.set(a,offset);offset+=a.byteLength;}
   const ordinal=40+e.epoch;
   // Use a disjoint ordinal range, before the next epoch: only bool ACK.
   const meta={ordinal:ordinal,kind:"actor",epoch:e.epoch,clock:native.clock,sha256:await sha(raw),proof:native.proof,checkpoint_digest:e.checkpoint.digest};
   await transferBoundary(meta.ordinal,meta,raw);
   epochPackets.push({epoch:e.epoch,clock:native.clock,checkpoint_digest:e.checkpoint.digest,pack_sha:native.proof.pack_sha,audit_sha:native.proof.audit_sha});
   lastPack=packet.pack;events.length=actualWrites.length=actualReads.length=0;
  },
  onActorProgress:p=>{if(mode==="cancel"&&p.epoch===1){faultHit=true;ctl.abort();}},
