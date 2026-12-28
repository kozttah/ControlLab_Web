import {install,beginTrace,isSoftware,need,sha} from './native.mjs';
import {prepareActorRBShaders} from './rb.js';
import {prepareSelective} from './selective.js';
import {createActorVIScore} from './score.js';
const exact=(a,b,l)=>need(JSON.stringify(a)===JSON.stringify(b),l);
const bytes=v=>new Uint8Array(v.buffer,v.byteOffset,v.byteLength);
const eq=(a,b)=>a.length===b.length&&a.every((x,i)=>x===b[i]);
const b64=v=>{let chunks=[];for(let i=0;i<v.length;i+=8192)chunks.push(String.fromCharCode(...v.subarray(i,i+8192)));return btoa(chunks.join(""));};
const P=338,PACK=8272;
async function cell(c){
 const n=c.teacher.length,k=c.model.ir.nodes.length,AUDIT=4*(168*n+24+9*P),prepared=prepareSelective(c.model,[0,0],Float32Array.from(c.physics));
 need(n===4&&["B","RB"].includes(c.profile),"canary_fixed_rows");
 const trace=beginTrace(),adapter=await navigator.gpu.requestAdapter();need(isSoftware(adapter),"canary_software_device");
 const d=await adapter.requestDevice(),buf={},ops={},roles=[
  ["model",4*(k+366),136],["physics",8*(k+46),136],["teacher",36*n,136],["permutation",4*n,136],["network",4056,136],
  ["rowGR",86528,128],["rowGB",86528,128],["rowStats",3072,128],["reduced",4056,128],["progress",160,136],
  ["corrections",192,136],["pack",PACK,132],["packMap",PACK,9],["scoreInput",2052,136],["scoreOut",6144,128],["guardMeta",25600,128],
  ["audit",AUDIT,132],["auditMap",AUDIT,9]
 ];
 const bindSpecs=[
 ["actor_rb_forward",["progress","teacher","permutation","network","rowGR","rowGB","scoreInput","model"],"wrrrwwwr"],
 ["actor_rb_r_vjp",["progress","network","rowGR","rowStats","audit"],"wrwww"],
 ["actor_rb_b_vjp",["progress","network","rowGB","rowStats","scoreOut","guardMeta","audit"],"wrwwrrw"],
 ["actor_rb_reduce",["progress","rowGR","rowGB","reduced"],"wrrw"],
 ["actor_rb_decide",["progress","reduced","rowStats"],"wrr"],
 ["actor_adam",["network","reduced","corrections","progress"],"wrrw"],
 ["actor_advance",["progress"],"w"],
 ["actor_rb_pack",["progress","network","reduced","pack"],"wrrw"],
 ["actor_rb_audit_pre",["progress","network","audit"],"wrw"],
 ["actor_rb_audit_post",["progress","network","reduced","rowStats","audit"],"wrrrw"]
 ];
 // The access roster is taken from the producer's exact frozen structural
 // declaration, independently restated and reviewed before any output.
 let score=null,summary;
 try{
  for(const [r,size,usage] of roles)buf[r]=d.createBuffer({size,usage});
  const shaders=prepareActorRBShaders(true,k);
  for(const [entry,names,access] of bindSpecs){
   const module=d.createShaderModule({code:shaders[entry]});
   const info=await module.getCompilationInfo();need(!info.messages.some(x=>x.type==="error"),"canary_compile");
   const layout=d.createBindGroupLayout({entries:Array.from(access,(v,binding)=>({binding,visibility:4,buffer:{type:v==="r"?"read-only-storage":"storage"}}))});
   const pipelineLayout=d.createPipelineLayout({bindGroupLayouts:[layout]});
   const bind=d.createBindGroup({layout,entries:names.map((r,binding)=>({binding,resource:{buffer:buf[r]}}))});
   const pipeline=await d.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}});
   ops[entry]={pipeline,bind};
  }
  score=await createActorVIScore(d,{graphNodes:k,vjp:prepared.modules.vjp,model:buf.model,physics:buf.physics,input:buf.scoreInput,output:buf.scoreOut,guard:buf.guardMeta},{timeoutMs:75000});
  const pr=new Uint32Array(40);pr[0]=n;pr[2]=pr[3]=c.clock;pr[38]=c.profile==="B"?1:2;new Float32Array(pr.buffer)[10]=1e30;
  const bc=Float32Array.from({length:48},(_,i)=>1-(i%2?.999:.9)**(c.clock+Math.floor(i/2)+1));
  const writes=[["model",prepared.stock.buffer],["physics",prepared.physics],["teacher",Float32Array.from(c.teacher.flat())],
   ["permutation",Uint32Array.from({length:n},(_,i)=>i)],["network",Float32Array.from(c.network)],["progress",pr],["corrections",bc]];
  for(const [r,data] of writes)d.queue.writeBuffer(buf[r],0,data);
  const enc=d.createCommandEncoder();
  function pass(e,x){const op=ops[e],p=enc.beginComputePass();p.setPipeline(op.pipeline);p.setBindGroup(0,op.bind);p.dispatchWorkgroups(x,1);p.end();}
  pass("actor_rb_audit_pre",16);pass("actor_rb_forward",1);score.encode(enc,n);
  for(const [entry,x] of [["actor_rb_r_vjp",1],["actor_rb_b_vjp",1],["actor_rb_reduce",6],["actor_rb_decide",1],["actor_adam",6],["actor_rb_audit_post",16],["actor_advance",1],["actor_rb_pack",33]])pass(entry,x);
  enc.copyBufferToBuffer(buf.pack,0,buf.packMap,0,PACK);d.queue.submit([enc.finish()]);
  await buf.packMap.mapAsync(GPUMapMode.READ,0,PACK);const packet=new Uint8Array(buf.packMap.getMappedRange(0,PACK)).slice();buf.packMap.unmap();
  const second=d.createCommandEncoder();second.copyBufferToBuffer(buf.audit,0,buf.auditMap,0,AUDIT);d.queue.submit([second.finish()]);
  await buf.auditMap.mapAsync(GPUMapMode.READ,0,AUDIT);const audit=new Uint8Array(buf.auditMap.getMappedRange(0,AUDIT)).slice();buf.auditMap.unmap();
  const by=k=>trace.events.filter(e=>e[0]===k),id=r=>roles.findIndex(x=>x[0]===r)+1;
  exact(by("new"),roles.map(([_,size,usage],i)=>["new",i+1,size,usage,false]),"canary_buffer_roster");
  const names=[...bindSpecs.map(x=>x[0]),"actor_vi_score"];exact(by("pipeline").map(x=>x[1]),names,"canary_pipeline_roster");
  exact(by("bind").map(x=>x[2]),[...bindSpecs.map(([,r])=>r.map((x,i)=>[i,id(x),0,-1])),[[0,id("scoreInput"),0,-1],[1,id("model"),0,-1],[2,id("scoreOut"),0,-1],[4,id("physics"),0,-1],[5,id("guardMeta"),0,-1]]],"canary_bind_roster");
  const dispatch=[["actor_rb_audit_pre",16],["actor_rb_forward",1],["actor_vi_score",1],["actor_rb_r_vjp",1],["actor_rb_b_vjp",1],["actor_rb_reduce",6],["actor_rb_decide",1],["actor_adam",6],["actor_rb_audit_post",16],["actor_advance",1],["actor_rb_pack",33]].map(([name,x])=>["dispatch",1,name,names.indexOf(name)+1,x,1,1]);
  const timeline=[...writes.map(([r,v])=>["write",id(r),0,v.byteLength,0]),...dispatch,
    ["copy",1,id("pack"),0,id("packMap"),0,PACK],["submit",1],["map",id("packMap"),1,0,PACK],["range",id("packMap"),0,PACK],["unmap",id("packMap")],
    ["copy",2,id("audit"),0,id("auditMap"),0,AUDIT],["submit",2],["map",id("auditMap"),1,0,AUDIT],["range",id("auditMap"),0,AUDIT],["unmap",id("auditMap")]];
  exact(trace.events.filter(e=>["write","dispatch","copy","submit","map","range","unmap"].includes(e[0])),timeline,"canary_chronology");
  need(trace.reads.length===2&&eq(trace.reads[0].bytes,packet)&&eq(trace.reads[1].bytes,audit),"canary_actual_bytes");
  need(trace.writes.length===7&&trace.errors===0&&by("indirect").length===0&&by("sync_pipeline").length===0,"canary_work");
  summary={name:c.name,pack:b64(packet),audit:b64(audit),pack_sha:await sha(packet),audit_sha:await sha(audit),
   native:{upload_sha:await Promise.all(trace.writes.map(w=>sha(w.bytes))),buffers:roles.length,dispatches:dispatch.length,copies:2,maps:2,submits:2,pipelines:names.length,writes:7,
     uploadBytes:writes.reduce((v,[,a])=>v+a.byteLength,0),downloadBytes:PACK+AUDIT,trace_sha:await sha(new TextEncoder().encode(JSON.stringify(timeline)))}};
 }finally{
  score?.close();for(const b of Object.values(buf))b.destroy();d.destroy();
 }
 exact(trace.events.filter(e=>e[0]==="destroy").map(e=>e[1]).sort((a,b)=>a-b),roles.map((_,i)=>i+1),"canary_cleanup");
 need(trace.events.filter(e=>e[0]==="device_destroy").length===1&&trace.errors===0,"canary_device_close");
 return {...summary,cleanup:true};
}
async function run(){install();const f=await fetch('/fixture.json');need(f.ok,"canary_fixture_fetch");const fixtures=await f.json();const records=[];for(const c of fixtures)records.push(await cell(c));return {success:true,software:true,records};}
run().then(result=>postMessage(result),e=>postMessage({success:false,reason:String(e?.message??'unknown').slice(0,80)}));
