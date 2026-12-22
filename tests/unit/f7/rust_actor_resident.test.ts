import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { openMeshlessWasmBridge } from "../../../web/worker/meshless_wasm.ts";
import { OptimalWasmRuntime } from "../../../web/worker/optimal_wasm_runtime.ts";
import { ACTOR_RESIDENT_MAX_USEFUL_BYTES, ACTOR_RESIDENT_OVERHEAD_ALLOWANCE } from "../../../web/worker/meshless_extra_wasm.ts";

const binary = readFileSync(new URL("../../../control_lab/optimization/optimal_control/rust/target/wasm32-unknown-unknown/release/optimal_control_rust.wasm", import.meta.url).pathname);
type Bridge = ReturnType<typeof openMeshlessWasmBridge>;
type Typed = Int32Array | Float64Array;
type Kernel = (...args: number[]) => number;
const widths = Int32Array.of(2,3,1);
const params = Float64Array.of(-0, .2, -.3, .4, 0, -.6, .7,-.8,.1, .3,-.2,.5,-0);
const rows = Float64Array.of(.3,-.1,.9,.15);
const delta = Float64Array.of(.4,-.2);
const layerBytes = widths.byteLength, parameterBytes = params.byteLength;
const bits = (a: Float64Array) => [...new BigUint64Array(a.buffer,a.byteOffset,a.length)];

function same(a: Float64Array[], b: Float64Array[]) {
  assert.equal(a.length,b.length);
  a.forEach((x,i)=>assert.deepEqual(bits(x),bits(b[i])));
}

type Hooks = {
  failAllocation?: boolean;
  failKernel?: boolean;
  afterKernel?: () => void;
};

