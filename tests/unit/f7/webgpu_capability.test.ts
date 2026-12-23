import assert from "node:assert/strict";
import test from "node:test";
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

test("checked GPU dispatch and readback dispose every resource", async () => {
  const f = fixture();
  assert.deepEqual(await probeOptimalWebGpu({environment:f.env}),
    {available:true, reason:null, fallbackAdapter:true, checkedRows:4});
  assert.deepEqual(f.events.filter(e => /dispatch|copy|submit|map|read|Destroy/.test(e)), [
    "dispatch","copy","submit","map","read","unmap","bufferDestroy:1","bufferDestroy:0","deviceDestroy"]);
  assert.equal(f.scopes(), 0);
});
test("dedicated context and secure context required; no adapter request on refusal", async () => {
  const f=fixture();
  assert.equal((await probeOptimalWebGpu({environment:{...f.env,dedicatedWorker:false}})).reason,"not_dedicated_worker");
  assert.equal((await probeOptimalWebGpu({environment:{...f.env,secureContext:false}})).reason,"insecure_context");
  assert.equal((await probeOptimalWebGpu({environment:{...f.env,gpu:undefined}})).reason,"api_unavailable");
  assert.deepEqual(f.events,[]);
});
test("null and throwing adapter are unavailable and no reason claims execution", async () => {
  const f=fixture();
  assert.equal((await probeOptimalWebGpu({environment:{...f.env,gpu:{async requestAdapter(){return null;}}}})).reason,"adapter_unavailable");
  assert.equal((await probeOptimalWebGpu({environment:{...f.env,gpu:{async requestAdapter(){throw Error("private driver detail");}}}})).reason,"adapter_failed");
});
test("adapter and device limits validated, with device disposal on refusal", async () => {
  const f=fixture();
  const env={...f.env,gpu:{async requestAdapter(){return {...f.adapter,limits:{...limits,maxBufferSize:15}};}}};
  assert.equal((await probeOptimalWebGpu({environment:env})).reason,"limits_unsupported");
  assert.deepEqual(f.events,[]);
  const g=fixture({badDeviceLimit:true});
  assert.equal((await probeOptimalWebGpu({environment:g.env})).reason,"limits_unsupported");
  assert.equal(g.events.at(-1),"deviceDestroy");
});
test("failed device grant classified without leaking driver string", async () => {
  const f=fixture();
  const result=await probeOptimalWebGpu({environment:{...f.env,gpu:{async requestAdapter(){return {
    ...f.adapter,async requestDevice(){throw Error("private details");}};}}}});
  assert.deepEqual(result,{available:false,reason:"device_failed",fallbackAdapter:true,checkedRows:0});
});
test("wrong GPU bytes fail closed despite successful API calls", async () => {
  const f=fixture({badRead:true});
  assert.deepEqual(await probeOptimalWebGpu({environment:f.env}),
    {available:false,reason:"readback_mismatch",fallbackAdapter:true,checkedRows:0});
  assert.equal(f.scopes(),0);
  assert.equal(f.events.at(-1),"deviceDestroy");
});
test("scoped GPU error fails closed and unwinds all scopes", async () => {
  const f=fixture({validation:true});
  assert.equal((await probeOptimalWebGpu({environment:f.env})).reason,"compute_failed");
  assert.equal(f.scopes(),0);
  assert.equal(f.events.at(-1),"deviceDestroy");
});
test("device loss during pending map terminates promptly and cleans resources", async () => {
  const f=fixture({lost:true});
  assert.equal((await probeOptimalWebGpu({environment:f.env,timeoutMs:100})).reason,"device_lost");
  assert.equal(f.scopes(),0);
  assert.equal(f.events.at(-1),"deviceDestroy");
});
test("abort during pending map, no readback and cleanup", async () => {
  const f=fixture({holdMap:true});
  const c=new AbortController();
  const result=probeOptimalWebGpu({environment:f.env,signal:c.signal,timeoutMs:1000});
  await new Promise<void>(resolve=>setTimeout(resolve,0));
  assert.ok(f.events.includes("map"));
  c.abort();
  assert.equal((await result).reason,"cancelled");
  assert.ok(!f.events.includes("read"));
  assert.equal(f.scopes(),0);
  assert.equal(f.events.at(-1),"deviceDestroy");
  f.mapping.resolve();
});
test("pre-abort makes no GPU calls", async () => {
  const c=new AbortController();c.abort();const f=fixture();
  assert.equal((await probeOptimalWebGpu({environment:f.env,signal:c.signal})).reason,"cancelled");
  assert.deepEqual(f.events,[]);
});
test("timeout during device grant destroys device if it resolves late", async () => {
  const f=fixture();
  const pending=deferred<typeof f.device>();
  const env={...f.env,gpu:{async requestAdapter(){return {...f.adapter,requestDevice:()=>pending.promise};}}};
  assert.equal((await probeOptimalWebGpu({environment:env,timeoutMs:10})).reason,"timeout");
  pending.resolve(f.device);await new Promise<void>(resolve=>setTimeout(resolve,0));
  assert.deepEqual(f.events,["deviceDestroy"]);
});
test("adapter with unknown fallback flag reports null; no claimed physical GPU", async () => {
  const f=fixture();
  const env={...f.env,gpu:{async requestAdapter(){return {...f.adapter,info:{}};}}};
  const result=await probeOptimalWebGpu({environment:env});
  assert.equal(result.available,true);assert.equal(result.fallbackAdapter,null);
});
