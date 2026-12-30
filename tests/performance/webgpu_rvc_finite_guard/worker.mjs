import {install,beginTrace,isSoftware,sha,need} from './native.mjs';
import {prepareSelective} from './selective.js';
import {prepareActorVIScoreShader} from './score.js';
import {prepareActorCScoreShader} from './term.js';
import {prepareActorSharedScoreShader} from './shared.js';
import {Diagnostic} from './diagnostic.mjs';
const bytes=v=>new Uint8Array(v.buffer,v.byteOffset,v.byteLength);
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
// Observe exactly one synthetic invalid count: no payload, raw u32 or arrays are emitted.
export function guardObservation(kind,inbuf,pr,ctl,outPr,outCtl,out,tr,raw){
 // Trace records the bytes actually passed to native GPUQueue.writeBuffer;
 // this is not an extra GPU readback of the input buffer.
 const uploads=(id,expected)=>{const a=tr.writes.filter(w=>w.buffer===id&&w.offset===0&&w.bytes.length===expected.byteLength);return a.length===1?a[0].bytes:null;};
 const inUpload=uploads(1,inbuf),prUpload=uploads(4,pr),ctlUpload=uploads(7,ctl);
 const bits=v=>new DataView(v.buffer,v.byteOffset,v.byteLength).getUint32(0,true);
 const host=bits(bytes(inbuf)),gpu=inUpload===null?null:bits(inUpload);
 const nan=v=>v!==null&&(v&0x7f800000)===0x7f800000&&(v&0x007fffff)!==0;
 const otherPr=outPr.reduce((n,v,i)=>n+Number(i!==4&&v!==pr[i]),0);
 const ctlMismatch=outCtl.reduce((n,v,i)=>n+Number(v!==ctl[i]),0);
 const expected=(pr[4]|1)>>>0;
 const prClass=outPr[4]===0?'zero':outPr[4]===1?'one':'other';
 const sent=new Float32Array(24);sent[0]=sent[23]=1;
 const ev=k=>tr.events.filter(e=>e[0]===k);
 const isShared=kind==='shared',entry=isShared?'actor_shared_score':'actor_c_score';
 const expectedBinds=Array.from({length:isShared?3:1},(_,phase)=>[
  'bind',phase+1,[...Array.from({length:7},(_,i)=>[i,i+1,0,-1]),...(isShared?[[7,8+phase,0,-1]]:[])],
 ]);
 const phaseWrites=ev('write').filter(e=>[8,9,10].includes(e[1]));
 const phaseIdentity=isShared?
  phaseWrites.length===3&&phaseWrites.every((e,i)=>e[1]===8+i&&e[2]===0&&e[3]===4&&e[4]===0)&&
  tr.events.indexOf(phaseWrites[2])<tr.events.indexOf(ev('pipeline')[0])&&
  [0,1,2].every(i=>{const data=uploads(8+i,new Uint32Array(1));return data!==null&&bits(data)===i;}):
  phaseWrites.length===0;
 return {
  pr4_class:prClass,pr4_matches_expected:outPr[4]===expected,
  other_pr_unchanged:otherPr===0,other_pr_mismatch_count:otherPr,
  ctl_unchanged:ctlMismatch===0,ctl_mismatch_count:ctlMismatch,
  score_unchanged:same(out.subarray(0,S),bytes(fill).subarray(0,S)),
  guard_unchanged:same(out.subarray(S,S+G),bytes(fill).subarray(S,S+G)),
  score_failed_sentinel_all64:Array.from({length:64},(_,i)=>same(out.subarray(i*96,(i+1)*96),bytes(sent))).every(Boolean),
  guard_zero_all64:out.subarray(S,S+G).every(x=>x===0),
  host_count_is_nan:nan(host),uploaded_count_is_nan:nan(gpu),
  host_count_is_canonical_nan:host===0x7fc00000,uploaded_count_is_canonical_nan:gpu===0x7fc00000,
  upload_count_bits_match:gpu!==null&&gpu===host,
  input_upload_matches:inUpload!==null&&same(inUpload,bytes(inbuf)),
  progress_upload_matches:prUpload!==null&&same(prUpload,bytes(pr)),
  ctl_upload_matches:ctlUpload!==null&&same(ctlUpload,bytes(ctl)),
  actual_map_equal:tr.reads.length===1&&same(raw,tr.reads[0].bytes),
  control_ok:outPr[4]===expected&&otherPr===0&&ctlMismatch===0,
  native_identity:phaseIdentity&&ev('module').length===1&&ev('compile_info').length===1&&
   JSON.stringify(ev('pipeline'))===JSON.stringify([['pipeline',entry]])&&
   JSON.stringify(ev('bind'))===JSON.stringify(expectedBinds)&&
   JSON.stringify(ev('dispatch'))===JSON.stringify([['dispatch',1,entry,isShared?2:1,1,1,1]]),
 };
}
export async function runArm(a,kind,roster,diag){
 // Keep the original roster generation and C evaluator, but make this diagnostic incapable
 // of running RB or any other case even if called independently from the Worker entry.
 need((kind==='c'||kind==='shared')&&roster.length===1&&roster[0].id==='c_nan_count'&&roster[0].phase===1&&
  Number.isNaN(roster[0].n)&&roster[0].total===1&&roster[0].chunk===0&&roster[0].cursor===0&&
  roster[0].fail===true&&roster[0].noWrite===true&&!roster[0].sticky&&!roster[0].malformed&&!roster[0].badInput,'cell');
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
   diag.mark('validate');
   const out=raw.subarray(0,S+G),outPr=new Uint32Array(raw.buffer,S+G,P/4),outCtl=new Uint32Array(raw.buffer,S+G+P,T/4);
   // Capture only categories/booleans and bounded mismatch counts BEFORE enforcing
   // the two historical invariant checks. Failure remains a failure.
   diag.observe(guardObservation(kind,inbuf,pr,ctl,outPr,outCtl,out,tr,raw));
   need(same(raw,tr.reads.at(-1).bytes),'actual_map');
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
 if(kind==='shared'){const phaseWrites=ev('write').filter(e=>[8,9,10].includes(e[1]));need(phaseWrites.length===3&&phaseWrites.every((e,i)=>e[1]===8+i&&e[2]===0&&e[3]===4&&e[4]===0)&&tr.events.indexOf(phaseWrites[2])<tr.events.indexOf(ev('pipeline')[0]),'phase_immutable');}
 need(clean&&ev('pipeline').length===1&&ev('pipeline')[0][1]===entry&&ev('module').length===1&&ev('compile_info').length===1&&ev('bind').length===binds.length,'pipeline_identity');
 need(ev('dispatch').length===records.length&&ev('dispatch').every((e,i)=>e[2]===entry&&e[3]===phases.indexOf(roster.find(c=>c.id===records[i].id)?.phase)+1&&e.slice(4).every(v=>v===1)),'dispatch_identity');
 need(ev('new').length===ev('destroy').length&&ev('device_destroy').length===1&&ev('sync_pipeline').length===0&&ev('indirect').length===0&&ev('copy').length===4*records.length&&ev('map').length===records.length&&ev('submit').length===records.length,'cleanup');
 diag.mark('hash');const shader=await sha(new TextEncoder().encode(source));diag.finish();return {records,native:{kind,entry,elapsed,phaseWrites:kind==='shared'?ev('write').filter(e=>[8,9,10].includes(e[1])):[],shader,created:1,binds:ev('bind'),dispatches:ev('dispatch'),buffers:ev('new').length,destroyed:ev('destroy').length,device_destroy:1,errors:tr.errors}};
}
export async function run(index,diag){
 diag.mark('secure_worker');need(self.isSecureContext&&self.crossOriginIsolated,'secure_worker');
 diag.mark('install');install();
 diag.mark('fixture');const fixture=await (await fetch('/fixture.json',{cache:'no-store'})).json(),a=fixture[index];
 need(index===0&&fixture.length===8&&a?.name==='q01'&&a.rows.length===64,'cell');
 const historic=cases(a.rows.length,index===0);
 need(historic.length===17,'cell');
 const roster=historic.filter(c=>c.id==='c_nan_count');
 // Fail fast if either corrected arm violates the explicit oracle; publish
 // independently captured evidence without starting further native work.
 const c=await runArm(a,'c',roster,diag),shared=await runArm(a,'shared',roster,diag);
 need(c.records.length===1&&shared.records.length===1&&c.records[0].id==='c_nan_count'&&shared.records[0].id==='c_nan_count','cell');
 diag.begin('comparison');diag.mark('phase_compare');
 const equal=same(c.records[0].raw,shared.records[0].raw);
 // Only equality and hashes of this synthetic adversary leave the Worker.
 diag.compare({bitwise_equal:equal,c_sha256:c.records[0].hash,shared_sha256:shared.records[0].hash});
 need(equal&&c.records[0].hash===shared.records[0].hash,'bitwise_c_nan_count');
 diag.mark('complete');
 return {name:a.name,case:'c_nan_count',arms:['c','shared']};

}
if(typeof self!=='undefined')self.onmessage=e=>{
 const diag=new Diagnostic(progress=>postMessage({kind:'progress',progress}));
 run(e.data,diag).then(result=>postMessage({kind:'terminal',ok:true,result}),err=>{diag.fail(err);postMessage({kind:'terminal',ok:false,progress:diag.snapshot()});});
};