/** Worker transport checks. Test double is not scientific or Wasm parity evidence. */
import assert from "node:assert/strict";
import test from "node:test";
import {
  OPTIMAL_CONTROL_OPERATIONS as OPS, MESHLESS_OPERATIONS as MESH, type MeshlessNetworkArchitectureDto,
  type MeshlessProgressEvent, parseOptimalControlProgress, type OptimalControlProblemDto,
  type OptimalControlProgressEvent, type RpcRequest, type RpcResponse,
} from "../../../web/bridge/protocol.ts";
import { PyodideEngineClient } from "../../../web/bridge/pyodide_client.ts";
import { InMemoryIDBFactory } from "../../../web/storage/indexeddb_store.ts";
import { createMessageChannelWorkerTransport, type PyodideLoaderFn } from "../../../web/worker/pyodide_worker.ts";
import type { PyProxyLike } from "../../../web/worker/pyproxy_guard.ts";
import { adaptiveDeadlineCheck } from "../../../web/bridge/optimal_deadline.ts";

const project = "optimal-worker-unit";
const problem: OptimalControlProblemDto = {
  states: [{name:"x",lower:-1,upper:1}], actions: [{name:"u",lower:-1,upper:1}],
  dynamics: ["u"], target:{lower:[0],upper:[0]}, dt:.125,
  grid:{points:[17],action_points:[2]},
};
const report = {kind:"policy", level:0, iteration:1, value_iterations:2, value_span:0,
  mean_value:.25, elapsed_seconds:.12, fixed_residual:0, bellman_residual:0,
  saturated_fraction:0, changed_actions:0};
let serial = 0;

function request(operation: string, payload: Record<string, unknown>, revision=1): RpcRequest {
  return {api_version:"1.0", request_id:`optimal-test-${++serial}`, project_id:project,
    project_revision:revision, operation, payload, options:{}, timeout_policy:{hard_timeout_ms:5000}};
}

function fakeWorker() {
  let runtimes = 0;
  let delay = false;
  let proxyReleases = 0;
  const dispatched: RpcRequest[] = [];
  const loader: PyodideLoaderFn = async () => {
    const token = (++runtimes).toString(16).padStart(48,"a");
    const output = (doc: RpcRequest, data: Record<string, unknown>): RpcResponse => ({
      api_version:"1.0",request_id:doc.request_id,project_id:doc.project_id,
      project_revision:doc.project_revision,status:"success",result:data,
      assumptions:{},diagnostics:{},provenance:{algorithm:doc.operation,lib_versions:{test:"fixture"}},
      warnings:[],error:null,
    });
    const normal = (proxy: PyProxyLike) => {
      const {request: doc} = proxy.toJs?.() as {request: RpcRequest};
      return output(doc, doc.operation === "core.capabilities" ? { supported_operations: ["core.capabilities", ...Object.values(OPS), ...Object.values(MESH)] } : {});
    };
    return {
      pyodide: {
        runPythonAsync: async () => undefined,
        toPy: (value:unknown) => ({toJs:()=>value,destroy:()=>{proxyReleases++;}}),
        pyimport: () => ({
          dispatch: Object.assign(normal, { destroy:()=>{proxyReleases++;}, callKwargs: (
            proxy:PyProxyLike, kwargs:Record<string,unknown>,
          ) => {
            const {request:doc} = proxy.toJs?.() as {request:RpcRequest};
            assert.equal(typeof kwargs.cancel_check,"function");
            dispatched.push(structuredClone(doc));
            if (doc.operation === OPS.solve) {
              const send = kwargs.progress as (event: unknown) => void;
              send({...report, mean_value:Infinity});
              send({toJs:() => ({...report, untrusted:"must not escape"})});
              if (delay) return new Promise<RpcResponse>(()=>{ /* simulated busy Worker */ });
              if (kwargs.grid_deadline_check) {
                const deadlineCheck = kwargs.grid_deadline_check as () => boolean;
                const cancelCheck = kwargs.cancel_check as () => boolean;
                assert.equal(cancelCheck(), false);
                const end = performance.now() + 500;
                while (!deadlineCheck() && performance.now() < end) { /* simulated Python checkpoints */ }
                assert.equal(deadlineCheck(), true);
                assert.equal(cancelCheck(), false);
                return {...output(doc,{status:"partial",policy_status:"converged",adaptive_status:"resource_limit",adaptive_resource_reason:"adaptive_deadline",stop_reason:"resource_limit",solution_token:token}),status:"inconclusive"};
              }
              return output(doc,{status:"converged",policy_status:"converged",solution_token:token});
            }
            if (doc.operation === MESH.train || doc.operation === MESH.diagnose) {
              const send=kwargs.progress as (event: unknown) => void;
              send({kind:"meshless_train", completed:4, total:2});
              if (doc.operation === MESH.train) send({kind:"meshless_train",completed:1,total:1});
              if (doc.payload.phase === "critic" && doc.operation === MESH.train) {
                if (delay) return new Promise<RpcResponse>(()=>{ /* simulated busy Worker */ });
                return output(doc,{critic_snapshot:{critic_config_hash:"a".repeat(64),critic_weights_hash:"b".repeat(64),
                  critic:{weights:[[0.5]],biases:[[0]]}}});
              }
              send({kind:"meshless_diagnose",completed:1,total:1,untrusted:"drop"});
              if (delay) return new Promise<RpcResponse>(()=>{ /* simulated busy Worker */ });
              return output(doc,{weights:doc.payload.weights ?? [1,2], diagnostic:{status:"completed"}});
            }
            return output(doc,{stop_reason:"fixture_only"});
          }}),
        }),
      },
      libVersions:{test:"fixture"}, downloadMs:0, initMs:0, importMs:0,
    };
  };
  const client = new PyodideEngineClient({
    workerFactory:()=>createMessageChannelWorkerTransport({pyodideLoader:loader}),
    storeOptions:{dbName:`optimal-test-${++serial}`,idbFactory:new InMemoryIDBFactory()},
  });
  return {client,setDelay:(value:boolean)=>{delay=value;},released:()=>proxyReleases,dispatched};
}

