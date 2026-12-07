import assert from "node:assert/strict";
import test from "node:test";
import { exportCompiledQuantifiedLmi } from "../../../web/features/views/lmi_dsl_compiled_export.ts";
import { parseLmiDsl } from "../../../web/features/views/lmi_dsl_parser.ts";

const dsl = [
  "system ts (unmeasured_observer)",
  "index i in 1..Nm",
  "index j in 1..Nm",
  "index k in 1..K",
  "param alpha = 0.2",
  "var P sym(n)",
  "var N[i] rect(n, p)",
  "maximize P + N[2] + 3",
  "P > 0",
  "forall i, k:",
  "  He(P * (Am[i] + dA[k]) - N[i] * (Cm[i] + dC[k])) + 2*alpha*P < 0",
  "forall i, j, k where j > i:",
  "  He(P * (Am[i] + Am[j] + 2*dA[k]) - N[i] * (Cm[j] + dC[k]) - N[j] * (Cm[i] + dC[k])) + 4*alpha*P < 0",
].join("\n");
const B = [[1]], C = [[0]], D = [[0]], strictMargin = 0.0001;
const measuredVertices = [{ Am: [[-1]], Cm: [[5]] }, { Am: [[-4]], Cm: [[7]] }];
const deltas = [
  { dA: [[1]], dC: [[11]] },
  { dA: [[-2]], dC: [[13]] },
  { dA: [[2]], dC: [[17]] },
];

function observerExport(format: "cvxpy" | "yalmip", deltaCount: number): string {
  const parsed = parseLmiDsl(dsl, { systemN: 4, measuredCount: 2, deltaCount });
  assert.equal(parsed.valid, true, JSON.stringify(parsed.errors));
  return exportCompiledQuantifiedLmi(format, parsed, {
    A: [[-99]], B, C, D, strictMargin,
    vertices: [-99, -88, -77, -66].map((a) => ({ A: [[a]], B, C, D })),
    measuredVertices,
    deltaVertices: deltas.slice(0, deltaCount),
  });
}

const ids = (K: number): string[] => {
  const names = ["lmi_0"];
  for (let i = 1; i <= 2; ++i) {
    for (let k = 1; k <= K; ++k) names.push(`lmi_${names.length}_i=${i},k=${k}`);
  }
  for (let k = 1; k <= K; ++k) names.push(`lmi_${names.length}_i=1,j=2,k=${k}`);
  return names;
};

const rows = (K: number): number[][] => [
  [1, 0, 0],
  ...[[-0.4, 32, 0], [5.6, 36, 0], [-2.4, 44, 0]].slice(0, K),
  ...[[5.6, 0, 36], [11.6, 0, 40], [3.6, 0, 48]].slice(0, K),
  ...[[5.2, 36, 32], [17.2, 40, 36], [1.2, 48, 44]].slice(0, K),
];

