import assert from "node:assert/strict";
import test from "node:test";
import {prepareProductActorCPrograms,validateProductActorCPack} from "../../../web/worker/optimal_webgpu_product_actor_c.ts";
import {prepareSelective} from "../../../web/worker/optimal_webgpu_rvi_selective.ts";
import {prepareActorCRolloutShader} from "../../../web/worker/optimal_webgpu_actor_c_rollout.ts";
import {prepareActorCTermShaders} from "../../../web/worker/optimal_webgpu_actor_c_term.ts";

function prepared(){
  const k=5;
  const model={
    ir:{nodes:Array.from({length:k},()=>({opcode:0,a:0,b:0,c:.125})),outputs:Array(6).fill(0),symbols:Array.from({length:8},(_,i)=>"v"+i)},
    dt:.25,substeps:1,
    params:[Array.from({length:6},()=>Array(14).fill(0)),Array(14).fill(0),Array.from({length:14},()=>Array(14).fill(0)),
      Array(14).fill(0),Array.from({length:14},()=>[0]),[0]],
    state_lower:Array(6).fill(-.5),state_upper:Array(6).fill(1),target_lower:Array(6).fill(0),target_upper:Array(6).fill(.25),
    center:Array(6).fill(.25),scale:Array(6).fill(.75),action_lower:[-.25,-1],action_upper:[.75,.5],
  };
  const raw=[...Array(k).fill(.125),...model.state_lower,...model.state_upper,...model.target_lower,...model.target_upper,
    ...model.center,...model.scale,...model.action_lower,...model.action_upper,.125,-.125,.25,1/2,1/3,1/6];
  const hi=raw.map(Math.fround),lo=raw.map((v,i)=>Math.fround(v-hi[i]));
  return prepareSelective(model,[.125,-.125],Float32Array.from([...hi,...lo]));
}

test("product C shader row guards match accepted source and allow actual non-Q01 rows",()=>{
 const p=prepared(),v=p.modules.vjp;
 const stockRoll=prepareActorCRolloutShader(v,p.graph,1534),stockTerm=prepareActorCTermShaders(v,p.graph,1534,false);
 const same=prepareProductActorCPrograms(v,p.graph,1534),changed=prepareProductActorCPrograms(v,p.graph,1497);
 for(const [name,code] of Object.entries({...stockRoll,...stockTerm})){
  assert.equal(same[name].code,code);
  const generic=name==="actor_c_rollout"||name==="actor_c_scan"||name==="actor_c_init";
  assert.equal(changed[name].code,generic?code.replace("1534u","1497u"):code);
 }
 assert.match(changed.actor_c_rollout.code,/\(state\[i\]-model\[29u\+i\]\)\/model\[35u\+i\]/);
 assert.equal(Object.keys(changed).length,14);
});

const P=338,O=7*P;
function zeroPack(rows:number){
 const words=new Uint32Array(O+56),f=new Float32Array(words.buffer),batches=Math.ceil(rows/64),tail=rows-(batches-1)*64;
 words[O]=words[O+1]=rows;words[O+5]=words[O+7]=batches;words[O+38]=3;
 f[O+10]=1;
 words[O+44]=rows;words[O+45]=words[O+47]=tail;words[O+46]=64;
 words[O+48]=words[O+53]=rows;
 return words;
}
test("epoch-pack validation uses actual variable row count and aligned tail; malformed counters fail",()=>{
 for(const rows of [339,1472,1497,1536]){
  const words=zeroPack(rows),prior=new Uint32Array(3*P);
  assert.equal(validateProductActorCPack(words,rows,0,prior,3).updates,0);
  words[O+5]++;
  assert.throws(()=>validateProductActorCPack(words,rows,0,prior,3),{message:"invalid_readback"});
 }
});