test("optimal progress whitelists numeric fields and bounds without forwarding supplied extra keys", () => {
  assert.deepEqual(parseOptimalControlProgress({...report,unknown:{any:"value"}}),report);
  for (const update of [{value_span:1.1},{iteration:0},{level:-1},{level:1.5},{elapsed_seconds:Infinity},{changed_actions:100_001}]) {
    assert.equal(parseOptimalControlProgress({...report,...update}),undefined);
  }
  assert.deepEqual(parseOptimalControlProgress({...report, level:9}), {...report, level:9});
  assert.equal(parseOptimalControlProgress({kind:"adaptive",level:12,nodes:9,cells:8,
    sampled_defect:null,mean_value:.5,elapsed_seconds:.25})?.level, 12);
  assert.deepEqual(parseOptimalControlProgress({kind:"adaptive",level:0,nodes:9,cells:8,
    sampled_defect:null,mean_value:.5,elapsed_seconds:.25}),{kind:"adaptive",level:0,nodes:9,
    cells:8,sampled_defect:null,mean_value:.5,elapsed_seconds:.25});
});

test("optimal lease and callbacks are request-scoped, not persisted, and invalid after import", async () => {
  const f=fakeWorker();
  const events:OptimalControlProgressEvent[]=[];
  try {
    const stop=f.client.subscribeOptimalControlProgress(event=>events.push(event));
    const s=request(OPS.solve,{problem});
    const solved=await f.client.execute(s);
    assert.equal(solved.status,"success");
    assert.deepEqual(events,[{request_id:s.request_id,progress:report}]);
    const token=solved.result!.solution_token;
    assert.equal(typeof token,"string");
    assert.ok(f.released()>=2);
    assert.equal((await f.client.getWorkerStats()).pyproxy.activeProxies,0);
    const step=()=>request(OPS.rollout,{problem,solution_token:token,initial_state:[.5],horizon:.25});
    assert.equal((await f.client.execute(step())).status,"success");
    await f.client.execute(request("io.import_ctrlab",{bytes_base64:"test"}),{commitOnSuccess:false});
    const invalid=await f.client.execute(step());
    assert.equal(invalid.error?.code,"VALIDATION_ERROR");
    assert.equal(invalid.error?.parameters?.requires_recalculation,true);
    stop();
  } finally { f.client.dispose(); }
});

