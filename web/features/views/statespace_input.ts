/** Normalize JSON and localized state-space inputs before UI orchestration. */
import { parseDecimalInput, numericInputTokens } from "../../app/decimal_input.ts";
import { ControlLabBridgeError, isPlainObject, type RealTensor } from "../../bridge/protocol.ts";
import type { CanonicalStateSpaceModel } from "../lqr_workspace.ts";

export function makeFloat64Tensor(shape: number[], data: number[]): RealTensor {
  return { shape, dtype: "float64", order: "C", data };
}

function isNumberMatrix2D(val: unknown): val is number[][] {
  return (
    Array.isArray(val) &&
    val.length > 0 &&
    val.every(
      (row) =>
        Array.isArray(row) &&
        row.length === (val[0] as unknown[]).length &&
        row.every((item) => typeof item === "number" && Number.isFinite(item)),
    )
  );
}

function matrix2DToTensor(mat: number[][]): RealTensor {
  const rows = mat.length;
  const cols = mat[0]?.length ?? 0;
  return makeFloat64Tensor([rows, cols], mat.flat());
}

export function normalizePlantJsonInput(
  raw: unknown,
  currentPlant: CanonicalStateSpaceModel,
): CanonicalStateSpaceModel {
  if (
    raw &&
    typeof raw === "object" &&
    !("matrices" in raw) &&
    "A" in raw &&
    "B" in raw &&
    "C" in raw &&
    "D" in raw
  ) {
    const obj = raw as Record<string, unknown>;
    if (
      isNumberMatrix2D(obj.A) &&
      isNumberMatrix2D(obj.B) &&
      isNumberMatrix2D(obj.C) &&
      isNumberMatrix2D(obj.D)
    ) {
      const n = obj.A.length;
      const m = obj.B[0]?.length ?? 1;
      const p = obj.C.length;
      const dt = obj.dt === undefined ? currentPlant.dt : (obj.dt as number | null);
      return {
        schema_version: "1.0.0",
        id: typeof obj.id === "string" && obj.id.trim() ? obj.id : currentPlant.id,
        revision: currentPlant.revision + 1,
        kind: "StateSpace",
        dt,
        state_names: Array.from({ length: n }, (_, i) => `x${i + 1}`),
        input_names: Array.from({ length: m }, (_, i) => `u${i + 1}`),
        output_names: Array.from({ length: p }, (_, i) => `y${i + 1}`),
        matrices: {
          A: matrix2DToTensor(obj.A),
          B: matrix2DToTensor(obj.B),
          C: matrix2DToTensor(obj.C),
          D: matrix2DToTensor(obj.D),
        },
        units: {
          time: currentPlant.units.time,
          states: Array.from({ length: n }, () => ""),
          inputs: Array.from({ length: m }, () => ""),
          outputs: Array.from({ length: p }, () => ""),
        },
        provenance: { source: "ui_json_simple" },
      };
    }
  }
  return raw as CanonicalStateSpaceModel;
}

export function normalizeWeightsJsonInput(
  raw: unknown,
): { Q?: RealTensor; R?: RealTensor; x0?: RealTensor; feedbackSign?: "negative" | "positive" } {
  if (!raw || typeof raw !== "object") {
    return raw as { Q?: RealTensor; R?: RealTensor; x0?: RealTensor };
  }
  const obj = raw as Record<string, unknown>;
  const out: {
    Q?: RealTensor;
    R?: RealTensor;
    x0?: RealTensor;
    feedbackSign?: "negative" | "positive";
  } = {};
  if (obj.Q !== undefined) {
    out.Q = isNumberMatrix2D(obj.Q) ? matrix2DToTensor(obj.Q) : (obj.Q as RealTensor);
  }
  if (obj.R !== undefined) {
    out.R = isNumberMatrix2D(obj.R) ? matrix2DToTensor(obj.R) : (obj.R as RealTensor);
  }
  if (obj.x0 !== undefined) {
    if (
      Array.isArray(obj.x0) &&
      obj.x0.length > 0 &&
      obj.x0.every((v) => typeof v === "number" && Number.isFinite(v))
    ) {
      out.x0 = makeFloat64Tensor([obj.x0.length, 1], [...obj.x0]);
    } else if (isNumberMatrix2D(obj.x0)) {
      out.x0 = matrix2DToTensor(obj.x0);
    } else {
      out.x0 = obj.x0 as RealTensor;
    }
  }
  if (obj.feedbackSign === "positive" || obj.feedbackSign === "negative") {
    out.feedbackSign = obj.feedbackSign;
  }
  return out;
}

