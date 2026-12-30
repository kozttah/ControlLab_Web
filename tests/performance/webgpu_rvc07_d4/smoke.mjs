import {capture,replay} from './d4_compile.mjs';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
const fixture=JSON.parse(fs.readFileSync(new URL('./fixture.json',import.meta.url)));
const hash=s=>createHash('sha256').update(s).digest('hex');
const plans={};
for(const variant of ['baseline','omission','rbc'])plans[variant]=await capture(fixture,hash,variant);
assert.equal(plans.baseline.descriptor_sha256,'28073dbecdf3b7d5b0a870f517e73a855f0cd70a8b281375b0c0e6b986cb69aa');
assert.deepEqual(plans.rbc,plans.baseline);
assert.deepEqual(plans.omission.buffers,plans.baseline.buffers);
assert.deepEqual(plans.omission.plans,plans.baseline.plans.filter(p=>p.entry!=='actor_vi_score'));
const out={};
for(const variant of ['baseline','omission']){
 const plan=plans[variant];
 for(const fault of ['none','info','reject','loss']){
  let destroyed=0,lose;
  const calls=[],lost=new Promise(resolve=>{lose=resolve;});
  const d={lost,createBuffer:desc=>({...desc,destroy(){destroyed++;}}),
   createShaderModule:({code})=>({code,getCompilationInfo:async()=>({messages:fault==='info'&&code===plan.plans.find(p=>p.entry==='actor_c_score').code?[{type:'error'}]:[]})}),
   createBindGroupLayout:desc=>desc,createPipelineLayout:desc=>desc,createBindGroup:desc=>desc,
   async createComputePipelineAsync(desc){const entry=desc.compute.entryPoint;calls.push(entry);
    if(entry==='actor_c_score'){if(fault==='reject')throw Error('test_rejection');if(fault==='loss'){lose({});return new Promise(()=>{});}}
    await new Promise(r=>setTimeout(r,1));return {};
   }
  };
  const r=await replay(d,plan,variant,()=>{});
  assert.equal(destroyed,19);assert.equal(r.stats.forbidden,0);assert.equal(r.stats.max_pending,1);assert.equal(r.dispatches,0);assert.equal(r.training,false);
  if(fault==='none'){assert.equal(r.success,true);assert.equal(r.stats.completed,plan.plans.length);assert.deepEqual(calls,plan.plans.map(p=>p.entry));}
  else{assert.equal(r.success,false);assert.equal(r.reason,{info:'compile_error',reject:'other',loss:'device_lost'}[fault]);assert.equal(calls.includes('actor_c_vjp'),false);}
 }
 out[variant]={hashes:plan.hashes,descriptor_sha256:plan.descriptor_sha256,order:plan.plans.map(p=>p.entry)};
}
console.log(JSON.stringify(out));