test("without SAB optimal cancel restarts Worker, suppresses old run, then solves again", async () => {
  const f=fakeWorker();
  const events:OptimalControlProgressEvent[]=[];
  try {
    await f.client.init();
    const before=(await f.client.getWorkerStats()).worker_id;
    const confirmed=await f.client.execute(request(OPS.solve,{problem}));
    const token=confirmed.result!.solution_token;
    f.setDelay(true);
    const req=request(OPS.solve,{problem});
    let signal!:()=>void;
    const started=new Promise<void>(resolve=>{signal=resolve;});
    f.client.subscribeOptimalControlProgress(event=>{events.push(event); if(event.request_id===req.request_id) signal();});
    const pending=f.client.execute(req);
    await started;
    assert.equal(await f.client.cancel(req.request_id),true);
    assert.equal((await pending).error?.code,"CANCELLED");
    assert.notEqual((await f.client.getWorkerStats()).worker_id,before);
    f.setDelay(false);
    const expired=await f.client.execute(request(OPS.rollout,{problem,solution_token:token,initial_state:[.5],horizon:.25}));
    assert.equal(expired.error?.code,"VALIDATION_ERROR");
    assert.equal((await f.client.execute(request(OPS.solve,{problem}))).status,"success");
    assert.equal(events.filter(e=>e.request_id===req.request_id).length,1);
  } finally { f.client.dispose(); }
});

test("adaptive soft deadline includes transit and does not extend local/hard budget", () => {
  const p = {...problem,grid:{...problem.grid,kind:"adaptive"}};
  const req = request(OPS.solve,{problem:p});
  req.timeout_policy = {hard_timeout_ms:120_000,soft_timeout_ms:105_000};
  let now = 20_000;
  const check = adaptiveDeadlineCheck(req,req.payload,20_000,1_105_000,()=>now,1_000_000)!;
  assert.equal(check(),false);
  now=105_000;
  assert.equal(check(),true);
  now=125_000;
  assert.equal(adaptiveDeadlineCheck(req,req.payload,20_000,9_999_999,()=>now,1_000_000)!(),true);
  assert.equal(adaptiveDeadlineCheck(req,{problem},20_000,1_105_000,()=>now,1_000_000),undefined);
  req.timeout_policy.soft_timeout_ms=120_000;
  assert.equal(adaptiveDeadlineCheck(req,req.payload,20_000,1_105_000,()=>now,1_000_000),undefined);
});

test("adaptive soft deadline returns partial token through Worker before hard timeout, without user cancellation", async () => {
  const f=fakeWorker();
  try {
    await f.client.init();
    const before=(await f.client.getWorkerStats()).worker_id;
    const p={...problem,grid:{...problem.grid,kind:"adaptive"},options:{max_refinements:null}};
    const req=request(OPS.solve,{problem:p});
    req.timeout_policy={hard_timeout_ms:5000,soft_timeout_ms:25};
    const solved=await f.client.execute(req);
    assert.equal(solved.status,"inconclusive");
    assert.equal(solved.result?.adaptive_status,"resource_limit");
    assert.equal(solved.result?.adaptive_resource_reason,"adaptive_deadline");
    assert.equal(solved.result?.stop_reason,"resource_limit");
    assert.equal(solved.result?.status,"partial");
    assert.equal(solved.result?.policy_status,"converged");
    assert.equal(solved.error,null);
    const token=solved.result?.solution_token;
    assert.equal(typeof token,"string");
    assert.equal((await f.client.getWorkerStats()).worker_id,before);
    assert.equal((await f.client.execute(request(OPS.rollout,{problem:p,solution_token:token,initial_state:[.5],horizon:.25}))).status,"success");
  } finally { f.client.dispose(); }
});

