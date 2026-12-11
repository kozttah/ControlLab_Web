/** Shared numeric geometry, labels and series styles for scientific charts. */
import { formatNumericDisplay } from "../app/accessibility.ts";
import type { ResultVerificationIndicator } from "../app/tool_descriptor.ts";

export type PointMarkerShape =
  | "circle"
  | "cross"
  | "diamond"
  | "triangle"
  | "square";

export const SERIES_DASH_PATTERNS: readonly string[] = [
  "",
  "6 3",
  "2 2",
  "8 3 2 3",
  "10 2 2 2",
  "4 2",
];

export const SERIES_MARKER_SHAPES: readonly PointMarkerShape[] = [
  "circle",
  "square",
  "triangle",
  "diamond",
  "cross",
];

export interface AxisBounds {
  min: number;
  max: number;
  span: number;
  isConstant: boolean;
}

/**
 * Calcula limites seguros para qualquer conjunto de valores (inclusive arrays
 * vazios ou com todos os elementos idênticos/constantes), evitando divisão por zero
 * e coordenadas NaN/Infinity em SVG.
 */
export function computeSafeAxisBounds(
  values: readonly number[],
  paddingRatio = 0.12,
): AxisBounds {
  const finiteVals = values.filter((v) => typeof v === "number" && Number.isFinite(v));
  if (finiteVals.length === 0) {
    return { min: -1, max: 1, span: 2, isConstant: true };
  }
  let min = finiteVals[0];
  let max = finiteVals[0];
  for (let i = 1; i < finiteVals.length; i += 1) {
    const v = finiteVals[i];
    if (v < min) min = v;
    if (v > max) max = v;
  }
  const rawSpan = max - min;
  if (rawSpan <= 1e-12) {
    const center = min;
    const pad = Math.max(0.5, Math.abs(center) * 0.15);
    return {
      min: center - pad,
      max: center + pad,
      span: 2 * pad,
      isConstant: true,
    };
  }
  const pad = rawSpan * Math.max(0.02, paddingRatio);
  return {
    min: min - pad,
    max: max + pad,
    span: rawSpan + 2 * pad,
    isConstant: false,
  };
}

export function formatAxisTickLabel(v: number, decimals: number): string {
  const cleaned = Number.isFinite(v) && Math.abs(v) < 1e-12 ? 0 : v;
  return formatNumericDisplay(cleaned, decimals);
}

export function formatChartHeadingTitle(
  title: string,
  seriesSemantics: ResultVerificationIndicator,
): string {
  if (seriesSemantics === "preview") {
    return `${title} (Pré-visualização)`;
  }
  return title;
}

export function computeCenteredDiscreteBounds(
  allRe: readonly number[],
  allIm: readonly number[],
  plotW: number,
  plotH: number,
): { xBounds: AxisBounds; yBounds: AxisBounds } {
  let maxAbs = 1.25;
  for (const v of allRe) {
    if (Number.isFinite(v) && Math.abs(v) > 1.15) {
      maxAbs = Math.max(maxAbs, Math.abs(v) * 1.12);
    }
  }
  for (const v of allIm) {
    if (Number.isFinite(v) && Math.abs(v) > 1.15) {
      maxAbs = Math.max(maxAbs, Math.abs(v) * 1.12);
    }
  }
  const safeW = Math.max(1, plotW);
  const safeH = Math.max(1, plotH);
  let xHalf: number;
  let yHalf: number;
  if (safeW >= safeH) {
    yHalf = maxAbs;
    xHalf = maxAbs * (safeW / safeH);
  } else {
    xHalf = maxAbs;
    yHalf = maxAbs * (safeH / safeW);
  }
  return {
    xBounds: { min: -xHalf, max: xHalf, span: 2 * xHalf, isConstant: false },
    yBounds: { min: -yHalf, max: yHalf, span: 2 * yHalf, isConstant: false },
  };
}
