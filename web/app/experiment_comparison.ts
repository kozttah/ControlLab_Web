import { parseDecimalInput, decimalInputText } from "./decimal_input.ts";
import { escapeHtml } from "./accessibility.ts";
import type { ControlLabShell } from "./shell.ts";
import type { ControlLabEngineClient } from "../bridge/client.ts";
import { ControlLabBridgeError, generateUuid, isPlainObject, RPC_API_VERSION } from "../bridge/protocol.ts";
import {
  EXPERIMENT_METRICS, buildExperimentCsv, experimentReportRows, experimentSourceFingerprint, experimentMetricUnit, formatSample,
  readExperimentDefinition, readExperimentResult, referenceLabel, renderExperimentMatrix,
  type ExperimentCell, type ExperimentDefinitionView, type ExperimentMetric,
  type ExperimentRef, type ExperimentRequirement, type ExperimentResultView, type ExperimentScenario,
} from "../features/experiment_comparison.ts";
import { encodeObjectRefKey, type RegisteredTypedObject } from "../features/typed_workspace.ts";
import type { SessionReportCertificateItem } from "../features/session_report.ts";

const MODAL = "modal-experiment-comparison";
const input = (id: string, label: string, value: string, extra = "", type = "number"): string =>
  `<label class="tool-field" for="${id}"><span>${escapeHtml(label)}</span><input id="${id}" class="touch-control" ${type === "number" && extra.includes('step="any"') ? 'type="text" inputmode="decimal" data-decimal' : `type="${type}"`} value="${escapeHtml(type === "number" ? decimalInputText(value) : value)}" ${extra}></label>`;
const select = (id: string, label: string, items = ""): string =>
  `<label class="tool-field" for="${id}"><span>${escapeHtml(label)}</span><select id="${id}" class="touch-control">${items}</select></label>`;
const checkbox = (id: string, label: string, checked = false): string =>
  `<label class="experiment-check"><input id="${id}" type="checkbox"${checked ? " checked" : ""}> ${escapeHtml(label)}</label>`;

function scenarioTemplate(n: number): string {
  const p = `experiment-scenario-${n}-`;
  return `<details class="experiment-scenario"${n === 1 ? " open" : ""}>
    <summary>${n === 1 ? "Cenário nominal" : `Cenário opcional ${n - 1}`}</summary>
    ${n > 1 ? checkbox(p + "enabled", "Incluir este cenário") : ""}
    <div class="experiment-fields">
    ${input(p + "id", "Nome do cenário", ["nominal", "carga", "variante"][n - 1]!, 'maxlength="96"', "text")}
    ${n > 1 ? select(p + "plant", "Planta neste cenário") : ""}
    ${input(p + "x0", "Estado inicial da planta (separe por espaços; vazio = zeros)", "", 'inputmode="text" maxlength="4096"', "text")}
    ${input(p + "reference-initial", "Referência inicial", "0", 'step="any"')}
    ${input(p + "reference-final", "Referência após degrau", "1", 'step="any"')}
    ${input(p + "reference-index", "Amostra do degrau", "0", 'min="0" step="1"')}
    </div>
    <fieldset><legend id="${p}load-legend">Carga após o limitador</legend>
    ${checkbox(p + "disturbance-enabled", "Aplicar degrau de carga", n === 2)}
    <div class="experiment-fields">
    ${input(p + "disturbance-final", "Amplitude da carga", "0.2", 'step="any"')}
    ${input(p + "disturbance-index", "Amostra da carga", "5", 'min="0" step="1"')}
    </div></fieldset>
    <fieldset id="${p}saturation-fields"><legend>Saturação de atuação (sem anti-windup)</legend>
    ${checkbox(p + "saturation-enabled", "Aplicar limites")}
    <div class="experiment-fields">
    ${input(p + "saturation-lower", "Limite inferior", "-1", 'step="any"')}
    ${input(p + "saturation-upper", "Limite superior", "1", 'step="any"')}
    </div></fieldset>
    <details><summary>Requisitos e acomodação</summary>
    <div class="experiment-fields">
    ${input(p + "settling-fraction", "Faixa relativa ao degrau (fração)", "0.02", 'step="any" min="0"')}
    ${input(p + "settling-absolute", "Faixa absoluta opcional (necessária para referência constante)", "", 'step="any" min="0"')}
    ${input(p + "settling-window", "Amostras consecutivas mínimas", "2", 'min="2" step="1"')}
    </div>
    ${Object.entries(EXPERIMENT_METRICS).map(([key, label]) => {
      const r = p + `requirement-${key}-`;
      return `<fieldset><legend>${escapeHtml(label)}</legend>${checkbox(r + "enabled", "Ativar requisito")}
        <small id="${r}unit" data-experiment-metric-unit="${key}"></small>
        <div class="experiment-fields">${select(r + "sense", "Sentido", '<option value="upper">Máximo</option><option value="lower">Mínimo</option>')}
        ${input(r + "limit", "Limite", "1", `step="any" aria-describedby="${r}unit"`)}
        ${input(r + "tolerance", "Tolerância", "0", `step="any" min="0" aria-describedby="${r}unit"`)}</div></fieldset>`;
    }).join("")}</details>
  </details>`;
}

