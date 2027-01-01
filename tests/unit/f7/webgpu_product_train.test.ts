import assert from "node:assert/strict";
import test from "node:test";
import { productTrainingFailure, productTrainingReason, trainExplicitWebGpu } from "../../../web/worker/optimal_webgpu_product_train.ts";
import { MESHLESS_WEBGPU_OPERATIONS, parseMeshlessProgress, type RpcRequest, type RpcResponse } from "../../../web/bridge/protocol.ts";
import { RVIError } from "../../../web/worker/optimal_webgpu_rvi_kernel.ts";
import { RVSPUncertain } from "../../../web/worker/optimal_webgpu_rvi_selective.ts";
import { PyProxyRegistry } from "../../../web/worker/pyproxy_guard.ts";

const request:RpcRequest={api_version:"1.0",request_id:"wg-test",project_id:"p",project_revision:1,
  operation:MESHLESS_WEBGPU_OPERATIONS.train,payload:{problem:{}},options:{},timeout_policy:{hard_timeout_ms:900000}};
const envelope:RpcResponse={api_version:"1.0",request_id:"wg-test",project_id:"p",project_revision:1,status:"success",
  result:{product_admission:{mode:"C",resource_plan:{requested_cap:64*1024**2}}},error:null,assumptions:{},diagnostics:{},
  provenance:{algorithm:"test",lib_versions:{}},warnings:[]};
const forbidden=()=>{throw Error("training or fallback attempted");};
const py={runPythonAsync:forbidden,toPy:forbidden,pyimport:forbidden};

test("explicit WebGPU only accepts C preflight and never dispatches Python fallback",async()=>{
  const registry=new PyProxyRegistry(),signal=new AbortController().signal;
  const blocked={...envelope,status:"failure",result:null,error:{code:"UNSUPPORTED_MODEL",message:"not admitted"}} as RpcResponse;
  assert.equal(await trainExplicitWebGpu(py,registry,request,blocked,signal,64*1024**2),blocked);
  await assert.rejects(trainExplicitWebGpu(py,registry,request,{...envelope,result:{product_admission:{mode:"RBC"}}},
    signal,64*1024**2),{code:"UNSUPPORTED_MODEL"});
  await assert.rejects(trainExplicitWebGpu(py,registry,request,envelope,signal,64*1024**2),{code:"SOLVER_UNAVAILABLE"});
  assert.equal(registry.activeProxies,0);
});

test("explicit WebGPU cancellation and progress remain request-scoped",async()=>{
  const controller=new AbortController();controller.abort();
  await assert.rejects(trainExplicitWebGpu(py,new PyProxyRegistry(),request,envelope,controller.signal,64*1024**2),{code:"CANCELLED"});
  const p={kind:"meshless_train",completed:3,total:4};
  assert.deepEqual(parseMeshlessProgress(p,MESHLESS_WEBGPU_OPERATIONS.train),p);
  assert.equal(parseMeshlessProgress(p,MESHLESS_WEBGPU_OPERATIONS.prepare),undefined);
});


test("product failure preserves numerical uncertainty and safe stage diagnostics",()=>{
  const uncertain=productTrainingReason(new RVSPUncertain());
  assert.deepEqual(uncertain,{reason:"numerically_uncertain",origin:"numeric_guard"});
  const e=productTrainingFailure(uncertain.reason,"teacher",2,0,uncertain.origin);
  assert.equal(e.code,"NUMERICAL_INCONCLUSIVE");
  assert.deepEqual(e.typedError.parameters,{engine:"webgpu",reason:"numerically_uncertain",phase:"teacher",
    critic_update_observed:2,actor_epochs_completed:0,origin:"numeric_guard"});
  assert.match(e.typedError.message,/professor/);
  assert.match(e.typedError.message,/precisão/);
  const unknown=productTrainingReason(new Error("PRIVATE DRIVER X"));
  assert.deepEqual(unknown,{reason:"compute_failed",origin:"host"});
  const other=productTrainingFailure(unknown.reason,"actor_init",4,0,unknown.origin);
  assert.equal(other.code,"SOLVER_UNAVAILABLE");
  assert.doesNotMatch(JSON.stringify(other.typedError),/PRIVATE DRIVER X/);
  assert.deepEqual(productTrainingReason(new RVIError("device_lost")),{reason:"device_lost",origin:"kernel"});
  assert.equal(productTrainingFailure("invalid_readback","actor_epoch",4,1).code,"NUMERICAL_INCONCLUSIVE");
  assert.equal(productTrainingFailure("cancelled","actor_epoch",4,1).code,"CANCELLED");
});
