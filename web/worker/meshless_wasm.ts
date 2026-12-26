import type { ExpressionGraphIr, OptimalWasmRuntime, WasmExecutionOptions } from "./optimal_wasm_runtime.ts";
import type { ActorResidentMetrics, MeshlessExtraOperation, ResidentActorOperation } from "./meshless_extra_wasm.ts";

interface BufferView { data: Float64Array; offset: number; release(): void }
interface BufferProxy { getBuffer(format: "f64"): BufferView }
type BridgeCallback = (op: number, ids: Int32Array, actions: Float64Array, emit: (...rows: BufferProxy[]) => void) => void;

interface I32Proxy { getBuffer(format: "i32"): { data: Int32Array; offset: number; release(): void } }
const count = (metrics: ActorResidentMetrics, key: string, value: number) => {
  metrics[key] = (metrics[key] ?? 0) + value;
};
const us = (at: number) => Math.max(0,Math.round((performance.now()-at)*1000));

// Buffer proxies are borrowed, not copied into a JS-owned array. In
// particular a resident hit does not call getBuffer on widths/parameters.
function actorBorrow<T extends Int32Array | Float64Array, R>(
  get: () => { data: T; offset: number; release(): void },
  type: typeof Int32Array | typeof Float64Array, category: string, metrics: ActorResidentMetrics,
  action: (view: T) => R,
): R {
  const at = performance.now();
  const view = get();
  count(metrics,"borrow_us",us(at));
  try {
    if (!(view.data instanceof type) || !Number.isSafeInteger(view.offset) ||
        view.offset < 0 || view.offset > view.data.length) {
      throw new Error("WASM_EXTRA_RESIDENT_BUFFER");
    }
    const data = view.data.subarray(view.offset) as T;
    count(metrics,`${category}_borrowed_bytes`,data.byteLength);
    count(metrics,`${category}_borrow_calls`,1);
    return action(data);
  } finally {
    const releaseAt = performance.now();
    try { view.release(); }
    finally { count(metrics,"borrow_us",us(releaseAt)); }
  }
}

function actorBorrowAll<R>(args: BufferProxy[], category: string, metrics: ActorResidentMetrics,
    action: (views: Float64Array[]) => R, views: Float64Array[] = []): R {
  if (views.length === args.length) return action(views);
  return actorBorrow(() => args[views.length].getBuffer("f64"),Float64Array,category,metrics,view=>{
    views.push(view);
    try { return actorBorrowAll(args,category,metrics,action,views); }
    finally { views.pop(); }
  });
}

function borrow<T>(args: BufferProxy[], use: (arrays: Float64Array[]) => T): T {
  const views: BufferView[] = [];
  try {
    for (const arg of args) views.push(arg.getBuffer("f64"));
    return use(views.map(v => v.data.subarray(v.offset)));
  } finally {
    for (const view of views.reverse()) view.release();
  }
}

