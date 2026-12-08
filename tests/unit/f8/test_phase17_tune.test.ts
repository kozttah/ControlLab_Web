import assert from "node:assert/strict";
import test from "node:test";
import type { ControlLabShell } from "../../../web/app/shell.ts";
import type { RpcRequest } from "../../../web/bridge/protocol.ts";
import {
  phase17TuningEvidenceHtml,
  phase17TuningFieldsHtml,
  phase17TuningInput,
  phase17TuningMethods,
  phase17TuningPanelHtml,
} from "../../../web/features/phase17_tuning_panel.ts";
import type { RegisteredTypedObject } from "../../../web/features/typed_workspace.ts";
import { SisoView } from "../../../web/features/views/siso_view.ts";
import { waitForState } from "./wait_for_state.ts";

test("Fase 17: estrutura e método independentes com restrições discretas explícitas", () => {
  assert.match(phase17TuningPanelHtml(), /label for="phase17-tune-structure"/);
  assert.match(phase17TuningPanelHtml(), /PID com filtro derivativo/);
  assert.match(phase17TuningPanelHtml(), /Ziegler–Nichols \(curva de reação\)/);
  assert.deepEqual(phase17TuningMethods(true).map(({ id }) => id), ["manual", "crossover", "optimize", "direct"]);
  assert.doesNotMatch(phase17TuningFieldsHtml("manual", "PI", {}), /data-tuning-param="Kd"|data-tuning-param="N"/);
  assert.match(phase17TuningFieldsHtml("manual", "PID", {}), /data-tuning-param="N"/);
  assert.deepEqual(phase17TuningInput("manual", "PI", 0.2, { Kp: "0.5", Ki: "1", Kd: "50" }), { Kp: 0.5, Ki: 1 });
  assert.throws(() => phase17TuningInput("simc", "PI", 0.2, {}), /planta discreta/);
  assert.throws(() => phase17TuningInput("manual", "PI", 0.2, { Kp: "", Ki: "1" }), /Kp/);
  assert.throws(() => phase17TuningInput("direct", "PI", null, { target_time_constant: "1", target_order: "1.5" }), /Ordem/);
  assert.doesNotMatch(phase17TuningFieldsHtml("direct", "PID", {}), /data-tuning-param="Kd"|data-tuning-param="N"/);
  const explicitTarget = { target_mode: "transfer_function", target_num: "1,0e-2", target_den: "1 -0,8" };
  const custom = phase17TuningInput("direct", "PI", 0.2, explicitTarget);
  const target = custom.target_tf as { dt: number; variable: string; den: [{ data: number[] }[]] };
  assert.equal(target.dt, 0.2);
  assert.equal(target.variable, "z");
  assert.deepEqual(target.den[0][0].data, [1, -0.8]);
  assert.deepEqual(Object.keys(custom), ["target_tf"]);
  assert.throws(() => phase17TuningInput("direct", "PI", null, { ...explicitTarget, target_num: "1,5.2" }), /vírgula decimal/);
  assert.throws(() => phase17TuningInput("direct", "PI", null, { ...explicitTarget, target_den: "0" }), /não nulo/);
});

test("Fase 17: evidências e valores dinâmicos são escapados, e otimização delimita o índice", () => {
  const html = phase17TuningEvidenceHtml({ description: "<img onerror=x>", initial_cost: 1.25, "<svg>": "não" }, 2);
  assert.match(html, /&lt;img onerror=x&gt;/);
  assert.match(html, /Índice inicial/);
  assert.doesNotMatch(html, /<img|<svg>/);
  assert.deepEqual(phase17TuningInput("optimize", "PI", 0.2, { Kp: "1", Ki: "0.2", index: "ITAE", horizon: "7" }),
    { Kp: 1, Ki: 0.2, horizon: 7, index: "ITAE" });
  assert.throws(() => phase17TuningInput("optimize", "PI", 0.2, { Kp: "1", Ki: "0.2", index: "eval" }), /IAE, ISE ou ITAE/);
});

class TestElement {
  public value = "";
  public disabled = false;
  public textContent = "";
  private markup = "";
  private readonly attrs = new Map<string, string>();
  private readonly handlers = new Map<string, () => void>();
  public readonly nodes = new Map<string, TestElement>();

