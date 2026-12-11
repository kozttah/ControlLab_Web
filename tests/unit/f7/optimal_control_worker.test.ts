/** Worker transport checks. Test double is not scientific or Wasm parity evidence. */
import assert from "node:assert/strict";
import test from "node:test";
import {
  OPTIMAL_CONTROL_OPERATIONS as OPS, parseOptimalControlProgress, type OptimalControlProblemDto,
  type OptimalControlProgressEvent, type RpcRequest, type RpcResponse,
} from "../../../web/bridge/protocol.ts";
import { PyodideEngineClient } from "../../../web/bridge/pyodide_client.ts";
import { InMemoryIDBFactory } from "../../../web/storage/indexeddb_store.ts";
import { createMessageChannelWorkerTransport, type PyodideLoaderFn } from "../../../web/worker/pyodide_worker.ts";
import type { PyProxyLike } from "../../../web/worker/pyproxy_guard.ts";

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
      return output(doc, doc.operation === "core.capabilities" ? { supported_operations: ["core.capabilities", ...Object.values(OPS)] } : {});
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
            if (doc.operation === OPS.solve) {
              const send = kwargs.progress as (event: unknown) => void;
              send({...report, mean_value:Infinity});
              send({toJs:() => ({...report, untrusted:"must not escape"})});
              if (delay) return new Promise<RpcResponse>(()=>{ /* simulated busy Worker */ });
              return output(doc,{status:"converged",policy_status:"converged",solution_token:token});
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
  return {client,setDelay:(value:boolean)=>{delay=value;},released:()=>proxyReleases};
}

test("optimal progress whitelists numeric fields and bounds without forwarding supplied extra keys", () => {
  assert.deepEqual(parseOptimalControlProgress({...report,unknown:{any:"value"}}),report);
  for (const update of [{value_span:1.1},{iteration:0},{level:9},{elapsed_seconds:Infinity},{changed_actions:100_001}]) {
    assert.equal(parseOptimalControlProgress({...report,...update}),undefined);
  }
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
