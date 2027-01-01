import assert from "node:assert/strict";
import test from "node:test";
import { probePhysicalOptimalWebGpu, admitPhysicalOptimalWebGpuAdapter, openPhysicalOptimalWebGpuDevice } from "../../../web/worker/optimal_webgpu_physical_capability.ts";
import { probeOptimalWebGpu, type WebGpuProbeEnvironment } from "../../../web/worker/optimal_webgpu_capability.ts";

const limits = {
  maxBufferSize: 128, maxStorageBufferBindingSize: 128, maxStorageBuffersPerShaderStage: 1,
  maxComputeInvocationsPerWorkgroup: 4, maxComputeWorkgroupSizeX: 4, maxComputeWorkgroupsPerDimension: 1,
};
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((a, b) => { resolve = a; reject = b; });
  return {promise, resolve, reject};
}
function fixture(options: {badRead?: boolean; validation?: boolean; lost?: boolean; holdMap?: boolean; badDeviceLimit?: boolean} = {}) {
  const events: string[] = [];
  const lost = deferred<unknown>();
  const mapping = deferred<void>();
  let created = 0;
  let scoped = 0;
  const pipeline = {getBindGroupLayout(index: number) { assert.equal(index, 0); return {}; }};
  const pass = {
    setPipeline(p: unknown) { assert.equal(p, pipeline); events.push("pipeline"); },
    setBindGroup(index: number, _group: unknown) { assert.equal(index, 0); },
    dispatchWorkgroups(x: number) { assert.equal(x, 1); events.push("dispatch"); },
    end() { events.push("end"); },
  };
  const encoder = {beginComputePass: () => pass, copyBufferToBuffer(...args: unknown[]) {
    assert.equal(args[4], 16); events.push("copy");
  }, finish: () => ({})};
  const device = {
    limits: options.badDeviceLimit ? {...limits, maxBufferSize: 15} : limits,
    lost: lost.promise,
    queue: {submit(commands: unknown[]) { assert.equal(commands.length, 1); events.push("submit"); }},
    pushErrorScope(filter: string) { events.push("push:" + filter); scoped++; },
    async popErrorScope() { scoped--; events.push("pop"); return options.validation ? {} : null; },
    createBuffer(spec: {size: number; usage: number}) {
      const id = created++;
      assert.equal(spec.size, 16); assert.equal(spec.usage, id === 0 ? 132 : 9);
      return {
        async mapAsync(mode: number, offset: number, size: number) {
          assert.deepEqual([id, mode, offset, size], [1, 1, 0, 16]); events.push("map");
          if (options.lost) { lost.resolve({}); await mapping.promise; }
          if (options.holdMap) await mapping.promise;
        },
        getMappedRange(offset: number, size: number) {
          assert.deepEqual([offset, size], [0, 16]); events.push("read");
          return new Uint32Array(options.badRead ? [3, 10, 17, 0] : [3, 10, 17, 24]).buffer;
        },
        unmap() { events.push("unmap"); },
        destroy() { events.push("bufferDestroy:" + id); },
      };
    },
    createShaderModule(spec: {code: string}) { assert.match(spec.code, /3u \+ 7u/); return {}; },
    async createComputePipelineAsync() { return pipeline; },
    createBindGroup: () => ({}),
    createCommandEncoder: () => encoder,
    destroy() { events.push("deviceDestroy"); },
  };
  const adapter = {limits, info: {isFallbackAdapter: true}, async requestDevice() { events.push("requestDevice"); return device; }};
  const env: WebGpuProbeEnvironment = {dedicatedWorker: true, secureContext: true,
    gpu: {async requestAdapter() { events.push("requestAdapter"); return adapter; }}};
  return {env, events, mapping, device, adapter, scopes: () => scoped};
}

function physicalEnvironment(f: ReturnType<typeof fixture>, metadata: Parameters<typeof admitPhysicalOptimalWebGpuAdapter>[0]) {
  return {...f.env,gpu:{async requestAdapter() {
    f.events.push("requestAdapter");
    return {...f.adapter, ...metadata, info: metadata.info};
  }}};
}

test("physical candidate uses one admitted adapter for dispatch and exports no identifying metadata", async () => {
  const f=fixture();
  const env=physicalEnvironment(f,{info:{vendor:"0x10de",isFallbackAdapter:false,description:"private model string"}});
  const answer=await probePhysicalOptimalWebGpu({environment:env});
  assert.deepEqual(answer,{available:true,classification:"hardware_candidate",reason:null,
    computeProbePassed:true,checkedRows:4,physicalAttestationRequired:true});
  assert.equal(f.events.filter(e=>e==="requestAdapter").length,1);
  assert.deepEqual(f.events.slice(0,2),["requestAdapter","requestDevice"]);
  assert.ok(f.events.includes("dispatch"));
  assert.equal(f.events.at(-1),"deviceDestroy");
  assert.equal(f.scopes(),0);
});