test("optimal no-SAB hard timeout remains RESOURCE_LIMIT, not caller cancellation", async () => {
  const f=fakeWorker();
  try {
    await f.client.init();
    f.setDelay(true);
    const req=request(OPS.solve,{problem});
    req.timeout_policy.hard_timeout_ms=75;
    const expired=await f.client.execute(req);
    assert.equal(expired.error?.code,"RESOURCE_LIMIT");
    assert.equal(expired.error?.parameters?.hard_timeout_ms,75);
    f.setDelay(false);
    assert.equal((await f.client.execute(request(OPS.solve,{problem}))).status,"success");
  } finally { f.client.dispose(); }
});


test("meshless emits training and mandatory diagnostics separately, cancels and reuses serializable weights", async () => {
  const f=fakeWorker();
  const problem={states:Array.from({length:6},(_,i)=>({name:`x${i}`}))};
  const events:MeshlessProgressEvent[]=[];
  try {
    f.client.subscribeMeshlessProgress(event=>events.push(event));
    const trained=await f.client.execute(request(MESH.train,{problem}));
    assert.equal(trained.status,"success");
    assert.deepEqual(events.map(e=>e.progress),[
      {kind:"meshless_train",completed:1,total:1},
      {kind:"meshless_diagnose",completed:1,total:1},
    ]);
    const invalid=await f.client.execute(request(MESH.prepare,{problem:{states:Array(21).fill("x")}}));
    assert.equal(invalid.error?.code,"VALIDATION_ERROR");
    const persisted=JSON.parse(JSON.stringify(trained.result!.weights));
    f.setDelay(true);
    const req=request(MESH.diagnose,{problem,weights:persisted});
    const started=new Promise<void>(resolve=>{
      f.client.subscribeMeshlessProgress(event=>{if(event.request_id===req.request_id) resolve();});
    });
    const pending=f.client.execute(req);
    await started;
    assert.equal(await f.client.cancel(req.request_id,{forceTerminate:true}),true);
    assert.equal((await pending).error?.code,"CANCELLED");
    f.setDelay(false);
    const restored=await f.client.execute(request(MESH.diagnose,{problem,weights:persisted}));
    assert.equal(restored.status,"success");
    assert.deepEqual(restored.result!.weights,persisted);
  } finally {f.client.dispose();}
});


test("meshless preserves independent architectures from prepare to restored diagnose", async () => {
  const f = fakeWorker();
  const custom = {
    states: Array.from({ length: 6 }, (_, i) => ({ name: `x${i}` })),
    actor_hidden_layers: [1, 128],
    critic_hidden_layers: [16, 8, 4],
  } satisfies MeshlessNetworkArchitectureDto & { states: unknown[] };
  try {
    const prepared = await f.client.execute(request(MESH.prepare, { problem: custom }));
    assert.equal(prepared.status, "success");
    const trained = await f.client.execute(request(MESH.train, { problem: custom }));
    assert.equal(trained.status, "success");
    const payload = JSON.parse(JSON.stringify({ problem: custom, weights: trained.result!.weights }));
    const diagnosed = await f.client.execute(request(MESH.diagnose, payload));
    assert.equal(diagnosed.status, "success");
    assert.deepEqual(f.dispatched.filter(row => Object.values(MESH).includes(row.operation as typeof MESH[keyof typeof MESH]))
      .map(row => [row.operation, row.payload.problem]), [
        [MESH.prepare, custom], [MESH.train, custom], [MESH.diagnose, custom],
    ]);
    assert.deepEqual(diagnosed.result?.weights, trained.result?.weights);
    const legacy = { states: custom.states };
    assert.equal((await f.client.execute(request(MESH.prepare, { problem: legacy }))).status, "success");
    assert.deepEqual(f.dispatched.at(-1)?.payload.problem, legacy);
  } finally {
    f.client.dispose();
  }
});