async function setup(options: { enabled?: boolean; budgetBytes?: number; missing?: string; defaultRuntime?: boolean } = {}) {
  const runtime = options.defaultRuntime ? new OptimalWasmRuntime() :
    new OptimalWasmRuntime({enabled:options.enabled ?? true,budgetBytes:options.budgetBytes});
  const signal = {aborted:false}, hooks: Hooks = {};
  const active = new Map<number,{n:number,int:boolean}>();
  const observed: {widthPointer:number; paramPointer:number; parameterBits:bigint[]}[] = [];
  let memory!: WebAssembly.Memory;
  const report=await runtime.load({wasmBytes:binary,instantiateImpl:async bytes=>{
    const inst=await WebAssembly.instantiate(bytes,{});
    const actual=inst.instance.exports;
    memory=actual.memory as WebAssembly.Memory;
    const exports:Record<string,unknown>={...actual};
    for (const int of [false,true]) {
      const suffix=int?"i32":"f64";
      exports[`cl_alloc_${suffix}`]=(n:number)=>{
        if (!int && n===params.length && hooks.failAllocation) {
          hooks.failAllocation=false;
          throw new Error("injected allocator refusal");
        }
        const ptr=(actual[`cl_alloc_${suffix}`] as Kernel)(n);
        assert.ok(!active.has(ptr), "live allocation reused");
        active.set(ptr,{n,int});
        return ptr;
      };
      exports[`cl_free_${suffix}`]=(ptr:number,n:number)=>{
        assert.deepEqual(active.get(ptr),{n,int},"free must match live allocation and capacity");
        active.delete(ptr);
        return (actual[`cl_free_${suffix}`] as Kernel)(ptr,n);
      };
    }
    for (const [name,paramIndex] of [["cl_actor_mlp_forward_batch",5],["cl_actor_mlp_vjp_batch",6]] as const) {
      exports[name]=(...args:number[])=>{
        observed.push({widthPointer:args[2],paramPointer:args[paramIndex],
          parameterBits:[...new BigUint64Array(memory.buffer,args[paramIndex],args[3])]});
        const rc=(actual[name] as Kernel)(...args);
        hooks.afterKernel?.();
        if (hooks.failKernel) {hooks.failKernel=false;return 99;}
        return rc;
      };
    }
    if (options.missing) exports[options.missing]=undefined;
    return {...inst,instance:{exports}} as unknown as typeof inst;
  }});
  assert.ok(report.wasm_available);
  runtime.beginTask("resident-first");
  const bridge=openMeshlessWasmBridge(runtime,{taskId:"resident-first",signal});
  const bridges=[bridge];
  let borrowed=0,released=0,widthBorrows=0,paramBorrows=0;
  const pack=<T extends Typed>(data:T,kind="",before?:()=>void,offset=0)=>({
    getBuffer(_format:"i32"|"f64"){
      before?.();
      borrowed++;
      if(kind==="width")widthBorrows++;
      if(kind==="param")paramBorrows++;
      return {data,offset,release(){released++;}};
    },
  });
  const actor = (b:Bridge, name:"forward"|"networkVjp", identity:number,generation:number,handle:number,
      ws:Int32Array,ps:Float64Array,ins:Float64Array[],outs:Float64Array[],dims:number[], beforeWidth?:()=>void) =>
    b.actorResident(name,identity,generation,handle,JSON.stringify(dims),ins.length,0,0,pack(ws,"width",beforeWidth),
      pack(ps,"param"),...[...ins,...outs].map(a=>pack(a)));
  const forward = (identity=1,generation=1,handle=0,ps=params,b=bridge,beforeWidth?:()=>void, dims=[2,3,13,6])=>{
    const outs=[new Float64Array(12),new Float64Array(2)];
    const token=actor(b,"forward",identity,generation,handle,widths,ps,[rows],outs,dims,beforeWidth);
    return {token,outs};
  };
  const vjp = (saved:Float64Array,handle:number,ps=params,identity=1,generation=1,b=bridge)=>{
    const outs=[new Float64Array(13),new Float64Array(4)];
    const token=actor(b,"networkVjp",identity,generation,handle,widths,ps,[saved,delta],outs,[2,3,13,6,7]);
    return {token,outs};
  };
  const legacy = (name:"forward"|"networkVjp",ps=params,saved?:Float64Array,b=bridge)=>{
    const ins=name==="forward"?[Float64Array.from(widths),ps,rows]:[Float64Array.from(widths),ps,saved!,delta];
    const outs=name==="forward"?[new Float64Array(12),new Float64Array(2)]:[new Float64Array(13),new Float64Array(4)];
    b.extra(name,null,JSON.stringify(name==="forward"?[2,3,13,6]:[2,3,13,6,7]),ins.length,...[...ins,...outs].map(a=>pack(a)));
    return outs;
  };
  const counts = (b=bridge)=>b.counts("actor");
  const borrows = ()=>({borrowed,released,widthBorrows,paramBorrows});
  const another = (id:string)=>{
    runtime.beginTask(id);
    const b=openMeshlessWasmBridge(runtime,{taskId:id,signal});
    bridges.push(b);
    return b;
  };
  const close = ()=>{
    bridges.reverse().forEach(b=>{b.close();b.close();});
    runtime.dispose();
    assert.equal(active.size,0,"all actual Wasm reservations must be released");
    assert.equal(borrowed,released,"all buffer views must be released");
  };
  return {runtime,bridge,signal,hooks,active,observed,memory,pack,actor,forward,vjp,legacy,counts,borrows,another,close};
}

test("resident experiment is OFF by default and the original copy path runs",async()=>{
  const h=await setup({defaultRuntime:true});
  try {
    assert.equal(h.bridge.actorResidentAvailable(),false);
    assert.throws(()=>h.forward(),/WASM_EXTRA_RESIDENT_UNAVAILABLE/);
    const out=h.legacy("forward");
    assert.ok(out[0].every(Number.isFinite));
    assert.equal(h.counts().bridge_forward_calls,1);
    assert.ok(!Object.keys(h.counts()).some(k=>k.startsWith("bridge_actor_resident_")));
  } finally {h.close();}
});

