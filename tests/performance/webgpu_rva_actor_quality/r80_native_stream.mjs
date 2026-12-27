// Appended only to exact pinned historical compose observer helper prefix.
// One actor epoch's events/readbacks at a time; aggregate summaries only.
export function createR80Observer(rows, layout, audit, sourceIds, expectedInit, orderHashes) {
  need([1534,1535].includes(rows)&&orderHashes.length===80,"r80_native_roster");
  actorSizes[0]=36*rows;actorSizes[1]=4*rows;actorSizes[10]=actorSizes[11]=448800+144*(rows-1534);
  const witnessSize=40*rows+5200;
  let roles=null,actorIds=null,newIds=null,bindings=null,preBytes=null,epoch=0,clock=0;
  const epochs=[];
  const metrics={actorDispatches:0,actorMaps:0,actorDownloaded:0,actorUploads:4056};
  const immutable=new Set(sourceIds);
  function sealedWrites(events) {
    need(select(events,"write").every(e=>!immutable.has(e[1]))&&select(events,"copy").every(e=>!immutable.has(e[4])),"source_teacher_immutable");
  }
  return {
    async epoch(events,writes,reads,packet,errors){
      need(errors===0&&packet.epoch===epoch+1&&epoch<80,"epoch_native_identity");
      let at=0;
      if(!roles){
        ({roles,actorIds,newIds}=rolesFor(sourceIds,events,layout,audit));
        immutable.add(roles.teacher);
        bindings=checkBindings(events,roles,actorIds,layout,audit);
        const pipes=[...layout.pipelines,...entries.slice(0,audit?8:6)];
        eq(select(events,"pipeline").map(e=>e[1]),pipes,"r80_pipeline_roster");
        need(count(events,"module")===pipes.length&&count(events,"compile_info")===pipes.length&&count(events,"device")===0&&count(events,"sync_pipeline")===0&&count(events,"indirect")===0,"r80_native_compiles");
        const orderWrites=select(events,"write").filter(e=>e[1]===roles.order);
        need(orderWrites.length===1,"initial_order_upload");
        at=events.indexOf(orderWrites[0]);
        const initWrites=writes.filter(w=>w.index<at);
        need(initWrites.length===1&&initWrites[0].buffer===roles.network&&initWrites[0].bytes.length===4056&&await sha(initWrites[0].bytes)===expectedInit,"r80_actor_init");
        const pre=events.slice(0,at).filter(e=>!["new","module","compile_info","pipeline","bind","write"].includes(e[0]));
        const seal=checkSeal(pre,reads.filter(r=>r.index<at),[],roles,bindings.handoff,layout,false,witnessSize);
        preBytes=seal.bytes;
      }
      sealedWrites(events);
      const segment=events.slice(at),w=writes.filter(a=>a.index>=at),r=reads.filter(a=>a.index>=at);
      need(segment.every(e=>!["new","pipeline","bind","module","compile_info","device","destroy","device_destroy"].includes(e[0])),"r80_actor_resident_epoch");
      need(packet.order instanceof Uint8Array&&packet.order.length===4*rows&&packet.pack instanceof Uint8Array&&packet.pack.length===5472&&await sha(packet.order)===orderHashes[epoch],"r80_actual_order");
      need(w.length===3&&equal(w[0].bytes,packet.order),"r80_order_bytes");
      const pr=new Uint32Array(packet.pack.buffer,packet.pack.byteOffset+4*338*4,16);
      const result={epoch:epoch+1,clock:pr[2],updates:pr[6],skipped:pr[7],batches:pr[5],bytes:packet.pack,audit:audit?new Uint32Array(packet.audit.buffer,packet.audit.byteOffset,packet.audit.byteLength/4):undefined};
      const trace=convertEpoch(segment,w,r,actorIds,bindings.actor,true);
      const proof=await verifyR2(trace,audit,epoch+1,result,orderHashes[epoch],clock,rows);
      clock=result.clock;epoch++;epochs.push(proof);
      metrics.actorDispatches+=proof.dispatches;metrics.actorMaps+=proof.maps;metrics.actorDownloaded+=proof.downloaded;metrics.actorUploads+=proof.uploaded;
      return {proof,pre:epoch===1?preBytes:null,clock};
    },
    faultFinish(events,writes,reads,errors){
      need(epoch===80&&errors===0&&roles,"r80_post_fault_roster");
      sealedWrites(events);
      const tail=events.filter(e=>!["destroy","device_destroy"].includes(e[0]));
      const post=checkSeal(tail,reads,writes,roles,bindings.handoff,layout,true,witnessSize);
      let expected=preBytes.slice();new Uint32Array(expected.buffer)[(witnessSize-32)/4+5]=1;
      need(equal(expected,post.bytes),"r80_actual_corrupt_post_seal");
      eq(select(events,"destroy").map(e=>e[1]).sort((a,b)=>a-b),[...sourceIds,...newIds].sort((a,b)=>a-b),"r80_fault_cleanup");
      need(count(events,"device_destroy")===1,"r80_fault_device");
    },
    cancelFinish(events,writes,reads,errors){
      need(epoch===1&&errors===0&&roles&&writes.length===0&&reads.length===0,"r80_cancel_roster");
      need(events.every(e=>["destroy","device_destroy"].includes(e[0])),"r80_cancel_no_next_epoch");
      eq(select(events,"destroy").map(e=>e[1]).sort((a,b)=>a-b),[...sourceIds,...newIds].sort((a,b)=>a-b),"r80_cancel_cleanup");
      need(count(events,"device_destroy")===1,"r80_cancel_device");
    },
    finish(events,writes,reads,errors){
      need(epoch===80&&errors===0&&roles,"r80_native_final");
      sealedWrites(events);
      const tail=events.filter(e=>!["destroy","device_destroy"].includes(e[0]));
      const post=checkSeal(tail,reads,writes,roles,bindings.handoff,layout,true,witnessSize);
      need(equal(preBytes,post.bytes),"r80_source_teacher_frozen");
      const all=[...sourceIds,...newIds].sort((a,b)=>a-b);
      eq(select(events,"destroy").map(e=>e[1]).sort((a,b)=>a-b),all,"r80_native_cleanup_exact");
      need(count(events,"device_destroy")===1,"r80_one_device_close");
      return {post:post.bytes,native:{...metrics,allocations:newIds.length,deviceDestroyed:1,teacherUploads:0,transferredTeacher:1},epochs};
    }
  };
}
