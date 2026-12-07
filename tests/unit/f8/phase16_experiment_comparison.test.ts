import assert from "node:assert/strict";
import { test } from "node:test";
import { renderExperimentComparisonHtml } from "../../../web/app/experiment_comparison.ts";
import {
  buildExperimentCsv, experimentReportRows, experimentSourceFingerprint, experimentMetricUnit, readExperimentDefinition, readExperimentResult, renderExperimentMatrix,
  type ExperimentDefinitionView, type ExperimentResultView,
} from "../../../web/features/experiment_comparison.ts";
import { validateTypedCanonicalDto } from "../../../web/features/typed_workspace.ts";

const definition: ExperimentDefinitionView = {
  kind: "ExperimentDefinition", id: "ensaio-02", revision: 3, schema_version: "1.0.0", dt: 1, n_steps: 2,
  plant_ref: { kind: "StateSpace", id: "p", revision: 6 },
  controller_refs: [{ kind: "DynamicController", id: "=SUM(1+1)", revision: 2 }, { kind: "DynamicController", id: "ctl-b", revision: 5 }],
  scenarios: [{ id: "<img src=x onerror=alert(1)>", x0: [0], reference: { initial: 0, final: 1, index: 0 } }],
  units: { output: "m", input: "V" }, metrics_version: "1.0.0",
};
const fixture: ExperimentResultView = {
  kind: "ExperimentResult", schema_version: "1.0.0", id: "result-v1", revision: 1,
  definition_ref: { id: definition.id, revision: definition.revision, kind: "ExperimentDefinition" },
  engine_version: "fixture-engine", metrics_version: "1.0.0", cells: [
    { scenario_id: definition.scenarios[0]!.id, controller_ref: definition.controller_refs[0], plant_ref: definition.plant_ref,
      status: "success", series: { t: [0, 1, 2], y: [0, 0.25, 0.3125], r: [1, 1, 1], u: [-0.25, 0.1875, 0.171875],
        v: [-0.25, 0.1875, 0.171875], d: [0, 0, 0] },
      metrics: { iae: 1.75, peak_u: 0.25, peak_v: 0.25, overshoot_percent: 0, settling_time: null },
      requirements: [{ metric: "iae", status: "met", value: 1.75, reason: "limite" }],
      diagnostics: [{ code: "D", message: "Não acomodou no horizonte" }] },
    { scenario_id: definition.scenarios[0]!.id, controller_ref: definition.controller_refs[1], plant_ref: definition.plant_ref,
      status: "failure", series: null, metrics: null,
      requirements: [{ metric: "iae", status: "no_result", value: null, reason: "sem trajetória" }],
      diagnostics: [{ code: "ERR", message: "falha isolada" }] },
  ],
};

test("Phase 16 registered object adapters keep explicit revisions and reject mixed cell identity", () => {
  assert.deepEqual(readExperimentDefinition(definition), definition);
  assert.deepEqual(readExperimentResult(fixture, definition), fixture);
  assert.equal(validateTypedCanonicalDto(definition).kind, "ExperimentDefinition");
  assert.equal(validateTypedCanonicalDto(fixture).kind, "ExperimentResult");
  assert.throws(() => readExperimentResult({ ...fixture, cells: [...fixture.cells].reverse() }, definition));
  const stale = { ...fixture, definition_ref: { ...fixture.definition_ref, revision: 4 } };
  assert.throws(() => readExperimentResult(stale, definition));
  const badGrid = structuredClone(fixture);
  badGrid.cells[0]!.series!.t = [0, 1];
  assert.throws(() => readExperimentResult(badGrid, definition));
});

test("Phase 16 result outputs never invent data for failure and sanitize display/CSV identities", () => {
  const csv = buildExperimentCsv(definition, fixture);
  const rows = csv.trimEnd().split("\r\n");
  assert.equal(rows.length, 4);
  assert.match(rows[1]!, /"'=SUM\(1\+1\)",2,"p",6,0,1,0,-0\.25,-0\.25,0,"m","V"/);
  assert.doesNotMatch(csv, /ctl-b/);
  const html = renderExperimentMatrix(fixture, definition.units);
  assert.match(html, /IAE \[m·s\]/);
  assert.match(html, /Pico de atuação \[V\]/);
  assert.match(html, /Sobressinal \[%\]/);
  assert.match(html, /Sem resultado/);
  assert.match(html, /falha isolada/);
  assert.match(html, /&lt;img/);
  assert.doesNotMatch(html, /<img src=/);
  const report = experimentReportRows(definition, fixture);
  assert.equal(report.length, 2);
  assert.equal(report[0]!.parameters?.planta, "p#r6");
  assert.deepEqual(report[0]!.metrics.slice(0, 2).map((m) => m.label), ["IAE [m·s]", "Pico de atuação [V]"]);
  assert.equal(report[0]!.parameters?.["versão_motor"], "fixture-engine");
  assert.match(report[1]!.metrics[0]!.value, /Sem resultado/);
});
test("Phase 16 comparison exposes keyboard forms and actions without appending a project tab", () => {
  const html = renderExperimentComparisonHtml();
  assert.match(html, /role="dialog" aria-modal="true" aria-labelledby="experiment-title"/);
  for (const id of ["experiment-plant", "experiment-controller-a", "experiment-controller-b",
    "experiment-scenario-2-disturbance-enabled", "experiment-scenario-1-saturation-enabled",
    "experiment-scenario-1-requirement-iae-sense", "experiment-archive"]) {
    assert.ok(html.includes(`for="${id}"`) || html.includes(`<label class="experiment-check"><input id="${id}"`));
  }
  assert.doesNotMatch(html, /role="tab"/);
  assert.match(html, /id="experiment-replay"/);
  assert.match(html, /role="alert"/);
});

test("Phase 16 source fingerprint detects replacement at the same revision before archiving", () => {
  const plant = { id: "p", revision: 6, kind: "StateSpace", matrices: { A: { data: [0.5] } } };
  const controller = { id: "ctl", revision: 1, kind: "DynamicController", Dc: { data: [0.25] } };
  const fingerprint = experimentSourceFingerprint([plant, controller]);
  assert.equal(experimentSourceFingerprint([controller, plant]), fingerprint);
  const replacement = structuredClone(plant);
  replacement.matrices.A.data[0] = 0.75;
  assert.notEqual(experimentSourceFingerprint([replacement, controller]), fingerprint);
});

test("Phase 16 requirement input units use the declared comparison signals", () => {
  assert.equal(experimentMetricUnit("iae", { output: "rad", input: "A" }), "rad·s");
  assert.equal(experimentMetricUnit("iae", { output: "1", input: "1" }), "s");
  assert.equal(experimentMetricUnit("peak_v", { output: "rad", input: "A" }), "A");
  assert.match(renderExperimentComparisonHtml(), /id="experiment-scenario-1-requirement-iae-limit"[^>]*aria-describedby="experiment-scenario-1-requirement-iae-unit"/);
});
