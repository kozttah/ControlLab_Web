import { parseDecimalInput } from "./decimal_input.ts";
/** Workspace controls for inspecting and simulating the same passive loop descriptor. */
import { escapeHtml } from "./accessibility.ts";
import type { ControlLabShell } from "./shell.ts";
import { decodeObjectRefKey, type RegisteredTypedObject } from "../features/typed_workspace.ts";
import { isCandidateController, isCandidatePlant } from "./experiment_comparison.ts";
import { computeCanonicalSha256, generateUuid, isPlainObject, RPC_API_VERSION, sha256Hex } from "../bridge/protocol.ts";
import { formatSample } from "../features/experiment_comparison.ts";

const MODAL = "modal-phase17-loop";
const MAX_STEPS = 1000;
const PAGE_SIZE = 40;
type Ref = { kind: string; id: string; revision: number };
type Port = { name: string; role: string; dimension: number };
type Block = { id: string; label: string; inputs: Port[]; outputs: Port[] };
type Edge = { from: string; to: string; signal: string; dimension: number; from_offset?: number; to_offset?: number };
type LoopDiagnostic = { code: string; message: string };

export interface LoopDescriptor {
  schema_version: "1.0.0";
  profile: string;
  time_domain: "continuous" | "discrete";
  dt: number | null;
  plant_ref: Ref;
  controller_ref: Ref;
  feedback_sign: "negative" | "positive";
  reference_available: boolean;
  reference_dimension: number;
  simulatable: boolean;
  reason: string | null;
  blocks: Block[];
  connections: Edge[];
  plant_state_dimension: number;
  controller_state_dimension: number;
  units: Record<string, unknown>;
  controller_internal_structure: string;
  state_basis?: string;
  exportable?: boolean;
  export_reason?: string | null;
}

interface LoopTrajectory {
  descriptor: LoopDescriptor;
  time: number[];
  signals: Record<string, number[][]>;
  diagnostics: LoopDiagnostic[];
}

function isFiniteNumber(x: unknown): x is number {
  return typeof x === "number" && Number.isFinite(x);
}

function isDimension(x: unknown, minimum = 0): x is number {
  return typeof x === "number" && Number.isSafeInteger(x) && x >= minimum && x <= 100_000;
}

function isRef(x: unknown): x is Ref {
  return isPlainObject(x) && typeof x.kind === "string" && typeof x.id === "string" &&
    x.id.length > 0 && typeof x.revision === "number" && Number.isSafeInteger(x.revision) && x.revision >= 0;
}

function isPort(x: unknown): x is Port {
  return isPlainObject(x) && typeof x.name === "string" && x.name !== "" &&
    typeof x.role === "string" && isDimension(x.dimension, 1);
}

function isBlock(x: unknown): x is Block {
  return isPlainObject(x) && typeof x.id === "string" && x.id !== "" && typeof x.label === "string" &&
    Array.isArray(x.inputs) && x.inputs.every(isPort) && Array.isArray(x.outputs) && x.outputs.every(isPort);
}

function isEdge(x: unknown): x is Edge {
  return isPlainObject(x) && typeof x.from === "string" && typeof x.to === "string" &&
    typeof x.signal === "string" && isDimension(x.dimension, 1) &&
    (x.from_offset === undefined || isDimension(x.from_offset)) &&
    (x.to_offset === undefined || isDimension(x.to_offset));
}

export function readLoopDescriptor(x: unknown): LoopDescriptor {
  if (!isPlainObject(x) || x.schema_version !== "1.0.0" || typeof x.profile !== "string" ||
      (x.time_domain !== "continuous" && x.time_domain !== "discrete") ||
      (x.time_domain === "continuous" ? x.dt !== null : !isFiniteNumber(x.dt) || x.dt <= 0) ||
      !isRef(x.plant_ref) || !isRef(x.controller_ref) ||
      (x.feedback_sign !== "negative" && x.feedback_sign !== "positive") ||
      typeof x.reference_available !== "boolean" || !isDimension(x.reference_dimension) ||
      x.reference_available !== (x.reference_dimension > 0) || typeof x.simulatable !== "boolean" ||
      (x.reason !== null && typeof x.reason !== "string") ||
      !Array.isArray(x.blocks) || x.blocks.length === 0 || x.blocks.length > 12 || !x.blocks.every(isBlock) ||
      new Set(x.blocks.map((block) => block.id)).size !== x.blocks.length ||
      !Array.isArray(x.connections) || x.connections.length > 30 || !x.connections.every(isEdge) ||
      !isDimension(x.plant_state_dimension) || !isDimension(x.controller_state_dimension) ||
      !isPlainObject(x.units) || typeof x.controller_internal_structure !== "string" ||
      (x.exportable !== undefined && typeof x.exportable !== "boolean") ||
      (x.export_reason !== undefined && x.export_reason !== null && typeof x.export_reason !== "string")) {
    throw new Error("O motor não retornou um descritor de malha reconhecido.");
  }
  const blocks = x.blocks as Block[];
  const byDirection = (which: "inputs" | "outputs"): Map<string, number> => new Map(blocks.flatMap((block) => {
    return block[which].map((port) => [`${block.id}.${port.name}`, port.dimension] as const);
  }));
  const ins = byDirection("inputs"), outs = byDirection("outputs");
  if (!x.connections.every((value) => {
    const edge = value as Edge;
    return (edge.from_offset ?? 0) + edge.dimension <= (outs.get(edge.from) ?? -1) &&
      (edge.to_offset ?? 0) + edge.dimension <= (ins.get(edge.to) ?? -1);
  })) throw new Error("Uma conexão não corresponde às portas declaradas pelo motor.");
  return x as unknown as LoopDescriptor;
}