export type ObserverMode = "kalman_lqg" | "luenberger";

export function parseObserverPolesInput(
  raw: string,
): Array<{ real: number; imag: number }> {
  const tokens = raw
    .split(/;|,(?=\s)/u)
    .map((t) => t.replace(/\s+/g, ""))
    .filter((t) => t.length > 0);
  if (tokens.length === 0) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "Informe os polos desejados do observador (ex: -4; -5).",
    );
  }
  return tokens.map((tok) => {
    const normalized = tok.replace(/i/gi, "j").replace(/,/g, ".");
    if (!normalized.includes("j")) {
      const re = Number(normalized);
      if (!Number.isFinite(re)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Polo inválido para observador: '${tok}'.`,
        );
      }
      return { real: re, imag: 0 };
    }
    // Match optional real part followed by signed imaginary part ending in 'j', or pure imaginary
    const match = normalized.match(/^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)?([+-]?(?:\d+\.?\d*|\.\d+)?(?:[eE][+-]?\d+)?)j$/);
    if (!match) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Polo complexo inválido para observador: '${tok}'. Use ex: -3+2j; -3-2j.`,
      );
    }
    const rePart = match[1];
    const imPart = match[2];
    let real = 0;
    let imagStr = imPart;
    if (rePart && (imPart === "+" || imPart === "-")) {
      imagStr = `${imPart}1`;
      real = Number(rePart);
    } else if (rePart && (imPart.startsWith("+") || imPart.startsWith("-"))) {
      real = Number(rePart);
    } else if (rePart && !imPart) {
      // Pure imaginary like "2j" or "-2j" captured in group 1
      imagStr = rePart;
      real = 0;
    } else if (rePart) {
      real = Number(rePart);
    }
    if (imagStr === "" || imagStr === "+") imagStr = "1";
    if (imagStr === "-") imagStr = "-1";
    const imag = Number(imagStr);
    if (!Number.isFinite(real) || !Number.isFinite(imag)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Polo complexo inválido para observador: '${tok}'.`,
      );
    }
    return { real, imag };
  });
}

export function parseNumericVectorInput(
  raw: string,
  expectedLen: number,
  label: string,
): number[] {
  const text = raw.trim();
  if (text.startsWith("[") && text.endsWith("]")) {
    // Explicit JSON vectors retain JSON comma semantics.
    try {
      const json: unknown = JSON.parse(text);
      if (Array.isArray(json) && json.length && json.every((value) => typeof value === "number" && Number.isFinite(value)) &&
          (expectedLen === 0 || expectedLen === json.length)) return json as number[];
    } catch { /* A bracketed localized vector still uses the loose grammar below. */ }
  }
  const cleaned = text.replace(/[\[\]]/g, "").trim();
  if (cleaned.length === 0) {
    return new Array<number>(expectedLen).fill(0);
  }
  const tokens = numericInputTokens(cleaned)
    .map((t) => t.trim())
    .filter((t) => t.length > 0);
  const vals = tokens.map((tok) => {
    const v = parseDecimalInput(tok);
    if (!Number.isFinite(v)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Valor numérico inválido em ${label}: '${tok}'.`,
      );
    }
    return v;
  });
  if (expectedLen > 0 && vals.length !== expectedLen) {
    throw new ControlLabBridgeError(
      "DIMENSION_MISMATCH",
      `${label} deve ter ${expectedLen} elemento(s), recebido ${vals.length}.`,
    );
  }
  return vals;
}

export function extractRealTensorFromUnknown(raw: unknown): RealTensor | null {
  if (
    isPlainObject(raw) &&
    Array.isArray(raw.shape) &&
    Array.isArray(raw.data)
  ) {
    return {
      shape: (raw.shape as unknown[]).map((s) => Number(s)),
      dtype: "float64",
      order: "C",
      data: (raw.data as unknown[]).map((v) => Number(v)),
    };
  }
  if (isNumberMatrix2D(raw)) {
    return matrix2DToTensor(raw);
  }
  return null;
}
