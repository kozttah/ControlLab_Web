import { MeshlessTrace } from "./meshless_trace.ts";

type Kernel = (...args: number[]) => number;
type Exports = {
  memory: WebAssembly.Memory;
  __indirect_function_table?: WebAssembly.Table;
  cl_alloc_f64: Kernel; cl_free_f64: Kernel;
  cl_alloc_i32: Kernel; cl_free_i32: Kernel;
  [name: string]: unknown;
};
type Callback = (op: number, ids: Int32Array, actions: Float64Array, command: (...rows: Float64Array[]) => void) => void;
type CallbackSlot = { index: number; fn?: Kernel };
const tableSlots = new WeakMap<WebAssembly.Table, Map<MeshlessExtraOperation, CallbackSlot>>();

type Slot = { ptr: number; length: number; int: boolean };

const names = {
  compose: "cl_vi_compose_adjoint_batch",
  forward: "cl_actor_mlp_forward_batch",
  networkVjp: "cl_actor_mlp_vjp_batch",
  trajectory: "cl_actor_trajectory_adjoint_batch",
  greedy: "cl_vi_greedy_search_batch",
  gn: "cl_vi_gn_propose_batch",
} as const;
export type MeshlessExtraOperation = keyof typeof names;
export type ResidentActorOperation = "forward" | "networkVjp";
export const ACTOR_RESIDENT_MAX_USEFUL_BYTES = 4 * 10 + 8 * 262_144;
// Account for the two allocator reservations and small session metadata
// separately from their useful payload. This is a conservative admission
// allowance, not a measurement of the JS or Rust allocator's internal RSS.
export const ACTOR_RESIDENT_OVERHEAD_ALLOWANCE = 256;
export const ACTOR_RESIDENT_DEFAULT_BUDGET = ACTOR_RESIDENT_MAX_USEFUL_BYTES + ACTOR_RESIDENT_OVERHEAD_ALLOWANCE;
export interface ActorResidencyOptions { budgetBytes: number; check: () => void }
export type ActorResidentMetrics = Record<string, number>;
type ActorDescriptor = {
  identity: number; generation: number; handle: number; layers: number; params: number; saved: number;
  inputWidth: number; outputWidth: number; widthsPtr: number; paramsPtr: number; buffer: ArrayBufferLike;
};
type DescriptorLoader = (load: (widths: Int32Array, params: Float64Array) => void) => void;
const add = (fields: ActorResidentMetrics, key: string, value: number) => {
  fields[key] = (fields[key] ?? 0) + value;
};
const microseconds = (started: number) => Math.max(0, Math.round((performance.now() - started) * 1000));
// Only a monotonic mint counter is module-wide. No handle, generation,
// pointer or parameter is stored here; each live lease belongs to its session.
let nextActorResidentHandle = 1;

function trampoline(arity: number, fn: Kernel): CallableFunction {
  const section = (id: number, bytes: number[]) => [id, bytes.length, ...bytes];
  const module = new WebAssembly.Module(Uint8Array.from([0,97,115,109,1,0,0,0,
    ...section(1,[1,0x60,arity,...Array<number>(arity).fill(0x7f),1,0x7f]),
    ...section(2,[1,1,109,1,102,0,0]), ...section(7,[1,1,102,0,0]),
  ]));
  return new WebAssembly.Instance(module, { m: { f: fn } }).exports.f as CallableFunction;
}

