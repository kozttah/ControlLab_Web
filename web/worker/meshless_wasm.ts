import { type ExpressionGraphIr, type OptimalWasmRuntime, type WasmExecutionOptions } from "./optimal_wasm_runtime.ts";

interface BufferView {
  data: Float64Array;
  offset: number;
  release(): void;
}

interface BufferProxy {
  getBuffer(format: "f64"): BufferView;
}

export function openMeshlessWasmBridge(runtime: OptimalWasmRuntime, options: WasmExecutionOptions) {
  const session = runtime.openMeshlessBatchSession(options);
  return {
    configure(raw: string, d: number, m: number): void {
      const [dyn, cost] = JSON.parse(raw) as [ExpressionGraphIr, ExpressionGraphIr | null];
      session.configure(dyn, cost, d, m);
    },
    run(actor: boolean, dt: number, substeps: number, ...args: BufferProxy[]): void {
      const views: BufferView[] = [];
      try {
        for (const arg of args) views.push(arg.getBuffer("f64"));
        const arrays = views.map(v => v.data.subarray(v.offset));
        const nInputs = actor ? 4 : 6;
        session.run(actor, dt, substeps, arrays.slice(0, nInputs), arrays.slice(nInputs));
      } finally {
        for (const view of views.reverse()) view.release();
      }
    },
    close: session.close,
  };
}

// Constant trusted adapter. No source code is derived from a request or graph.
export const MESHLESS_WASM_PYTHON_ADAPTER = `
def _cl_make_meshless_kernels(bridge):
    import json
    import numpy as np
    from control_lab.core.optimal_rust_contract import validate_expression_graph
    ready = False
    def prepare(dyn, cost, x, u):
        nonlocal ready
        if not ready:
            graphs = [validate_expression_graph(dyn), None if cost is None else validate_expression_graph(cost)]
            bridge.configure(json.dumps(graphs, allow_nan=False), x.shape[1], u.shape[1])
            ready = True
    def flat(a):
        return np.ascontiguousarray(a, dtype=np.float64).reshape(-1)
    def vi(dyn, cost, x, u, *, dt, substeps, x_lo, x_hi, t_lo, t_hi):
        prepare(dyn, cost, x, u)
        n = x.shape[0]
        y, g, ok, term = np.empty_like(x, dtype=np.float64, order="C"), np.empty(n), np.empty(n), np.empty(n)
        bridge.run(False, dt, substeps, flat(x), flat(u), flat(x_lo), flat(x_hi), flat(t_lo), flat(t_hi),
                   y.reshape(-1), g, ok, term)
        return y, g, ok.astype(bool), term.astype(bool)
    def vjp(dyn, cost, x, u, cot_x, cot_g, *, dt, substeps):
        prepare(dyn, cost, x, u)
        n = x.shape[0]
        y, dx, du = (np.empty_like(a, dtype=np.float64, order="C") for a in (x, x, u))
        g, ok = np.empty(n), np.empty(n)
        bridge.run(True, dt, substeps, flat(x), flat(u), flat(cot_x), flat(cot_g),
                   y.reshape(-1), g, dx.reshape(-1), du.reshape(-1), ok)
        return y, g, dx, du, ok.astype(bool)
    return {"vi_fn": vi, "vjp_fn": vjp}
_cl_meshless_kernels = _cl_make_meshless_kernels(_cl_meshless_bridge)
del _cl_make_meshless_kernels
_cl_meshless_kernels
`;
