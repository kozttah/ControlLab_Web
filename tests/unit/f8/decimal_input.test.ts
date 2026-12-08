import assert from "node:assert/strict";
import test from "node:test";
import {
  decimalInputText, numericInputMatrixText, numericInputTokens, parseDecimalInput,
} from "../../../web/app/decimal_input.ts";
import { parseObserverPolesInput, parseNumericVectorInput } from "../../../web/features/views/statespace_view.ts";
import { parseMatrixTextareaInput } from "../../../web/features/views/statespace_phase15_helpers.ts";
import { phase17TuningInput } from "../../../web/features/phase17_tuning_panel.ts";

test("PT-BR decimal inputs use comma, accept a pasted point and preserve scientific notation", () => {
  assert.equal(parseDecimalInput(" -1,5e-3 "), -0.0015);
  assert.equal(parseDecimalInput("0.05"), 0.05);
  assert.equal(parseDecimalInput(",7"), 0.7);
  assert.equal(decimalInputText("1.250e-7"), "1,250e-7");
  for (const raw of ["", "0x10", "1 000", "1.234,56", "1,234.56", "1,2,3", "NaN", "Infinity", "2e400"]) {
    assert.ok(Number.isNaN(parseDecimalInput(raw)), raw);
  }
});

test("comma is decimal in loose lists; explicit JSON retains its syntax", () => {
  assert.deepEqual(numericInputTokens("0 0 0,05 0; -1,2"), ["0", "0", "0,05", "0", "-1,2"]);
  assert.deepEqual(parseNumericVectorInput("[1,2]", 2, "x0"), [1, 2]);
  assert.deepEqual(parseNumericVectorInput("0 0 0,05 0", 4, "x0"), [0, 0, 0.05, 0]);
  assert.deepEqual(parseObserverPolesInput("-1,5+0,2j; -1,5-0,2j"), [
    { real: -1.5, imag: 0.2 }, { real: -1.5, imag: -0.2 },
  ]);
  const matrix = [[0, 1], [-2, -0.5]];
  assert.equal(numericInputMatrixText(matrix), "0 1; -2 -0,5");
  assert.deepEqual(parseMatrixTextareaInput("0 1; -2 -0,5", "A"), matrix);
  assert.deepEqual(parseMatrixTextareaInput(JSON.stringify(matrix), "A"), matrix);
  assert.equal(JSON.stringify(matrix), "[[0,1],[-2,-0.5]]");
});

test("manual PI parameters reach the scientific request as numbers", () => {
  assert.deepEqual(phase17TuningInput("manual", "PI", null, { Kp: "1,25", Ki: "0,04" }), { Kp: 1.25, Ki: 0.04 });
});
