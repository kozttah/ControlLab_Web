import {install,beginTrace,isSoftware,need,sha} from './native.mjs';
import {prepareActorRBShaders} from './rb.js';
import {prepareSelective} from './selective.js';
import {createActorVIScore} from './score.js';
const exact=(a,b,l)=>need(JSON.stringify(a)===JSON.stringify(b),l);
const bytes=v=>new Uint8Array(v.buffer,v.byteOffset,v.byteLength);
const eq=(a,b)=>a.length===b.length&&a.every((x,i)=>x===b[i]);
const b64=v=>{let chunks=[];for(let i=0;i<v.length;i+=8192)chunks.push(String.fromCharCode(...v.subarray(i,i+8192)));return btoa(chunks.join(""));};
const P=338,PACK=8272;
const LABELS=new Set(["bind_index", "canary_actual_bytes", "canary_bind_roster", "canary_buffer_roster", "canary_chronology", "canary_cleanup", "canary_compile","compile_preflight_trace","compile_preflight_roster","compile_preflight_nodes","compile_preflight_proof", "canary_device_close", "canary_fixed_rows", "canary_fixture_fetch", "canary_pipeline_roster", "canary_software_device", "canary_work", "dispatch", "native_identity", "native_method", "one_device", "pass", "trace_bound","compute_failed","resource_limit","timeout","cancelled","device_lost","unsupported_profile","invalid_readback"]);
const ENTRIES=new Set(["actor_rb_forward", "actor_rb_r_vjp", "actor_rb_b_vjp", "actor_rb_reduce", "actor_rb_decide", "actor_adam", "actor_advance", "actor_rb_pack", "actor_rb_audit_pre", "actor_rb_audit_post", "actor_vi_score"]);
const CELLS=new Set(["zero","nonunit_b","nonunit_rb"]);
let diagnostic={stage:"worker_init",cell:"none",entry:"none"};
function mark(stage,entry="none"){diagnostic={...diagnostic,stage,entry:ENTRIES.has(entry)?entry:"none"};}
function failure(e){const label=LABELS.has(e?.reason)?e.reason:e?.message;return {...diagnostic,check:LABELS.has(label)?label:"worker_error_other"};}
async function cell(c){
 diagnostic={stage:"fixture_cell",cell:CELLS.has(c.name)?c.name:"none",entry:"none"};
 const n=c.teacher.length,k=c.model.ir.nodes.length,AUDIT=4*(168*n+24+9*P),prepared=prepareSelective(c.model,[0,0],Float32Array.from(c.physics));
 need(n===4&&["B","RB"].includes(c.profile),"canary_fixed_rows");
 mark("adapter");
 const trace=beginTrace(),adapter=await navigator.gpu.requestAdapter();need(isSoftware(adapter),"canary_software_device");
 mark("device");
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
  mark("allocate");for(const [r,size,usage] of roles)buf[r]=d.createBuffer({size,usage});
  mark("shader_source");const shaders=prepareActorRBShaders(true,k);
  for(const [entry,names,access] of bindSpecs){
   mark("shader_compile",entry);const module=d.createShaderModule({code:shaders[entry]});
   const info=await module.getCompilationInfo();need(!info.messages.some(x=>x.type==="error"),"canary_compile");
   mark("bind",entry);const layout=d.createBindGroupLayout({entries:Array.from(access,(v,binding)=>({binding,visibility:4,buffer:{type:v==="r"?"read-only-storage":"storage"}}))});
   const pipelineLayout=d.createPipelineLayout({bindGroupLayouts:[layout]});
   const bind=d.createBindGroup({layout,entries:names.map((r,binding)=>({binding,resource:{buffer:buf[r]}}))});
   mark("pipeline",entry);const pipeline=await d.createComputePipelineAsync({layout:pipelineLayout,compute:{module,entryPoint:entry}});
   ops[entry]={pipeline,bind};
  }
  mark("score_setup","actor_vi_score");score=await createActorVIScore(d,{graphNodes:k,vjp:prepared.modules.vjp,model:buf.model,physics:buf.physics,input:buf.scoreInput,output:buf.scoreOut,guard:buf.guardMeta},{timeoutMs:75000});
  const pr=new Uint32Array(40);pr[0]=n;pr[2]=pr[3]=c.clock;pr[38]=c.profile==="B"?1:2;new Float32Array(pr.buffer)[10]=1e30;
  const bc=Float32Array.from({length:48},(_,i)=>1-(i%2?.999:.9)**(c.clock+Math.floor(i/2)+1));
  const writes=[["model",prepared.stock.buffer],["physics",prepared.physics],["teacher",Float32Array.from(c.teacher.flat())],
   ["permutation",Uint32Array.from({length:n},(_,i)=>i)],["network",Float32Array.from(c.network)],["progress",pr],["corrections",bc]];
  mark("upload");for(const [r,data] of writes)d.queue.writeBuffer(buf[r],0,data);
  mark("encode");const enc=d.createCommandEncoder();
  function pass(e,x){mark("encode",e);const op=ops[e],p=enc.beginComputePass();p.setPipeline(op.pipeline);p.setBindGroup(0,op.bind);p.dispatchWorkgroups(x,1);p.end();}
  pass("actor_rb_audit_pre",16);pass("actor_rb_forward",1);mark("encode","actor_vi_score");score.encode(enc,n);
  for(const [entry,x] of [["actor_rb_r_vjp",1],["actor_rb_b_vjp",1],["actor_rb_reduce",6],["actor_rb_decide",1],["actor_adam",6],["actor_rb_audit_post",16],["actor_advance",1],["actor_rb_pack",33]])pass(entry,x);
  mark("submit_pack");enc.copyBufferToBuffer(buf.pack,0,buf.packMap,0,PACK);d.queue.submit([enc.finish()]);
  mark("map_pack");await buf.packMap.mapAsync(GPUMapMode.READ,0,PACK);const packet=new Uint8Array(buf.packMap.getMappedRange(0,PACK)).slice();buf.packMap.unmap();
  mark("submit_audit");const second=d.createCommandEncoder();second.copyBufferToBuffer(buf.audit,0,buf.auditMap,0,AUDIT);d.queue.submit([second.finish()]);
  mark("map_audit");await buf.auditMap.mapAsync(GPUMapMode.READ,0,AUDIT);const audit=new Uint8Array(buf.auditMap.getMappedRange(0,AUDIT)).slice();buf.auditMap.unmap();
  mark("observe");const by=k=>trace.events.filter(e=>e[0]===k),id=r=>roles.findIndex(x=>x[0]===r)+1;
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
  const prior=diagnostic;mark("cleanup");
  score?.close();for(const b of Object.values(buf))b.destroy();d.destroy();
  diagnostic=prior;
 }
 mark("cleanup");exact(trace.events.filter(e=>e[0]==="destroy").map(e=>e[1]).sort((a,b)=>a-b),roles.map((_,i)=>i+1),"canary_cleanup");
 need(trace.events.filter(e=>e[0]==="device_destroy").length===1&&trace.errors===0,"canary_device_close");
 return {...summary,cleanup:true};
}
// A3: independent compilation-info only, on a dedicated device and trace.
// No allocations, bind groups, pipelines, writes, encoder, dispatch or readback.
async function compilePreflight(fixtures){
 diagnostic={stage:"preflight_source",cell:"none",entry:"none"};
 need(fixtures.length===3&&fixtures.every(f=>f.model.ir.nodes.length===90),"compile_preflight_nodes");
 const trace=beginTrace();mark("preflight_adapter");
 const adapter=await navigator.gpu.requestAdapter();need(isSoftware(adapter),"canary_software_device");
 mark("preflight_device");const d=await adapter.requestDevice(),rows=[];
 const lean=["actor_rb_forward","actor_rb_r_vjp","actor_rb_b_vjp","actor_rb_reduce","actor_rb_decide","actor_adam","actor_advance","actor_rb_pack"];
 try{
  for(const audit of [false,true]){
   const shaders=prepareActorRBShaders(audit,90),names=audit?[...lean,"actor_rb_audit_pre","actor_rb_audit_post"]:lean;
   need(JSON.stringify(Object.keys(shaders))===JSON.stringify(names),"compile_preflight_roster");
   for(const entry of names){
    mark(audit?"preflight_audit":"preflight_lean",entry);
    const source=shaders[entry],module=d.createShaderModule({code:source});
    const info=await module.getCompilationInfo();
    need(!info.messages.some(x=>x.type==="error"),"canary_compile");
    rows.push({audit,entry,sha256:await sha(new TextEncoder().encode(source)),errors:0});
   }
  }
 }finally{d.destroy();}
 mark("preflight_cleanup");
 const expect=[["device"],...rows.flatMap(()=>[["module"],["compile_info"]]),["device_destroy"]];
 exact(trace.events,expect,"compile_preflight_trace");
 need(trace.errors===0&&trace.buffers.length===0&&trace.writes.length===0&&trace.reads.length===0,"compile_preflight_trace");
 mark("preflight_verify");
 const pinned=await fetch('/compile-pins.json');need(pinned.ok,"compile_preflight_proof");
 const expected=await pinned.json();need(Array.isArray(expected)&&expected.length===rows.length&&rows.every((r,i)=>Object.keys(expected[i]).length===4&&Object.keys(r).every(k=>r[k]===expected[i][k])),"compile_preflight_proof");
 return {software:true,cleanup:true,modules:rows,events:trace.events.length,buffers:0,dispatches:0,submits:0,maps:0,pipelines:0};
}
async function run(){const records=[];try{install();mark("fixture_fetch");const f=await fetch('/fixture.json');need(f.ok,"canary_fixture_fetch");const fixtures=await f.json();postMessage({preflight:await compilePreflight(fixtures)});for(const c of fixtures){records.push(await cell(c));postMessage({progress:records.length,record:records.at(-1)});}return {success:true,software:true};}catch(e){return {success:false,failure:failure(e)};}}
run().then(result=>postMessage(result));
