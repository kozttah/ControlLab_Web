// F9 acceptance oracle, run explicitly while 05F is under development.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { compileLmiDslToCanonicalSdp } from "../../web/features/views/lmi_dsl_compiler.ts";
import { parseLmiDsl } from "../../web/features/views/lmi_dsl_parser.ts";

const preamble = [
  "system ts (unmeasured_observer)",
  "index i in 1..Nm",
  "index j in 1..Nm",
  "index k in 1..K",
  "param alpha = 0.2",
  "var P sym(n)",
  "var N[i] rect(n, p)",
  "P > 0",
];
const referenceDsl = [
  ...preamble,
  "forall i, k:",
  "  He(P * (Am[i] + dA[k]) - N[i] * (Cm[i] + dC[k])) + 2*alpha*P < 0",
  "forall i, j, k where j > i:",
  "  He(P * (Am[i] + Am[j] + 2*dA[k]) - N[i] * (Cm[j] + dC[k]) - N[j] * (Cm[i] + dC[k])) + 4*alpha*P < 0",
  "recover L[i] = inv(P) * N[i]",
].join("\n");

// Independent, hand-calculated coefficients of the signed canonical PSD
// rows, in the order P, N[1], N[2]. Cross rows use the full sum.
const positive = [1, 0, 0];
const diagonal = [
  [-0.4, 32, 0], [5.6, 36, 0], [-2.4, 44, 0],
  [5.6, 0, 36], [11.6, 0, 40], [3.6, 0, 48],
];
const cross = [[5.2, 36, 32], [17.2, 40, 36], [1.2, 48, 44]];
const epsilon = 1e-4;
const tolerance = 1e-12;

function context(K) {
  const B = [[1]], C = [[0]], D = [[0]];
  const A = [[-99]];
  return {
    A, B, C, D, strictMargin: epsilon,
    vertices: [-99, -88, -77, -66].map((a) => ({ A: [[a]], B, C, D })),
    measuredVertices: [
      { Am: [[-1]], Cm: [[5]] },
      { Am: [[-4]], Cm: [[7]] },
    ],
    deltaVertices: [
      { dA: [[1]], dC: [[11]] }, { dA: [[-2]], dC: [[13]] }, { dA: [[2]], dC: [[17]] },
    ].slice(0, K),
  };
}

function closeRow(actual, expected) {
  return actual.length === expected.length &&
    actual.every((x, i) => Number.isFinite(x) && Math.abs(x - expected[i]) <= tolerance);
}

function verify(dsl, K) {
  const parsed = parseLmiDsl(dsl, { systemClass: "ts", systemN: 4, measuredCount: 2, deltaCount: K });
  assert.equal(parsed.valid, true, JSON.stringify(parsed.errors));
  const diagonals = [positive, ...diagonal.slice(0, K), ...diagonal.slice(3, 3 + K)];
  const expectedCount = 1 + 2 * K + K;
  assert.equal(parsed.expandedBlockCount, expectedCount, "contagem da prévia do parser");

  for (const format of ["dense", "packed"]) {
    const { problem, blockCount } = compileLmiDslToCanonicalSdp(parsed, context(K), { format });
    assert.equal(blockCount, expectedCount);
    assert.equal(problem.blocks.length, expectedCount);
    assert.equal(problem.n_vars, 3);
    assert.deepEqual(Object.keys(problem.variable_map).sort(), ["N[1]", "N[2]", "P"]);
    const offsets = ["P", "N[1]", "N[2]"].map((name) => {
      assert.equal(problem.variable_map[name].size, 1, name);
      return problem.variable_map[name].offset;
    });

    const actualRows = problem.blocks.map((block) => {
      assert.equal(block.dim, 1, block.name);
      assert.ok(closeRow(block.F0.data, [-epsilon]), `${block.name}: margem estrita`);
      if (format === "dense") {
        assert.ok(block.F_k, `${block.name}: formato denso`);
        return offsets.map((offset) => block.F_k[offset].data[0]);
      }
      const coo = block.F_k_packed;
      assert.ok(coo, `${block.name}: formato packed`);
      assert.equal(coo.k_idx.length, coo.vals.length);
      const coeffs = new Float64Array(problem.n_vars);
      coo.k_idx.forEach((offset, entry) => {
        assert.equal(coo.rows[entry], 0);
        assert.equal(coo.cols[entry], 0);
        assert.ok(offset >= 0 && offset < problem.n_vars);
        coeffs[offset] += coo.vals[entry];
      });
      return offsets.map((offset) => coeffs[offset]);
    });
    const removeRow = (row) => {
      const index = actualRows.findIndex((actual) => closeRow(actual, row));
      assert.notEqual(index, -1,
        `${format}: bloco esperado ${JSON.stringify(row)}; restantes: ${JSON.stringify(actualRows)}`);
      actualRows.splice(index, 1);
    };

    diagonals.forEach(removeRow);
    // G_ij+G_ji and (G_ij+G_ji)/2 have the same strict sign. Require a
    // single convention for every k; exports must match that convention.
    const scale = actualRows.some((row) => closeRow(row, cross[0])) ? 1 : 0.5;
    cross.slice(0, K).map((row) => row.map((value) => value * scale)).forEach(removeRow);
    assert.deepEqual(actualRows, []);
  }
}

