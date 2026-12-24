import test from "node:test";
import assert from "node:assert/strict";
import {prepareMP} from "../../../web/worker/optimal_webgpu_mp_kernel.ts";

const zeros=(n:number,m:number)=>Array.from({length:n},()=>new Float32Array(m));
function fixture(nx:number,nu:number){
 // Each opcode, plus a potentially overflowing intermediate that may feed a
 // later finite computation. Even a dead/non-output node must reject a stage.
 const nodes=[
  {opcode:0,a:-1,b:-1,c:3.4028234663852886e38,op:"const"},
  {opcode:1,a:0,b:-1,c:0,op:"symbol"},
  {opcode:6,a:0,b:1,c:0,op:"*"},
  {opcode:0,a:-1,b:-1,c:0,op:"const"},
  {opcode:6,a:2,b:3,c:0,op:"*"},
  {opcode:1,a:nx,b:-1,c:0,op:"symbol"},
  {opcode:2,a:5,b:-1,c:0,op:"copy"},
  {opcode:3,a:6,b:-1,c:0,op:"neg"},
  {opcode:4,a:1,b:7,c:0,op:"+"},
  {opcode:5,a:8,b:5,c:0,op:"-"},
  {opcode:0,a:-1,b:-1,c:.5,op:"const"},
  {opcode:7,a:9,b:10,c:0,op:"/"},
  {opcode:9,a:11,b:-1,c:0,op:"sin"},
 ];
 return {critic_hash:"a".repeat(64),states:zeros(2,nx),commands:zeros(2,nu),model:{
  ir:{nodes,outputs:Array.from({length:nx},(_,i)=>[1,7,8,9,11,12][i%6]),symbols:Array.from({length:nx+nu},(_,i)=>"s"+i),digest:"b".repeat(64)},
  dt:.18,substeps:1,params:[zeros(nx,14),new Float32Array(14),zeros(14,14),new Float32Array(14),zeros(14,1),new Float32Array(1)],
  state_lower:new Float32Array(nx).fill(-1),state_upper:new Float32Array(nx).fill(1),action_lower:new Float32Array(nu).fill(-1),action_upper:new Float32Array(nu).fill(1),
  target_lower:new Float32Array(nx).fill(-.2),target_upper:new Float32Array(nx).fill(.2),center:new Float32Array(nx),scale:new Float32Array(nx).fill(1),
 }};
}
// Independent CPU diagnostic of the emitted expression roster, rounded at
// every graph node; not shader compilation or physical-GPU proof.
function evaluate(rhs:string[],model:Float32Array,x:number[],u:number[],deferred:boolean){
 const values:number[]=[];let invalid=false;
 function read(s:string):number{
  const a=/^(model|x|u)\[(\d+)u\]$/.exec(s);if(a)return (a[1]==="model"?model:a[1]==="x"?x:u)[Number(a[2])];
  const b=/^v(\d+)$/.exec(s);if(b)return values[Number(b[1])];
  throw Error("unrecognized operand");
 }
 for(const expr of rhs){
   let result:number;
   const op=/^(v\d+)([+*/-])(v\d+)$/.exec(expr);
   const sin=/^sin\((v\d+)\)$/.exec(expr);
   if(op){const a=read(op[1]),b=read(op[3]);result=op[2]==="+"?a+b:op[2]==="-"?a-b:op[2]==="*"?a*b:a/b;}
   else if(sin)result=Math.sin(read(sin[1]));
   else if(expr.startsWith("-"))result=-read(expr.slice(1));
   else result=read(expr);
   result=Math.fround(result);
   if(!Number.isFinite(result)){invalid=true;if(!deferred)return {valid:false,values:[],evaluated:values};result=0;}
   values.push(result);
 }
 return {valid:!invalid,values:invalid?[]:values,evaluated:values};
}
function flowText(shader:string){const m=/fn flow\([\s\S]*?\nfn advance/.exec(shader);assert.ok(m);return m[0];}
test("20D uses one sticky flow rejection, retains all node checks and substitutes invalid operands; 6D/12D original guards remain",()=>{
 for(const [nx,nu] of [[6,2],[12,4],[20,8]]){
  const f=fixture(nx,nu),p=prepareMP(f),flow=flowText(p.shader);
  if(nx!==20){assert.equal(flow.match(/return bad_state/g)?.length,f.model.ir.nodes.length);assert.doesNotMatch(flow,/var invalid=0u|let raw\d+/);continue;}
  assert.equal(flow.match(/return bad_state/g)?.length,1);assert.match(flow,/var invalid=0u;/);
  assert.match(flow,/if\(invalid!=0u\)\{return bad_state\(\);\}\nreturn FlowResult/);
  const actual=[...flow.matchAll(/let raw(\d+)=(.*?); let ok(\d+)=finite\(raw(\d+)\); invalid=invalid\|select\(1u,0u,ok(\d+)\); let v(\d+)=select\(0\.,raw(\d+),ok(\d+)\);/g)];
  assert.equal(actual.length,f.model.ir.nodes.length);
  for(let i=0;i<actual.length;i++)for(const k of [1,3,4,5,6,7,8])assert.equal(Number(actual[i][k]),i);
  assert.deepEqual(actual.map(m=>m[2]),["model[0u]","x[0u]","v0*v1","model[3u]","v2*v3","u[0u]","v5","-v6","v1+v7","v8-v5","model[10u]","v9/v10","sin(v11)"]);
  assert.doesNotMatch(flow,/bitcast<f32>\s*\(0x7f800000u\)/);
  const rhs=actual.map(m=>m[2]);
  for(const x0 of [-1,-.5,-0,0,.25,1,2,-2,Infinity,-Infinity,NaN])for(const u0 of [-1,-0,0,.5,1]){
   const x=new Array(nx).fill(0),u=new Array(nu).fill(0);x[0]=x0;u[0]=u0;
   const original=evaluate(rhs,p.model,x,u,false),deferred=evaluate(rhs,p.model,x,u,true);
   assert.equal(deferred.valid,original.valid);assert.deepEqual(deferred.values,original.values);
   if(!Number.isFinite(x0)||Math.abs(x0)>1)assert.equal(deferred.valid,false);
   if(x0===2){
     // The overflowing node 2 is not an output; its sanitized successor and
     // every output can be finite. The sticky flag must still reject it.
     assert.equal(deferred.evaluated.length,rhs.length);
     assert.equal(deferred.evaluated[2],0);assert.equal(deferred.evaluated[4],0);
     assert.ok(f.model.ir.outputs.every(i=>Number.isFinite(deferred.evaluated[i])));
     assert.equal(deferred.valid,false);
   }
  }
 }
});