test("meshless rejects supplied invalid architecture before invoking Python", async () => {
  const f = fakeWorker();
  const states = Array.from({ length: 6 }, (_, i) => ({ name: `x${i}` }));
  try {
    for (const field of ["actor_hidden_layers", "critic_hidden_layers"]) {
      for (const invalid of [null, "32", [], [0], [-1], [129], [1.5], ["2"], [true], [2, 2, 2, 2]]) {
        const input = request(MESH.train, { problem: { states, [field]: invalid } });
        const response = await f.client.execute(input);
        assert.equal(response.error?.code, "VALIDATION_ERROR", JSON.stringify(invalid));
        assert.equal(response.error?.parameters?.field, field);
        assert.ok(!f.dispatched.some(row => row.request_id === input.request_id));
      }
    }
  } finally {
    f.client.dispose();
  }
});

test("meshless forwards battery action selection and retains legacy defaults", async () => {
  const f = fakeWorker();
  const states = Array.from({ length: 6 }, (_, i) => ({ name: `x${i}` }));
  const actions = Array.from({ length: 4 }, (_, i) => ({ name: `u${i}` }));
  try {
    for (const battery of [undefined, { action_selection: "actor", action_points: 5 },
      { action_selection: "enumeration" }, { action_selection: "enumeration", action_points: 3 }]) {
      const problem = { states, actions, ...(battery ? { test_battery: battery } : {}) };
      for (const operation of Object.values(MESH)) {
        const input = request(operation, { problem });
        assert.equal((await f.client.execute(input)).status, "success");
        assert.deepEqual(f.dispatched.find(row => row.request_id === input.request_id)?.payload.problem, problem);
      }
    }
  } finally {
    f.client.dispose();
  }
});

test("meshless refuses invalid battery fields and joint enumeration above 81 before Python", async () => {
  const f = fakeWorker();
  const states = Array.from({ length: 6 }, (_, i) => ({ name: `x${i}` }));
  const actions = Array.from({ length: 3 }, (_, i) => ({ name: `u${i}` }));
  try {
    for (const [field, samples] of [
      ["action_selection", [null, "grid", true]],
      ["action_points", [null, "3", 1, 4, 5.1]],
    ] as const) {
      for (const invalid of samples) {
        const input = request(MESH.prepare, { problem: { states, actions, test_battery: { [field]: invalid } } });
        const response = await f.client.execute(input);
        assert.equal(response.error?.code, "VALIDATION_ERROR");
        assert.equal(response.error?.parameters?.field, `test_battery.${field}`);
        assert.ok(!f.dispatched.some(row => row.request_id === input.request_id));
      }
    }
    for (const operation of Object.values(MESH)) {
      const input = request(operation, { problem: { states, actions, test_battery: {
        action_selection: "enumeration", action_points: 5,
      } } });
      const response = await f.client.execute(input);
      assert.equal(response.error?.code, "RESOURCE_LIMIT");
      assert.equal(response.error?.parameters?.joint_actions, 125);
      assert.equal(response.error?.parameters?.max_joint_actions, 81);
      assert.ok(!f.dispatched.some(row => row.request_id === input.request_id));
    }
  } finally {
    f.client.dispose();
  }
});

test("point-LQR configuration traverses grid solve/rollout and meshless prepare/diagnose unchanged", async () => {
  const f = fakeWorker();
  const target = { kind: "point_lqr", point: [0], terminal_value: "quadratic", use_local_lqr: false };
  const grid = { ...problem, target };
  const meshless = {
    states: Array.from({ length: 6 }, (_, i) => ({ name: `x${i}` })),
    target: { ...target, point: Array(6).fill(0), constant_references: ["x5"] },
  };
  try {
    const solved = await f.client.execute(request(OPS.solve, { problem: grid }));
    const token = solved.result?.solution_token;
    assert.equal(solved.status, "success");
    assert.equal(typeof token, "string");
    const rollout = await f.client.execute(request(OPS.rollout, {
      problem: grid, solution_token: token, initial_state: [0.5], horizon: 1,
    }));
    assert.equal(rollout.status, "success");
    const restored = JSON.parse(JSON.stringify(meshless));
    for (const operation of Object.values(MESH)) {
      const input = request(operation, { problem: restored });
      assert.equal((await f.client.execute(input)).status, "success");
      assert.deepEqual(f.dispatched.find(row => row.request_id === input.request_id)?.payload.problem, meshless);
    }
    assert.deepEqual(f.dispatched.filter(row => row.operation === OPS.solve || row.operation === OPS.rollout)
      .map(row => row.payload.problem), [grid, grid]);
  } finally {
    f.client.dispose();
  }
});

