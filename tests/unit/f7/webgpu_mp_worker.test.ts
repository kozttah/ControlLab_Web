import test from "node:test";
import assert from "node:assert/strict";
import {MPGpu,prepareMP} from "../../../web/worker/optimal_webgpu_mp_kernel.ts";
import {PyodideWorkerRuntime} from "../../../web/worker/pyodide_worker.ts";
const zeros=(n:number,m:number)=>Array.from({length:n},()=>new Float32Array(m));
function fixture(){
 const nx=6,nu=2;
 return {critic_hash:"a".repeat(64),states:zeros(2,nx),commands:zeros(2,nu),model:{
   ir:{nodes:[{opcode:0,a:-1,b:-1,c:0,op:"const"}],outputs:Array(nx).fill(0),symbols:Array.from({length:nx+nu},(_,i)=>"s"+i),digest:"b".repeat(64)},
   dt:.18,substeps:1,params:[zeros(nx,14),new Float32Array(14),zeros(14,14),new Float32Array(14),zeros(14,1),new Float32Array(1)],
   state_lower:new Float32Array(nx).fill(-1),state_upper:new Float32Array(nx).fill(1),action_lower:new Float32Array(nu).fill(-1),action_upper:new Float32Array(nu).fill(1),
   target_lower:new Float32Array(nx).fill(-.2),target_upper:new Float32Array(nx).fill(.2),center:new Float32Array(nx),scale:new Float32Array(nx).fill(1),
 }};
}
test("MP packed inputs, model and shader genuinely contain RK4, dense critic and harmonic composition",()=>{
 const f=fixture(),p=prepareMP(f);
 assert.equal(p.input.length,18);assert.equal(p.input[0],2);assert.equal(p.outputBytes,112);
 assert.match(p.shader,/let a=flow/);assert.match(p.shader,/let d=flow/);assert.match(p.shader,/fn tail/);assert.match(p.shader,/score=\(wv\+c\)\/\(1.\+c\)/);
 const original=p.model.slice();(f.model.params[1] as Float32Array)[0]=.25;assert.deepEqual(p.model,original);assert.notEqual(prepareMP(f).modelKey,p.modelKey);

 // WGSL forbids a const-expression yielding Inf or NaN. Each invalid stage
 // must fail closed before advancing, and a target hit must bypass the tail.
 assert.doesNotMatch(p.shader,/bitcast<f32>\s*\(/);
 assert.match(p.shader,/fn bad_state\(\)->FlowResult \{var a:State;return FlowResult\(a,false\);\}/);
 for (const stage of ["a","b","c","d"]) {
   assert.ok(p.shader.includes(`if(!${stage}.valid){ok=false;f=false;}else{`));
 }
 assert.equal(p.shader.match(/return TailResult\(0\.,false\);/g)?.length,3);
 assert.match(p.shader,/if\(td<0\.\)\{let tv=tail\(y\);wv=tv.value;if\(!tv.valid\|\|!finite\(wv\)\)\{ok=false;f=false;\}\}/);
 assert.match(p.shader,/if\(!ok\)\{y=x;g=0\.;wv=0\.;score=1\.;\} if\(!f\)\{dm=0\.;tm=0\.;\}/);
 assert.match(p.shader,/result\[o\+3u\]=select\(0\.,1\.,ok\);result\[o\+4u\]=select\(0\.,1\.,f\)/);
});
test("unsupported shape, opcode, dynamic division and invalid scale rejected",()=>{
 const f=fixture();f.model.ir.nodes[0].opcode=77;assert.throws(()=>prepareMP(f));
 const d=fixture();d.model.ir.nodes.push({opcode:1,a:0,b:-1,c:0,op:"symbol"},{opcode:7,a:0,b:1,c:0,op:"/"});assert.throws(()=>prepareMP(d));
 const q=fixture();q.model.scale[0]=0;assert.throws(()=>prepareMP(q));
 const r=fixture();r.states.push(new Float32Array(5));assert.throws(()=>prepareMP(r));
});
test("unavailable or cancelled adapter never claims native execution",async()=>{
 const gpu=new MPGpu({dedicatedWorker:true,secureContext:true,gpu:{requestAdapter:async()=>null}});
 const r=await gpu.run(fixture(),new AbortController().signal,1024**2);
 assert.equal(r.reason,"adapter_unavailable");assert.equal(r.submitted,false);assert.equal(gpu.counters.readbacks,0);
 const c=new AbortController();c.abort();const stopped=await gpu.run(fixture(),c.signal,1024**2);
 assert.equal(stopped.observation,null);assert.equal(gpu.counters.submissions,0);gpu.close();
});
test("strict byte guard before adapter request",async()=>{
 let called=0;const gpu=new MPGpu({dedicatedWorker:true,secureContext:true,gpu:{requestAdapter:async()=>{called++;return null;}}});
 const r=await gpu.run(fixture(),new AbortController().signal,1);assert.equal(r.reason,"resource_limit");assert.equal(called,0);
});
test("private entry not a public Worker operation or message",async()=>{
 const events:unknown[]=[];const runtime=new PyodideWorkerRuntime({postMessage:x=>events.push(x)});
 assert.ok(!runtime.getCapabilities().operations.some(x=>x.includes("webgpu_mp")));
 await runtime.handleMessage({kind:"private_webgpu_mp",msg_id:"private",problem:{}});
 assert.equal((events[0] as {kind:string}).kind,"control_error");
 await assert.rejects(runtime.runPrivateWebGpuMp({}));
});
