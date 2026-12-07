/**
 * Offline snapshots of the canonical SDP. No DSL expressions are translated
 * into executable source: the same compiler used for solving fixes the signs,
 * strict margins, guards, fusion and the decision-vector coordinates.
 */
import {
  compileLmiDslToCanonicalSdp,
  type CanonicalSDPBlockJson,
  type LmiCompileContext,
} from "./lmi_dsl_compiler.ts";
import type { LmiDslParseResult } from "./lmi_dsl_parser.ts";

type ExportFormat = "cvxpy" | "yalmip";
type CoordinateTree = Map<number, CoordinateTree> | number[];
type SparseTerm = { k: number; rows: number[]; cols: number[]; vals: number[] };

const num = (value: number): string => {
  if (!Number.isFinite(value)) {
    throw new Error("O SDP canônico contém um coeficiente não finito.");
  }
  return String(value);
};
const vector = (values: number[]): string => `[${values.map(num).join(", ")}]`;
// Names appear only as labels. Restrict them independently of the DSL grammar.
const label = (name: string): string => name.replace(/[^a-zA-Z0-9_=,\[\]-]/g, "_");

function matrixText(block: CanonicalSDPBlockJson, format: ExportFormat): string {
  const rows = Array.from({ length: block.dim }, (_, i) =>
    block.F0.data.slice(i * block.dim, (i + 1) * block.dim),
  );
  return format === "cvxpy"
    ? `[${rows.map(vector).join(", ")}]`
    : `[${rows.map((row) => row.map(num).join(", ")).join("; ")}]`;
}

function sparseTerms(block: CanonicalSDPBlockJson, shift: number): SparseTerm[] {
  const packed = block.F_k_packed;
  if (!packed) throw new Error("Coeficientes canônicos esparsos indisponíveis.");
  const terms = new Map<number, SparseTerm>();
  for (let t = 0; t < packed.vals.length; ++t) {
    const k = packed.k_idx[t] + shift;
    let term = terms.get(k);
    if (!term) {
      term = { k, rows: [], cols: [], vals: [] };
      terms.set(k, term);
    }
    term.rows.push(packed.rows[t] + shift);
    term.cols.push(packed.cols[t] + shift);
    term.vals.push(packed.vals[t]);
  }
  return [...terms.values()];
}

function blockText(block: CanonicalSDPBlockJson, format: ExportFormat): string {
  const py = format === "cvxpy";
  const terms = sparseTerms(block, py ? 0 : 1)
    .map(({ k, rows, cols, vals }) => {
      const body = `${num(k)}, ${vector(rows)}, ${vector(cols)}, ${vector(vals)}`;
      return py ? `(${body})` : `{${body}}`;
    }).join(", ");
  const body = `'${label(block.name)}', ${num(block.dim)}, ${matrixText(block, format)}, ${py ? `[${terms}]` : `{${terms}}`}`;
  return py ? `(${body})` : `{${body}}`;
}

function addCoordinate(tree: CoordinateTree, values: number[], block: number, depth = 0): void {
  if (Array.isArray(tree)) {
    tree.push(block);
    return;
  }
  const key = values[depth];
  let child = tree.get(key);
  if (!child) {
    child = depth === values.length - 1 ? [] : new Map();
    tree.set(key, child);
  }
  addCoordinate(child, values, block, depth + 1);
}

function treeText(tree: CoordinateTree, format: ExportFormat): string {
  const py = format === "cvxpy";
  if (Array.isArray(tree)) return vector(py ? tree : tree.map((id) => id + 1));
  const rows = [...tree].map(([key, child]) => {
    const body = `${num(key)}, ${treeText(child, format)}`;
    return py ? `(${body})` : body;
  });
  return py ? `[${rows.join(", ")}]` : `{${rows.join("; ")}}`;
}

