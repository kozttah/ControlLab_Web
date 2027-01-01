import assert from "node:assert/strict";
import { test } from "node:test";
import { WEBGPU_EXPERIMENTAL, webgpuOps, webgpuTrainingLayout, meshlessWebgpuThermalExample, webgpuScope, webgpuRefusalText } from "../../../web/features/optimal_control/webgpu_product.ts";
import { meshlessThermalExample } from "../../../web/features/optimal_control/meshless.ts";
import { restoreEngineSelection } from "../../../web/features/optimal_control/engine_status.ts";
import { optimalTimeoutPolicy } from "../../../web/features/optimal_control/timeout_policy.ts";

test("explicit GPU option does not become a legacy engine or automatic choice",()=>{
  assert.equal(restoreEngineSelection(WEBGPU_EXPERIMENTAL),"python");
  assert.notEqual(webgpuOps.train,"optimal_control.meshless_train");
  assert.match(webgpuScope,/não há fallback automático/u);
  assert.equal(optimalTimeoutPolicy(webgpuOps.train,{}).hard_timeout_ms,900000);
});
test("compact thermal GPU profile is coupled, C-only, and leaves original example intact",()=>{
  const original=meshlessThermalExample("mobile");
  const gpu=meshlessWebgpuThermalExample("mobile");
  assert.deepEqual(gpu.problem.training,{points:1536,validation_points:96,updates:4,seed:0,batch_size:64,block_size:5,warmup:0});
  assert.deepEqual(gpu.problem.actor_hidden_layers,[14,14]);
  assert.deepEqual(gpu.problem.actor_loss?.pretrain.weights,{r:0,b:0,c:1,d:0,e:0});
  assert.equal(gpu.problem.actor_loss?.refinement.epochs,0);
  assert.ok(gpu.problem.dynamics[0].includes("x6+x2"));
  assert.ok(gpu.problem.dynamics[1].includes("x1+x3"));
  assert.equal(gpu.problem.actions.length,2);
  assert.notEqual(JSON.stringify(gpu.problem.dynamics),JSON.stringify(original.problem.dynamics));
  assert.deepEqual(meshlessThermalExample("mobile"),original);
});
test("fixed GPU training layout does not reset visible user settings",()=>{
  const input=meshlessThermalExample("desktop").problem;
  const adjusted=webgpuTrainingLayout(input);
  assert.equal(adjusted.training.points,input.training.points);
  assert.equal(adjusted.training.updates,input.training.updates);
  assert.equal(adjusted.training.seed,input.training.seed);
  assert.equal(input.training.validation_points,512);
});

test("refusas distinguem perfil inválido de adaptador sem hardware e orientam o usuário",()=>{
  assert.match(webgpuRefusalText({parameters:{reason:"unsupported_profile",field:"actor_loss.pretrain.weights"}}),/somente gradiente determinístico/u);
  assert.match(webgpuRefusalText({parameters:{reason:"software_refused"}}),/software\/emulação/u);
  assert.equal(webgpuRefusalText(new Error("falha")), "");
});
