import {diagnose} from './diagnose.mjs';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
const fixture=JSON.parse(fs.readFileSync(new URL('./fixture.json',import.meta.url)));
const hash=s=>createHash('sha256').update(s).digest('hex');
let calls=0,destroyed=0;
const d={limits:{maxBufferSize:96*1024**2,maxStorageBufferBindingSize:96*1024**2,maxStorageBuffersPerShaderStage:8,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:65535},
 lost:new Promise(()=>{}),createBuffer:({size,usage})=>({size,usage,destroy(){destroyed++;}}),
 createShaderModule:()=>({getCompilationInfo:async()=>({messages:[]})}),createBindGroupLayout:()=>({}),createPipelineLayout:()=>({}),createBindGroup:()=>({}),createComputePipelineAsync:async()=>{calls++;return {};}
};
const r=await diagnose(d,fixture,()=>{},hash);
assert.equal(r.success,true);assert.equal(calls,20);assert.equal(r.steps.length,20);assert.equal(destroyed,r.stats.allocation);
assert.equal(r.stats.forbidden,0);assert.equal(r.training,false);assert.equal(r.dispatches,0);
assert.ok(r.steps.every(s=>s.module.end!==null&&s.info.end!==null&&s.pipeline.end!==null));
console.log(JSON.stringify(r.hashes));
