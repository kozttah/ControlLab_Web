/** F9 references for CL-UX-DIR-001 §9.2–9.2.1, measured from rendered SVG. */
import assert from "node:assert/strict";
import test from "node:test";

import { createSecondOrderRegionOverlay } from "../../web/charts/overlays.ts";
import {
  buildNyquistChartModel,
  buildRootLocusChartModel,
  inspectNyquistAtSvgPoint,
  renderNyquistSvg,
  renderRootLocusSvg,
} from "../../web/charts/scientific_chart.ts";

function near(value, expected, atol, label) {
  assert.ok(Math.abs(value - expected) <= atol, `${label}: ${value} vs ${expected}, tolerance ${atol}`);
}

function element(svg, name, marker) {
  const tags = [...svg.matchAll(new RegExp(`<${name}\\b[^>]*>`, "g"))].map(([tag]) => tag);
  const tag = tags.find(mark => mark.includes(marker));
  assert.ok(tag, `missing <${name}> marked ${marker}`);
  return Object.fromEntries([...tag.matchAll(/([\w-]+)="([^"]*)"/g)].map(([, key, value]) =>
    [key, value]));
}

function points(path) {
  return [...path.matchAll(/[ML]\s*(-?\d+(?:\.\d+)?)[,\s]+(-?\d+(?:\.\d+)?)/g)]
    .map(([, x, y]) => [Number(x), Number(y)]);
}

function remapToPlane([x, y], center, scale) {
  return [(x - center[0]) / scale[0], (center[1] - y) / scale[1]];
}

const dt = 0.27;
const zeta = 0.56;
const wn = 5.4;
const settlingTime = 1.6;
const overlays = [
  createSecondOrderRegionOverlay({ id: "damping", zetaMin: zeta, dt }),
  createSecondOrderRegionOverlay({ id: "frequency", wnMin: wn, dt }),
  createSecondOrderRegionOverlay({ id: "settling", maxSettlingTimeS: settlingTime, dt }),
];
const revisions = { model_revision: 1, project_revision: 1, provenance: null };

function renderedRootLocus() {
  const width = 930;
  const height = 411;
  const model = buildRootLocusChartModel({
    ...revisions,
    gains: [0, 1],
    branches: [{ real: [0, 1.6], imag: [0, 0.73] }],
    overlays,
    dt,
  });
  return renderRootLocusSvg(model, { widthPx: width, heightPx: height });
}

function discreteGeometry(svg) {
  const boundary = element(svg, "ellipse", 'data-unit-circle="true"');
  const center = [Number(boundary.cx), Number(boundary.cy)];
  const scale = [Number(boundary.rx), Number(boundary.ry)];
  assert.ok(scale.every(value => value > 0));
  return { center, scale };
}

function polesFromPath(path, { center, scale }) {
  const z = points(path).map(p => remapToPlane(p, center, scale));
  assert.ok(z.length > 40, "the boundary includes its interior samples");
  return z.map(([re, im]) => ({
    radius: Math.hypot(re, im),
    angle: Math.atan2(im, re),
    sigma: Math.log(Math.hypot(re, im)) / dt,
    omega: Math.atan2(im, re) / dt,
  }));
}

test("F9 plane z: unit circle is isotropic, centered and scaled even with an unstable pole", () => {
  const svg = renderedRootLocus();
  const { center, scale } = discreteGeometry(svg);
  const bounds = element(svg, "rect", 'fill="none"');
  near(center[0], +bounds.x + +bounds.width / 2, 1e-4, "center x");
  near(center[1], +bounds.y + +bounds.height / 2, 1e-4, "center y");
  near(scale[0], scale[1], 1e-4, "isotropic geometry");
  const branch = element(svg, "polyline", 'data-branch-index="0"').points.split(" ");
  const [outsideX, outsideY] = remapToPlane(branch[1].split(",").map(Number), center, scale);
  near(outsideX, 1.6, 0.001, "unstable point real");
  near(outsideY, 0.73, 0.001, "unstable point imaginary");
  assert.match(svg, /Re\(z\)/);
});

