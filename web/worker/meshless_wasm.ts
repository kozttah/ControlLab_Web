import type { ExpressionGraphIr, OptimalWasmRuntime, WasmExecutionOptions } from "./optimal_wasm_runtime.ts";
import type { MeshlessExtraOperation } from "./meshless_extra_wasm.ts";

interface BufferView { data: Float64Array; offset: number; release(): void }
interface BufferProxy { getBuffer(format: "f64"): BufferView }
type BridgeCallback = (op: number, ids: Int32Array, actions: Float64Array, emit: (...rows: BufferProxy[]) => void) => void;

function borrow<T>(args: BufferProxy[], use: (arrays: Float64Array[]) => T): T {
  const views: BufferView[] = [];
  try {
    for (const arg of args) views.push(arg.getBuffer("f64"));
    return use(views.map(v => v.data.subarray(v.offset)));
  } finally {
    for (const view of views.reverse()) view.release();
  }
}

export function openMeshlessWasmBridge(runtime: OptimalWasmRuntime, options: WasmExecutionOptions, requireActor = true, allowDomain = false) {
  const session = runtime.openMeshlessBatchSession(options, requireActor);
  return {
    configure(raw: string, d: number, m: number): void {
      const [dyn, cost] = JSON.parse(raw) as [ExpressionGraphIr, ExpressionGraphIr | null];
      session.configure(dyn, cost, d, m);
    },
    available(name: MeshlessExtraOperation | "retained" | "domainRetained" | "vjp") {
      if (name === "domainRetained") return allowDomain && session.domainRetainedSupported;
      return name === "retained" ? session.retainedSupported : name === "vjp" ? session.actorSupported : session.extras.available(name);
    },
    run(actor: boolean, dt: number, substeps: number, ...args: BufferProxy[]): void {
      borrow(args, arrays => {
        const nInputs = actor ? 4 : 6;
        const outputEnd = nInputs + (actor ? 5 : 4);
        session.run(actor, dt, substeps, arrays.slice(0,nInputs), arrays.slice(nInputs,outputEnd),
          arrays[outputEnd], arrays[outputEnd+1]);
      });
    },
    runDomain(dt: number, substeps: number, ...args: BufferProxy[]): void {
      if (!allowDomain) throw new Error("WASM_DOMAIN_RETAINED_BATCH_UNAVAILABLE");
      borrow(args, arrays => {
        session.run(false, dt, substeps, arrays.slice(0, 6), arrays.slice(6, 10),
          arrays[10], undefined, true);
      });
    },
    extra(name: MeshlessExtraOperation, callback: BridgeCallback | null, geometry: string, nInputs: number, ...args: BufferProxy[]) {
      const inputs = args.slice(0,nInputs);
      const outputs = args.slice(nInputs);
      const lengths = borrow(outputs, arrays => arrays.map(a=>a.length));
      const invoke = () => borrow(inputs, arrays => session.extras.invoke(name, JSON.parse(geometry), arrays, lengths,
        src => borrow(outputs, current => current.forEach((a,i)=>a.set(src[i]))),
        callback ? (op,ids,actions,emit)=>callback(op,ids,actions,(...rows)=>borrow(rows, v=>emit(...v))) : undefined));
      // Greedy is always called through the teacher's VI targets, even when
      // probing after Adam. Its nested forward, VJP, composition and GN work
      // belong to that teacher; return to the actor after synchronous reentry.
      return name === "greedy" ? session.trace.withStage("critic", invoke) : invoke();
    },
    counts: (stage: "critic" | "actor") => session.trace.counts(stage),
    close: session.close,
  };
}

