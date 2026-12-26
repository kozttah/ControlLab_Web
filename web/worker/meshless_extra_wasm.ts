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
  criticForward: "cl_critic_mlp_forward_batch",
  gpiGnPropose: "cl_gpi_gn_propose_batch",
} as const;
export type MeshlessExtraOperation = keyof typeof names;
export type ResidentActorOperation = "forward" | "networkVjp";
export interface GpiGnQuadStageSpec {
  dt: number;
  costFloor: number;
  lq: Float64Array;
  lr: Float64Array;
  xRef: Float64Array;
  uRef: Float64Array;
}
export interface GpiGnCriticMlpSpec {
  widths: Int32Array;
  params: Float64Array;
  stateLo?: Float64Array;
  stateHi?: Float64Array;
}
export interface GpiGnProposeSpec {
  n: number;
  d: number;
  m: number;
  hasLogit: boolean;
  lo: Float64Array;
  hi: Float64Array;
  origins: Float64Array;
  incActions: Float64Array;
  incY: Float64Array;
  incG: Float64Array;
  incW: Float64Array;
  incLogit: Float64Array;
  incTerminal: Int32Array;
  incValid: Int32Array;
  quadStage?: GpiGnQuadStageSpec;
  criticMlp?: GpiGnCriticMlpSpec;
  parseUs?: number;
}
export interface GpiGnProposeOutputs {
  actions: Float64Array;
  scores: Float64Array;
  gains: Float64Array;
  reasons: Int32Array;
  evals: Int32Array;
  rejects: Int32Array;
  telemetry: Int32Array;
}
export type GpiGnBridgeCallback = (
  phase: number,
  ids: Int32Array,
  commands: Float64Array,
  emit: (
    y: Float64Array,
    g: Float64Array,
    term: Int32Array,
    w: Float64Array,
    logit: Float64Array,
    status: Int32Array,
  ) => void,
) => void;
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

  const register = (name: "greedy" | "gn" | "gpiGnPropose", fn: Kernel) => {
    if (!table) throw new Error("WASM_CALLBACK_TABLE_UNAVAILABLE");
    let entry = registry.get(name);
    if (!entry) {
      // One stable indirect-table slot per callback operation, cleared on release.
      const index = table.grow(1);
      const cell: { index: number; fn?: Kernel } = { index };
      const arity = name === "gpiGnPropose" ? 10 : name === "greedy" ? 8 : 6;
      table.set(index, trampoline(arity, (...args) => cell.fn?.(...args) ?? 1));
      entry = cell;
      registry.set(name, cell);
    }
    if (entry.fn !== undefined) throw new Error("WASM_CALLBACK_REENTRY");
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

  function invokeCriticForward(
    n: number,
    d: number,
    critic: GpiGnCriticMlpSpec,
    states: Float64Array,
    outputLengths: readonly [number, number],
    writeOutputs: (w: Float64Array, logit: Float64Array) => void,
    parseUs = 0,
  ): void {
    check();
    if (closed) throw new Error("WASM_EXTRA_CLOSED");
    const fn = ex[names.criticForward];
    if (typeof fn !== "function") throw new Error("WASM_EXTRA_UNAVAILABLE");
    const validateAt = performance.now();
    const layers = critic.widths.length;
    if (
      !Number.isSafeInteger(n) || n < 1 || n > 512 ||
      !Number.isSafeInteger(d) || d < 1 || d > 20 ||
      layers < 2 || layers > 10 ||
      critic.widths[0] !== d || critic.widths[layers - 1] !== 1 ||
      states.length !== n * d ||
      outputLengths[0] !== n || outputLengths[1] !== n ||
      Boolean(critic.stateLo) !== Boolean(critic.stateHi) ||
      (critic.stateLo && critic.stateLo.length !== d) ||
      (critic.stateHi && critic.stateHi.length !== d)
    ) {
      throw new Error("WASM_EXTRA_CRITIC_GEOMETRY");
    }
    let expectedParams = 0;
    for (let i = 0; i < layers; i++) {
      const w = critic.widths[i];
      if (!Number.isSafeInteger(w) || w < 1 || w > 256) throw new Error("WASM_EXTRA_CRITIC_GEOMETRY");
      if (i > 0) expectedParams += (critic.widths[i - 1] + 1) * w;
    }
    if (expectedParams !== critic.params.length || expectedParams > 262_144) {
      throw new Error("WASM_EXTRA_CRITIC_GEOMETRY");
    }
    const validationUsInit = microseconds(validateAt);
    let growEvents = 0;
    let bufRef = ex.memory.buffer;
    const trackGrow = () => {
      if (ex.memory.buffer !== bufRef) {
        growEvents += 1;
        bufRef = ex.memory.buffer;
      }
    };
    const packAt = performance.now();
    const widthsPtr = allocate("critic:widths", layers, true); trackGrow();
    const paramsPtr = allocate("critic:params", expectedParams, false); trackGrow();
    const statesPtr = allocate("critic:states", n * d, false); trackGrow();
    const loPtr = critic.stateLo ? allocate("critic:lo", d, false) : 0; trackGrow();
    const hiPtr = critic.stateHi ? allocate("critic:hi", d, false) : 0; trackGrow();
    const outWPtr = allocate("critic:out_w", n, false); trackGrow();
    const outLPtr = allocate("critic:out_l", n, false); trackGrow();
    const packingUs = microseconds(packAt);

    const copyInAt = performance.now();
    i32(widthsPtr, layers).set(critic.widths);
    f64(paramsPtr, expectedParams).set(critic.params);
    f64(statesPtr, n * d).set(states);
    if (critic.stateLo && critic.stateHi) {
      f64(loPtr, d).set(critic.stateLo);
      f64(hiPtr, d).set(critic.stateHi);
    }
    const jsToWasmBytes = layers * 4 + (expectedParams + n * d + (critic.stateLo ? 2 * d : 0)) * 8;
    const wasmToHostBytes = 2 * n * 8;
    const copyInUs = microseconds(copyInAt);

    const safeParseUs = Number.isFinite(parseUs) && parseUs >= 0 ? Math.round(parseUs) : 0;
    trace.track("criticForward", n, jsToWasmBytes + wasmToHostBytes, () => {
      const kernelAt = performance.now();
      const rc = (fn as Kernel)(
        n, d, layers, widthsPtr, expectedParams, paramsPtr, loPtr, hiPtr, statesPtr, outWPtr, outLPtr,
      );
      const kernelUs = microseconds(kernelAt);
      trackGrow();
      if (rc !== 0) throw new Error(`WASM_EXTRA_criticForward_${rc}`);
      check();
      const valOutAt = performance.now();
      const wView = f64(outWPtr, n);
      const lView = f64(outLPtr, n);
      if (!wView.every(Number.isFinite) || !lView.every(Number.isFinite)) {
        throw new Error("WASM_EXTRA_CRITIC_RESULT");
      }
      const validationUs = validationUsInit + microseconds(valOutAt);
      const copyOutAt = performance.now();
      writeOutputs(wView, lView);
      const copyUs = copyInUs + microseconds(copyOutAt);
      trace.phase("critic_forward", {
        calls: 1,
        rows: n,
        parse_us: safeParseUs,
        packing_us: packingUs,
        copy_us: copyUs,
        kernel_us: kernelUs,
        validation_us: validationUs,
        grow_events: growEvents,
        js_to_wasm_bytes: jsToWasmBytes,
        wasm_to_host_bytes: wasmToHostBytes,
      });
    });
  }

  function invokeGpiGnPropose(
    spec: GpiGnProposeSpec,
    outputLengths: readonly [number, number, number, number, number, number, number],
    callback: GpiGnBridgeCallback,
    writeOutputs: (out: GpiGnProposeOutputs) => void,
  ): void {
    check();
    if (closed) throw new Error("WASM_EXTRA_CLOSED");
    const fn = ex[names.gpiGnPropose];
    if (typeof fn !== "function" || !table) throw new Error("WASM_EXTRA_GPI_GN_UNAVAILABLE");
    const validateAt = performance.now();
    const { n, d, m } = spec;
    if (
      !Number.isSafeInteger(n) || n < 1 || n > 128 ||
      !Number.isSafeInteger(d) || d < 1 || d > 20 ||
      !Number.isSafeInteger(m) || m < 1 || m > 8 ||
      spec.lo.length !== m || spec.hi.length !== m ||
      spec.origins.length !== n * d ||
      spec.incActions.length !== n * m ||
      spec.incY.length !== n * d ||
      spec.incG.length !== n ||
      spec.incW.length !== n ||
      spec.incLogit.length !== n ||
      spec.incTerminal.length !== n ||
      spec.incValid.length !== n ||
      outputLengths[0] !== n * m ||
      outputLengths[1] !== n ||
      outputLengths[2] !== n ||
      outputLengths[3] !== n ||
      outputLengths[4] !== n ||
      outputLengths[5] !== n * 7 ||
      outputLengths[6] !== 8
    ) {
      throw new Error("WASM_EXTRA_GPI_GN_GEOMETRY");
    }
    for (let j = 0; j < m; j++) {
      if (!Number.isFinite(spec.lo[j]) || !Number.isFinite(spec.hi[j]) || spec.lo[j] > spec.hi[j]) {
        throw new Error("WASM_EXTRA_GPI_GN_BOUNDS");
      }
    }
    if (spec.quadStage) {
      const q = spec.quadStage;
      if (
        !Number.isFinite(q.dt) || q.dt <= 0 ||
        !Number.isFinite(q.costFloor) || q.costFloor < 0 ||
        q.lq.length !== d * d || q.lr.length !== m * m ||
        q.xRef.length !== d || q.uRef.length !== m
      ) {
        throw new Error("WASM_EXTRA_GPI_GN_QUAD_GEOMETRY");
      }
    }
    let criticLayers = 0;
    let criticParamCount = 0;
    if (spec.criticMlp) {
      const c = spec.criticMlp;
      criticLayers = c.widths.length;
      if (
        criticLayers < 2 || criticLayers > 10 ||
        c.widths[0] !== d || c.widths[criticLayers - 1] !== 1 ||
        Boolean(c.stateLo) !== Boolean(c.stateHi) ||
        (c.stateLo && c.stateLo.length !== d) ||
        (c.stateHi && c.stateHi.length !== d)
      ) {
        throw new Error("WASM_EXTRA_GPI_GN_CRITIC_GEOMETRY");
      }
      for (let i = 0; i < criticLayers; i++) {
        const w = c.widths[i];
        if (!Number.isSafeInteger(w) || w < 1 || w > 256) throw new Error("WASM_EXTRA_GPI_GN_CRITIC_GEOMETRY");
        if (i > 0) criticParamCount += (c.widths[i - 1] + 1) * w;
      }
      if (criticParamCount !== c.params.length || criticParamCount > 262_144) {
        throw new Error("WASM_EXTRA_GPI_GN_CRITIC_GEOMETRY");
      }
    }
    const validationUsInit = microseconds(validateAt);
    let growEvents = 0;
    let bufRef = ex.memory.buffer;
    const trackGrow = () => {
      if (ex.memory.buffer !== bufRef) {
        growEvents += 1;
        bufRef = ex.memory.buffer;
      }
    };

    const packAt = performance.now();
    const loPtr = allocate("gpign:lo", m, false); trackGrow();
    const hiPtr = allocate("gpign:hi", m, false); trackGrow();
    const origPtr = allocate("gpign:origins", n * d, false); trackGrow();
    const incActPtr = allocate("gpign:inc_act", n * m, false); trackGrow();
    const incYPtr = allocate("gpign:inc_y", n * d, false); trackGrow();
    const incGPtr = allocate("gpign:inc_g", n, false); trackGrow();
    const incWPtr = allocate("gpign:inc_w", n, false); trackGrow();
    const incLPtr = allocate("gpign:inc_l", n, false); trackGrow();
    const incTermPtr = allocate("gpign:inc_term", n, true); trackGrow();
    const incValPtr = allocate("gpign:inc_val", n, true); trackGrow();
    const lqPtr = spec.quadStage ? allocate("gpign:lq", d * d, false) : 0; trackGrow();
    const lrPtr = spec.quadStage ? allocate("gpign:lr", m * m, false) : 0; trackGrow();
    const xrPtr = spec.quadStage ? allocate("gpign:xr", d, false) : 0; trackGrow();
    const urPtr = spec.quadStage ? allocate("gpign:ur", m, false) : 0; trackGrow();
    const cwPtr = spec.criticMlp ? allocate("gpign:cw", criticLayers, true) : 0; trackGrow();
    const cpPtr = spec.criticMlp ? allocate("gpign:cp", criticParamCount, false) : 0; trackGrow();
    const sloPtr = spec.criticMlp?.stateLo ? allocate("gpign:slo", d, false) : 0; trackGrow();
    const shiPtr = spec.criticMlp?.stateHi ? allocate("gpign:shi", d, false) : 0; trackGrow();
    const outActPtr = allocate("gpign:out_act", n * m, false); trackGrow();
    const outScPtr = allocate("gpign:out_sc", n, false); trackGrow();
    const outGnPtr = allocate("gpign:out_gn", n, false); trackGrow();
    const outRsnPtr = allocate("gpign:out_rsn", n, true); trackGrow();
    const outEvPtr = allocate("gpign:out_ev", n, true); trackGrow();
    const outRejPtr = allocate("gpign:out_rej", n * 7, true); trackGrow();
    const outTelPtr = allocate("gpign:out_tel", 8, true); trackGrow();
    const packingUs = microseconds(packAt);

    const copyInAt = performance.now();
    f64(loPtr, m).set(spec.lo);
    f64(hiPtr, m).set(spec.hi);
    f64(origPtr, n * d).set(spec.origins);
    f64(incActPtr, n * m).set(spec.incActions);
    f64(incYPtr, n * d).set(spec.incY);
    f64(incGPtr, n).set(spec.incG);
    f64(incWPtr, n).set(spec.incW);
    f64(incLPtr, n).set(spec.incLogit);
    i32(incTermPtr, n).set(spec.incTerminal);
    i32(incValPtr, n).set(spec.incValid);
    if (spec.quadStage) {
      f64(lqPtr, d * d).set(spec.quadStage.lq);
      f64(lrPtr, m * m).set(spec.quadStage.lr);
      f64(xrPtr, d).set(spec.quadStage.xRef);
      f64(urPtr, m).set(spec.quadStage.uRef);
    }
    if (spec.criticMlp) {
      i32(cwPtr, criticLayers).set(spec.criticMlp.widths);
      f64(cpPtr, criticParamCount).set(spec.criticMlp.params);
      if (spec.criticMlp.stateLo && spec.criticMlp.stateHi) {
        f64(sloPtr, d).set(spec.criticMlp.stateLo);
        f64(shiPtr, d).set(spec.criticMlp.stateHi);
      }
    }
    let jsToWasmBytes =
      (2 * m + 2 * n * d + n * m + 3 * n) * 8 +
      2 * n * 4 +
      (spec.quadStage ? (d * d + m * m + d + m) * 8 : 0) +
      (spec.criticMlp ? criticLayers * 4 + (criticParamCount + (spec.criticMlp.stateLo ? 2 * d : 0)) * 8 : 0);
    let wasmToHostBytes = (n * m + 2 * n) * 8 + (9 * n + 8) * 4;
    let copyUs = microseconds(copyInAt);
    let cbCopyUs = 0;

    let cbError: unknown;
    let cbFailed = false;
    let transitionsCalls = 0;
    let transitionsRows = 0;
    let transitionsUs = 0;
    let cbCopyBytes = 0;
    const cbFn: Kernel = (
      phase, k, idsPtr, cmdsPtr, outYPtr, outGPtr, outTermPtr, outWPtr, outLogitPtr, outStatusPtr,
    ) => {
      try {
        check();
        trackGrow();
        if (k === 0) return 0;
        if (k < 0 || k > n) throw new Error("WASM_CALLBACK_GEOMETRY");
        const cbCopyAt = performance.now();
        const idsCopy = i32(idsPtr, k).slice();
        const cmdsCopy = f64(cmdsPtr, k * m).slice();
        const reqBytes = k * (4 + 8 * m);
        const respBytes = k * ((d + 3) * 8 + 2 * 4);
        cbCopyBytes += reqBytes + respBytes;
        wasmToHostBytes += reqBytes;
        jsToWasmBytes += respBytes;
        const reqCopyUs = microseconds(cbCopyAt);
        copyUs += reqCopyUs;
        cbCopyUs += reqCopyUs;

        const trAt = performance.now();
        let wrote = false;
        let emitCopyUs = 0;
        callback(phase, idsCopy, cmdsCopy, (y, g, term, w, logit, status) => {
          if (
            wrote ||
            y.length !== k * d ||
            g.length !== k ||
            term.length !== k ||
            w.length !== k ||
            logit.length !== k ||
            status.length !== k
          ) {
            throw new Error("WASM_CALLBACK_OUTPUT");
          }
          wrote = true;
          trackGrow();
          const writeAt = performance.now();
          f64(outYPtr, k * d).set(y);
          f64(outGPtr, k).set(g);
          i32(outTermPtr, k).set(term);
          f64(outWPtr, k).set(w);
          f64(outLogitPtr, k).set(logit);
          i32(outStatusPtr, k).set(status);
          emitCopyUs = microseconds(writeAt);
          copyUs += emitCopyUs;
          cbCopyUs += emitCopyUs;
        });
        trackGrow();
        if (!wrote) throw new Error("WASM_CALLBACK_NO_OUTPUT");
        transitionsCalls += 1;
        transitionsRows += k;
        transitionsUs += Math.max(0, microseconds(trAt) - emitCopyUs);
        return 0;
      } catch (error) {
        cbError = error;
        cbFailed = true;
        return 1;
      }
    };

    const safeParseUs =
      spec.parseUs !== undefined && Number.isFinite(spec.parseUs) && spec.parseUs >= 0
        ? Math.round(spec.parseUs)
        : 0;
    trace.track("gpiGnPropose", n, () => jsToWasmBytes + wasmToHostBytes, () => {
      const entry = register("gpiGnPropose", cbFn);
      let rc: number;
      const nativeAt = performance.now();
      try {
        rc = (fn as Kernel)(
          n, d, m,
          loPtr, hiPtr, origPtr, incActPtr, incYPtr, incGPtr, incWPtr, incLPtr, incTermPtr, incValPtr,
          spec.hasLogit ? 1 : 0,
          spec.quadStage ? 1 : 0,
          spec.quadStage ? spec.quadStage.dt : 0.0,
          spec.quadStage ? spec.quadStage.costFloor : 0.0,
          lqPtr, lrPtr, xrPtr, urPtr,
          criticLayers, cwPtr, criticParamCount, cpPtr, sloPtr, shiPtr,
          entry.index,
          outActPtr, outScPtr, outGnPtr, outRsnPtr, outEvPtr, outRejPtr, outTelPtr,
        );
      } finally {
        entry.fn = undefined;
      }
      const totalNativeUs = microseconds(nativeAt);
      trackGrow();
      if (cbFailed) throw cbError;
      if (rc !== 0) throw new Error(`WASM_EXTRA_gpiGnPropose_${rc}`);
      check();

      const valOutAt = performance.now();
      const actions = f64(outActPtr, n * m);
      const scores = f64(outScPtr, n);
      const gains = f64(outGnPtr, n);
      const reasons = i32(outRsnPtr, n);
      const evals = i32(outEvPtr, n);
      const rejects = i32(outRejPtr, n * 7);
      const telemetry = i32(outTelPtr, 8);
      if (!scores.every(Number.isFinite) || !gains.every(Number.isFinite)) {
        throw new Error("WASM_EXTRA_GPI_GN_RESULT");
      }
      for (let r = 0; r < n; r++) {
        if (spec.incValid[r] !== 0) {
          for (let j = 0; j < m; j++) {
            if (!Number.isFinite(actions[r * m + j])) throw new Error("WASM_EXTRA_GPI_GN_RESULT");
          }
        }
      }
      const validationUs = validationUsInit + microseconds(valOutAt);
      const copyOutAt = performance.now();
      writeOutputs({ actions, scores, gains, reasons, evals, rejects, telemetry });
      copyUs += microseconds(copyOutAt);
      const kernelUs = Math.max(0, totalNativeUs - transitionsUs - cbCopyUs);

      // Calibrated counters attributed ONLY after completed native call & output validation.
      trace.phase("gpi_gn", {
        calls: 1,
        rows: n,
        parse_us: safeParseUs,
        packing_us: packingUs,
        copy_us: copyUs,
        kernel_us: kernelUs,
        validation_us: validationUs,
        grow_events: growEvents,
        js_to_wasm_bytes: jsToWasmBytes,
        wasm_to_host_bytes: wasmToHostBytes,
        callback_copy_bytes: cbCopyBytes,
        transitions_calls: transitionsCalls,
        transitions_rows: transitionsRows,
        transitions_us: transitionsUs,
        stencil_batches: telemetry[0],
        stencil_evals: telemetry[1],
        trial_batches: telemetry[2],
        trial_evals: telemetry[3],
        j_logits_rows: telemetry[1],
        solve_damping_rows: telemetry[4],
        decision_trial_rows: telemetry[3],
        decision_accept_rows: telemetry[5],
        native_critic_rows: telemetry[6],
        callback_batches: telemetry[7],
      });
    });
  }

  return {
    residentAvailable, invalidateResident, retireResident, residentCall, invokeResident,
    invokeCriticForward, invokeGpiGnPropose,
    available: (name: MeshlessExtraOperation) =>
      !closed &&
      typeof ex[names[name]] === "function" &&
      (!(name === "greedy" || name === "gn" || name === "gpiGnPropose") || !!table),

    invoke(name: MeshlessExtraOperation, geometry: number[], inputs: Float64Array[], outputLengths: number[], writeOutputs: (arrays: ArrayLike<number>[]) => void, callback?: Callback): number {
      check();
      if (name === "criticForward" || name === "gpiGnPropose") {
        throw new Error("WASM_EXTRA_USE_TYPED_INVOKE");
      }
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
