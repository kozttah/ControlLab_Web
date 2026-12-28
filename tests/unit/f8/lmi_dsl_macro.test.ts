import test from "node:test";
import assert from "node:assert/strict";
import { compileLmiDsl } from "../../../web/features/views/lmi_dsl_compiler.ts";
import {
  LMI_DSL_TEMPLATES,
  generateQuantifiedCvxpySnippet,
  generateQuantifiedYalmipSnippet,
  parseLmiDsl,
} from "../../../web/features/views/lmi_dsl_parser.ts";

test("PDC: o bloco cruzado do catálogo inclui M(i,j) e M(j,i)", () => {
  const source = LMI_DSL_TEMPLATES.find((t) => t.id === "ts_pdc_relaxed")!.dsl;
  const vertices = [
    { A: [[-1]], B: [[1 / 8]] },
    { A: [[8]], B: [[1]] },
  ];
  const ctx = { ...vertices[0], C: [[1]], D: [[0]], vertices, strictMargin: 1e-4 };
  const parsed = parseLmiDsl(source, { systemN: 2 });
  assert.ok(parsed.valid);
  const { problem, blockOrigins } = compileLmiDsl(parsed, ctx, { format: "dense" });
  const index = blockOrigins.findIndex(({ binding }) => binding.i === 1 && binding.j === 2);
  assert.ok(index >= 0);
  const block = problem.blocks[index];
  // −M12−M21 = −2(A1+A2)Q − 2B2 Y1 − 2B1 Y2. Oráculo independente do parser.
  const coeff = (name: string) => block.F_k![problem.variable_map[name].offset].data[0];
  assert.equal(block.F0.data[0], -ctx.strictMargin);
  assert.deepEqual([coeff("Q"), coeff("Y[1]"), coeff("Y[2]")], [-14, -2, -0.25]);
  // Q=1, Y1=0 e Y2=−9 passavam indevidamente com folga +6,2499.
  assert.equal(block.F0.data[0] + coeff("Q") - 9 * coeff("Y[2]"), -11.7501);

  const sys = { systemN: 2, n: 1, m: 1, p: 1, systemClass: "ts" as const };
  assert.match(generateQuantifiedYalmipSnippet(parsed, sys), /B\{j\}\s*\*\s*Y\{i\}/);
  assert.match(generateQuantifiedCvxpySnippet(parsed, sys), /B_list\[j\]\s*[*@]\s*Y_list\[i\]/);
});

test("macro: permuta simultânea de três índices na LMI e na recuperação", () => {
  const p = parseLmiDsl([
    "var P sym(n)",
    "macro M(i,j,k) = A[i] + A[j] - A[k]",
    "P >= M(j,k,i)",
    "recover K = M(k,i,j)",
  ].join("\n"));
  assert.ok(p.valid);
  assert.equal(p.constraints[0].rhsRaw, "(A[j] + A[k] - A[i])");
  assert.equal(p.recoveries[0].rhs, "(A[k] + A[i] - A[j])");
});

test("macro: preserva a precedência de argumentos compostos em chamadas aninhadas", () => {
  const src = "var P sym(1)\nmacro D(a) = 2*a\nmacro R(x) = D(x+I)\nR(P) >= 0";
  const ctx = { A: [[-1]], B: [[1]], C: [[1]], D: [[0]] };
  const { problem } = compileLmiDsl(src, ctx, { format: "dense" });
  assert.equal(problem.blocks[0].F0.data[0], 2);
  assert.equal(problem.blocks[0].F_k![0].data[0], 2);
});

test("macro: respeita identificadores inteiros, transposição e expoente numérico", () => {
  const src = "var P sym(n)\nmacro D(T,e) = 1e-5*T.T + e + Te\nD(P,Q) >= SD(P,Q)";
  const p = parseLmiDsl(src);
  assert.ok(p.valid);
  assert.equal(p.constraints[0].lhsRaw, "(1e-5*P.T + Q + Te)");
  assert.equal(p.constraints[0].rhsRaw, "SD(P,Q)");
});

test("macro: rejeita parâmetros formais inválidos ou repetidos na linha da definição", () => {
  for (const params of ["i,i", "i,,j", "i+1", "["]) {
    const p = parseLmiDsl(["var P sym(1)", "macro M(" + params + ") = P", "P >= 0"].join("\n"));
    assert.equal(p.valid, false);
    assert.ok(p.errors.some((e) => e.line === 2));
  }
});
