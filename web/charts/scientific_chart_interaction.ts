/** Share viewport transforms between SVG renderers and point inspection. */
import type { ChartViewport } from "./overlays.ts";
import type { BodeChartModel, NyquistChartModel, RootLocusChartModel } from "./scientific_chart.ts";
import { computeCenteredDiscreteBounds, computeSafeAxisBounds, type AxisBounds } from "./scientific_chart_primitives.ts";

export interface BodeDatatipInspection {
  sampleIndex: number;
  omega: number;
  mag_db: number;
  phase_deg: number;
  pxX: number;
  pxMagY: number;
  pxPhaseY: number;
}

export interface NyquistDatatipInspection {
  sampleIndex: number;
  omega: number;
  re: number;
  im: number;
  pxX: number;
  pxY: number;
  distance_to_critical_point: number;
  sensitivity_mag: number;
}

export interface RootLocusFrozenPole {
  branchIndex: number;
  real: number;
  imag: number;
  pxX: number;
  pxY: number;
}

export interface RootLocusDatatipInspection {
  gainIndex: number;
  branchIndex: number;
  gain_K: number;
  poles: RootLocusFrozenPole[];
}

export function computeBodeGeometry(
  model: BodeChartModel,
  options?: { widthPx?: number; heightPx?: number },
) {
  const widthPx = options?.widthPx ?? 640;
  const heightPx = options?.heightPx ?? 480;
  const padLeft = 64;
  const padRight = 24;
  const padTop = 36;
  const plotW = widthPx - padLeft - padRight;
  const subH = Math.floor((heightPx - padTop - 70) / 2);
  const gap = 24;
  const magTop = padTop;
  const phaseTop = magTop + subH + gap;

  const omegas = model.omega.filter((w) => Number.isFinite(w) && w > 0);
  const minW = omegas.length > 0 ? Math.min(...omegas) : 0.01;
  const maxW = omegas.length > 0 ? Math.max(...omegas) : 100;
  const logMinW = Math.log10(minW);
  const logMaxW = Math.log10(maxW);
  const logSpanW = Math.max(1e-4, logMaxW - logMinW);

  const toPxX = (w: number) => {
    const logW = Math.log10(Math.max(minW, w));
    return padLeft + ((logW - logMinW) / logSpanW) * plotW;
  };

  const magBounds = computeSafeAxisBounds(model.mag_db, 0.1);
  const phaseBounds = computeSafeAxisBounds(model.phase_deg, 0.1);

  const toPxMagY = (db: number) =>
    magTop + ((magBounds.max - db) / Math.max(1e-4, magBounds.span)) * subH;
  const toPxPhaseY = (deg: number) =>
    phaseTop + ((phaseBounds.max - deg) / Math.max(1e-4, phaseBounds.span)) * subH;

  return {
    widthPx,
    heightPx,
    padLeft,
    padRight,
    padTop,
    plotW,
    subH,
    gap,
    magTop,
    phaseTop,
    minW,
    maxW,
    logMinW,
    logMaxW,
    logSpanW,
    magBounds,
    phaseBounds,
    toPxX,
    toPxMagY,
    toPxPhaseY,
  };
}

export function inspectBodeAtSvgPoint(
  model: BodeChartModel,
  svgX: number,
  options?: { widthPx?: number; heightPx?: number },
): BodeDatatipInspection | null {
  if (!Number.isFinite(svgX)) return null;
  const count = Math.min(model.omega.length, model.mag_db.length, model.phase_deg.length);
  if (count === 0) return null;

  const geom = computeBodeGeometry(model, options);
  let bestIdx = -1;
  let bestDist = Number.POSITIVE_INFINITY;
  let bestPxX = 0;

  for (let i = 0; i < count; i += 1) {
    const w = model.omega[i];
    const mag = model.mag_db[i];
    const phase = model.phase_deg[i];
    if (!Number.isFinite(w) || w <= 0 || !Number.isFinite(mag) || !Number.isFinite(phase)) {
      continue;
    }
    const pxX = geom.toPxX(w);
    const dist = Math.abs(pxX - svgX);
    if (dist < bestDist) {
      bestDist = dist;
      bestIdx = i;
      bestPxX = pxX;
    }
  }

  if (bestIdx < 0) return null;
  return {
    sampleIndex: bestIdx,
    omega: model.omega[bestIdx],
    mag_db: model.mag_db[bestIdx],
    phase_deg: model.phase_deg[bestIdx],
    pxX: bestPxX,
    pxMagY: geom.toPxMagY(model.mag_db[bestIdx]),
    pxPhaseY: geom.toPxPhaseY(model.phase_deg[bestIdx]),
  };
}

