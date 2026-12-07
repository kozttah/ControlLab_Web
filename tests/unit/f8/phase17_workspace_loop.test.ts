import assert from "node:assert/strict";
import { test } from "node:test";
import { isCandidateController, isCandidatePlant, renderExperimentComparisonHtml } from "../../../web/app/experiment_comparison.ts";
import { readLoopDescriptor, readLoopPvm, readLoopTrajectory, renderLoopDescriptor, type LoopDescriptor } from "../../../web/app/phase17_loop.ts";
import { renderWorkspaceDockHtml, renderWorkspaceInterconnectModalHtml } from "../../../web/app/workspace_dock.ts";
import { buildExperimentCsv, experimentReportRows, readExperimentDefinition, type ExperimentResultView } from "../../../web/features/experiment_comparison.ts";
import { sha256Hex } from "../../../web/bridge/protocol.ts";
import type { RegisteredTypedObject } from "../../../web/features/typed_workspace.ts";

const desc: LoopDescriptor = {
  schema_version: "1.0.0",
  profile: "lti_nominal_v1", time_domain: "continuous", dt: null,
  plant_ref: { kind: "StateSpace", id: "<img src=x onerror=alert(1)>", revision: 3 },
  controller_ref: { kind: "DynamicController", id: "P", revision: 8 },
  feedback_sign: "negative",
  reference_available: true, reference_dimension: 1,
  simulatable: true, reason: null, plant_state_dimension: 1, controller_state_dimension: 0,
  controller_internal_structure: "not_declared", units: { r: ["V"], y: ["V"], u: ["A"], time: "s" },
  blocks: [
    { id: "ref", label: "Referência", inputs: [], outputs: [{ name: "r", role: "r", dimension: 1 }] },
    { id: "plant", label: "Planta", inputs: [{ name: "input", role: "r", dimension: 1 }], outputs: [] },
  ],
  connections: [{ from: "ref.r", to: "plant.input", signal: "r", dimension: 1 }],
};

test("Workspace loop UI exposes labeled selection and simulation controls, with no extra tab", () => {
  const dock = renderWorkspaceDockHtml();
  const modal = renderWorkspaceInterconnectModalHtml();
  assert.match(dock, /id="btn-workspace-loop"[^>]+>Ver malha fechada/);
  assert.match(modal, /id="phase17-loop-modal"[^>]+role="dialog"[^>]+aria-labelledby="phase17-loop-title"/);
  assert.match(modal, /<label[^>]*>Estado inicial da planta/);
  assert.match(modal, /id="phase17-loop-c0-label"/);
  assert.match(modal, /id="phase17-loop-compare"[^>]*hidden/);
  assert.doesNotMatch(modal, /role="tab"/);
});

