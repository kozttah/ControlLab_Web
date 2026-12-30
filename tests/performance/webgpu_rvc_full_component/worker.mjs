import {install,beginTrace,isSoftware,sha,need} from './native.mjs';
import {prepareSelective} from './selective.js';
import {prepareActorVIScoreShader,validateActorVIScoreReadback} from './score.js';
import {prepareActorCScoreShader} from './term.js';
import {prepareActorSharedScoreShader} from './shared.js';
import {Diagnostic} from './diagnostic.mjs';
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
export async function runArm(a,kind,roster,diag){
 const tr=beginTrace();diag.begin(kind,tr);const buffers=new Map(),records=[];
 let d,p,binds=[],elapsed,map,clean=false,scopeOpen=false,failed=false,primaryError,source;
 const phases=kind==='shared'?[0,1,2]:[kind==='rb'?0:1];
 const entry=kind==='shared'?'actor_shared_score':kind==='rb'?'actor_vi_score':'actor_c_score';
 try{
  diag.mark('adapter');const adapter=await navigator.gpu.requestAdapter();need(isSoftware(adapter),'software');
  diag.mark('device');d=await adapter.requestDevice();
  diag.mark('prepare_selective');const K=a.model.ir.nodes.length,pre=prepareSelective(a.model,[0,0],Float32Array.from(a.physics));
  diag.mark('prepare_shader');source=kind==='shared'?prepareActorSharedScoreShader(pre.modules.vjp,K):kind==='rb'?prepareActorVIScoreShader(pre.modules.vjp,K):prepareActorCScoreShader(pre.modules.vjp,K);
  const specs=[[0,2052,'read-only-storage'],[1,4*(K+366),'read-only-storage'],[2,S,'storage'],[3,P,'storage'],[4,8*(K+46),'read-only-storage'],[5,G,'storage'],[6,T,'read-only-storage']];
  if(kind==='shared')specs.push([7,4,'read-only-storage']);
  diag.mark('scope_push');d.pushErrorScope('validation');scopeOpen=true;
  diag.mark('allocate');for(const [i,size] of specs)if(i!==7)buffers.set(i,d.createBuffer({size,usage:128|8|4}));
  if(kind==='shared')for(const phase of phases){diag.mark('allocate');const b=d.createBuffer({size:4,usage:136});buffers.set(7+phase,b);diag.mark('phase_write');d.queue.writeBuffer(b,0,Uint32Array.of(phase));}
  diag.mark('allocate');map=d.createBuffer({size:TOTAL,usage:9});
  const laySpecs=specs.filter(([i])=>kind!=='rb'||(i!==3&&i!==6));
  diag.mark('module');const start=performance.now();
  const m=d.createShaderModule({code:source});
  diag.mark('compile_info');const info=await bound(m.getCompilationInfo(),75000,'compile_info_timeout');
  need(!info.messages.some(x=>x.type==='error'),'compile_info');
  diag.mark('layout');const layout=d.createBindGroupLayout({entries:laySpecs.map(([binding,,type])=>({binding,visibility:4,buffer:{type}}))});
  const pl=d.createPipelineLayout({bindGroupLayouts:[layout]});
  diag.mark('bind');binds=phases.map(phase=>d.createBindGroup({layout,entries:laySpecs.map(([binding])=>({binding,resource:{buffer:buffers.get(binding===7?7+phase:binding)}}))}));
  diag.mark('pipeline');p=await bound(d.createComputePipelineAsync({layout:pl,compute:{module:m,entryPoint:entry}}),Math.max(1,75000-(performance.now()-start)),'pipeline_timeout');
  elapsed=performance.now()-start;diag.mark('deadline');need(elapsed<=75000,'init_deadline');
  diag.mark('model_write');d.queue.writeBuffer(buffers.get(1),0,pre.stock.buffer);d.queue.writeBuffer(buffers.get(4),0,pre.physics);
  for(const c of roster){
   if(kind!=='shared'&&c.phase!==phases[0])continue;
   diag.item(c.id);diag.mark('case_write');const inbuf=new Float32Array(513);inbuf.set([c.n,...a.rows.flat()]);if(c.badInput)inbuf[1]=NaN;
   const pr=new Uint32Array(P/4);pr[4]=c.sticky??0;
   const ctl=new Uint32Array(T/4);ctl[64]=c.total??0;ctl[65]=c.chunk??0;ctl[67]=c.cursor??0;
   for(const [i,v] of [[0,inbuf],[2,fill.subarray(0,S/4)],[5,fill.subarray(S/4)],[3,pr],[6,ctl]])d.queue.writeBuffer(buffers.get(i),0,v);
   diag.mark('encode');const enc=d.createCommandEncoder(),pass=enc.beginComputePass();
   pass.setPipeline(p);pass.setBindGroup(0,binds[phases.indexOf(c.phase)]);diag.mark('dispatch');pass.dispatchWorkgroups(1,1);pass.end();
   diag.mark('copy');let off=0;for(const [i,size] of [[2,S],[5,G],[3,P],[6,T]]){enc.copyBufferToBuffer(buffers.get(i),0,map,off,size);off+=size;}
   diag.mark('submit');d.queue.submit([enc.finish()]);diag.mark('map');await bound(map.mapAsync(1,0,TOTAL),30000,'map_timeout');
   diag.mark('read');const raw=new Uint8Array(map.getMappedRange(0,TOTAL)).slice();diag.mark('unmap');map.unmap();
   diag.mark('validate');need(same(raw,tr.reads.at(-1).bytes),'actual_map');
   const out=raw.subarray(0,S+G),outPr=new Uint32Array(raw.buffer,S+G,P/4),outCtl=new Uint32Array(raw.buffer,S+G+P,T/4);
   pr[4]|=c.fail?1:0;need(same(outPr,pr)&&same(outCtl,ctl),'control');
   if(c.noWrite)need(same(out,bytes(fill)),'no_write');
   else if(c.malformed||c.badInput){
    const sent=new Float32Array(24);sent[0]=sent[23]=1;
    const zero=new Uint8Array(400);
    for(let row=0;row<(c.malformed?64:1);row++)need(same(out.subarray(row*96,(row+1)*96),bytes(sent))&&same(out.subarray(S+row*400,S+(row+1)*400),zero),'failed_sentinel');
   }
   if(!c.noWrite&&!c.malformed){let n=Number(c.n);need(same(out.subarray(n*96,S),bytes(fill).subarray(n*96,S))&&same(out.subarray(S+n*400,S+G),bytes(fill).subarray(S+n*400,S+G)),'tail');}
   diag.mark('hash');records.push({id:c.id,raw:raw,hash:await sha(raw)});
  }
  diag.mark('scope_pop');const scopeCount=diag.cleanup.scope;scopeCount.attempt++;
  let scopedError;try{const popping=d.popErrorScope();scopeOpen=false;scopedError=await popping;scopeCount.success++;}
  catch(err){scopeCount.failed++;throw err;}
  need(scopedError===null,'gpu_validation');
  diag.mark('uncaptured');need(tr.errors===0,'gpu_uncaptured');
 }catch(err){failed=true;primaryError=err;diag.fail(err);}
 finally{
  // Attempt each disposal independently even if an earlier disposal fails.
  // The original failure is recorded before cleanup and cannot be overwritten.
  diag.mark('cleanup');
  if(scopeOpen&&d){scopeOpen=false;await diag.dispose('scope',async()=>need((await bound(d.popErrorScope(),30000,'cleanup_scope_timeout'))===null,'gpu_validation'));}
  if(map&&(map.mapState==='mapped'||map.mapState==='pending'))await diag.dispose('unmap',()=>map.unmap());
  for(const b of buffers.values())await diag.dispose('buffer',()=>b.destroy());
  if(map)await diag.dispose('buffer',()=>map.destroy());
  if(d)await diag.dispose('device',()=>d.destroy());
  clean=Object.values(diag.cleanup).every(c=>c.failed===0);
 }
 if(failed||!clean){diag.finish();throw failed?primaryError:new Error('cleanup');}
 diag.mark('verify_trace');const ev=k=>tr.events.filter(e=>e[0]===k);
 if(kind==='shared'){const phaseWrites=ev('write').filter(e=>[8,9,10].includes(e[1]));need(phaseWrites.length===3&&phaseWrites.every((e,i)=>e[1]===8+i&&e[2]===0&&e[3]===4&&e[4]===0)&&tr.events.indexOf(phaseWrites[2])<tr.events.indexOf(ev('pipeline')[0]),'phase_immutable');
  // The same three immutable phase buffers were checked in the isolated corrected gate.
  need([0,1,2].every(i=>{const w=tr.writes.filter(x=>x.buffer===8+i&&x.offset===0&&x.bytes.length===4);return w.length===1&&new DataView(w[0].bytes.buffer,w[0].bytes.byteOffset,4).getUint32(0,true)===i;}),'phase_immutable');}
 need(clean&&ev('pipeline').length===1&&ev('pipeline')[0][1]===entry&&ev('module').length===1&&ev('compile_info').length===1&&ev('bind').length===binds.length,'pipeline_identity');
 need(ev('dispatch').length===records.length&&ev('dispatch').every((e,i)=>e[2]===entry&&e[3]===phases.indexOf(roster.find(c=>c.id===records[i].id)?.phase)+1&&e.slice(4).every(v=>v===1)),'dispatch_identity');
 need(ev('new').length===ev('destroy').length&&ev('device_destroy').length===1&&ev('sync_pipeline').length===0&&ev('indirect').length===0&&ev('copy').length===4*records.length&&ev('map').length===records.length&&ev('submit').length===records.length,'cleanup');
 diag.mark('hash');const shader=await sha(new TextEncoder().encode(source));diag.finish();return {records,native:{kind,entry,elapsed,phaseWrites:kind==='shared'?ev('write').filter(e=>[8,9,10].includes(e[1])):[],shader,created:1,binds:ev('bind'),dispatches:ev('dispatch'),buffers:ev('new').length,destroyed:ev('destroy').length,device_destroy:1,errors:tr.errors}};
}
export async function run(index,diag){
 diag.mark('secure_worker');need(self.isSecureContext&&self.crossOriginIsolated,'secure_worker');
 diag.mark('install');install();
 diag.mark('fixture');const fixture=await (await fetch('/fixture.json',{cache:'no-store'})).json(),a=fixture[index];
 const names=['q01','asymmetric','guard_h_+1','guard_h_-1','guard_k_+1','guard_k_-1','guard_zero_+0','guard_uncertain_+0'];
 const sizes=[64,4,1,1,1,1,1,1],kinds=['regular','regular','guard','guard','guard','guard','guard','uncertain'];
 need(Number.isInteger(index)&&index>=0&&index<8&&Array.isArray(fixture)&&fixture.length===8&&
  fixture.every((f,i)=>f?.name===names[i]&&f.kind===kinds[i]&&f.rows.length===sizes[i])&&a?.name===names[index],'cell');
 const roster=cases(a.rows.length,index===0),rb=await runArm(a,'rb',roster,diag),c=await runArm(a,'c',roster,diag),s=await runArm(a,'shared',roster,diag);
 diag.begin('comparison');const refs=new Map([...rb.records,...c.records].map(r=>[r.id,r]));
 for(const rec of s.records){diag.item(rec.id);diag.mark('phase_compare');if(rec.id==='wrong_phase')continue;need(refs.has(rec.id)&&same(rec.raw,refs.get(rec.id).raw),'bitwise_'+rec.id);}
 diag.item('none');diag.mark('positive_compare');need(same(s.records[0].raw.subarray(0,S+G),s.records[1].raw.subarray(0,S+G))&&same(s.records[0].raw.subarray(0,S+G),s.records[2].raw.subarray(0,S+G)),'same_phase_positive');
 const n=a.rows.length,rec=s.records[0],raw=rec.raw,score=raw.slice(0,96*n),meta=raw.slice(S,S+400*n);
 diag.mark('reference_validator');let reason=null;try{validateActorVIScoreReadback(Float32Array.from([n,...a.rows.flat()]),new Float32Array(score.buffer),new Float32Array(meta.buffer));}catch(e){reason=e.reason??'unknown';}
 diag.mark('result_hash');
 const result={name:a.name,n,reason,score:b64(score),meta:b64(meta),score_sha256:await sha(score),meta_sha256:await sha(meta),comparison:s.records.map(r=>({id:r.id,sha:r.hash,stock_sha:refs.get(r.id)?.hash??null})),native:[rb.native,c.native,s.native]};
 diag.mark('complete');return result;
}
if(typeof self!=='undefined')self.onmessage=e=>{
 const diag=new Diagnostic(progress=>postMessage({kind:'progress',progress}));
 run(e.data,diag).then(result=>postMessage({kind:'terminal',ok:true,result}),err=>{diag.fail(err);postMessage({kind:'terminal',ok:false,progress:diag.snapshot()});});
};