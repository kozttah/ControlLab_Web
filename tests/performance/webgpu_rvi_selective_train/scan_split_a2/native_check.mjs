// F9 exact transaction verifier, independent of trainer counters.
export const N=1536,V=96,S=N+V,P=323,C=256,PACK=16936;
export const GREEDY=[["score_lanes",5],["reduce_initial",1],["selected_vjp",1],["score_lanes",3],["reduce_final",1],["selected_vjp",1],["pack_witness",1]];
const sum=x=>x.reduce((a,b)=>a+b,0);
function check(v,label){if(!v)throw Error(label);}
function eq(a,b,label){check(JSON.stringify(a)===JSON.stringify(b),label);}
const count=(a,k)=>a.filter(e=>e[0]===k).length;
export function createVerifier(k,updates) {
 check([70,79,90].includes(k)&&[2,40].includes(updates),"native cell roster");
 const sizes=[4+32*C,4*(k+366),112*C,512*C,180*C,8*(k+46),400*C,6*S*4,28*S*4,28*S*4,N*4,N*4,(3*P+64)*4,64*P*4,P*4,128,128,PACK,PACK,400*S,36*S];
 const usages=[136,136,132,9,128,136,132,140,140,140,140,140,140,140,140,140,9,140,9,140,140];
 let ids,bs,ordinal=0;
 const cumulative={buffers:21,allocatedBytes:sum(sizes),pipelines:10,submits:0,dispatch:0,copies:0,copyBytes:0,maps:0,downloadBytes:0,writes:0,uploadBytes:0,teacherChunks:0,teacherDispatches:0,witnessDispatches:0,validatorDispatches:0,minibatches:0,progressPackets:0,progressBytes:0,checkpointReads:0,checkpointBytes:0,diagnosticReads:0,diagnosticBytes:0,witnessDiagnosticReads:0,witnessDiagnosticBytes:0,teacherRetentions:0,frozenCopies:0};
 function expectedTrace(full,active,first){
  const expected=[],writes=[];
  const cp=(a,ao,b,bo,n)=>[ids[a],ao,ids[b],bo,n];
  const dis=(entry,binding,x,y=1)=>[entry,bs[binding],x,y,1];
  function add(kind,ds,cs,map=null,order=null){expected.push({kind,ds,cs,map,order});}
  if(first)writes.push([ids[1],0,sizes[1],0],[ids[5],0,sizes[5],0],[ids[7],0,sizes[7],0],[ids[12],0,sizes[12],0],[ids[15],0,128,0]);
  writes.push([ids[15],0,128,0]);
  add("freeze",[],[cp(12,0,1,(k+43)*4,P*4)]);
  const end=full?S:N;
  let chunks=0;
  function progress(scan,prefix=0){
   if(scan)writes.push([ids[15],0,8,0]);
   add(scan?"teacher_progress":"reg_progress",scan?[dis("validate_meta_rows",2,Math.ceil(prefix/64)),dis("scan",3,1)]:[],[cp(15,0,16,0,128)],[ids[16],128]);
  }
  for(let off=0;off<end;off+=C){
   const n=Math.min(C,end-off);chunks++;
   writes.push([ids[0],0,4,0],[ids[15],96,4,0]);
   add("teacher",GREEDY.map(([e,y],i)=>dis(e,i===6?1:0,Math.ceil(n/64),y)),
    [cp(7,off*24,0,4,n*24),cp(2,0,8,off*96,n*96),cp(2,n*96,8,(24*S+4*off)*4,n*16),cp(6,0,19,off*400,n*400)],
    null,["copy",...Array(7).fill("dispatch"),"copy","copy","copy"]);
   if(chunks%5===0||off+n===end)progress(true,off+n);
  }
  if(full){
   writes.push([ids[11],0,active*4,0]);
   const batches=Math.ceil(active/64);
   for(let j=0;j<batches;j++){
    writes.push([ids[15],8,20,0]);add("minibatch",[dis("regression",4,1),dis("adam",5,Math.ceil(P/64))],[]);
    if((j+1)%5===0||j+1===batches)progress(false);
   }
   add("checkpoint",[dis("pack",6,Math.ceil(PACK/4/64))],[cp(17,0,18,0,PACK)],[ids[18],PACK]);
   add("retain",[],[cp(8,0,9,0,28*S*4)]);
  }
  for(let off=0;off<end;off+=C){
   const n=Math.min(C,end-off);
   add("boundary",[],[cp(8,off*96,3,0,n*96),cp(8,(24*S+4*off)*4,3,n*96,n*16),cp(19,off*400,3,n*112,n*400)],[ids[3],512*n]);
   add("witness_boundary",[],[cp(20,off*36,3,0,n*36)],[ids[3],36*n]);
  }
  return {expected,writes,chunks};
 }
 function verify(t,event){
  const first=ordinal===0,full=ordinal<updates;
  check(event.ordinal===ordinal&&event.kind===(full?"update":"final"),"native boundary ordinal");
  check(t.length<4096&&!count(t,"sync_pipeline")&&!count(t,"indirect")&&!count(t,"destroy")&&!count(t,"device_destroy"),"native boundary integrity");
  if(first){
   const created=t.filter(e=>e[0]==="new");ids=created.map(e=>e[1]);eq(created.map(e=>e.slice(2)),sizes.map((n,i)=>[n,usages[i],false]),"native allocation roster");
   const bindings=t.filter(e=>e[0]==="bind");bs=bindings.map(e=>e[1]);const bind=list=>list.map((j,b)=>[b,ids[j],0,-1]);
   eq(bindings.map(e=>e[2]),[[0,1,2,4,5,6],[0,1,2,4,6,15,20],[8,7,1,19,20,15,13],[8,9,10,15,7,1,19,13],[7,8,10,11,12,1,13,15],[12,13,14,15],[12,8,17,15]].map(bind),"native binding layout");
   eq(t.filter(e=>e[0]==="pipeline").map(e=>e[1]),["score_lanes","reduce_initial","reduce_final","selected_vjp","pack_witness","validate_meta_rows","scan","regression","adam","pack"],"native pipelines");
   check(count(t,"device")===1&&count(t,"module")===9&&count(t,"compile_info")===9,"native init");
  }else check(["new","device","bind","module","compile_info","pipeline"].every(k=>count(t,k)===0),"resident unchanged");
  const active=event.progress.active;
  check(Number.isSafeInteger(active)&&active>P&&active<=N,"active count");
  const q=expectedTrace(full,active,first);
  eq(t.filter(e=>e[0]==="write").map(e=>e.slice(1)),q.writes,"native writes exact");
  const submissions=t.filter(e=>e[0]==="submit");
  check(submissions.length===q.expected.length&&count(t,"encoder")===submissions.length,"native transaction count");
  let prev=-1;
  const tr={submits:0,dispatch:0,copies:0,copyBytes:0,maps:0,downloadBytes:0,writes:q.writes.length,uploadBytes:sum(q.writes.map(e=>e[2])),
   teacherChunks:q.chunks,teacherDispatches:q.chunks*6,witnessDispatches:q.chunks,validatorDispatches:0,minibatches:full?Math.ceil(active/64):0,
   progressPackets:0,progressBytes:0,checkpointReads:0,checkpointBytes:0,diagnosticReads:0,diagnosticBytes:0,witnessDiagnosticReads:0,witnessDiagnosticBytes:0,
   teacherRetentions:full?1:0,frozenCopies:1};
  for(let i=0;i<submissions.length;i++){
   const sub=submissions[i],idx=t.indexOf(sub),enc=sub[1],ex=q.expected[i];
   check(sub.length===2&&idx>prev,"native encoder submit");
   const ops=t.slice(prev+1,idx).filter(e=>["dispatch","copy"].includes(e[0]));
   check(ops.every(e=>e[1]===enc),"native encoder isolation");
   eq(ops.filter(e=>e[0]==="dispatch").map(e=>e.slice(2)),ex.ds,"native dispatch order and binding");
   eq(ops.filter(e=>e[0]==="copy").map(e=>e.slice(2)),ex.cs,"native copies exact");
   eq(ops.map(e=>e[0]),ex.order??[...Array(ex.ds.length).fill("dispatch"),...Array(ex.cs.length).fill("copy")],"native transaction path");
   const next=i+1<submissions.length?t.indexOf(submissions[i+1]):t.length;
   const maps=t.slice(idx+1,next).filter(e=>["map","range","unmap"].includes(e[0]));
   const want=ex.map?[["map",ex.map[0],1,0,ex.map[1]],["range",ex.map[0],0,ex.map[1]],["unmap",ex.map[0]]]:[];
   eq(maps,want,"no intermediate readback");
   tr.submits++;tr.dispatch+=ex.ds.length;tr.copies+=ex.cs.length;tr.copyBytes+=sum(ex.cs.map(v=>v[4]));
   if(ex.map){tr.maps++;tr.downloadBytes+=ex.map[1];}
   if(ex.kind==="teacher_progress")tr.validatorDispatches++;
   if(ex.kind==="teacher_progress"||ex.kind==="reg_progress"){tr.progressPackets++;tr.progressBytes+=128;}
   if(ex.kind==="checkpoint"){tr.checkpointReads++;tr.checkpointBytes+=PACK;}
   if(ex.kind==="boundary"){tr.diagnosticReads++;tr.diagnosticBytes+=ex.map[1];}
   if(ex.kind==="witness_boundary"){tr.witnessDiagnosticReads++;tr.witnessDiagnosticBytes+=ex.map[1];}
   prev=idx;
  }
  for(const [key,val] of Object.entries(tr))cumulative[key]+=val;
  ordinal++;
  return tr;
 }
 function close(t){
  check(ordinal===updates+1,"all native boundaries");
  eq(t.filter(e=>e[0]==="destroy").map(e=>e[1]).sort((a,b)=>a-b),ids.slice().sort((a,b)=>a-b),"native cleanup");
  check(count(t,"device_destroy")===1&&t.every(e=>["destroy","device_destroy"].includes(e[0])),"native no hidden final work");
  check(cumulative.teacherChunks===updates*7+6&&cumulative.teacherDispatches===6*cumulative.teacherChunks&&cumulative.witnessDispatches===cumulative.teacherChunks&&cumulative.checkpointReads===updates&&cumulative.validatorDispatches===2*(updates+1),"native all work");
  return {...cumulative};
 }
 return {verify,close,ids:()=>ids};
}