test("rejects known software or fallback and unknown identities before requesting a device", async () => {
  for (const [metadata,expected] of [
    [{info:{vendor:"nvidia",isFallbackAdapter:true}},"software_refused"],
    [{info:{vendor:"nvidia",isFallbackAdapter:false},isFallbackAdapter:true},"software_refused"],
    [{info:{vendor:"intel",isFallbackAdapter:false,description:"SwiftShader"}},"software_refused"],
    [{info:{vendor:"intel",isFallbackAdapter:false,architecture:"llvmpipe"}},"software_refused"],
    [{info:{vendor:"redacted",isFallbackAdapter:false}},"adapter_unidentified"],
    [{info:{vendor:"nvidia"}},"adapter_unidentified"],
    [{info:{isFallbackAdapter:false}},"adapter_unidentified"],
    [{info:{vendor:"nvidia",isFallbackAdapter:false},isFallbackAdapter:null},"adapter_unidentified"],
  ] as const) {
    const f=fixture();
    const env=physicalEnvironment(f,metadata as Parameters<typeof admitPhysicalOptimalWebGpuAdapter>[0]);
    assert.deepEqual(await probePhysicalOptimalWebGpu({environment:env}),
      {available:false,classification:"unavailable",reason:expected,computeProbePassed:false,checkedRows:0});
    assert.deepEqual(f.events,["requestAdapter"]);
  }
});

test("a classified candidate with invalid compute bytes is not admitted", async () => {
  const f=fixture({badRead:true});
  const env=physicalEnvironment(f,{info:{vendor:"arm",isFallbackAdapter:false}});
  assert.deepEqual(await probePhysicalOptimalWebGpu({environment:env}),
    {available:false,classification:"unavailable",reason:"readback_mismatch",computeProbePassed:false,checkedRows:0});
  assert.equal(f.events.at(-1),"deviceDestroy");
});

test("physical adapter probe delegates cancellation and cleanup; EPI legacy probe accepts fallback unchanged", async () => {
  const f=fixture({holdMap:true});
  const controller=new AbortController();
  const pending=probePhysicalOptimalWebGpu({environment:physicalEnvironment(f,{info:{vendor:"apple"},isFallbackAdapter:false}),
    signal:controller.signal});
  await new Promise<void>(resolve=>setTimeout(resolve,0));
  assert.ok(f.events.includes("map"));
  controller.abort();
  assert.equal((await pending).reason,"cancelled");
  assert.equal(f.events.at(-1),"deviceDestroy");
  assert.equal(f.scopes(),0);
  f.mapping.resolve();
  const old=fixture();
  assert.deepEqual(await probeOptimalWebGpu({environment:old.env}),
    {available:true,reason:null,fallbackAdapter:true,checkedRows:4});
});


test("training lease uses exactly the device whose compute probe passed and destroys it once",async()=>{
  const f=fixture(),env=physicalEnvironment(f,{info:{vendor:"arm",isFallbackAdapter:false}});
  const lease=await openPhysicalOptimalWebGpuDevice({environment:env});
  assert.equal(lease.probe.available,true);
  assert.equal(lease.device,f.device);
  assert.equal(f.events.filter(x=>x==="requestAdapter").length,1);
  assert.equal(f.events.filter(x=>x==="requestDevice").length,1);
  assert.equal(f.events.filter(x=>x.startsWith("bufferDestroy")).length,2);
  assert.equal(f.events.includes("deviceDestroy"),false);
  lease.close();lease.close();
  assert.equal(f.events.filter(x=>x==="deviceDestroy").length,1);
});

test("failed, cancelled and late physical probe devices are released",async()=>{
  for(const mode of ["badRead","holdMap","late"] as const){
    const f=fixture(mode==="late"?{}:{[mode]:true});
    const controller=new AbortController();
    const env=physicalEnvironment(f,{info:{vendor:"arm",isFallbackAdapter:false}});
    const delayed=deferred<typeof f.device>();
    if(mode==="late"){
      const underlying=env.gpu.requestAdapter;
      env.gpu.requestAdapter=async()=>({...await underlying(),requestDevice:()=>delayed.promise});
    }
    const pending=openPhysicalOptimalWebGpuDevice({environment:env,signal:controller.signal});
    if(mode!=="badRead"){await new Promise(r=>setTimeout(r,0));controller.abort();}
    const result=await pending;
    assert.equal(result.device,null);
    assert.equal(result.probe.reason,mode==="badRead"?"readback_mismatch":"cancelled");
    if(mode==="late"){delayed.resolve(f.device);await new Promise(r=>setTimeout(r,0));}
    if(mode==="holdMap")f.mapping.resolve();
    result.close();
    assert.equal(f.events.filter(x=>x==="deviceDestroy").length,1);
  }
});
