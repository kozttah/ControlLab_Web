import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {prepareSelective} from "../../../web/worker/optimal_webgpu_rvi_selective.ts";
import type {Model} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import {prepareActorRShaders} from "../../../web/worker/optimal_webgpu_actor_r.ts";
import {ACTOR_C_TANH_WGSL} from "../../../web/worker/optimal_webgpu_actor_c_tanh.ts";
import {prepareActorCRolloutShader} from "../../../web/worker/optimal_webgpu_actor_c_rollout.ts";
import {prepareActorCTermShaders} from "../../../web/worker/optimal_webgpu_actor_c_term.ts";

const sha=(s:string)=>createHash("sha256").update(s).digest("hex");
const source=(name:string)=>readFileSync(fileURLToPath(new URL("../../../web/worker/"+name,import.meta.url)),"utf8");
const f32=Math.fround;
const word=new Uint32Array(1),flt=new Float32Array(word.buffer);
function fromBits(bits:number){word[0]=bits;return flt[0];}
function bits(x:number){flt[0]=x;return word[0];}
function once(text:string,old:string,newText:string){
 assert.equal(text.split(old).length,2);return text.replace(old,newText);
}
function shaderFixture(){
 const zeros=(n:number)=>Array(n).fill(0) as number[];
 const model:Model={ir:{nodes:[{opcode:0,a:-1,b:-1,c:0},{opcode:1,a:6,b:-1,c:0}],outputs:[1,0,0,0,0,0],symbols:Array.from({length:8},(_,i)=>"s"+i)},dt:.18,substeps:1,
 params:[Array.from({length:6},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(14)),zeros(14),Array.from({length:14},()=>zeros(1)),zeros(1)],
 state_lower:Array(6).fill(-1),state_upper:Array(6).fill(1),target_lower:Array(6).fill(-.2),target_upper:Array(6).fill(.2),center:zeros(6),scale:Array(6).fill(1),action_lower:[-1,-.4],action_upper:[.6,1]};
 const raw=[0,0,...model.state_lower as number[],...model.state_upper as number[],...model.target_lower as number[],...model.target_upper as number[],...model.center as number[],...model.scale as number[],...model.action_lower as number[],...model.action_upper as number[],0,0,.18,.5,1/3,1/6],hi=raw.map(f32);
 return prepareSelective(model,[0,0],Float32Array.from([...hi,...raw.map((v,i)=>f32(v-hi[i]))])).modules.vjp;
}

// Test the normative branch source, then exercise its mathematical semantics
// with an independent JS f32 model. This is not WGSL/native execution.
test("C saturation branch is lazy, finite-first, preserves signed zero and delegates the interior",()=>{
 assert.equal(ACTOR_C_TANH_WGSL,`fn actor_c_tanh(raw:f32)->f32{
 if(!finite(raw)){return raw;}
 if(raw==0.){return raw;}
 if(raw>=10.){return 1.;}
 if(raw<=-10.){return -1.;}
 return tanh(raw);
}
`);
 const expected=(x:number)=>f32(Math.tanh(x));
 const calls:number[]=[];
 const branch=(x:number):number=>{
  if(!Number.isFinite(x)||x===0)return x;
  if(x>=10)return 1;if(x<=-10)return -1;
  calls.push(x);return expected(x);
 };
 const below=fromBits(bits(10)-1),above=fromBits(bits(10)+1),max=fromBits(0x7f7fffff);
 assert.ok(below<10&&above>10&&Number.isFinite(max));
 // Mathematical distance to 1 at cutoff is less than half a binary32 ulp.
 assert.ok(2/(Math.exp(20)+1)<2**-25);
 for(const x of [0,-0,9,-9,below,-below,10,-10,above,-above,100,-100,max,-max]){
  const y=branch(x);
  assert.equal(bits(y),bits(expected(x)),String(x));
  if(Math.abs(x)>=10)assert.equal(f32(1-f32(y*y)),0);
 }
 assert.deepEqual(calls,[9,-9,below,-below]);
 for(const x of [Infinity,-Infinity,NaN]){
  const y=branch(x);assert.ok(!Number.isFinite(y));
  assert.equal(Number.isFinite(x)&&Number.isFinite(y),false);
 }
 assert.equal(calls.length,4);
 assert.equal(bits(branch(-0)),0x80000000);
});