test("Loop diagram and accessible list render only validated, escaped engine connections", () => {
  assert.deepEqual(readLoopDescriptor(desc), desc);
  const html = renderLoopDescriptor(desc);
  assert.match(html, /r#r8|P#r8/);
  assert.match(html, /&lt;img/);
  assert.doesNotMatch(html, /<img src=/);
  assert.match(html, /ref\.r → plant\.input/);
  assert.match(html, /portas por bloco|Portas e papéis por bloco/);
  assert.match(html, /Conexões internas do controlador não declaradas/);
  assert.throws(() => readLoopDescriptor({ ...desc, connections: [{ from: "ref.r", to: "plant.unregistered", signal: "r", dimension: 1 }] }));
  assert.throws(() => readLoopDescriptor({ ...desc, connections: [{ ...desc.connections[0], from_offset: 1 }] }));
  assert.throws(() => readLoopDescriptor({ ...desc, dt: 0.1 }));
});

test("A simulation may only display signals from the inspected descriptor and finite grid", () => {
  const data = { descriptor: desc, time: [0, 0.1, 0.2], signals: { y: [[0], [.17], [.3]], r: [[1], [1], [1]], u: [[2], [1.66], [1.4]] }, diagnostics: [] };
  assert.deepEqual(readLoopTrajectory(data, desc), data);
  assert.throws(() => readLoopTrajectory(data, { ...desc, controller_ref: { ...desc.controller_ref, revision: 9 } }));
  assert.throws(() => readLoopTrajectory({ ...data, signals: { ...data.signals, u: [[2], [Infinity], [1.4]] } }, desc));
  assert.throws(() => readLoopTrajectory({ ...data, time: [0, 0.1, 0.1] }, desc));
  assert.throws(() => readLoopTrajectory({ ...data, signals: { ...data.signals, y: [[0], [.17, .2], [.3]] } }, desc));
});

function reg(kind: RegisteredTypedObject["kind"], value: Record<string, unknown>): RegisteredTypedObject {
  return { kind, value, id: "model", revision: 1, key: "model#1", summary: "", persisted: false, registered_at: "", source: "manual" };
}

const scalarDtoD = { shape: [1, 1], data: [0] };
test("Continuous A/B filters select same-domain strictly proper plants and only compatible controllers", () => {
  const html = renderExperimentComparisonHtml();
  assert.match(html, /id="experiment-domain"[^>]*>.*value="continuous"/);
  assert.match(html, /grade de saída Δt/);
  assert.match(html, /Contínuo \(nominal, sem saturação\)/);
  const p = reg("StateSpace", { dt: null, matrices: { D: scalarDtoD } });
  assert.equal(isCandidatePlant(p, "continuous"), true);
  assert.equal(isCandidatePlant(p, "discrete"), false);
  assert.equal(isCandidatePlant(reg("StateSpace", { dt: null, matrices: { D: { ...scalarDtoD, data: [1] } } }), "continuous"), false);
  const c = reg("DynamicController", {
    dt: null, Dc: scalarDtoD, feedback_sign: "negative", interconnection_scheme: "error_feedback",
    ports: { inputs: [{ role: "error" }], outputs: [{ role: "u" }] }, initial_state: { data: [] },
  });
  assert.equal(isCandidateController(c), true);
  assert.equal(isCandidateController({ ...c, value: { ...c.value, dt: 0.1 } }), true);
  assert.equal(isCandidateController({ ...c, value: { ...c.value, dt: Infinity } }), false);
  assert.equal(isCandidateController({ ...c, value: { ...c.value, feedback_sign: "positive" } }), false);
});

test("Continuous A/B reports output spacing, not a model period, and archival validation refuses saturation", () => {
  const def = readExperimentDefinition({
    kind: "ExperimentDefinition", id: "experiment-cont", revision: 1, schema_version: "1.0.0", metrics_version: "1.0.0",
    time_domain: "continuous", dt: .2, n_steps: 2,
    plant_ref: { kind: "StateSpace", id: "plant", revision: 2 },
    controller_refs: [{ kind: "DynamicController", id: "P1", revision: 6 }, { kind: "DynamicController", id: "P2", revision: 8 }],
    scenarios: [{ id: "nominal", x0: [0], reference: { initial: 0, final: 1, index: 0 } }],
    units: { input: "V", output: "m" },
  });
  assert.throws(() => readExperimentDefinition({ ...def, time_domain: "mixed" }));
  assert.throws(() => readExperimentDefinition({ ...def, scenarios: [{ ...def.scenarios[0], saturation: { lower: -1, upper: 1 } }] }));
  const result: ExperimentResultView = {
    kind: "ExperimentResult", id: "result", revision: 1, schema_version: "1.0.0", metrics_version: "1.0.0", engine_version: "test",
    definition_ref: { kind: "ExperimentDefinition", id: def.id, revision: def.revision },
    cells: [{
      scenario_id: "nominal", controller_ref: def.controller_refs[0], plant_ref: def.plant_ref,
      status: "success", series: { t: [0, .2, .4], y: [0, .2, .3], r: [1, 1, 1], u: [2, 1.6, 1.4], v: [2, 1.6, 1.4], d: [0, 0, 0] },
      metrics: null, requirements: [], diagnostics: [],
    }],
  };
  const row = experimentReportRows(def, result)[0]!;
  assert.equal(row.parameters?.["grade_de_saída_s"], .2);
  assert.equal(row.parameters?.T_s, undefined);
  assert.match(buildExperimentCsv(def, result), /"dominio","intervalo_grade_s"/);
  assert.match(buildExperimentCsv(def, result), /"continuo",0\.2/);
});


test("Loop export requires matching descriptor, evaluation conditions and byte integrity before download", () => {
  const expected = { ...desc, exportable: true, export_reason: null };
  const request = { x0: [0.3], controller_x0: [0], reference: 1.2, horizon: 2, n_steps: 20 };
  const scenario = { ...request, reference: [1.2], dt: .1, adaptive: false, solver: "RK4" };
  const body = '{"example":"passive .pvm"}';
  const result = {
    descriptor: expected, scenario, bytes_base64: btoa(body), media_type: "application/json",
    size_bytes: body.length, sha256: sha256Hex(body),
  };
  assert.equal(new TextDecoder().decode(readLoopPvm(result, expected, request)), body);
  assert.throws(() => readLoopPvm({ ...result, sha256: sha256Hex("wrong") }, expected, request));
  assert.throws(() => readLoopPvm({ ...result, scenario: { ...scenario, x0: [0.5] } }, expected, request));
  assert.throws(() => readLoopPvm({ ...result, scenario: { ...scenario, dt: .2 } }, expected, request));
  assert.throws(() => readLoopPvm({ ...result, scenario: { ...scenario, solver: "not RK4" } }, expected, request));
  assert.throws(() => readLoopPvm({ ...result, descriptor: { ...expected, plant_ref: { ...expected.plant_ref, revision: 4 } } }, expected, request));
});

test("A/B accepts native strictly proper SISO transfer functions in s, z and inverse powers", () => {
  const poly = (data: number[]) => [[{ shape: [data.length], data }]];
  const tf = (dt: number | null, variable: string, order: string, num: number[], den: number[]) =>
    reg("TransferFunction", { dt, variable, poly_order: order, num: poly(num), den: poly(den) });
  assert.ok(isCandidatePlant(tf(null, "s", "descending", [2], [1, 3]), "continuous"));
  assert.ok(isCandidatePlant(tf(0.2, "z", "ascending", [0.2], [-0.7, 1]), "discrete"));
  assert.ok(isCandidatePlant(tf(0.2, "z^-1", "ascending", [0, 0.2], [1, -0.7]), "discrete"));
  assert.ok(isCandidatePlant(tf(0.2, "z^-1", "descending", [0.2, 0], [-0.7, 1]), "discrete"));
  assert.ok(!isCandidatePlant(tf(null, "s", "descending", [1, 0], [1, 1]), "continuous"));
  assert.ok(!isCandidatePlant(tf(0.2, "z^-1", "ascending", [0.2], [1, -0.7]), "discrete"));
  assert.ok(!isCandidatePlant(tf(0.2, "z^-1", "ascending", [0, 0.2], [1, -0.7]), "continuous"));
});

test("An archived TF experiment preserves its source kind rather than claiming a StateSpace revision", () => {
  const plant = { kind: "TransferFunction", id: "builtin-first-order", revision: 1 };
  const def = {
    kind: "ExperimentDefinition", id: "tf-ab", revision: 1, schema_version: "1.0.0", metrics_version: "1.0.0",
    time_domain: "continuous", dt: 0.2, n_steps: 2, plant_ref: plant,
    controller_refs: [{ kind: "DynamicController", id: "a", revision: 1 }, { kind: "DynamicController", id: "b", revision: 1 }],
    scenarios: [{ id: "nominal", x0: [], reference: { initial: 0, final: 1, index: 0 } }],
    units: { input: "1", output: "1" },
  };
  assert.deepEqual(readExperimentDefinition(def).plant_ref, plant);
});