export function readLoopTrajectory(x: unknown, expected: LoopDescriptor): LoopTrajectory {
  if (!isPlainObject(x) || computeCanonicalSha256(readLoopDescriptor(x.descriptor)) !== computeCanonicalSha256(expected)) {
    throw new Error("A trajetória não corresponde à malha inspecionada.");
  }
  if (!Array.isArray(x.time) || x.time.length < 2 || x.time.length > MAX_STEPS + 1 ||
      !x.time.every((v, i, a) => isFiniteNumber(v) && (i === 0 ? v === 0 : v > a[i - 1])) ||
      !isPlainObject(x.signals) || !("y" in x.signals) || !("u" in x.signals) ||
      ("r" in x.signals) !== expected.reference_available ||
      !Array.isArray(x.diagnostics) || !x.diagnostics.every((item) =>
        isPlainObject(item) && typeof item.code === "string" && typeof item.message === "string")) {
    throw new Error("O motor não retornou uma trajetória nominal utilizável.");
  }
  const count = x.time.length;
  if (!Object.values(x.signals).every((value) => {
    if (!Array.isArray(value) || value.length !== count) return false;
    const width = Array.isArray(value[0]) ? value[0].length : -1;
    return isDimension(width) && width <= 128 && value.every((row) => Array.isArray(row) && row.length === width && row.every(isFiniteNumber));
  })) throw new Error("As dimensões dos sinais não correspondem à grade da trajetória.");
  return x as unknown as LoopTrajectory;
}

export function readLoopPvm(result: Record<string, unknown>, expected: LoopDescriptor, request: Record<string, unknown>): Uint8Array {
  const descriptor = readLoopDescriptor(result.descriptor);
  const scenario = result.scenario;
  if (computeCanonicalSha256(descriptor) !== computeCanonicalSha256(expected) ||
      !isPlainObject(scenario) || scenario.n_steps !== request.n_steps || scenario.horizon !== request.horizon ||
      !isFiniteNumber(scenario.dt) || scenario.dt <= 0 || scenario.adaptive !== false || scenario.solver !== "RK4" ||
      !isFiniteNumber(scenario.horizon) || !isFiniteNumber(scenario.n_steps) ||
      Math.abs(scenario.dt - scenario.horizon / scenario.n_steps) > 4 * Number.EPSILON * Math.abs(scenario.dt) ||
      (request.reference !== undefined &&
        computeCanonicalSha256(Array.isArray(request.reference) ? request.reference : [request.reference]) !==
        computeCanonicalSha256(Array.isArray(scenario.reference) ? scenario.reference : [scenario.reference])) ||
      ["x0", "controller_x0"].some((key) => request[key] !== undefined &&
        computeCanonicalSha256(request[key]) !== computeCanonicalSha256(scenario[key] ?? null)) ||
      result.media_type !== "application/json" || typeof result.bytes_base64 !== "string" || result.bytes_base64.length > 5_000_000) {
    throw new Error("O arquivo não corresponde à configuração inspecionada e às condições informadas.");
  }
  const data = Uint8Array.from(atob(result.bytes_base64), (c) => c.charCodeAt(0));
  if (result.size_bytes !== data.byteLength || result.sha256 !== sha256Hex(data)) {
    throw new Error("O arquivo .pvm não passou na conferência de integridade.");
  }
  return data;
}

const ref = (item: RegisteredTypedObject): Ref => ({ kind: item.kind, id: item.id, revision: item.revision });
const refText = (item: Ref): string => `${item.id}#r${item.revision}`;
const sameRef = (left: Ref, right: Ref): boolean =>
  left.kind === right.kind && left.id === right.id && left.revision === right.revision;
const option = (value: string, label: string): string => `<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`;

export function isLoopController(item: RegisteredTypedObject): boolean {
  return item.kind === "NonlinearDynamicController" || item.kind === "DynamicController" ||
    item.kind === "StateFeedbackController";
}