test("resident forward and VJP share one handle, skip exact parameter copies and preserve bit patterns",async()=>{
  const baseline=await setup({enabled:false}), h=await setup();
  try {
    const old=baseline.legacy("forward"), oldVjp=baseline.legacy("networkVjp",params,old[0]);
    const a=h.forward();
    const b=h.forward(1,1,a.token);
    const c=h.vjp(b.outs[0],b.token);
    same(a.outs,old);same(b.outs,old);same(c.outs,oldVjp);
    assert.ok(a.token>0);assert.equal(a.token,b.token);assert.equal(b.token,c.token);
    assert.equal(h.borrows().widthBorrows,1);assert.equal(h.borrows().paramBorrows,1);
    assert.equal(h.observed[0].widthPointer,h.observed[2].widthPointer);
    assert.equal(h.observed[0].paramPointer,h.observed[2].paramPointer);
    assert.deepEqual(h.observed[2].parameterBits,bits(params));
    const counts=h.counts();
    assert.equal(counts.bridge_actor_resident_forward_hits,1);
    assert.equal(counts.bridge_actor_resident_forward_misses,1);
    assert.equal(counts.bridge_actor_resident_networkVjp_hits,1);
    assert.equal(counts.bridge_actor_resident_forward_completed_width_copy_bytes,layerBytes);
    assert.equal(counts.bridge_actor_resident_forward_completed_parameter_copy_bytes,parameterBytes);
    assert.equal(counts.bridge_actor_resident_networkVjp_completed_width_copy_bytes,undefined);
    assert.equal(counts.bridge_actor_resident_networkVjp_completed_parameter_copy_bytes,undefined);
    assert.equal(counts.bridge_actor_resident_forward_completed_width_borrowed_bytes,layerBytes);
    assert.equal(counts.bridge_actor_resident_forward_completed_parameter_borrowed_bytes,parameterBytes);
    assert.equal(counts.bridge_actor_resident_forward_completed_py_to_js_copy_bytes,0);
    assert.equal(counts.bridge_actor_resident_forward_completed_js_to_wasm_bytes,layerBytes+parameterBytes+2*rows.byteLength);
    assert.equal(counts.bridge_actor_resident_forward_completed_wasm_to_host_bytes,2*14*8);
    assert.equal(counts.bridge_actor_resident_networkVjp_completed_js_to_wasm_bytes,b.outs[0].byteLength+delta.byteLength);
    assert.equal(counts.bridge_actor_resident_networkVjp_completed_wasm_to_host_bytes,17*8);
    assert.equal(counts.bridge_copy_bytes,layerBytes+parameterBytes+2*(rows.byteLength+14*8)+old[0].byteLength+delta.byteLength+17*8);
    assert.equal(counts.bridge_actor_resident_cache_peak_capacity_bytes,layerBytes+parameterBytes);
    assert.equal(counts.bridge_actor_resident_cache_peak_budgeted_bytes,layerBytes+parameterBytes+ACTOR_RESIDENT_OVERHEAD_ALLOWANCE);
  } finally {h.close();baseline.close();}
});

test("new Adam generation reloads exact bits and reuses capacity",async()=>{
  const h=await setup();
  try {
    const a=h.forward(),p=params.slice();
    p[0]=0;p[12]=.2;
    const b=h.forward(1,2,a.token,p);
    assert.notEqual(a.token,b.token);
    assert.equal(h.observed[0].paramPointer,h.observed[1].paramPointer);
    assert.deepEqual(h.observed[1].parameterBits,bits(p));
    assert.equal(h.counts().bridge_actor_resident_forward_misses,2);
    assert.equal(h.counts().bridge_actor_resident_invalidations_generation,1);
    assert.equal(h.counts().bridge_actor_resident_cache_allocation_bytes,layerBytes+parameterBytes);
    assert.equal(h.borrows().paramBorrows,2);
    same(b.outs,h.legacy("forward",p));
  } finally {h.close();}
});

test("two actor identities and stale handles never share parameter content",async()=>{
  const h=await setup();
  try {
    const a=h.forward(1),p=params.slice();p[8]=.7;
    const b=h.forward(2,1,a.token,p);
    const c=h.forward(1,1,a.token,params);
    assert.notEqual(b.token,c.token);
    assert.equal(h.counts().bridge_actor_resident_forward_misses,3);
    assert.equal(h.borrows().paramBorrows,3);
    assert.deepEqual(h.observed[1].parameterBits,bits(p));
    assert.deepEqual(h.observed[2].parameterBits,bits(params));
    same(a.outs,c.outs);
  } finally {h.close();}
});

test("missing or wrong opaque handle forces validated recopy even for the same generation",async()=>{
  const h=await setup();
  try {
    const a=h.forward(),b=h.forward(1,1,0),c=h.forward(1,1,a.token);
    assert.notEqual(a.token,b.token);
    assert.notEqual(b.token,c.token);
    same(a.outs,c.outs);
    assert.equal(h.counts().bridge_actor_resident_forward_misses,3);
    assert.equal(h.borrows().paramBorrows,3);
  } finally {h.close();}
});