export function openMeshlessExtras(ex: Exports, check: () => void, trace: MeshlessTrace, residency?: ActorResidencyOptions) {
  if (residency && (!Number.isSafeInteger(residency.budgetBytes) || residency.budgetBytes < 0 ||
      residency.budgetBytes > ACTOR_RESIDENT_DEFAULT_BUDGET)) throw new Error("WASM_EXTRA_RESIDENT_BUDGET");
  const slots = new Map<string, Slot>();
  const table = ex.__indirect_function_table;
  const registry = (table && tableSlots.get(table)) ?? new Map<MeshlessExtraOperation, CallbackSlot>();
  if (table) tableSlots.set(table, registry);
  const widthSlot = "resident:widths", paramSlot = "resident:params";
  let resident: ActorDescriptor | undefined;
  let pending: ActorDescriptor | undefined;
  let residentBusy = false, poisoned = false, retired = false, closed = false;
  let poisonReason: string | undefined;
  let residentMetrics: ActorResidentMetrics | undefined;
  const validPointer = (ptr: number, n: number, int: boolean) => {
    const size = int ? 4 : 8;
    return Number.isSafeInteger(ptr) && ptr > 0 && ptr % size === 0 && ptr + size * n <= ex.memory.buffer.byteLength;
  };
  const free = (key: string) => {
    const slot = slots.get(key);
    if (!slot) return 0;
    slots.delete(key);
    (slot.int ? ex.cl_free_i32 : ex.cl_free_f64)(slot.ptr, slot.length);
    const bytes = slot.length * (slot.int ? 4 : 8);
    if (residency && (key === widthSlot || key === paramSlot)) trace.resident("", {cache_release_bytes: bytes});
    return bytes;
  };
  const capacity = (residentOnly: boolean) => [...slots].reduce((sum, [key, slot]) =>
    sum + (!residentOnly || key === widthSlot || key === paramSlot ? slot.length * (slot.int ? 4 : 8) : 0), 0);
  const reserveObservation = () => {
    const cacheBytes = capacity(true);
    const fields = {cache_peak_capacity_bytes: cacheBytes, extra_peak_capacity_bytes: capacity(false),
      cache_peak_budgeted_bytes: cacheBytes ? cacheBytes + ACTOR_RESIDENT_OVERHEAD_ALLOWANCE : 0};
    trace.resident("", fields, Object.keys(fields));
  };
  const clearResident = (reason: string, release = true) => {
    const had = !!resident || !!pending || slots.has(widthSlot) || slots.has(paramSlot);
    resident = pending = undefined;
    if (had) trace.resident("", {[`invalidations_${reason}`]: 1});
    if (release) {
      let failed: unknown;
      try { free(widthSlot); } catch (error) { failed = error; }
      try { free(paramSlot); } catch (error) { failed ??= error; }
      if (failed) throw failed;
    }
  };
  const retireResident = () => {
    retired = true;
    if (residentBusy) { poisoned = true; poisonReason = "session"; }
    else clearResident("session");
  };
  const invalidateResident = (reason: "invalidated" | "cancelled" = "invalidated") => {
    const safeReason = reason === "cancelled" ? "cancelled" : "invalidated";
    if (residentBusy) { poisoned = true; poisonReason = safeReason; }
    else clearResident(safeReason);
  };
  const checkResident = () => {
    check();
    if (!residency || retired || closed) throw new Error("WASM_EXTRA_RESIDENT_UNAVAILABLE");
    residency.check();
    if (poisoned) throw new Error("WASM_EXTRA_RESIDENT_REENTRY");
  };
  const residentAvailable = () => !!residency && !retired && !closed &&
    typeof ex[names.forward] === "function" && typeof ex[names.networkVjp] === "function";
  const allocate = (key: string, n: number, int = false, strict = false): number => {
    n = Math.max(1, n);
    if (!Number.isSafeInteger(n) || n > 4_194_304) throw new Error("WASM_EXTRA_RESOURCE_LIMIT");
    const old = slots.get(key);
    if (old && old.length >= n && old.int === int) {
      if (strict && !validPointer(old.ptr, old.length, int)) throw new Error("WASM_EXTRA_RESIDENT_ALLOCATION");
      return old.ptr;
    }
    if (old) free(key);
    const ptr = (int ? ex.cl_alloc_i32 : ex.cl_alloc_f64)(n);
    if (strict && !validPointer(ptr,n,int)) throw new Error("WASM_EXTRA_RESIDENT_ALLOCATION");
    slots.set(key, { ptr, length: n, int });
    if (strict) {
      const bytes = n * (int ? 4 : 8);
      const isCache = key === widthSlot || key === paramSlot;
      trace.resident("", {allocations: 1, allocation_bytes: bytes,
        ...(isCache ? {cache_allocations: 1, cache_allocation_bytes: bytes} : {})});
      reserveObservation();
    }
    return ptr;
  };
  const f64 = (ptr: number, n: number) => new Float64Array(ex.memory.buffer, ptr, n);
  const i32 = (ptr: number, n: number) => new Int32Array(ex.memory.buffer, ptr, n);

  const register = (name: "greedy" | "gn", fn: Kernel) => {
    if (!table) throw new Error("WASM_CALLBACK_TABLE_UNAVAILABLE");
    let entry = registry.get(name);
    if (!entry) {
      // Only two slots per module; stable across requests and cleared on release.
      const index = table.grow(1);
      const cell: { index: number; fn?: Kernel } = { index };
      table.set(index, trampoline(name === "greedy" ? 8 : 6, (...args) => cell.fn?.(...args) ?? 1));
      entry = cell;
      registry.set(name, cell);
    }
    entry.fn = fn;
    return entry;
  };

  // The lock covers every Python borrow, kernel, write-back and release. A
  // reentrant request poisons the active call even if the inner error is caught.
  // Native MLP calls are synchronous, and no resident buffer is freed mid-call.
  function residentCall(
    name: ResidentActorOperation, rows: number, pythonPrepareUs: number, pythonConversionBytes: number,
    action: (metrics: ActorResidentMetrics) => void,
  ): number {
    if (residentBusy) {
      poisoned = true;
      poisonReason = "reentry";
      throw new Error("WASM_EXTRA_RESIDENT_REENTRY");
    }
    if (!residentAvailable()) {
      check();  // A cancelled task remains CANCELLED, not a cache miss.
      throw new Error("WASM_EXTRA_RESIDENT_UNAVAILABLE");
    }
    trace.markActor();
    residentBusy = true;
    poisoned = false;
    poisonReason = undefined;
    pending = undefined;
    const metrics: ActorResidentMetrics = {
      python_prepare_us: pythonPrepareUs, python_conversion_bytes: pythonConversionBytes,
      // Pyodide getBuffer borrows; explicit Python contiguity copies are
      // measured above, not attributed as physical transfer into JS.
      py_to_js_copy_bytes: 0,
    };
    residentMetrics = metrics;
    let successful = false;
    const start = performance.now();
    try {
      return trace.track(name, rows, () => (metrics.js_to_wasm_bytes ?? 0) + (metrics.wasm_to_host_bytes ?? 0), () => {
        checkResident();
        action(metrics);
        checkResident();
        if (!pending) throw new Error("WASM_EXTRA_RESIDENT_NOT_COMPLETED");
        // Re-acquire views on growth, and discard the reusable capability
        // if memory changed while the native call was executing.
        let handle = pending.handle;
        if (pending.buffer !== ex.memory.buffer) {
          clearResident("growth");
          handle = 0;
        } else {
          resident = pending;
          pending = undefined;
        }
        successful = true;
        return handle;
      });
    } finally {
      residentBusy = false;
      residentMetrics = undefined;
      if (!successful) clearResident(retired ? "session" : poisonReason ?? "failure");
      if (closed) {
        for (const key of [...slots.keys()]) free(key);
        for (const v of registry.values()) v.fn = undefined;
      }
      const totals: Record<string, number> = {
        attempts: 1, attempted_rows: rows, attempted_total_us: microseconds(start),
      };
      for (const [key, value] of Object.entries(metrics)) totals[`attempted_${key}`] = value;
      if (successful) {
        totals.calls = 1;
        totals.rows = rows;
        totals[metrics.reused_slot ? "hits" : "misses"] = 1;
        for (const [key, value] of Object.entries(metrics)) totals[`completed_${key}`] = value;
      } else totals.failures = 1;
      trace.resident(`${name}_`, totals);
    }
  }

  function invokeResident(
    name: ResidentActorOperation, identity: number, generation: number, handle: number, geometry: number[],
    inputs: Float64Array[], outputLengths: number[], load: DescriptorLoader,
    writeOutputs: (outputs: Float64Array[], metrics: ActorResidentMetrics) => void,
  ): void {
    if (!residentBusy || !residentMetrics) throw new Error("WASM_EXTRA_RESIDENT_NO_LEASE");
    const metrics = residentMetrics;
    checkResident();
    const [n, layers, params, saved, flags] = geometry;
    const start = performance.now();
    if (![identity,generation].every(v => Number.isSafeInteger(v) && v > 0) ||
        !Number.isSafeInteger(handle) || handle < 0 || !Number.isSafeInteger(n) || n < 1 || n > 512 ||
        geometry.length !== (name === "forward" ? 4 : 5) ||
        geometry.some(v => !Number.isSafeInteger(v) || v < 0) || layers < 2 || layers > 10 ||
        params < 2 || params > 262_144 || saved < 2 || saved > 2_560 ||
        (name === "networkVjp" && (flags < 2 || flags > 7))) {
      throw new Error("WASM_EXTRA_RESIDENT_GEOMETRY");
    }
    if (resident && resident.identity === identity && generation < resident.generation) {
      throw new Error("WASM_EXTRA_RESIDENT_STALE_GENERATION");
    }
    if (resident && resident.buffer !== ex.memory.buffer) clearResident("growth");
    const sameGeneration = resident?.identity === identity && resident.generation === generation;
    if (sameGeneration && (resident!.layers !== layers || resident!.params !== params || resident!.saved !== saved)) {
      throw new Error("WASM_EXTRA_RESIDENT_SHAPE");
    }
    let reused = !!sameGeneration && !!handle && resident!.handle === handle;
    const validateRows = (inputWidth: number, outputWidth: number) => {
      const at = performance.now();
      try {
        const expectedIn = name === "forward" ? [n*inputWidth] : [n*saved,n*outputWidth];
        const expectedOut = name === "forward" ? [n*saved,n*outputWidth] :
          [flags&2 ? params : 0, flags&4 ? n*inputWidth : 0];
        if (inputs.length !== expectedIn.length || inputs.some((a,i)=>!(a instanceof Float64Array) ||
            a.length !== expectedIn[i] || !a.every(Number.isFinite)) ||
            outputLengths.length !== expectedOut.length || outputLengths.some((v,i)=>v !== expectedOut[i])) {
          throw new Error("WASM_EXTRA_RESIDENT_BUFFER_SHAPE");
        }
      } finally { add(metrics,"validation_us",microseconds(at)); }
    };
    const inputPtrs: number[] = [], outputPtrs: number[] = [];
    const allocateScratch = () => {
      inputs.forEach((a,i) => inputPtrs.push(allocate(`${name}:in:${i+2}`,a.length,false,true)));
      outputLengths.forEach((len,i) => outputPtrs.push(len ? allocate(`${name}:out:${i}`,len,false,true) : 0));
    };
    const loadNew = () => {
      const useful = 4*layers + 8*params;
      if (useful > ACTOR_RESIDENT_MAX_USEFUL_BYTES || useful + ACTOR_RESIDENT_OVERHEAD_ALLOWANCE > residency!.budgetBytes) {
        throw new Error("WASM_EXTRA_RESIDENT_BUDGET");
      }
      // Same session, one cache only. A generation change never inherits
      // content. Reserve old slots if possible, but release incompatible
      // capacities before allocating either new slot (bounded peak).
      if (resident || pending || slots.has(widthSlot) || slots.has(paramSlot)) {
        clearResident(sameGeneration ? "handle" : "generation", false);
      }
      let loaded = false;
      load((widths, flat) => {
        checkResident();
        if (loaded) throw new Error("WASM_EXTRA_RESIDENT_DESCRIPTOR");
        const at = performance.now();
        let nParams = 0, nSaved = 0;
        for (let i=0; i<widths.length; i++) {
          nSaved += widths[i];
          if (i) nParams += (widths[i-1]+1)*widths[i];
        }
        if (!(widths instanceof Int32Array) || !(flat instanceof Float64Array) ||
            widths.length !== layers || flat.length !== params ||
            widths.some(w => w < 1 || w > 256) || nParams !== params || nSaved !== saved ||
            !flat.every(Number.isFinite)) {
          throw new Error("WASM_EXTRA_RESIDENT_DESCRIPTOR");
        }
        const inputWidth = widths[0], outputWidth = widths[layers-1];
        add(metrics,"validation_us",microseconds(at));
        validateRows(inputWidth,outputWidth);
        // Avoid retaining a duplicate parameter array in the legacy slots.
        for (const op of ["forward","networkVjp"]) for (const i of [0,1]) free(`${op}:in:${i}`);
        if (!inputPtrs.length) allocateScratch();
        const oldWidth = slots.get(widthSlot), oldParams = slots.get(paramSlot);
        const reserved = 4 * Math.max(layers, oldWidth?.length ?? 0) + 8 * Math.max(params, oldParams?.length ?? 0);
        if (reserved + ACTOR_RESIDENT_OVERHEAD_ALLOWANCE > residency!.budgetBytes) {
          free(widthSlot); free(paramSlot);
        }
        const widthsPtr = allocate(widthSlot,layers,true,true), paramsPtr = allocate(paramSlot,params,false,true);
        checkResident();
        const before = performance.now();
        try {
          i32(widthsPtr,layers).set(widths);
          add(metrics,"width_copy_bytes",4*layers); add(metrics,"js_to_wasm_bytes",4*layers);
          checkResident();
          f64(paramsPtr,params).set(flat);
          add(metrics,"parameter_copy_bytes",8*params); add(metrics,"js_to_wasm_bytes",8*params);
        } finally { add(metrics,"copy_us",microseconds(before)); }
        checkResident();
        if (!Number.isSafeInteger(nextActorResidentHandle)) throw new Error("WASM_EXTRA_RESIDENT_HANDLE_EXHAUSTED");
        pending = {identity,generation,handle:nextActorResidentHandle++,layers,params,saved,inputWidth,outputWidth,widthsPtr,paramsPtr,
          buffer:ex.memory.buffer};
        loaded = true;
      });
      if (!loaded || !pending) throw new Error("WASM_EXTRA_RESIDENT_DESCRIPTOR");
    };
    add(metrics,"validation_us",microseconds(start));
    const prepAt = performance.now();
    const measured = () => (metrics.validation_us ?? 0) + (metrics.copy_us ?? 0) + (metrics.borrow_us ?? 0);
    const beforePrep = measured();
    try {
      if (reused) {
        metrics.reuse_requested = 1;
        validateRows(resident!.inputWidth,resident!.outputWidth);
        allocateScratch();
        if (resident!.buffer !== ex.memory.buffer) {
          clearResident("growth");
          reused = false;
          metrics.load_requested = 1;
          loadNew();
        } else pending = resident;
      } else {
        metrics.load_requested = 1;
        loadNew();
      }
      if (!pending) throw new Error("WASM_EXTRA_RESIDENT_DESCRIPTOR");
    } finally {
      // Exclusive residual preparation time (allocation, bookkeeping and
      // geometry setup), not overlapping measured validation/copy/borrows.
      add(metrics,"preparation_us",Math.max(0,microseconds(prepAt)-(measured()-beforePrep)));
    }
    if (reused) metrics.reused_slot = 1;
    else metrics.loaded_descriptor = 1;
    checkResident();
    const copyAt = performance.now();
    try {
      inputs.forEach((a,i)=>{
        f64(inputPtrs[i],a.length).set(a);
        add(metrics,"js_to_wasm_bytes",a.byteLength);
      });
    } finally { add(metrics,"copy_us",microseconds(copyAt)); }
    checkResident();
    const fn = ex[names[name]];
    if (typeof fn !== "function") throw new Error("WASM_EXTRA_UNAVAILABLE");
    const kernelAt = performance.now();
    let rc: number;
    try {
      rc = (fn as Kernel)(n,layers,pending.widthsPtr,params,saved,
        ...(name === "networkVjp" ? [flags] : []),pending.paramsPtr,...inputPtrs,...outputPtrs);
    } finally { add(metrics,"kernel_us",microseconds(kernelAt)); }
    if (rc !== 0) throw new Error(`WASM_EXTRA_${name}_${rc}`);
    checkResident();
    const out = outputLengths.map((len,i)=>len ? f64(outputPtrs[i],len) : new Float64Array(0));
    const validateAt = performance.now();
    if (out.some(a=>!a.every(Number.isFinite))) throw new Error("WASM_EXTRA_RESIDENT_RESULT");
    add(metrics,"validation_us",microseconds(validateAt));
    // Output copying is accounted in the writer, after each actual set.
    writeOutputs(out,metrics);
    checkResident();
  }

  return {
    residentAvailable, invalidateResident, retireResident, residentCall, invokeResident,
    available: (name: MeshlessExtraOperation) =>
      typeof ex[names[name]] === "function" && (!(name === "greedy" || name === "gn") || !!table),

    invoke(name: MeshlessExtraOperation, geometry: number[], inputs: Float64Array[], outputLengths: number[], writeOutputs: (arrays: ArrayLike<number>[]) => void, callback?: Callback): number {
      check();
      if (residency && (name === "forward" || name === "networkVjp")) {
        if (closed || retired) throw new Error("WASM_EXTRA_RESIDENT_UNAVAILABLE");
        if (residentBusy) {
          poisoned = true;
          poisonReason = "reentry";
          throw new Error("WASM_EXTRA_RESIDENT_REENTRY");
        }
        clearResident("legacy");
      }
      const fn = ex[names[name]];
      if (typeof fn !== "function") throw new Error("WASM_EXTRA_UNAVAILABLE");
      const [n, d, m] = geometry;
      if (!Number.isSafeInteger(n) || n < 1 || n > 512 || geometry.some(v => !Number.isSafeInteger(v) || v < 0)) {
        throw new Error("WASM_EXTRA_GEOMETRY");
      }
      let inLengths: number[], outLengths: number[];
      switch (name) {
        case "compose":
          inLengths=[n,n]; outLengths=[n,n,n]; break;
        case "trajectory":
          if (d < 1 || d > 20) throw new Error("WASM_EXTRA_GEOMETRY");
          inLengths=[n,n,n*d,n*d,d]; outLengths=[n*d,n]; break;
        case "gn":
          if (d < 1 || d > 8) throw new Error("WASM_EXTRA_GEOMETRY");
          inLengths=[d,d,n*d]; outLengths=[n*d]; break;
        case "greedy":
          if (d < 1 || d > 20 || m < 1 || m > 8 || geometry[3] > 1 ||
              !inputs[3] || inputs[3].length > 64) throw new Error("WASM_EXTRA_GEOMETRY");
          inLengths=[m,m,m,inputs[3].length]; outLengths=[n*m,n,n*d,n]; break;
        case "forward":
        case "networkVjp": {
          const widths=inputs[0], [,layers,params,saved,flags]=geometry;
          if (layers < 2 || layers > 10 || widths?.length !== layers ||
              widths.some(v=>!Number.isSafeInteger(v)||v<1||v>256) ||
              params > 262_144 || params !== widths.slice(1).reduce((count,w,i)=>count+(widths[i]+1)*w,0) ||
              saved !== widths.reduce((sum,w)=>sum+w,0)) throw new Error("WASM_EXTRA_MLP_GEOMETRY");
          const nOut=widths[layers-1];
          if (name === "forward") {
            inLengths=[layers,params,n*widths[0]];
            outLengths=[n*saved,n*nOut];
          } else {
            if (flags < 2 || flags > 7) throw new Error("WASM_EXTRA_VJP_FLAGS");
            inLengths=[layers,params,n*saved,n*nOut];
            outLengths=[flags&2?params:0,flags&4?n*widths[0]:0];
          }
          break;
        }
      }
      if (inputs.length !== inLengths.length || inputs.some((a,i)=>a.length!==inLengths[i]) ||
          outputLengths.length !== outLengths.length || outputLengths.some((length,i)=>length!==outLengths[i])) {
        throw new Error("WASM_EXTRA_BUFFER_SHAPE");
      }
      if (name === "forward" || name === "networkVjp") trace.markActor();
      const inputPtrs = inputs.map((a,i) => {
        const int = (name === "forward" || name === "networkVjp") && i === 0;
        const p = allocate(`${name}:in:${i}`, a.length, int);
        (int ? i32(p,a.length) : f64(p,a.length)).set(a);
        return p;
      });
      const outputPtrs = outputLengths.map((len,i) => len ? allocate(`${name}:out:${i}`, len, name === "greedy" && i === 3) : 0);
      let cbError: unknown, cbFailed = false;
      let searches = 0;
      const cb = (op: number, count: number, ids: number, u: number, ...ptr: number[]) => {
        try {
          check();
          if (!count) { callback!(op, new Int32Array(), new Float64Array(), () => {}); return 0; }
          if (count < 0 || count > n) throw new Error("WASM_CALLBACK_GEOMETRY");
          const actionWidth = name === "gn" ? d : m;
          const lengths = name === "gn" ? [count,count,count] : op === 1 ? [count*m] : [count,count*d,count*m,count];
          const intLast = name === "gn" || op === 0;
          const bytes = count * (4 + 8 * actionWidth) + lengths.reduce((a,v)=>a+v*8,0) -
            (intLast ? 4 * lengths[lengths.length-1] : 0);
          trace.track(name === "gn" ? "gn_callback" : "greedy_callback", count, bytes, () => {
            let wrote = false;
            callback!(op,i32(ids,count).slice(),f64(u,count*actionWidth).slice(),(...values) => {
              if (wrote || values.length !== lengths.length || values.some((a,i)=>a.length!==lengths[i])) {
                throw new Error("WASM_CALLBACK_OUTPUT");
              }
              wrote = true;
              values.forEach((a,i)=>(intLast && i===values.length-1 ? i32(ptr[i],a.length) : f64(ptr[i],a.length)).set(a));
            });
            if (!wrote) throw new Error("WASM_CALLBACK_NO_OUTPUT");
          });
          return 0;
        } catch (error) { cbError = error; cbFailed = true; return 1; }
      };
      const byteLength = inputs.reduce((acc,a,i)=>acc+a.length*((name==="forward"||name==="networkVjp")&&i===0?4:8),0)
        + outputLengths.reduce((acc,len,i)=>acc+len*(name==="greedy"&&i===3?4:8),0);
      let rc: number;
      const invoke = () => {
        if (name === "greedy" || name === "gn") {
          if (!callback) throw new Error("WASM_CALLBACK_REQUIRED");
          const entry = register(name, name === "gn" ? (count,ids,u,g,w,ok)=>cb(0,count,ids,u,g,w,ok) : cb);
          try {
            if (name === "greedy") {
              const count = allocate("greedy:count",1,true);
              const status = (fn as Kernel)(n,d,m,...inputPtrs,inputs[3].length,geometry[3],entry.index,...outputPtrs,count);
              searches = i32(count,1)[0];
              return status;
            }
            return (fn as Kernel)(n,d,...inputPtrs,entry.index,...outputPtrs);
          } finally { entry.fn = undefined; }
        }
        if (name === "forward" || name === "networkVjp") {
          const [rows,layers,params,saved,flags] = geometry;
          return (fn as Kernel)(rows,layers,inputPtrs[0],params,saved,...(name==="networkVjp"?[flags]:[]),
            ...inputPtrs.slice(1),...outputPtrs);
        }
        return (fn as Kernel)(...geometry,...inputPtrs,...outputPtrs);
      };
      return trace.track(name,n,byteLength,()=>{
        rc = invoke();
        if (cbFailed) throw cbError;
        if (rc !== 0) throw new Error(`WASM_EXTRA_${name}_${rc}`);
        check();
        writeOutputs(outputLengths.map((len,i) => !len ? [] :
          name==="greedy"&&i===3 ? i32(outputPtrs[i],len) : f64(outputPtrs[i],len)));
        return searches;
      });
    },
    close() {
      if (closed) return;
      closed = true;
      if (residentBusy) {
        // The active synchronous call must unwind before memory is freed.
        poisoned = true;
        poisonReason = "session";
        retired = true;
        return;
      }
      clearResident("close");
      for (const key of [...slots.keys()]) free(key);
      for (const v of registry.values()) v.fn = undefined;
    },
  };
}
