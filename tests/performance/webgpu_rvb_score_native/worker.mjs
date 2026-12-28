import {install,beginTrace,isSoftware,sha,need} from './native.mjs';
import {prepareSelective} from './selective.js';
import {actorVIScoreReservation,createActorVIScore,validateActorVIScoreReadback} from './score.js';
const exact=(a,b,label)=>need(JSON.stringify(a)===JSON.stringify(b),label);
const bytes=v=>new Uint8Array(v.buffer,v.byteOffset,v.byteLength);
const b64=v=>{let chunks=[];for(let i=0;i<v.length;i+=8192)chunks.push(String.fromCharCode(...v.subarray(i,i+8192)));return btoa(chunks.join(''));};
const same=(a,b)=>a.length===b.length&&a.every((x,i)=>x===b[i]);
const by=(t,k)=>t.events.filter(e=>e[0]===k);
const reason=e=>e?.reason??e?.code??null;
async function reject(fn,allowed,label){let got=null;try{await fn();}catch(e){got=reason(e);}need(allowed.includes(got),label);return got;}
const ROLES=['model','physics','input','output','guard','map'];
const uses=[136,136,136,132,132,9];

async function cell(a,negative,lossTest){
 const trace=beginTrace(),adapter=await navigator.gpu.requestAdapter();need(isSoftware(adapter),'software_adapter');const device=await adapter.requestDevice();
 const limits=device.limits,n=a.rows.length,k=a.model.ir.nodes.length;
 need(Number.isSafeInteger(n)&&n>0&&n<=64,'fixture_rows');
 const prepared=prepareSelective(a.model,[0,0],Float32Array.from(a.physics));
 const expectedReserve=4*(k+366)+8*(k+46)+2052+6144+25600;
 const reserve=actorVIScoreReservation(k);need(reserve.totalBytes===expectedReserve,'modelled_component_bytes');
 const sizes=[4*(k+366),8*(k+46),2052,6144,25600,31744];
 const buffers={};let component=null,destroyed=false;const faults={};let summary;const nativeFaults=[];
 const ctrl=new AbortController();
 try{
  for(let j=0;j<ROLES.length;j++)buffers[ROLES[j]]=device.createBuffer({size:sizes[j],usage:uses[j]});
  const resources={vjp:prepared.modules.vjp,graphNodes:k,model:buffers.model,physics:buffers.physics,input:buffers.input,output:buffers.output,guard:buffers.guard};
  if(negative){
   const before=trace.events.length;
   faults.cap_minus_one=await reject(()=>createActorVIScore(device,resources,{maxBytes:expectedReserve-1}),['resource_limit'],'cap_minus_one');
   faults.bad_buffer=await reject(()=>createActorVIScore(device,{...resources,guard:buffers.input},{maxBytes:expectedReserve}),['resource_limit','unsupported_profile'],'bad_buffer');
   const cancelled=new AbortController();cancelled.abort();
   faults.pre_cancelled=await reject(()=>createActorVIScore(device,resources,{maxBytes:expectedReserve,signal:cancelled.signal}),['cancelled'],'pre_cancelled');
   need(trace.events.length===before,'no_native_component_refusal_events');
  }
  const initAt=trace.events.length;
  component=await createActorVIScore(device,resources,{maxBytes:expectedReserve,signal:ctrl.signal,timeoutMs:75000});
  const init=trace.events.slice(initAt);
  need(init.filter(e=>e[0]==='module').length===1&&init.filter(e=>e[0]==='compile_info').length===1,'component_module');
  exact(init.filter(e=>e[0]==='pipeline'),[['pipeline','actor_vi_score']],'component_pipeline');
  exact(init.filter(e=>e[0]==='bind'),[['bind',1,[[0,3,0,-1],[1,1,0,-1],[2,4,0,-1],[4,2,0,-1],[5,5,0,-1]]]],'component_bindings');
  need(!init.some(e=>['new','write','encoder','dispatch','copy','submit','map','sync_pipeline','indirect'].includes(e[0])),'borrowed_component_init');
  const input=Float32Array.from([n,...a.rows.flat()]);
  device.queue.writeBuffer(buffers.model,0,prepared.stock.buffer);device.queue.writeBuffer(buffers.physics,0,prepared.physics);device.queue.writeBuffer(buffers.input,0,input);
  const enc=device.createCommandEncoder();
  if(negative){const before=trace.events.length;for(const count of [0,65,1.5])faults[`count_${count}`]=await reject(()=>component.encode(enc,count),['unsupported_profile','invalid_readback','resource_limit'],'bad_count');need(trace.events.length===before,'bad_count_no_dispatch');}
  component.encode(enc,n);
  enc.copyBufferToBuffer(buffers.output,0,buffers.map,0,96*n);enc.copyBufferToBuffer(buffers.guard,0,buffers.map,96*n,400*n);device.queue.submit([enc.finish()]);
  await buffers.map.mapAsync(GPUMapMode.READ,0,496*n);
  const read=new Uint8Array(buffers.map.getMappedRange(0,496*n)).slice();buffers.map.unmap();
  need(trace.reads.length===1&&same(trace.reads[0].bytes,read),'native_mapped_bytes');
  const score=read.slice(0,96*n),meta=read.slice(96*n),output=new Float32Array(score.buffer),guard=new Float32Array(meta.buffer);
  let checked=null,refusal=null;try{checked=validateActorVIScoreReadback(input,output,guard);}catch(e){refusal=reason(e);}
  if(a.kind==='uncertain'){need(refusal==='numerically_uncertain'&&checked===null,'native_uncertain_refusal');}
  else {need(refusal===null&&checked!==null,'native_score_readback');const counts={valid:0,invalid:0,terminalOrigin:0,terminalEndpoint:0,unguarded:0,resolved:0};for(let r=0;r<n;r++){const k=guard[r*100];counts.invalid+=+(k===0);counts.valid+=+(k!==0);counts.terminalOrigin+=+(k===5);counts.terminalEndpoint+=+(k===1);counts.unguarded+=+(k===2);counts.resolved+=+(k===3);}exact(checked,counts,'component_count_witness');}
  if(negative){
   const bad=output.slice();bad[0]=NaN;faults.nonfinite_readback=await reject(()=>validateActorVIScoreReadback(input,bad,guard),['invalid_readback'],'nan_readback');
   faults.truncated_readback=await reject(()=>validateActorVIScoreReadback(input,output.slice(0,-1),guard),['invalid_readback'],'short_readback');
   const malformed=guard.slice();malformed[0]=9;faults.malformed_guard=await reject(()=>validateActorVIScoreReadback(input,output,malformed),['invalid_readback'],'bad_guard');
  }
  const calls=trace.events.filter(e=>['new','write','dispatch','copy','submit','map','range','unmap'].includes(e[0]));
  exact(calls,[...sizes.map((v,i)=>['new',i+1,v,uses[i],false]),['write',1,0,sizes[0],0],['write',2,0,sizes[1],0],['write',3,0,4+32*n,0],['dispatch',1,'actor_vi_score',1,1,1,1],['copy',1,4,0,6,0,96*n],['copy',1,5,0,6,96*n,400*n],['submit',1],['map',6,1,0,496*n],['range',6,0,496*n],['unmap',6]],'native_chronology');
  need(by(trace,'sync_pipeline').length===0&&by(trace,'indirect').length===0&&trace.errors===0,'native_no_hidden_work');
  const native={buffers:sizes,usage:uses,bindings:by(trace,'bind')[0][2],pipeline:'actor_vi_score',pipelines:1,modules:1,compile_infos:1,dispatches:1,workgroups:[1,1,1],writes:3,write_bytes:sum(sizes[0],sizes[1],4+32*n),copies:2,copy_bytes:496*n,maps:1,map_bytes:496*n,submits:1,source_model_sha256:await sha(trace.writes[0].bytes),source_physics_sha256:await sha(trace.writes[1].bytes),source_input_sha256:await sha(trace.writes[2].bytes),readback_sha256:await sha(read),trace_sha256:await sha(new TextEncoder().encode(JSON.stringify(calls))),limits:[limits.maxBufferSize,limits.maxStorageBufferBindingSize,limits.maxComputeWorkgroupsPerDimension,limits.maxComputeInvocationsPerWorkgroup,limits.maxComputeWorkgroupSizeX,limits.maxStorageBuffersPerShaderStage]};
  if(negative){
   for(const kind of ['malformed_count','nonfinite_input']){
    const malformed=Float32Array.from([1,...a.rows[0]]);if(kind==='malformed_count')malformed[0]=NaN;else malformed[1]=NaN;
    const start=trace.events.length,readAt=trace.reads.length,writeAt=trace.writes.length;
    device.queue.writeBuffer(buffers.input,0,malformed);const faultEnc=device.createCommandEncoder();component.encode(faultEnc,1);
    faultEnc.copyBufferToBuffer(buffers.output,0,buffers.map,0,96);faultEnc.copyBufferToBuffer(buffers.guard,0,buffers.map,96,400);device.queue.submit([faultEnc.finish()]);
    await buffers.map.mapAsync(GPUMapMode.READ,0,496);const faultRead=new Uint8Array(buffers.map.getMappedRange(0,496)).slice();buffers.map.unmap();
    need(trace.reads.length===readAt+1&&same(trace.reads[readAt].bytes,faultRead),'fault_actual_map');
    const expected=new Float32Array(124);expected[0]=expected[23]=1;need(same(faultRead,bytes(expected)),'malformed_shader_sentinel');
    const id=kind==='malformed_count'?2:3;const events=trace.events.slice(start);
    exact(events,[['write',3,0,36,0],['encoder',id],['dispatch',id,'actor_vi_score',1,1,1,1],['copy',id,4,0,6,0,96],['copy',id,5,0,6,96,400],['submit',id],['map',6,1,0,496],['range',6,0,496],['unmap',6]],'fault_native_chronology');
    nativeFaults.push({kind,dispatches:1,copies:2,maps:1,write_bytes:36,map_bytes:496,input_sha256:await sha(trace.writes[writeAt].bytes),readback_sha256:await sha(faultRead),trace_sha256:await sha(new TextEncoder().encode(JSON.stringify(events)))});
   }
  }
  if(lossTest){const unused=device.createCommandEncoder();device.destroy();destroyed=true;await device.lost;const before=trace.events.length;faults.device_lost=await reject(()=>component.encode(unused,n),['device_lost'],'encode_device_loss');need(trace.events.length===before,'loss_no_dispatch');}
  if(negative){
   const unused=device.createCommandEncoder();ctrl.abort();const before=trace.events.length;faults.cancelled=await reject(()=>component.encode(unused,n),['cancelled'],'encode_cancel');need(trace.events.length===before,'cancel_no_dispatch');
  }
  const closeAt=trace.events.length;component.close();need(trace.events.length===closeAt,'borrowed_close_no_destroy');
  if(a.name==='guard_h_+1'){const unused=device.createCommandEncoder();const before=trace.events.length;faults.closed=await reject(()=>component.encode(unused,n),['closed'],'closed_component');need(trace.events.length===before,'closed_no_dispatch');}
  summary={name:a.name,n,reason:refusal,score:b64(score),meta:b64(meta),score_sha256:await sha(score),meta_sha256:await sha(meta),native,faults,native_faults:nativeFaults};
 }finally{
  component?.close();for(const b of Object.values(buffers))b.destroy();if(!destroyed)device.destroy();destroyed=true;
 }
 need(destroyed&&trace.errors===0,'native_device_cleanup');exact(by(trace,'destroy').map(e=>e[1]).sort((x,y)=>x-y),[1,2,3,4,5,6],'native_buffer_cleanup');need(by(trace,'device_destroy').length===1,'native_device_destroy');
 summary.native.destroyed=6;summary.native.device_destroy=1;summary.native.errors=0;return summary;
}
function sum(...a){return a.reduce((s,x)=>s+x,0);}
async function run(){
 install();const response=await fetch('/fixture.json',{cache:'no-store'});need(response.ok,'fixture_fetch');const fixture=await response.json();
 const records=[];for(let i=0;i<fixture.length;i++){postMessage({progress:i,stage:'score_cell'});records.push(await cell(fixture[i],i===0,i===1));}
 return {software:true,hardware:false,records};
}
run().then(result=>postMessage({ok:true,result}),e=>postMessage({ok:false,label:String(e?.message??'unknown').slice(0,96)}));