test("malformed identity or generation invalidates, never completes a native hit",async()=>{
  const h=await setup();
  try {
    const a=h.forward();
    assert.throws(()=>h.forward(0,1,a.token),/WASM_EXTRA_RESIDENT_GEOMETRY/);
    assert.throws(()=>h.forward(1,1.1,a.token),/WASM_EXTRA_RESIDENT_GEOMETRY/);
    assert.throws(()=>h.forward(1,1,-1),/WASM_EXTRA_RESIDENT_GEOMETRY/);
    assert.equal(h.counts().bridge_forward_calls,1);
    assert.equal(h.counts().bridge_actor_resident_forward_hits,undefined);
    assert.equal(h.counts().bridge_actor_resident_forward_failures,3);
    const b=h.forward(1,1,a.token);
    assert.notEqual(a.token,b.token);
  } finally {h.close();}
});

test("older generation of same actor fails closed and retry reloads",async()=>{
  const h=await setup();
  try {
    const a=h.forward(1,2);
    assert.throws(()=>h.forward(1,1,a.token),/WASM_EXTRA_RESIDENT_STALE_GENERATION/);
    assert.equal(h.counts().bridge_forward_calls,1);
    assert.notEqual(h.forward(1,2,a.token).token,a.token);
  } finally {h.close();}
});

test("inconsistent shape for identical lease cannot reuse existing cache",async()=>{
  const h=await setup();
  try {
    const a=h.forward();
    assert.throws(()=>h.forward(1,1,a.token,params,h.bridge,undefined,[2,3,13,7]),/WASM_EXTRA_RESIDENT_SHAPE/);
    assert.equal(h.counts().bridge_forward_calls,1);
    assert.notEqual(h.forward(1,1,a.token).token,a.token);
  } finally {h.close();}
});

test("genuinely different network shape reloads one bounded descriptor",async()=>{
  const h=await setup();
  try {
    const a=h.forward();
    const w=Int32Array.of(2,1),p=Float64Array.of(.2,-0,.1);
    const outputs=[new Float64Array(6),new Float64Array(2)];
    const b=h.actor(h.bridge,"forward",1,2,a.token,w,p,[rows],outputs,[2,2,3,3]);
    assert.notEqual(a.token,b);
    assert.deepEqual(h.observed[1].parameterBits,bits(p));
    assert.equal(h.counts().bridge_actor_resident_cache_peak_capacity_bytes,layerBytes+parameterBytes);
    assert.equal(h.counts().bridge_actor_resident_forward_misses,2);
  } finally {h.close();}
});

test("wrong typed-width proxy is rejected, width borrow released, no parameter copy",async()=>{
  const h=await setup();
  try {
    const outs=[new Float64Array(12),new Float64Array(2)];
    const incorrect=h.pack(Float64Array.from(widths),"width");
    assert.throws(()=>h.bridge.actorResident("forward",1,1,0,"[2,3,13,6]",1,0,0,
      incorrect as unknown as ReturnType<typeof h.pack<Int32Array>>,h.pack(params,"param"),
      ...[rows,...outs].map(a=>h.pack(a))),/WASM_EXTRA_RESIDENT_BUFFER/);
    assert.equal(h.counts().bridge_forward_calls,undefined);
    assert.equal(h.borrows().paramBorrows,0);
    assert.equal(h.counts().bridge_actor_resident_forward_attempted_width_copy_bytes,undefined);
  } finally {h.close();}
});

test("NaN descriptor invalidates before any parameter copy; valid retry reloads",async()=>{
  const h=await setup();
  try {
    const a=h.forward(),bad=params.slice();bad[2]=NaN;
    assert.throws(()=>h.forward(1,2,a.token,bad),/WASM_EXTRA_RESIDENT_DESCRIPTOR/);
    assert.equal(h.counts().bridge_forward_calls,1);
    assert.equal(h.counts().bridge_actor_resident_forward_attempted_parameter_copy_bytes,parameterBytes);
    assert.equal(h.counts().bridge_actor_resident_forward_completed_parameter_copy_bytes,parameterBytes);
    const b=h.forward(1,2,a.token);
    assert.notEqual(b.token,a.token);
  } finally {h.close();}
});