export function renderExperimentComparisonHtml(): string {
  return `<section id="experiment-comparison-modal" class="modal-dialog experiment-dialog" role="dialog" aria-modal="true" aria-labelledby="experiment-title" hidden>
    <header class="modal-header"><h2 id="experiment-title">Comparar controladores <span class="badge badge-experimental">Beta</span></h2>
    <button type="button" id="experiment-close" class="touch-control btn-secondary">Fechar</button></header>
    <p>Escolha uma planta SISO estritamente própria (função de transferência ou espaço de estados) e dois controladores com entrada de erro. O ensaio usa realimentação negativa unitária e as mesmas condições para ambos.</p>
    <form id="experiment-configuration" novalidate>
    ${select("experiment-archive", "Ensaios e resultados arquivados")}
    <p id="experiment-historical" class="experiment-note" hidden></p>
    <fieldset id="experiment-configuration-fields"><legend>Configuração</legend>
    <div class="experiment-fields">
    ${select("experiment-domain", "Domínio", '<option value="discrete">Discreto (taxa única)</option><option value="continuous">Contínuo (nominal, sem saturação)</option>')}
    ${select("experiment-plant", "Planta nominal (revisão fixa)")}
    <div id="experiment-grid-wrap" hidden>${input("experiment-grid-step", "Intervalo da grade de saída Δt (s)", "0.05", 'step="any" min="0"')}</div>
    ${select("experiment-controller-a", "Controlador A (revisão fixa)")}
    ${select("experiment-controller-b", "Controlador B (revisão fixa)")}
    ${input("experiment-n-steps", "Número de passos (mais a amostra inicial)", "40", 'min="2" max="10000" step="1"')}
    ${input("experiment-unit-output", "Unidade de referência e saída", "1", 'maxlength="48"', "text")}
    ${input("experiment-unit-input", "Unidade da atuação e da carga", "1", 'maxlength="48"', "text")}
    </div><p id="experiment-sample-time" aria-live="polite"></p>
    <p>As unidades precisam corresponder aos modelos. Onde o modelo não especifica unidade, informe o rótulo; o ensaio não converte valores.</p>
    <p id="experiment-controller-help" class="experiment-note" aria-live="polite"></p>
    <details id="experiment-pi-builder"><summary>Criar um candidato P ou PI aqui</summary>
    <p>Use Ki=0 para P. O motor cria o controlador no domínio da planta, com o mesmo período no caso discreto.</p>
    <div class="experiment-fields">
    ${select("experiment-pi-slot", "Selecionar no candidato", '<option value="a">Controlador A</option><option value="b">Controlador B</option>')}
    ${input("experiment-pi-kp", "Ganho proporcional Kp", "0.25", 'step="any"')}
    ${input("experiment-pi-ki", "Ganho integral Ki", "0", 'step="any"')}
    </div><button type="button" id="experiment-build-pi" class="touch-control btn-secondary">Construir e registrar P/PI</button></details>
    ${[1, 2, 3].map(scenarioTemplate).join("")}
    </fieldset>
    </form>
    <div class="panel-actions experiment-actions">
      <button type="button" id="experiment-run" class="touch-control btn-primary">Executar ensaio</button>
      <button type="button" id="experiment-replay" class="touch-control btn-secondary" disabled>Reexecutar configuração arquivada</button>
      <button type="button" id="experiment-cancel" class="touch-control btn-secondary" disabled>Cancelar cálculo</button>
    </div>
    <p id="experiment-status" role="status" aria-live="polite"></p>
    <div id="experiment-error" role="alert" hidden></div>
    <section id="experiment-results" aria-label="Resultado do ensaio" hidden>
      <h3>Resultados da comparação</h3>
      <p id="experiment-result-metadata"></p>
      <div id="experiment-matrix" class="experiment-scroll"></div>
      <label class="tool-field" for="experiment-trajectory">Trajetória de candidato × cenário<select id="experiment-trajectory" class="touch-control"></select></label>
      <div id="experiment-trajectory-view"></div>
      <div id="experiment-table-pages" class="panel-actions" hidden>
        <button id="experiment-page-prev" type="button" class="touch-control btn-secondary">Amostras anteriores</button>
        <span id="experiment-page-label" aria-live="polite"></span>
        <button id="experiment-page-next" type="button" class="touch-control btn-secondary">Próximas amostras</button>
      </div>
      <div class="panel-actions experiment-actions">
        <button type="button" id="experiment-save" class="touch-control btn-primary">Arquivar ensaio e resultado</button>
        <button type="button" id="experiment-csv" class="touch-control btn-secondary">Exportar CSV</button>
        <button type="button" id="experiment-report" class="touch-control btn-secondary">Exportar relatório da sessão</button>
      </div>
      <p class="experiment-note">Trajetória nominal: não certifica estabilidade, robustez ou domínio de atração.</p>
    </section></section>`;
}

const objectRef = (item: RegisteredTypedObject): ExperimentRef => ({ kind: item.kind, id: item.id, revision: item.revision });
const plantRef = (item: RegisteredTypedObject): ExperimentRef<"StateSpace" | "TransferFunction"> => ({
  ...objectRef(item), kind: item.kind === "TransferFunction" ? "TransferFunction" : "StateSpace",
});
const controllerRef = (item: RegisteredTypedObject): ExperimentRef<"DynamicController"> => ({ ...objectRef(item), kind: "DynamicController" });
const refKey = (r: ExperimentRef): string => encodeObjectRefKey(r);
const selection = (value: string, label: string): string =>
  `<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`;
const unitOf = (plant: RegisteredTypedObject, side: "input" | "output"): string | null => {
  if (!isPlainObject(plant.value.units)) return null;
  const names = plant.value[side + "_names"];
  const channelUnits = plant.value.units[side + "s"];
  const value = Array.isArray(channelUnits) && typeof channelUnits[0] === "string" ? channelUnits[0] :
    (Array.isArray(names) && typeof names[0] === "string" ? plant.value.units[names[0]] : null);
  return typeof value === "string" && value.trim().length > 0 ? value : null;
};
const plantOrder = (plant: RegisteredTypedObject): number => {
  const m = plant.value.matrices;
  return isPlainObject(m) && isPlainObject(m.A) && Array.isArray(m.A.shape) ? Number(m.A.shape[0]) : 0;
};
export type ExperimentTimeDomain = "continuous" | "discrete";
const isPositivePeriod = (dt: unknown): dt is number => typeof dt === "number" && Number.isFinite(dt) && dt > 0;
function tfIsStrictlyProperSiso(plant: Record<string, unknown>): boolean {
  const coefficients = (matrix: unknown): number[] | null => {
    if (!Array.isArray(matrix) || matrix.length !== 1 || !Array.isArray(matrix[0]) || matrix[0].length !== 1) return null;
    const cell = matrix[0][0];
    return isPlainObject(cell) && Array.isArray(cell.data) && cell.data.length > 0 &&
      cell.data.every((v) => typeof v === "number" && Number.isFinite(v)) ? cell.data : null;
  };
  const num = coefficients(plant.num), den = coefficients(plant.den);
  if (!num || !den) return false;
  // Degrees in s/z, or the first nonzero inverse-power coefficients at z=∞.
  const compare = (poly: number[]): number => {
    const constantFirst = plant.poly_order === "ascending";
    const inverse = plant.variable === "z^-1";
    const ordered = constantFirst === inverse ? poly : [...poly].reverse();
    const first = ordered.findIndex((value) => value !== 0);
    return first < 0 ? -Infinity : inverse ? -first : ordered.length - 1 - first;
  };
  const denDegree = compare(den);
  const realizedOrder = denDegree + (plant.variable === "z^-1" ? Math.max(num.length, den.length) - 1 : 0);
  const provenance = isPlainObject(plant.provenance) ? plant.provenance : {};
  const delays = ["delay", "delay_s", "delay_seconds", "delay_samples", "input_delay", "output_delay", "transport_delay", "dead_time", "dead_time_s"];
  const externalDelay = delays.some((field) => provenance[field] !== undefined && provenance[field] !== null && provenance[field] !== 0);
  return !externalDelay && Number.isFinite(denDegree) && realizedOrder > 0 && compare(num) < denDegree;
}
export function isCandidatePlant(item: RegisteredTypedObject, domain?: ExperimentTimeDomain): boolean {
  const { value } = item;
  const timeMatches = value.dt === null ? domain !== "discrete" : domain !== "continuous" && isPositivePeriod(value.dt);
  if (!timeMatches) return false;
  if (item.kind === "TransferFunction") return tfIsStrictlyProperSiso(value);
  const d = isPlainObject(value.matrices) ? value.matrices.D : null;
  return item.kind === "StateSpace" && isPlainObject(d) && Array.isArray(d.shape) &&
    d.shape[0] === 1 && d.shape[1] === 1 && Array.isArray(d.data) && d.data.length === 1 && d.data[0] === 0;
}
export function isCandidateController(item: RegisteredTypedObject): boolean {
  const dto = item.value;
  const d = dto.Dc;
  const ports = dto.ports;
  const inputPorts = isPlainObject(ports) && Array.isArray(ports.inputs) ? ports.inputs : [];
  const outputPorts = isPlainObject(ports) && Array.isArray(ports.outputs) ? ports.outputs : [];
  return item.kind === "DynamicController" && (dto.dt === null || isPositivePeriod(dto.dt)) &&
    dto.feedback_sign === "negative" &&
    (dto.interconnection_scheme === undefined || dto.interconnection_scheme === "error_feedback") &&
    isPlainObject(d) && Array.isArray(d.shape) && d.shape[0] === 1 && d.shape[1] === 1 &&
    inputPorts.length === 1 && isPlainObject(inputPorts[0]) && inputPorts[0].role === "error" &&
    outputPorts.length === 1 && isPlainObject(outputPorts[0]) && outputPorts[0].role === "u" &&
    isPlainObject(dto.initial_state) && Array.isArray(dto.initial_state.data) && dto.initial_state.data.every((v) => v === 0);
}

