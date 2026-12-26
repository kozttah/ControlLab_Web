import fs from 'node:fs';import assert from 'node:assert/strict';import {prepare,Resident,STRIDE} from './resident.mjs';
const fixtures=['ring-initial','ring-descent','vant-initial','vant-descent'].map(n=>JSON.parse(fs.readFileSync(new URL('./fixtures/wgsl-'+n+'.json',import.meta.url))));
const prepared=fixtures.map(f=>prepare(f.descriptor.model));
assert.equal(STRIDE,24);assert.equal(prepared[0].shader,prepared[1].shader);assert.equal(prepared[2].shader,prepared[3].shader);assert.notEqual(prepared[0].shader,prepared[2].shader);
for(const p of prepared){assert.ok(p.buffer instanceof Float32Array&&p.buffer.every(Number.isFinite));assert.ok(p.shader.includes('fn all_vjp')&&p.shader.includes('fn greedy')&&p.shader.includes('fn vjp'));}
let bad=structuredClone(fixtures[0].descriptor.model);bad.ir.nodes[0].opcode=123;assert.throws(()=>prepare(bad));
bad=structuredClone(fixtures[0].descriptor.model);bad.scale[0]=0;assert.throws(()=>prepare(bad));
let destroyed=0,uploads=0;
const dummy={limits:{maxBufferSize:1e7,maxStorageBufferBindingSize:1e7,maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxStorageBuffersPerShaderStage:3,maxComputeWorkgroupsPerDimension:65535},lost:new Promise(()=>{}),createBuffer:()=>({destroy(){destroyed++;}}),queue:{writeBuffer(){uploads++;}}};
assert.throws(()=>new Resident(dummy,prepared[0],8192,100));const r=new Resident(dummy,prepared[0],1024);assert.equal(uploads,1);r.updateModel(prepared[1]);assert.equal(uploads,2);assert.throws(()=>r.updateModel(prepared[2]));r.close();r.close();assert.equal(destroyed,4);console.log('PASS static generator, IR guards, reuse, memory cap and lifetime; no shader compilation or GPU execution.');
