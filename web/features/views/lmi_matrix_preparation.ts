/** Matrix and observer DTO preparation; no DOM, workspace state or RPC dispatch. */
import { parseDecimalInput } from "../../app/decimal_input.ts";
import { ControlLabBridgeError, isPlainObject } from "../../bridge/protocol.ts";

export function extractRealTensor2D(
  raw: unknown,
): { rows: number; cols: number; data: number[] } | null {
  if (!isPlainObject(raw) || !Array.isArray(raw.data) || !Array.isArray(raw.shape)) {
    return null;
  }
  const shape = raw.shape as number[];
  const rows = Number(shape[0] ?? 1);
  const cols = Number(shape[1] ?? (raw.data as number[]).length);
  if (!Number.isInteger(rows) || !Number.isInteger(cols) || rows < 1 || cols < 1) {
    return null;
  }
  return {
    rows,
    cols,
    data: (raw.data as unknown[]).map((v) => Number(v)),
  };
}

export function parseDeltaMatrixListJson(text: string): number[][][] | null {
  const trimmed = text.trim();
  if (!trimmed) return null;
  try {
    const parsed = JSON.parse(trimmed) as unknown;
    if (!Array.isArray(parsed) || parsed.length === 0) return null;
    const mats: number[][][] = [];
    for (const item of parsed) {
      if (!Array.isArray(item) || item.length === 0 || !Array.isArray(item[0])) {
        return null;
      }
      const rows = (item as unknown[][]).map((row) => row.map((v) => Number(v)));
      if (rows.some((r) => r.length !== rows[0].length || r.some((v) => !Number.isFinite(v)))) {
        return null;
      }
      mats.push(rows);
    }
    return mats;
  } catch {
    return null;
  }
}

export function coerceMatrixList3D(raw: unknown): number[][][] | null {
  if (!Array.isArray(raw) || raw.length === 0) return null;
  const out: number[][][] = [];
  for (const item of raw) {
    if (Array.isArray(item) && item.length > 0 && Array.isArray(item[0])) {
      const mat = (item as unknown[][]).map((r) => r.map((v) => Number(v)));
      if (mat.some((r) => r.length !== mat[0].length || r.some((v) => !Number.isFinite(v)))) {
        return null;
      }
      out.push(mat);
    } else {
      const t = extractRealTensor2D(item);
      if (!t) return null;
      const mat: number[][] = [];
      for (let r = 0; r < t.rows; r += 1) {
        mat.push(t.data.slice(r * t.cols, (r + 1) * t.cols));
      }
      out.push(mat);
    }
  }
  return out;
}

export function averageMatrixList(mats: readonly number[][][], rows: number, cols: number): number[][] {
  const acc: number[][] = Array.from({ length: rows }, () => Array(cols).fill(0));
  if (mats.length === 0) return acc;
  for (const m of mats) {
    for (let r = 0; r < rows; r += 1) {
      for (let c = 0; c < cols; c += 1) {
        acc[r][c] += Number(m[r]?.[c] ?? 0);
      }
    }
  }
  const inv = 1 / mats.length;
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      acc[r][c] *= inv;
    }
  }
  return acc;
}

