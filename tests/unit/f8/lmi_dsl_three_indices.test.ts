import assert from "node:assert/strict";
import test from "node:test";

import { compileLmiDsl, type LmiCompileContext } from "../../../web/features/views/lmi_dsl_compiler.ts";
import { parseLmiDsl } from "../../../web/features/views/lmi_dsl_parser.ts";

const vertex = { A: [[-1]], B: [[1]], C: [[1]], D: [[0]] };
const ctx: LmiCompileContext = {
  ...vertex,
  vertices: Array.from({ length: 4 }, () => vertex),
  measuredVertices: [{ Am: [[-1]], Cm: [[1]] }, { Am: [[-2]], Cm: [[1]] }],
  deltaVertices: [{ dA: [[1]] }, { dA: [[2]] }, { dA: [[3]] }],
};
const domain = [
  "system ts",
  "index i in 1..Nm",
  "index j in 2..N",
  "index k in 1..K",
  "index h in 0..1",
].join("\n");

test("prévia e expansão têm as mesmas tuplas com quatro limites e guarda heterogêneos", () => {
  const source = domain + "\nvar X[i,j,k,h] scalar\nforall k, i, h, j where j > i: X[i,j,k,h] >= 0";
  const parsed = parseLmiDsl(source, { systemN: 4, measuredCount: 2, deltaCount: 3 });
  assert.equal(parsed.valid, true, JSON.stringify(parsed.errors));
  assert.equal(parsed.expandedBlockCount, 30);
  assert.equal(parsed.constraints[0].quantifier?.mathPrefix, "∀ k ∈ {1..3}, i ∈ {1..2}, h ∈ {0..1}, j ∈ {2..4}, j > i:");
  const result = compileLmiDsl(parsed, ctx);
  assert.equal(result.nVars, 36);
  assert.equal(result.blockCount, parsed.expandedBlockCount);
  assert.deepEqual(result.blockOrigins[0], { constraintIndex: 1, binding: { k: 1, i: 1, h: 0, j: 2 } });
  assert.deepEqual(result.blockOrigins.at(-1), { constraintIndex: 1, binding: { k: 3, i: 2, h: 1, j: 4 } });
  assert.equal(result.problem.blocks.at(-1)?.name, "lmi_29_k=3,i=2,h=1,j=4");
});

test("guardas existentes contam exatamente intervalos com inícios diferentes", () => {
  for (const [op, expected] of Object.entries({ ">": 15, "<": 0, ">=": 18, "<=": 3, "!=": 15 })) {
    const source = domain + "\nvar X scalar\nX >= 0\nforall i, k, j where j " + op + " i: X >= 0";
    const parsed = parseLmiDsl(source, { systemN: 4, measuredCount: 2, deltaCount: 3 });
    assert.equal(parsed.valid, true, JSON.stringify(parsed.errors));
    assert.equal(parsed.expandedBlockCount, expected + 1, op);
    assert.equal(compileLmiDsl(parsed, ctx).blockCount, expected + 1, op);
  }
  const bad = parseLmiDsl(domain + "\nvar X scalar\nforall i, j, k where j > h: X >= 0");
  assert.equal(bad.valid, false);
  assert.match(bad.errors[0].message, /índices quantificados/);
});

test("fusão compara apenas espelhos do mesmo domínio e com k fixo", () => {
  const base = "system ts (unmeasured_observer)\nindex i in 1..Nm\nindex j in 1..Nm\nindex k in 1..K\nvar X scalar";
  // At k=1 the off-diagonal is symmetric; at k=2 and k=3 the mirror differs.
  const sameDomain = compileLmiDsl(base + "\nforall k, i, j: X + Am[i] * (dA[k] - I) >= 0", ctx);
  assert.deepEqual(sameDomain.fusionStats, { originalBlocks: 12, fusedBlocks: 11, eliminatedSymmetricPairs: 1 });
  assert.deepEqual(sameDomain.blockOrigins.filter(({ binding }) => binding.i === 2 && binding.j === 1)
    .map(({ binding }) => binding.k), [2, 3]);

  const diffDomain = compileLmiDsl(base.replace("index j in 1..Nm", "index j in 1..K")
    + "\nforall i, j: X >= 0", { ...ctx, deltaVertices: ctx.deltaVertices!.slice(0, 2) });
  assert.deepEqual(diffDomain.fusionStats, { originalBlocks: 4, fusedBlocks: 4, eliminatedSymmetricPairs: 0 });
});

test("DSL legada do observador mantém N como número de vértices medidos", () => {
  const source = [
    "system ts (unmeasured_observer)",
    "index i in 1..N",
    "index k in 1..K",
    "var P scalar",
    "P > 0",
    "forall i, k: He(P * (Am[i] + dA[k])) <= 0",
  ].join("\n");
  const observerCtx = { ...ctx, deltaVertices: ctx.deltaVertices!.slice(0, 2) };
  const parsed = parseLmiDsl(source, { systemN: 4, measuredCount: 2, deltaCount: 2 });
  assert.equal(parsed.valid, true, JSON.stringify(parsed.errors));
  assert.equal(parsed.indices[0].resolvedEnd, 2);
  assert.equal(parsed.expandedBlockCount, 5);
  assert.equal(compileLmiDsl(parsed, observerCtx).blockCount, 5);
});

test("limite parametrizado declarado depois mantém contagem prévia em três eixos", () => {
  const parsed = parseLmiDsl([
    "system ts", "index i in 1..M", "index j, k in 1..2", "var P scalar",
    "forall i, j, k: P >= 0", "param M = 2",
  ].join("\n"), { systemN: 4 });
  assert.equal(parsed.valid, true, JSON.stringify(parsed.errors));
  assert.equal(parsed.expandedBlockCount, 8);
  assert.equal(compileLmiDsl(parsed, ctx).fusionStats.originalBlocks, 8);
});
