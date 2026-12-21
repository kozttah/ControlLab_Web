import type { ExpressionGraphIr, OptimalWasmRuntime, WasmExecutionOptions } from "./optimal_wasm_runtime.ts";

type ArrayView = Float64Array | Int32Array;
interface ArrayProxy {
  getBuffer(format: "f64" | "i32"): { data: ArrayView; offset: number; release(): void };
}

function borrow<T>(args: ArrayProxy[], formats: ("f64" | "i32")[], work: (views: ArrayView[]) => T): T {
  const views: ReturnType<ArrayProxy["getBuffer"]>[] = [];
  try {
    for (let i = 0; i < formats.length; i++) views.push(args[i].getBuffer(formats[i]));
    return work(views.map(view => view.data.subarray(view.offset)));
  } finally {
    for (const view of views.reverse()) view.release();
  }
}

export function openGridWasmBridge(runtime: OptimalWasmRuntime, options: WasmExecutionOptions) {
  const copies = { transportInputBytes: 0, transportOutputBytes: 0, howardInputBytes: 0, howardOutputBytes: 0 };
  const adaptiveCopies = { advance_input_bytes: 0, advance_output_bytes: 0, howard_warm_starts: 0 };
  const bytes = (views: ArrayView[]) => views.reduce((sum, view) => sum + view.byteLength, 0);
  return {
    // Boundary transfer counts, excluding IR packing, arena temporaries and Python reassembly.
    copyCounts: () => ({ ...copies }),
    adaptiveCopyCounts: () => JSON.stringify({ ...adaptiveCopies,
      howard_input_bytes: copies.howardInputBytes, howard_output_bytes: copies.howardOutputBytes }),
    advance(raw: string, d: number, m: number, dt: number, ...args: ArrayProxy[]): number {
      const [dynIr, costIr] = JSON.parse(raw) as [ExpressionGraphIr, ExpressionGraphIr | null];
      return borrow(args, ["f64","f64","f64","f64","i32","f64","f64"], views => {
        const result = runtime.advanceTransport({
          dynIr, costIr, d, m, dt, xLo: views[0] as Float64Array, xHi: views[1] as Float64Array,
          nodes: views[2] as Float64Array, actions: views[3] as Float64Array,
        }, options);
        views[4].set(result.admissible);
        views[5].set(result.costs);
        views[6].set(result.nextStates);
        adaptiveCopies.advance_input_bytes += bytes(views.slice(0, 4));
        adaptiveCopies.advance_output_bytes += bytes(views.slice(4));
        return result.picardFailures;
      });
    },
    transport(raw: string, d: number, m: number, dt: number, ...args: ArrayProxy[]): number {
      const [dynIr, costIr] = JSON.parse(raw) as [ExpressionGraphIr, ExpressionGraphIr | null];
      return borrow(args, ["i32","f64","f64","f64","f64","i32","f64","i32","f64"], views => {
        const result = runtime.buildUniformTransport({
          dynIr, costIr, d, m, dt, points: views[0] as Int32Array, xLo: views[1] as Float64Array,
          xHi: views[2] as Float64Array, nodes: views[3] as Float64Array, actions: views[4] as Float64Array,
        }, options);
        views[5].set(result.admissible);
        views[6].set(result.costs);
        views[7].set(result.indices);
        views[8].set(result.weights);
        copies.transportInputBytes += bytes(views.slice(0, 5));
        copies.transportOutputBytes += bytes(views.slice(5));
        return result.picardFailures;
      });
    },
    howard(n: number, a: number, k: number, tol: number, maxPi: number, maxVi: number,
      warm: boolean, ...args: ArrayProxy[]): string {
      const formats: ("i32" | "f64")[] = ["i32","f64","i32","f64","i32","f64","f64","f64","i32"];
      const hasDirect = args.length === 10;
      if (hasDirect) formats.push("f64");
      return borrow(args, formats, views => {
        const { values, policy, ...meta } = runtime.solveHoward({
          n, a, k, tol, maxPi, maxVi, targetMask: views[0] as Int32Array, boundaryValues: views[1] as Float64Array,
          admissible: views[2] as Int32Array, costs: views[3] as Float64Array, indices: views[4] as Int32Array,
          weights: views[5] as Float64Array, initialValues: warm ? views[6] as Float64Array : null,
          terminalSuccessors: hasDirect ? views[9] as Float64Array : null,
        }, options);
        views[7].set(values);
        views[8].set(policy);
        copies.howardInputBytes += bytes(views.slice(0, warm ? 7 : 6)) + (hasDirect ? views[9].byteLength : 0);
        copies.howardOutputBytes += bytes(views.slice(7, 9));
        if (warm) adaptiveCopies.howard_warm_starts++;
        return JSON.stringify(meta);
      });
    },
  };
}