test("point-LQR preflight bounds supplied shape and does not pass invalid requests to Python", async () => {
  const f = fakeWorker();
  try {
    for (const [field, values] of [
      ["point", [null, [], ["0"], [0, 0]]],
      ["constant_references", [null, [0], ["x", "other"]]],
      ["terminal_value", [null, "arbitrary"]],
      ["use_local_lqr", [null, 1, "true"]],
    ] as const) {
      for (const value of values) {
        const input = request(OPS.prepare, { problem: { ...problem, target: {
          kind: "point_lqr", point: [0], [field]: value,
        } } });
        const response = await f.client.execute(input);
        assert.equal(response.error?.code, "VALIDATION_ERROR");
        assert.equal(response.error?.parameters?.field, `target.${field}`);
        assert.ok(!f.dispatched.some(row => row.request_id === input.request_id));
      }
    }
  } finally {
    f.client.dispose();
  }
});

test("direct GPI keeps training controls stable on prepare, train and diagnostic replay", async () => {
  const f = fakeWorker();
  const states = Array.from({ length: 6 }, (_, i) => ({ name: `x${i}` }));
  const actions = Array.from({ length: 8 }, (_, i) => ({ name: `u${i}` }));
  const problem = {
    states, actions, training_method: "direct_gpi", training: { updates: 40, block_size: 5, warmup: 0 },
    test_battery: { action_selection: "actor" }, use_gauss_newton: false,
  };
  try {
    const events: MeshlessProgressEvent[] = [];
    f.client.subscribeMeshlessProgress(event => events.push(event));
    let weights: unknown;
    for (const operation of Object.values(MESH)) {
      const input = request(operation, JSON.parse(JSON.stringify({ problem, weights })));
      const result = await f.client.execute(input);
      assert.equal(result.status, "success");
      assert.deepEqual(f.dispatched.find(row => row.request_id === input.request_id)?.payload.problem, problem);
      if (operation === MESH.train) weights = result.result?.weights;
      if (operation === MESH.diagnose) assert.deepEqual(result.result?.weights, weights);
    }
    assert.deepEqual(events.map(row => row.progress.kind),
      ["meshless_train", "meshless_diagnose", "meshless_diagnose"]);
    f.setDelay(true);
    const input = request(MESH.train, { problem });
    const started = new Promise<void>(resolve => {
      f.client.subscribeMeshlessProgress(row => { if (row.request_id === input.request_id) resolve(); });
    });
    const pending = f.client.execute(input);
    await started;
    assert.equal(await f.client.cancel(input.request_id, { forceTerminate: true }), true);
    assert.equal((await pending).error?.code, "CANCELLED");
  } finally {
    f.client.dispose();
  }
});

test("meshless refuses malformed direct training and preserves legacy/enum channel caps", async () => {
  const f = fakeWorker();
  const states = Array.from({ length: 6 }, (_, i) => ({ name: `x${i}` }));
  const actions = Array.from({ length: 8 }, (_, i) => ({ name: `u${i}` }));
  const problem = { states, actions, training_method: "direct_gpi" };
  try {
    for (const [override, key] of [
      [{ training_method: null }, "training_method"],
      [{ training_method: "gpi" }, "actions"],
      [{ actions: [...actions, { name: "u9" }] }, "actions"],
      [{ use_gauss_newton: true }, "use_gauss_newton"],
      [{ training: { warmup: "0" } }, "training.warmup"],
      [{ training: { block_size: 2 } }, "training.block_size"],
    ] as const) {
      const input = request(MESH.train, { problem: { ...problem, ...override } });
      const result = await f.client.execute(input);
      assert.equal(result.error?.code, "VALIDATION_ERROR");
      assert.equal(result.error?.parameters?.field, key);
      assert.ok(!f.dispatched.some(row => row.request_id === input.request_id));
    }
    const input = request(MESH.prepare, { problem: { ...problem, test_battery: { action_selection: "enumeration" } } });
    const result = await f.client.execute(input);
    assert.equal(result.error?.code, "RESOURCE_LIMIT");
    assert.equal(result.error?.parameters?.joint_actions, 3 ** 8);
    assert.ok(!f.dispatched.some(row => row.request_id === input.request_id));
  } finally {
    f.client.dispose();
  }
});