/** Standalone script; assembles but does not solve, so it can be audited offline. */
export function exportCompiledQuantifiedLmi(
  format: ExportFormat,
  parsed: LmiDslParseResult,
  ctx: LmiCompileContext,
): string {
  const { problem, blockOrigins } = compileLmiDslToCanonicalSdp(parsed, ctx, { format: "packed" });
  const py = format === "cvxpy";
  const comment = py ? "#" : "%";
  const groups = new Map<number, { vars: string[]; tree: CoordinateTree }>();
  for (const [index, origin] of blockOrigins.entries()) {
    const id = origin.constraintIndex;
    let group = groups.get(id);
    if (!group) {
      const vars = Object.keys(origin.binding);
      group = { vars, tree: vars.length ? new Map() : [] };
      groups.set(id, group);
    }
    addCoordinate(group.tree, group.vars.map((v) => origin.binding[v]), index);
  }
  const lines = [
    `${comment} ControlLab Web | Canonical SDP (offline coefficient snapshot).`,
    `${comment} Every cone is F0 + sum(x(k) * Fk) >= 0 (PSD); strict margins are already in F0.`,
    `${comment} Coordinates skipped by DSL guards or canonical fusion are already omitted.`,
    `${comment} Decision-vector mapping (${py ? "zero" : "one"}-based indices; matrix coordinates are row, column):`,
    ...Object.values(problem.variable_map).map((v) => {
      const shift = py ? 0 : 1;
      const coords = v.coords.map(([r, c]) => `(${num(r + shift)},${num(c + shift)})`).join(" ");
      return `${comment} ${label(v.name)}: x(${num(v.offset + shift)}..${num(v.offset + shift + v.size - 1)}), ${coords}${v.symmetric ? "; off-diagonal entries are mirrored" : ""}`;
    }),
    "",
  ];
  if (py) {
    lines.push(
      "import cvxpy as cp",
      "import numpy as np",
      "from scipy.sparse import coo_matrix",
      "",
      "BLOCKS = [",
      ...problem.blocks.map((b) => `    ${blockText(b, format)},`),
      "]",
      "",
      "def build_problem():",
      `    x = cp.Variable(${num(problem.n_vars)}, name="x")`,
      "    constraints = []",
      "    block_names = []",
      "    def append_block(block_id):",
      "        name, dim, f0, terms = BLOCKS[block_id]",
      "        f = cp.Constant(np.asarray(f0, dtype=float))",
      "        for k, rows, cols, values in terms:",
      "            fk = coo_matrix((values, (rows, cols)), shape=(dim, dim)).tocsc()",
      "            f = f + x[k] * fk",
      "        constraints.append(f >> 0)",
      "        block_names.append(name)",
      "",
    );
  } else {
    lines.push(
      `x = sdpvar(${num(problem.n_vars)}, 1);`,
      "Constraints = [];",
      "block_names = {};",
      "blocks = {",
      ...problem.blocks.map((b) => `    ${blockText(b, format)};`),
      "};",
      "",
    );
  }

  for (const { vars, tree } of groups.values()) {
    let indent = py ? "    " : "";
    lines.push(`${indent}${comment} ${vars.length ? `Canonical bindings: ${vars.map(label).join(", ")}.` : "Unquantified constraint."}`);
    lines.push(`${indent}level0 = ${treeText(tree, format)}${py ? "" : ";"}`);
    vars.forEach((_, depth) => {
      const cur = depth;
      const next = depth + 1;
      if (py) {
        lines.push(`${indent}for index${next}, level${next} in level${cur}:`);
      } else {
        lines.push(`${indent}for row${next} = 1:size(level${cur}, 1)`);
        lines.push(`${indent}    index${next} = level${cur}{row${next}, 1};`);
        lines.push(`${indent}    level${next} = level${cur}{row${next}, 2};`);
      }
      indent += "    ";
    });
    if (py) {
      lines.push(`${indent}for block_id in level${vars.length}:`, `${indent}    append_block(block_id)`, "");
    } else {
      for (const line of [
        `for block_id = level${vars.length}`,
        "    block = blocks{block_id};",
        "    name = block{1};",
        "    dim = block{2};",
        "    F = sparse(block{3});",
        "    terms = block{4};",
        "    for t = 1:numel(terms)",
        "        term = terms{t};",
        "        F = F + x(term{1}) * sparse(term{2}, term{3}, term{4}, dim, dim);",
        "    end",
        // A standalone constant inequality must remain a constraint, not a MATLAB logical.
        "    F = F + 0 * x(1) * speye(dim);",
        "    Constraints = [Constraints, F >= 0];",
        "    block_names{end + 1} = name;",
        "end",
      ]) lines.push(indent + line);
      for (let depth = vars.length - 1; depth >= 0; --depth) lines.push("    ".repeat(depth) + "end");
      lines.push("");
    }
  }
  if (py) {
    lines.push(
      `    objective = cp.Minimize(np.asarray(${vector(problem.c.data)}, dtype=float) @ x + ${num(problem.c0)})`,
      "    return cp.Problem(objective, constraints), x, constraints, block_names",
      "",
      "problem, x, constraints, block_names = build_problem()",
      "# To solve, call problem.solve(solver=...) with an installed SDP solver.",
    );
  } else {
    lines.push(
      `Objective = ${vector(problem.c.data)} * x + ${num(problem.c0)};`,
      "% To solve, call optimize(Constraints, Objective, sdpsettings('solver', '...')).",
    );
  }
  return lines.join("\n") + "\n";
}
