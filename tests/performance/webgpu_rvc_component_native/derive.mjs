// Offline derivation only: no WebGPU API or native compile.
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import {prepareSelective} from './selective.js';
import {prepareActorCRolloutShader} from './rollout.js';
import {prepareActorCTermShaders} from './term.js';
const sha=s=>createHash('sha256').update(s).digest('hex');
const f=JSON.parse(fs.readFileSync(new URL('./fixture.json',import.meta.url),'utf8'));
const out={};
for(const a of f){
 const k=a.model.ir.nodes.length,n=a.origins.length;
 const v=prepareSelective(a.model,[0,0],Float32Array.from(a.physics)).modules.vjp;
 const sh={...prepareActorCRolloutShader(v,k,n),...prepareActorCTermShaders(v,k,n,true)};
 out[a.name]=Object.fromEntries(Object.entries(sh).map(([name,src])=>[name,sha(src)]));
}
console.log(JSON.stringify(out));
