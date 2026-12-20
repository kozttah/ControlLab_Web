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

function trampoline(arity: number, fn: Kernel): CallableFunction {
  const section = (id: number, bytes: number[]) => [id, bytes.length, ...bytes];
  const module = new WebAssembly.Module(Uint8Array.from([0,97,115,109,1,0,0,0,
    ...section(1,[1,0x60,arity,...Array<number>(arity).fill(0x7f),1,0x7f]),
    ...section(2,[1,1,109,1,102,0,0]), ...section(7,[1,1,102,0,0]),
  ]));
  return new WebAssembly.Instance(module, { m: { f: fn } }).exports.f as CallableFunction;
}

export function openMeshlessExtras(ex: Exports, check: () => void, trace: MeshlessTrace) {
  const slots = new Map<string, Slot>();
  const table = ex.__indirect_function_table;
  const registry = (table && tableSlots.get(table)) ?? new Map<MeshlessExtraOperation, CallbackSlot>();
  if (table) tableSlots.set(table, registry);
  const allocate = (key: string, n: number, int = false): number => {
    n = Math.max(1, n);
    if (!Number.isSafeInteger(n) || n > 4_194_304) throw new Error("WASM_EXTRA_RESOURCE_LIMIT");
    const old = slots.get(key);
    if (old && old.length >= n && old.int === int) return old.ptr;
    if (old) {
      (old.int ? ex.cl_free_i32 : ex.cl_free_f64)(old.ptr, old.length);
      slots.delete(key);
    }
    const ptr = (int ? ex.cl_alloc_i32 : ex.cl_alloc_f64)(n);
    slots.set(key, { ptr, length: n, int });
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

  return {
    available: (name: MeshlessExtraOperation) =>
      typeof ex[names[name]] === "function" && (!(name === "greedy" || name === "gn") || !!table),

    invoke(name: MeshlessExtraOperation, geometry: number[], inputs: Float64Array[], outputLengths: number[], writeOutputs: (arrays: ArrayLike<number>[]) => void, callback?: Callback): number {
      check();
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
      for (const slot of slots.values()) (slot.int ? ex.cl_free_i32 : ex.cl_free_f64)(slot.ptr,slot.length);
      slots.clear();
      for (const v of registry.values()) v.fn = undefined;
    },
  };
}
