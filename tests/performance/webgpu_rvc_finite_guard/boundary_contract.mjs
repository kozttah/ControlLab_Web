// Source-level and host contract regression only; no WebGPU execution.
import assert from "node:assert/strict";
import test from "node:test";
import {pathToFileURL} from "node:url";
import path from "node:path";
const base=path.join(process.cwd(),"web","worker");
const load=name=>import(pathToFileURL(path.join(base,name)));
const {prepareSelective}=await load("optimal_webgpu_rvi_selective.ts");
const {prepareActorVIScoreShader}=await load("optimal_webgpu_actor_vi_score.ts");
const {prepareActorCScoreShader}=await load("optimal_webgpu_actor_c_term.ts");
const {prepareActorSharedScoreShader}=await load("optimal_webgpu_actor_c_term_shared.ts");

const fill = (n, v=0)=>Array(n).fill(v);
const matrix = (n,m)=>Array.from({length:n},()=>fill(m));
const model={
 ir:{nodes:[{opcode:0,a:0,b:0,c:0}],outputs:fill(6),symbols:["x0","x1","x2","x3","x4","x5","u0","u1"]},
 dt:.1,substeps:1,params:[matrix(6,14),fill(14),matrix(14,14),fill(14),matrix(14,1),fill(1)],
 state_lower:fill(6,-1),state_upper:fill(6,1),target_lower:fill(6,-.1),target_upper:fill(6,.1),
 center:fill(6),scale:fill(6,1),action_lower:fill(2,-1),action_upper:fill(2,1),
};
const {modules:{vjp}}=prepareSelective(model,[0,0],new Float32Array(2*(model.ir.nodes.length+46)));
const vi=prepareActorVIScoreShader(vjp,1);
const c=prepareActorCScoreShader(vjp,1);
const shared=prepareActorSharedScoreShader(vjp,1);
const anchor="let row=id.x;if(row>=64u){return;}let n=inputs_buf[0];let o=row*100u;";
const guard="if(!finite(n)){atomicOr(&pr[4],1u);return;}";
const ctl="let base=c_ctl[65]*64u;let expected=min(64u,c_ctl[64]-min(base,c_ctl[64]));if(c_ctl[65]>=16u||c_ctl[67]!=min(base,c_ctl[64])||n!=f32(expected)){atomicOr(&pr[4],1u);return;}if(n==0.){return;}";
const progress="@group(0) @binding(3) var<storage,read_write> pr:array<atomic<u32>>;";
const cctl="@group(0) @binding(6) var<storage,read> c_ctl:array<u32>;";
const phase="@group(0) @binding(7) var<storage,read> score_phase:array<u32>;";
const entry="@compute @workgroup_size(64) fn actor_vi_score";
const sharedHead="let row=id.x;if(row>=64u){return;}let n=inputs_buf[0];let phase=score_phase[0];if(phase==1u){if(atomicLoad(&pr[4])!=0u){return;}";
const standaloneHead="let row=id.x;if(row>=64u||atomicLoad(&pr[4])!=0u){return;}let n=inputs_buf[0];";

test("C admission changes only before n comparison; shared RB/body unchanged",()=>{
 assert.match(vi,/fn finite\(\w+:f32\)->bool\{return \(bitcast<u32>\(\w+\)&0x7f800000u\)!=0x7f800000u;\}/);
 assert.equal(c,vi.replace(entry,progress+cctl+"\n@compute @workgroup_size(64) fn actor_c_score")
  .replace(anchor,standaloneHead+guard+ctl+"let o=row*100u;"));
 assert.equal(shared,vi.replace(entry,progress+cctl+phase+"\n@compute @workgroup_size(64) fn actor_shared_score")
  .replace(anchor,sharedHead+guard+ctl+"}else if(phase!=0u){atomicOr(&pr[4],1u);return;}let o=row*100u;"));
 // Both wrappers reject nonfinite counts before any floating comparison with n;
 // the stock VI tail retains its preexisting sentinel path (phase 0 only).
 assert.ok(vi.includes("if(!finite(n)||n<1.||n>64.||floor(n)!=n){"));
 assert.equal(c.split(guard).length,2);assert.equal(shared.split(guard).length,2);
});

// Independent host admission model of the bounded synthetic inputs below.
// These are checks of the contract/source ordering, not execution of WGSL.
function admit(n,{phase=1,total=1,chunk=0,cursor=0,sticky=0,row=0}={}){
 if(row>=64)return ["unchanged",sticky];
 const bits=new Uint32Array(Float32Array.of(n).buffer)[0];
 const finite=(bits&0x7f800000)!==0x7f800000;
 if(phase===0){
  return !finite||n<1||n>64||Math.floor(n)!==n?["vi-sentinel",sticky]:
   row>=n?["unchanged",sticky]:["compute",sticky];
 }
 if(phase!==1)return ["unchanged",sticky|1];
 if(sticky!==0)return ["unchanged",sticky];
 if(!finite)return ["unchanged",1];
 const base=64*chunk,expected=Math.min(64,total-Math.min(base,total));
 if(chunk>=16||cursor!==Math.min(base,total)||n!==expected)return ["unchanged",1];
 if(n===0||row>=n)return ["unchanged",0];
 return ["compute",0];
}
const malformed=[NaN,Infinity,-Infinity,-1,-.5,1.5,65,2];
for(const n of malformed)test("C malformed count "+String(n)+" leaves both outputs untouched and sets error",()=>{
 assert.deepEqual(admit(n),["unchanged",1]);
 assert.deepEqual(admit(n,{sticky:8}),["unchanged",8]);
});
for(const n of [0,-0])test("C legal "+String(n)+" empty tile is a no-op",()=>{
 assert.deepEqual(admit(n,{total:0}),["unchanged",0]);
 assert.deepEqual(admit(n),["unchanged",1]);
});
test("last tile, full valid tile, wrong cursor/chunk and sticky",()=>{
 assert.deepEqual(admit(1,{total:65,chunk:1,cursor:64,row:0}),["compute",0]);
 assert.deepEqual(admit(1,{total:65,chunk:1,cursor:64,row:1}),["unchanged",0]);
 assert.deepEqual(admit(64,{total:64,row:63}),["compute",0]);
 assert.deepEqual(admit(64,{total:64,row:64}),["unchanged",0]);
 assert.deepEqual(admit(1,{total:65,chunk:1,cursor:63}),["unchanged",1]);
 assert.deepEqual(admit(0,{total:0,chunk:16}),["unchanged",1]);
 assert.deepEqual(admit(1,{sticky:128}),["unchanged",128]);
 assert.deepEqual(admit(NaN,{sticky:128}),["unchanged",128]);
});
test("shared phase0 retains VI sentinel and phase2 retains refusal",()=>{
 for(const n of [0,NaN,65,.5,Infinity,-Infinity])assert.deepEqual(admit(n,{phase:0,sticky:8}),["vi-sentinel",8]);
 assert.deepEqual(admit(64,{phase:0,sticky:8,row:63}),["compute",8]);
 assert.deepEqual(admit(0,{phase:2,sticky:8}),["unchanged",9]);
});
