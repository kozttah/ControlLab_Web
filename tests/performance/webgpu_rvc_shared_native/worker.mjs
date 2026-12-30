import {install,beginTrace,isSoftware,sha,need} from './native.mjs';
import {prepareSelective} from './selective.js';
import {prepareActorVIScoreShader,validateActorVIScoreReadback} from './score.js';
import {prepareActorCScoreShader} from './term.js';
import {prepareActorSharedScoreShader} from './shared.js';
const bytes=v=>new Uint8Array(v.buffer,v.byteOffset,v.byteLength);
const b64=v=>{let a=[];for(let i=0;i<v.length;i+=8192)a.push(String.fromCharCode(...v.subarray(i,i+8192)));return btoa(a.join(''));};
const same=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
const S=6144,G=25600,P=224,T=272,TOTAL=S+G+P+T;
const fill=new Uint32Array((S+G)/4).fill(0x3f123456);
const bound=(p,ms,label)=>{let t;return Promise.race([p,new Promise((_,rej)=>{t=setTimeout(()=>rej(new Error(label)),ms)})]).finally(()=>clearTimeout(t));};
function cases(n,first){
 const out=[{id:'rb_valid',phase:0,n},{id:'c_valid',phase:1,n,total:n,chunk:0,cursor:0},
 {id:'rb_revisit',phase:0,n,sticky:8,total:0,chunk:17,cursor:999}];
 if(first)out.push(
 {id:'c_empty',phase:1,n:0,total:0,chunk:0,cursor:0,noWrite:true},
 {id:'c_empty_late',phase:1,n:0,total:1,chunk:1,cursor:1,noWrite:true},
 {id:'c_last_tile',phase:1,n:1,total:65,chunk:1,cursor:64},
 {id:'c_sticky',phase:1,n:1,total:1,chunk:0,cursor:0,sticky:8,noWrite:true},
 {id:'c_bad_cursor',phase:1,n:1,total:1,chunk:0,cursor:1,noWrite:true,fail:true},
 {id:'c_bad_chunk',phase:1,n:0,total:0,chunk:16,cursor:0,noWrite:true,fail:true},
 {id:'c_bad_count',phase:1,n:2,total:1,chunk:0,cursor:0,noWrite:true,fail:true},
 {id:'c_nan_count',phase:1,n:NaN,total:1,chunk:0,cursor:0,noWrite:true,fail:true},
 {id:'wrong_phase',phase:2,n:1,total:1,chunk:0,cursor:0,noWrite:true,fail:true},
 ...[0,65,1.5,NaN].map((v,i)=>({id:'rb_bad_'+i,phase:0,n:v,malformed:true})),
 {id:'rb_nan_input',phase:0,n:1,badInput:true});
 return out;
}
async function runArm(a,kind,roster){
 const tr=beginTrace(),adapter=await navigator.gpu.requestAdapter();need(isSoftware(adapter),'software');
 const d=await adapter.requestDevice();const K=a.model.ir.nodes.length,pre=prepareSelective(a.model,[0,0],Float32Array.from(a.physics));
 const source=kind==='shared'?prepareActorSharedScoreShader(pre.modules.vjp,K):kind==='rb'?prepareActorVIScoreShader(pre.modules.vjp,K):prepareActorCScoreShader(pre.modules.vjp,K);
 const entry=kind==='shared'?'actor_shared_score':kind==='rb'?'actor_vi_score':'actor_c_score';
 const specs=[[0,2052,'read-only-storage'],[1,4*(K+366),'read-only-storage'],[2,S,'storage'],[3,P,'storage'],[4,8*(K+46),'read-only-storage'],[5,G,'storage'],[6,T,'read-only-storage']];
 if(kind==='shared')specs.push([7,4,'read-only-storage']);
 const buffers=new Map();let p,binds=[],elapsed;const records=[];let map,clean=false;
 try{
  d.pushErrorScope('validation');
  for(const [i,size] of specs)if(i!==7)buffers.set(i,d.createBuffer({size,usage:128|8|4}));
  const phases=kind==='shared'?[0,1,2]:[kind==='rb'?0:1];
  if(kind==='shared')for(const phase of phases){const b=d.createBuffer({size:4,usage:136});buffers.set(7+phase,b);d.queue.writeBuffer(b,0,Uint32Array.of(phase));}
  map=d.createBuffer({size:TOTAL,usage:9});
  const laySpecs=specs.filter(([i])=>kind!=='rb'||(i!==3&&i!==6));
  const start=performance.now();
  const m=d.createShaderModule({code:source});
  const info=await bound(m.getCompilationInfo(),75000,'compile_info_timeout');
  need(!info.messages.some(x=>x.type==='error'),'compile_info');
  const layout=d.createBindGroupLayout({entries:laySpecs.map(([binding,,type])=>({binding,visibility:4,buffer:{type}}))});
  const pl=d.createPipelineLayout({bindGroupLayouts:[layout]});
  binds=phases.map(phase=>d.createBindGroup({layout,entries:laySpecs.map(([binding])=>({binding,resource:{buffer:buffers.get(binding===7?7+phase:binding)}}))}));
  p=await bound(d.createComputePipelineAsync({layout:pl,compute:{module:m,entryPoint:entry}}),Math.max(1,75000-(performance.now()-start)),'pipeline_timeout');
  elapsed=performance.now()-start;need(elapsed<=75000,'init_deadline');
  d.queue.writeBuffer(buffers.get(1),0,pre.stock.buffer);d.queue.writeBuffer(buffers.get(4),0,pre.physics);
  for(const c of roster){
   if(kind!=='shared'&&c.phase!==phases[0])continue;
   const inbuf=new Float32Array(513);inbuf.set([c.n,...a.rows.flat()]);if(c.badInput)inbuf[1]=NaN;
   const pr=new Uint32Array(P/4);pr[4]=c.sticky??0;
   const ctl=new Uint32Array(T/4);ctl[64]=c.total??0;ctl[65]=c.chunk??0;ctl[67]=c.cursor??0;
   for(const [i,v] of [[0,inbuf],[2,fill.subarray(0,S/4)],[5,fill.subarray(S/4)],[3,pr],[6,ctl]])d.queue.writeBuffer(buffers.get(i),0,v);
   const enc=d.createCommandEncoder(),pass=enc.beginComputePass();
   pass.setPipeline(p);pass.setBindGroup(0,binds[phases.indexOf(c.phase)]);pass.dispatchWorkgroups(1,1);pass.end();
   let off=0;for(const [i,size] of [[2,S],[5,G],[3,P],[6,T]]){enc.copyBufferToBuffer(buffers.get(i),0,map,off,size);off+=size;}
   d.queue.submit([enc.finish()]);await bound(map.mapAsync(1,0,TOTAL),30000,'map_timeout');
   const raw=new Uint8Array(map.getMappedRange(0,TOTAL)).slice();map.unmap();
   need(same(raw,tr.reads.at(-1).bytes),'actual_map');
   const out=raw.subarray(0,S+G),outPr=new Uint32Array(raw.buffer,S+G,P/4),outCtl=new Uint32Array(raw.buffer,S+G+P,T/4);
   pr[4]|=c.fail?1:0;need(same(outPr,pr)&&same(outCtl,ctl),'control');
   if(c.noWrite)need(same(out,bytes(fill)),'no_write');
   else if(c.malformed||c.badInput){
    const sent=new Float32Array(24);sent[0]=sent[23]=1;
    const zero=new Uint8Array(400);
    for(let row=0;row<(c.malformed?64:1);row++)need(same(out.subarray(row*96,(row+1)*96),bytes(sent))&&same(out.subarray(S+row*400,S+(row+1)*400),zero),'failed_sentinel');
   }
   if(!c.noWrite&&!c.malformed){let n=Number(c.n);need(same(out.subarray(n*96,S),bytes(fill).subarray(n*96,S))&&same(out.subarray(S+n*400,S+G),bytes(fill).subarray(S+n*400,S+G)),'tail');}
   records.push({id:c.id,raw:raw,hash:await sha(raw)});
  }
  need((await d.popErrorScope())===null,'gpu_validation');
  need(tr.errors===0,'gpu_uncaptured');
 }finally{for(const b of buffers.values())b.destroy();map?.destroy();d.destroy();clean=true;}
 const ev=k=>tr.events.filter(e=>e[0]===k);
 if(kind==='shared'){const phaseWrites=ev('write').filter(e=>[8,9,10].includes(e[1]));need(phaseWrites.length===3&&phaseWrites.every((e,i)=>e[1]===8+i&&e[2]===0&&e[3]===4&&e[4]===0)&&tr.events.indexOf(phaseWrites[2])<tr.events.indexOf(ev('pipeline')[0]),'phase_immutable');}
 need(clean&&ev('pipeline').length===1&&ev('pipeline')[0][1]===entry&&ev('module').length===1&&ev('compile_info').length===1&&ev('bind').length===binds.length,'pipeline_identity');
 need(ev('dispatch').length===records.length&&ev('dispatch').every((e,i)=>e[2]===entry&&e[3]===phases.indexOf(roster.find(c=>c.id===records[i].id)?.phase)+1&&e.slice(4).every(v=>v===1)),'dispatch_identity');
 need(ev('new').length===ev('destroy').length&&ev('device_destroy').length===1&&ev('sync_pipeline').length===0&&ev('indirect').length===0&&ev('copy').length===4*records.length&&ev('map').length===records.length&&ev('submit').length===records.length,'cleanup');
 return {records,native:{kind,entry,elapsed,phaseWrites:kind==='shared'?ev('write').filter(e=>[8,9,10].includes(e[1])):[],shader:await sha(new TextEncoder().encode(source)),created:1,binds:ev('bind'),dispatches:ev('dispatch'),buffers:ev('new').length,destroyed:ev('destroy').length,device_destroy:1,errors:tr.errors}};
}
async function run(index){
 need(self.isSecureContext&&self.crossOriginIsolated,'secure_worker');install();
 const fixture=await (await fetch('/fixture.json',{cache:'no-store'})).json(),a=fixture[index];need(a&&a.rows.length<=64,'cell');
 const roster=cases(a.rows.length,index===0),rb=await runArm(a,'rb',roster),c=await runArm(a,'c',roster),s=await runArm(a,'shared',roster);
 const refs=new Map([...rb.records,...c.records].map(r=>[r.id,r]));
 for(const rec of s.records){if(rec.id==='wrong_phase')continue;need(refs.has(rec.id)&&same(rec.raw,refs.get(rec.id).raw),'bitwise_'+rec.id);}
 need(same(s.records[0].raw.subarray(0,S+G),s.records[1].raw.subarray(0,S+G))&&same(s.records[0].raw.subarray(0,S+G),s.records[2].raw.subarray(0,S+G)),'same_phase_positive');
 const n=a.rows.length,rec=s.records[0],raw=rec.raw,score=raw.slice(0,96*n),meta=raw.slice(S,S+400*n);
 let reason=null;try{validateActorVIScoreReadback(Float32Array.from([n,...a.rows.flat()]),new Float32Array(score.buffer),new Float32Array(meta.buffer));}catch(e){reason=e.reason??'unknown';}
 return {name:a.name,n,reason,score:b64(score),meta:b64(meta),score_sha256:await sha(score),meta_sha256:await sha(meta),comparison:s.records.map(r=>({id:r.id,sha:r.hash,stock_sha:refs.get(r.id)?.hash??null})),native:[rb.native,c.native,s.native]};
}
self.onmessage=e=>run(e.data).then(v=>postMessage({ok:true,result:v}),err=>postMessage({ok:false,label:String(err?.message??'unknown').slice(0,96)}));