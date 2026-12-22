import type { ExpressionGraphIr } from "./optimal_wasm_runtime.ts";

type Vec = Float64Array | Int32Array;
type Kernel = (...args: number[]) => number;
export interface ScientificExports {
  memory: WebAssembly.Memory;
  cl_alloc_f64: Kernel; cl_free_f64(ptr: number, len: number): void;
  cl_alloc_i32: Kernel; cl_free_i32(ptr: number, len: number): void;
  cl_sim_rk4_batch_v1?: Kernel;
  cl_terminal_lqr_batch?: Kernel;
}
interface Buffer {
  getBuffer(format: "f64" | "i32"): { data: Vec; offset: number; release(): void };
}
type Slot = { ptr: number; len: number; int: boolean };

const names = { sim: "cl_sim_rk4_batch_v1", terminal: "cl_terminal_lqr_batch" } as const;

export function openScientificWasmBridge(ex: ScientificExports, check: () => void) {
  const slots = new Map<string, Slot>();
  const trace = { sim: { calls:0,rows:0,ok_rows:0,bytes_in:0,bytes_out:0,ms:0 },
    terminal: { calls:0,rows:0,bytes_in:0,bytes_out:0,ms:0 } };
  let closed = false;
  const free = ({ptr,len,int}: Slot) => (int ? ex.cl_free_i32 : ex.cl_free_f64)(ptr,len);
  const alloc = (key: string, len: number, int: boolean): number => {
    len = Math.max(1,len);
    const old = slots.get(key);
    if (old && old.len >= len && old.int === int) return old.ptr;
    if (old) { slots.delete(key); free(old); }
    const ptr = (int ? ex.cl_alloc_i32 : ex.cl_alloc_f64)(len);
    if (!ptr) throw new Error("WASM_SCIENTIFIC_ALLOCATION");
    slots.set(key,{ptr,len,int});
    return ptr;
  };
  const view = (ptr: number, len: number, int: boolean): Vec =>
    int ? new Int32Array(ex.memory.buffer,ptr,len) : new Float64Array(ex.memory.buffer,ptr,len);
  const write = (key: string, vector: Vec): number => {
    const int = vector instanceof Int32Array;
    const ptr = alloc(key,vector.length,int);
    view(ptr,vector.length,int).set(vector);
    return ptr;
  };
  function run(name: keyof typeof names, dims: number[], lengths: number[], integer: number[],
    nInput: number, proxies: Buffer[], extras: Vec[] = []): void {
    if (closed) throw new Error("WASM_SCIENTIFIC_CLOSED");
    check();
    const fn = ex[names[name]];
    if (typeof fn !== "function") throw new Error("WASM_SCIENTIFIC_UNAVAILABLE");
    if (lengths.length !== proxies.length) throw new Error("WASM_SCIENTIFIC_GEOMETRY");
    const borrowed: ReturnType<Buffer["getBuffer"]>[] = [];
    const began = performance.now();
    try {
      for (let i=0;i<lengths.length;i++) borrowed.push(proxies[i].getBuffer(integer.includes(i) ? "i32" : "f64"));
      const vectors = borrowed.map(b => b.data.subarray(b.offset));
      if (vectors.some((vector,i)=>vector.length!==lengths[i])) throw new Error("WASM_SCIENTIFIC_GEOMETRY");
      const prefix = extras.map((v,i)=>write(name+":ir:"+i,v));
      const ptrs = vectors.map((vector,i)=>i<nInput ? write(name+":"+i,vector)
        : alloc(name+":"+i,vector.length,integer.includes(i)));
      const status = fn(...dims,...prefix,...ptrs);
      if (status !== 0) throw new Error(`WASM_SCIENTIFIC_STATUS_${status}`);
      check();
      // Memory growth can invalidate any prior view. Every output view is fresh.
      for (let i=nInput;i<vectors.length;i++) vectors[i].set(view(ptrs[i], lengths[i],integer.includes(i)));
      const row = trace[name];
      row.calls++; row.rows += dims[3];
      row.bytes_in += [...extras,...vectors.slice(0,nInput)].reduce((v,x)=>v+x.byteLength,0);
      row.bytes_out += vectors.slice(nInput).reduce((v,x)=>v+x.byteLength,0);
      row.ms += performance.now()-began;
      if (name === "sim") for (const code of vectors[vectors.length - 1]) if (code === 0) trace.sim.ok_rows++;
    } finally {
      for (const buf of borrowed.reverse()) buf.release();
    }
  }
  const isCount = (v: number, max: number, min = 1) => Number.isSafeInteger(v) && v >= min && v <= max;
  let graphWire: string | undefined, graphVectors: Vec[] = [], graphNodes = 0, graphD = 0, graphM = 0;
  return {
    available: (name: keyof typeof names) => !closed && typeof ex[names[name]] === "function",
    counts: () => structuredClone(trace),
    sim(wire: string, mode: number, d: number, m: number, rows: number, substeps: number, ...p: Buffer[]) {
      if (!isCount(mode,1,0) || !isCount(d,20) || !isCount(m,20) || !isCount(rows,128) ||
        !isCount(substeps,256) || rows*substeps>1024 || (mode===0 && substeps!==1)) throw new Error("WASM_SCIENTIFIC_GEOMETRY");
      if (wire !== graphWire || graphD !== d || graphM !== m) {
        const graph = JSON.parse(wire) as ExpressionGraphIr;
        const size = graph.nodes.length;
        if (!isCount(size,4096) || graph.symbols.length!==d+m || graph.outputs.length!==d) {
          throw new Error("WASM_SCIENTIFIC_GEOMETRY");
        }
        const vectors = [Int32Array.from(graph.nodes,n=>n.opcode),Int32Array.from(graph.nodes,n=>n.a),
          Int32Array.from(graph.nodes,n=>n.b),Float64Array.from(graph.nodes,n=>n.c),
          Int32Array.from(graph.nodes,n=>Number(n.active)),Int32Array.from(graph.outputs)];
        graphNodes = size; graphVectors = vectors; graphWire = wire; graphD = d; graphM = m;
      }
      run("sim",[mode,d,m,rows,substeps,graphNodes],[2*(d+m),rows*d,rows*m,rows,rows*d,
        mode===0 ? rows*4*d : 0,rows],[6],4,p,graphVectors);
    },
    terminal(d: number,m: number,q: number,rows: number,quadratic: boolean,rho: number,...p: Buffer[]) {
      if (!isCount(d,20)||!isCount(m,8)||!isCount(q,d)||!isCount(rows,65_536)||!Number.isFinite(rho)||rho<=0) {
        throw new Error("WASM_SCIENTIFIC_GEOMETRY");
      }
      run("terminal",[d,m,q,rows,Number(quadratic),rho],[rows*d,d,m,q,q*q,m*q,m,m,4*rows,rows*m,rows*d],[3],8,p);
    },
    close() {
      if (closed) return;
      closed = true;
      for (const slot of slots.values()) free(slot);
      slots.clear();
      graphWire = undefined; graphVectors = [];
    },
  };
}