test("harmonic VI forwards actor loss and critic refit identity without rewriting snapshots", async () => {
  const f = fakeWorker();
  const states = Array.from({ length: 6 }, (_, i) => ({ name: `x${i}` }));
  const actions = Array.from({ length: 8 }, (_, i) => ({ name: `u${i}` }));
  const problem = { states, actions, training_method: "harmonic_vi", use_gauss_newton: true, actor_loss: {
    pretrain: { epochs: 0 }, refinement: { epochs: 256, weights: { r: 1, d: 0.25 } }, horizon: 64, sigma: 0.13,
  } };
  const weights = { critic_config_hash: "a".repeat(64), critic_weights_hash: "b".repeat(64),
    critic: { weights: [[0.5]], biases: [[0]] } };
  try {
    for (const operation of Object.values(MESH)) {
      const payload = { problem, ...(operation !== MESH.prepare ? { weights } : {}) };
      const input = request(operation, JSON.parse(JSON.stringify(payload)));
      assert.equal((await f.client.execute(input)).status, "success");
      assert.deepEqual(f.dispatched.find(row => row.request_id === input.request_id)?.payload, payload);
    }
  } finally {
    f.client.dispose();
  }
});

test("harmonic VI refuses malformed actor loss and refit identity before Python", async () => {
  const f = fakeWorker();
  const problem = { states: Array.from({ length: 6 }, (_, i) => ({ name: `x${i}` })),
    training_method: "harmonic_vi" };
  try {
    for (const [extra, field] of [
      [{ problem: { ...problem, actor_loss: { horizon: 65 } } }, "actor_loss.horizon"],
      [{ problem: { ...problem, actor_loss: { sigma: 0 } } }, "actor_loss.sigma"],
      [{ problem: { ...problem, actor_loss: { pretrain: { epochs: true } } } }, "actor_loss.pretrain.epochs"],
      [{ problem: { ...problem, actor_loss: { refinement: { weights: { b: -1 } } } } }, "actor_loss.refinement.weights.b"],
      [{ problem: { ...problem, training_method: "gpi", actor_loss: {} } }, "actor_loss"],
      [{ weights: { critic_config_hash: "wrong" } }, "weights.critic_config_hash"],
      [{ weights: { critic_config_hash: "a".repeat(64), critic_weights_hash: null } }, "weights.critic_weights_hash"],
    ] as const) {
      const input = request(MESH.train, Object.assign({ problem }, extra));
      const result = await f.client.execute(input);
      assert.equal(result.error?.code, "VALIDATION_ERROR");
      assert.equal(result.error?.parameters?.field, field);
      assert.ok(!f.dispatched.some(row => row.request_id === input.request_id));
    }
  } finally {
    f.client.dispose();
  }
});