export function renderPhase17LoopModalHtml(): string {
  return `<section id="phase17-loop-modal" class="modal-dialog experiment-dialog phase17-loop-dialog" role="dialog" aria-modal="true" aria-labelledby="phase17-loop-title" hidden>
    <header class="modal-header"><h2 id="phase17-loop-title">Ver malha fechada <span class="badge badge-experimental">Beta</span></h2>
      <button id="phase17-loop-close" type="button" class="touch-control btn-secondary">Fechar</button></header>
    <p>Inspecione as conexões e simule a mesma configuração, sem alterar as revisões no Workspace.</p>
    <form id="phase17-loop-selection" novalidate>
      <div class="experiment-fields">
        <label class="tool-field">Controlador (revisão fixa)<select id="phase17-loop-controller" class="touch-control"></select></label>
        <label id="phase17-loop-plant-wrap" class="tool-field">Planta (revisão fixa)<select id="phase17-loop-plant" class="touch-control"></select></label>
        <p id="phase17-loop-sign" class="experiment-note"></p>
      </div>
      <p id="phase17-loop-pinned" class="experiment-note" hidden>Usa a planta guardada na composição não linear.</p>
      <button id="phase17-loop-inspect" type="submit" class="touch-control btn-primary">Inspecionar configuração</button>
    </form>
    <p id="phase17-loop-status" role="status" aria-live="polite"></p>
    <div id="phase17-loop-error" role="alert" hidden></div>
    <section id="phase17-loop-description" aria-label="Conexões da malha" hidden></section>
    <button id="phase17-loop-compare" type="button" class="touch-control btn-secondary" hidden>Abrir comparação A/B com este candidato</button>
    <form id="phase17-loop-simulation" novalidate hidden>
      <h3>Simulação nominal</h3>
      <p id="phase17-loop-mode"></p>
      <p class="experiment-note">Use vírgula decimal e separe os componentes por espaços (ex.: 0 0 0,05 0).</p>
      <div class="experiment-fields">
        <label id="phase17-loop-reference-wrap" class="tool-field">Amplitude do degrau (componentes separados por espaços)
          <input id="phase17-loop-reference" class="touch-control" type="text" maxlength="4096" value="1"></label>
        <label id="phase17-loop-x0-wrap" class="tool-field">Estado inicial da planta (vazio = zeros)
          <input id="phase17-loop-x0" class="touch-control" type="text" maxlength="4096"></label>
        <label id="phase17-loop-c0-wrap" class="tool-field"><span id="phase17-loop-c0-label">Estado inicial do controlador</span>
          <input id="phase17-loop-c0" class="touch-control" type="text" maxlength="4096"></label>
        <label id="phase17-loop-horizon-wrap" class="tool-field">Horizonte (s)
          <input id="phase17-loop-horizon" class="touch-control" type="text" inputmode="decimal" data-decimal step="any" min="0" value="5"></label>
        <label class="tool-field"><span id="phase17-loop-steps-label">Número de intervalos de saída</span>
          <input id="phase17-loop-steps" class="touch-control" type="number" min="2" max="${MAX_STEPS}" step="1" value="100"></label>
      </div>
      <div class="panel-actions experiment-actions">
        <button id="phase17-loop-simulate" type="submit" class="touch-control btn-primary">Simular esta malha</button>
        <button id="phase17-loop-export" type="button" class="touch-control btn-secondary" hidden>Exportar esta malha para o PathView (.pvm)</button>
      </div>
      <p id="phase17-loop-export-note" class="experiment-note" hidden>Exportação passiva; abra o arquivo no PathView e execute lá explicitamente. O arquivo usa RK4 de passo fixo; os valores podem diferir da trajetória nominal.</p>
    </form>
    <section id="phase17-loop-result" aria-label="Trajetória nominal" hidden>
      <h3>Trajetória nominal</h3>
      <p id="phase17-loop-range"></p>
      <label class="tool-field">Sinal exibido<select id="phase17-loop-signal" class="touch-control"></select></label>
      <div id="phase17-loop-plot"></div>
      <div class="panel-actions experiment-actions">
        <button id="phase17-loop-prev" type="button" class="touch-control btn-secondary">Amostras anteriores</button>
        <span id="phase17-loop-page" aria-live="polite"></span>
        <button id="phase17-loop-next" type="button" class="touch-control btn-secondary">Próximas amostras</button>
      </div>
      <div id="phase17-loop-diagnostics"></div>
    </section>
    <p class="experiment-note">Uma trajetória nominal não certifica estabilidade nem robustez. Para guardar e comparar configurações SISO LTI compatíveis, use Comparar controladores.</p>
  </section>`;
}

function diagram(desc: LoopDescriptor): string {
  // Layout only: use the declared connections, never infer internal architecture from matrices.
  const order = ["reference", "error_sum", "controller", "plant"];
  const blocks = desc.blocks.length === order.length && order.every((id) => desc.blocks.some((block) => block.id === id))
    ? order.map((id) => desc.blocks.find((block) => block.id === id)!)
    : desc.blocks;
  const cols = blocks.length === 4 ? 4 : Math.min(3, blocks.length);
  const width = cols * 210;
  const rowGap = 150;
  const half = 70;
  const box = new Map(blocks.map((b, i) => [b.id, {
    x: (i % cols + 0.5) * width / cols, y: 25 + Math.floor(i / cols) * rowGap,
  }]));
  const height = 140 + Math.floor((blocks.length - 1) / cols) * rowGap;
  const location = (port: string) => box.get(port.split(".")[0] ?? "");
  return `<figure class="phase17-diagram"><figcaption>Diagrama da configuração (somente leitura)</figcaption>
    <svg role="img" aria-label="Diagrama; as conexões e portas estão listadas logo abaixo" viewBox="0 0 ${width} ${height}">
    <defs><marker id="phase17-loop-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z"/></marker></defs>
    ${desc.connections.map((edge, i) => {
      const source = location(edge.from); const target = location(edge.to);
      if (!source || !target) return "";
      let path: string; let tx: number; let ty: number;
      if (source.y === target.y && source.x !== target.x && Math.abs(source.x - target.x) < 220) {
        const direction = target.x > source.x ? 1 : -1;
        const base = source.y + (direction === 1 ? 21 : 42);
        path = `M${source.x + direction * half},${base} H${target.x - direction * half}`;
        tx = (source.x + target.x) / 2; ty = base - 4;
      } else {
        const adjusted = 5 * ((i % 5) - 2);
        const sx = source.x + adjusted, ex = target.x - adjusted;
        const mid = source.y + 73 + (i % 4) * 12;
        path = `M${sx},${source.y + 58} V${mid} H${ex} V${target.y + 58}`;
        tx = (sx + ex) / 2; ty = mid - 4;
      }
      return `<path class="phase17-wire" marker-end="url(#phase17-loop-arrow)" d="${path}"/><text x="${tx}" y="${ty}" text-anchor="middle">${escapeHtml(edge.signal.slice(0, 34))}</text>`;
    }).join("")}
    ${desc.blocks.map((b) => {
      const pos = box.get(b.id)!;
      const words = b.label.split(/\s+/u);
      const lines: string[] = [""];
      for (const word of words) {
        const last = lines.length - 1;
        if (lines[last] && (lines[last] + " " + word).length > 19 && last < 2) lines.push(word);
        else lines[last] = [lines[last], word].filter(Boolean).join(" ");
      }
      return `<rect x="${pos.x - half}" y="${pos.y}" width="${2 * half}" height="58" rx="7"/>` +
        lines.map((line, i) => `<text x="${pos.x}" y="${pos.y + 25 - (lines.length - 1) * 5 + i * 14}" text-anchor="middle">${escapeHtml(line.length > 25 ? line.slice(0, 23) + "…" : line)}</text>`).join("");
    }).join("")}</svg></figure>`;
}

