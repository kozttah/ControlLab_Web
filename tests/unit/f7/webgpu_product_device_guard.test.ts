import assert from "node:assert/strict";
import test from "node:test";
import {guardProductTrainingDevice} from "../../../web/worker/optimal_webgpu_product_device_guard.ts";
import type {Device} from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";

test("native session guard seals only error-free scopes and refuses lost or uncaptured devices",async()=>{
 for(const mode of ["ok","scope","uncaptured","lost"] as const){
  const controller=new AbortController();let listener:((e:{preventDefault:()=>void})=>void)|undefined,lose!:()=>void;
  let depth=0,popped=0,removed=0,prevented=0,failure=0;
  const mock={
    lost:new Promise<void>(r=>{lose=r;}),pushErrorScope(){depth++;},
    async popErrorScope(){depth--;popped++;return mode==="scope"&&popped===1?{}:null;},
    addEventListener(_t:string,f:typeof listener){listener=f;},
    removeEventListener(_t:string,f:typeof listener){assert.equal(f,listener);removed++;listener=undefined;},
  } as unknown as Device;
  const guard=guardProductTrainingDevice(mock,controller.signal,()=>{failure++;controller.abort();});
  try{
    if(mode==="uncaptured")listener!({preventDefault(){prevented++;}});
    if(mode==="lost"){lose();await Promise.resolve();}
    if(mode==="ok"){await guard.finish();assert.equal(failure,0);assert.equal(guard.reason,undefined);}
    else {await assert.rejects(guard.finish(),{reason:mode==="lost"?"device_lost":"compute_failed"});assert.equal(failure,1);}
  }finally{guard.close();guard.close();}
  assert.equal(depth,0);assert.equal(popped,3);assert.equal(removed,1);
  assert.equal(prevented,mode==="uncaptured"?1:0);
 }
});