test("staged harmonic VI retries actor with the exact critic snapshot after cancellation", async () => {
  const f = fakeWorker();
  const problem = { states: Array.from({ length: 6 }, () => ({})), training_method: "harmonic_vi" };
  const events: MeshlessProgressEvent[] = [];
  try {
    f.client.subscribeMeshlessProgress(event => events.push(event));
    const first = await f.client.execute(request(MESH.train, { problem, phase: "critic" }));
    assert.equal(first.status, "success");
    assert.equal(first.result?.diagnostic, undefined);
    const weights = JSON.parse(JSON.stringify(first.result?.critic_snapshot));
    assert.equal(weights.critic_config_hash, "a".repeat(64));
    assert.deepEqual(events.map(row => row.progress.kind), ["meshless_train"]);
    for (const [extra, field] of [
      [{ phase: "other" }, "phase"],
      [{ phase: "actor" }, "weights"],
      [{ phase: "critic", weights }, "weights"],
    ] as const) {
      const call = request(MESH.train, { problem, ...extra });
      assert.equal((await f.client.execute(call)).error?.parameters?.field, field);
      assert.ok(!f.dispatched.some(row => row.request_id === call.request_id));
    }
    f.setDelay(true);
    const actor = { problem: { ...problem, actor_loss: { horizon: 20 } }, phase: "actor", weights };
    const input = request(MESH.train, actor);
    const started = new Promise<void>(resolve => {
      f.client.subscribeMeshlessProgress(row => { if (row.request_id === input.request_id) resolve(); });
    });
    const pending = f.client.execute(input);
    await started;
    assert.equal(await f.client.cancel(input.request_id, { forceTerminate: true }), true);
    assert.equal((await pending).error?.code, "CANCELLED");
    f.setDelay(false);
    const retried = await f.client.execute(request(MESH.train, actor));
    assert.equal(retried.status, "success");
    assert.deepEqual(retried.result?.weights, weights);
    assert.equal(f.dispatched.filter(row => row.payload.phase === "critic").length, 1);
  } finally {
    f.client.dispose();
  }
});


test("adaptive null refinement limit goes through Worker unchanged", async () => {
  const f = fakeWorker();
  try {
    const p: OptimalControlProblemDto = {
      ...problem, grid: { ...problem.grid, kind:"adaptive" }, options: { max_refinements:null },
    };
    const input = request(OPS.solve, { problem:p });
    const result = await f.client.execute(input);
    assert.equal(result.status, "success");
    const actual = f.dispatched.find(row => row.request_id === input.request_id)?.payload.problem;
    assert.deepEqual(actual, p);
  } finally {
    f.client.dispose();
  }
});

test("post-training views preserve the active lease and meshless snapshots", async () => {
  const f = fakeWorker();
  const grid = {...problem, states: [...problem.states, {name:"y",lower:-1,upper:1}]};
  const meshless = { states: Array.from({length:6}, (_, i) => ({name:`x${i}`})) };
  const weights = {actor:[1,2],critic:[3,4],weights_hash:"a".repeat(64)};
  const settings = {axes:[0,1], mode:"projection", fixed_state:[0,0]};
  try {
    const solved = await f.client.execute(request(OPS.solve,{problem:grid}),{commitOnSuccess:false});
    const solution_token = solved.result!.solution_token;
    for (let i=0;i<2;i++) {
      const view = request(OPS.valueView,{problem:grid, solution_token, ...settings});
      assert.equal((await f.client.execute(view,{commitOnSuccess:false})).status,"success");
      assert.deepEqual(f.dispatched.find(row=>row.request_id===view.request_id)?.payload,view.payload);
    }
    const wrong = request(OPS.valueView,{problem:grid,solution_token:"b".repeat(48),...settings});
    assert.equal((await f.client.execute(wrong,{commitOnSuccess:false})).error?.parameters?.requires_recalculation,true);
    const engine = request(OPS.valueView,{problem:grid,solution_token,...settings,engine:"rust_wasm"});
    assert.equal((await f.client.execute(engine,{commitOnSuccess:false})).error?.parameters?.field,"engine");
    const calls = [
      request(MESH.valueView,{problem:meshless,weights,...settings,fixed_state:Array(6).fill(0)}),
      request(MESH.rollout,{problem:meshless,weights,initial_state:Array(6).fill(.5)}),
    ];
    for (const call of calls) {
      assert.equal((await f.client.execute(call,{commitOnSuccess:false})).status,"success");
      assert.deepEqual(f.dispatched.find(row=>row.request_id===call.request_id)?.payload,call.payload);
    }
    await f.client.execute(request("io.import_ctrlab",{bytes_base64:"test"}),{commitOnSuccess:false});
    const stale = request(OPS.valueView,{problem:grid,solution_token,...settings});
    assert.equal((await f.client.execute(stale,{commitOnSuccess:false})).error?.parameters?.requires_recalculation,true);
  } finally { f.client.dispose(); }
});