test("compiled offline exports preserve three bound coordinates, margins and normalized objective", () => {
  for (const K of [2, 3]) {
    const py = observerExport("cvxpy", K);
    const mat = observerExport("yalmip", K);
    for (const script of [py, mat]) {
      assert.deepEqual([...script.matchAll(/'(lmi_[^']+)'/g)].map((m) => m[1]), ids(K));
      assert.equal((script.match(/\[-0\.0001\]/g) ?? []).length, ids(K).length);
      assert.doesNotMatch(script, /Am\[|dA\[|\.solve\([^)]*\)\s*$/m);
    }
    assert.match(py, /for index1, level1 in level0:\n {8}for index2, level2 in level1:\n {12}for index3, level3 in level2:/);
    assert.match(py, /cp.Variable\(3, name="x"\)/);
    assert.match(py, /cp.Minimize\(np.asarray\(\[-1, 0, -1\], dtype=float\) @ x \+ -3\)/);
    assert.match(mat, /for row3 = 1:size\(level2, 1\)/);
    assert.match(mat, /x = sdpvar\(3, 1\)/);
    assert.match(mat, /Objective = \[-1, 0, -1\] \* x \+ -3;/);

    // Parse the numeric scalar block tables without invoking YALMIP. This
    // independently checks one-based indices, signed entries, and margins.
    const actual = mat.split("\n").filter((line) => line.startsWith("    {'lmi_")).map((line) => {
      assert.match(line, /', 1, \[-0\.0001\], /);
      const coeffs = [0, 0, 0];
      for (const term of line.matchAll(/\{(\d+), \[1\], \[1\], \[([^\]]+)\]\}/g)) {
        coeffs[Number(term[1]) - 1] = Number(term[2]);
      }
      return coeffs;
    });
    closeRows(actual, rows(K));
  }
});

function closeRows(actual: number[][], expected: number[][]): void {
  assert.equal(actual.length, expected.length);
  actual.forEach((row, i) => {
    assert.equal(row.length, expected[i].length);
    row.forEach((value, k) => assert.ok(Math.abs(value - expected[i][k]) <= 1e-9, `block ${i}, coefficient ${k}: ${value} !== ${expected[i][k]}`));
  });
}

test("CVXPY executes the scalar cone probes without a solver", async (t) => {
  const nodeModule = "node:child_process";
  const { spawnSync } = (await import(nodeModule)) as {
    spawnSync(cmd: string, args: string[], opts: Record<string, unknown>): {
      status: number | null;
      stdout: string;
      stderr: string;
    };
  };
  const opts = { encoding: "utf8", timeout: 30_000 };
  const available = spawnSync("python3", ["-c", "import importlib.util; raise SystemExit(importlib.util.find_spec('cvxpy') is None)"], opts);
  if (available.status === 1 && available.stderr === "") {
    const processModule = "node:process";
    const { env } = (await import(processModule)) as { env: Record<string, string | undefined> };
    if (["true", "1"].includes(env.CI ?? "") || env.CL_REQUIRE_CVXPY === "1") {
      assert.fail("CVXPY is mandatory in CI; install scripts/requirements-ci.lock for python3");
    }
    t.skip("CVXPY unavailable locally (set CL_REQUIRE_CVXPY=1 to require the numerical probes)");
    return;
  }
  assert.equal(available.status, 0, available.stderr);
  for (const K of [2, 3]) {
    const probes = [
      "import json",
      "slacks = []",
      "for probe in np.vstack((np.zeros(3), np.eye(3))):",
      "    x.value = probe",
      "    slacks.append([float(con.args[0].value.item()) for con in constraints])",
      "print(json.dumps([block_names, slacks], allow_nan=False))",
    ].join("\n");
    const result = spawnSync("python3", ["-"], { ...opts, input: observerExport("cvxpy", K) + probes });
    assert.equal(result.status, 0, result.stderr);
    const [names, slacks] = JSON.parse(result.stdout) as [string[], number[][]];
    assert.deepEqual(names, ids(K));
    closeRows([slacks[0]], [Array(ids(K).length).fill(-strictMargin)]);
    closeRows(slacks[0].map((base, i) => slacks.slice(1).map((column) => column[i] - base)), rows(K));
  }

  // A 2x2 equality must remain two PSD cones, with both symmetric
  // off-diagonal entries in the proper matrix coordinates.
  const equality = exportCompiledQuantifiedLmi(
    "cvxpy",
    parseLmiDsl("var P sym(n)\nP == eye(2)"),
    { A: [[0, 0], [0, 0]], B: [[1], [1]], C: [[1, 0]], D: [[0]] },
  );
  const result = spawnSync("python3", ["-"], {
    ...opts,
    input: equality + [
      "import json",
      "x.value = np.array([2., 4., 3.])",
      "print(json.dumps([con.args[0].value.ravel().tolist() for con in constraints]))",
    ].join("\n"),
  });
  assert.equal(result.status, 0, result.stderr);
  closeRows(JSON.parse(result.stdout), [[1, 4, 4, 2], [-1, -4, -4, -2]]);
});