test("C rollout and term share exactly one helper and reevaluate the same command/derivative; no other kernels change",()=>{
 const v=shaderFixture(),roll=prepareActorCRolloutShader(v,2,1);
 for(const audit of [false,true]){
  const term=prepareActorCTermShaders(v,2,1,audit);
  for(const [name,code] of Object.entries({...roll,...term})){
   const corrected=name==="actor_c_rollout"||name==="actor_c_forward";
   assert.equal(code.split(ACTOR_C_TANH_WGSL).length,corrected?2:1,name);
   assert.equal(code.split("y[k]=actor_c_tanh(raw);").length,corrected?2:1,name);
  }
  assert.ok(roll.actor_c_rollout.includes("finite(raw)&&finite(y[k])"));
  assert.ok(term.actor_c_forward.includes("finite(raw_y[k])&&finite(y[k])"));
  assert.ok(term.actor_c_forward.includes("bitcast<u32>(physical)==rollout[slot+12u+k]"));
  assert.ok(term.actor_c_forward.includes("bitcast<u32>(min_margin)==rollout[slot+20u]"));
  assert.ok(term.actor_c_vjp.includes("1.-y[k]*y[k]"));
 }
 // Endpoint selection protects asymmetric bounds from centre/scale rounding.
 // Same math in both generated shaders; derivative at saturation is zero.
 assert.ok(roll.actor_c_rollout.includes("select(select(center+scale*y[k],high,y[k]==1.),low,y[k]==-1.)"));
 assert.ok(prepareActorCTermShaders(v,2,1,true).actor_c_forward.includes("select(select(center+scale*y[k],high,y[k]==1.),low,y[k]==-1.)"));
 for(const [low,high] of [[f32(-1),f32(.6)],[f32(-.4),f32(1)]]){
  const scale=f32(f32(high-low)/2),center=f32(f32(low/2)+f32(high/2));
  for(const y of [-1,1]){
   const u=y===-1?low:y===1?high:f32(center+f32(scale*y));
   assert.equal(bits(u),bits(y===-1?low:high));
   assert.equal(f32(f32(f32(.6*scale)/16)*f32(1-f32(y*y))),0);
  }
 }
 const stock=prepareActorRShaders(true).actor_forward_vjp;
 assert.ok(stock.includes("y[k]=tanh(raw);")&&!stock.includes("actor_c_tanh"));
});

test("A1/D1 source bytes recover exactly by reversing only the C seam",()=>{
 const importLine='import {ACTOR_C_TANH_WGSL} from "./optimal_webgpu_actor_c_tanh.ts";\n';
 let rollout=once(source("optimal_webgpu_actor_c_rollout.ts"),importLine,"");
 rollout=once(rollout,'const head=replaceOnce(between(original,"  var raw=net[336u+k];","let target_u=teacher"),"y[k]=tanh(raw);","y[k]=actor_c_tanh(raw);");',
  'const head=between(original,"  var raw=net[336u+k];","let target_u=teacher");');
 rollout=once(rollout,'${types}${finite}${ACTOR_C_TANH_WGSL}${flow}','${types}${finite}${flow}');
 assert.equal(sha(rollout),"62b6249d26dbc188a50b613c389ab87d7a0c4080e08937129e2f50bc62962d35");
 let term=once(source("optimal_webgpu_actor_c_term.ts"),importLine,"");
 term=once(term,'raw_y[k]=raw;y[k]=actor_c_tanh(raw);','raw_y[k]=raw;y[k]=tanh(raw);');
 term=once(term,'${helpers}${ACTOR_C_TANH_WGSL}${audit?auditBase:""}','${helpers}${audit?auditBase:""}');
 term=once(term,'if(!finite(n)){atomicOr(&pr[4],1u);return;}',"");
 assert.equal(sha(term),"edb17dc5243a2626018e2eae1a745ff48df1f4f4a3e057439d4e1fd55fdf9c3c");
});
