import assert from "node:assert/strict";
import test from "node:test";
import {prepareProductViLayout, type ProductPhysicalInputs, type ProductViSchedule} from "../../../web/worker/optimal_webgpu_product_vi_layout.ts";

function input(k=3):ProductPhysicalInputs {
  const model={
    ir:{nodes:Array.from({length:k},()=>({opcode:0,a:0,b:0,c:.125})),
      outputs:Array.from({length:6},()=>0),symbols:Array.from({length:8},(_,i)=>"v"+i)},
    dt:.25,substeps:1,
    params:[Array.from({length:6},()=>Array(14).fill(0)),Array(14).fill(0),
      Array.from({length:14},()=>Array(14).fill(0)),Array(14).fill(0),
      Array.from({length:14},()=>[0]),[0]],
    state_lower:Array(6).fill(-.5),state_upper:Array(6).fill(1),
    target_lower:Array(6).fill(0),target_upper:Array(6).fill(.25),
    center:Array(6).fill(.25),scale:Array(6).fill(.75),
    action_lower:[-.25,-1],action_upper:[.75,.5],
  };
  const fields:[string,number[]][]=[
    ["ir_constants",Array(k).fill(.125)],["state_lower",model.state_lower],["state_upper",model.state_upper],
    ["target_lower",model.target_lower],["target_upper",model.target_upper],["center",model.center],
    ["scale",model.scale],["action_lower",model.action_lower],["action_upper",model.action_upper],
    ["nominal",[.125,-.125]],["dt",[.25]],["quadrature",[.5,1/3,1/6]],
  ];
  const raw=fields.flatMap(row=>row[1]);let offset=0;
  const layout=fields.map(([key,data])=>{const next=[key,offset,data.length];offset+=data.length;return next;});
  const hi=raw.map(Math.fround),lo=raw.map((x,j)=>Math.fround(x-hi[j]));
  const states=Array.from({length:1633},(_,i)=>[Math.fround(-.5+i/2048),-.125,0,0,0,0]);
  return {model,nominal:fields[9][1],split:{train:states.slice(0,1536),validation:states.slice(1536,1632),test:states.slice(1632)},
    actor_params:[...model.params.slice(0,4),Array.from({length:14},()=>[0,0]),[0,0]],
    physical_raw:raw,physics_layout:layout,physics_hi_lo:[hi,lo],physics_residual:raw.map((x,j)=>x-(hi[j]+lo[j])),represented:hi};
}
const schedule:ProductViSchedule={updates:7,epochs:12,horizon:16,mode:"C",seed:819};
test("first profile derives variable K offsets and validates nontrivial affine geometry and split",()=>{
 for(const k of [3,11]){
  const desc=prepareProductViLayout(input(k),schedule);
  assert.equal(desc.graphNodes,k);
  assert.equal(desc.physicsWords,k+46);
  assert.equal(desc.modelWords,k+43+323);
  assert.deepEqual(desc.layout.find(row=>row[0]==="center"),["center",k+24,6]);
  assert.deepEqual(desc.layout.find(row=>row[0]==="action_lower"),["action_lower",k+36,2]);
  assert.equal(desc.criticParameters.at(-1)!.offset,322);
  assert.equal(desc.actorParameters.at(-1)!.offset,336);
  assert.equal(desc.maxActorVisits,1024);
  assert.equal(desc.actorRowsCapacity,1536);
 }
});
test("unsupported shape, fixture-specific bypass, and mismatched physics evidence fail closed",()=>{
 for(const mutate of [
   (data:ProductPhysicalInputs)=>{(data.model.state_upper as number[])[0]=2;},
   (data:ProductPhysicalInputs)=>{(data.model.scale as number[])[0]=0;},
   (data:ProductPhysicalInputs)=>{(data.model.params[0] as unknown[][])[0]=[];},
   (data:ProductPhysicalInputs)=>{(data.actor_params as unknown[])[5]=[0];},
   (data:ProductPhysicalInputs)=>{(data.physics_layout as unknown[][])[4][1]=1;},
   (data:ProductPhysicalInputs)=>{(data.physics_hi_lo as number[][])[0][3]=0;},
   (data:ProductPhysicalInputs)=>{(data.split.train as number[][])[0]=[0,0,0,0,0,0];},
 ]){
   const data=input();
   mutate(data);
   assert.throws(()=>prepareProductViLayout(data,schedule),{message:"unsupported_profile"});
 }
 for(const bad of [{...schedule,horizon:32},{...schedule,epochs:81},{...schedule,updates:0}]){
   assert.throws(()=>prepareProductViLayout(input(),bad),{message:"unsupported_profile"});
 }
});