test("F9 plane z: inverse logarithm gives a constant damping ratio on the spiral", () => {
  const svg = renderedRootLocus();
  const graphic = element(svg, "path", 'data-overlay-id="damping"');
  assert.equal(graphic["data-overlay-class"], "heuristic");
  const poles = polesFromPath(graphic.d, discreteGeometry(svg));
  const center = poles.reduce((nearOrigin, p) => p.radius > nearOrigin.radius ? p : nearOrigin);
  near(center.radius, 1, 0.001, "DC radius");
  near(center.angle, 0, 0.001, "DC angle");
  assert.ok(poles.some(p => p.angle > 3.05) && poles.some(p => p.angle < -3.05));
  for (const { sigma, omega } of poles.filter(p => Math.abs(p.angle) > 0.1)) {
    near(-sigma / Math.hypot(sigma, omega), zeta, 0.002, "inverse-log damping ratio");
  }
  assert.match(svg, /\[Heurístico\]/);
  assert.ok(overlays.every(o => o.caveats.some(caveat => caveat.includes("simulação"))));
});

test("F9 plane z: inverse logarithm gives a constant natural frequency on both arcs", () => {
  const svg = renderedRootLocus();
  const graphic = element(svg, "path", 'data-overlay-id="frequency"');
  assert.equal(graphic["data-overlay-class"], "heuristic");
  const poles = polesFromPath(graphic.d, discreteGeometry(svg));
  near(poles[0].omega, wn, 0.002, "upper unit-circle endpoint");
  near(poles.at(-1).omega, -wn, 0.002, "lower unit-circle endpoint");
  const realPole = poles.reduce((closest, p) => Math.abs(p.omega) < Math.abs(closest.omega) ? p : closest);
  near(realPole.sigma, -wn, 0.002, "critically damped point");
  for (const { sigma, omega } of poles) {
    near(Math.hypot(sigma, omega), wn, 0.002, "inverse-log frequency");
  }
});

test("F9 plane z: both SVG semicircles have the settling-time radius and correct center", () => {
  const svg = renderedRootLocus();
  const graphic = element(svg, "path", 'data-overlay-id="settling"');
  assert.equal(graphic["data-overlay-class"], "heuristic");
  const { center, scale } = discreteGeometry(svg);
  const start = points(graphic.d)[0];
  const arcs = [...graphic.d.matchAll(/A\s+([\d.]+)\s+([\d.]+)\s+0\s+1\s+0\s+([\d.]+)\s+([\d.]+)/g)];
  assert.equal(arcs.length, 2);
  for (const [index, [, rx, ry, x, y]] of arcs.entries()) {
    near(-4 * dt / Math.log(Number(rx) / scale[0]), settlingTime, 0.001, "horizontal settling time");
    near(-4 * dt / Math.log(Number(ry) / scale[1]), settlingTime, 0.001, "vertical settling time");
    const previousX = index === 0 ? start[0] : Number(arcs[0][3]);
    near((previousX + Number(x)) / 2, center[0], 0.006, "horizontal arc center");
    near(Number(y), center[1], 0.006, "vertical arc center");
  }
});

