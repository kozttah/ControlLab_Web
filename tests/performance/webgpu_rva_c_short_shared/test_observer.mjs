// Structural synthetic trace only; deliberately not GPU execution.
// Appended to compose_native() in a temporary directory by pytest.
import {test} from "node:test";
import assert from "node:assert/strict";
const Lmock={
 allocations:[["teacher",55224,132],["sealStatus",32,132],["modelWitness",1292,132],["sealMap",66560,9]],
 bindings:[["sourceSplit","sourceCurrent","sourceActive","teacher"],["sourceSplit","sourceCurrent","sourceActive","sourceModel","sourceNetwork","teacher","sealStatus","modelWitness"]],
 pipelines:["rva_compact","rva_validate_source"],sealRole:"sealMap",
 pre:{transactions:[[["dispatch","rva_compact",0,24,1,1],["dispatch","rva_validate_source",1,1,1,1],["copy","teacher",0,"sealMap",0,55224],["copy","sourceActive",0,"sealMap",55224,6136],["copy","sourceNetwork",0,"sealMap",61360,3876],["copy","modelWitness",0,"sealMap",65236,1292],["copy","sealStatus",0,"sealMap",66528,32]]]}
};
async function mockFirstBlock(profile="C"){
 const shared=profile==="RBC";
 const ids=Array.from({length:21},(_,i)=>i+1),roles=Object.fromEntries(sourceRoles.map((r,i)=>[r,ids[i]]));
 const events=[],writes=[],reads=[];
 let next=22;
 // Allocation/bind roster is a test fixture assembled from the observer's declared
 // source inventory; independent choreography/length checks and adversarial mutations below.
 for(const [name,size,use] of Lmock.allocations.concat(roleSpecs(1534,true,profile))){
  roles[name]=next++;events.push(["new",roles[name],size,use,false]);
 }
 const bind=a=>a.map((r,i)=>Array.isArray(r)?[r[0],roles[r[1]],0,-1]:[i,roles[r],0,-1]);
 const write=(r,n,value=0)=>{events.push(["write",roles[r],0,n,0]);const b=new Uint8Array(n);if(value)new DataView(b.buffer).setUint32(0,value,true);writes.push({index:events.length-1,buffer:roles[r],bytes:b});};
 write("network",4056);if(shared){write("scorePhaseRB",4);write("scorePhaseC",4,1);}
 const nativeEntry=n=>shared&&["actor_c_score","actor_rb_shared_score"].includes(n)?"actor_shared_score":n;
 const pipelineRows=[...Lmock.pipelines.map((n,i)=>[n,Lmock.bindings[i]]),...pipelineSpecs(true,profile)];
 const pipes={};
 for(const [n,b] of pipelineRows){
  pipes[n]=next++;
  if(n==="actor_rb_shared_score")events.push(["bind",pipes[n],bind(b)]);
  else events.push(["module"],["compile_info"],["bind",pipes[n],bind(b)],["pipeline",nativeEntry(n)]);
 }
 const enc=next++;events.push(["encoder",enc]);
 for(const a of Lmock.pre.transactions[0]){
  events.push(a[0]==="dispatch"?["dispatch",enc,a[1],pipes[a[1]],...a.slice(3)]:["copy",enc,roles[a[1]],a[2],roles[a[3]],a[4],a[5]]);
 }
 events.push(["submit",enc],["map",roles.sealMap,1,0,66560],["range",roles.sealMap,0,66560]);
 reads.push({index:events.length-1,buffer:roles.sealMap,bytes:new Uint8Array(66560)});events.push(["unmap",roles.sealMap]);
 write("permutation",6136);write("progress",224);write("corrections",192);
 const actorEncoder=next++;events.push(["encoder",actorEncoder]);
 const add=(n,x)=>events.push(["dispatch",actorEncoder,nativeEntry(n),pipes[n],x,1,1]);
 for(let b=0;b<2;b++){
  if(b===0)add("actor_c_clear",64);
  add("actor_c_pre",16);
  if(shared)for(const [n,x] of [["actor_rb_forward",1],["actor_rb_shared_score",1],["actor_rb_r_vjp",1],["actor_rb_b_vjp",1],["actor_rb_reduce",6],["actor_rb_decide",1]])add(n,x);
  else add("actor_c_zero_rb",16);
  add("actor_c_rollout",1);add("actor_c_scan",1);add("actor_c_init",6);
  for(let t=0;t<16;t++){
   add("actor_c_forward",1);add("actor_c_score",1);add("actor_c_vjp",1);add("actor_c_accumulate",6);add("actor_c_stats",1);
  }
  add("actor_c_finish",1);add("actor_c_combine",1);add("actor_adam",6);add("actor_c_post",22);add("actor_advance",1);
 }
 events.push(["copy",actorEncoder,roles.audit,0,roles.auditMap,0,1661728],["submit",actorEncoder],["map",roles.auditMap,1,0,1661728],["range",roles.auditMap,0,1661728]);
 const raw=new Uint8Array(1661728);raw[0]=5;reads.push({index:events.length-1,buffer:roles.auditMap,bytes:raw.slice()});events.push(["unmap",roles.auditMap]);
 const observer=createCObserver(1534,Lmock,true,ids,await sha(new Uint8Array(4056)),["0".repeat(64),"0".repeat(64)],profile);
 return {observer,events,writes,reads,raw,roles,pipes};
}
async function verifyMock(m,e=1,b=0,raw=m.raw){return await m.observer.block(m.events,m.writes,m.reads,e,b,raw,0);}
test("mock C first audit block exact trace and discarded bytes",async()=>{
 const m=await mockFirstBlock();
 assert.equal(m.events.filter(e=>e[0]==="dispatch"&&e[2]==="actor_adam").length,2);
 assert.equal(await verifyMock(m),await sha(m.raw));
 assert.equal(m.reads.length,1); // only preseal remains; no retained whole-block readback
 await assert.rejects(verifyMock(m),/c_block/); // duplicate
});
test("mock C rejects wrong epoch, skipped block, extra Adam and wrong workgroup",async()=>{
 const a=await mockFirstBlock();await assert.rejects(verifyMock(a,2,0),/c_block/);
 const b=await mockFirstBlock();await assert.rejects(verifyMock(b,1,1),/c_block/);
 const c=await mockFirstBlock();const ix=c.events.findIndex(e=>e[0]==="dispatch"&&e[2]==="actor_adam");c.events.splice(ix,0,c.events[ix].slice());await assert.rejects(verifyMock(c),/c_chronology/);
 const d=await mockFirstBlock();d.events.find(e=>e[0]==="dispatch"&&e[2]==="actor_c_vjp")[4]=2;await assert.rejects(verifyMock(d),/c_chronology/);
});
test("mock C rejects short/changed actual audit map",async()=>{
 const m=await mockFirstBlock();await assert.rejects(verifyMock(m,1,0,m.raw.subarray(0,8)),/c_block/);
 const n=await mockFirstBlock();n.reads.at(-1).bytes[0]^=1;await assert.rejects(verifyMock(n),/c_actual_audit/);
});

