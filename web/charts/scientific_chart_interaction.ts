/** Share viewport transforms between SVG renderers and point inspection. */
import type { ChartViewport } from "./overlays.ts";
import type { BodeChartModel, NyquistChartModel, RootLocusChartModel } from "./scientific_chart.ts";
import { computeSafeAxisBounds, type AxisBounds } from "./scientific_chart_primitives.ts";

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
  const frequency = model.contour?.segments.filter((segment) => segment.kind === "frequency" && segment.omega != null);
  if (!frequency?.length) return model;
  return {
    re: frequency.flatMap((segment) => segment.real),
    im: frequency.flatMap((segment) => segment.imag),
    omega: frequency.flatMap((segment) => segment.omega ?? []),
  };
}

// The real and imaginary axes must share one physical scale.
export function planeBounds(model: Pick<NyquistChartModel, "zoom" | "panX" | "panY">, re: number[], im: number[], w: number, h: number) {
  const x = computeSafeAxisBounds(re, 0.125);
  const y = computeSafeAxisBounds(im, 0.125);
  const zoom = Number.isFinite(model.zoom) && model.zoom! > 0 ? model.zoom! : 1;
  // For an axis-aligned curve the constant axis should not impose a
  // one-unit minimum span on a response with a much smaller gain.
  const units = Math.max(
    x.isConstant && !y.isConstant ? 0 : x.span / w,
    y.isConstant && !x.isConstant ? 0 : y.span / h,
  ) / zoom;
  function axis(bounds: AxisBounds, span: number, pan = 0): AxisBounds {
    const center = (bounds.min + bounds.max) / 2 + span * (Number.isFinite(pan) ? pan : 0);
    return { min: center - span / 2, max: center + span / 2, span, isConstant: false };
  }
  return { xBounds: axis(x, units * w, model.panX), yBounds: axis(y, units * h, model.panY) };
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

  const curveOnly = model.viewMode === "curve";
  const allRe: number[] = curveOnly ? [] : [-1, 1];
  const allIm: number[] = curveOnly ? [] : [-1, 1];
  const segments = model.contour?.segments;
  // Fit regular curves even at high gain. Only a detour around a pole
  // warrants cropping its unbounded image to preserve the critical region.
  if (curveOnly || model.viewMode === "full" || !segments?.some(segment => segment.kind === "indentation")) {
    for (const segment of segments?.length ? segments : [{real: model.re, imag: model.im}]) {
      for (const r of segment.real) allRe.push(r);
      for (const j of segment.imag) allIm.push(j);
    }
  }
  const { xBounds, yBounds } = planeBounds(model, allRe, allIm, plotW, plotH);

  const toPxX = (r: number) =>
    padLeft + ((r - xBounds.min) / xBounds.span) * plotW;
  const toPxY = (i: number) =>
    padTop + ((yBounds.max - i) / yBounds.span) * plotH;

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
  const discrete = model.dt !== null;
  if (discrete) {
    allRe.push(-1, 1);
    allIm.push(-1, 1);
  }
  if (!discrete || model.viewMode === "full") {
    for (const points of [model.open_loop_poles, model.open_loop_zeros]) {
      if (!points) continue;
      allRe.push(...points.real);
      allIm.push(...points.imag);
    }
    for (const point of model.stability_crossings) {
      const crossing = point as {pole_real?: number; pole_imag?: number} | null;
      allRe.push(crossing?.pole_real ?? 0);
      allIm.push(crossing?.pole_imag ?? 0);
    }
    for (const b of model.branches) {
      if (model.viewMode === "full") {
        for (const r of b.real) allRe.push(r);
        for (const j of b.imag) allIm.push(j);
      } else {
        allRe.push(b.real[0]);
        allIm.push(b.imag[0]);
      }
    }
  }
  const { xBounds, yBounds } = planeBounds(model, allRe, allIm, plotW, plotH);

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
    padLeft + ((r - xBounds.min) / xBounds.span) * plotW;
  const toPxY = (i: number) =>
    padTop + ((yBounds.max - i) / yBounds.span) * plotH;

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
    xBounds,
    yBounds,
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
      if (re < geom.vp.xMin || re > geom.vp.xMax || im < geom.vp.yMin || im > geom.vp.yMax) continue;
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
