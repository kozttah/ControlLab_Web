// Offline source comparison, independent of native output or GPU.
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import {prepareSelective} from './selective.js';
import {prepareActorCRolloutShader} from './rollout.js';
import {prepareActorCTermShaders} from './term.js';
const sha=s=>createHash('sha256').update(s).digest('hex');
const helper=`fn actor_c_tanh(raw:f32)->f32{
 if(!finite(raw)){return raw;}
 if(raw==0.){return raw;}
 if(raw>=10.){return 1.;}
 if(raw<=-10.){return -1.;}
 return tanh(raw);
}
`;
const f=JSON.parse(fs.readFileSync(new URL('./fixture.json',import.meta.url),'utf8'));
const current={},reversed={};
function once(s,a,b){
 if(s.split(a).length!==2)throw Error('reverse_shader');
 return s.replace(a,b);
}
for(const a of f){
 const k=a.model.ir.nodes.length,n=a.origins.length;
 const v=prepareSelective(a.model,[0,0],Float32Array.from(a.physics)).modules.vjp;
 const sh={...prepareActorCRolloutShader(v,k,n),...prepareActorCTermShaders(v,k,n,true)};
 current[a.name]={};reversed[a.name]={};
 for(const [name,src] of Object.entries(sh)){
  current[a.name][name]=sha(src);
  let old=src;
  if(name==='actor_c_rollout'||name==='actor_c_forward'){
   old=once(once(src,helper,''),'y[k]=actor_c_tanh(raw);','y[k]=tanh(raw);');
  }else if(src.includes('actor_c_tanh'))throw Error('unexpected_shader_seam');
  reversed[a.name][name]=sha(old);
 }
}
console.log(JSON.stringify({current,reversed}));