const portSlice = (name: string, size: number, offset?: number): string =>
  offset === undefined ? name : `${name} [${offset + 1}${size > 1 ? `–${offset + size}` : ""}]`;

export function renderLoopDescriptor(desc: LoopDescriptor): string {
  const domain = desc.time_domain === "continuous" ? "Tempo contínuo" : `Tempo discreto · Tₛ = ${formatSample(desc.dt)} s`;
  const role = desc.reference_available ? "Tem porta de referência" : "Sem porta de referência (regulação)";
  const behavior = desc.simulatable ? "Simulável neste perfil." : "Somente inspeção neste perfil.";
  const structure = desc.controller_internal_structure === "not_declared"
    ? "Conexões internas do controlador não declaradas; a realização equivalente é exibida como um bloco."
    : desc.controller_internal_structure === "state_feedback_gain" ? "Realimentação de estados, sem estimador implícito."
      : "Composição não linear PDC + observador TS; sem substituir pela prévia nominal.";
  const ports = (values: Port[]): string => values.length
    ? values.map((p) => `${escapeHtml(p.name)} (${escapeHtml(p.role)}, dimensão ${p.dimension})`).join("; ") : "nenhuma";
  return `<h3>Configuração inspecionada</h3>
    <p><strong>Planta:</strong> ${escapeHtml(refText(desc.plant_ref))} · <strong>Controlador:</strong> ${escapeHtml(refText(desc.controller_ref))}</p>
    <p>${domain} · ${role} · Realimentação ${desc.feedback_sign === "negative" ? "negativa" : "positiva"}. ${behavior}
    ${desc.reason ? escapeHtml(desc.reason) : ""}</p><p>${structure}</p>
    ${desc.exportable ? "<p>Exportável para o PathView nesta configuração.</p>" :
      desc.export_reason ? `<p>Sem exportação direta para o PathView: ${escapeHtml(desc.export_reason)}</p>` : ""}
    ${desc.state_basis === "transfer_function_realization" ? "<p>Os estados exibidos pertencem à realização interna da função de transferência; não são coordenadas físicas identificadas.</p>" : ""}
    ${diagram(desc)}
    <h4>Conexões registradas</h4>
    ${desc.connections.length ? `<ol class="phase17-edge-list">${desc.connections.map((e) =>
      `<li><strong>${escapeHtml(e.signal)}</strong>: ${escapeHtml(portSlice(e.from, e.dimension, e.from_offset))} → ${escapeHtml(portSlice(e.to, e.dimension, e.to_offset))} (dimensão ${e.dimension})</li>`).join("")}</ol>`
      : "<p>Conexões detalhadas indisponíveis neste perfil.</p>"}
    <details><summary>Portas e papéis por bloco</summary><dl>${desc.blocks.map((b) =>
      `<dt><strong>${escapeHtml(b.label)}</strong></dt><dd>Entradas: ${ports(b.inputs)}. Saídas: ${ports(b.outputs)}.</dd>`).join("")}</dl></details>`;
}

const SIGNAL_NAMES: Record<string, string> = {
  r: "Referência r", y: "Medida da planta y", u: "Atuação u", e: "Erro e", x: "Estado simulado x", y_hat: "Medida estimada ŷ",
  controller_state: "Estado do controlador", x_hat: "Estimativa x̂", estimation_error: "Erro de estimação x − x̂",
};

function plot(ts: number[], values: number[], label: string): string {
  let lo = Infinity, hi = -Infinity;
  for (const v of values) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  const scale = Math.max(Math.abs(lo), Math.abs(hi), Number.MIN_VALUE);
  const span = (hi / scale - lo / scale) || 1;
  const duration = ts.at(-1) ?? 1;
  const points = ts.map((t, i) => `${(72 + 544 * t / duration).toFixed(2)},${(108 - 86 * ((values[i]! / scale - lo / scale) / span)).toFixed(2)}`).join(" ");
  return `<figure class="experiment-plot"><figcaption>${escapeHtml(label)}</figcaption>
    <svg role="img" aria-label="${escapeHtml(label)} em função do tempo. Os valores estão na tabela." viewBox="0 0 645 141">
      <path class="exp-axis" d="M72 16 V109 H620"/><text x="65" y="23" text-anchor="end">${formatSample(hi)}</text><text x="65" y="110" text-anchor="end">${formatSample(lo)}</text>
      <text x="72" y="130">0 s</text><text x="620" y="130" text-anchor="end">${formatSample(duration)} s</text>
      <polyline class="exp-series-a" points="${points}"/></svg></figure>`;
}

interface LoopSelection { plant: RegisteredTypedObject | undefined; controller: RegisteredTypedObject }

function declaredPlant(controller: RegisteredTypedObject): { id: string; revision: number } | null {
  const provenance = controller.value.provenance;
  if (!isPlainObject(provenance)) return null;
  for (const host of [provenance, provenance.ts_observer]) {
    if (!isPlainObject(host) || !isPlainObject(host.plant_ref)) continue;
    const { id, revision } = host.plant_ref;
    if (typeof id === "string" && typeof revision === "number" && Number.isSafeInteger(revision)) return { id, revision };
  }
  return null;
}