// Private adapter source, not installed by a public RPC in this work package.
export const SCIENTIFIC_WASM_PYTHON_ADAPTER = `
def _cl_make_scientific(bridge):
    import json
    import numpy as np
    from control_lab.core.optimal_rust_contract import validate_expression_graph
    from control_lab.diagnostics import CancelledError
    def f(a): return np.ascontiguousarray(a, dtype=np.float64).reshape(-1)
    def i(a): return np.ascontiguousarray(a, dtype=np.int32).reshape(-1)
    cached = None
    wire = None
    def invoke(fn, *args):
        try:
            return fn(*args)
        except Exception as error:
            if "CANCELLED" in str(error):
                raise CancelledError("Integração em lote cancelada.") from error
            raise
    def sim_fn(graph, x, u, duration, *, mode, substeps, bounds):
        nonlocal cached, wire
        if cached is not graph:
            wire = json.dumps(validate_expression_graph(graph), allow_nan=False)
            cached = graph
        rows,d = x.shape
        m = u.shape[1]
        y = np.empty((rows,d))
        stage = np.empty((rows,4 if mode == 0 else 0,d))
        status = np.empty(rows, dtype=np.int32)
        stage_buffer = stage.reshape(-1)
        invoke(bridge.sim, wire, mode, d, m, rows, substeps,
               f(bounds), f(x), f(u), f(duration), y.reshape(-1), stage_buffer, status)
        return y,stage,status
    def terminal(states,center,trim,active,p,k,lower,upper,rho,quadratic):
        rows,d = states.shape
        m,q = len(trim),len(active)
        meta, action, gradient = np.empty((rows,4)), np.empty((rows,m)), np.empty((rows,d))
        invoke(bridge.terminal, d,m,q,rows,quadratic,rho,f(states),f(center),f(trim),i(active),
            f(p),f(k),f(lower),f(upper),meta.reshape(-1),action.reshape(-1),gradient.reshape(-1))
        return meta,action,gradient
    result = {}
    if bridge.available("sim"):
        result["sim_kernels"] = {"sim_fn": sim_fn, "counters": {}}
    if bridge.available("terminal"):
        result["terminal_kernel"] = terminal
    return result
_cl_scientific_kernels = _cl_make_scientific(_cl_scientific_bridge)
del _cl_make_scientific
_cl_scientific_kernels
`;