type Pending = { requestId: string; session: string; token: number };
type Displayed = { def: ExperimentDefinitionView; result: ExperimentResultView; previousEngine?: string; sourceFingerprint?: string; saved: boolean };

export class ExperimentComparisonController {
  private readonly shell: ControlLabShell;
  private readonly client: ControlLabEngineClient;
  private readonly container: HTMLElement;
  private readonly download: (blob: Blob, filename: string) => void;
  private readonly report: () => void;
  private readonly modal: HTMLElement | null;
  private viewed: Displayed | null = null;
  private archiveDef: ExperimentDefinitionView | null = null;
  private pending: Pending | null = null;
  private saving = false;
  private readonly unsubscribeProgress?: () => void;
  private epoch = 0;
  private sessionKey: string;
  private choicesKey = "";
  private domainChosen = false;
  private page = 0;

  constructor(options: { shell: ControlLabShell; client: ControlLabEngineClient; container: HTMLElement;
    download: (blob: Blob, filename: string) => void; report: () => void }) {
    this.shell = options.shell;
    this.client = options.client;
    this.container = options.container;
    this.download = options.download;
    this.report = options.report;
    this.modal = this.element("experiment-comparison-modal");
    this.sessionKey = this.session();
    this.container.addEventListener("controllab:open-comparison", (event: Event) => {
      const detail = (event as CustomEvent).detail;
      if (!isPlainObject(detail)) return;
      this.open(event.target instanceof HTMLElement ? event.target : null,
        typeof detail.plantKey === "string" ? detail.plantKey : undefined,
        typeof detail.controllerKey === "string" ? detail.controllerKey : undefined);
    });
    this.bind("btn-workspace-compare", () => this.open(this.element("btn-workspace-compare")));
    this.bind("experiment-close", () => this.close());
    this.bind("experiment-build-pi", () => { void this.buildPi(); });
    this.bind("experiment-run", () => { void this.run(false); });
    this.bind("experiment-replay", () => { void this.run(true); });
    this.bind("experiment-cancel", () => this.cancel(true));
    this.bind("experiment-save", () => { void this.save(); });
    this.bind("experiment-csv", () => this.exportCsv());
    this.bind("experiment-report", () => this.report());
    this.bind("experiment-page-prev", () => { this.page -= 1; this.renderTrajectory(); });
    this.bind("experiment-page-next", () => { this.page += 1; this.renderTrajectory(); });
    this.element<HTMLSelectElement>("experiment-domain")?.addEventListener("change", () => {
      this.domainChosen = true;
      this.refreshOptions(true);
    });
    this.element<HTMLSelectElement>("experiment-plant")?.addEventListener("change", () => this.refreshOptions(true));
    for (const n of [2, 3]) this.element<HTMLSelectElement>(`experiment-scenario-${n}-plant`)?.addEventListener("change", () => this.refreshOptions());
    for (const slot of ["a", "b"]) this.element<HTMLSelectElement>("experiment-controller-" + slot)?.addEventListener("change", () => this.updateActionStates());
    for (const id of ["experiment-unit-input", "experiment-unit-output"]) {
      this.element(id)?.addEventListener("input", () => this.renderRequirementUnits());
    }
    this.element<HTMLSelectElement>("experiment-archive")?.addEventListener("change", () => this.openArchive());
    this.element<HTMLSelectElement>("experiment-trajectory")?.addEventListener("change", () => {
      this.page = 0;
      this.renderTrajectory();
    });
    this.element<HTMLFormElement>("experiment-configuration")?.addEventListener("submit", (event: Event) => {
      event.preventDefault(); void this.run(false);
    });
    this.modal?.addEventListener("keydown", (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); this.close(); }
      if (event.key === "Tab" && this.modal) {
        const controls = Array.from(this.modal.querySelectorAll<HTMLElement>("button:not(:disabled),select:not(:disabled),input:not(:disabled),summary,[tabindex='0']"))
          .filter((el) => !el.matches(":disabled") && el.getClientRects().length > 0);
        const first = controls[0]; const last = controls.at(-1);
        if (event.shiftKey && this.modal.ownerDocument.activeElement === first && last) { event.preventDefault(); last.focus(); }
        if (!event.shiftKey && this.modal.ownerDocument.activeElement === last && first) { event.preventDefault(); first.focus(); }
      }
    });
    this.unsubscribeProgress = this.client.subscribeExperimentProgress?.((event) => {
      if (this.pending?.requestId !== event.request_id) return;
      if (event.progress.stage === "validating") this.status("Validando as revisões e a configuração…");
      else if (event.progress.stage === "computing") this.status("Calculando trajetórias e métricas…");
      else if (event.progress.stage === "completed") this.status("Conferindo o resultado do motor…");
    });
  }

  dispose(): void {
    this.cancel(false);
    this.unsubscribeProgress?.();
  }

  private element<T extends HTMLElement = HTMLElement>(id: string): T | null {
    return this.container.querySelector<T>(`#${id}`);
  }
  private bind(id: string, fn: () => void): void { this.element(id)?.addEventListener("click", fn); }
  private val(id: string): string { return this.element<HTMLInputElement | HTMLSelectElement>(id)?.value ?? ""; }
  private put(id: string, value: string | number): void {
    const el = this.element<HTMLInputElement | HTMLSelectElement>(id);
    if (el) el.value = typeof value === "number" ? decimalInputText(value) : value;
  }
  private checked(id: string): boolean { return this.element<HTMLInputElement>(id)?.checked === true; }
  private check(id: string, value: boolean): void {
    const el = this.element<HTMLInputElement>(id); if (el) el.checked = value;
  }
  private disable(id: string, value: boolean): void {
    const el = this.element<HTMLButtonElement>(id); if (el) el.disabled = value;
  }
  private number(id: string, label: string, opts: { min?: number; max?: number; integer?: boolean } = {}): number {
    const raw = this.val(id);
    const n = parseDecimalInput(raw);
    if (!raw.trim() || !Number.isFinite(n) || (opts.min !== undefined && n < opts.min) ||
        (opts.max !== undefined && n > opts.max) || (opts.integer && !Number.isSafeInteger(n))) {
      this.element(id)?.focus();
      throw new Error(`Informe um valor válido para ${label}.`);
    }
    return n;
  }

  private session(): string {
    return `${this.shell.getLqrWorkspace().getProjectId()}:${this.shell.getTypedWorkspace().getSessionGeneration()}`;
  }
  private status(message: string): void {
    const el = this.element("experiment-status"); if (el) el.textContent = message;
  }
  private error(reason: unknown): void {
    const el = this.element("experiment-error");
    if (!el) return;
    el.textContent = reason instanceof Error ? reason.message : reason ? String(reason) : "";
    el.hidden = !el.textContent;
  }
  private objects(): RegisteredTypedObject[] {
    return this.shell.getTypedWorkspace().listRegisteredObjects();
  }
  private domain(): ExperimentTimeDomain {
    return this.val("experiment-domain") === "continuous" ? "continuous" : "discrete";
  }
  private refreshOptions(updateUnits = false): void {
    const all = this.objects();
    if (!this.domainChosen && !this.archiveDef && !this.val("experiment-plant")) {
      const active = this.shell.getTypedWorkspace().getEffectiveSelection("frequencyPlant")?.object;
      const candidates = all.filter((item) => isCandidatePlant(item));
      const preferred = candidates.find((item) =>
        (active && active.kind === item.kind && active.id === item.id && active.revision === item.revision)) ??
        candidates.find((item) => isCandidatePlant(item, this.domain())) ?? candidates[0];
      if (preferred) this.put("experiment-domain", preferred.value.dt === null ? "continuous" : "discrete");
    }
    const domain = this.domain();
    const continuous = domain === "continuous";
    const plants = all.filter((item) => isCandidatePlant(item, domain));
    const plantOptions = plants.map((p) => selection(p.key, `${referenceLabel(objectRef(p))} · ${p.kind === "TransferFunction" ? "FT" : "EE"} · ${continuous ? "contínua" : `Tₛ=${p.value.dt} s`}`)).join("");
    this.setOptions("experiment-plant", plantOptions, plants[0]?.key);
    const plant = plants.find((p) => p.key === this.val("experiment-plant"));
    if (updateUnits && plant) {
      this.put("experiment-unit-output", unitOf(plant, "output") ?? "1");
      this.put("experiment-unit-input", unitOf(plant, "input") ?? "1");
    }
    const sample = this.element("experiment-sample-time");
    if (sample) sample.textContent = !plant
      ? `Não há planta SISO ${continuous ? "contínua" : "discreta"} estritamente própria neste domínio. Troque o domínio ou carregue/crie uma planta no Workspace.`
      : continuous
        ? "A planta e o controlador permanecem contínuos. Δt define a grade de saída e as métricas aproximadas; não é período de amostragem do modelo. Sem saturação neste perfil."
        : `Tₛ = ${plant.value.dt} s`;
    const grid = this.element("experiment-grid-wrap");
    if (grid) grid.hidden = !continuous;
    for (const n of [1, 2, 3]) {
      const limits = this.element<HTMLFieldSetElement>(`experiment-scenario-${n}-saturation-fields`);
      if (limits) { limits.hidden = continuous; limits.disabled = continuous; }
      const load = this.element(`experiment-scenario-${n}-load-legend`);
      if (load) load.textContent = continuous ? "Carga na entrada da planta" : "Carga após o limitador";
    }
    const validControllers = all.filter((item) => isCandidateController(item) && item.value.dt === plant?.value.dt);
    const help = this.element("experiment-controller-help");
    if (help) help.textContent = !plant ? "Escolha a planta para filtrar os controladores." : validControllers.length < 2
      ? "São necessários dois controladores diferentes no mesmo domínio e período. Crie P/PI aqui ou registre controladores na aba Frequência SISO." : "";
    const ctrlOptions = validControllers.map((c) => selection(c.key, referenceLabel(objectRef(c)))).join("");
    this.setOptions("experiment-controller-a", ctrlOptions, validControllers[0]?.key);
    this.setOptions("experiment-controller-b", validControllers.length === 1 ? selection("", "Selecione outro candidato") + ctrlOptions : ctrlOptions, validControllers[1]?.key);
    if (validControllers.length >= 2 && (!this.val("experiment-controller-b") || this.val("experiment-controller-a") === this.val("experiment-controller-b"))) {
      this.put("experiment-controller-b", validControllers.find((c) => c.key !== this.val("experiment-controller-a"))!.key);
    }
    const variants = selection("", "Usar planta nominal") + plants.filter((p) => p.value.dt === plant?.value.dt)
      .map((p) => selection(p.key, referenceLabel(objectRef(p)))).join("");
    for (const n of [2, 3]) this.setOptions(`experiment-scenario-${n}-plant`, variants);
    for (const n of [1, 2, 3]) {
      const selected = plants.find((p) => p.key === this.val(`experiment-scenario-${n}-plant`)) ?? plant;
      const x0 = this.element<HTMLInputElement>(`experiment-scenario-${n}-x0`);
      const label = x0?.parentElement?.querySelector("span");
      if (x0) x0.disabled = selected?.kind === "TransferFunction";
      if (label) label.textContent = selected?.kind === "TransferFunction"
        ? "Função de transferência: repouso inicial, sem estados físicos" : "Estado inicial da planta (separe por espaços; vazio = zeros)";
    }
    const archived = all.filter((item) => item.kind === "ExperimentDefinition" || item.kind === "ExperimentResult");
    this.setOptions("experiment-archive", selection("", "Novo ensaio / configuração editável") +
      archived.map((r) => selection(r.key, `${r.kind === "ExperimentDefinition" ? "Configuração" : "Resultado"}: ${referenceLabel(objectRef(r))}`)).join(""));
    this.renderRequirementUnits();
    this.updateActionStates();
  }
  private renderRequirementUnits(): void {
    const units = {
      input: this.val("experiment-unit-input").trim() || "1",
      output: this.val("experiment-unit-output").trim() || "1",
    };
    for (const el of Array.from(this.modal?.querySelectorAll<HTMLElement>("[data-experiment-metric-unit]") ?? [])) {
      const metric = el.getAttribute("data-experiment-metric-unit") as ExperimentMetric;
      el.textContent = `Limite e tolerância em ${experimentMetricUnit(metric, units)}.`;
    }
  }
  private setOptions(id: string, html: string, fallback = ""): void {
    const el = this.element<HTMLSelectElement>(id); if (!el) return;
    const current = el.value;
    const next = html || selection("", "Nenhum objeto compatível");
    if (el.dataset.options === next) return;
    el.innerHTML = next; el.dataset.options = next;
    if (Array.from(el.options).some((option) => option.value === current)) el.value = current;
    else if (fallback) el.value = fallback;
  }
  private updateActionStates(): void {
    const a = this.val("experiment-controller-a"), b = this.val("experiment-controller-b");
    this.disable("experiment-run", !!this.pending || this.saving || !this.val("experiment-plant") || !a || !b || a === b || !!this.archiveDef);
    this.disable("experiment-replay", !!this.pending || this.saving || !this.archiveDef);
    this.disable("experiment-build-pi", !!this.pending || this.saving || !this.val("experiment-plant"));
    this.disable("experiment-cancel", !this.pending);
    this.disable("experiment-save", !this.viewed || this.viewed.saved || !!this.pending || this.saving);
    this.disable("experiment-csv", !!this.pending || !this.viewed?.result.cells.some((c) => c.series !== null));
    const fields = this.element<HTMLFieldSetElement>("experiment-configuration-fields");
    if (fields) fields.disabled = !!this.pending || !!this.archiveDef || this.saving;
    this.disable("experiment-archive", !!this.pending || this.saving);
  }

  open(trigger: HTMLElement | null, plantKey?: string, controllerKey?: string): void {
    if (!this.modal) return;
    if (this.shell.getOpenModalId() !== MODAL) this.shell.openModal(MODAL, trigger ?? "btn-workspace-compare");
    this.render();
    if (plantKey || controllerKey) {
      this.domainChosen = true;
      this.put("experiment-archive", ""); this.archiveDef = null; this.updateHistorical(null);
    }
    if (plantKey) {
      const plant = this.objects().find((item) => item.key === plantKey && isCandidatePlant(item));
      if (plant) {
        this.put("experiment-domain", plant.value.dt === null ? "continuous" : "discrete");
        this.refreshOptions();
        this.put("experiment-plant", plantKey);
        this.refreshOptions(true);
      }
    }
    if (controllerKey) {
      const controller = this.objects().find((x) => x.key === controllerKey && isCandidateController(x));
      if (controller) {
        this.put("experiment-domain", controller.value.dt === null ? "continuous" : "discrete");
        this.refreshOptions();
        const plants = this.objects().filter((item) => isCandidatePlant(item, this.domain()));
        if (!plants.some((p) => p.key === this.val("experiment-plant") && p.value.dt === controller.value.dt)) {
          const matching = plants.find((p) => p.value.dt === controller.value.dt);
          if (matching) { this.put("experiment-plant", matching.key); this.refreshOptions(true); }
        }
        this.put("experiment-controller-a", controllerKey);
        if (this.val("experiment-controller-b") === controllerKey) {
          const rival = this.objects().find((candidate) => candidate.key !== controllerKey &&
            candidate.value.dt === controller.value.dt && isCandidateController(candidate));
          this.put("experiment-controller-b", rival?.key ?? "");
        }
      }
    }
    this.updateActionStates();
    this.element("experiment-close")?.focus();
  }
  close(): void {
    this.cancel(false);
    if (this.shell.getOpenModalId() === MODAL) this.shell.closeModal(MODAL);
    if (this.modal) this.modal.hidden = true;
  }
  render(): void {
    const key = this.session();
    if (key !== this.sessionKey) {
      this.cancel(false);
      this.sessionKey = key;
      this.archiveDef = null;
      this.viewed = null;
      this.choicesKey = "";
      this.domainChosen = false;
      this.put("experiment-plant", "");
      this.status(""); this.error(null); this.updateHistorical(null); this.renderResult();
      this.put("experiment-archive", "");
    }
    if (!this.modal) return;
    const shouldHide = this.shell.getOpenModalId() !== MODAL;
    if (this.modal.hidden !== shouldHide) this.modal.hidden = shouldHide;
    if (shouldHide) return;
    const keyList = JSON.stringify(this.shell.getTypedWorkspace().listRegisteredObjectKeys());
    if (this.choicesKey !== keyList) {
      this.choicesKey = keyList;
      const blankSelection = !this.val("experiment-plant");
      this.refreshOptions(blankSelection);
    }
    this.updateActionStates();
  }

  private updateHistorical(def: ExperimentDefinitionView | null): void {
    const el = this.element("experiment-historical");
    if (!el) return;
    el.hidden = !def;
    const items = this.objects();
    const latest = def ? [...def.controller_refs, def.plant_ref].filter((ref) =>
      items.some((item) => item.kind === ref.kind && item.id === ref.id && item.revision > ref.revision)) : [];
    el.textContent = def ? `Revisões arquivadas: ${referenceLabel(def.plant_ref)}; ${def.controller_refs.map(referenceLabel).join(", ")}. ${latest.length ? "Há revisões mais recentes, mas a reexecução não as usa." : "A reexecução mantém estas revisões."}` : "";
  }

  private openArchive(): void {
    this.viewed = null; this.archiveDef = null; this.error(null); this.status("");
    try {
      const selected = this.objects().find((item) => item.key === this.val("experiment-archive"));
      if (selected) {
        if (selected.kind === "ExperimentDefinition") {
          this.archiveDef = readExperimentDefinition(selected.value);
          const evidence = this.objects().filter((x) => x.kind === "ExperimentResult" && isPlainObject(x.value.definition_ref) &&
            x.value.definition_ref.id === selected.id && x.value.definition_ref.revision === selected.revision).at(-1);
          if (evidence) this.viewed = { def: this.archiveDef, result: readExperimentResult(evidence.value, this.archiveDef), saved: true };
        } else if (selected.kind === "ExperimentResult" && isPlainObject(selected.value.definition_ref)) {
          const ref = selected.value.definition_ref;
          const def = this.objects().find((item) => item.kind === "ExperimentDefinition" && item.id === ref.id && item.revision === ref.revision);
          if (!def) throw new Error("A definição na revisão arquivada não está disponível. Reabra o .ctrlab completo.");
          this.archiveDef = readExperimentDefinition(def.value);
          this.viewed = { def: this.archiveDef, result: readExperimentResult(selected.value, this.archiveDef), saved: true };
        }
      }
      if (this.archiveDef) this.fillHistoricFields(this.archiveDef);
    } catch (err) { this.error(err); }
    this.updateHistorical(this.archiveDef);
    this.renderResult();
  }

  private fillHistoricFields(def: ExperimentDefinitionView): void {
    this.put("experiment-domain", def.time_domain ?? "discrete");
    this.refreshOptions();
    this.put("experiment-plant", refKey(def.plant_ref)); this.refreshOptions();
    this.put("experiment-controller-a", refKey(def.controller_refs[0]));
    this.put("experiment-controller-b", refKey(def.controller_refs[1]));
    this.put("experiment-n-steps", def.n_steps);
    if (def.time_domain === "continuous") this.put("experiment-grid-step", def.dt);
    this.put("experiment-unit-output", def.units.output);
    this.put("experiment-unit-input", def.units.input);
    this.renderRequirementUnits();
    for (const n of [1, 2, 3]) {
      const sc = def.scenarios[n - 1];
      const p = `experiment-scenario-${n}-`;
      this.check(p + "enabled", !!sc);
      if (!sc) continue;
      this.put(p + "id", sc.id);
      this.put(p + "plant", sc.plant_ref ? refKey(sc.plant_ref) : "");
      this.put(p + "x0", sc.x0.join(" "));
      this.put(p + "reference-initial", sc.reference.initial);
      this.put(p + "reference-final", sc.reference.final);
      this.put(p + "reference-index", sc.reference.index);
      this.check(p + "disturbance-enabled", !!sc.disturbance && sc.disturbance.final !== 0);
      if (sc.disturbance) { this.put(p + "disturbance-final", sc.disturbance.final); this.put(p + "disturbance-index", sc.disturbance.index); }
      this.check(p + "saturation-enabled", !!sc.saturation);
      if (sc.saturation) { this.put(p + "saturation-lower", sc.saturation.lower); this.put(p + "saturation-upper", sc.saturation.upper); }
      this.put(p + "settling-fraction", sc.settling_fraction ?? 0.02);
      this.put(p + "settling-absolute", sc.settling_absolute ?? "");
      this.put(p + "settling-window", sc.settling_window ?? 2);
      for (const metric of Object.keys(EXPERIMENT_METRICS) as ExperimentMetric[]) {
        const r = p + `requirement-${metric}-`;
        const requirement = sc.requirements?.find((q) => q.metric === metric);
        this.check(r + "enabled", !!requirement);
        if (requirement) {
          this.put(r + "sense", requirement.sense); this.put(r + "limit", requirement.limit);
          this.put(r + "tolerance", requirement.tolerance);
        }
      }
    }
  }

  private buildDefinition(): ExperimentDefinitionView {
    const objects = this.objects();
    const domain = this.domain();
    const continuous = domain === "continuous";
    const plant = objects.find((obj) => obj.key === this.val("experiment-plant") && isCandidatePlant(obj, domain));
    const a = objects.find((obj) => obj.key === this.val("experiment-controller-a") && isCandidateController(obj));
    const b = objects.find((obj) => obj.key === this.val("experiment-controller-b") && isCandidateController(obj));
    if (!plant || !a || !b || a.key === b.key) throw new Error("Selecione uma planta válida e dois controladores distintos no mesmo domínio.");
    if (a.value.dt !== plant.value.dt || b.value.dt !== plant.value.dt) throw new Error("Use controladores no mesmo domínio e, no discreto, com o mesmo período que a planta.");
    const dt = continuous ? this.number("experiment-grid-step", "intervalo da grade de saída", { min: Number.MIN_VALUE }) : Number(plant.value.dt);
    const steps = this.number("experiment-n-steps", "número de passos", { integer: true, min: 2, max: 10000 });
    const ids = new Set<string>();
    const scenarios: ExperimentScenario[] = [];
    for (const n of [1, 2, 3]) {
      const p = `experiment-scenario-${n}-`;
      if (n > 1 && !this.checked(p + "enabled")) continue;
      const id = this.val(p + "id").trim();
      if (!id || ids.has(id)) throw new Error("Dê um nome diferente a cada cenário.");
      ids.add(id);
      const variantKey = n > 1 ? this.val(p + "plant") : "";
      const scenarioPlant = !variantKey ? plant : objects.find((obj) => obj.key === variantKey && isCandidatePlant(obj, domain));
      if (!scenarioPlant || plant.value.dt !== scenarioPlant.value.dt) throw new Error(`A planta do cenário '${id}' não está disponível no domínio ou no período escolhido.`);
      const nStates = plantOrder(scenarioPlant);
      const initial = scenarioPlant.kind === "TransferFunction" ? "" : this.val(p + "x0").trim();
      const x0 = initial ? initial.split(/[\s;]+/u).map((x) => parseDecimalInput(x)) : Array<number>(nStates).fill(0);
      if (x0.length !== nStates || !x0.every(Number.isFinite)) throw new Error(`Informe ${nStates} valores no estado inicial de '${id}'.`);
      const reference = {
        initial: this.number(p + "reference-initial", "referência inicial"),
        final: this.number(p + "reference-final", "referência final"),
        index: this.number(p + "reference-index", "amostra do degrau", { integer: true, min: 0, max: steps }),
      };
      const disturbance = this.checked(p + "disturbance-enabled") ? {
        initial: 0, final: this.number(p + "disturbance-final", "amplitude da carga"),
        index: this.number(p + "disturbance-index", "amostra da carga", { integer: true, min: 0, max: steps }),
      } : undefined;
      const saturation = !continuous && this.checked(p + "saturation-enabled") ? {
        lower: this.number(p + "saturation-lower", "limite inferior"),
        upper: this.number(p + "saturation-upper", "limite superior"),
      } : null;
      if (saturation && saturation.lower > saturation.upper) throw new Error("O limite inferior de atuação não pode exceder o superior.");
      const requirements: ExperimentRequirement[] = [];
      for (const metric of Object.keys(EXPERIMENT_METRICS) as ExperimentMetric[]) {
        const r = p + `requirement-${metric}-`;
        if (!this.checked(r + "enabled")) continue;
        requirements.push({
          metric, sense: this.val(r + "sense") === "lower" ? "lower" : "upper",
          limit: this.number(r + "limit", `limite do requisito ${EXPERIMENT_METRICS[metric]}`),
          tolerance: this.number(r + "tolerance", "tolerância do requisito", { min: 0 }),
        });
      }
      scenarios.push({
        id, ...(variantKey ? { plant_ref: plantRef(scenarioPlant) } : {}), x0, reference,
        ...(disturbance ? { disturbance } : {}), saturation, requirements,
        settling_fraction: this.number(p + "settling-fraction", "faixa relativa de acomodação", { min: 0 }),
        settling_absolute: this.val(p + "settling-absolute").trim() ?
          this.number(p + "settling-absolute", "faixa absoluta de acomodação", { min: 0 }) : null,
        settling_window: this.number(p + "settling-window", "janela de acomodação", { min: 2, max: steps + 1, integer: true }),
      });
    }
    const output = this.val("experiment-unit-output").trim();
    const inputUnit = this.val("experiment-unit-input").trim();
    if (!output || !inputUnit) throw new Error("Informe as unidades. Use '1' para sinais adimensionais.");
    return {
      kind: "ExperimentDefinition", schema_version: "1.0.0",
      id: `ensaio-${generateUuid()}`, revision: 1, dt, n_steps: steps,
      ...(continuous ? { time_domain: "continuous" as const } : {}),
      plant_ref: plantRef(plant), controller_refs: [controllerRef(a), controllerRef(b)], scenarios,
      units: { input: inputUnit, output }, metrics_version: "1.0.0",
    };
  }

  private start(message: string): Pending {
    const pending = { requestId: generateUuid(), session: this.session(), token: ++this.epoch };
    this.pending = pending; this.error(null); this.status(message); this.updateActionStates();
    return pending;
  }
  private current(pending: Pending): boolean {
    return this.pending?.token === pending.token && this.session() === pending.session &&
      !this.shell.getLqrWorkspace().isFileImportPending();
  }
  private requestContext(pending: Pending) {
    const lqr = this.shell.getLqrWorkspace();
    return {
      request_id: pending.requestId,
      project_id: lqr.getProjectId(),
      project_revision: Math.max(lqr.getProjectRevision(), this.client.getCommittedRevision(lqr.getProjectId())),
    };
  }
  private cancel(showStatus: boolean): void {
    const old = this.pending;
    if (!old) return;
    this.pending = null; this.epoch += 1;
    void this.client.cancel(old.requestId, { reason: "user_cancelled_comparison" }).catch(() => undefined);
    if (showStatus) this.status("Operação cancelada. Nenhum resultado novo foi arquivado.");
    this.updateActionStates();
  }
  private finish(pending: Pending): void {
    if (this.pending?.token !== pending.token) return;
    this.pending = null;
    this.updateActionStates();
  }
  private async buildPi(): Promise<void> {
    if (this.pending) return;
    let guard: Pending | null = null;
    try {
      const plant = this.objects().find((item) => item.key === this.val("experiment-plant") && isCandidatePlant(item, this.domain()));
      if (!plant) throw new Error("Selecione a planta para definir o domínio do controlador.");
      const slot = this.val("experiment-pi-slot") === "b" ? "b" : "a";
      const params = {
        kp: this.number("experiment-pi-kp", "ganho Kp"), ki: this.number("experiment-pi-ki", "ganho Ki"),
        dt: plant.value.dt === null ? null : Number(plant.value.dt),
      };
      guard = this.start("Construindo a realização P/PI no motor…");
      const ctx = this.requestContext(guard);
      const resp = this.client.buildExperimentPi
        ? await this.client.buildExperimentPi(ctx, params)
        : await this.client.execute({ ...ctx, api_version: RPC_API_VERSION, operation: "statespace.build_experiment_pi",
          payload: params, options: {}, timeout_policy: { hard_timeout_ms: 30000 } }, { commitOnSuccess: false });
      if (!this.current(guard)) return;
      if (resp.status === "failure" || !isPlainObject(resp.result) || !isPlainObject(resp.result.controller)) {
        throw new ControlLabBridgeError(resp.error?.code ?? "VALIDATION_ERROR", resp.error?.message ?? "O motor não devolveu um controlador compatível.");
      }
      const reg = await this.shell.getTypedWorkspace().registerTypedObject(resp.result.controller, { persistToIndexedDB: true });
      if (!this.current(guard)) return;
      this.refreshOptions(); this.put("experiment-controller-" + slot, reg.key);
      if (slot === "a" && !this.val("experiment-controller-b")) this.put("experiment-pi-slot", "b");
      this.status(`Controlador ${referenceLabel(objectRef(reg))} registrado para o candidato ${slot.toUpperCase()}.`);
    } catch (err) {
      if (!guard || this.current(guard)) { this.error(err); this.status(""); }
    } finally {
      if (guard) this.finish(guard);
    }
  }

  private async run(replay: boolean): Promise<void> {
    if (this.pending) return;
    let guard: Pending | null = null;
    try {
      const exp = replay ? this.archiveDef : this.buildDefinition();
      if (!exp) return;
      const lastEngine = replay ? this.viewed?.result.engine_version : undefined;
      const objects = this.objects();
      const pick = (ref: ExperimentRef): RegisteredTypedObject => {
        const match = objects.find((item) => item.key === refKey(ref) && item.kind === ref.kind);
        if (!match) throw new Error(`Dependência ausente: ${referenceLabel(ref)}. Reabra o .ctrlab completo.`);
        return match;
      };
      const plantRefs = [exp.plant_ref, ...exp.scenarios.flatMap((s) => s.plant_ref ? [s.plant_ref] : [])];
      const plants = Array.from(new Map(plantRefs.map((p) => [refKey(p), pick(p).value])).values());
      const controllers = exp.controller_refs.map((r) => pick(r).value);
      const sourceFingerprint = experimentSourceFingerprint([...plants, ...controllers]);
      guard = this.start(replay ? "Reexecutando com as revisões arquivadas…" : "Executando candidatos nos cenários selecionados…");
      const ctx = this.requestContext(guard);
      const payload = { experiment: structuredClone(exp), plants, controllers };
      const resp = this.client.runExperiment
        ? await this.client.runExperiment(ctx, payload)
        : await this.client.execute({ ...ctx, api_version: RPC_API_VERSION, operation: "statespace.run_experiment",
          payload, options: {}, timeout_policy: { hard_timeout_ms: 60000, cancel_on_supersede: false } }, { commitOnSuccess: false });
      if (!this.current(guard)) return;
      if (resp.status === "failure" || !isPlainObject(resp.result)) {
        throw new ControlLabBridgeError(resp.error?.code ?? "VALIDATION_ERROR", resp.error?.message ?? "O motor não retornou a matriz do ensaio.");
      }
      const def = readExperimentDefinition(resp.result.experiment);
      if (def.id !== exp.id || def.revision !== exp.revision || (def.time_domain ?? "discrete") !== (exp.time_domain ?? "discrete"))
        throw new Error("O resultado pertence a outra definição de ensaio.");
      const result = readExperimentResult(resp.result.result, def);
      this.viewed = { def, result, saved: false, previousEngine: lastEngine, sourceFingerprint };
      this.renderResult();
      const failed = result.cells.filter((cell) => cell.status === "failure").length;
      this.status(failed > 0 ? `Lote concluído: ${failed} de ${result.cells.length} combinações sem resultado. Confira os diagnósticos.` :
        "Lote concluído. Arquive a definição e o resultado para preservar a evidência e repetir o ensaio.");
    } catch (err) {
      if (!guard || this.current(guard)) { this.error(err); this.status(""); }
    } finally {
      if (guard) this.finish(guard);
    }
  }

  private async save(): Promise<void> {
    const selected = this.viewed;
    if (!selected || selected.saved || this.pending || this.saving) return;
    this.saving = true;
    const session = this.session();
    try {
      this.updateActionStates();
      const typed = this.shell.getTypedWorkspace();
      const lqr = this.shell.getLqrWorkspace();
      if (lqr.isFileImportPending()) return;
      const projectId = lqr.getProjectId();
      const revision = Math.max(lqr.getProjectRevision(), this.client.getCommittedRevision(projectId));
      const dependencies = [selected.def.plant_ref, ...selected.def.controller_refs,
        ...selected.def.scenarios.flatMap((scenario) => scenario.plant_ref ? [scenario.plant_ref] : [])];
      const workspace = this.objects();
      const exactItems = new Map<string, RegisteredTypedObject>();
      for (const ref of dependencies) {
        const item = workspace.find((obj) => obj.kind === ref.kind && obj.key === refKey(ref));
        if (!item) throw new Error(`Revisão indisponível para arquivamento: ${referenceLabel(ref)}.`);
        exactItems.set(item.key, item);
      }
      if (selected.sourceFingerprint !== experimentSourceFingerprint(Array.from(exactItems.values(), (item) => item.value))) {
        throw new Error("Uma revisão de origem mudou desde o cálculo. Execute novamente antes de arquivar.");
      }
      const records = [...Array.from(exactItems.values(), (item) => ({
        object_id: item.id, revision: item.revision, kind: item.kind, value: item.value,
      })), ...[selected.def, selected.result].map((obj) => ({
        object_id: obj.id, revision: obj.revision, kind: obj.kind, value: obj,
      }))];
      const outcome = await this.client.commitProject(projectId, revision, {
        require_strictly_greater: false, objects: records,
      });
      if (session !== this.session() || this.viewed !== selected || lqr.isFileImportPending()) return;
      if (outcome.project.committed_revision !== revision) throw new Error("O projeto mudou antes de arquivar. Reabra o resultado.");
      typed.adoptCommittedObjects([selected.def, selected.result]);
      selected.saved = true;
      this.refreshOptions(); this.put("experiment-archive", refKey(selected.result)); this.archiveDef = selected.def;
      this.updateHistorical(this.archiveDef);
      this.status("Ensaio e resultado arquivados. Use Salvar projeto (.ctrlab) para transportar ou reabrir a evidência.");
    } catch (err) { this.error(err); }
    finally { this.saving = false; this.updateActionStates(); }
  }

  private renderResult(): void {
    const el = this.element("experiment-results");
    if (el) el.hidden = !this.viewed;
    if (this.viewed) {
      const { def, result, previousEngine } = this.viewed;
      const metadata = this.element("experiment-result-metadata");
      if (metadata) {
        const grid = def.time_domain === "continuous" ? `contínuo · grade de saída Δt=${def.dt} s` : `Tₛ=${def.dt} s`;
        metadata.textContent = `Ensaio ${referenceLabel(def)} · resultado ${referenceLabel(result)} · ${grid} · motor ${result.engine_version} / métricas ${result.metrics_version}.` +
          (previousEngine && previousEngine !== result.engine_version ? ` Motor anterior: ${previousEngine}; a nova execução não substitui a evidência arquivada.` : "");
      }
      const matrix = this.element("experiment-matrix"); if (matrix) matrix.innerHTML = renderExperimentMatrix(result, def.units);
      this.setOptions("experiment-trajectory", result.cells.map((cell, index) =>
        selection(String(index), `${referenceLabel(cell.controller_ref)} · ${cell.scenario_id}${cell.status === "failure" ? " (sem resultado)" : ""}`)).join(""),
      String(Math.max(0, result.cells.findIndex((cell) => cell.series !== null))));
      this.page = 0;
    }
    this.renderTrajectory(); this.updateActionStates();
  }
  private renderTrajectory(): void {
    const view = this.element("experiment-trajectory-view");
    const pager = this.element("experiment-table-pages");
    if (!view) return;
    const current = this.viewed;
    const cell = current?.result.cells[Number(this.val("experiment-trajectory"))];
    if (!cell || !current || !cell.series) {
      view.textContent = cell ? "Esta combinação não tem uma trajetória válida." : "";
      if (pager) pager.hidden = true;
      return;
    }
    const s = cell.series;
    const pageLength = 100;
    const pageMax = Math.floor((s.t.length - 1) / pageLength);
    this.page = Math.max(0, Math.min(this.page, pageMax));
    const start = this.page * pageLength;
    const end = Math.min(start + pageLength, s.t.length);
    const others = current.result.cells.filter((c) => c.scenario_id === cell.scenario_id && c.series && c !== cell);
    const units = current.def.units;
    view.innerHTML = svgGraph(cell, others, units) + `<div class="experiment-scroll" role="region" aria-label="Tabela acessível da trajetória" tabindex="0">
      <table class="accessible-data-table experiment-table"><caption>Trajetória: ${escapeHtml(referenceLabel(cell.controller_ref))} · ${escapeHtml(cell.scenario_id)}</caption>
      <thead><tr><th scope="col">t [s]</th><th scope="col">r [${escapeHtml(units.output)}]</th><th scope="col">y [${escapeHtml(units.output)}]</th><th scope="col">u [${escapeHtml(units.input)}]</th><th scope="col">v [${escapeHtml(units.input)}]</th><th scope="col">d [${escapeHtml(units.input)}]</th></tr></thead>
      <tbody>${s.t.slice(start, end).map((t, local) => {
        const i = start + local;
        return `<tr>${[t, s.r[i], s.y[i], s.u[i], s.v[i], s.d[i]].map((x, col) =>
          col === 0 ? `<th scope="row">${formatSample(x)}</th>` : `<td>${formatSample(x)}</td>`).join("")}</tr>`;
      }).join("")}</tbody></table></div>`;
    if (pager) pager.hidden = pageMax === 0;
    const label = this.element("experiment-page-label");
    if (label) label.textContent = `Amostras ${start + 1}–${end} de ${s.t.length}`;
    this.disable("experiment-page-prev", this.page === 0);
    this.disable("experiment-page-next", this.page === pageMax);
  }
  private exportCsv(): void {
    if (!this.viewed || this.pending || !this.viewed.result.cells.some((c) => c.series)) return;
    const { def, result } = this.viewed;
    const content = buildExperimentCsv(def, result);
    const name = def.id.replace(/[^A-Za-z0-9_\-]/g, "-").slice(0, 64);
    this.download(new Blob([content], { type: "text/csv;charset=utf-8" }), `${name}-r${def.revision}.csv`);
  }
  reportEntries(): SessionReportCertificateItem[] {
    const byKey = new Map<string, SessionReportCertificateItem[]>();
    const objects = this.objects();
    for (const item of objects) {
      if (item.kind !== "ExperimentResult" || !isPlainObject(item.value.definition_ref)) continue;
      const ref = item.value.definition_ref;
      const definition = objects.find((x) => x.kind === "ExperimentDefinition" && x.id === ref.id && x.revision === ref.revision);
      if (!definition) continue;
      try {
        const def = readExperimentDefinition(definition.value);
        byKey.set(item.key, experimentReportRows(def, readExperimentResult(item.value, def)));
      } catch { /* Imported archives are validated before loading. Never report invalid metrics. */ }
    }
    if (this.viewed) {
      const { def, result } = this.viewed;
      byKey.set(refKey(result), experimentReportRows(def, result));
    }
    return [...byKey.values()].flat();
  }
}

