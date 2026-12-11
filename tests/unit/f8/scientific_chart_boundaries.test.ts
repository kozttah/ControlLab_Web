import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import * as science from "../../../web/charts/scientific_chart.ts";
import * as interaction from "../../../web/charts/scientific_chart_interaction.ts";
import { computeSafeAxisBounds, computeCenteredDiscreteBounds } from "../../../web/charts/scientific_chart_primitives.ts";

test("chart exports retain geometry/inspection API after the split", () => {
  assert.equal(science.computeSafeAxisBounds, computeSafeAxisBounds);
  assert.equal(science.inspectBodeAtSvgPoint, interaction.inspectBodeAtSvgPoint);
  assert.equal(science.inspectNyquistAtSvgPoint, interaction.inspectNyquistAtSvgPoint);
  assert.equal(science.inspectRootLocusAtSvgPoint, interaction.inspectRootLocusAtSvgPoint);
  assert.deepEqual(computeSafeAxisBounds([Number.NaN, Number.POSITIVE_INFINITY]), {
    min: -1, max: 1, span: 2, isConstant: true,
  });
  const axis = computeCenteredDiscreteBounds([0.5, -2], [1.7], 480, 240);
  assert.equal(axis.xBounds.span / axis.yBounds.span, 2);
  assert.equal(axis.xBounds.max, -axis.xBounds.min);
  assert.equal(axis.yBounds.max, -axis.yBounds.min);
});

test("shared stylesheet precedes the extracted Workspace bench styles", () => {
  const index = readFileSync("web/app/index.html", "utf-8");
  const base = readFileSync("web/app/styles.css", "utf-8");
  const benches = readFileSync("web/app/styles_workspace_benches.css", "utf-8");
  assert.ok(index.includes('href="./app/styles.css"'));
  assert.ok(index.includes('href="./app/styles_workspace_benches.css"'));
  assert.ok(index.indexOf('href="./app/styles.css"') < index.indexOf('href="./app/styles_workspace_benches.css"'));
  assert.ok(base.includes(".siso-workbench-stack"));
  assert.ok(benches.includes(".experiment-dialog") && benches.includes(".phase17-diagram"));
  assert.ok(!base.includes(".phase17-diagram"));
});
