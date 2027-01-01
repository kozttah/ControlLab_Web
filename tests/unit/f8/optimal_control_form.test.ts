import assert from "node:assert/strict";
import { test } from "node:test";
import { expressionToWire, samples } from "../../../web/features/optimal_control/form.ts";
import { PROJECT_TAB_IDS, PROJECT_TAB_METADATA } from "../../../web/app/tool_descriptor.ts";

test("bancada de controle ótimo é a oitava, sem deslocar a navegação anterior", () => {
  assert.deepEqual(PROJECT_TAB_IDS, ["identification", "siso_frequency", "statespace", "mimo_frequency",
    "fuzzy_ts", "ts_modeling", "optimization_lmi", "optimal_control"]);
  assert.equal(PROJECT_TAB_METADATA.optimal_control.shortLabel, "Controle ótimo");
});
test("expressões declarativas preservam símbolos e normalizam vírgulas decimais", () => {
  assert.equal(expressionToWire("  -x + 0,5*u + 1,25e-2*sin(x) "), "-x + 0.5*u + 1.25e-2*sin(x)");
  assert.equal(expressionToWire("x + ,2*u"), "x + 0.2*u");
  assert.equal(expressionToWire("x + 0.5*u"), "x + 0.5*u");
  assert.equal(expressionToWire(""), "");
  assert.equal(expressionToWire("x; u"), "x; u", "não apagar separadores que o parser restrito deve recusar");
});
test("galeria contém somente dados passivos e o integrador oferece oráculo analítico", () => {
  const [one, two] = samples;
  assert.equal(one.problem.states.length, 1);
  assert.equal(one.problem.cost, undefined);
  assert.deepEqual(one.problem.dynamics, ["u"]);
  assert.equal(one.observation.initial_state[0], 0.5);
  assert.deepEqual(one.problem.target, {lower:[0],upper:[0]});
  assert.equal(two.problem.states.length, 2);
  assert.equal(typeof two.problem.cost, "object");
  assert.equal(two.observation.initial_state.length, 2);
});

import { batteryDefaults, readBatteryStates, batteryLabels, meshlessOps, meshlessTraining, meshlessThermalExample } from "../../../web/features/optimal_control/meshless.ts";

test("bateria sem malha tem partidas determinísticas distintas fora do alvo", () => {
  const vars=Array.from({length:20},(_,i)=>({name:`x${i}`,unit:"",lower:-2,upper:1}));
  const target={lower:vars.map(()=>-0.1),upper:vars.map(()=>0.1)};
  const points=batteryDefaults(vars,target);
  assert.equal(points.length,2);assert.notEqual(points[0].join(";"),points[1].join(";"));
  assert.ok(points.every(row=>row.length===20 && row.some(x=>x < -0.1 || x > 0.1)));
  assert.deepEqual(batteryDefaults(vars,{lower:vars.map(x=>x.lower),upper:vars.map(x=>x.upper)}),[]);
});
test("partidas editáveis reconhecem vírgula sem aceitar campos vazios",()=>{
  assert.deepEqual(readBatteryStates("0,5; 1\n-0,8; 0",2),[[0.5,1],[-0.8,0]]);
  for(const text of ["0; 1","0; \n1; 0","0;1;2\n2;0;1","0;1\nNaN;0"])
    assert.throws(()=>readBatteryStates(text,2),/2 a 32/);
  assert.equal(meshlessOps.diagnose,"optimal_control.meshless_diagnose");
  assert.notEqual(batteryLabels.incomplete,batteryLabels.completed_with_issues);
});

test("orçamento reduzido reserva uma avaliação e reabertura preserva aquecimento recebido",()=>{
  assert.equal(meshlessTraining(undefined,3072,1,0).warmup,0);
  assert.equal(meshlessTraining(undefined,3072,4,0).warmup,3);
  assert.equal(meshlessTraining(undefined,3072,64,0).warmup,8);
  const restored={points:3000,updates:4,warmup:4,seed:42,block_size:2};
  assert.deepEqual(meshlessTraining(restored,3000,4,42),restored);
  assert.deepEqual(meshlessTraining(restored,3000,2,42),{...restored,updates:2,warmup:1});
});

test("galeria oferece rede térmica acoplada com quatro zonas sem atuação direta", () => {
  const { problem } = meshlessThermalExample("mobile");
  assert.equal(problem.states.length, 6);
  assert.equal(problem.actions.length, 2);
  assert.equal(problem.use_gauss_newton, false);
  assert.equal(problem.test_battery.initial_states.length, 6);
  for (const [i, equation] of problem.dynamics.entries()) {
    assert.match(equation, new RegExp(`x${(i + 5) % 6 + 1}\\b`));
    assert.match(equation, new RegExp(`x${(i + 1) % 6 + 1}\\b`));
    assert.equal(/\bu[12]\b/.test(equation), i === 0 || i === 3);
    assert.match(equation, /\^3/);
  }
});

