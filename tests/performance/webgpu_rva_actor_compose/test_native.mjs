// Offline synthetic observer fixtures only, explicitly NOT native GPU evidence.
import {verifyComposition} from "./compose_native.mjs";
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
const fx=JSON.parse(readFileSync(0,"utf-8")),layout=JSON.parse(readFileSync(new URL("./COMPOSE_LAYOUT.json",import.meta.url),"utf-8"));
const decode=s=>Uint8Array.from(Buffer.from(s,"base64"));
const actor=["teacher","order","network","sampleGradient","sampleLoss","gradient","progress","bias","pack","read","audit","auditRead"];
const sizes=[55224,6136,4056,86528,768,1352,64,192,5472,5472,448800,448800],uses=[132,136,136,128,128,128,136,136,140,9,132,9];
const entries=["actor_forward_vjp","actor_reduce","actor_decide","actor_adam","actor_advance","actor_pack","actor_audit_pre","actor_audit_post"];
const bindings=[[1,2,3,4,5,7],[4,6,7],[6,5,7],[3,6,8,7],[7],[3,6,7,9],[3,7,11],[3,6,7,11]];
const source=["sourceInput","sourceModel","sourceKernel","sourceRead","sourceScratch","sourcePhysics","sourceMetadata","sourceSplit","sourceCurrent","sourcePrevious","sourceActive","sourceOrder","sourceNetwork","sourceSampleGradient","sourceGradient","sourceProgress","sourceProgressRead","sourcePack","sourcePackRead","sourceFullMeta","sourceWitness"];
function fixture(audit){
 const sourceIds=source.map((_,i)=>i+1),roles=Object.fromEntries(source.map((s,i)=>[s,i+1]));
 let next=21,bind=7,enc=2221,events=[],writes=[],reads=[],epochPackets=[];
 const add=(r,n,u)=>{roles[r]=++next;events.push(["new",next,n,u,false]);};
 const pipe=(e,b)=>{events.push(["module"],["compile_info"],["bind",++bind,b.map((id,i)=>[i,id,0,-1])],["pipeline",e]);return bind;};
 const write=(r,v)=>{writes.push({index:events.length,buffer:roles[r],bytes:v});events.push(["write",roles[r],0,v.length,0]);};
 const read=(r,v)=>{events.push(["map",roles[r],1,0,v.length],["range",roles[r],0,v.length]);reads.push({index:events.length-1,buffer:roles[r],bytes:v});events.push(["unmap",roles[r]]);};
 const start=()=>{events.push(["encoder",++enc]);};
 const submit=()=>events.push(["submit",enc]);
 const dis=(e,b,x,y=1,z=1)=>events.push(["dispatch",enc,e,b,x,y,z]);
 const copy=(a,ao,b,bo,n)=>events.push(["copy",enc,roles[a],ao,roles[b],bo,n]);
 for(const a of layout.allocations)add(...a);
 const hs=layout.pipelines.map((name,i)=>pipe(name,layout.bindings[i].map(r=>roles[r])));
 const seal=new Uint8Array(66560);
 function seals(post){
  const n=post?layout.post:layout.pre;
  for(const tx of n.transactions){start();for(const x of tx){if(x[0]==="dispatch")dis(x[1],hs[x[2]],x[3],x[4],x[5]);else copy(...x.slice(1));}submit();}
  read("sealMap",seal.slice());
 }
 seals(false);
 const n=audit?12:10;
 for(let i=1;i<n;i++)add(actor[i],sizes[i],uses[i]);
 write("network",decode(fx.initial));
 const ab=entries.slice(0,audit?8:6).map((e,i)=>pipe(e,(audit&&i===0?[...bindings[0],11]:bindings[i]).map(j=>roles[actor[j-1]])));
 for(let i=0;i<2;i++){
  const order=decode(fx.orders[i]);write("order",order);
  const pr=new Uint32Array(16);pr[0]=1534;pr[2]=pr[3]=i*24;new Float32Array(pr.buffer)[10]=1e30;
  write("progress",new Uint8Array(pr.buffer));
  const bc=Float32Array.from({length:48},(_,j)=>Math.fround(1-(j%2?.999:.9)**(i*24+Math.floor(j/2)+1)));
  write("bias",new Uint8Array(bc.buffer));start();
  for(let j=0;j<24;j++){
   if(audit)dis(entries[6],ab[6],16);
   dis(entries[0],ab[0],1);dis(entries[1],ab[1],6);dis(entries[2],ab[2],1);dis(entries[3],ab[3],6);
   if(audit)dis(entries[7],ab[7],16);
   dis(entries[4],ab[4],1);
  }
  dis(entries[5],ab[5],22);copy("pack",0,"read",0,5472);submit();
  const pack=new Uint8Array(5472),p=new Uint32Array(pack.buffer,4*338*4,16);p.set([1534,1534,(i+1)*24,i*24,0,24,24,0]);
  read("read",pack.slice());let witness=null;
  if(audit){start();copy("audit",0,"auditRead",0,448800);submit();witness=new Uint8Array(448800);read("auditRead",witness.slice());}
  epochPackets.push({epoch:i+1,end:events.length,order,pack,audit:witness});
 }
 seals(true);for(let i=1;i<=next;i++)events.push(["destroy",i]);events.push(["device_destroy"]);
 return {events,writes,reads,sourceIds,epochPackets,layout,audit,errors:0};
}
for(const audit of [false,true]){
 const t=fixture(audit),proof=await verifyComposition(t);
 assert.equal(proof.native.actorDispatches,audit?338:242);
 assert.equal(proof.native.actorMaps,audit?4:2);
 assert.equal(proof.native.teacherUploads,0);
 for(const mutation of ["teacher_write","wrong_binding","changed_seal","hidden_copy","duplicate_destroy"]){
  const f=fixture(audit);
  if(mutation==="teacher_write")f.events[f.events.findIndex(e=>e[0]==="write")][1]=22;
  if(mutation==="wrong_binding")f.events.find(e=>e[0]==="bind")[2][0][1]=1;
  if(mutation==="changed_seal")f.reads.at(-1).bytes[0]=1;
  if(mutation==="hidden_copy")f.events.find(e=>e[0]==="copy")[4]=22;
  if(mutation==="duplicate_destroy")f.events.push(["destroy",22]);
  await assert.rejects(()=>verifyComposition(f),Error,mutation);
 }
}
console.log("synthetic observer positive2/2 tamper10/10 (not GPU)");
