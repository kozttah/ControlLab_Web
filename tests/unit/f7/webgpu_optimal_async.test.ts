import assert from "node:assert/strict";
import test from "node:test";
import { runWebGpuHints, WebGpuAsyncStage, type HintBatch } from "../../../web/worker/optimal_webgpu_async.ts";
import type { WebGpuProbeEnvironment } from "../../../web/worker/optimal_webgpu_capability.ts";

const makeBatch = (): HintBatch => ({
  pairs:new Float32Array([0.5,0.5,0.125,0,0.5,0.5,0.5,0.5]),
  offsets:new Uint32Array([0,2,4]), incumbents:new Float32Array([-1,0]),
});
const limits = {maxBufferSize:4096,maxStorageBufferBindingSize:4096,maxStorageBuffersPerShaderStage:2,
  maxComputeInvocationsPerWorkgroup:64,maxComputeWorkgroupSizeX:64,maxComputeWorkgroupsPerDimension:64};
function deferred<T>() {
  let resolve!: (v:T)=>void;
  const promise = new Promise<T>(r=>{resolve=r;});
  return {promise,resolve};
}
function fixture(opts:{hold?:boolean; malformed?:boolean; range?:boolean; error?:boolean; lost?:boolean}={}) {
  const events:string[] = [], gate=deferred<void>(), started=deferred<void>(), lost=deferred<unknown>();
  let upload:Uint32Array | undefined;
  const result = new Uint32Array([1,0x5a17c0de,0xffffffff,0x5a17c0df]);
  if(opts.malformed) result[1]=0;
  if(opts.range) result[0]=3;
  const device = {
    limits, lost:lost.promise, queue:{submit(_cmd:unknown[]){events.push("submit");},
      writeBuffer(_buffer:unknown,_offset:number,data:ArrayBuffer){upload=new Uint32Array(data.slice(0));events.push("write");}},
    pushErrorScope(_filter:string){events.push("scope");}, async popErrorScope(){return opts.error ? {} : null;},
    createBuffer(options:{size:number;usage:number}) {return {
      async mapAsync(_mode:number,_off:number,size:number){assert.equal(size,16);events.push("map");started.resolve();
        if(opts.lost) lost.resolve({});
        if(opts.hold || opts.lost) await gate.promise;},
      getMappedRange(){return result.buffer;}, unmap(){events.push("unmap");},
      destroy(){events.push("destroy:"+options.usage);},
    };},
    createShaderModule({code}:{code:string}){assert.match(code,/let score = \(w \+ c\) \/ \(1.0 \+ c\)/);
      // WGSL §16.2 reserves meta (even though TypeScript allows it).
      assert.doesNotMatch(code,/\bmeta\b/);return {};},
    async createComputePipelineAsync(){return {getBindGroupLayout(){return {};}};},
    createBindGroup(){return {};}, createCommandEncoder(){return {beginComputePass(){return {
      setPipeline(){},setBindGroup(){},dispatchWorkgroups(x:number){assert.equal(x,1);events.push("dispatch");},end(){},
    };},copyBufferToBuffer(){events.push("copy");},finish(){return {};}};},
    destroy(){events.push("deviceDestroy");},
  };
  const env:WebGpuProbeEnvironment={dedicatedWorker:true,secureContext:true,gpu:{async requestAdapter(){return {
    limits,async requestDevice(){return device;},
  };}}};
  return {env,events,gate,started,lost,upload:()=>upload};
}
test("group metadata and owned pairs are uploaded; native hints remain untrusted",async()=>{
  const f=fixture(), batch=makeBatch();
  const pending=runWebGpuHints(batch,{environment:f.env});
  batch.pairs.fill(0);
  const r=await pending;
  assert.equal(r.reason,null);assert.deepEqual([...r.hints!],[1,-1]);
  assert.deepEqual([...f.upload()!.slice(0,3)],[2,0,2]);
  assert.equal(new Float32Array(f.upload()!.buffer)[7],0.5);
  assert.deepEqual(f.events.filter(e=>["write","dispatch","copy","submit","map","unmap","deviceDestroy"].includes(e)),
    ["write","dispatch","copy","submit","map","unmap","deviceDestroy"]);
  assert.equal(r.telemetry.readbackRows,2);assert.equal(r.telemetry.submissions,1);
  assert.equal(r.telemetry.uploadBytes,60);assert.equal(r.telemetry.downloadBytes,16);
  assert.equal(r.telemetry.allocatedBufferBytes,92);
  assert.ok(r.telemetry.submitToMapMs!>=0);
});
test("unavailable and malformed batches are typed and never credited",async()=>{
  const f=fixture();
  assert.equal((await runWebGpuHints(makeBatch(),{environment:{...f.env,gpu:undefined}})).reason,"adapter_unavailable");
  const b=makeBatch();b.offsets[1]=4;
  assert.equal((await runWebGpuHints(b,{environment:f.env})).reason,"unsupported_profile");
  assert.equal((await runWebGpuHints(makeBatch(),{environment:f.env,maxBufferBytes:1})).reason,"resource_limit");
  assert.deepEqual(f.events,[]);
});
for(const opt of ["malformed","range","error"] as const) test("invalid completion "+opt,async()=>{
  const f=fixture({[opt]:true});
  const r=await runWebGpuHints(makeBatch(),{environment:f.env});
  assert.equal(r.reason,"invalid_readback"); assert.equal(r.hints,null);
  assert.equal(r.telemetry.readbacks,0); assert.equal(r.telemetry.readbackRows,0);
  assert.equal(f.events.at(-1),"deviceDestroy");
});
test("lost device terminates pending map",async()=>{
  const f=fixture({lost:true});
  const r=await runWebGpuHints(makeBatch(),{environment:f.env});
  assert.equal(r.reason,"device_lost");assert.equal(r.telemetry.readbacks,0);
  assert.equal(f.events.at(-1),"deviceDestroy");
});
test("stage cancels without invoking resume",async()=>{
  const f=fixture({hold:true}), stage=new WebGpuAsyncStage(), abort=new AbortController();
  const pending=stage.run(makeBatch(),{environment:f.env,signal:abort.signal},()=>{throw Error("must not resume");});
  await f.started.promise;abort.abort();
  const r=await pending;assert.equal(r.outcome,"incomplete");
  if(r.outcome==="incomplete") assert.equal(r.reason,"cancelled");
});
test("new generation retires stalled older result",async()=>{
  const f=fixture({hold:true}), g=fixture(), stage=new WebGpuAsyncStage();
  const old=stage.run(makeBatch(),{environment:f.env},()=>{throw Error("stale resume");});
  await f.started.promise;
  const newer=stage.run(makeBatch(),{environment:g.env},hints=>({hints:[...hints!]}));
  const first=await old,second=await newer;f.gate.resolve();
  assert.equal(first.outcome,"incomplete");if(first.outcome==="incomplete")assert.equal(first.reason,"stale");
  assert.equal(second.outcome,"complete");if(second.outcome==="complete")assert.deepEqual(second.value,{hints:[1,-1]});
});
test("timeout is full host fallback, not accepted hints",async()=>{
  const f=fixture({hold:true}),stage=new WebGpuAsyncStage();
  const r=await stage.run(makeBatch(),{environment:f.env,timeoutMs:5},(hints,why)=>{
    assert.equal(hints,null);assert.equal(why,"timeout");return {reference:true};
  });
  assert.equal(r.outcome,"complete");assert.equal(r.hintResult.telemetry.readbacks,0);
});
test("host failure, async resume and uncloneable values never complete",async()=>{
  const stage=new WebGpuAsyncStage();
  for(const fn of [()=>{throw Error("failure");},async()=>1,()=>()=>1]){
    const r=await stage.run<unknown>(makeBatch(),{environment:fixture().env},fn);
    assert.equal(r.outcome,"incomplete");if(r.outcome==="incomplete")assert.equal(r.reason,"host_failed");
  }
});
test("resume result cloned and invalidation during resume cannot publish",async()=>{
  const stage=new WebGpuAsyncStage(),v={x:1};
  const r=await stage.run(makeBatch(),{environment:fixture().env},()=>v);
  v.x=2;assert.equal(r.outcome,"complete");
  if(r.outcome==="complete")assert.equal(r.value.x,1);
  const stale=await stage.run(makeBatch(),{environment:fixture().env},()=>{stage.invalidate();return v;});
  assert.equal(stale.outcome,"incomplete");if(stale.outcome==="incomplete")assert.equal(stale.reason,"stale");
});
test("a successful earlier proposal cannot be committed after invalidation",async()=>{
  const stage=new WebGpuAsyncStage();
  const r=await stage.run(makeBatch(),{environment:fixture().env},()=>({ok:true}));
  assert.equal(r.outcome,"complete");assert.equal(stage.isCurrent(r.generation),true);
  stage.invalidate();assert.equal(stage.isCurrent(r.generation),false);
});
test("shared memory resume values are rejected",async()=>{
  const stage=new WebGpuAsyncStage();
  const r=await stage.run(makeBatch(),{environment:fixture().env},()=>new Uint8Array(new SharedArrayBuffer(4)));
  assert.equal(r.outcome,"incomplete");if(r.outcome==="incomplete")assert.equal(r.reason,"host_failed");
});
test("host cannot rewrite readback hints in the returned observation", async()=>{
  const stage=new WebGpuAsyncStage();
  const r=await stage.run(makeBatch(),{environment:fixture().env},hints=>{hints!.fill(-1);return null;});
  assert.equal(r.outcome,"complete"); assert.deepEqual([...r.hintResult.hints!],[1,-1]);
});
