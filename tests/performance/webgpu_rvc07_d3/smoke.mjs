import {capture,replay,waves} from './d3_compile.mjs';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
const fixture=JSON.parse(fs.readFileSync(new URL('./fixture.json',import.meta.url)));
const hash=s=>createHash('sha256').update(s).digest('hex');
const plan=await capture(fixture,hash);
const descriptors=[];
for(const mode of ['serial','width2']){
 let active=0,max=0,destroyed=0;
 const calls=[];
 const d={lost:new Promise(()=>{}),createBuffer:desc=>({...desc,destroy(){destroyed++;}}),
  createShaderModule:({code})=>({code,getCompilationInfo:async()=>({messages:[]})}),
  createBindGroupLayout:desc=>desc,createPipelineLayout:desc=>desc,createBindGroup:desc=>desc,
  async createComputePipelineAsync(desc){calls.push(desc.compute.entryPoint);active++;max=Math.max(max,active);await new Promise(r=>setTimeout(r,1));active--;return {};}
 };
 const r=await replay(d,plan,mode,()=>{});
 assert.equal(r.success,true);assert.equal(r.stats.completed,20);assert.equal(r.stats.started,20);
 assert.equal(r.stats.max_pending,mode==='serial'?1:2);assert.equal(max,r.stats.max_pending);
 assert.equal(destroyed,19);assert.equal(r.stats.errors,0);assert.equal(r.stats.forbidden,0);
 assert.equal(r.training,false);assert.equal(r.dispatches,0);
 assert.deepEqual(calls,waves(plan.plans,mode).flat().map(p=>p.entry));
 descriptors.push({mode,order:calls,max_pending:max});
}
console.log(JSON.stringify({hashes:plan.hashes,descriptor_sha256:plan.descriptor_sha256,descriptors}));
// Independent failure injections do not send any native work; verify partial
// cleanup, no later stage after the width2 wave fails, no false success.
for(const fault of ['info','reject','loss']){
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
 const r=await replay(d,plan,'width2',()=>{});
 assert.equal(r.success,false);assert.equal(r.reason,{info:'compile_error',reject:'other',loss:'device_lost'}[fault]);
 assert.equal(destroyed,19);assert.equal(r.stats.forbidden,0);
 assert.equal(calls.includes('actor_c_rollout'),false);
 assert.equal(r.stats.completed<20,true);
}