// Constant trusted adapter. No source code is derived from a request or graph.
export const MESHLESS_WASM_PYTHON_ADAPTER = `
def _cl_make_meshless_kernels(bridge):
    import json
    import numpy as np
    from control_lab.core.optimal_rust_contract import validate_expression_graph
    from control_lab.diagnostics import CancelledError
    ready = False
    def prepare(dyn, cost, x, u):
        nonlocal ready
        if not ready:
            graphs = [validate_expression_graph(dyn), None if cost is None else validate_expression_graph(cost)]
            bridge.configure(json.dumps(graphs, allow_nan=False), x.shape[1], u.shape[1])
            ready = True
    def flat(a):
        return np.ascontiguousarray(a, dtype=np.float64).reshape(-1)
    def vi_forward(dyn, cost, x, u, *, dt, substeps, x_lo, x_hi, t_lo, t_hi, retained=None, domain=False):
        prepare(dyn, cost, x, u)
        n = x.shape[0]
        y, g, ok, term = np.empty_like(x, dtype=np.float64, order="C"), np.empty(n), np.empty(n), np.empty(n)
        extra = () if retained is None else (retained.reshape(-1),)
        args = (dt, substeps, flat(x), flat(u), flat(x_lo), flat(x_hi), flat(t_lo), flat(t_hi),
                y.reshape(-1), g, ok, term, *extra)
        if domain:
            bridge.runDomain(*args)
        else:
            bridge.run(False, *args)
        return y, g, ok.astype(bool), term.astype(bool)
    def vi(dyn, cost, x, u, **kwargs):
        return vi_forward(dyn, cost, x, u, **kwargs)
    def domain_vi(dyn, cost, x, u, **kwargs):
        return vi_forward(dyn, cost, x, u, domain=True, **kwargs)
    def vjp(dyn, cost, x, u, cot_x, cot_g, *, dt, substeps, endpoint=None, retained=None):
        prepare(dyn, cost, x, u)
        n = x.shape[0]
        y, dx, du = (np.empty_like(a, dtype=np.float64, order="C") for a in (x, x, u))
        g, ok = np.empty(n), np.empty(n)
        extra = () if retained is None else (flat(retained), flat(endpoint))
        bridge.run(True, dt, substeps, flat(x), flat(u), flat(cot_x), flat(cot_g),
                   y.reshape(-1), g, dx.reshape(-1), du.reshape(-1), ok, *extra)
        return y, g, dx, du, ok.astype(bool)

    def extra(name, dims, ins, outs, callback=None):
        error = []
        def invoke(op, ids, u, emit):
            try:
                callback(op, ids, u, emit)
            except (Exception, KeyboardInterrupt) as exc:
                error.append(exc)
                raise
        try:
            return bridge.extra(name, invoke if callback is not None else None, json.dumps([int(v) for v in dims]),
                                len(ins), *(flat(a) for a in ins), *(a.reshape(-1) for a in outs))
        except Exception as exc:
            if error:
                raise error[0] from exc
            if "CANCELLED" in str(exc):
                raise CancelledError("Operação Wasm cancelada.") from exc
            if "WASM_EXTRA_" in str(exc):
                raise ValueError(str(exc)) from exc
            raise

    def compose(stage, tail):
        y = tuple(np.empty_like(stage, order="C") for _ in range(3))
        extra("compose", (len(stage),), (stage, tail), y)
        return y

    def greedy(score, gn, cancel, states, lo, hi, nominal, steps, outputs):
        n, d = states.shape
        m = len(lo)
        acts, vals, grads, ok = outputs
        valid = np.empty(n)
        def callback(op, ids, u, emit):
            if cancel is not None and cancel():
                raise CancelledError("Busca VI cancelada.")
            ids = np.asarray(ids.to_py(), dtype=np.intp)
            if not len(ids):
                return
            cmd = np.asarray(u.to_py()).reshape(-1, m)
            if op == 1 and gn is not None:
                emit(flat(gn(states[ids], cmd)))
            elif op == 0:
                r = score(states[ids], cmd)
                emit(*(flat(a) for a in (r.value, r.dx, r.du, r.valid)))
            else:
                raise ValueError("Modo inválido de avaliação da busca.")
        count = extra("greedy", (n,d,m,int(gn is not None)), (lo,hi,nominal,steps), (acts,vals,grads,valid), callback)
        ok[:] = valid != 0
        return count

    def gn(batch, states, incumbents):
        n,m = incumbents.shape
        out = np.empty_like(incumbents, order="C")
        def callback(op, ids, u, emit):
            batch.check()
            ids = np.asarray(ids.to_py(), dtype=np.intp)
            cmd = np.asarray(u.to_py()).reshape(-1,m)
            y,g,ok,_ = batch.hold(states[ids],cmd)
            counts = batch.rust_context["counters"]
            counts["gn_model_batches"] = counts.get("gn_model_batches",0)+1
            counts["gn_model_rows"] = counts.get("gn_model_rows",0)+len(ids)
            w = batch.network.forward(batch.model.normalize_state(y))[0][:,0]
            emit(*(flat(a) for a in (g,np.where(batch.target(y),0.0,w),ok)))
        extra("gn",(n,m),(batch.model.action_lower,batch.model.action_upper,incumbents),(out,),callback)
        return out

    def network_forward(widths, params, inputs):
        n = len(inputs)
        saved, raw = np.empty((n,sum(widths))), np.empty((n,widths[-1]))
        extra("forward",(n,len(widths),len(params),sum(widths)),(widths,params,inputs),(saved,raw))
        return saved, raw

    def network_vjp(widths, params, saved, delta, flags):
        n = len(saved)
        grad = np.empty(len(params) if flags & 2 else 0)
        dx = np.empty((n,widths[0]) if flags & 4 else (0,0))
        extra("networkVjp",(n,len(widths),len(params),sum(widths),flags),(widths,params,saved,delta),(grad,dx))
        return (grad if flags & 2 else None), (dx if flags & 4 else None)

    def trajectory(stage, tail, model_dx, actor_dx, scale):
        dx, factor = np.empty_like(model_dx, order="C"), np.empty(len(stage))
        extra("trajectory",model_dx.shape,(stage,tail,model_dx,actor_dx,scale),(dx,factor))
        return dx,factor
    result = {"vi_fn": vi, "retained_rk4": bridge.available("retained")}
    if bridge.available("vjp"):
        result["vjp_fn"] = vjp
    if bridge.available("domainRetained"):
        result["domain_vi_fn"] = domain_vi
    for key, capability, entry in (
        ("compose_fn","compose",compose), ("greedy_fn","greedy",greedy), ("gn_fn","gn",gn),
        ("network_forward","forward",network_forward), ("network_vjp","networkVjp",network_vjp),
        ("trajectory_adjoint","trajectory",trajectory),
    ):
        if bridge.available(capability):
            result[key] = entry
    return result
_cl_meshless_kernels = _cl_make_meshless_kernels(_cl_meshless_bridge)
del _cl_make_meshless_kernels
_cl_meshless_kernels
`;
