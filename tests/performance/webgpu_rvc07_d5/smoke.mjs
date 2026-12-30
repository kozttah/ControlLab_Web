import {capture,replay} from './d5_compile.mjs';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
const fixture=JSON.parse(fs.readFileSync(new URL('./fixture.json',import.meta.url)));
const hash=s=>createHash('sha256').update(s).digest('hex');
const a=await capture(fixture,hash,'baseline'), b=await capture(fixture,hash,'shared');
assert.equal(a.descriptor_sha256,'28073dbecdf3b7d5b0a870f517e73a855f0cd70a8b281375b0c0e6b986cb69aa');
assert.equal(a.buffers.length,19);assert.equal(b.buffers.length,21);assert.deepEqual(b.buffers.slice(17,19),[{size:4,usage:136},{size:4,usage:136}]);
assert.deepEqual(a.buffers,[...b.buffers.slice(0,17),...b.buffers.slice(19)]);
const remap=bind=>bind.map(e=>({...e,index:e.index>=17?e.index+2:e.index}));
for(const p of a.plans.filter(p=>!['actor_vi_score','actor_c_score'].includes(p.entry))){
 const q=b.plans.find(q=>q.entry===p.entry);assert.equal(q.code,p.code);assert.deepEqual(q.layout,p.layout);assert.deepEqual(q.binds,[remap(p.binds[0])]);
}
assert.deepEqual(b.plans.map(p=>p.entry),a.plans.filter(p=>p.entry!=='actor_vi_score').map(p=>p.entry==='actor_c_score'?'actor_shared_score':p.entry));
const c=a.plans.find(p=>p.entry==='actor_c_score'),r=a.plans.find(p=>p.entry==='actor_vi_score'),p=b.plans.find(p=>p.entry==='actor_shared_score');
assert.deepEqual(p.layout.entries.slice(0,7),c.layout.entries);assert.deepEqual(p.layout.entries[7],{binding:7,visibility:4,buffer:{type:'read-only-storage'}});
assert.deepEqual(p.binds[0].slice(0,7),remap(c.binds[0]));assert.deepEqual(p.binds[1].slice(0,7),remap(c.binds[0]));
assert.deepEqual(p.binds[0][7],{binding:7,index:18});assert.deepEqual(p.binds[1][7],{binding:7,index:17});
for(const e of remap(r.binds[0]))assert.deepEqual(p.binds[1].find(x=>x.binding===e.binding),e);
const out={};
for(const [variant,plan] of [['baseline',a],['shared',b]]){
 for(const fault of ['none','info','reject','loss']){
  let destroyed=0,lose;
  const calls=[],lost=new Promise(resolve=>{lose=resolve;}),score=variant==='baseline'?'actor_c_score':'actor_shared_score';
  const d={lost,createBuffer:desc=>({...desc,destroy(){destroyed++;}}),createShaderModule:({code})=>({code,getCompilationInfo:async()=>({messages:fault==='info'&&code===plan.plans.find(p=>p.entry===score).code?[{type:'error'}]:[]})}),createBindGroupLayout:desc=>desc,createPipelineLayout:desc=>desc,createBindGroup:desc=>desc,
   async createComputePipelineAsync(desc){const entry=desc.compute.entryPoint;calls.push(entry);if(entry===score){if(fault==='reject')throw Error('test_rejection');if(fault==='loss'){lose({});return new Promise(()=>{});}}await new Promise(r=>setTimeout(r,1));return {};}};
  const res=await replay(d,plan,variant,()=>{});
  assert.equal(destroyed,plan.buffers.length);assert.equal(res.stats.forbidden,0);assert.equal(res.stats.max_pending,1);assert.equal(res.dispatches,0);assert.equal(res.training,false);
  if(fault==='none'){assert.equal(res.success,true);assert.equal(res.stats.completed,plan.plans.length);assert.deepEqual(calls,plan.plans.map(p=>p.entry));}
  else{assert.equal(res.success,false);assert.equal(res.reason,{info:'compile_error',reject:'other',loss:'device_lost'}[fault]);assert.equal(calls.includes('actor_c_vjp'),false);}
 }
 out[variant]={hashes:plan.hashes,descriptor_sha256:plan.descriptor_sha256,order:plan.plans.map(p=>p.entry)};
}
console.log(JSON.stringify(out));