test("allocation refusal releases partial resident reservation, then cleanly retries",async()=>{
  const h=await setup();
  try {
    h.hooks.failAllocation=true;
    assert.throws(()=>h.forward(),/WASM_EXTRA_RESIDENT_BUFFER/);
    assert.equal(h.counts().bridge_forward_calls,undefined);
    assert.equal(h.counts().bridge_actor_resident_cache_allocation_bytes,layerBytes);
    assert.equal(h.counts().bridge_actor_resident_cache_release_bytes,layerBytes);
    assert.equal(h.counts().bridge_actor_resident_forward_completed_parameter_copy_bytes,undefined);
    assert.ok(h.forward().token>0);
  } finally {h.close();}
});

test("failed native hit records attempted copies only, no completed hit or output",async()=>{
  const h=await setup();
  try {
    const a=h.forward();
    h.hooks.failKernel=true;
    assert.throws(()=>h.forward(1,1,a.token),/WASM_EXTRA_forward_99/);
    const c=h.counts();
    assert.equal(c.bridge_forward_calls,1);
    assert.equal(c.bridge_actor_resident_forward_hits,undefined);
    assert.equal(c.bridge_actor_resident_forward_attempted_js_to_wasm_bytes,layerBytes+parameterBytes+2*rows.byteLength);
    assert.equal(c.bridge_actor_resident_forward_completed_js_to_wasm_bytes,layerBytes+parameterBytes+rows.byteLength);
    assert.equal(c.bridge_actor_resident_forward_attempted_wasm_to_host_bytes,14*8);
    assert.notEqual(h.forward(1,1,a.token).token,a.token);
  } finally {h.close();}
});

test("external memory growth invalidates handle; subsequent hit uses refreshed views",async()=>{
  const h=await setup();
  try {
    const a=h.forward();
    h.memory.grow(1);
    const b=h.forward(1,1,a.token);
    const c=h.forward(1,1,b.token);
    assert.notEqual(a.token,b.token);assert.equal(b.token,c.token);
    same(a.outs,c.outs);
    assert.equal(h.counts().bridge_actor_resident_invalidations_growth,1);
    assert.equal(h.counts().bridge_actor_resident_forward_misses,2);
    assert.equal(h.counts().bridge_actor_resident_forward_hits,1);
  } finally {h.close();}
});

test("growth inside native call refreshes output views and retires cached handle",async()=>{
  const h=await setup();
  try {
    h.hooks.afterKernel=()=>{h.memory.grow(1);h.hooks.afterKernel=undefined;};
    const a=h.forward(),b=h.forward();
    assert.equal(a.token,0);assert.ok(b.token>0);
    same(a.outs,b.outs);
    assert.equal(h.counts().bridge_actor_resident_invalidations_growth,1);
    assert.equal(h.counts().bridge_actor_resident_forward_misses,2);
  } finally {h.close();}
});

test("budget preflight refuses reservation before descriptor borrow; legacy copy remains available",async()=>{
  const h=await setup({budgetBytes:layerBytes+parameterBytes+ACTOR_RESIDENT_OVERHEAD_ALLOWANCE-1});
  try {
    assert.throws(()=>h.forward(),/WASM_EXTRA_RESIDENT_BUDGET/);
    assert.equal(h.borrows().widthBorrows,0);
    assert.equal(h.borrows().paramBorrows,0);
    assert.equal(h.counts().bridge_actor_resident_cache_allocation_bytes,undefined);
    assert.equal(h.counts().bridge_forward_calls,undefined);
    assert.ok(h.legacy("forward")[0].every(Number.isFinite));
    assert.equal(h.counts().bridge_forward_calls,1);
  } finally {h.close();}
});

test("synchronous reentry poisons outer call even when inner error is caught",async()=>{
  const h=await setup();
  try {
    assert.throws(()=>h.forward(1,1,0,params,h.bridge,()=>{
      assert.throws(()=>h.forward(2),/WASM_EXTRA_RESIDENT_REENTRY/);
    }),/WASM_EXTRA_RESIDENT_REENTRY/);
    assert.equal(h.counts().bridge_forward_calls,undefined);
    assert.equal(h.counts().bridge_actor_resident_forward_hits,undefined);
    assert.ok(h.forward().token>0);
  } finally {h.close();}
});