// This constant publishes only Worker-owned callbacks; no request data is executed as code.
export const GRID_WASM_PYTHON_ADAPTER = `
def _cl_make_grid_kernels(bridge):
    import json
    import numpy as np
    from control_lab.core.optimal_rust_contract import validate_expression_graph
    from control_lab.diagnostics import CancelledError, ValidationError
    def f(a):
        return np.ascontiguousarray(a, dtype=np.float64).reshape(-1)
    def i(a):
        return np.ascontiguousarray(a, dtype=np.int32).reshape(-1)
    def invoke(fn, *args):
        try:
            return fn(*args)
        except Exception as exc:
            if "CANCELLED" in str(exc):
                raise CancelledError("Solicitação cancelada no núcleo Rust.") from exc
            if "WASM_TRANSPORT_ERROR_-2" in str(exc):
                raise ValidationError("Falha ao avaliar dinâmica ou custo no transporte Rust.") from exc
            raise
    def transport(dyn, cost, *, points, x_lo, x_hi, nodes, actions, dt, lqr=None):
        if lqr is not None:
            raise ValidationError("Esta ponte aceita apenas malha uniforme com alvo em caixa.")
        n, d = nodes.shape
        a, m = actions.shape
        shape = (n, a)
        adm = np.empty(shape, dtype=np.int32)
        costs = np.empty(shape)
        indices = np.empty((*shape, d+1), dtype=np.int32)
        weights = np.empty((*shape, d+1))
        graphs = [validate_expression_graph(dyn), None if cost is None else validate_expression_graph(cost)]
        failures = invoke(bridge.transport, json.dumps(graphs, allow_nan=False), d, m, dt,
            i(points), f(x_lo), f(x_hi), f(nodes), f(actions),
            adm.reshape(-1), costs.reshape(-1), indices.reshape(-1), weights.reshape(-1))
        return dict(admissible=adm.astype(bool), costs=costs, indices=indices, weights=weights,
                    terminal_successors=None, picard_failures=int(failures))
    cached_ir = None
    cached_wire = None
    def advance(dyn, cost, *, x_lo, x_hi, nodes, actions, dt):
        nonlocal cached_ir, cached_wire
        if cached_ir is None or cached_ir[0] is not dyn or cached_ir[1] is not cost:
            graphs = [validate_expression_graph(dyn), None if cost is None else validate_expression_graph(cost)]
            cached_ir = (dyn, cost)
            cached_wire = json.dumps(graphs, allow_nan=False)
        n, d = nodes.shape
        a, m = actions.shape
        adm = np.empty((n, a), dtype=np.int32)
        costs = np.empty((n, a))
        next_states = np.empty((n, a, d))
        failures = invoke(bridge.advance, cached_wire, d, m, dt, f(x_lo), f(x_hi), f(nodes), f(actions),
            adm.reshape(-1), costs.reshape(-1), next_states.reshape(-1))
        return dict(admissible=adm, costs=costs, next_states=next_states, picard_failures=int(failures))
    def copy_counts():
        return json.loads(bridge.adaptiveCopyCounts())
    def howard(tr, *, initial_values, tol, max_pi, max_vi):
        n, a = tr.admissible.shape
        k = tr.indices.shape[-1]
        values = np.empty(n)
        policy = np.empty(n, dtype=np.int32)
        direct = () if tr.terminal_successors is None else (f(tr.terminal_successors),)
        meta = invoke(bridge.howard, n, a, k, tol, max_pi, max_vi, initial_values is not None,
            i(tr.mesh.target_mask), f(tr.boundary_values()), i(tr.admissible), f(tr.costs),
            i(tr.indices), f(tr.weights), f(initial_values if initial_values is not None else [0.]),
            values, policy, *direct)
        return dict(json.loads(meta), values=values, policy=policy)
    return {"transport":transport, "advance":advance, "howard":howard, "copy_counts":copy_counts}
_cl_grid_kernels = _cl_make_grid_kernels(_cl_grid_bridge)
del _cl_make_grid_kernels
_cl_grid_kernels
`;