function borrowI32<T>(args: I32Proxy[], use: (arrays: Int32Array[]) => T): T {
  const views: Array<{ data: Int32Array; offset: number; release(): void }> = [];
  try {
    for (const arg of args) views.push(arg.getBuffer("i32"));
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
    actorResidentAvailable: session.extras.residentAvailable,
    invalidateActorResident: session.extras.invalidateResident,
    actorResident(name: ResidentActorOperation, identity: number, generation: number, handle: number,
        geometryRaw: string, nInputs: number, pythonPrepareUs: number, pythonConversionBytes: number,
        widths: I32Proxy, params: BufferProxy, ...args: BufferProxy[]): number {
      if ((name !== "forward" && name !== "networkVjp") || typeof geometryRaw !== "string" ||
          geometryRaw.length > 128) {
        session.extras.invalidateResident();
        throw new Error("WASM_EXTRA_RESIDENT_GEOMETRY");
      }
      let geometry: number[];
      try { geometry = JSON.parse(geometryRaw); }
      catch {
        session.extras.invalidateResident();
        throw new Error("WASM_EXTRA_RESIDENT_GEOMETRY");
      }
      if (!Array.isArray(geometry) || !Number.isSafeInteger(geometry[0]) || geometry[0] < 1 || geometry[0] > 512 ||
          nInputs !== (name === "forward" ? 1 : 2) || args.length !== nInputs + 2 ||
          ![pythonPrepareUs,pythonConversionBytes].every(v=>Number.isSafeInteger(v) && v >= 0)) {
        session.extras.invalidateResident();
        throw new Error("WASM_EXTRA_RESIDENT_GEOMETRY");
      }
      return session.extras.residentCall(name,geometry[0],pythonPrepareUs,pythonConversionBytes,metrics=>{
        try {
          actorBorrowAll(args.slice(0,nInputs),"input",metrics,inputs=>
            actorBorrowAll(args.slice(nInputs),"output",metrics,outputs=>{
              session.extras.invokeResident(name,identity,generation,handle,geometry,inputs,outputs.map(a=>a.length),
                load=>actorBorrow(()=>widths.getBuffer("i32"),Int32Array,"width",metrics,ws=>
                  actorBorrow(()=>params.getBuffer("f64"),Float64Array,"parameter",metrics,p=>load(ws,p))),
                (src,fields)=>{
                  const at=performance.now();
                  try {
                    outputs.forEach((output,i)=>{
                      output.set(src[i]);
                      count(fields,"wasm_to_host_bytes",src[i].byteLength);
                    });
                  } finally { count(fields,"copy_us",us(at)); }
                });
            }));
        } catch (error) {
          // Unknown buffer/proxy exceptions are cache failures, not evidence
          // of native completion. Preserve cancellation/error classification.
          const message=String(error);
          if (message.includes("WASM_EXTRA_") || message.includes("CANCELLED")) throw error;
          throw new Error("WASM_EXTRA_RESIDENT_BUFFER");
        }
      });
    },
    criticForward(
      metaRaw: string,
      widths: I32Proxy,
      params: BufferProxy,
      states: BufferProxy,
      stateLo: BufferProxy | null,
      stateHi: BufferProxy | null,
      outW: BufferProxy,
      outLogit: BufferProxy,
    ): void {
      const parseAt = performance.now();
      let meta: { n: number; d: number };
      try {
        meta = JSON.parse(metaRaw) as { n: number; d: number };
      } catch {
        throw new Error("WASM_EXTRA_CRITIC_GEOMETRY");
      }
      if (!meta || typeof meta !== "object") throw new Error("WASM_EXTRA_CRITIC_GEOMETRY");
      const parseUs = us(parseAt);
      if (Boolean(stateLo) !== Boolean(stateHi)) throw new Error("WASM_EXTRA_CRITIC_GEOMETRY");
      const f64Proxies: BufferProxy[] = [params, states, outW, outLogit];
      if (stateLo && stateHi) f64Proxies.push(stateLo, stateHi);
      session.trace.withStage("critic", () =>
        borrowI32([widths], ([widthsArr]) =>
          borrow(f64Proxies, arrays => {
            const [pArr, xArr, wOut, lOut, loArr, hiArr] = arrays;
            session.extras.invokeCriticForward(
              meta.n,
              meta.d,
              { widths: widthsArr, params: pArr, stateLo: loArr, stateHi: hiArr },
              xArr,
              [wOut.length, lOut.length],
              (wSrc, lSrc) => {
                wOut.set(wSrc);
                lOut.set(lSrc);
              },
              parseUs,
            );
          }),
        ),
      );
    },
    gpiGnPropose(
      metaRaw: string,
      callback: (
        phase: number,
        ids: Int32Array,
        commands: Float64Array,
        emit: (
          y: BufferProxy,
          g: BufferProxy,
          term: I32Proxy,
          w: BufferProxy,
          logit: BufferProxy,
          status: I32Proxy,
        ) => void,
      ) => void,
      f64Inputs: BufferProxy[],
      i32Inputs: I32Proxy[],
      f64Outputs: BufferProxy[],
      i32Outputs: I32Proxy[],
    ): void {
      const parseAt = performance.now();
      let meta: {
        n: number;
        d: number;
        m: number;
        hasLogit: boolean;
        hasQuad: boolean;
        dt?: number;
        costFloor?: number;
        hasCritic: boolean;
        hasCriticBounds: boolean;
      };
      try {
        meta = JSON.parse(metaRaw);
      } catch {
        throw new Error("WASM_EXTRA_GPI_GN_GEOMETRY");
      }
      if (!meta || typeof meta !== "object") throw new Error("WASM_EXTRA_GPI_GN_GEOMETRY");
      const parseUs = us(parseAt);
      const expectedF64In =
        8 + (meta.hasQuad ? 4 : 0) + (meta.hasCritic ? 1 + (meta.hasCriticBounds ? 2 : 0) : 0);
      const expectedI32In = 2 + (meta.hasCritic ? 1 : 0);
      if (
        f64Inputs.length !== expectedF64In ||
        i32Inputs.length !== expectedI32In ||
        f64Outputs.length !== 3 ||
        i32Outputs.length !== 4
      ) {
        throw new Error("WASM_EXTRA_GPI_GN_GEOMETRY");
      }
      session.trace.withStage("critic", () =>
        borrowI32(i32Inputs, i32In =>
          borrowI32(i32Outputs, i32Out =>
            borrow(f64Inputs, inArr =>
              borrow(f64Outputs, outArr => {
                let cursor = 8;
                const quadStage = meta.hasQuad
                  ? {
                      dt: meta.dt ?? 0,
                      costFloor: meta.costFloor ?? 0,
                      lq: inArr[cursor++],
                      lr: inArr[cursor++],
                      xRef: inArr[cursor++],
                      uRef: inArr[cursor++],
                    }
                  : undefined;
                const criticMlp = meta.hasCritic
                  ? {
                      widths: i32In[2],
                      params: inArr[cursor++],
                      stateLo: meta.hasCriticBounds ? inArr[cursor++] : undefined,
                      stateHi: meta.hasCriticBounds ? inArr[cursor++] : undefined,
                    }
                  : undefined;
                session.extras.invokeGpiGnPropose(
                  {
                    n: meta.n,
                    d: meta.d,
                    m: meta.m,
                    hasLogit: Boolean(meta.hasLogit),
                    lo: inArr[0],
                    hi: inArr[1],
                    origins: inArr[2],
                    incActions: inArr[3],
                    incY: inArr[4],
                    incG: inArr[5],
                    incW: inArr[6],
                    incLogit: inArr[7],
                    incTerminal: i32In[0],
                    incValid: i32In[1],
                    quadStage,
                    criticMlp,
                    parseUs,
                  },
                  [
                    outArr[0].length,
                    outArr[1].length,
                    outArr[2].length,
                    i32Out[0].length,
                    i32Out[1].length,
                    i32Out[2].length,
                    i32Out[3].length,
                  ],
                  (phase, ids, cmds, emit) => {
                    callback(phase, ids, cmds, (yP, gP, termP, wP, logitP, statusP) => {
                      borrowI32([termP, statusP], ([tA, sA]) => {
                        borrow([yP, gP, wP, logitP], ([yA, gA, wA, lA]) => {
                          emit(yA, gA, tA, wA, lA, sA);
                        });
                      });
                    });
                  },
                  out => {
                    outArr[0].set(out.actions);
                    outArr[1].set(out.scores);
                    outArr[2].set(out.gains);
                    i32Out[0].set(out.reasons);
                    i32Out[1].set(out.evals);
                    i32Out[2].set(out.rejects);
                    i32Out[3].set(out.telemetry);
                  },
                );
              }),
            ),
          ),
        ),
      );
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
    resident_available = getattr(bridge,"actorResidentAvailable",None)
    if ("network_forward" in result and "network_vjp" in result
            and callable(resident_available) and resident_available()):
        import weakref
        from time import perf_counter_ns
        # One last accepted transport lease per session, not one per network.
        # Weak references prove the *same* immutable snapshot across both
        # callbacks without retaining weights after actor release.
        resident_state = None

        def invalidate():
            nonlocal resident_state
            resident_state = None
            bridge.invalidateActorResident()

        def resident_call(name, identity, generation, widths, params, rows, delta=None, flags=0):
            nonlocal resident_state
            started = perf_counter_ns()
            if (type(identity) is not int or type(generation) is not int or not 0 < identity <= 2**53-1
                    or not 0 < generation <= 2**53-1
                    or not isinstance(widths,np.ndarray) or widths.dtype != np.int32
                    or widths.ndim != 1 or not 2 <= len(widths) <= 10
                    or not widths.flags.c_contiguous or widths.flags.writeable or not isinstance(widths.base,bytes)
                    or not isinstance(params,np.ndarray) or params.dtype != np.float64
                    or params.ndim != 1 or not 2 <= len(params) <= 262144
                    or not params.flags.c_contiguous or params.flags.writeable or not isinstance(params.base,bytes)):
                invalidate()
                raise ValueError("Descritor MLP residente inválido.")
            handle = 0
            same = resident_state is not None and resident_state[:2] == (identity,generation)
            if same:
                if resident_state[2]() is not widths or resident_state[3]() is not params:
                    invalidate()
                    raise ValueError("Identidade da geração MLP residente inválida.")
                handle = resident_state[4]
                if resident_state[5]:
                    # The fixed per-session budget refused this generation.
                    # Keep the previous nonresident copy path unchanged.
                    if name == "forward":
                        return network_forward(widths,params,rows)
                    return network_vjp(widths,params,rows,delta,flags)
            elif resident_state is not None and resident_state[0] == identity and generation < resident_state[1]:
                invalidate()
                raise ValueError("Geração MLP residente antiga.")
            converted_bytes = 0

            def resident_flat(a):
                nonlocal converted_bytes
                flat = np.ascontiguousarray(a,dtype=np.float64)
                if not np.shares_memory(flat,a):
                    converted_bytes += flat.nbytes
                return flat.reshape(-1)

            n = len(rows)
            dims = (n,len(widths),len(params),sum(widths))
            if name == "forward":
                outs = (np.empty((n,sum(widths))), np.empty((n,widths[-1])))
                ins = (resident_flat(rows),)
            else:
                dims = (*dims,flags)
                outs = (np.empty(len(params) if flags & 2 else 0),
                        np.empty((n,widths[0]) if flags & 4 else (0,0)))
                ins = (resident_flat(rows),resident_flat(delta))
            shape = json.dumps([int(v) for v in dims],allow_nan=False)
            targets = tuple(a.reshape(-1) for a in outs)
            try:
                next_handle = bridge.actorResident(name,identity,generation,handle,shape,len(ins),
                    (perf_counter_ns()-started)//1000,converted_bytes,widths,params,*ins,*targets)
            except BaseException as exc:
                invalidate()
                if isinstance(exc,KeyboardInterrupt):
                    raise
                if "CANCELLED" in str(exc):
                    raise CancelledError("Operação Wasm cancelada.") from exc
                if "WASM_EXTRA_RESIDENT_BUDGET" in str(exc):
                    resident_state = (identity,generation,weakref.ref(widths),weakref.ref(params),0,True)
                    if name == "forward":
                        return network_forward(widths,params,rows)
                    return network_vjp(widths,params,rows,delta,flags)
                if "WASM_EXTRA_" in str(exc):
                    raise ValueError(str(exc)) from exc
                raise
            resident_state = (identity,generation,weakref.ref(widths),weakref.ref(params),next_handle,False)
            if name == "forward":
                return outs
            return (outs[0] if flags & 2 else None), (outs[1] if flags & 4 else None)

        def resident_forward(identity,generation,widths,params,inputs):
            try:
                return resident_call("forward",identity,generation,widths,params,inputs)
            except BaseException:
                invalidate()
                raise

        def resident_vjp(identity,generation,widths,params,saved,delta,flags):
            try:
                return resident_call("networkVjp",identity,generation,widths,params,saved,delta,flags)
            except BaseException:
                invalidate()
                raise

        # VI and point refit rebuild a restricted callback map. Attributes
        # on both original closures survive that remapping (MAX08A).
        network_forward._cl_resident = resident_forward
        network_vjp._cl_resident = resident_vjp
    return result
_cl_meshless_kernels = _cl_make_meshless_kernels(_cl_meshless_bridge)
del _cl_make_meshless_kernels
_cl_meshless_kernels
`;