// The two phase bind IDs must use one native shared evaluator.
test("RBC first block uses one shared evaluator with immutable phase buffers",async()=>{
 const m=await mockFirstBlock("RBC");
 assert.equal(m.events.filter(e=>e[0]==="pipeline"&&e[1]==="actor_shared_score").length,1);
 assert.equal(m.events.filter(e=>e[0]==="dispatch"&&e[2]==="actor_shared_score"&&e[3]===m.pipes.actor_rb_shared_score).length,2);
 assert.equal(m.events.filter(e=>e[0]==="dispatch"&&e[2]==="actor_shared_score"&&e[3]===m.pipes.actor_c_score).length,32);
 assert.equal(await verifyMock(m),await sha(m.raw));
});
test("RBC rejects changed phase value/dispatch bind, duplicate shared pipeline, late phase writes",async()=>{
 let m=await mockFirstBlock("RBC");m.writes.find(w=>w.buffer===m.roles.scorePhaseC).bytes[0]=0;
 await assert.rejects(verifyMock(m),/c_phase_write/);
 m=await mockFirstBlock("RBC");m.events.find(e=>e[0]==="dispatch"&&e[2]==="actor_shared_score")[3]=m.pipes.actor_c_score;
 await assert.rejects(verifyMock(m),/c_chronology/);
 m=await mockFirstBlock("RBC");m.events.push(["pipeline","actor_shared_score"]);
 await assert.rejects(verifyMock(m),/c_pipelines/);
 m=await mockFirstBlock("RBC");m.events.push(["write",m.roles.scorePhaseRB,0,4,0]);
 await assert.rejects(verifyMock(m),/c_immutable/);
});