test("cancel after real native call suppresses completion and same-session retry reloads",async()=>{
  const h=await setup();
  try {
    const a=h.forward();
    h.hooks.afterKernel=()=>{h.signal.aborted=true;h.hooks.afterKernel=undefined;};
    assert.throws(()=>h.forward(1,1,a.token),/CANCELLED/);
    assert.equal(h.counts().bridge_forward_calls,1);
    assert.equal(h.counts().bridge_actor_resident_forward_hits,undefined);
    assert.equal(h.counts().bridge_actor_resident_cache_release_bytes,layerBytes+parameterBytes);
    assert.equal(h.counts().bridge_actor_resident_invalidations_cancelled,1);
    assert.equal(h.counts().bridge_actor_resident_invalidations_reentry,undefined);
    h.signal.aborted=false;
    const b=h.forward(1,1,a.token);
    assert.notEqual(a.token,b.token);same(a.outs,b.outs);
  } finally {h.close();}
});

test("task replacement, cancellation, close and retry never inherit old handles",async()=>{
  const h=await setup();
  try {
    const a=h.forward(),second=h.another("resident-second");
    assert.equal(h.bridge.actorResidentAvailable(),false);
    assert.throws(()=>h.forward(1,1,a.token),/CANCELLED/);
    assert.equal(h.counts().bridge_actor_resident_cache_release_bytes,layerBytes+parameterBytes);
    const b=h.forward(1,1,a.token,params,second);
    assert.notEqual(a.token,b.token);
    const secondRetry=h.forward(1,1,a.token,params,second);
    assert.notEqual(secondRetry.token,b.token);
    assert.equal(h.counts(second).bridge_actor_resident_forward_misses,2);
    h.runtime.cancelTask("resident-second");
    assert.equal(second.actorResidentAvailable(),false);
    assert.throws(()=>h.forward(1,1,b.token,params,second),/CANCELLED/);
    const third=h.another("resident-second"); // reused task id, new lease
    assert.equal(second.actorResidentAvailable(),false);
    const c=h.forward(1,1,b.token,params,third);
    assert.notEqual(c.token,b.token);
    same(a.outs,c.outs);
    assert.equal(h.counts(third).bridge_actor_resident_forward_misses,1);
    third.close();third.close();
    assert.equal(third.actorResidentAvailable(),false);
    assert.throws(()=>h.forward(1,1,c.token,params,third),/WASM_EXTRA_RESIDENT_UNAVAILABLE/);
  } finally {h.close();}
});

test("required actual network VJP export absent refuses opt-in without losing legacy forward",async()=>{
  const h=await setup({missing:"cl_actor_mlp_vjp_batch"});
  try {
    assert.equal(h.bridge.actorResidentAvailable(),false);
    assert.throws(()=>h.forward(),/WASM_EXTRA_RESIDENT_UNAVAILABLE/);
    assert.ok(h.legacy("forward")[0].every(Number.isFinite));
    assert.equal(h.counts().bridge_forward_calls,1);
  } finally {h.close();}
});

test("close during descriptor borrow defers release until resident call unwinds",async()=>{
  const h=await setup();
  try {
    const a=h.forward();
    assert.throws(()=>h.forward(1,2,a.token,params,h.bridge,()=>h.bridge.close()),/WASM_EXTRA_RESIDENT_UNAVAILABLE/);
    assert.equal(h.counts().bridge_forward_calls,1);
    assert.equal(h.active.size,0);
    assert.equal(h.bridge.actorResidentAvailable(),false);
  } finally {h.close();}
});

test("failed miss after complete parameter copy never publishes or credits its lease",async()=>{
  const h=await setup();
  try {
    h.hooks.failKernel=true;
    assert.throws(()=>h.forward(),/WASM_EXTRA_forward_99/);
    const counts=h.counts();
    assert.equal(counts.bridge_forward_calls,undefined);
    assert.equal(counts.bridge_actor_resident_forward_misses,undefined);
    assert.equal(counts.bridge_actor_resident_forward_attempted_width_copy_bytes,layerBytes);
    assert.equal(counts.bridge_actor_resident_forward_attempted_parameter_copy_bytes,parameterBytes);
    assert.equal(counts.bridge_actor_resident_forward_completed_parameter_copy_bytes,undefined);
    assert.equal(counts.bridge_actor_resident_cache_release_bytes,layerBytes+parameterBytes);
    assert.ok(h.forward().token>0);
    assert.equal(h.counts().bridge_actor_resident_forward_misses,1);
  } finally {h.close();}
});

