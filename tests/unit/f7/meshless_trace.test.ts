import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { OptimalWasmRuntime } from "../../../web/worker/optimal_wasm_runtime.ts";
import { openMeshlessWasmBridge } from "../../../web/worker/meshless_wasm.ts";
import { MeshlessTrace } from "../../../web/worker/meshless_trace.ts";

const bytes = readFileSync(new URL("../../../control_lab/optimization/optimal_control/rust/target/wasm32-unknown-unknown/release/optimal_control_rust.wasm", import.meta.url).pathname);
const arr=(...data: number[])=>Float64Array.from(data);
const fill=(n:number,v:number)=>new Float64Array(n).fill(v);

test("trace excludes failures and nested time, recording only completed bounded calls", () => {
  const trace=new MeshlessTrace();
  assert.throws(()=>trace.track("failed",7,50,()=>{ throw new Error("error"); }), /error/);
  trace.track("outer",2,24,()=>trace.track("inner",1,16,()=>42));
  trace.markActor();
  trace.track("forward",3,64,()=>false);
  assert.equal(trace.counts("critic").bridge_copy_bytes,40);
  assert.equal(trace.counts("critic").bridge_failed_calls,undefined);
  assert.equal(trace.counts("actor").bridge_forward_rows,3);
});

test("new Wasm exports run through actual bridge, nested callbacks and retained RK4", async () => {
  const rt=new OptimalWasmRuntime();
  assert.equal((await rt.load({wasmBytes:bytes})).wasm_available,true);
  const b=openMeshlessWasmBridge(rt,{});
  let borrowed=0,released=0;
  const pack=(a:Float64Array)=>({getBuffer(){
    borrowed++;
    return {data:a,offset:0,release(){released++;}};
  }});
  const basic=(name:"compose"|"forward"|"networkVjp"|"trajectory", dims:number[], ins:Float64Array[], outs:Float64Array[]) =>
    b.extra(name,null,JSON.stringify(dims),ins.length,...[...ins,...outs].map(pack));
  try {
    const graph={version:"optimal-rust-ir/1.0",symbols:["a","b","c","d","e","f","u"],
      nodes:[{op:"symbol",opcode:1,a:6,b:-1,c:0,active:true}],outputs:[0,0,0,0,0,0]};
    b.configure(JSON.stringify([graph,null]),6,1);
    const x=fill(6,.25),u=arr(.5),y=fill(6,0),g=arr(0),ok=arr(0),term=arr(0),tape=fill(48,0);
    b.run(false,.125,2,...[x,u,fill(6,-1),fill(6,1),fill(6,-.1),fill(6,.1),y,g,ok,term,tape.subarray(0,48)].map(pack));
    assert.deepEqual(y,fill(6,.3125)); assert.equal(ok[0],1);
    const dx=fill(6,0),du=arr(0);
    b.run(true,.125,2,...[x,u,fill(6,1),arr(1),fill(6,0),arr(0),dx,du,ok,tape,y].map(pack));
    assert.ok(du[0]>.74999999999999 && du[0]<.75000000000001);
    // Forward: 31 F64 in, 7 F64 out, 48 F64 retained, two I32 flags.
    // VJP: 14 F64 in, 13 F64 out (g filled locally), 54 F64 retained/endpoint, one I32 flag.
    assert.equal(b.counts("critic").bridge_copy_bytes,8*(31+7+48+14+13+54)+4*3);
    const value=arr(0),sx=arr(0),cg=arr(0);
    basic("compose",[1],[arr(.5),arr(.5)],[value,sx,cg]); assert.ok(Math.abs(value[0]-.6)<1e-15);

    const cmds=arr(0),values=arr(0),grads=arr(0),valid=arr(0);
    let nested=0;
    const evaluations=b.extra("greedy",(op,ids,actions,write)=>{
      if (op===1) {
        const proposal=arr(0);
        b.extra("gn",(_,innerIds,inner,emit)=>{
          nested++;
          emit(pack(Float64Array.from(inner,x=>1+x*x)),pack(fill(innerIds.length,0)),pack(fill(innerIds.length,1)));
        },"[1,1]",3,...[arr(-1),arr(1),arr(actions[0]),proposal].map(pack));
        write(pack(proposal));
      } else if (ids.length) {
        write(...[Float64Array.from(actions,x=>.25*x*x),fill(ids.length,0),
          Float64Array.from(actions,x=>.5*x),fill(ids.length,1)].map(pack));
      }
    },"[1,1,1,1]",4,...[arr(-1),arr(1),arr(0),arr(.25,.5,1),cmds,values,grads,valid].map(pack));
    assert.ok(evaluations>0 && nested>0); assert.equal(cmds[0],0); assert.equal(valid[0],1);

    const saved=arr(0,0),raw=arr(0),params=arr(1,0),widths=arr(1,1),gp=arr(0,0);
    basic("forward",[1,2,2,2],[widths,params,arr(0)],[saved,raw]);
    basic("networkVjp",[1,2,2,2,3],[widths,params,saved,arr(1)],[gp,arr()]);
    assert.deepEqual(gp,arr(0,1));
    b.extra("greedy",(_op,ids,_actions,write)=>{
      if (ids.length) write(...[arr(.1),arr(0),arr(0),arr(1)].map(pack));
    },"[1,1,1,0]",4,...[arr(-1),arr(1),arr(0),arr(),cmds,values,grads,valid].map(pack));
    assert.equal(b.counts("critic").bridge_greedy_calls,2);
    assert.equal(b.counts("actor").bridge_greedy_calls,undefined);
    basic("trajectory",[1,1],[arr(.5),arr(.5),arr(1),arr(2),arr(2)],[arr(0),arr(0)]);
    assert.equal(b.counts("actor").bridge_networkVjp_calls,1);
    assert.equal(b.counts("actor").bridge_trajectory_calls,1);
    assert.ok((b.counts("critic").bridge_gn_callback_calls ?? 0)>0);
    assert.equal(borrowed,released);
  } finally {b.close(); rt.dispose();}
});