export function nyquistCriticalReal(model: NyquistChartModel): number {
  return model.contour?.critical_point.real ?? (model.feedback_sign === "positive" ? 1 : -1);
}

export function nyquistDatatipSeries(model: NyquistChartModel) {
  const frequency = model.contour?.segments.filter((segment) => segment.kind === "frequency" && segment.omega !== null);
  if (!frequency?.length) return model;
  return {
    re: frequency.flatMap((segment) => segment.real),
    im: frequency.flatMap((segment) => segment.imag),
    omega: frequency.flatMap((segment) => segment.omega ?? []),
  };
}

export function computeNyquistGeometry(
  model: NyquistChartModel,
  options?: { widthPx?: number; heightPx?: number },
) {
  const widthPx = options?.widthPx ?? 640;
  const heightPx = options?.heightPx ?? 400;
  const padLeft = 64;
  const padRight = 24;
  const padTop = 36;
  const padBottom = 48;
  const plotW = widthPx - padLeft - padRight;
  const plotH = heightPx - padTop - padBottom;

  // Supplemental segments share the viewport of the regular frequency trace.
  // In particular, the image of an indentation can grow as its radius tends to zero.
  const magnitudes = model.re.map((real, i) => Math.hypot(real, model.im[i]));
  const hasIndentations = model.contour?.segments.some((segment) => segment.kind === "indentation");
  const ordered = hasIndentations ? magnitudes.filter(Number.isFinite).sort((a, b) => a - b) : [];
  const limit = ordered.length >= 10 ? Math.max(2, 2 * ordered[Math.floor(0.9 * (ordered.length - 1))]) : Infinity;
  const allRe = [-1, 0, 1];
  const allIm = [-1, 0, 1];
  magnitudes.forEach((magnitude, i) => {
    if (Number.isFinite(magnitude) && magnitude <= limit) {
      allRe.push(model.re[i]);
      allIm.push(model.im[i]);
      if (model.contour?.segments.length) allIm.push(-model.im[i]);
    }
  });
  const xBounds = computeSafeAxisBounds(allRe, 0.15);
  const yBounds = computeSafeAxisBounds(allIm, 0.15);

  const toPxX = (r: number) =>
    padLeft + ((r - xBounds.min) / Math.max(1e-4, xBounds.span)) * plotW;
  const toPxY = (i: number) =>
    padTop + ((yBounds.max - i) / Math.max(1e-4, yBounds.span)) * plotH;

  return {
    widthPx,
    heightPx,
    padLeft,
    padRight,
    padTop,
    padBottom,
    plotW,
    plotH,
    xBounds,
    yBounds,
    toPxX,
    toPxY,
  };
}

export function inspectNyquistAtSvgPoint(
  model: NyquistChartModel,
  svgX: number,
  svgY: number,
  options?: { widthPx?: number; heightPx?: number },
): NyquistDatatipInspection | null {
  if (!Number.isFinite(svgX) || !Number.isFinite(svgY)) return null;
  const { re, im, omega } = nyquistDatatipSeries(model);
  const count = Math.min(omega.length, re.length, im.length);
  if (count === 0) return null;

  const geom = computeNyquistGeometry(model, options);
  let bestIdx = -1;
  let bestDist2 = Number.POSITIVE_INFINITY;
  let bestPxX = 0;
  let bestPxY = 0;

  for (let i = 0; i < count; i += 1) {
    const r = re[i];
    const j = im[i];
    const w = omega[i];
    if (!Number.isFinite(r) || !Number.isFinite(j) || !Number.isFinite(w)) continue;
    if (r < geom.xBounds.min || r > geom.xBounds.max || j < geom.yBounds.min || j > geom.yBounds.max) continue;
    const pxX = geom.toPxX(r);
    const pxY = geom.toPxY(j);
    const d2 = (pxX - svgX) ** 2 + (pxY - svgY) ** 2;
    if (d2 < bestDist2) {
      bestDist2 = d2;
      bestIdx = i;
      bestPxX = pxX;
      bestPxY = pxY;
    }
  }

  if (bestIdx < 0) return null;
  const bestRe = re[bestIdx];
  const bestIm = im[bestIdx];
  const distance = Math.hypot(bestRe - nyquistCriticalReal(model), bestIm);
  const sensitivityMag =
    distance > 1e-12 ? 1 / distance : Number.POSITIVE_INFINITY;
  return {
    sampleIndex: bestIdx,
    omega: omega[bestIdx],
    re: bestRe,
    im: bestIm,
    pxX: bestPxX,
    pxY: bestPxY,
    distance_to_critical_point: distance,
    sensitivity_mag: sensitivityMag,
  };
}