/** Explicit trusted groups for the later routing package. Nothing calls this from public RPC. */
export const STAGE_KERNELS_PYTHON_ADAPTER = `
def _cl_group_stage_kernels(meshless, scientific):
    groups = dict(scientific)
    def has(*names):
        return all(callable(meshless.get(key)) for key in names)
    if has("vi_fn", "network_forward", "network_vjp"):
        groups["rust_gpi_kernels"] = dict(meshless)
        if has("vjp_fn") and meshless.get("retained_rk4") is True:
            groups["rust_direct_gpi_kernels"] = dict(meshless)
    if has("vi_fn", "vjp_fn"):
        vi = dict(meshless)
        if has("network_forward", "network_vjp"):
            vi["score_rollout_batches"] = True
        groups["rust_kernels"] = vi
    return groups
_cl_stage_kernels = _cl_group_stage_kernels(_cl_meshless_kernels, _cl_scientific_kernels)
del _cl_group_stage_kernels
_cl_stage_kernels
`;


// A versioned private composition of already validated v1 Wasm kernels. The
// caller must provide the opened, task-scoped bridges of the actual runtime;
// caller intent alone (or a wire field) never establishes this capability.
export function pointCRefitCapability(
  meshless: { available(name: "retained" | "domainRetained" | "vjp" | "forward" | "networkVjp"): boolean } | undefined,
  scientific: { available(name: "terminal"): boolean } | undefined,
): 1 | undefined {
  if (meshless?.available("retained") && meshless.available("domainRetained") &&
      meshless.available("vjp") && meshless.available("forward") &&
      meshless.available("networkVjp") && scientific?.available("terminal")) return 1;
  return undefined;
}


// D's private v1 refit uses the same mandatory live composition as C.
// The optional trajectory-adjoint fusion is advertised separately by
// meshless_wasm; absence leaves the split physical/actor VJP route available.
export function pointDRefitCapability(...bridges: Parameters<typeof pointCRefitCapability>): 1 | undefined {
  return pointCRefitCapability(...bridges) === 1 ? 1 : undefined;
}


// E's score-function estimator uses the domain-retained evaluator, native
// terminal classification and the v1 MLP VJP (including raw pre-tanh flag 3).
// Retained VJP is still needed by the frozen critic's greedy teacher and by
// the combined R+B+C+D+E route. Fusion is optional, not an E capability.
export function pointERefitCapability(...bridges: Parameters<typeof pointCRefitCapability>): 1 | undefined {
  return pointCRefitCapability(...bridges) === 1 ? 1 : undefined;
}


// Joint VI/actor composition has its own private version. It requires the
// same already opened domain/retained/MLP/terminal bridges, irrespective
// of the replay selector. No raw DTO field can supply this capability.
export function pointJointViCapability(...bridges: Parameters<typeof pointCRefitCapability>): 1 | undefined {
  return pointCRefitCapability(...bridges) === 1 ? 1 : undefined;
}

// Call from the Worker only after identifying explicit point VI TRAIN.
// PREPARE never requests native joint/refit execution. A missing phase with
// existing signed weights is the historical external refit spelling.
export function pointViTrainIntent(payload: Record<string, unknown>): "critic" | "joint" | "refit" | undefined {
  const hasPhase = Object.hasOwn(payload, "phase");
  const hasWeights = Object.hasOwn(payload, "weights");
  if (!hasPhase) return hasWeights ? "refit" : "joint";
  if (payload.phase === "critic" && !hasWeights) return "critic";
  if (payload.phase === "actor" && hasWeights) return "refit";
  return undefined;
}