test("autochecagem F9: o oráculo confere a forma não quantificada e rejeita termos trocados", () => {
  // Write the expressions separately from the table, avoiding the
  // feature under development (triple quantification) in this self-check.
  const dsl = [
    ...preamble,
    "He(P * (Am[1] + dA[1]) - N[1] * (Cm[1] + dC[1])) + 2*alpha*P < 0",
    "He(P * (Am[1] + dA[2]) - N[1] * (Cm[1] + dC[2])) + 2*alpha*P < 0",
    "He(P * (Am[2] + dA[1]) - N[2] * (Cm[2] + dC[1])) + 2*alpha*P < 0",
    "He(P * (Am[2] + dA[2]) - N[2] * (Cm[2] + dC[2])) + 2*alpha*P < 0",
    "He(P * (Am[1] + Am[2] + 2*dA[1]) - N[1] * (Cm[2] + dC[1]) - N[2] * (Cm[1] + dC[1])) + 4*alpha*P < 0",
    "He(P * (Am[1] + Am[2] + 2*dA[2]) - N[1] * (Cm[2] + dC[2]) - N[2] * (Cm[1] + dC[2])) + 4*alpha*P < 0",
  ].join("\n");
  verify(dsl, 2);
  const swapped = dsl.replace(
    "N[1] * (Cm[2] + dC[1]) - N[2] * (Cm[1] + dC[1])",
    "N[1] * (Cm[1] + dC[1]) - N[2] * (Cm[2] + dC[1])",
  );
  assert.throws(() => verify(swapped, 2), /bloco esperado/);
  const frozenK = dsl.replace(
    "N[1] * (Cm[2] + dC[2]) - N[2] * (Cm[1] + dC[2])",
    "N[1] * (Cm[2] + dC[1]) - N[2] * (Cm[1] + dC[1])",
  );
  assert.throws(() => verify(frozenK, 2), /bloco esperado/);
});

// A suíte geral executa a autochecagem. A condição futura, obrigatória
// nos acceptance_cmd do 05F/fechamento, não bloqueia a main antes do 05F.
if (process.env.CL_REQUIRE_PHASE15_05F === "1" || process.env.TS_OBS_05F_DSL) {
  test("T-PH15-05F: prévia e coeficientes da DSL com Nm=2, K=2 e K=3", () => {
    verify(referenceDsl, 2);
    verify(referenceDsl, 3); // K ≠ Nm: não permite reutilizar o limite errado.
  });
}

if (process.env.TS_OBS_05F_DSL) {
  test("T-PH15-05F: DSL gerada pela Aba 7", () => {
    verify(readFileSync(process.env.TS_OBS_05F_DSL, "utf8"), 2);
  });
}