import { MESHLESS_ARCHITECTURE_LIMITS } from "../../../web/bridge/protocol/optimal_control.ts";
import { countTrainableParameters, readHiddenLayers } from "../../../web/features/optimal_control/network_architecture.ts";

test("arquiteturas aceitam de uma a três camadas, sem notação ambígua", () => {
  assert.deepEqual(readHiddenLayers(["1"]), [1]);
  assert.deepEqual(readHiddenLayers([" 4 ", "7", "128"]), [4, 7, 128]);
  for (const widths of [[], ["1","2","3","4"], [""], ["0"], ["129"], ["1,5"], ["2.5"], ["2e0"], ["-2"]]) {
    assert.throws(() => readHiddenLayers(widths), /camadas ocultas|neurônios/);
  }
});

test("contagem de pesos e vieses inclui a camada de saída do ator e do crítico", () => {
  assert.equal(countTrainableParameters(6, MESHLESS_ARCHITECTURE_LIMITS.defaultHiddenLayers, 2), 1346);
  assert.equal(countTrainableParameters(6, [4], 2), 38);
  assert.equal(countTrainableParameters(6, [4,7,3], 1), 91);
  assert.equal(countTrainableParameters(20, [128,128,128], 4), 36228);
});

import { diagnosticActionLabel, diagnosticActionSettings } from "../../../web/features/optimal_control/meshless.ts";

test("regra de diagnóstico preserva o ator legado e limita somente a enumeração conjunta", () => {
  assert.deepEqual(diagnosticActionSettings("actor", "5", 4), {});
  assert.deepEqual(diagnosticActionSettings("enumeration", "3", 4), { action_selection:"enumeration", action_points:3 });
  assert.deepEqual(diagnosticActionSettings("enumeration", "5", 2), { action_selection:"enumeration", action_points:5 });
  assert.throws(() => diagnosticActionSettings("enumeration", "5", 3), /até 81/);
  assert.equal(diagnosticActionLabel(), "MLP (ator)");
});

import { directMeshlessTraining } from "../../../web/features/optimal_control/meshless.ts";

test("GPI direto preserva o orçamento selecionado e impõe aquecimento zero", () => {
  const legacy = {updates:64, warmup:8, block_size:8, seed:1, validation_points:21};
  assert.deepEqual(directMeshlessTraining(legacy,1600,40,7,5),
    {updates:40,warmup:0,block_size:5,seed:7,points:1600,validation_points:21});
});

import { actorLossPreset, suggestedActorLoss } from "../../../web/features/optimal_control/actor_loss.ts";

test("D16 distingue escala quadrática e mantém pesos absolutos por etapa", () => {
  const d16=suggestedActorLoss(true);
  assert.deepEqual(d16.refinement.weights,{r:1,b:50,c:0,d:50,e:0});
  assert.deepEqual(d16.pretrain.weights,{r:1,b:50,c:0,d:0,e:0});
  assert.equal(d16.horizon,16);
  const d4=actorLossPreset("D4",false);
  assert.equal(d4.horizon,4);
  assert.equal(d4.refinement.weights.d,0.5);
  assert.deepEqual(actorLossPreset("C",false).refinement.weights,{r:1,b:0,c:0.5,d:0,e:0});
});

import { adaptiveRefinementText, readAdaptiveRefinementLimit } from "../../../web/features/optimal_control/form.ts";

test("limite adaptativo vazio delega ao orçamento sem migrar arquivos antigos", () => {
  assert.equal(adaptiveRefinementText(undefined,false), "");
  assert.equal(adaptiveRefinementText(undefined,true), "2");
  assert.equal(adaptiveRefinementText(null,true), "");
  assert.equal(adaptiveRefinementText(12,true), "12");
  const get = (value: string) => ({
    value, setAttribute() {}, focus() {},
  }) as unknown as HTMLInputElement;
  assert.equal(readAdaptiveRefinementLimit(get(" ")), null);
  assert.equal(readAdaptiveRefinementLimit(get("0")), 0);
  assert.equal(readAdaptiveRefinementLimit(get("12")), 12);
  for(const value of ["-1","1,5","9007199254740992"]) {
    assert.throws(()=>readAdaptiveRefinementLimit(get(value)), /inteiro não negativo/);
  }
});

import { readOptionalSimulationHorizon } from "../../../web/features/optimal_control/form.ts";
test("tempo da simulação avulsa sem malha é opcional, positivo e aceita vírgula decimal",()=>{
  const field=(value:string)=>({value,setAttribute(){},focus(){}}) as unknown as HTMLInputElement;
  assert.equal(readOptionalSimulationHorizon(field(" ")),undefined);
  assert.equal(readOptionalSimulationHorizon(field("2,5")),2.5);
  for(const value of ["0","-1","NaN","Infinity"])assert.throws(()=>readOptionalSimulationHorizon(field(value)));
});