function svgGraph(cell: ExperimentCell, others: ExperimentCell[], units: ExperimentDefinitionView["units"]): string {
  if (!cell.series) return "";
  const t = cell.series.t;
  interface Trace { values: readonly number[]; label: string; cls: string }
  const traces: [Trace[], Trace[]] = [
    [{ values: cell.series.r, label: "Referência", cls: "exp-series-ref" },
      { values: cell.series.y, label: `Saída — ${referenceLabel(cell.controller_ref)}`, cls: "exp-series-a" }],
    [{ values: cell.series.u, label: `Atuação — ${referenceLabel(cell.controller_ref)}`, cls: "exp-series-a" }],
  ];
  for (const [i, other] of others.entries()) {
    if (!other.series) continue;
    const label = referenceLabel(other.controller_ref);
    const cls = i === 0 ? "exp-series-b" : "exp-series-ref";
    traces[0].push({ values: other.series.y, label: `Saída — ${label}`, cls });
    traces[1].push({ values: other.series.u, label: `Atuação — ${label}`, cls });
  }
  return traces.map((entries, idx) => {
    const domain = entries.reduce<[number, number]>((limits, trace) => {
      for (const v of trace.values) { limits[0] = Math.min(limits[0], v); limits[1] = Math.max(limits[1], v); }
      return limits;
    }, [Infinity, -Infinity]);
    const lo = domain[0]; const hi = domain[1];
    const scale = Math.max(Math.abs(lo), Math.abs(hi), Number.MIN_VALUE);
    const span = (hi / scale - lo / scale) || 1;
    const duration = t.at(-1) ?? 0;
    const stride = Math.max(1, Math.ceil(t.length / 900));
    const label = idx === 0 ? `Referência e saída [${units.output}]` : `Atuação [${units.input}]`;
    const path = (values: readonly number[]): string => {
      const points: string[] = [];
      const last = t.length - 1;
      const add = (i: number): void => {
        const x = 72 + 548 * (duration === 0 ? 0 : (t[i] ?? 0) / duration);
        const y = 108 - 90 * (((values[i] ?? lo) / scale - lo / scale) / span);
        points.push(`${x.toFixed(2)},${y.toFixed(2)}`);
      };
      for (let i = 0; i < last; i += stride) add(i);
      add(last);
      return points.join(" ");
    };
    return `<figure class="experiment-plot"><figcaption>${escapeHtml(label)}</figcaption>
      <svg role="img" aria-label="${escapeHtml(label)} no mesmo cenário. A tabela abaixo fornece os valores das amostras." viewBox="0 0 645 141">
        <path class="exp-axis" d="M72 16 V109 H620"/><text x="65" y="23" text-anchor="end">${formatSample(hi)}</text><text x="65" y="110" text-anchor="end">${formatSample(lo)}</text>
        <text x="71" y="130">0 s</text><text x="620" y="130" text-anchor="end">${formatSample(duration)} s</text>
        ${entries.map((entry) => `<polyline class="${entry.cls}" points="${path(entry.values)}"/>`).join("")}
      </svg><ul class="experiment-legend">${entries.map((entry) => `<li><span aria-hidden="true" class="${entry.cls}"></span>${escapeHtml(entry.label)}</li>`).join("")}</ul></figure>`;
  }).join("");
}