  public get innerHTML(): string { return this.markup; }
  public set innerHTML(html: string) {
    this.markup = html;
    this.nodes.clear();
    for (const match of html.matchAll(/<(?:input|select|button|p)[^>]*\sid="([^"]+)"([^>]*)>/g)) {
      const node = new TestElement();
      node.value = match[2].match(/\svalue="([^"]*)"/)?.[1] ?? "";
      if (match[1] === "phase17-tune-field-index") node.value = "IAE";
      this.nodes.set(`#${match[1]}`, node);
    }
  }
  public setAttribute(key: string, value: string): void { this.attrs.set(key, value); }
  public removeAttribute(key: string): void { this.attrs.delete(key); }
  public hasAttribute(key: string): boolean { return this.attrs.has(key); }
  public addEventListener(name: string, f: () => void): void { this.handlers.set(name, f); }
  public trigger(name: string): void { this.handlers.get(name)?.(); }
  public querySelector(selector: string): TestElement | null { return this.nodes.get(selector) ?? null; }
}

const response = {
  status: "success",
  result: {
    controller: { kind: "DynamicController", id: "ctrl", revision: 0, dt: 0.2 },
    controller_tf: { kind: "TransferFunction", dt: 0.2, num: [1, -0.9], den: [1, -1] },
    structure: "PI",
    margins_after: { critical_phase_margin_deg: 59, critical_omega_gc: 2.05, closed_loop_stable: true },
    evidence: { formula: "<script>untrusted evidence</script>", target_phase_margin_deg: 55 },
  },
};

function harness(execute: () => Promise<unknown> = async () => response) {
  const root = new TestElement();
  const panel = new TestElement();
  const selector = "#phase17-siso-tuning";
  root.nodes.set(selector, panel);
  const delay = new TestElement();
  delay.value = "0";
  root.nodes.set("#siso-delay", delay);
  for (const id of [
    "#phase17-tune-method", "#phase17-tune-structure", "#phase17-tune-fields", "#phase17-tune-status",
    "#phase17-tune-result", "#phase17-tune-domain", "#phase17-tune-help", "#phase17-tune-structure-field",
    "#btn-phase17-siso-tune",
  ]) panel.nodes.set(id, new TestElement());
  const plant: RegisteredTypedObject = {
    key: "p", id: "p", revision: 2, kind: "TransferFunction", value: { dt: 0.2, input_names: ["u"], output_names: ["y"] },
    summary: "", persisted: true, source: "manual", registered_at: "",
  };
  const requests: Array<{ req: RpcRequest; options: unknown }> = [];
  const errors: unknown[] = [];
  const registrations: Array<{ dto: unknown; options: unknown }> = [];
  const applied: unknown[] = [];
  const workspace = {
    getCompensatorGain: () => 1,
    getDelay: () => 0,
    getActivePlantDt: () => plant.value.dt,
    getFeedbackSign: () => "negative",
    resolveActivePlant: () => ({ ref: { id: plant.id, revision: plant.revision }, object: plant }),
    setCompensatorGain: (gain: number) => { applied.push(gain); },
    setCompensatorTf: (...data: unknown[]) => { applied.push(data); },
  };
  const shell = {
    getActiveTab: () => "identification",
    getSisoWorkspace: () => workspace,
    getTypedWorkspace: () => ({
      getEffectiveSelection: () => workspace.resolveActivePlant(),
      registerTypedObject: async (dto: unknown, options: unknown) => {
        registrations.push({ dto, options });
        return { id: "ctrl", revision: 0 };
      },
    }),
    getLqrWorkspace: () => ({ getProjectId: () => "project", getProjectRevision: () => 4 }),
    getClient: () => ({
      execute: async (req: RpcRequest, options: unknown) => {
        requests.push({ req, options });
        return execute();
      },
    }),
    getAnnouncer: () => ({ announce() {} }),
    getDisplayDecimals: () => 2,
    presentError: (err: unknown) => { errors.push(err); },
  };
  const view = new SisoView({ shell: shell as unknown as ControlLabShell, container: root as unknown as HTMLElement });
  const el = (id: string): TestElement => {
    const child = panel.querySelector(id);
    if (!child) throw new Error(`Missing ${id}`);
    return child;
  };
  view.render();
  return { view, el, plant, requests, errors, registrations, applied, delay };
}

