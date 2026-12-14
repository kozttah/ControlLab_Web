import assert from "node:assert/strict";
import test from "node:test";

import { tokenizeLmiExpression } from "../../../web/features/views/lmi_expression_tokens.ts";
import { invertLmiSquare, LMI_PIVOT_TOLERANCE } from "../../../web/features/views/lmi_matrix_inverse.ts";
import { invertDenseMatrix } from "../../../web/features/views/lmi_recover_eval.ts";

test("o scanner comum mantém as diferenças entre as gramáticas LMI", () => {
  const summary = (expression: string, mode: Parameters<typeof tokenizeLmiExpression>[1]) =>
    tokenizeLmiExpression(expression, mode).map(({ type, val }) => [type, val]);
  assert.deepEqual(summary("[A.T, *; 1e-3, A*B]", "compile"), [
    ["lbracket", "["], ["id", "A"], ["dotT", ".T"], ["comma", ","],
    ["star", "*"], ["semi", ";"], ["num", "1e-3"], ["comma", ","],
    ["id", "A"], ["op", "*"], ["id", "B"], ["rbracket", "]"],
  ]);
  assert.throws(() => summary("[A; B]", "recover"), /';' na posição 2/);
  assert.throws(() => summary("A.T2", "recover"), /'\.' na posição 1/);
  assert.throws(() => summary(".5 * A", "compile"), /'\.' na posição 0/);
  assert.deepEqual(summary("0. + .5^2", "membership"), [
    ["num", "0."], ["op", "+"], ["num", ".5"], ["op", "^"], ["num", "2"],
  ]);
});

test("o inversor comum troca pivôs, preserva a entrada e mantém o limiar", () => {
  const data = new Float64Array([0, 2, 1, 0]);
  assert.deepEqual(invertLmiSquare(data, 2), { ok: true, data: [0, 1, 0.5, 0] });
  assert.deepEqual([...data], [0, 2, 1, 0]);
  assert.deepEqual(invertLmiSquare([1, 0, 0, LMI_PIVOT_TOLERANCE], 2), {
    ok: false, column: 1, pivotMagnitude: LMI_PIVOT_TOLERANCE,
  });
  assert.throws(() => invertDenseMatrix({ rows: 2, cols: 2, data: [Infinity, 0, 0, 1] }),
    /pivô Infinity na coluna 1/);
});