export function buildCanonicalObserverDynamicController(params: {
  id: string;
  revision: number;
  dt: number | null;
  n: number;
  m: number;
  p: number;
  stateNames: readonly string[];
  AmVertices: readonly number[][][];
  BmVertices: readonly number[][][];
  CmVertices: readonly number[][][];
  gainsL: readonly number[][][];
  provenance: Record<string, unknown>;
}): Record<string, unknown> {
  const { id, revision, dt, n, m, p, stateNames, AmVertices, BmVertices, CmVertices, gainsL, provenance } = params;
  const AmNom = averageMatrixList(AmVertices, n, n);
  const BmNom = averageMatrixList(BmVertices, n, m);
  const CmNom = averageMatrixList(CmVertices, p, n);
  const LNom = averageMatrixList(gainsL, n, p);

  const acData: number[] = [];
  for (let i = 0; i < n; i += 1) {
    for (let j = 0; j < n; j += 1) {
      let lc = 0;
      for (let k = 0; k < p; k += 1) {
        lc += LNom[i][k] * CmNom[k][j];
      }
      acData.push(AmNom[i][j] - lc);
    }
  }

  const bcCols = p + m;
  const bcData: number[] = [];
  for (let i = 0; i < n; i += 1) {
    for (let k = 0; k < p; k += 1) bcData.push(LNom[i][k]);
    for (let k = 0; k < m; k += 1) bcData.push(BmNom[i][k]);
  }

  const ccData: number[] = [];
  for (let i = 0; i < n; i += 1) {
    for (let j = 0; j < n; j += 1) {
      ccData.push(i === j ? 1.0 : 0.0);
    }
  }

  return {
    schema_version: "1.0.0",
    id,
    revision,
    kind: "DynamicController",
    feedback_sign: "negative",
    dt,
    Ac: { shape: [n, n], dtype: "float64", order: "C", data: acData },
    Bc: { shape: [n, bcCols], dtype: "float64", order: "C", data: bcData },
    Cc: { shape: [n, n], dtype: "float64", order: "C", data: ccData },
    Dc: { shape: [n, bcCols], dtype: "float64", order: "C", data: Array(n * bcCols).fill(0.0) },
    ports: {
      inputs: [
        { name: "y", role: "y", size: p },
        { name: "u", role: "u_ff", size: m },
      ],
      outputs: [{ name: "x_hat", role: "aux", size: n }],
    },
    interconnection_scheme: "observer_based",
    initial_state: { shape: [n], dtype: "float64", order: "C", data: Array(n).fill(0.0) },
    state_names: stateNames.map((s) => `${s}_hat`),
    provenance,
  };
}

export function parseOptionalNumericMatrix2D(raw: string, label: string): number[][] | undefined {
  const trimmed = raw.trim();
  if (!trimmed) return undefined;
  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    throw new ControlLabBridgeError("VALIDATION_ERROR", `${label}: JSON inválido.`);
  }
  if (
    !Array.isArray(parsed) ||
    parsed.length === 0 ||
    !parsed.every(
      (row) =>
        Array.isArray(row) &&
        row.length === (parsed[0] as unknown[]).length &&
        row.length > 0 &&
        row.every((v) => typeof v === "number" && Number.isFinite(v)),
    )
  ) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${label}: informe uma matriz 2D JSON de números finitos (ex: [[1, 0]]).`,
    );
  }
  return parsed as number[][];
}

export function parseOptionalIntegralGainsJson(
  raw: string,
  label: string,
): number[][] | number[][][] | undefined {
  const trimmed = raw.trim();
  if (!trimmed) return undefined;
  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    throw new ControlLabBridgeError("VALIDATION_ERROR", `${label}: JSON inválido.`);
  }
  if (!Array.isArray(parsed) || parsed.length === 0) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${label}: informe uma matriz 2D ou lista 3D de ganhos integrais JSON.`,
    );
  }
  const is2D = (item: unknown): item is number[][] =>
    Array.isArray(item) &&
    item.length > 0 &&
    item.every(
      (row) =>
        Array.isArray(row) &&
        row.length === (item[0] as unknown[]).length &&
        row.length > 0 &&
        row.every((v) => typeof v === "number" && Number.isFinite(v)),
    );
  if (is2D(parsed)) return parsed;
  if (parsed.every((mat) => is2D(mat))) return parsed as number[][][];
  throw new ControlLabBridgeError(
    "VALIDATION_ERROR",
    `${label}: formato inválido; use matriz 2D ([[...]]) ou lista 3D por regra ([[[...]], ...]).`,
  );
}

export function parseOptionalVectorSpaces(raw: string, label: string): number[] | undefined {
  const trimmed = raw.trim();
  if (!trimmed) return undefined;
  const tokens = trimmed
    .replace(/^\[|\]$/g, "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (tokens.length === 0) return undefined;
  const nums = tokens.map((t) => parseDecimalInput(t));
  if (nums.some((v) => !Number.isFinite(v))) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${label}: todos os valores devem ser números finitos.`,
    );
  }
  return nums;
}