test("F9 Nyquist: MG, MF and selected-vector endpoints coincide with analytic crossovers", () => {
  // L(s) = 4/(1+s)^3. The magnitude crosses one at (1+ω²)^3 = 16, and
  // 3 atan(ω) = π at ω = sqrt(3), where the response is -1/2.
  const gainCrossing = Math.sqrt(16 ** (1 / 3) - 1);
  const phaseCrossing = Math.sqrt(3);
  const phaseMargin = Math.PI - 3 * Math.atan(gainCrossing);
  const omega = [0, 0.8, gainCrossing, phaseCrossing, 3];
  const response = omega.map(w => {
    const a = 1 - 3 * w ** 2;
    const b = 3 * w - w ** 3;
    return [4 * a / (a * a + b * b), -4 * b / (a * a + b * b)];
  });
  const model = buildNyquistChartModel({
    ...revisions,
    dt: null,
    omega,
    re: response.map(([re]) => re),
    im: response.map(([, im]) => im),
    margins: {
      w_gc: gainCrossing,
      w_pc: phaseCrossing,
      phase_margin_deg: phaseMargin * 180 / Math.PI,
      gain_margin_db: 20 * Math.log10(2),
    },
  });
  const svg = renderNyquistSvg(model, { selectedSampleIndex: 1, widthPx: 763, heightPx: 437 });
  assert.doesNotMatch(svg, /unit-circle|<ellipse/);

  // Reconstruct the plot transform from three analytically known response samples.
  const projected = points(element(svg, "path", 'data-nyquist-segment="frequency"').d);
  assert.equal(projected.length, omega.length);
  const xScale = (projected[0][0] - projected[3][0]) / 4.5;
  const yScale = (projected[0][1] - projected[1][1]) / response[1][1];
  const center = [projected[0][0] - 4 * xScale, projected[0][1]];
  function checkPoint(value, expected, label) {
    const [re, im] = remapToPlane(value, center, [xScale, yScale]);
    near(re, expected[0], 0.002, `${label} real`);
    near(im, expected[1], 0.002, `${label} imaginary`);
  }

  const phaseGroup = svg.split('data-nyquist-annotation="phase-margin">')[1].split("</g>")[0];
  const phasePoints = points(element(phaseGroup, "path", 'd="').d);
  assert.ok(phasePoints.length > 2);
  checkPoint(phasePoints[0], [-1, 0], "phase arc start");
  checkPoint(phasePoints.at(-1), response[2], "phase arc end");
  const offsetAngles = phasePoints.map(p => {
    const [re, im] = remapToPlane(p, center, [xScale, yScale]);
    near(Math.hypot(re, im), 1, 0.002, "phase arc radius");
    return Math.atan2(-im, -re);
  });
  assert.ok(offsetAngles.every((angle, index) => index === 0 || angle > offsetAngles[index - 1]));
  near(offsetAngles.at(-1) - offsetAngles[0], phaseMargin, 0.002, "swept phase angle");
  assert.match(phaseGroup, /MF =/);

  const gainGroup = svg.split('data-nyquist-annotation="gain-margin">')[1].split("</g>")[0];
  const gainLine = element(gainGroup, "line", 'x1="');
  checkPoint([+gainLine.x1, +gainLine.y1], [-0.5, 0], "gain margin start");
  checkPoint([+gainLine.x2, +gainLine.y2], [-1, 0], "gain margin end");
  assert.match(gainGroup, /MG = 6[,.]0 dB \(×2(?:[,.]0{1,2})?\)/);

  const distanceGroup = element(svg, "g", 'data-nyquist-annotation="distance-vector"');
  const distanceSvg = svg.split('data-nyquist-annotation="distance-vector"')[1].split("</g>")[0];
  const vector = element(distanceSvg, "line", 'x1="');
  checkPoint([+vector.x1, +vector.y1], [-1, 0], "distance vector start");
  checkPoint([+vector.x2, +vector.y2], response[1], "distance vector end");
  const expectedDistance = Math.hypot(1 + response[1][0], response[1][1]);
  near(+distanceGroup["data-distance"], expectedDistance, 1e-6, "distance attribute");
  near(+distanceGroup["data-sensitivity"], 1 / expectedDistance, 1e-6, "sensitivity attribute");
  const inspection = inspectNyquistAtSvgPoint(model, ...projected[1], { widthPx: 763, heightPx: 437 });
  assert.equal(inspection.sampleIndex, 1);
  assert.equal(inspection.omega, omega[1]);
  near(inspection.distance_to_critical_point, expectedDistance, 1e-12, "datatip distance");
  near(inspection.sensitivity_mag, 1 / expectedDistance, 1e-12, "datatip sensitivity");
});
