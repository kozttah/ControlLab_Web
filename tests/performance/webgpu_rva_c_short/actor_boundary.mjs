  ...(opt.audit?{onAuditBlock:async(e,b,words)=>{
   const w=sourceCheck();
   check(w.status.checkpoint_digest===sourceFinal.digest&&w.status.clock===960,"source_unchanged_during_actor");
   check(words instanceof Uint32Array&&words.byteLength===1661728&&e===epochPackets.length+1,"c_block");
   const raw=bytes(words),hash=await observer.block(events,actualWrites,actualReads,e,b,raw,errors);
   const ordinal=43+(e-1)*12+b;
   await transferBoundary(ordinal,{ordinal,kind:"actor_audit",epoch:e,block:b,sha256:hash},raw);
  }}:{}),
  onActorBoundary:async e=>{
   const w=sourceCheck();
   check(w.status.checkpoint_digest===sourceFinal.digest&&w.status.clock===960,"source_unchanged_during_actor");
   check(e.epoch===epochPackets.length+1&&e.order instanceof Uint32Array&&e.order.length===rows&&e.pack instanceof Uint8Array&&e.pack.length===9688&&e.staged===(e.epoch===2),"actual_rb_boundary");
   check(e.actorStatus.committed===1&&e.actorStatus.trained_epochs===e.epoch&&e.actorStatus.state===(e.epoch===2?"awaiting_post_seal":"ready"),"rb_staged");
   check(e.audit===undefined,"actor_audit_mode");
   const packet={epoch:e.epoch,order:bytes(e.order),pack:bytes(e.pack)};
   const native=await observer.epoch(events,actualWrites,actualReads,packet,errors);
   check(native.clock===e.checkpoint.clock,"rb_native_clock");
   const h=e.checkpoint.history[e.epoch-1];
   check(h.pack_sha256===native.proof.pack_sha&&JSON.stringify(h.audit_sha256)===JSON.stringify(native.proof.audit_hashes),"rb_actual_commit_link");
   if(e.epoch===1)check(sameBytes(native.pre,handoffs[0].witness),"rb_native_pre_callback");
   const arrays=[...(native.pre?[native.pre]:[]),packet.order,packet.pack];
   const raw=new Uint8Array(arrays.reduce((s,a)=>s+a.byteLength,0));let offset=0;
   for(const a of arrays){raw.set(a,offset);offset+=a.byteLength;}
   const ordinal=40+e.epoch;
   const meta={ordinal,kind:"actor",epoch:e.epoch,clock:native.clock,sha256:await sha(raw),proof:native.proof,checkpoint_digest:e.checkpoint.digest};
   await transferBoundary(ordinal,meta,raw);
   epochPackets.push({epoch:e.epoch,clock:native.clock,checkpoint_digest:e.checkpoint.digest,pack_sha:native.proof.pack_sha,audit_hashes:native.proof.audit_hashes});
   lastPack=packet.pack;events.length=actualWrites.length=actualReads.length=0;actorFirst=true;
  },
  onActorProgress:p=>{check(p.epoch>=1&&p.epoch<=2,"rb_natural_epoch");if(mode==="cancel"&&p.epoch===1){faultHit=true;ctl.abort();}},
