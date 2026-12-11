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