export function computeRootLocusGeometry(
  model: RootLocusChartModel,
  options?: { widthPx?: number; heightPx?: number },
) {
  const widthPx = options?.widthPx ?? 640;
  const heightPx = options?.heightPx ?? 420;
  const padLeft = 64;
  const padRight = 24;
  const padTop = 36;
  const padBottom = 48;
  const plotW = widthPx - padLeft - padRight;
  const plotH = heightPx - padTop - padBottom;

  const allRe: number[] = [0];
  const allIm: number[] = [0];
  if (model.open_loop_poles) {
    allRe.push(...model.open_loop_poles.real);
    allIm.push(...model.open_loop_poles.imag);
  }
  if (model.open_loop_zeros) {
    allRe.push(...model.open_loop_zeros.real);
    allIm.push(...model.open_loop_zeros.imag);
  }
  for (const b of model.branches) {
    allRe.push(...b.real.filter(Number.isFinite));
    allIm.push(...b.imag.filter(Number.isFinite));
  }

  let xBounds: AxisBounds;
  let yBounds: AxisBounds;
  if (model.dt !== null) {
    const centered = computeCenteredDiscreteBounds(allRe, allIm, plotW, plotH);
    xBounds = centered.xBounds;
    yBounds = centered.yBounds;
  } else {
    xBounds = computeSafeAxisBounds(allRe, 0.15);
    yBounds = computeSafeAxisBounds(allIm, 0.15);
  }

  const vp: ChartViewport = {
    widthPx,
    heightPx,
    padLeftPx: padLeft,
    padRightPx: padRight,
    padTopPx: padTop,
    padBottomPx: padBottom,
    xMin: xBounds.min,
    xMax: xBounds.max,
    yMin: yBounds.min,
    yMax: yBounds.max,
  };

  const toPxX = (r: number) =>
    padLeft + ((r - xBounds.min) / Math.max(1e-4, xBounds.span)) * plotW;
  const toPxY = (i: number) =>
    padTop + ((yBounds.max - i) / Math.max(1e-4, yBounds.span)) * plotH;

  return {
    widthPx,
    heightPx,
    padLeft,
    padRight,
    padTop,
    padBottom,
    plotW,
    plotH,
    vp,
    toPxX,
    toPxY,
  };
}

export function inspectRootLocusAtSvgPoint(
  model: RootLocusChartModel,
  svgX: number,
  svgY: number,
  options?: { widthPx?: number; heightPx?: number },
): RootLocusDatatipInspection | null {
  if (!Number.isFinite(svgX) || !Number.isFinite(svgY)) return null;
  if (model.gains.length === 0 || model.branches.length === 0) return null;

  const geom = computeRootLocusGeometry(model, options);
  let bestBranchIdx = -1;
  let bestGainIdx = -1;
  let bestDist2 = Number.POSITIVE_INFINITY;

  for (let bIdx = 0; bIdx < model.branches.length; bIdx += 1) {
    const b = model.branches[bIdx];
    const nSteps = Math.min(model.gains.length, b.real.length, b.imag.length);
    for (let kIdx = 0; kIdx < nSteps; kIdx += 1) {
      const re = b.real[kIdx];
      const im = b.imag[kIdx];
      const kVal = model.gains[kIdx];
      if (!Number.isFinite(re) || !Number.isFinite(im) || !Number.isFinite(kVal)) continue;
      const pxX = geom.toPxX(re);
      const pxY = geom.toPxY(im);
      const d2 = (pxX - svgX) ** 2 + (pxY - svgY) ** 2;
      if (d2 < bestDist2) {
        bestDist2 = d2;
        bestBranchIdx = bIdx;
        bestGainIdx = kIdx;
      }
    }
  }

  if (bestGainIdx < 0 || bestBranchIdx < 0) return null;

  const poles: RootLocusFrozenPole[] = [];
  for (let bIdx = 0; bIdx < model.branches.length; bIdx += 1) {
    const b = model.branches[bIdx];
    if (bestGainIdx < b.real.length && bestGainIdx < b.imag.length) {
      const re = b.real[bestGainIdx];
      const im = b.imag[bestGainIdx];
      if (Number.isFinite(re) && Number.isFinite(im)) {
        poles.push({
          branchIndex: bIdx,
          real: re,
          imag: im,
          pxX: geom.toPxX(re),
          pxY: geom.toPxY(im),
        });
      }
    }
  }

  return {
    gainIndex: bestGainIdx,
    branchIndex: bestBranchIdx,
    gain_K: model.gains[bestGainIdx],
    poles,
  };
}