test("Fase 17: Aba 2 calcula em z por RPC e só registra/aplica após clique explícito", async () => {
  const flow = harness();
  const { el } = flow;
  assert.match(el("#phase17-tune-domain").textContent, /Projeto em z · Tₛ = 0,2 s/);
  assert.doesNotMatch(el("#phase17-tune-method").innerHTML, /value="simc"/);
  el("#phase17-tune-method").value = "crossover";
  el("#phase17-tune-method").trigger("change");
  el("#btn-phase17-siso-tune").trigger("click");
  await waitForState("presença do botão Registrar", () => Boolean(el("#phase17-tune-result").querySelector("#btn-phase17-register-controller")));
  assert.deepEqual(flow.errors, []);
  assert.equal(flow.requests[0]?.req.operation, "frequency.tune_siso");
  assert.equal(flow.requests[0]?.req.project_revision, 4);
  assert.deepEqual(flow.requests[0]?.req.payload, {
    plant_ref: { id: "p", revision: 2 }, method: "crossover", structure: "PI",
    parameters: { omega_gc: 2, target_phase_margin_deg: 55 }, feedback_sign: "negative",
  });
  assert.deepEqual(flow.requests[0]?.options, { commitOnSuccess: false });
  const result = el("#phase17-tune-result");
  assert.match(result.innerHTML, /C\(z\)/);
  assert.match(result.innerHTML, /55,00.+59,00/);
  assert.doesNotMatch(result.innerHTML, /<script>/);
  assert.deepEqual(flow.registrations, []);
  result.querySelector("#btn-phase17-register-controller")?.trigger("click");
  await waitForState("controlador aplicado", () => flow.applied.length === 2);
  assert.deepEqual(flow.registrations, [{ dto: response.result.controller, options: { persistToIndexedDB: true } }]);
  assert.deepEqual(flow.applied, [1, [[1, -0.9], [1, -1], "tf"]]);
});

test("Fase 17: resultado de uma revisão antiga não é colocado no Workspace", async () => {
  let resolveRpc: (value: unknown) => void = () => undefined;
  const delayed = new Promise((resolve) => { resolveRpc = resolve; });
  const flow = harness(() => delayed);
  const { el } = flow;
  el("#btn-phase17-siso-tune").trigger("click");
  assert.equal(flow.requests.length, 1);
  flow.plant.revision++;
  flow.view.render();
  resolveRpc(response);
  await waitForState("resultado obsoleto descartado", () => el("#phase17-tune-status").textContent.startsWith("Resultado descartado"));
  assert.match(el("#phase17-tune-status").textContent, /Resultado descartado/);
  assert.equal(el("#phase17-tune-result").innerHTML, "");
  assert.deepEqual(flow.registrations, []);
});

test("Fase 17: a sintonia não ignora um atraso da bancada", async () => {
  const flow = harness();
  flow.delay.value = "0.2";
  flow.delay.trigger("input");
  assert.equal(flow.el("#btn-phase17-siso-tune").disabled, true);
  assert.match(flow.el("#phase17-tune-domain").textContent, /não incorpora o atraso de transporte/);
  flow.el("#btn-phase17-siso-tune").trigger("click");
  await waitForState("rejeição de atraso", () => flow.errors.length === 1);
  assert.equal(flow.requests.length, 0);
  flow.delay.value = "0";
  flow.delay.trigger("input");
  assert.equal(flow.el("#btn-phase17-siso-tune").disabled, false);
});

test("Empirical automatic reduction hides manual fields and submits only applicable method parameters", () => {
  const automatic = { reduction_mode: "automatic", tau1: "999", process_gain: "999", delay: "999", tau_c: "2", N: "12" };
  const html = phase17TuningFieldsHtml("simc", "PID", automatic);
  assert.match(html, /<option value="automatic" selected>/);
  assert.doesNotMatch(html, /data-tuning-param="(?:process_gain|tau1|tau2|delay)"/);
  assert.deepEqual(phase17TuningInput("simc", "PID", null, automatic), { reduction_mode: "automatic", tau_c: 2, N: 12 });
  assert.deepEqual(phase17TuningInput("direct", "PI", null, {
    target_time_constant: "1", target_order: "2", target_dc_gain: "0.75",
  }), { target_time_constant: 1, target_order: 2, target_dc_gain: 0.75 });
});