test("larger shape releases previous parameter capacity without duplicating reservation peak",async()=>{
  const h=await setup();
  try {
    const a=h.forward();
    const w=Int32Array.of(2,4,1), p=new Float64Array(17).fill(.1);
    const outputs=[new Float64Array(14),new Float64Array(2)];
    const b=h.actor(h.bridge,"forward",1,2,a.token,w,p,[rows],outputs,[2,3,17,7]);
    assert.notEqual(a.token,b);
    assert.equal(h.counts().bridge_actor_resident_cache_release_bytes,parameterBytes);
    assert.equal(h.counts().bridge_actor_resident_cache_peak_capacity_bytes,w.byteLength+p.byteLength);
    assert.equal(h.counts().bridge_actor_resident_cache_allocation_bytes,layerBytes+parameterBytes+p.byteLength);
    h.bridge.close();
    assert.equal(h.counts().bridge_actor_resident_cache_release_bytes,h.counts().bridge_actor_resident_cache_allocation_bytes);
  } finally {h.close();}
});

test("buffer release failure after copy is attempted-only; fresh lease recovers",async()=>{
  const h=await setup();
  try {
    const a=h.forward(),outs=[new Float64Array(12),new Float64Array(2)];
    const packed=h.pack(outs[1]);
    const failRelease={getBuffer(format:"f64"){
      const v=packed.getBuffer(format);
      return {...v, release(){v.release();throw new Error("injected release failure");}};
    }};
    assert.throws(()=>h.bridge.actorResident("forward",1,1,a.token,"[2,3,13,6]",1,0,0,
      h.pack(widths,"width"),h.pack(params,"param"),h.pack(rows),h.pack(outs[0]),failRelease),/WASM_EXTRA_RESIDENT_BUFFER/);
    assert.equal(h.counts().bridge_forward_calls,1);
    assert.equal(h.counts().bridge_actor_resident_forward_hits,undefined);
    assert.equal(h.counts().bridge_actor_resident_forward_attempted_wasm_to_host_bytes,2*14*8);
    assert.equal(h.counts().bridge_actor_resident_forward_completed_wasm_to_host_bytes,14*8);
    assert.notEqual(h.forward(1,1,a.token).token,a.token);
  } finally {h.close();}
});

test("nonresident actor invocation invalidates any active experimental generation",async()=>{
  const h=await setup();
  try {
    const a=h.forward(),old=h.legacy("forward");
    assert.equal(h.counts().bridge_actor_resident_invalidations_legacy,1);
    const b=h.forward(1,1,a.token);
    assert.notEqual(a.token,b.token);
    same(a.outs,old);same(a.outs,b.outs);
    assert.equal(h.counts().bridge_actor_resident_forward_misses,2);
    assert.equal(h.counts().bridge_actor_resident_forward_hits,undefined);
  } finally {h.close();}
});

test("large legal descriptor respects the explicit per-session capacity cap; oversized geometry rejects",async()=>{
  const h=await setup();
  try {
    const w=Int32Array.of(256,256,256,256,252);
    // 3*257*256 + 257*252 = 262,140 binary64 parameters.
    const nParams=262140, nSaved=1276;
    const p=new Float64Array(nParams), input=new Float64Array(256);
    const outs=[new Float64Array(nSaved),new Float64Array(252)];
    const handle=h.actor(h.bridge,"forward",1,1,0,w,p,[input],outs,[1,5,nParams,nSaved]);
    assert.ok(handle>0);
    const peak=h.counts().bridge_actor_resident_cache_peak_capacity_bytes;
    assert.equal(peak,w.byteLength+p.byteLength);
    assert.ok(peak<=ACTOR_RESIDENT_MAX_USEFUL_BYTES);
    assert.ok(h.counts().bridge_actor_resident_cache_peak_budgeted_bytes<=ACTOR_RESIDENT_MAX_USEFUL_BYTES+ACTOR_RESIDENT_OVERHEAD_ALLOWANCE);
    assert.throws(()=>h.actor(h.bridge,"forward",1,2,handle,w,p,[input],outs,[1,5,262145,nSaved]),/WASM_EXTRA_RESIDENT_GEOMETRY/);
    assert.equal(h.counts().bridge_forward_calls,1);
    assert.equal(h.counts().bridge_actor_resident_cache_release_bytes,peak);
  } finally {h.close();}
});