function compatiblePlant(item: RegisteredTypedObject, controller?: RegisteredTypedObject): boolean {
  return (item.kind === "StateSpace" || (item.kind === "TransferFunction" && controller?.kind !== "StateFeedbackController")) &&
    (!controller || controller.value.dt === item.value.dt);
}

export class Phase17LoopController {
  private readonly modal: HTMLElement | null;
  private readonly shell: ControlLabShell;
  private readonly root: HTMLElement;
  private pending: string | null = null;
  private descriptor: LoopDescriptor | null = null;
  private trajectory: LoopTrajectory | null = null;
  private sourceStamp: string | null = null;
  private optionsStamp = "";
  private page = 0;

  constructor(shell: ControlLabShell, root: HTMLElement) {
    this.shell = shell; this.root = root; this.modal = this.el("phase17-loop-modal");
    if (!this.modal) return;
    this.el("btn-workspace-loop")?.addEventListener("click", (e) => this.open(e.currentTarget as HTMLElement));
    this.el("phase17-loop-close")?.addEventListener("click", () => this.close());
    for (const key of ["controller", "plant"]) {
      this.el(`phase17-loop-${key}`)?.addEventListener("change", () => {
        this.invalidate(); this.refreshChoices();
      });
    }
    this.el("phase17-loop-selection")?.addEventListener("submit", (e: Event) => { e.preventDefault(); void this.invoke(false); });
    this.el("phase17-loop-simulation")?.addEventListener("submit", (e: Event) => { e.preventDefault(); void this.invoke(true); });
    this.el("phase17-loop-export")?.addEventListener("click", () => { void this.invoke(true, true); });
    for (const key of ["reference", "x0", "c0", "horizon", "steps"]) {
      this.el(`phase17-loop-${key}`)?.addEventListener("input", () => {
        if (this.trajectory && !this.pending) {
          this.trajectory = null;
          this.hidden("phase17-loop-result", true);
          this.message("phase17-loop-status", "Condições alteradas. Execute para obter uma nova trajetória.");
        }
      });
    }
    this.el("phase17-loop-compare")?.addEventListener("click", () => this.openComparison());
    this.el("phase17-loop-signal")?.addEventListener("change", () => { this.page = 0; this.renderTrajectory(); });
    this.el("phase17-loop-prev")?.addEventListener("click", () => { this.page--; this.renderTrajectory(); });
    this.el("phase17-loop-next")?.addEventListener("click", () => { this.page++; this.renderTrajectory(); });
    this.modal.addEventListener("keydown", (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); this.close(); return; }
      if (e.key === "Tab" && this.modal) {
        const focusable = Array.from(this.modal.querySelectorAll<HTMLElement>("button:not(:disabled), select:not(:disabled), input:not(:disabled), summary, [tabindex='0']"))
          .filter((item) => item.getClientRects().length > 0);
        const first = focusable[0], last = focusable.at(-1);
        if (e.shiftKey && this.modal.ownerDocument.activeElement === first && last) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && this.modal.ownerDocument.activeElement === last && first) { e.preventDefault(); first.focus(); }
      }
    });
  }

  private el<T extends HTMLElement = HTMLElement>(id: string): T | null { return this.root.querySelector<T>(`#${id}`); }
  private val(id: string): string { return this.el<HTMLInputElement | HTMLSelectElement>(id)?.value ?? ""; }
  private set(id: string, value: string): void { const element = this.el<HTMLInputElement | HTMLSelectElement>(id); if (element) element.value = value; }
  private hidden(id: string, hidden: boolean): void { const element = this.el(id); if (element) element.hidden = hidden; }
  private disabled(id: string, disabled: boolean): void {
    const element = this.el<HTMLButtonElement | HTMLSelectElement>(id);
    if (element) element.disabled = disabled;
  }
  private message(id: string, value: string): void { const element = this.el(id); if (element) element.textContent = value; }
  private error(message: string): void {
    this.message("phase17-loop-error", message);
    this.hidden("phase17-loop-error", !message);
    if (message) this.el("phase17-loop-error")?.scrollIntoView?.({ block: "nearest" });
  }
  private items(): RegisteredTypedObject[] {
    return this.shell.getTypedWorkspace().listRegisteredObjects(["StateSpace", "TransferFunction", "StateFeedbackController", "DynamicController", "NonlinearDynamicController"]);
  }
  private objectFor(id: string): RegisteredTypedObject | null {
    const key = decodeObjectRefKey(this.val(id));
    return key ? this.shell.getTypedWorkspace().getRegisteredObject(key) : null;
  }
  private replaceOptions(id: string, choices: string): void {
    const element = this.el<HTMLSelectElement>(id);
    if (element && element.dataset.loopOptions !== choices) {
      const old = element.value;
      element.innerHTML = choices; element.dataset.loopOptions = choices;
      if (Array.from(element.options).some((entry) => entry.value === old)) element.value = old;
    }
  }
  private stamp(selection: LoopSelection): string {
    return computeCanonicalSha256({
      project: this.shell.getLqrWorkspace().getProjectId(), generation: this.shell.getTypedWorkspace().getSessionGeneration(),
      controller: selection.controller.value, plant: selection.plant?.value ?? null,
    });
  }
  private selection(): LoopSelection | null {
    const controller = this.objectFor("phase17-loop-controller");
    if (!controller || !isLoopController(controller)) return null;
    if (controller.kind === "NonlinearDynamicController") return { plant: undefined, controller };
    const plant = this.objectFor("phase17-loop-plant");
    if (!plant || !compatiblePlant(plant, controller)) return null;
    const pinned = declaredPlant(controller);
    if (pinned && (plant.id !== pinned.id || plant.revision !== pinned.revision)) return null;
    return { plant, controller };
  }

  private eligibleComparison(selection: LoopSelection | null): selection is LoopSelection & {plant: RegisteredTypedObject} {
    return !!selection?.plant && isCandidatePlant(selection.plant) && isCandidateController(selection.controller);
  }

  private openComparison(): void {
    const current = this.selection();
    if (!this.descriptor?.simulatable || !this.eligibleComparison(current)) return;
    const btn = this.el("btn-workspace-compare");
    if (!btn) return;
    const detail = { plantKey: current.plant.key, controllerKey: current.controller.key };
    this.close();
    btn.dispatchEvent(new CustomEvent("controllab:open-comparison", { bubbles: true, detail }));
  }

  open(trigger: HTMLElement, controllerKey?: string): void {
    if (!this.modal) return;
    if (this.shell.getOpenModalId() !== MODAL) this.shell.openModal(MODAL, trigger);
    this.invalidate();
    this.optionsStamp = "";
    this.refreshChoices();
    if (controllerKey) this.set("phase17-loop-controller", controllerKey);
    this.set("phase17-loop-plant", "");
    this.refreshChoices();
    this.render();
    this.el("phase17-loop-close")?.focus();
  }

  private close(): void {
    this.invalidate();
    if (this.shell.getOpenModalId() === MODAL) this.shell.closeModal(MODAL);
    if (this.modal) this.modal.hidden = true;
  }

  render(): void {
    if (!this.modal) return;
    const open = this.shell.getOpenModalId() === MODAL;
    this.modal.hidden = !open;
    if (!open) { if (this.pending || this.descriptor) this.invalidate(); return; }
    const stamp = JSON.stringify(this.shell.getTypedWorkspace().listRegisteredObjectKeys());
    if (stamp !== this.optionsStamp) { this.optionsStamp = stamp; this.refreshChoices(); }
    if (this.sourceStamp) {
      const current = this.selection();
      if (!current || this.stamp(current) !== this.sourceStamp) {
        this.invalidate();
        this.message("phase17-loop-status", "Uma revisão ou a sessão mudou. Inspecione a configuração novamente.");
      }
    }
  }

  private refreshChoices(): void {
    const items = this.items();
    const controllers = items.filter(isLoopController);
    this.replaceOptions("phase17-loop-controller", option("", "Selecione um controlador") +
      controllers.map((ctl) => option(ctl.key, refText(ref(ctl)))).join(""));
    const chosen = controllers.find((ctl) => ctl.key === this.val("phase17-loop-controller"));
    const nonlinear = chosen?.kind === "NonlinearDynamicController";
    const pinned = chosen && !nonlinear ? declaredPlant(chosen) : null;
    this.hidden("phase17-loop-plant-wrap", nonlinear);
    this.hidden("phase17-loop-pinned", !nonlinear && !pinned);
    this.hidden("phase17-loop-sign", !chosen);
    const savedPlant = chosen?.value.plant;
    const embedded = nonlinear && isRef(savedPlant) ? savedPlant : null;
    if (embedded) this.message("phase17-loop-pinned", `Planta guardada na composição: ${refText(embedded)}.`);
    else if (nonlinear) this.message("phase17-loop-pinned", "Usa a planta guardada na composição não linear.");
    else if (pinned) this.message("phase17-loop-pinned", `A revisão do controlador está associada à planta ${pinned.id}#r${pinned.revision}.`);
    this.message("phase17-loop-sign", chosen && (chosen.value.feedback_sign === "positive" || chosen.value.feedback_sign === "negative")
      ? `Sinal declarado no controlador: ${chosen.value.feedback_sign === "negative" ? "negativo" : "positivo"}.`
      : "O motor confirma o sinal da realimentação.");
    const plants = items.filter((plant) => compatiblePlant(plant, chosen) &&
      (!pinned || plant.id === pinned.id && plant.revision === pinned.revision));
    this.replaceOptions("phase17-loop-plant", option("", pinned && !plants.length ? "A revisão associada não está nesta sessão" : "Selecione uma planta compatível") +
      plants.map((plant) => option(plant.key, refText(ref(plant)))).join(""));
    if (pinned && plants.length === 1) this.set("phase17-loop-plant", plants[0]!.key);
    this.disabled("phase17-loop-plant", nonlinear || !!pinned);
    this.updateButtons();
  }

  private updateButtons(): void {
    this.disabled("phase17-loop-inspect", this.pending !== null || !this.selection());
    this.disabled("phase17-loop-simulate", this.pending !== null || !this.descriptor?.simulatable);
    this.disabled("phase17-loop-export", this.pending !== null || this.descriptor?.exportable !== true);
    for (const name of ["reference", "x0", "c0", "horizon", "steps"]) this.disabled(`phase17-loop-${name}`, this.pending !== null);
  }

  private invalidate(): void {
    const pending = this.pending;
    this.pending = null; this.descriptor = null; this.trajectory = null; this.sourceStamp = null;
    if (pending) void this.shell.getClient().cancel(pending, { reason: "loop_selection_changed" }).catch(() => undefined);
    this.hidden("phase17-loop-description", true);
    this.hidden("phase17-loop-compare", true);
    this.hidden("phase17-loop-simulation", true);
    this.hidden("phase17-loop-result", true);
    this.message("phase17-loop-status", "");
    this.error("");
    this.updateButtons();
  }

  private vector(id: string, dimension: number, label: string): number[] | undefined {
    const raw = this.val(id).trim();
    if (!raw) return undefined;
    const values = raw.split(/[\s;]+/u).map((item) => parseDecimalInput(item));
    if (values.length !== dimension || !values.every(isFiniteNumber)) {
      this.el(id)?.focus();
      throw new Error(`${label}: informe ${dimension} valor(es) finito(s), separados por espaços.`);
    }
    return values;
  }

  private simulationParams(desc: LoopDescriptor): Record<string, unknown> {
    const n = this.val("phase17-loop-steps").trim();
    const nSteps = Number(n);
    if (!n || !Number.isSafeInteger(nSteps) || nSteps < 2 || nSteps > MAX_STEPS) {
      this.el("phase17-loop-steps")?.focus();
      throw new Error(`Informe entre 2 e ${MAX_STEPS} intervalos inteiros.`);
    }
    const continuous = desc.time_domain === "continuous";
    const horizon = continuous ? parseDecimalInput(this.val("phase17-loop-horizon")) : null;
    if (continuous && (!isFiniteNumber(horizon) || horizon <= 0)) {
      this.el("phase17-loop-horizon")?.focus();
      throw new Error("Informe um horizonte positivo e finito.");
    }
    const x0 = this.vector("phase17-loop-x0", desc.plant_state_dimension, "Estado inicial da planta");
    const c0 = this.vector("phase17-loop-c0", desc.controller_state_dimension, "Estado inicial do controlador");
    const reference = desc.reference_available
      ? this.vector("phase17-loop-reference", desc.reference_dimension, "Amplitude da referência") ?? Array<number>(desc.reference_dimension).fill(1)
      : null;
    return { n_steps: nSteps, ...(continuous ? { horizon } : {}), ...(x0 ? { x0 } : {}),
      ...(c0 ? { controller_x0: c0 } : {}), reference: reference?.length === 1 ? reference[0] : reference };
  }

  private current(requestId: string, stamp: string): boolean {
    const active = this.selection();
    return this.pending === requestId && this.shell.getOpenModalId() === MODAL && active !== null &&
      !this.shell.getLqrWorkspace().isFileImportPending() && this.stamp(active) === stamp;
  }

  private async invoke(simulate: boolean, exportFile = false): Promise<void> {
    if (this.pending) return;
    if (this.shell.getLqrWorkspace().isFileImportPending()) {
      this.error("Aguarde a importação do projeto terminar antes de inspecionar ou simular.");
      return;
    }
    const selection = this.selection();
    if (!selection) return;
    const desc = this.descriptor;
    if ((simulate && !desc?.simulatable) || (exportFile && desc?.exportable !== true)) return;
    const request = generateUuid();
    const stamp = this.stamp(selection);
    let submitted = false;
    try {
      this.error("");
      const payload: Record<string, unknown> = {
        controller_ref: ref(selection.controller), ...(selection.plant ? { plant_ref: ref(selection.plant) } : {}),
        ...(simulate && desc ? this.simulationParams(desc) : {}),
      };
      this.pending = request;
      submitted = true;
      this.sourceStamp = stamp;
      if (!simulate) {
        this.descriptor = null;
        this.hidden("phase17-loop-description", true);
        this.hidden("phase17-loop-simulation", true);
        this.hidden("phase17-loop-compare", true);
      }
      if (!exportFile) this.hidden("phase17-loop-result", true);
      this.message("phase17-loop-status", exportFile ? "Preparando arquivo passivo para o PathView…" :
        simulate ? "Simulando a configuração inspecionada…" : "Conferindo as portas e ligações no motor…");
      this.updateButtons();
      const client = this.shell.getClient();
      const lqr = this.shell.getLqrWorkspace();
      const projectId = lqr.getProjectId();
      const response = await client.execute({
        request_id: request, project_id: projectId,
        project_revision: Math.max(lqr.getProjectRevision(), client.getCommittedRevision(projectId)),
        api_version: RPC_API_VERSION,
        operation: exportFile ? "statespace.export_closed_loop_pvm" : simulate ? "statespace.simulate_closed_loop" : "statespace.inspect_closed_loop",
        payload, options: {}, timeout_policy: { hard_timeout_ms: 45000 },
      }, { commitOnSuccess: false });
      if (!this.current(request, stamp)) return;
      if (response.status === "failure" || !isPlainObject(response.result)) {
        throw new Error(response.error ? `${response.error.code}: ${response.error.message}` : "O motor não devolveu uma configuração válida.");
      }
      if (exportFile && desc) {
        this.downloadVerifiedPvm(response.result, desc, payload);
        this.message("phase17-loop-status", "Arquivo .pvm baixado. Abra no PathView para executar explicitamente.");
      } else if (simulate && desc) {
        this.trajectory = readLoopTrajectory(response.result, desc);
        this.renderTrajectory(true);
        this.el("phase17-loop-result")?.scrollIntoView?.({ block: "start" });
        this.message("phase17-loop-status", "Trajetória disponível para a configuração acima.");
      } else {
        const descriptor = readLoopDescriptor(response.result.descriptor);
        if (!sameRef(descriptor.controller_ref, ref(selection.controller)) ||
            (selection.plant && !sameRef(descriptor.plant_ref, ref(selection.plant)))) {
          throw new Error("A configuração retornada não usa as revisões selecionadas.");
        }
        this.descriptor = descriptor;
        this.renderDescriptor(descriptor);
        if (descriptor.simulatable) this.el("phase17-loop-description")?.scrollIntoView?.({ block: "nearest" });
        this.message("phase17-loop-status", "Configuração inspecionada.");
      }
    } catch (e) {
      if (!submitted || this.current(request, stamp)) {
        this.error(e instanceof Error ? e.message : String(e));
        this.message("phase17-loop-status", "");
      }
    } finally {
      if (this.pending === request) { this.pending = null; this.updateButtons(); }
    }
  }

  private downloadVerifiedPvm(result: Record<string, unknown>, descriptor: LoopDescriptor, request: Record<string, unknown>): void {
    if (!this.modal) return;
    const bytes = readLoopPvm(result, descriptor, request);
    const doc = this.modal.ownerDocument;
    // The content and its integrity are verified before offering a passive download.
    const buffer = new ArrayBuffer(bytes.byteLength);
    new Uint8Array(buffer).set(bytes);
    const url = URL.createObjectURL(new Blob([buffer], { type: "application/json" }));
    const link = doc.createElement("a");
    link.href = url;
    link.style.display = "none";
    link.download = "malha-fechada-" + descriptor.controller_ref.id.replace(/[^A-Za-z0-9_-]/g, "-").slice(0, 60) +
      "-r" + descriptor.controller_ref.revision + ".pvm";
    doc.body.append(link);
    try { link.click(); } finally { link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
  }

  private renderDescriptor(desc: LoopDescriptor): void {
    const el = this.el("phase17-loop-description");
    if (el) { el.hidden = false; el.innerHTML = renderLoopDescriptor(desc); }
    this.hidden("phase17-loop-simulation", !desc.simulatable);
    this.hidden("phase17-loop-compare", !desc.simulatable || !this.eligibleComparison(this.selection()));
    this.hidden("phase17-loop-export", desc.exportable !== true);
    this.hidden("phase17-loop-export-note", desc.exportable !== true);
    this.hidden("phase17-loop-reference-wrap", !desc.reference_available);
    this.hidden("phase17-loop-x0-wrap", desc.plant_state_dimension === 0);
    this.hidden("phase17-loop-c0-wrap", desc.controller_state_dimension === 0);
    this.hidden("phase17-loop-horizon-wrap", desc.time_domain === "discrete");
    this.message("phase17-loop-steps-label", desc.time_domain === "discrete" ? "Número de passos (respeita Tₛ do modelo)" : "Número de intervalos na grade de saída");
    this.message("phase17-loop-c0-label", desc.controller_internal_structure === "ts_pdc_observer"
      ? "Estimativa inicial x̂(0) (vazio = valor do controlador)" : "Estado inicial do controlador (vazio = valor registrado)");
    this.message("phase17-loop-mode", desc.reference_available ? "Degrau de referência e condições iniciais."
      : "Esta malha regula por condição inicial, sem referência. Para ver uma resposta, informe um estado inicial não nulo dentro do domínio do modelo.");
    this.set("phase17-loop-reference", Array<string>(desc.reference_dimension).fill("1").join(" "));
    this.set("phase17-loop-x0", ""); this.set("phase17-loop-c0", "");
  }

  private renderTrajectory(reset = false): void {
    const data = this.trajectory;
    if (!data) return;
    const choices = Object.entries(data.signals).flatMap(([signal, rows]) => (rows[0] ?? []).map((_, i, first) => {
      const base = SIGNAL_NAMES[signal] ?? signal;
      const units = data.descriptor.units[signal];
      const unit = Array.isArray(units) && typeof units[i] === "string" ? units[i] : "";
      const label = base + (first.length > 1 ? ` [${i + 1}]` : "") + (unit ? ` (${unit})` : "");
      return { signal, i, label, token: JSON.stringify([signal, i]) };
    }));
    if (!choices.length) return;
    this.replaceOptions("phase17-loop-signal", choices.map((entry) => option(entry.token, entry.label)).join(""));
    if (reset) {
      this.page = 0;
      this.set("phase17-loop-signal", (choices.find((entry) => entry.signal === "y") ?? choices[0]!).token);
      const diag = this.el("phase17-loop-diagnostics");
      if (diag) diag.innerHTML = data.diagnostics.length ? `<ul>${data.diagnostics.map((item) =>
        `<li>${escapeHtml(item.code)}: ${escapeHtml(item.message)}</li>`).join("")}</ul>` : "";
    }
    const selected = choices.find((entry) => entry.token === this.val("phase17-loop-signal")) ?? choices[0]!;
    const values = data.signals[selected.signal]!.map((row) => row[selected.i]!);
    const numPages = Math.ceil(data.time.length / PAGE_SIZE);
    this.page = Math.min(numPages - 1, Math.max(0, this.page));
    const start = PAGE_SIZE * this.page, end = Math.min(start + PAGE_SIZE, data.time.length);
    const graph = this.el("phase17-loop-plot");
    if (graph) graph.innerHTML = plot(data.time, values, selected.label) +
      `<div class="experiment-scroll" role="region" aria-label="Amostras do sinal selecionado" tabindex="0"><table class="accessible-data-table experiment-table">
      <caption>Amostras de ${escapeHtml(selected.label)}</caption><thead><tr><th scope="col">Tempo (s)</th><th scope="col">Valor</th></tr></thead>
      <tbody>${data.time.slice(start, end).map((t, offset) =>
        `<tr><th scope="row">${formatSample(t)}</th><td>${formatSample(values[start + offset])}</td></tr>`).join("")}</tbody></table></div>`;
    this.message("phase17-loop-page", `Amostras ${start + 1}–${end} de ${data.time.length}`);
    this.message("phase17-loop-range", `Horizonte: ${formatSample(data.time.at(-1))} s. ${data.time.length} amostras.`);
    this.disabled("phase17-loop-prev", this.page === 0);
    this.disabled("phase17-loop-next", this.page === numPages - 1);
    this.hidden("phase17-loop-result", false);
  }
}
