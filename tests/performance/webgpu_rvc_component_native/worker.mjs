import {install,beginTrace,isSoftware,sha,need} from './native.mjs';
import {prepareSelective} from './selective.js';
import {createActorCRollout,actorCRolloutReservation,validateActorCRolloutReadback,prepareActorCRolloutShader} from './rollout.js';
import {createActorCTerm,actorCTermReservation,actorCTermBindings,prepareActorCTermShaders} from './term.js';
const bytes=v=>new Uint8Array(v.buffer,v.byteOffset,v.byteLength);
const b64=v=>{let a=[];for(let i=0;i<v.length;i+=8192)a.push(String.fromCharCode(...v.subarray(i,i+8192)));return btoa(a.join(''));};
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const events=(t,k)=>t.events.filter(e=>e[0]===k);
const ROLES=['origins','permutation','network','physics','progress','rollout','rolloutControl','rowGB','rowStats','cAccumulator','reduced','scoreInput','scoreOut','guardMeta','model','audit'];
const COPIES=['rollout','rolloutControl','progress','reduced','network','audit','scoreOut','guardMeta'];
const reason=e=>e?.reason??null;
async function reject(fn,want,label){let v=null;try{await fn();}catch(e){v=reason(e);}need(v===want,label);return v;}
const labels=new Set(['fixture_fetch','fixture_cell','shader_pin','native_allocations','native_encoders','runtime_timeout','readback_nan','software_adapter','secure_worker','component_inventory','cap_rollout','cap_term','alias_rollout','alias_term','cancel_open','no_refusal_events','bound_footprint','init_chronology','native_bindings','native_dispatch','native_transfer','native_map','native_finite','readback_invalid','readback_size','readback_flags','cancel_encode','closed_encode','loss_encode','no_fault_dispatch','native_cleanup','native_no_hidden','native_identity','trace_bound','native_method','one_device','pass','bind_index','dispatch']);
async function run(index){
 need(self.isSecureContext&&self.crossOriginIsolated,'secure_worker');install();
 const response=await fetch('/fixture.json',{cache:'no-store'});need(response.ok,'fixture_fetch');const a=(await response.json())[index];need(a&&Array.isArray(a.origins),'fixture_cell');
 const trace=beginTrace();const adapter=await navigator.gpu.requestAdapter();need(isSoftware(adapter),'software_adapter');const device=await adapter.requestDevice();
 const rows=a.origins.length,K=a.model.ir.nodes.length,B=actorCRolloutReservation(K,rows),T=actorCTermReservation(K,rows,true);
 const prepared=prepareSelective(a.model,[0,0],Float32Array.from(a.physics));
 const pinned=(await (await fetch('/pins.json',{cache:'no-store'})).json()).shaders[a.name];
 const shaders={...prepareActorCRolloutShader(prepared.modules.vjp,K,rows),...prepareActorCTermShaders(prepared.modules.vjp,K,rows,true)};
 const shaderHashes=Object.fromEntries(await Promise.all(Object.entries(shaders).map(async ([k,v])=>[k,await sha(new TextEncoder().encode(v))])));
 need(Object.keys(shaderHashes).length===9&&Object.entries(shaderHashes).every(([k,v])=>pinned[k]===v),'shader_pin');
 const sizes=Object.fromEntries([...B.resources,...T.resources].map(r=>[r.name,r.size]));
 need(T.newBytes===0&&B.newBytes===86288&&ROLES.every(r=>Number.isSafeInteger(sizes[r])),'component_inventory');
 const usage=ROLES.map(r=>['origins','permutation','network','physics','progress','model'].includes(r)?136|(['network','progress'].includes(r)?4:0):128|(COPIES.includes(r)?4:0));
 let total=0;for(const k of COPIES)total+=sizes[k];
 const footprint=Object.values(sizes).reduce((s,x)=>s+x,0)+total;
 need(6*footprint+2097152<=96*1024**2,'bound_footprint');
 let rollout=null,term=null,destroyed=false;const buffs={};let result=null;const sig=new AbortController();const faults={};
 const pr=new Uint32Array(56);pr[0]=rows;if(a.name==='zero_moments'){pr[2]=pr[3]=3;}pr[38]=a.name.endsWith('RBC')?4:3;new Float32Array(pr.buffer)[10]=1e30;
 const writes={origins:Float32Array.from(a.origins.flat()),permutation:Uint32Array.from(a.order),network:Float32Array.from(a.network),physics:prepared.physics,progress:pr,model:prepared.stock.buffer};
 try{
  for(let j=0;j<ROLES.length;j++){const r=ROLES[j];buffs[r]=device.createBuffer({size:sizes[r],usage:usage[j]});}
  buffs.map=device.createBuffer({size:total,usage:9});
  need(same(events(trace,'new'),[...ROLES.map((k,i)=>['new',i+1,sizes[k],usage[i],false]),['new',17,total,9,false]])&&events(trace,'device').length===1,'native_allocations');
  const roll={graphNodes:K,rows,vjp:prepared.modules.vjp,...Object.fromEntries(B.resources.map(r=>[r.name,buffs[r.name]]))};
  const trm={graphNodes:K,rows,vjp:prepared.modules.vjp,...Object.fromEntries(T.resources.map(r=>[r.name,buffs[r.name]]))};
  if(index===0){
   let before=trace.events.length;faults.cap_rollout=await reject(()=>createActorCRollout(device,roll,{maxBytes:B.totalBytes-1}),'resource_limit','cap_rollout');
   faults.cap_term=await reject(()=>createActorCTerm(device,trm,{maxBytes:T.totalBytes-1}),'resource_limit','cap_term');
   faults.alias_rollout=await reject(()=>createActorCRollout(device,{...roll,rollout:buffs.network}),'resource_limit','alias_rollout');
   faults.alias_term=await reject(()=>createActorCTerm(device,{...trm,rollout:buffs.rowGB}),'resource_limit','alias_term');
   const c=new AbortController();c.abort();faults.cancel_open=await reject(()=>createActorCTerm(device,trm,{signal:c.signal}),'cancelled','cancel_open');
   need(trace.events.length===before,'no_refusal_events');
  }
  const begin=trace.events.length;
  rollout=await createActorCRollout(device,roll,{maxBytes:B.totalBytes,timeoutMs:75000,signal:sig.signal});
  term=await createActorCTerm(device,trm,{maxBytes:T.totalBytes,timeoutMs:75000,signal:sig.signal});
  const init=trace.events.slice(begin),names=['actor_c_rollout','actor_c_scan',...Object.keys(actorCTermBindings(true))];
  need(same(init.filter(e=>e[0]==='pipeline'),names.map(k=>['pipeline',k]))&&events(trace,'compile_info').length===9&&events(trace,'module').length===9&&!init.some(e=>['new','write','encoder','dispatch','copy','submit','map','sync_pipeline','indirect'].includes(e[0])),'init_chronology');
  const id=r=>ROLES.indexOf(r)+1;
  const binds=[B.resources.map(r=>[r.binding,id(r.name),0,-1]), B.resources.filter(r=>['progress','rolloutControl'].includes(r.name)).map(r=>[r.binding,id(r.name),0,-1]),...Object.values(actorCTermBindings(true)).map(rs=>rs.map(r=>[r.binding,id(r.name),0,-1]))];
  need(same(events(trace,'bind'),binds.map((v,i)=>['bind',i+1,v])),'native_bindings');
  for(const [r,v] of Object.entries(writes))device.queue.writeBuffer(buffs[r],0,v);
  const enc=device.createCommandEncoder();
  rollout.encode(enc);term.encode(enc);
  let at=0;for(const r of COPIES){enc.copyBufferToBuffer(buffs[r],0,buffs.map,at,sizes[r]);at+=sizes[r];}
  device.queue.submit([enc.finish()]);let timer;try{await Promise.race([buffs.map.mapAsync(GPUMapMode.READ,0,total),new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('runtime_timeout')),30000);})]);}finally{clearTimeout(timer);}
  const data=new Uint8Array(buffs.map.getMappedRange(0,total)).slice();buffs.map.unmap();
  need(trace.reads.length===1&&trace.reads[0].bytes.every((v,i)=>v===data[i])&&trace.reads[0].bytes.length===data.length,'native_map');
  const expected=[['actor_c_rollout',1],['actor_c_scan',1],['actor_c_init',6]];
  for(let i=0;i<16;i++)expected.push(['actor_c_forward',1],['actor_c_score',1],['actor_c_vjp',1],['actor_c_accumulate',6],['actor_c_stats',1]);
  expected.push(['actor_c_finish',1]);
  const ds=expected.map(([name,x])=>['dispatch',1,name,names.indexOf(name)+1,x,1,1]);
  need(same(events(trace,'dispatch'),ds),'native_dispatch');
  const calls=trace.events.filter(e=>['write','dispatch','copy','submit','map','range','unmap'].includes(e[0]));
  at=0;const copy= COPIES.map(r=>{const c=['copy',1,id(r),0,ROLES.length+1,at,sizes[r]];at+=sizes[r];return c;});
  need(same(calls,[...Object.entries(writes).map(([r,v])=>['write',id(r),0,v.byteLength,0]),...ds,...copy,['submit',1],['map',ROLES.length+1,1,0,total],['range',ROLES.length+1,0,total],['unmap',ROLES.length+1]]),'native_transfer');
  const vis=new Uint32Array(data.buffer,0,21504),ctl=new Uint32Array(data.buffer,86016,68).slice();
  // Terminal C stores tile bookkeeping in global ctl65..67, restore only
  // those for rollout-specific structural validation; actual bytes preserved.
  ctl.fill(0,65);validateActorCRolloutReadback(vis,ctl,rows);
  if(index===0){
   const bad=vis.slice();bad[14]=99;faults.bad_padding=await reject(()=>validateActorCRolloutReadback(bad,ctl,rows),'invalid_readback','readback_flags');
   faults.bad_size=await reject(()=>validateActorCRolloutReadback(vis.slice(1),ctl,rows),'invalid_readback','readback_size');
   sig.abort();const unused=device.createCommandEncoder(),before=trace.events.length;
   faults.cancel_encode=await reject(()=>term.encode(unused),'cancelled','cancel_encode');need(trace.events.length===before,'no_fault_dispatch');
  }
  if(index===1){const unused=device.createCommandEncoder();device.destroy();destroyed=true;await device.lost;const before=trace.events.length;
   faults.loss_encode=await reject(()=>term.encode(unused),'device_lost','loss_encode');need(trace.events.length===before,'no_fault_dispatch');}
  if(index===2){const bad=vis.slice();const first=Array.from(ctl.slice(0,rows)).findIndex(v=>(v&255)>0);new Float32Array(bad.buffer)[first*336]=NaN;faults.bad_nan=await reject(()=>validateActorCRolloutReadback(bad,ctl,rows),'invalid_readback','readback_nan');term.close();const unused=device.createCommandEncoder(),before=trace.events.length;
   faults.closed_encode=await reject(()=>term.encode(unused),'closed','closed_encode');need(trace.events.length===before,'no_fault_dispatch');}
  need(trace.errors===0&&!events(trace,'sync_pipeline').length&&!events(trace,'indirect').length,'native_no_hidden');
  need(events(trace,'encoder').length===(index<3?2:1),'native_encoders');
  result={name:a.name,raw:b64(data),raw_sha256:await sha(data),native:{
   roles:ROLES,sizes:ROLES.map(r=>sizes[r]),usage,footprint,modelled:6*footprint+2097152,
   bindings:binds,pipelines:names,shader_hashes:shaderHashes,dispatches:ds.length,writes:trace.writes.length,write_bytes:trace.writes.reduce((s,w)=>s+w.bytes.length,0),
   copies:copy.length,maps:1,submits:1,encoders:events(trace,'encoder').length,allocations:events(trace,'new').length,map_bytes:total,trace_sha256:await sha(new TextEncoder().encode(JSON.stringify(calls))),
   write_sha256:await Promise.all(trace.writes.map(w=>sha(w.bytes))),errors:trace.errors},faults};
 }finally{
  rollout?.close();term?.close();for(const b of Object.values(buffs))b.destroy();if(!destroyed)device.destroy();
 }
 need(trace.errors===0&&same(events(trace,'destroy').map(x=>x[1]).sort((a,b)=>a-b),Array.from({length:17},(_,i)=>i+1))&&events(trace,'device_destroy').length===1,'native_cleanup');
 result.native.destroyed=17;result.native.device_destroy=1;return result;
}
self.onmessage=e=>{run(e.data).then(r=>postMessage({ok:true,result:r}),e=>{const label=e?.message;postMessage({ok:false,label:labels.has(label)?label:reason(e)==='timeout'?'timeout':reason(e)==='invalid_readback'?'readback_invalid':'unknown_worker_error'});});};
