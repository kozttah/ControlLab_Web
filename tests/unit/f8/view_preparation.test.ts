import assert from "node:assert/strict";
import { test } from "node:test";
import { buildCanonicalObserverDynamicController, parseDeltaMatrixListJson, parseOptionalIntegralGainsJson } from "../../../web/features/views/lmi_matrix_preparation.ts";
import * as input from "../../../web/features/views/statespace_input.ts";
import * as states from "../../../web/features/views/statespace_view.ts";
import * as drafts from "../../../web/features/views/ts_modeling_drafts.ts";
import * as ts from "../../../web/features/views/ts_modeling_view.ts";

test("LMI observer preparation preserves external DTO shape and nominal vertex averages", () => {
  const observer = buildCanonicalObserverDynamicController({
    id: "test-observer", revision: 3, dt: 0.1, n: 1, m: 1, p: 1,
    stateNames: ["x"],
    AmVertices: [[[2]], [[4]]],
    BmVertices: [[[1]], [[3]]],
    CmVertices: [[[2]], [[4]]],
    gainsL: [[[1]], [[3]]],
    provenance: { source: "oracle" },
  });
  assert.deepEqual(observer.Ac, { shape: [1, 1], dtype: "float64", order: "C", data: [-3] });
  assert.deepEqual(observer.Bc, { shape: [1, 2], dtype: "float64", order: "C", data: [2, 2] });
  assert.deepEqual(observer.ports, {
    inputs: [{ name: "y", role: "y", size: 1 }, { name: "u", role: "u_ff", size: 1 }],
    outputs: [{ name: "x_hat", role: "aux", size: 1 }],
  });
  assert.deepEqual(observer.state_names, ["x_hat"]);
  assert.deepEqual(parseDeltaMatrixListJson("[[[1,2]], [[3,4]]]"), [[[1, 2]], [[3, 4]]]);
  assert.equal(parseDeltaMatrixListJson("[[[1], [2, 3]]]"), null);
  assert.deepEqual(parseOptionalIntegralGainsJson("[[1,2]]", "Ki"), [[1, 2]]);
  assert.throws(() => parseOptionalIntegralGainsJson("[[1], [2, 3]]", "Ki"), /formato inválido/);
});

test("state-space facade preserves preparation exports and both decimal grammars", () => {
  assert.equal(states.normalizePlantJsonInput, input.normalizePlantJsonInput);
  assert.equal(states.normalizeWeightsJsonInput, input.normalizeWeightsJsonInput);
  assert.equal(states.parseNumericVectorInput, input.parseNumericVectorInput);
  assert.equal(states.parseObserverPolesInput, input.parseObserverPolesInput);
  assert.deepEqual(input.parseNumericVectorInput("0,5 -1,25", 2, "x0"), [0.5, -1.25]);
  assert.deepEqual(input.parseNumericVectorInput("[0.5, -1.25]", 2, "x0"), [0.5, -1.25]);
  assert.deepEqual(input.parseObserverPolesInput("-2,5+3,5j; -2,5-3,5j"), [
    { real: -2.5, imag: 3.5 }, { real: -2.5, imag: -3.5 },
  ]);
});

test("TS facade preserves didactic presets and yields editable draft copies", () => {
  assert.equal(ts.TS_PRESETS, drafts.TS_PRESETS);
  assert.equal(ts.makeBlankCustomDraft, drafts.makeBlankCustomDraft);
  for (const id of Object.keys(drafts.TS_PRESETS)) {
    assert.ok(drafts.isTsPresetId(id));
    const preset = drafts.TS_PRESETS[id];
    const original = preset.buildDraft();
    const edited = preset.buildDraft();
    assert.deepEqual(original, edited);
    edited.sectorMatrices.A[0][0] = "123";
    assert.notEqual(original.sectorMatrices.A[0][0], edited.sectorMatrices.A[0][0]);
    assert.equal(original.presetSource, id);
  }
  assert.equal(drafts.makeBlankCustomDraft().presetSource, "custom");
});
