import assert from "node:assert/strict";
import test from "node:test";
import {
  buildBodeChartModel, renderBodeSvg, buildNyquistChartModel, buildRootLocusChartModel, renderNyquistSvg, renderRootLocusSvg,
} from "../../../web/charts/scientific_chart.ts";
import {
  computeNyquistGeometry, computeRootLocusGeometry, inspectRootLocusAtSvgPoint,
} from "../../../web/charts/scientific_chart_interaction.ts";

const common = { model_revision: null, project_revision: null, provenance: null };

test("Nyquist preserva o plano 1:1 e inclui a imagem do desvio na vista total", () => {
  const model = buildNyquistChartModel({
    ...common, dt: null, omega: [1, 2], re: [1, 0], im: [0, -1],
    showMargins: false, margins: { phase_margin_deg: 35 },
    contour: {
      critical_point: { real: -1, imag: 0 }, p: 0, n: 0, z: 0, conclusion: "stable", reason: null,
      segments: [
        {kind: "frequency", real: [1, 0], imag: [0, -1], omega: [1, 2]},
        {kind: "indentation", real: [0, 1e9, 1], imag: [-1, 0, 0], omega: null},
      ],
    },
  });
  const g = computeNyquistGeometry(model);
  assert.ok(Math.abs(g.toPxX(1) - g.toPxX(0) - (g.toPxY(0) - g.toPxY(1))) < 1e-8);
  const svg = renderNyquistSvg(model);
  assert.match(svg, /data-direction="forward"/);
  assert.match(svg, /data-nyquist-clipped="true"/);
  assert.doesNotMatch(svg, /phase-margin|NaN|Infinity/);
  assert.match(renderNyquistSvg({...model, viewMode: "full"}), /data-nyquist-clipped="false"/);
});

test("Lugar discreto mantém escala independente de K, separa ramos e inspeciona apenas pontos visíveis", () => {
  const model = buildRootLocusChartModel({
    ...common, dt: 0.1, gains: [0, 1, 2, 1e6], break_before: [2],
    branches: [{ real: [-0.8, -0.5, 0.6, 1e8], imag: [0, 0, 0, 0] }],
  });
  const g = computeRootLocusGeometry(model);
  assert.ok(g.toPxX(1) - g.toPxX(0) > 120);
  assert.match(renderRootLocusSvg(model), /d="M[^"]+ M[^"]+" data-branch-index="0"/);
  assert.equal(inspectRootLocusAtSvgPoint(model, g.toPxX(1e8), g.toPxY(0))?.gainIndex, 2);
  const moved = computeRootLocusGeometry({...model, zoom: 2, panY: 0.2});
  assert.ok(moved.toPxY(0) > g.toPxY(0));
  assert.ok(computeRootLocusGeometry({...model, viewMode: "full"}).vp.xMax > 1e8);
});

test("Bode mantém graduações em uma janela sem potências de dez", () => {
  const svg = renderBodeSvg(buildBodeChartModel({
    ...common, dt: null, omega: [2, 8], mag_db: [-12, 12], phase_deg: [-45, -90],
  }));
  assert.match(svg, /data-axis-tick="y"/);
  for (const w of [2, 4, 8]) assert.ok(svg.includes(">" + w + "</text>"));
});

test("Nyquist regular enquadra ganho elevado e a vista curva amplia ganhos pequenos", () => {
  const regular = buildNyquistChartModel({
    ...common, dt: null, omega: [0, 0.0001, 1], re: [10000, 5000, 0], im: [0, -5000, -1],
  });
  assert.match(renderNyquistSvg(regular), /data-nyquist-clipped="false"/);
  const tiny = computeNyquistGeometry({
    ...regular, viewMode: "curve", re: [1e-6, 5e-7, 0], im: [0, -5e-7, 0],
  });
  assert.ok(tiny.toPxX(1e-6) - tiny.toPxX(0) > 300);
});
