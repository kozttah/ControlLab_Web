import { parseDecimalInput, decimalInputText } from "../../app/decimal_input.ts";
/**
 * Bancada da Aba 5 — Controle Fuzzy e ANFIS
 * seguindo CL-UX-DIR-001 v1.0.0 Seção 4.5 (`WP-UX-REFACTOR-03-MIMO-FUZZY-LMI`)
 * e inspirada em `docs/references/legacy_fuzzy_lab/`.
 *
 * Responsabilidades estritas de UI/Apresentação (F8):
 * - Sistema Fuzzy canônico inicial pré-populado (2 entradas, 3 funções de pertinência
 *   por entrada, matriz completa 3×3 de regras) pronto para registro no Workspace.
 * - Editor visual de funções de pertinência (`#fuzzy-mf-svg`) sincronizado com
 *   parâmetros numéricos `(a, b, c, d)` / `(c, σ)`.
 * - Editor matricial 2D de regras (`#fuzzy-rules-matrix`) + cobertura.
 * - Interoperabilidade IEEE 1855-2016 FML (`fuzzy.import_fml`, `fuzzy.export_fml`)
 *   e banner científico explícito distinguindo aproximador estático de `TSStateSpace`.
 * - Superfície de controle (`fuzzy.evaluate_surface`) com barra `[SVG]`/`[PNG]` +
 *   tabela acessível WCAG 2.2 AA (`#fuzzy-surface-table-slot`) e avaliador pontual (`fuzzy.evaluate`).
 *
 * 100% compatível com erasableSyntaxOnly, verbatimModuleSyntax e FakeElement/FakeDocument.
 */

import type { ControlLabEngineClient } from "../../bridge/client.ts";
import {
  ControlLabBridgeError,
  generateUuid,
  isPlainObject,
  RPC_API_VERSION,
  type Provenance,
  type RpcResponse,
} from "../../bridge/protocol.ts";
import {
  escapeHtml,
  formatNumericDisplay,
  getThemeTokens,
} from "../../app/accessibility.ts";
import type { ControlLabShell } from "../../app/shell.ts";
import {
  buildAccessibleChartTable,
  buildFuzzySurfaceChartModel,
  renderAccessibleTableHtml,
  renderFuzzySurfaceSvg,
  type FuzzySurfaceChartModel,
} from "../../charts/scientific_chart.ts";

export interface FuzzyExportModalPayload {
  title: string;
  filename: string;
  mimeType: string;
  content: string;
  offlineDesign?: boolean;
}

export interface FuzzyViewOptions {
  shell: ControlLabShell;
  client: ControlLabEngineClient;
  container: HTMLElement;
  onRequestRender?: () => void;
  onOpenExportModal?: (payload: FuzzyExportModalPayload, trigger: HTMLElement | null) => void;
}

export interface FuzzyTermSpec {
  name: string;
  mf?: string;
  type?: string;
  params: number[];
  coefficients?: number[];
  bias_last?: boolean;
}

export interface FuzzyVariableSpec {
  name: string;
  universe: [number, number];
  terms: FuzzyTermSpec[];
}

export interface FuzzyRuleSpec {
  name: string;
  connector: "and" | "or";
  antecedents: Record<string, string>;
  consequents: Record<string, string>;
  weight: number;
}

export interface CanonicalFuzzySystemDraft {
  schema_version: "1.0.0";
  id: string;
  revision: number;
  kind: "FuzzySystem";
  inference_type: "mamdani" | "ts";
  fml_profile: string;
  is_dynamic_model: false;
  input_variables: FuzzyVariableSpec[];
  output_variables: FuzzyVariableSpec[];
  rules: FuzzyRuleSpec[];
  operators: Record<string, string>;
  provenance: Record<string, unknown>;
}


type VariableRole = "input" | "output";

function variables(model: CanonicalFuzzySystemDraft, role: VariableRole): FuzzyVariableSpec[] {
  return role === "input" ? model.input_variables : model.output_variables;
}

function uniqueName(prefix: string, existing: { name: string }[], start = existing.length + 1): string {
  const names = new Set(existing.map(item => item.name));
  let i = start;
  while (names.has(prefix + i)) i++;
  return prefix + i;
}

// Preserve the affine mapping on the slice where the added/removed input is zero.
function resizeLinearTerms(model: CanonicalFuzzySystemDraft, index: number, adding: boolean): void {
  const oldCount = model.input_variables.length;
  for (const output of model.output_variables) {
    for (const term of output.terms) {
      if ((term.type ?? term.mf) !== "linear") continue;
      let slopes: number[];
      let bias = 0;
      const biasFirst = term.bias_last === false;
      if (term.params.length === 1) {
        slopes = Array(oldCount).fill(0);
        bias = term.params[0];
      } else if (term.params.length === oldCount) {
        slopes = [...term.params];
      } else {
        slopes = biasFirst ? term.params.slice(1) : term.params.slice(0, -1);
        bias = biasFirst ? term.params[0] : term.params[oldCount];
      }
      if (adding) slopes.splice(index, 0, 0);
      else slopes.splice(index, 1);
      term.params = biasFirst ? [bias, ...slopes] : [...slopes, bias];
      term.coefficients = [...term.params];
    }
  }
}

function addVariable(model: CanonicalFuzzySystemDraft, role: VariableRole): string {
  const vars = variables(model, role);
  const name = uniqueName(role === "input" ? "x" : "y", [...model.input_variables, ...model.output_variables], vars.length + 1);
  const term = role === "output" && model.inference_type === "ts"
    ? { name: "T1", type: "constant", params: [0], coefficients: [0] }
    : { name: "T1", mf: "trapezoidal", params: [-1, -1, 1, 1] };
  if (role === "input") resizeLinearTerms(model, vars.length, true);
  vars.push({ name, universe: [-1, 1], terms: [term] });
  for (const rule of model.rules) {
    (role === "input" ? rule.antecedents : rule.consequents)[name] = term.name;
  }
  return name;
}

function removeVariable(model: CanonicalFuzzySystemDraft, role: VariableRole, name: string): string {
  const vars = variables(model, role);
  const index = vars.findIndex(v => v.name === name);
  if (index < 0 || vars.length <= 1) return name;
  if (role === "input") resizeLinearTerms(model, index, false);
  vars.splice(index, 1);
  for (const rule of model.rules) delete (role === "input" ? rule.antecedents : rule.consequents)[name];
  return vars[Math.min(index, vars.length - 1)].name;
}

function editVariable(model: CanonicalFuzzySystemDraft, role: VariableRole, oldName: string, name: string, lo: number, hi: number): void {
  const variable = variables(model, role).find(v => v.name === oldName);
  if (!variable) throw new Error("Variável desconhecida.");
  if (!name.trim() || Object.hasOwn(Object.prototype, name) || name === "prototype"
    || [...model.input_variables, ...model.output_variables].some(v => v !== variable && v.name === name)) {
    throw new Error("Informe um nome único e válido para a variável.");
  }
  if (!Number.isFinite(lo) || !Number.isFinite(hi) || lo >= hi) throw new Error("O mínimo do universo deve ser menor que o máximo e ambos devem ser finitos.");
  variable.universe = [lo, hi];
  if (name === oldName) return;
  variable.name = name;
  for (const rule of model.rules) {
    const terms = role === "input" ? rule.antecedents : rule.consequents;
    if (Object.hasOwn(terms, oldName)) {
      terms[name] = terms[oldName];
      delete terms[oldName];
    }
  }
}

function newRule(model: CanonicalFuzzySystemDraft): FuzzyRuleSpec {
  const defaults = (vars: FuzzyVariableSpec[]) => Object.fromEntries(vars.map(v => [v.name, v.terms[0].name]));
  return { name: uniqueName("R", model.rules), connector: "and", antecedents: defaults(model.input_variables),
    consequents: defaults(model.output_variables), weight: 1 };
}

function setElHidden(el: Element | null | undefined, hidden: boolean): void {
  if (!el) return;
  if (hidden) el.setAttribute("hidden", "true");
  else el.removeAttribute("hidden");
}

function buildDefaultAnfisRows(mode: "sin_linear" | "quadratic" = "sin_linear"): number[][] {
  const rows: number[][] = [];
  for (let i = 0; i < 20; i += 1) {
    const x1 = Number((-3.0 + i * 0.3).toFixed(4));
    const x2 = Number((-2.0 + ((i * 7) % 20) * 0.2).toFixed(4));
    const yVal =
      mode === "quadratic"
        ? 0.2 * x1 * x1 - 0.3 * x2
        : Math.sin(x1) + 0.5 * x2;
    rows.push([x1, x2, Number(yVal.toFixed(6))]);
  }
  return rows;
}

const DEFAULT_ANFIS_DATASET_JSON = JSON.stringify(buildDefaultAnfisRows("sin_linear"));

interface AnfisTable {
  names: string[];
  rows: number[][];
}

type AnfisRole = "x" | "y" | "omit";

interface AnfisInputSelection {
  index: number;
  count: number;
  family: string;
  field: HTMLInputElement | null;
}

// Keep this UI preflight aligned with control_lab/fuzzy/anfis.py.
const ANFIS_MIN_MFS = 2;
const ANFIS_MAX_MFS = 10;
const ANFIS_MAX_RULES = 512;

function anfisTrainSampleCount(rows: number, split: number): number {
  if (rows < 6 || split === 0) return rows;
  const requested = rows * split;
  const lower = Math.floor(requested);
  // Python round() resolves exact ties to the even integer.
  const validation = requested - lower === 0.5 ? lower + lower % 2 : Math.round(requested);
  return rows - Math.max(1, validation);
}

function invalidAnfis(message: string): never {
  throw new ControlLabBridgeError("VALIDATION_ERROR", message);
}

function anfisCsvRecords(text: string): string[][] {
  const firstLine = text.split(/\r?\n/, 1)[0].replace(/"(?:[^"]|"")*"/g, "");
  const delimiter = [",", ";", "\t"].find(token => firstLine.includes(token));
  if (!delimiter) return text.split(/\r?\n/).filter(line => line.trim()).map(line => line.trim().split(/\s+/));
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  let endQuote = false;
  for (let i = 0; i <= text.length; i++) {
    const char = text[i];
    if (quoted) {
      if (char === undefined) return invalidAnfis("Campo CSV com aspas sem fechamento.");
      if (char !== '"') cell += char;
      else if (text[i + 1] === '"') { cell += '"'; i++; }
      else { quoted = false; endQuote = true; }
    } else if (char === delimiter) {
      row.push(cell.trim());
      cell = "";
      endQuote = false;
    } else if (char === undefined || char === "\n" || char === "\r") {
      row.push(cell.trim());
      if (row.length > 1 || row[0]) rows.push(row);
      row = [];
      cell = "";
      endQuote = false;
      if (char === "\r" && text[i + 1] === "\n") i++;
    } else if (char === '"' && !cell.trim() && !endQuote) {
      quoted = true;
      cell = "";
    } else if (char === '"' || (endQuote && char.trim())) {
      return invalidAnfis("Aspas inválidas em um campo CSV.");
    } else {
      cell += char;
    }
  }
  return rows;
}

function parseAnfisTable(raw: string): AnfisTable {
  const text = raw.trim();
  let records: unknown[];
  let names: string[] | undefined;
  if (text.startsWith("[")) {
    try { records = JSON.parse(text); }
    catch { return invalidAnfis("JSON do dataset ANFIS inválido."); }
  } else {
    const cells = anfisCsvRecords(text);
    if (cells[0]?.every(cell => cell && !Number.isFinite(Number(cell)))) names = cells.shift();
    records = cells;
  }
  if (!Array.isArray(records) || records.length < 4) {
    return invalidAnfis("ANFIS requer pelo menos 4 amostras para treino/validação.");
  }
  const width = names?.length ?? (Array.isArray(records[0]) ? records[0].length : 0);
  if (width < 2) return invalidAnfis("Informe ao menos uma entrada e uma saída.");
  const rows = records.map((row, index) => {
    if (!Array.isArray(row) || row.length !== width) {
      return invalidAnfis(`Linha ${index + 1} deve conter ${width} colunas.`);
    }
    return row.map(value => {
      if ((typeof value !== "number" && typeof value !== "string") || value === "" || !Number.isFinite(Number(value))) {
        return invalidAnfis(`Valor não numérico na linha ${index + 1} do dataset ANFIS.`);
      }
      return Number(value);
    });
  });
  names ??= Array.from({ length: width }, (_, i) => i === width - 1 ? "y" : `x${i + 1}`);
  if (new Set(names).size !== width) return invalidAnfis("Os nomes das colunas devem ser únicos.");
  return { names, rows };
}

export function parseAnfisDataset(rawText: string): { X: number[][]; y: number[] } {
  const { rows } = parseAnfisTable(rawText);
  return { X: rows.map(row => row.slice(0, -1)), y: rows.map(row => row[row.length - 1]) };
}

function workspaceAnfisTable(dataset: Record<string, unknown>): { table: AnfisTable; roles: AnfisRole[] } {
  const { t, u, y } = dataset;
  if (!isPlainObject(t) || !Array.isArray(t.data) || !isPlainObject(u) || !isPlainObject(y)) {
    return invalidAnfis("O Dataset deve fornecer as séries t, u e y.");
  }
  const rows = t.data.map(value => [Number(value)]);
  const names = ["t"];
  const roles: AnfisRole[] = ["omit"];
  for (const [block, labels, role] of [[u, dataset.input_names, "x"], [y, dataset.output_names, "y"]] as const) {
    const width = Array.isArray(block.shape) ? Number(block.shape[1] ?? 1) : 0;
    const data = block.data;
    if (!Number.isInteger(width) || width < 1 || !Array.isArray(data) || data.length !== width * rows.length) {
      return invalidAnfis("Dimensões das séries incompatíveis com o Dataset.");
    }
    for (let j = 0; j < width; j++) {
      const base = String(Array.isArray(labels) && labels[j] || `${role}${j + 1}`);
      let name = base;
      for (let n = 2; names.includes(name); n++) name = `${base}_${n}`;
      names.push(name);
      roles.push(role);
      rows.forEach((row, index) => row.push(Number(data[index * width + j])));
    }
  }
  return { table: { names, rows }, roles };
}

export interface AnfisTrainingSummary {
  configurationRevision: number;
  trainRmse: number;
  valRmse: number;
  bestEpoch: number;
  epochsExecuted: number;
  trainHistory: number[];
  valHistory: number[];
  warnings: string[];
}

function renderFuzzyExportBarHtml(slotId: string, label: string): string {
  return [
    `<div class="chart-export-bar" data-export-bar-for="${escapeHtml(slotId)}" hidden>`,
    `<span class="chart-export-label">${escapeHtml(label)}</span>`,
    `<div class="chart-export-actions">`,
    `<button type="button" class="touch-control btn-secondary btn-small" data-action="export-chart-svg" data-chart-slot="${escapeHtml(slotId)}" disabled aria-disabled="true">Exportar SVG</button>`,
    `<button type="button" class="touch-control btn-secondary btn-small" data-action="export-chart-png" data-chart-slot="${escapeHtml(slotId)}" disabled aria-disabled="true">Exportar PNG</button>`,
    `</div>`,
    `</div>`,
  ].join("");
}

export function buildStarterFuzzySystemDto(
  inferenceType: "mamdani" | "ts" = "mamdani",
): CanonicalFuzzySystemDraft {
  const inputVariables: FuzzyVariableSpec[] = [
    {
      name: "erro",
      universe: [-10, 10],
      terms: [
        { name: "N", mf: "triangular", params: [-10, -10, 0] },
        { name: "Z", mf: "triangular", params: [-5, 0, 5] },
        { name: "P", mf: "triangular", params: [0, 10, 10] },
      ],
    },
    {
      name: "derivada",
      universe: [-5, 5],
      terms: [
        { name: "N", mf: "triangular", params: [-5, -5, 0] },
        { name: "Z", mf: "triangular", params: [-2.5, 0, 2.5] },
        { name: "P", mf: "triangular", params: [0, 5, 5] },
      ],
    },
  ];

  const outputVariables: FuzzyVariableSpec[] =
    inferenceType === "mamdani"
      ? [
          {
            name: "controle",
            universe: [-10, 10],
            terms: [
              { name: "NB", mf: "triangular", params: [-10, -10, -5] },
              { name: "NM", mf: "triangular", params: [-10, -5, 0] },
              { name: "Z", mf: "triangular", params: [-5, 0, 5] },
              { name: "PM", mf: "triangular", params: [0, 5, 10] },
              { name: "PB", mf: "triangular", params: [5, 10, 10] },
            ],
          },
        ]
      : [
          {
            name: "controle",
            universe: [-10, 10],
            terms: [
              { name: "NB", type: "constant", params: [-9], coefficients: [-9] },
              { name: "NM", type: "constant", params: [-4.5], coefficients: [-4.5] },
              { name: "Z", type: "linear", params: [0.6, 0.4, 0], coefficients: [0.6, 0.4, 0] },
              { name: "PM", type: "constant", params: [4.5], coefficients: [4.5] },
              { name: "PB", type: "constant", params: [9], coefficients: [9] },
            ],
          },
        ];

  const ruleMap: Array<[string, string, string]> = [
    ["N", "N", "NB"],
    ["N", "Z", "NM"],
    ["N", "P", "Z"],
    ["Z", "N", "NM"],
    ["Z", "Z", "Z"],
    ["Z", "P", "PM"],
    ["P", "N", "Z"],
    ["P", "Z", "PM"],
    ["P", "P", "PB"],
  ];

  const rules: FuzzyRuleSpec[] = ruleMap.map(([eTerm, dTerm, outTerm], idx) => ({
    name: `R${idx + 1}`,
    connector: "and",
    antecedents: { erro: eTerm, derivada: dTerm },
    consequents: { controle: outTerm },
    weight: 1.0,
  }));

  return {
    schema_version: "1.0.0",
    id: "fuzzy-pd-starter",
    revision: 1,
    kind: "FuzzySystem",
    inference_type: inferenceType,
    fml_profile: "IEEE-1855-2016",
    is_dynamic_model: false,
    input_variables: inputVariables,
    output_variables: outputVariables,
    rules,
    operators:
      inferenceType === "mamdani"
        ? {
            and: "min",
            or: "max",
            implication: "min",
            aggregation: "max",
            defuzzification: "centroid",
          }
        : {
            and: "prod",
            or: "probor",
            defuzzification: "wtaver",
          },
    provenance: {
      source: "fuzzy_workbench_starter",
      description: "Controlador PD Fuzzy 2 entradas canônico",
    },
  };
}

export function buildBlankFuzzySystemDto(
  inferenceType: "mamdani" | "ts" = "mamdani",
): CanonicalFuzzySystemDraft {
  const inputVariables: FuzzyVariableSpec[] = [
    {
      name: "x1",
      universe: [-10, 10],
      terms: [{ name: "T1", mf: "triangular", params: [-10, 0, 10] }],
    },
    {
      name: "x2",
      universe: [-10, 10],
      terms: [{ name: "T1", mf: "triangular", params: [-10, 0, 10] }],
    },
  ];

  const outputVariables: FuzzyVariableSpec[] = [
    {
      name: "y",
      universe: [-10, 10],
      terms:
        inferenceType === "mamdani"
          ? [{ name: "T1", mf: "triangular", params: [-10, 0, 10] }]
          : [{ name: "T1", type: "constant", params: [0], coefficients: [0] }],
    },
  ];

  return {
    schema_version: "1.0.0",
    id: "fuzzy-novo",
    revision: 1,
    kind: "FuzzySystem",
    inference_type: inferenceType,
    fml_profile: "IEEE-1855-2016",
    is_dynamic_model: false,
    input_variables: inputVariables,
    output_variables: outputVariables,
    rules: [],
    operators:
      inferenceType === "mamdani"
        ? {
            and: "min",
            or: "max",
            implication: "min",
            aggregation: "max",
            defuzzification: "centroid",
          }
        : {
            and: "prod",
            or: "probor",
            defuzzification: "wtaver",
          },
    provenance: {
      source: "fuzzy_workbench_blank",
      description: "Sistema Fuzzy em branco para edição",
    },
  };
}

function evalVisualMembership(mfType: string, params: readonly number[], x: number): number {
  const kind = mfType.toLowerCase();
  if (kind === "triangular" || kind === "tri" || kind === "trimf") {
    const [a = 0, b = 0, c = 0] = params;
    if (x < a || x > c) return 0;
    if (Math.abs(x - b) <= 1e-12) return 1;
    if (x < b) return Math.abs(b - a) <= 1e-12 ? 1 : Math.max(0, Math.min(1, (x - a) / (b - a)));
    return Math.abs(c - b) <= 1e-12 ? 1 : Math.max(0, Math.min(1, (c - x) / (c - b)));
  }
  if (kind === "trapezoidal" || kind === "trap" || kind === "trapmf") {
    const [a = 0, b = 0, c = 0, d = 0] = params;
    if (x < a || x > d) return 0;
    if (x >= b && x <= c) return 1;
    if (x < b) return Math.abs(b - a) <= 1e-12 ? 1 : Math.max(0, Math.min(1, (x - a) / (b - a)));
    return Math.abs(d - c) <= 1e-12 ? 1 : Math.max(0, Math.min(1, (d - x) / (d - c)));
  }
  if (kind === "gaussian" || kind === "gauss" || kind === "gaussmf") {
    const [c = 0, sigma = 1] = params;
    const s = Math.max(1e-6, Math.abs(sigma));
    const q = (x - c) / s;
    return Math.exp(-0.5 * q * q);
  }
  if (kind === "bell" || kind === "gbell" || kind === "gbellmf") {
    const [a = 1, b = 2, c = 0] = params;
    const width = Math.max(1e-6, Math.abs(a));
    const slope = Math.max(1e-3, Math.abs(b));
    const ratio = Math.abs((x - c) / width);
    return 1 / (1 + Math.pow(ratio, 2 * slope));
  }
  if (kind === "singleton") {
    const [c = 0] = params;
    return Math.abs(x - c) <= 1e-6 ? 1 : 0;
  }
  return 0;
}

export function renderFuzzyViewHtml(): string {
  return [
    `<section id="fuzzy-workspace-panel" class="panel-card workspace-section" aria-label="Controle Fuzzy e ANFIS" hidden>`,
    `<h3>Controle Fuzzy e ANFIS</h3>`,
    `<div id="fuzzy-scientific-banner" class="warning-callout" role="note">`,
    `<strong>Aproximador Estático Fuzzy vs. Modelo Dinâmico TS:</strong> Um objeto <code>FuzzySystem</code> (Mamdani ou TS) mapeia entradas instantâneas em saídas de controle e <strong>não</strong> equivale a um <code>TSStateSpace</code> dinâmico com vértices (A_i, B_i) para síntese LMI/PDC.`,
    `</div>`,
    `<div class="fuzzy-toolbar subcard panel-actions">`,
    `<label for="fuzzy-inference-type">Tipo de Inferência</label>`,
    `<select id="fuzzy-inference-type" class="touch-control" aria-label="Tipo de inferência Fuzzy">`,
    `<option value="mamdani">Mamdani (Defuzzificação Centroide)</option>`,
    `<option value="ts">Takagi-Sugeno (TS 0ª/1ª ordem)</option>`,
    `</select>`,
    `<button type="button" id="btn-fuzzy-register" class="touch-control btn-secondary" data-action="fuzzy-register">Sincronizar no Workspace</button>`,
    `<button type="button" id="btn-fuzzy-clear-system" class="touch-control btn-secondary" data-action="fuzzy-clear-system">Limpar / Novo Sistema</button>`,
    `<button type="button" id="btn-fuzzy-reset-starter" class="touch-control btn-secondary" data-action="fuzzy-reset-starter">Restaurar Exemplo PD</button>`,
    `<button type="button" id="btn-fuzzy-export-fml" class="touch-control btn-secondary" data-action="fuzzy-export-fml">Exportar FML (IEEE 1855-2016)</button>`,
    `<button type="button" id="btn-fuzzy-import-fml" class="touch-control btn-secondary" data-action="fuzzy-import-fml">Importar FML</button>`,
    `<input type="file" id="fuzzy-fml-file-input" accept=".fml,.xml" hidden />`,
    `<button type="button" id="btn-fuzzy-export-pathsim" class="touch-control btn-secondary" data-action="fuzzy-export-pathsim">Exportar Script PathSim (.py)</button>`,
    `</div>`,
    `<div class="fuzzy-main-grid fuzzy-workbench-grid">`,
    `<div class="subcard fuzzy-mf-panel">`,
    `<h4>Funções de Pertinência &amp; Parâmetros Numéricos</h4>`,
    `<div class="panel-actions">`,
    `<label for="fuzzy-var-select">Variável</label>`,
    `<select id="fuzzy-var-select" class="touch-control" aria-label="Variável fuzzy selecionada"></select>`,
    `<span id="fuzzy-var-universe" class="dock-item-summary"></span>`,
    `<button type="button" id="btn-fuzzy-add-term" class="touch-control btn-secondary btn-small" data-action="fuzzy-add-term">+ Novo Termo</button>`,
    `</div>`,
    `<div class="panel-actions"><button type="button" id="fuzzy-add-input" class="touch-control">+ Entrada</button><button type="button" id="fuzzy-add-output" class="touch-control">+ Saída</button><button type="button" id="fuzzy-remove-var" class="touch-control">Excluir variável selecionada</button></div>`,
    `<div class="panel-actions"><label>Nome <input id="fuzzy-var-name" class="touch-control"></label><label>Mínimo <input type="text" inputmode="decimal" data-decimal step="any" id="fuzzy-var-lo" class="touch-control"></label><label>Máximo <input type="text" inputmode="decimal" data-decimal step="any" id="fuzzy-var-hi" class="touch-control"></label><button type="button" id="fuzzy-apply-var" class="touch-control">Aplicar variável</button></div>`,
    `<div id="fuzzy-mf-svg" class="fuzzy-mf-svg-slot chart-container" aria-label="Gráfico das funções de pertinência"></div>`,
    `<div id="fuzzy-mf-params-list" class="fuzzy-mf-params-list"></div>`,
    `</div>`,
    `<div class="chart-card fuzzy-surface-panel">`,
    `<h4>Superfície de Controle &amp; Avaliação Pontual</h4>`,
    `<div class="panel-actions">`,
    `<label for="fuzzy-surface-n-points">Resolução da Grade</label>`,
    `<input type="number" id="fuzzy-surface-n-points" class="touch-control id-param-input" min="5" max="60" step="5" value="15" aria-label="Resolução da superfície fuzzy" />`,
    `<button type="button" id="btn-fuzzy-eval-surface" class="touch-control btn-primary" data-action="fuzzy-eval-surface">Calcular Superfície Fuzzy</button>`,
    `</div>`,
    `<div id="fuzzy-slice-controls" class="panel-actions"></div>`,
    `<div id="fuzzy-surface-chart-slot" class="chart-container"></div>`,
    renderFuzzyExportBarHtml("fuzzy-surface-chart-slot", "Superfície de Controle Fuzzy"),
    `<div class="fuzzy-point-eval subcard">`,
    `<div class="panel-actions" id="fuzzy-point-inputs-row">`,
    `<span id="fuzzy-point-fields" class="panel-actions"></span>`,
    `<button type="button" id="btn-fuzzy-eval-point" class="touch-control btn-secondary" data-action="fuzzy-eval-point">Avaliar Ponto</button>`,
    `</div>`,
    `<div id="fuzzy-point-result" aria-live="polite"><p>Informe os valores e clique em <strong>Avaliar Ponto</strong>.</p></div>`,
    `</div>`,
    `<details><summary>Tabela acessível da superfície de controle fuzzy (WCAG 2.2 AA)</summary><div id="fuzzy-surface-table-slot"><p>Nenhuma superfície calculada ainda.</p></div></details>`,
    `</div>`,
    `</div>`,
    `<div class="subcard fuzzy-rules-panel">`,
    `<div class="fuzzy-rules-head panel-actions">`,
    `<h4 id="fuzzy-rules-heading">Regras Fuzzy</h4>`,
    `<span id="fuzzy-coverage-status" class="badge badge-stable"></span>`,
    `<button type="button" id="btn-fuzzy-add-rule" class="touch-control btn-secondary btn-small" data-action="fuzzy-add-rule">+ Regra</button>`,
    `<button type="button" id="btn-fuzzy-clear-rules" class="touch-control btn-secondary btn-small" data-action="fuzzy-clear-rules">Limpar Regras</button>`,
    `</div>`,
    `<div id="fuzzy-rules-matrix" class="fuzzy-rules-matrix-wrap"></div>`,
    `</div>`,
    `<div id="fuzzy-anfis-card" class="subcard fuzzy-anfis-card">`,
    `<h4>Treinamento ANFIS</h4>`,
    `<section class="fuzzy-anfis-step" aria-labelledby="fuzzy-anfis-source-heading">`,
    `<h5 id="fuzzy-anfis-source-heading">Dados de treinamento</h5>`,
    `<div class="fuzzy-anfis-fields">`,
    `<label for="fuzzy-anfis-preset" class="tool-field">Exemplo`,
    `<select id="fuzzy-anfis-preset" class="touch-control">`,
    `<option value="">Selecionar exemplo</option>`,
    `<option value="sin_linear" selected>y = sin(x1) + 0.5·x2 (20 amostras)</option>`,
    `<option value="quadratic">y = 0.2·x1² - 0.3·x2 (20 amostras)</option>`,
    `</select></label>`,
    `<label for="fuzzy-anfis-workspace" class="tool-field">Dataset do Workspace<select id="fuzzy-anfis-workspace" class="touch-control"></select></label>`,
    `<label for="fuzzy-anfis-file" class="tool-field">Arquivo CSV<input type="file" accept=".csv,text/csv" id="fuzzy-anfis-file" class="touch-control" /></label>`,
    `</div>`,
    `<label for="fuzzy-anfis-dataset" class="tool-field">Colar ou editar CSV ou matriz JSON`,
    `<textarea id="fuzzy-anfis-dataset" class="touch-control fuzzy-anfis-dataset" rows="4">${escapeHtml(DEFAULT_ANFIS_DATASET_JSON)}</textarea></label>`,
    `<div id="fuzzy-anfis-preview" aria-live="polite"></div>`,
    `</section>`,
    `<section class="fuzzy-anfis-step" id="fuzzy-anfis-mapping" aria-labelledby="fuzzy-anfis-columns-heading">`,
    `<h5 id="fuzzy-anfis-columns-heading">Colunas e pertinências</h5>`,
    `<div id="fuzzy-anfis-columns"></div>`,
    `</section>`,
    `<section class="fuzzy-anfis-step" aria-labelledby="fuzzy-anfis-options-heading">`,
    `<h5 id="fuzzy-anfis-options-heading">Configurações do treino</h5>`,
    `<div class="fuzzy-anfis-fields">`,
    `<label for="fuzzy-anfis-validation" class="tool-field">Fração para validação<input id="fuzzy-anfis-validation" type="text" inputmode="decimal" data-decimal min="0" max="0.79" step="0.01" value="0,2" class="touch-control" /></label>`,
    `<label for="fuzzy-anfis-epochs" class="tool-field">Épocas<input type="number" id="fuzzy-anfis-epochs" class="touch-control" min="1" max="500" step="1" value="25" /></label>`,
    `<label for="fuzzy-anfis-lr" class="tool-field">Taxa de aprendizado<input type="text" inputmode="decimal" data-decimal id="fuzzy-anfis-lr" class="touch-control" min="0" max="1" step="any" value="0,02" /></label>`,
    `</div>`,
    `<p id="fuzzy-anfis-capacity" role="status"></p>`,
    `<button type="button" id="btn-fuzzy-train-anfis" class="touch-control btn-primary" data-action="fuzzy-train-anfis" aria-describedby="fuzzy-anfis-capacity">Treinar ANFIS</button>`,
    `</section>`,
    `<section id="fuzzy-anfis-results" class="fuzzy-anfis-step fuzzy-anfis-results" aria-live="polite" aria-labelledby="fuzzy-anfis-results-heading" hidden>`,
    `<h5 id="fuzzy-anfis-results-heading">Último treinamento</h5>`,
    `<p id="fuzzy-anfis-results-stale" hidden>A configuração foi alterada desde este treino.</p>`,
    `<div id="fuzzy-anfis-metrics" class="fuzzy-anfis-metrics"></div>`,
    `<div id="fuzzy-anfis-rmse-chart" class="chart-container fuzzy-anfis-rmse-chart"></div>`,
    `</section>`,
    `</div>`,
    `<details class="subcard fuzzy-fml-details">`,
    `<summary>Intercâmbio de texto FML</summary>`,
    `<div class="tool-field">`,
    `<label for="fuzzy-fml-xml">Conteúdo FML</label>`,
    `<textarea id="fuzzy-fml-xml" class="touch-control" rows="5"></textarea>`,
    `<div class="panel-actions">`,
    `<button type="button" class="touch-control btn-secondary" data-action="fuzzy-import-fml-text">Importar texto FML</button>`,
    `</div>`,
    `</div>`,
    `</details>`,
    `</section>`,
  ].join("\n");
}

export class FuzzyView {
  private readonly shell: ControlLabShell;
  private readonly client: ControlLabEngineClient;
  private readonly container: HTMLElement;
  private readonly onRequestRender?: () => void;
  private readonly onOpenExportModal?: (
    payload: FuzzyExportModalPayload,
    trigger: HTMLElement | null,
  ) => void;

  private readonly panelEl: HTMLElement | null;
  private readonly inferenceSelectEl: HTMLSelectElement | null;
  private readonly varSelectEl: HTMLSelectElement | null;
  private readonly varUniverseEl: HTMLElement | null;
  private readonly mfSvgEl: HTMLElement | null;
  private readonly mfParamsListEl: HTMLElement | null;
  private readonly rulesMatrixEl: HTMLElement | null;
  private readonly coverageStatusEl: HTMLElement | null;
  private readonly surfaceNPointsEl: HTMLInputElement | null;
  private readonly surfaceChartSlotEl: HTMLElement | null;
  private readonly surfaceTableSlotEl: HTMLElement | null;
  private sliceSignature = "";
  private surfaceRequest = 0;
  private readonly pointResultEl: HTMLElement | null;
  private readonly fmlXmlEl: HTMLTextAreaElement | null;
  private readonly fmlFileInputEl: HTMLInputElement | null;
  private readonly anfisPresetEl: HTMLSelectElement | null;
  private anfisSource = "";
  private anfisTable: AnfisTable | null = null;
  private anfisDatasetKeys = "";
  private readonly anfisDatasetEl: HTMLTextAreaElement | null;
  private anfisConfigurationRevision = 0;
  private anfisTraining = false;
  private readonly anfisEpochsEl: HTMLInputElement | null;
  private readonly anfisLrEl: HTMLInputElement | null;
  private readonly anfisMetricsEl: HTMLElement | null;
  private readonly anfisRmseChartEl: HTMLElement | null;

  private draft: CanonicalFuzzySystemDraft;
  private selectedVarName = "erro";
  private surfaceModel: FuzzySurfaceChartModel | null = null;
  private anfisSummary: AnfisTrainingSummary | null = null;
  private mfParamError: string | null = null;

  constructor(options: FuzzyViewOptions) {
    this.shell = options.shell;
    this.client = options.client;
    this.container = options.container;
    this.onRequestRender = options.onRequestRender;
    this.onOpenExportModal = options.onOpenExportModal;

    this.draft = buildStarterFuzzySystemDto("mamdani");

    this.panelEl = this.container.querySelector<HTMLElement>("#fuzzy-workspace-panel");
    this.inferenceSelectEl = this.container.querySelector<HTMLSelectElement>("#fuzzy-inference-type");
    this.varSelectEl = this.container.querySelector<HTMLSelectElement>("#fuzzy-var-select");
    this.varUniverseEl = this.container.querySelector<HTMLElement>("#fuzzy-var-universe");
    this.mfSvgEl = this.container.querySelector<HTMLElement>("#fuzzy-mf-svg");
    this.mfParamsListEl = this.container.querySelector<HTMLElement>("#fuzzy-mf-params-list");
    this.rulesMatrixEl = this.container.querySelector<HTMLElement>("#fuzzy-rules-matrix");
    this.coverageStatusEl = this.container.querySelector<HTMLElement>("#fuzzy-coverage-status");
    this.surfaceNPointsEl = this.container.querySelector<HTMLInputElement>("#fuzzy-surface-n-points");
    this.surfaceChartSlotEl = this.container.querySelector<HTMLElement>("#fuzzy-surface-chart-slot");
    this.surfaceTableSlotEl = this.container.querySelector<HTMLElement>("#fuzzy-surface-table-slot");
    this.pointResultEl = this.container.querySelector<HTMLElement>("#fuzzy-point-result");
    this.fmlXmlEl = this.container.querySelector<HTMLTextAreaElement>("#fuzzy-fml-xml");
    this.fmlFileInputEl = this.container.querySelector<HTMLInputElement>("#fuzzy-fml-file-input");
    this.anfisPresetEl = this.container.querySelector<HTMLSelectElement>("#fuzzy-anfis-preset");
    this.anfisDatasetEl = this.container.querySelector<HTMLTextAreaElement>("#fuzzy-anfis-dataset");
    this.anfisEpochsEl = this.container.querySelector<HTMLInputElement>("#fuzzy-anfis-epochs");
    this.anfisLrEl = this.container.querySelector<HTMLInputElement>("#fuzzy-anfis-lr");
    this.anfisMetricsEl = this.container.querySelector<HTMLElement>("#fuzzy-anfis-metrics");
    this.anfisRmseChartEl = this.container.querySelector<HTMLElement>("#fuzzy-anfis-rmse-chart");

    this.bindEvents();
  }

  private bindEvents(): void {
    for (const role of ["input", "output"] as const) {
      this.container.querySelector(`#fuzzy-add-${role}`)?.addEventListener("click", () => {
        this.selectedVarName = addVariable(this.draft, role);
        this.refreshDimensions();
      });
    }
    this.container.querySelector("#fuzzy-remove-var")?.addEventListener("click", () => {
      const v = this.findSelectedVariable();
      if (!v) return;
      this.selectedVarName = removeVariable(this.draft, v.role, v.name);
      this.refreshDimensions();
    });
    this.container.querySelector("#fuzzy-apply-var")?.addEventListener("click", () => {
      const v = this.findSelectedVariable();
      if (!v) return;
      const field = (key: string) => this.container.querySelector<HTMLInputElement>(`#fuzzy-var-${key}`)?.value.trim() ?? "";
      try {
        const name = field("name");
        editVariable(this.draft, v.role, v.name, name, parseDecimalInput(field("lo")), parseDecimalInput(field("hi")));
        this.selectedVarName = name;
        this.refreshDimensions();
      } catch (err) {
        this.shell.presentError(new ControlLabBridgeError("VALIDATION_ERROR", err instanceof Error ? err.message : String(err)));
      }
    });
    this.inferenceSelectEl?.addEventListener("change", () => {
      const nextType = this.inferenceSelectEl?.value === "ts" ? "ts" : "mamdani";
      this.switchInferenceType(nextType);
    });

    this.varSelectEl?.addEventListener("change", () => {
      this.selectedVarName = this.varSelectEl?.value ?? this.draft.input_variables[0].name;
      this.renderMfSection();
    });

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-register"]')
      ?.addEventListener("click", () => {
        void this.registerInWorkspace();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-clear-system"]')
      ?.addEventListener("click", () => {
        this.clearSystem();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-reset-starter"]')
      ?.addEventListener("click", () => {
        this.resetStarter();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-add-term"]')
      ?.addEventListener("click", () => {
        this.addTermToSelectedVar();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-add-rule"]')
      ?.addEventListener("click", () => {
        this.addRuleFallback();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-clear-rules"]')
      ?.addEventListener("click", () => {
        this.clearRules();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-eval-surface"]')
      ?.addEventListener("click", () => {
        void this.evaluateSurface();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-eval-point"]')
      ?.addEventListener("click", () => {
        void this.evaluatePoint();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-export-fml"]')
      ?.addEventListener("click", (ev) => {
        void this.exportFml(ev.currentTarget as HTMLElement | null);
      });

    this.container
      .querySelector<HTMLButtonElement>('[data-action="fuzzy-import-fml"]')
      ?.addEventListener("click", () => {
        this.fmlFileInputEl?.click();
      });

    this.container
      .querySelector<HTMLButtonElement>('[data-action="fuzzy-import-fml-text"]')
      ?.addEventListener("click", () => {
        void this.importFml();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-export-pathsim"]')
      ?.addEventListener("click", (ev) => {
        void this.exportPathSimScript(ev.currentTarget as HTMLElement | null);
      });

    const workspace = this.container.querySelector<HTMLSelectElement>("#fuzzy-anfis-workspace");
    const upload = this.container.querySelector<HTMLInputElement>("#fuzzy-anfis-file");
    this.anfisDatasetEl?.addEventListener("input", () => {
      if (this.anfisPresetEl) this.anfisPresetEl.value = "";
      if (workspace) workspace.value = "";
      if (upload) upload.value = "";
      this.previewAnfisText();
    });
    workspace?.addEventListener("change", () => {
      const dataset = this.shell.getTypedWorkspace().listRegisteredObjects(["Dataset"]).find(obj => obj.key === workspace.value);
      if (!dataset || !this.anfisDatasetEl) return;
      try {
        const { table, roles } = workspaceAnfisTable(dataset.value);
        if (table.rows.length < 4) invalidAnfis("ANFIS requer pelo menos 4 amostras.");
        this.anfisDatasetEl.value = JSON.stringify(table.rows);
        if (this.anfisPresetEl) this.anfisPresetEl.value = "";
        if (upload) upload.value = "";
        this.showAnfisTable(table, roles);
      } catch (error) {
        this.anfisDatasetEl.value = "";
        this.previewAnfisText();
        this.shell.presentError(error);
      }
    });
    upload?.addEventListener("change", async () => {
      const file = upload.files?.[0];
      if (!file || !this.anfisDatasetEl) return;
      try {
        const text = await file.text();
        if (upload.files?.[0] !== file) return;
        this.anfisDatasetEl.value = text;
        if (this.anfisPresetEl) this.anfisPresetEl.value = "";
        if (workspace) workspace.value = "";
        this.previewAnfisText();
      } catch (error) { this.shell.presentError(error); }
    });
    this.anfisPresetEl?.addEventListener("change", () => {
      const mode = this.anfisPresetEl?.value;
      if (this.anfisDatasetEl && (mode === "quadratic" || mode === "sin_linear")) {
        this.anfisDatasetEl.value = JSON.stringify(buildDefaultAnfisRows(mode));
        if (workspace) workspace.value = "";
        if (upload) upload.value = "";
        this.previewAnfisText();
      }
    });

    for (const field of ["#fuzzy-anfis-validation", "#fuzzy-anfis-epochs", "#fuzzy-anfis-lr"]) {
      this.container.querySelector(field)?.addEventListener("input", () => this.updateAnfisConfiguration());
    }

    this.container
      .querySelector<HTMLElement>('[data-action="fuzzy-train-anfis"]')
      ?.addEventListener("click", () => {
        void this.trainAnfis();
      });

    const fmlFileInput = this.fmlFileInputEl;
    fmlFileInput?.addEventListener("change", async () => {
      const file = fmlFileInput.files?.[0];
      if (!file) return;
      fmlFileInput.value = "";
      try {
        const content = await file.text();
        if (this.fmlXmlEl) this.fmlXmlEl.value = content;
        await this.importFml(content);
      } catch (err: unknown) {
        this.shell.presentError(err);
      }
    });

    const handleParamEdit = (ev: Event): void => {
      const target = ev.target as HTMLElement | null;
      if (!target) return;
      const termIdxAttr = target.getAttribute("data-fuzzy-term-idx");
      const paramIdxAttr = target.getAttribute("data-fuzzy-param-idx");
      const mfTypeAttr = target.getAttribute("data-fuzzy-mf-select");
      if (termIdxAttr === null) return;
      const termIdx = Number(termIdxAttr);
      const selectedVar = this.findSelectedVariable();
      if (!selectedVar || !selectedVar.terms[termIdx]) return;

      this.invalidateSurface();
      if (mfTypeAttr === "true") {
        const nextMf = (target as HTMLSelectElement).value;
        const term = selectedVar.terms[termIdx];
        const [lo, hi] = selectedVar.universe;
        const mid = 0.5 * (lo + hi);
        if (selectedVar.role === "output" && this.draft.inference_type === "ts") {
          term.type = nextMf === "linear" ? "linear" : "constant";
          delete term.mf;
          term.params = nextMf === "linear" ? [...this.draft.input_variables.map(() => 0), 0] : [0];
          term.coefficients = [...term.params];
        } else {
          term.mf = nextMf;
          delete term.type;
          if (nextMf === "gaussian") {
            term.params = [mid, Math.max(0.5, (hi - lo) * 0.15)];
          } else if (nextMf === "bell") {
            term.params = [Math.max(0.5, (hi - lo) * 0.2), 2, mid];
          } else if (nextMf === "trapezoidal") {
            const q = (hi - lo) * 0.2;
            term.params = [mid - 1.5 * q, mid - 0.5 * q, mid + 0.5 * q, mid + 1.5 * q];
          } else {
            const q = (hi - lo) * 0.25;
            term.params = [mid - q, mid, mid + q];
          }
        }
        this.mfParamError = null;
        this.renderMfSection();
        return;
      }

      if (paramIdxAttr !== null) {
        const paramIdx = Number(paramIdxAttr);
        const val = parseDecimalInput((target as HTMLInputElement).value);
        if (!Number.isFinite(val)) {
          this.mfParamError = "Parâmetro deve ser um número finito.";
          return;
        }
        const term = selectedVar.terms[termIdx];
        const nextParams = [...term.params];
        nextParams[paramIdx] = val;
        const mfKind = (term.mf ?? term.type ?? "triangular").toLowerCase();
        if ((mfKind === "triangular" || mfKind === "trapezoidal") && nextParams.some((v, idx) => idx > 0 && v < nextParams[idx - 1])) {
          this.mfParamError = `Ordem inválida em '${term.name}': parâmetros devem satisfazer a ≤ b ≤ c${mfKind === "trapezoidal" ? " ≤ d" : ""}.`;
          // Still update UI value only on valid or allow user to finish typing next parameter
          term.params = nextParams;
          this.renderMfSvgOnly();
          return;
        }
        if (mfKind === "gaussian" && paramIdx === 1 && val <= 0) {
          this.mfParamError = `Parâmetro σ da gaussiana '${term.name}' deve ser > 0.`;
          return;
        }
        if (mfKind === "bell" && (paramIdx === 0 || paramIdx === 1) && val <= 0) {
          this.mfParamError = `Parâmetros 'a' e 'b' da função bell '${term.name}' devem ser > 0.`;
          return;
        }
        this.mfParamError = null;
        term.params = nextParams;
        if (term.coefficients) {
          term.coefficients = [...nextParams];
        }
        this.renderMfSvgOnly();
      }
    };

    this.mfParamsListEl?.addEventListener("change", handleParamEdit);

    this.rulesMatrixEl?.addEventListener("change", (ev: Event) => {
      const target = ev.target as HTMLSelectElement | null;
      if (!target) return;
      const row = target.getAttribute("data-rule-row");
      const key = target.getAttribute("data-rule-variable");
      if (row !== null && key !== null) {
        const rule = this.draft.rules[Number(row)];
        const side = target.getAttribute("data-rule-side") === "input" ? "antecedents" : "consequents";
        if (rule) rule[side][key] = target.value;
        this.invalidateSurface();
        this.renderRulesSection();
        return;
      }
      const t0 = target.getAttribute("data-rule-t0");
      const t1 = target.getAttribute("data-rule-t1");
      const outName = target.getAttribute("data-matrix-output");
      if (!outName || this.draft.input_variables.length !== 2) return;
      const in0 = this.draft.input_variables[0]?.name;
      const in1 = this.draft.input_variables[1]?.name;
      const output = this.draft.output_variables.find(variable => variable.name === outName);
      if (!in0 || !in1 || !output) return;

      const chosen = target.value;
      const existing = target.getAttribute("data-matrix-rule-index");
      const index = existing === null ? -1 : Number(existing);
      const rule = this.draft.rules[index];
      if (chosen && !output.terms.some(term => term.name === chosen)) return;
      if (rule) {
        if (chosen) {
          rule.consequents[outName] = chosen;
        } else {
          delete rule.consequents[outName];
          if (Object.keys(rule.consequents).length === 0) this.draft.rules.splice(index, 1);
        }
      } else {
        if (!t0 || !t1 || !chosen || existing !== null) return;
        const created = newRule(this.draft);
        created.antecedents = { [in0]: t0, [in1]: t1 };
        created.consequents = { [outName]: chosen };
        this.draft.rules.push(created);
      }
      this.invalidateSurface();
      this.renderRulesSection();
      if (target.id) this.rulesMatrixEl?.querySelector<HTMLElement>(`#${target.id}`)?.focus();
    });
  }

  public getSystemDraft(): CanonicalFuzzySystemDraft {
    return structuredClone(this.draft);
  }

  private findSelectedVariable():
    | (FuzzyVariableSpec & { role: "input" | "output" })
    | null {
    for (const v of this.draft.input_variables) {
      if (v.name === this.selectedVarName) return { ...v, role: "input" };
    }
    for (const v of this.draft.output_variables) {
      if (v.name === this.selectedVarName) return { ...v, role: "output" };
    }
    const first = this.draft.input_variables[0];
    return first ? { ...first, role: "input" } : null;
  }

  private switchInferenceType(nextType: "mamdani" | "ts"): void {
    if (this.draft.inference_type === nextType) return;
    this.invalidateSurface();
    this.draft.inference_type = nextType;
    if (nextType === "ts") {
      this.draft.operators = { and: "prod", or: "probor", defuzzification: "wtaver" };
      for (const outVar of this.draft.output_variables) {
        const [lo, hi] = outVar.universe;
        const nTerms = Math.max(1, outVar.terms.length);
        outVar.terms = outVar.terms.map((t, i) => {
          const val = nTerms === 1 ? 0 : lo + (i / (nTerms - 1)) * (hi - lo);
          return { name: t.name, type: "constant", params: [Number(val.toFixed(3))], coefficients: [Number(val.toFixed(3))] };
        });
      }
    } else {
      this.draft.operators = {
        and: "min",
        or: "max",
        implication: "min",
        aggregation: "max",
        defuzzification: "centroid",
      };
      for (const outVar of this.draft.output_variables) {
        const [lo, hi] = outVar.universe;
        const nTerms = Math.max(2, outVar.terms.length);
        const step = (hi - lo) / (nTerms - 1);
        outVar.terms = outVar.terms.map((t, i) => {
          const center = lo + i * step;
          return {
            name: t.name,
            mf: "triangular",
            params: [Math.max(lo, center - step), center, Math.min(hi, center + step)],
          };
        });
      }
    }
    this.render();
  }

  private addTermToSelectedVar(): void {
    const selectedVar = this.findSelectedVariable();
    if (!selectedVar) return;
    const [lo, hi] = selectedVar.universe;
    const mid = 0.5 * (lo + hi);
    const span = (hi - lo) * 0.2;
    this.invalidateSurface();
    const name = uniqueName("T", selectedVar.terms);
    if (selectedVar.role === "output" && this.draft.inference_type === "ts") {
      selectedVar.terms.push({ name, type: "constant", params: [mid], coefficients: [mid] });
    } else {
      selectedVar.terms.push({
        name,
        mf: "triangular",
        params: [mid - span, mid, mid + span],
      });
    }
    this.renderMfSection();
    this.renderRulesSection();
  }

  public removeTermFromSelectedVar(termIdx: number): void {
    const selectedVar = this.findSelectedVariable();
    if (!selectedVar || selectedVar.terms.length <= 1 || termIdx < 0 || termIdx >= selectedVar.terms.length) return;
    this.invalidateSurface();
    const [removed] = selectedVar.terms.splice(termIdx, 1);
    if (removed) {
      const varName = selectedVar.name;
      this.draft.rules = this.draft.rules.filter((r) =>
        selectedVar.role === "output"
          ? r.consequents[varName] !== removed.name
          : r.antecedents[varName] !== removed.name,
      );
    }
    this.mfParamError = null;
    this.renderMfSection();
    this.renderRulesSection();
  }

  public clearRules(): void {
    this.invalidateSurface();
    this.draft.rules = [];
    this.renderRulesSection();
    this.shell.getAnnouncer().announce("Regras fuzzy limpas.", "polite", "status");
  }

  public clearSystem(): void {
    const typed = this.shell.getTypedWorkspace();
    for (const obj of typed.listRegisteredObjects(["FuzzySystem"])) {
      if (obj.id === "fuzzy-pd-starter") {
        typed.removeRegisteredObject(obj.id, obj.revision);
      }
    }
    this.draft = buildBlankFuzzySystemDto(this.draft.inference_type);
    this.selectedVarName = this.draft.input_variables[0]?.name ?? "x1";
    this.invalidateSurface();
    this.mfParamError = null;
    this.render();
    this.onRequestRender?.();
    this.shell.getAnnouncer().announce("Novo sistema fuzzy em branco criado.", "polite", "status");
  }

  public resetStarter(): void {
    this.draft = buildStarterFuzzySystemDto(this.draft.inference_type);
    this.selectedVarName = this.draft.input_variables[0]?.name ?? "erro";
    this.invalidateSurface();
    this.mfParamError = null;
    this.render();
    this.onRequestRender?.();
    this.shell.getAnnouncer().announce("Exemplo PD Fuzzy restaurado.", "polite", "status");
  }

  private addRuleFallback(): void {
    this.invalidateSurface();
    this.draft.rules.push(newRule(this.draft));
    this.renderRulesSection();
  }

  public async registerInWorkspace(): Promise<void> {
    try {
      const typed = this.shell.getTypedWorkspace();
      const existing = typed.listRegisteredObjects(["FuzzySystem"]).filter((o) => o.id === this.draft.id);
      const maxRev = existing.reduce((acc, o) => Math.max(acc, o.revision), 0);
      this.draft.revision = Math.max(this.draft.revision, maxRev + (existing.length > 0 ? 1 : 0));
      await typed.registerTypedObject(this.draft, {
        selectRole: "fuzzySystem",
        source: "manual",
      });
      this.shell
        .getAnnouncer()
        .announce(`Sistema Fuzzy '${this.draft.id}#r${this.draft.revision}' sincronizado no Workspace.`, "polite", "status");
      this.onRequestRender?.();
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async executeRpc(operation: string, payload: Record<string, unknown>): Promise<RpcResponse> {
    const lqr = this.shell.getLqrWorkspace();
    const projectId = lqr.getProjectId();
    const rev = Math.max(lqr.getProjectRevision(), this.client.getCommittedRevision(projectId));
    return this.client.execute(
      {
        api_version: RPC_API_VERSION,
        request_id: `fuzzy-${generateUuid()}`,
        project_id: projectId,
        project_revision: rev,
        operation,
        payload,
        options: {},
        timeout_policy: { hard_timeout_ms: 20000 },
      },
      { commitOnSuccess: false },
    );
  }

  public async evaluateSurface(): Promise<void> {
    try {
      if (this.mfParamError) {
        throw new ControlLabBridgeError("VALIDATION_ERROR", this.mfParamError);
      }
      const nPoints = Math.round(parseDecimalInput(this.surfaceNPointsEl?.value ?? 15));
      if (!Number.isInteger(nPoints) || nPoints < 2 || nPoints > 200) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          "Resolução da grade deve ser inteiro entre 2 e 200.",
        );
      }
      const { axes: inputAxes, output } = this.sliceSelection();
      const fixed: Record<string, number> = {};
      for (const [i, variable] of this.draft.input_variables.entries()) {
        if (!inputAxes.includes(variable.name)) {
          fixed[variable.name] = this.numericInput(`#fuzzy-fixed-${i}`, variable);
          if (fixed[variable.name] < variable.universe[0] || fixed[variable.name] > variable.universe[1]) {
            throw new ControlLabBridgeError("VALIDATION_ERROR", `Valor fixo de '${variable.name}' fora do universo.`);
          }
        }
      }
      const request = ++this.surfaceRequest;
      const resp = await this.executeRpc("fuzzy.evaluate_surface", {
        system: this.draft,
        n_points: nPoints,
        input_axes: inputAxes,
        fixed_inputs: fixed,
        output_name: output,
      });
      if (request !== this.surfaceRequest) return;
      if (resp.status === "failure" || !resp.result) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha ao avaliar superfície Fuzzy.",
        );
      }
      const res = resp.result as Record<string, unknown>;
      const axes = Array.isArray(res.axes) ? (res.axes as string[]) : [];
      const grids = isPlainObject(res.grids) ? (res.grids as Record<string, number[]>) : {};
      const surfaces = isPlainObject(res.surfaces) ? (res.surfaces as Record<string, unknown>) : {};
      const outName = output;
      const x0Grid = Array.isArray(grids[axes[0]]) ? grids[axes[0]] : [];
      const x1Grid = axes.length >= 2 && Array.isArray(grids[axes[1]]) ? grids[axes[1]] : null;
      const rawSurface = surfaces[outName];
      const zMatrix =
        axes.length >= 2 && Array.isArray(rawSurface) ? (rawSurface as number[][]) : null;
      const zLine =
        axes.length === 1 && Array.isArray(rawSurface) ? (rawSurface as number[]) : null;

      this.surfaceModel = buildFuzzySurfaceChartModel({
        axes,
        output_name: outName,
        x0_grid: x0Grid,
        x1_grid: x1Grid,
        z_matrix: zMatrix,
        z_line: zLine,
        model_revision: this.draft.revision,
        project_revision: this.shell.getLqrWorkspace().getProjectRevision(),
        provenance: resp.provenance as Provenance,
        theme_mode: this.shell.getThemeMode(),
      });

      this.shell
        .getAnnouncer()
        .announce("Superfície de controle fuzzy calculada.", "polite", "status");
      this.renderSurfaceSection();
      this.onRequestRender?.();
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  public async evaluatePoint(): Promise<void> {
    try {
      const inputsMap = Object.fromEntries(this.draft.input_variables.map((variable, i) =>
        [variable.name, this.numericInput(`#fuzzy-point-x${i}`, variable)]));
      const resp = await this.executeRpc("fuzzy.evaluate", {
        system: this.draft,
        inputs: inputsMap,
      });
      if (resp.status === "failure" || !resp.result) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha na inferência pontual fuzzy.",
        );
      }
      const res = resp.result as Record<string, unknown>;
      const decimals = this.shell.getDisplayDecimals();
      const outputs = isPlainObject(res.outputs) ? res.outputs : {};
      const outPairs = Object.entries(outputs)
        .map(([k, v]) => `${escapeHtml(k)} = <strong>${formatNumericDisplay(Number(v), decimals)}</strong>`)
        .join(" | ");
      const diag = isPlainObject(resp.diagnostics) ? resp.diagnostics : {};
      const activeCount = typeof diag.active_rules_count === "number" ? diag.active_rules_count : 0;
      const zeroAct = Boolean(diag.zero_activation);

      if (this.pointResultEl) {
        this.pointResultEl.innerHTML = [
          `<p>Saída: ${outPairs} (Regras ativas: <code>${activeCount}</code>)</p>`,
          zeroAct
            ? `<p class="warning-callout">Ativação nula (denominador zero): valor neutro padrão aplicado.</p>`
            : "",
        ].join("");
      }
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  public async exportFml(trigger: HTMLElement | null): Promise<void> {
    try {
      const resp = await this.executeRpc("fuzzy.export_fml", {
        system: this.draft,
      });
      if (resp.status === "failure" || !resp.result) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha ao exportar FML IEEE 1855-2016.",
        );
      }
      const xml = String((resp.result as Record<string, unknown>).fml_xml ?? "");
      if (this.fmlXmlEl) {
        this.fmlXmlEl.value = xml;
      }
      this.onOpenExportModal?.(
        {
          title: `Exportação FML IEEE 1855-2016 (${this.draft.id})`,
          filename: `${this.draft.id}.fml`,
          mimeType: "application/xml;charset=utf-8",
          content: xml,
          offlineDesign: true,
        },
        trigger,
      );
      this.shell.getAnnouncer().announce("FML IEEE 1855-2016 exportado.", "polite", "status");
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  public async exportPathSimScript(trigger: HTMLElement | null): Promise<void> {
    try {
      if (this.mfParamError) {
        throw new ControlLabBridgeError("VALIDATION_ERROR", this.mfParamError);
      }
      const canonicalFuzzy = this.getSystemDraft();
      const resp = await this.executeRpc("io.export_pathsim_script", {
        fuzzy_system: canonicalFuzzy,
        filename: "controllab_fuzzy_pathsim.py",
      });
      if (resp.status === "failure" || !resp.result) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha ao exportar script PathSim (.py).",
        );
      }
      const res = resp.result as Record<string, unknown>;
      if (res.code_executed !== false || typeof res.script !== "string") {
        throw new ControlLabBridgeError(
          "INTERNAL_ERROR",
          "Resposta inválida de io.export_pathsim_script: esperado script Python passivo com code_executed=false.",
        );
      }
      const filename =
        typeof res.filename === "string" && res.filename.trim().length > 0
          ? res.filename.trim()
          : "controllab_fuzzy_pathsim.py";
      this.onOpenExportModal?.(
        {
          title: "Script PathSim Offline (Execução Manual Explícita — ADR-013)",
          filename,
          mimeType: "text/x-python;charset=utf-8",
          content: res.script,
          offlineDesign: true,
        },
        trigger,
      );
      this.shell
        .getAnnouncer()
        .announce(
          `Script PathSim (.py) '${filename}' exportado em modo passivo (execução manual explícita, ADR-013).`,
          "polite",
          "status",
        );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  public async importFml(content?: string): Promise<void> {
    try {
      const xml = (content ?? this.fmlXmlEl?.value ?? "").trim();
      if (xml.length === 0) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          content === undefined ? "Cole o conteúdo FML no campo de intercâmbio." : "O arquivo FML está vazio.",
        );
      }
      const resp = await this.executeRpc("fuzzy.import_fml", {
        xml_content: xml,
      });
      if (resp.status === "failure" || !resp.result) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "VALIDATION_ERROR",
          resp.error?.message ?? "Falha ao importar FML.",
        );
      }
      const sys = (resp.result as Record<string, unknown>).fuzzy_system;
      if (!isPlainObject(sys)) {
        throw new ControlLabBridgeError("VALIDATION_ERROR", "Resposta FML não retornou FuzzySystem.");
      }
      this.invalidateSurface();
      this.draft = structuredClone(sys) as unknown as CanonicalFuzzySystemDraft;
      this.selectedVarName = this.draft.input_variables[0]?.name ?? "erro";
      await this.shell.getTypedWorkspace().registerTypedObject(this.draft, {
        selectRole: "fuzzySystem",
        source: "imported",
      });
      this.shell
        .getAnnouncer()
        .announce(`Sistema Fuzzy '${this.draft.id}' importado de FML IEEE 1855-2016.`, "polite", "status");
      this.render();
      this.onRequestRender?.();
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private showAnfisTable(table: AnfisTable, defaultRoles?: AnfisRole[]): void {
    const preview = this.container.querySelector<HTMLElement>("#fuzzy-anfis-preview");
    const columns = this.container.querySelector<HTMLElement>("#fuzzy-anfis-columns");
    if (!preview || !columns) return;
    const { names, rows } = table;
    this.anfisTable = table;
    this.anfisSource = this.anfisDatasetEl?.value ?? "";
    preview.innerHTML = `<table class="accessible-data-table"><caption>Prévia de ${Math.min(5, rows.length)} de ${rows.length} amostras</caption><thead><tr>${names.map(name => `<th scope="col">${escapeHtml(name)}</th>`).join("")}</tr></thead><tbody>${rows.slice(0, 5).map(row => `<tr>${row.map(value => `<td>${value}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    const rowsHtml = names.map((name, i) => {
      const role = defaultRoles?.[i] ?? (i === names.length - 1 ? "y" : "x");
      const label = escapeHtml(name);
      const choices = [["x", "Entrada (X)"], ["y", "Saída (Y)"], ["omit", "Ignorar"]];
      return [
        `<li class="fuzzy-anfis-column-row"><strong>${label}</strong>`,
        `<label for="anfis-role-${i}" class="tool-field">Uso`,
        `<select id="anfis-role-${i}" class="touch-control" aria-label="Papel de ${label}">`,
        ...choices.map(([key, option]) => `<option value="${key}"${role === key ? " selected" : ""}>${option}</option>`),
        `</select></label><div id="anfis-premise-${i}" class="fuzzy-anfis-premise"${role !== "x" ? " hidden" : ""}>`,
        `<label for="anfis-count-${i}" class="tool-field">Pertinências`,
        `<input id="anfis-count-${i}" class="touch-control" type="number" min="${ANFIS_MIN_MFS}" max="${ANFIS_MAX_MFS}" step="1" value="${ANFIS_MIN_MFS}" aria-label="Quantidade de pertinências em ${label}" aria-describedby="anfis-limit-${i}" />`,
        `<small id="anfis-limit-${i}"></small></label>`,
        `<label for="anfis-family-${i}" class="tool-field">Família`,
        `<select id="anfis-family-${i}" class="touch-control" aria-label="Família de pertinência em ${label}"><option value="gaussian">Gaussiana</option><option value="bell">Sino</option></select>`,
        `</label></div></li>`,
      ].join("");
    }).join("");
    columns.innerHTML = `<ul class="fuzzy-anfis-column-list">${rowsHtml}</ul>`;
    names.forEach((_, i) => {
      const role = columns.querySelector<HTMLSelectElement>(`#anfis-role-${i}`);
      role?.addEventListener("change", () => {
        setElHidden(columns.querySelector(`#anfis-premise-${i}`), role.value !== "x");
        this.updateAnfisConfiguration();
      });
      columns.querySelector(`#anfis-count-${i}`)?.addEventListener("input", () => this.updateAnfisConfiguration());
      columns.querySelector(`#anfis-family-${i}`)?.addEventListener("change", () => this.updateAnfisConfiguration());
    });
    setElHidden(this.container.querySelector("#fuzzy-anfis-mapping"), false);
    this.updateAnfisConfiguration();
  }

  private previewAnfisText(): void {
    try {
      this.showAnfisTable(parseAnfisTable(this.anfisDatasetEl?.value ?? ""));
    } catch (error) {
      this.anfisTable = null;
      const preview = this.container.querySelector<HTMLElement>("#fuzzy-anfis-preview");
      const columns = this.container.querySelector<HTMLElement>("#fuzzy-anfis-columns");
      if (preview) preview.textContent = error instanceof Error ? error.message : String(error);
      if (columns) columns.innerHTML = "";
      setElHidden(this.container.querySelector("#fuzzy-anfis-mapping"), true);
      this.updateAnfisConfiguration();
    }
  }

  private refreshAnfisSources(): void {
    const select = this.container.querySelector<HTMLSelectElement>("#fuzzy-anfis-workspace");
    if (!select) return;
    const objects = this.shell.getTypedWorkspace().listRegisteredObjects(["Dataset"]);
    const keys = JSON.stringify(objects.map(object => object.key));
    if (keys !== this.anfisDatasetKeys) {
      const selected = select.value;
      select.innerHTML = '<option value="">Selecionar Dataset</option>' + objects.map(object =>
        `<option value="${escapeHtml(object.key)}">${escapeHtml(object.id)} · revisão ${object.revision}</option>`
      ).join("");
      if (objects.some(object => object.key === selected)) select.value = selected;
      this.anfisDatasetKeys = keys;
    }
  }

  private updateAnfisConfiguration(): void {
    this.anfisConfigurationRevision++;
    this.renderAnfisResultState();
    this.renderAnfisCapacity();
  }

  private renderAnfisCapacity(): void {
    const status = this.container.querySelector<HTMLElement>("#fuzzy-anfis-capacity");
    const button = this.container.querySelector<HTMLButtonElement>("#btn-fuzzy-train-anfis");
    if (!status || !button) return;
    let message = "";
    let valid = false;
    try {
      const { rules, consequentColumns, trainRows } = this.readAnfisConfiguration();
      message = `${rules} regras · ${consequentColumns} colunas no ajuste dos consequentes · ${trainRows} amostras de treino.`;
      valid = true;
    } catch (error) {
      message = error instanceof Error ? error.message : String(error);
    }
    status.className = valid ? "" : "field-error";
    if (status.textContent !== message) status.textContent = message;
    button.disabled = !valid || this.anfisTraining;
    button.textContent = this.anfisTraining ? "Treinando ANFIS…" : "Treinar ANFIS";
  }

  private readAnfisConfiguration() {
    const table = this.anfisTable;
    if (!table) return invalidAnfis("Carregue dados válidos para configurar o treino.");
    const inputs: AnfisInputSelection[] = [];
    const outputs: number[] = [];
    table.names.forEach((_, index) => {
      const role = this.container.querySelector<HTMLSelectElement>(`#anfis-role-${index}`)?.value
        || (index === table.names.length - 1 ? "y" : "x");
      if (role === "y") outputs.push(index);
      if (role !== "x") return;
      const field = this.container.querySelector<HTMLInputElement>(`#anfis-count-${index}`);
      const family = this.container.querySelector<HTMLSelectElement>(`#anfis-family-${index}`)?.value || "gaussian";
      inputs.push({ index, count: field ? parseDecimalInput(field.value) : ANFIS_MIN_MFS, family, field });
    });
    const rawSplit = this.container.querySelector<HTMLInputElement>("#fuzzy-anfis-validation")?.value ?? "0.2";
    const validationSplit = rawSplit.trim() ? parseDecimalInput(rawSplit) : NaN;
    const validSplit = validationSplit >= 0 && validationSplit < 0.8;
    const trainRows = validSplit ? anfisTrainSampleCount(table.rows.length, validationSplit) : table.rows.length;
    const coefficientsPerRule = inputs.length + 1;
    const maxDataRules = Math.floor(trainRows / coefficientsPerRule);
    const maxRules = Math.min(ANFIS_MAX_RULES, maxDataRules);
    const validCount = (count: number) => Number.isInteger(count) && count >= ANFIS_MIN_MFS && count <= ANFIS_MAX_MFS;
    const suggestedCounts = inputs.map(({ count }) => validCount(count) ? count : ANFIS_MIN_MFS);

    for (const [i, { index, count, field }] of inputs.entries()) {
      const otherRules = suggestedCounts.reduce((product, value, j) => j === i ? product : product * value, 1);
      const max = Math.min(ANFIS_MAX_MFS, Math.floor(maxRules / otherRules));
      if (field) {
        field.max = String(max);
        field.setAttribute("aria-invalid", String(!validCount(count) || count > max));
      }
      const hint = this.container.querySelector<HTMLElement>(`#anfis-limit-${index}`);
      if (hint) hint.textContent = max >= ANFIS_MIN_MFS ? `Máx. ${max} com a configuração atual` : "Sem valor viável";
    }

    if (!inputs.length || !outputs.length) invalidAnfis("Selecione ao menos uma coluna de entrada e uma de saída.");
    if (!validSplit) invalidAnfis("A fração para validação deve ser maior ou igual a 0 e menor que 0,8.");
    const minRules = ANFIS_MIN_MFS ** inputs.length;
    if (minRules > ANFIS_MAX_RULES) {
      invalidAnfis(`Com ${inputs.length} entradas, mesmo ${ANFIS_MIN_MFS} pertinências por entrada excedem o limite de ${ANFIS_MAX_RULES} regras. Reduza o número de entradas.`);
    }
    if (minRules > maxDataRules) {
      invalidAnfis(`Mesmo com ${ANFIS_MIN_MFS} pertinências por entrada, o ajuste precisa de ${minRules * coefficientsPerRule} amostras de treino, e há ${trainRows}. Reduza as entradas ou disponibilize mais dados de treino.`);
    }
    if (inputs.some(({ count }) => !validCount(count))) {
      invalidAnfis(`Digite um inteiro de ${ANFIS_MIN_MFS} a ${ANFIS_MAX_MFS} em cada entrada.`);
    }
    const rules = suggestedCounts.reduce((product, count) => product * count, 1);
    if (rules > ANFIS_MAX_RULES) {
      invalidAnfis(`A configuração gera ${rules} regras. O limite é ${ANFIS_MAX_RULES}. Reduza as pertinências ou as entradas.`);
    }
    const consequentColumns = rules * coefficientsPerRule;
    if (consequentColumns > trainRows) {
      invalidAnfis(`O ajuste dos consequentes tem ${consequentColumns} colunas para ${trainRows} amostras de treino. Reduza as pertinências ou disponibilize mais dados de treino.`);
    }
    const maxEpochs = parseDecimalInput(this.anfisEpochsEl?.value ?? 25);
    if (!Number.isInteger(maxEpochs) || maxEpochs < 1 || maxEpochs > 500) invalidAnfis("Digite um número inteiro de épocas entre 1 e 500.");
    const learningRate = parseDecimalInput(this.anfisLrEl?.value ?? 0.02);
    if (!(learningRate > 0 && learningRate <= 1)) invalidAnfis("A taxa de aprendizado deve ser maior que 0 e menor ou igual a 1.");
    return { table, inputs, outputs, maxEpochs, learningRate, validationSplit, rules, consequentColumns, trainRows };
  }

  public async trainAnfis(): Promise<void> {
    if (this.anfisTraining) return;
    try {
      const raw = this.anfisDatasetEl?.value ?? "";
      if (!this.anfisTable || raw !== this.anfisSource) this.showAnfisTable(parseAnfisTable(raw));
      const { table, inputs, outputs, maxEpochs, learningRate, validationSplit } = this.readAnfisConfiguration();
      const counts = inputs.map(({ count }) => count);
      const families = inputs.map(({ family }) => family);
      const revision = this.anfisConfigurationRevision;
      this.anfisTraining = true;
      this.renderAnfisCapacity();
      const resp = await this.executeRpc("fuzzy.fit_anfis", {
        X: table.rows.map(row => inputs.map(({ index }) => row[index])),
        y: outputs.length === 1 ? table.rows.map(row => row[outputs[0]]) : table.rows.map(row => outputs.map(i => row[i])),
        n_mfs: counts.every(n => n === counts[0]) ? counts[0] : counts,
        mf_type: families.every(name => name === families[0]) ? families[0] : families,
        max_epochs: maxEpochs,
        learning_rate: learningRate,
        validation_split: validationSplit,
        input_names: inputs.map(({ index }) => table.names[index]),
        output_name: table.names[outputs[0]],
        output_names: outputs.map(i => table.names[i]),
      });
      if (revision !== this.anfisConfigurationRevision) return;
      if (resp.status === "failure" || !resp.result) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha ao treinar modelo ANFIS.",
        );
      }

      const res = resp.result as Record<string, unknown>;
      const metrics = isPlainObject(res.metrics) ? (res.metrics as Record<string, unknown>) : {};
      const history = isPlainObject(res.training_history)
        ? (res.training_history as Record<string, unknown>)
        : {};

      const trainHistory = Array.isArray(history.train_rmse)
        ? history.train_rmse.map((v) => Number(v)).filter((v) => Number.isFinite(v))
        : [];
      const valHistory = Array.isArray(history.val_rmse)
        ? history.val_rmse.map((v) => Number(v)).filter((v) => Number.isFinite(v))
        : [];

      const trainRmse = Number(metrics.train_rmse ?? res.train_rmse ?? trainHistory[trainHistory.length - 1] ?? 0);
      const valRmse = Number(metrics.val_rmse ?? res.val_rmse ?? valHistory[valHistory.length - 1] ?? 0);
      const bestEpoch = Number(history.best_epoch ?? res.best_epoch ?? 1);
      const epochsExecuted = Number(
        history.epochs_executed ?? Math.max(trainHistory.length, valHistory.length, 1),
      );

      this.anfisSummary = {
        configurationRevision: revision,
        trainRmse,
        valRmse,
        bestEpoch,
        epochsExecuted,
        trainHistory,
        valHistory,
        warnings: resp.warnings.map(warning => typeof warning === "string" ? warning : warning.message),
      };

      const trainedSys = isPlainObject(res.fuzzy_system)
        ? res.fuzzy_system
        : isPlainObject(res.fuzzy_system_ref)
          ? res.fuzzy_system_ref
          : null;

      if (trainedSys && Array.isArray(trainedSys.input_variables)) {
        this.draft = structuredClone(trainedSys) as unknown as CanonicalFuzzySystemDraft;
        this.selectedVarName = this.draft.input_variables[0]?.name ?? "x1";
        this.invalidateSurface();
        this.mfParamError = null;
        await this.shell.getTypedWorkspace().registerTypedObject(this.draft, {
          selectRole: "fuzzySystem",
          source: "manual",
        });
      }

      this.shell
        .getAnnouncer()
        .announce(
          `ANFIS treinado (best_epoch=${bestEpoch}, val_rmse=${valRmse.toFixed(4)}). Sistema carregado na bancada.`,
          "polite",
          "status",
        );
      this.render();
      this.onRequestRender?.();
    } catch (err: unknown) {
      this.shell.presentError(err);
    } finally {
      this.anfisTraining = false;
      this.renderAnfisCapacity();
    }
  }

  private renderMfSvgOnly(): void {
    if (!this.mfSvgEl) return;
    const selectedVar = this.findSelectedVariable();
    if (!selectedVar) {
      this.mfSvgEl.innerHTML = "";
      return;
    }
    const theme = getThemeTokens(this.shell.getThemeMode());
    const decimals = this.shell.getDisplayDecimals();
    const widthPx = 560;
    const heightPx = 210;
    const padLeft = 48;
    const padRight = 20;
    const padTop = 30;
    const padBottom = 38;
    const plotW = widthPx - padLeft - padRight;
    const plotH = heightPx - padTop - padBottom;

    const [lo, hi] = selectedVar.universe;
    const span = Math.max(1e-6, hi - lo);
    const toPxX = (x: number) => padLeft + ((x - lo) / span) * plotW;
    const toPxY = (mu: number) => padTop + (1 - Math.max(0, Math.min(1, mu))) * plotH;

    const palette = [
      theme.chartClosedLoop,
      theme.chartOpenLoop,
      theme.chartOverlayExact,
      theme.chartPreview,
      theme.accent,
    ];
    const dashes = ["", "6 3", "2 2", "8 3 2 3", "4 2"];

    const isTsOutput = selectedVar.role === "output" && this.draft.inference_type === "ts";
    const curvesSvg: string[] = [];
    const legendSvg: string[] = [];

    if (isTsOutput) {
      selectedVar.terms.forEach((term, idx) => {
        const col = palette[idx % palette.length];
        const yPx = padTop + ((idx + 1) / (selectedVar.terms.length + 1)) * plotH;
        const label = `${term.name}: ${term.type ?? "constant"}(${term.params.join(", ")})`;
        curvesSvg.push(
          `<line x1="${padLeft}" y1="${yPx.toFixed(1)}" x2="${padLeft + plotW}" y2="${yPx.toFixed(1)}" stroke="${col}" stroke-width="2" stroke-dasharray="${dashes[idx % dashes.length]}" />`,
          `<text x="${padLeft + 8}" y="${(yPx - 4).toFixed(1)}" font-size="10" fill="${col}">${escapeHtml(label)}</text>`,
        );
      });
    } else {
      const nSamples = 80;
      selectedVar.terms.forEach((term, idx) => {
        const col = palette[idx % palette.length];
        const dash = dashes[idx % dashes.length];
        const mfType = term.mf ?? term.type ?? "triangular";
        const pts: string[] = [];
        for (let k = 0; k <= nSamples; k += 1) {
          const xv = lo + (k / nSamples) * span;
          const mu = evalVisualMembership(mfType, term.params, xv);
          pts.push(`${toPxX(xv).toFixed(1)},${toPxY(mu).toFixed(1)}`);
        }
        curvesSvg.push(
          `<polyline fill="none" stroke="${col}" stroke-width="2.2" stroke-dasharray="${dash}" points="${pts.join(" ")}" data-mf-term="${escapeHtml(term.name)}"><title>${escapeHtml(term.name)} (${escapeHtml(mfType)})</title></polyline>`,
        );
        // Vertex markers for triangular / trapezoidal
        if (mfType === "triangular" || mfType === "trapezoidal") {
          term.params.forEach((pxVal, pIdx) => {
            const peak =
              (mfType === "triangular" && pIdx === 1) ||
              (mfType === "trapezoidal" && (pIdx === 1 || pIdx === 2));
            curvesSvg.push(
              `<circle cx="${toPxX(pxVal).toFixed(1)}" cy="${toPxY(peak ? 1 : 0).toFixed(1)}" r="3.5" fill="${col}" stroke="${theme.surface}" stroke-width="1" />`,
            );
          });
        }
        legendSvg.push(
          `<text x="${padLeft + 8 + idx * 82}" y="18" font-size="10" font-weight="bold" fill="${col}">${dash ? "--" : "—"} ${escapeHtml(term.name)}</text>`,
        );
      });
    }

    const ticks = [lo, 0.5 * (lo + hi), hi]
      .map((v) => {
        const px = toPxX(v).toFixed(1);
        return `<text x="${px}" y="${padTop + plotH + 16}" text-anchor="middle" font-size="10" fill="${theme.textSecondary}">${escapeHtml(formatNumericDisplay(v, decimals))}</text>`;
      })
      .join("");

    this.mfSvgEl.innerHTML = [
      `<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Funções de pertinência de ${escapeHtml(selectedVar.name)}" class="scientific-chart-svg fuzzy-mf-svg" viewBox="0 0 ${widthPx} ${heightPx}" width="${widthPx}" height="${heightPx}">`,
      `<rect x="0" y="0" width="${widthPx}" height="${heightPx}" fill="${theme.surface}" />`,
      `<rect x="${padLeft}" y="${padTop}" width="${plotW}" height="${plotH}" fill="${theme.surfaceAlt}" stroke="${theme.border}" stroke-width="1" />`,
      `<g data-layer="mf-curves">${curvesSvg.join("")}</g>`,
      `<g data-layer="legend">${legendSvg.join("")}</g>`,
      `<g class="axis-ticks">${ticks}</g>`,
      `<text x="16" y="${(padTop + plotH / 2).toFixed(1)}" transform="rotate(-90 16 ${(padTop + plotH / 2).toFixed(1)})" text-anchor="middle" font-size="10" fill="${theme.textSecondary}">μ(x)</text>`,
      `<text x="${(padLeft + plotW / 2).toFixed(1)}" y="${heightPx - 6}" text-anchor="middle" font-size="10" fill="${theme.textSecondary}">${escapeHtml(selectedVar.name)}</text>`,
      `</svg>`,
    ].join("");
  }

  private linearLabels(term: FuzzyTermSpec): string[] {
    const slopes = this.draft.input_variables.map(v => `p(${v.name})`);
    if (term.params.length === 1) return ["p₀"];
    if (term.params.length === slopes.length) return slopes;
    return term.bias_last === false ? ["p₀", ...slopes] : [...slopes, "p₀"];
  }

  private refreshDimensions(): void {
    this.invalidateSurface();
    this.mfParamError = null;
    if (this.pointResultEl) this.pointResultEl.textContent = "";
    this.render();
  }

  private renderMfSection(): void {
    const allVars = [
      ...this.draft.input_variables.map((v) => ({ name: v.name, role: "Entrada" })),
      ...this.draft.output_variables.map((v) => ({ name: v.name, role: "Saída" })),
    ];
    if (this.varSelectEl) {
      this.varSelectEl.innerHTML = allVars
        .map(
          (v) =>
            `<option value="${escapeHtml(v.name)}"${v.name === this.selectedVarName ? " selected" : ""}>${escapeHtml(v.name)} (${v.role})</option>`,
        )
        .join("");
    }
    const selectedVar = this.findSelectedVariable();
    if (selectedVar) {
      for (const [id, value] of [["name", selectedVar.name], ["lo", selectedVar.universe[0]], ["hi", selectedVar.universe[1]]]) {
        const field = this.container.querySelector<HTMLInputElement>(`#fuzzy-var-${id}`);
        if (field) field.value = decimalInputText(value);
      }
      const remove = this.container.querySelector<HTMLButtonElement>("#fuzzy-remove-var");
      if (remove) remove.disabled = this.draft[selectedVar.role === "input" ? "input_variables" : "output_variables"].length <= 1;
    }
    if (this.varUniverseEl && selectedVar) {
      this.varUniverseEl.textContent = `Universo: [${selectedVar.universe[0]}, ${selectedVar.universe[1]}]`;
    }

    this.renderMfSvgOnly();

    if (this.mfParamsListEl && selectedVar) {
      const isTsOutput = selectedVar.role === "output" && this.draft.inference_type === "ts";
      const rowsHtml = selectedVar.terms
        .map((term, tIdx) => {
          const curType = isTsOutput
            ? (term.type ?? "constant")
            : (term.mf ?? term.type ?? "triangular");
          const typeOptions = isTsOutput
            ? [
                `<option value="constant"${curType === "constant" ? " selected" : ""}>Constante (TS 0ª)</option>`,
                `<option value="linear"${curType === "linear" ? " selected" : ""}>Linear (TS 1ª)</option>`,
              ].join("")
            : [
                `<option value="triangular"${curType === "triangular" ? " selected" : ""}>Triangular (a,b,c)</option>`,
                `<option value="trapezoidal"${curType === "trapezoidal" ? " selected" : ""}>Trapezoidal (a,b,c,d)</option>`,
                `<option value="gaussian"${curType === "gaussian" ? " selected" : ""}>Gaussiana (c,σ)</option>`,
                `<option value="bell"${curType === "bell" ? " selected" : ""}>Sino Bell (a,b,c)</option>`,
              ].join("");

          const paramNames =
            curType === "gaussian"
              ? ["c", "σ"]
              : curType === "bell"
                ? ["a", "b", "c"]
                : curType === "constant"
                  ? ["c₀"]
                  : curType === "linear"
                    ? this.linearLabels(term)
                    : ["a", "b", "c", "d"];

          const paramInputs = term.params
            .map((pVal, pIdx) => {
              const pLabel = paramNames[pIdx] ?? `p${pIdx + 1}`;
              return `<label class="fuzzy-param-cell"><span>${escapeHtml(pLabel)}</span><input type="text" inputmode="decimal" data-decimal step="0.5" class="touch-control id-param-input" value="${escapeHtml(decimalInputText(pVal))}" data-fuzzy-term-idx="${tIdx}" data-fuzzy-param-idx="${pIdx}" aria-label="${escapeHtml(term.name)} parâmetro ${escapeHtml(pLabel)}" /></label>`;
            })
            .join("");

          return [
            `<div class="fuzzy-param-row" data-term-row="${escapeHtml(term.name)}">`,
            `<strong class="fuzzy-term-name">${escapeHtml(term.name)}</strong>`,
            `<select class="touch-control" data-fuzzy-term-idx="${tIdx}" data-fuzzy-mf-select="true" aria-label="Tipo de pertinência para ${escapeHtml(term.name)}">${typeOptions}</select>`,
            `<div class="fuzzy-param-inputs">${paramInputs}</div>`,
            `<button type="button" class="touch-control btn-secondary btn-small" data-action="fuzzy-remove-term"${selectedVar.terms.length === 1 ? " disabled" : ""} data-term-idx="${tIdx}" aria-label="Excluir termo ${escapeHtml(term.name)}" title="Excluir termo">×</button>`,
            `</div>`,
          ].join("");
        })
        .join("");

      const errBanner = this.mfParamError
        ? `<p class="field-error" role="alert">${escapeHtml(this.mfParamError)}</p>`
        : "";
      this.mfParamsListEl.innerHTML = errBanner + rowsHtml;

      const removeTermBtns = Array.from(
        this.mfParamsListEl.querySelectorAll<HTMLElement>('[data-action="fuzzy-remove-term"]'),
      );
      for (const btn of removeTermBtns) {
        btn.addEventListener("click", () => {
          const idx = Number(btn.getAttribute("data-term-idx"));
          if (Number.isInteger(idx)) {
            this.removeTermFromSelectedVar(idx);
          }
        });
      }
    }
  }

  private renderRulesSection(): void {
    const inputs = this.draft.input_variables;
    const matrix = inputs.length === 2;
    const heading = this.container.querySelector<HTMLElement>("#fuzzy-rules-heading");
    if (heading) heading.textContent = matrix ? "Matriz de Regras Fuzzy" : "Tabela de Regras Fuzzy";
    setElHidden(this.container.querySelector("#btn-fuzzy-add-rule"), matrix);

    if (this.coverageStatusEl) {
      const expectedGridCount = this.draft.input_variables.reduce((count, v) => count * v.terms.length, 1);
      const combinations = new Set(this.draft.rules
        .filter(rule => this.draft.input_variables.every(v => v.terms.some(t => t.name === rule.antecedents[v.name])))
        .map(rule => JSON.stringify(this.draft.input_variables.map(v => rule.antecedents[v.name]))));
      const fullCoverage = combinations.size === expectedGridCount;
      this.coverageStatusEl.textContent = `${this.draft.rules.length} regras | ${fullCoverage ? "Cobertura 100%" : "Cobertura parcial"}`;
    }

    if (!this.rulesMatrixEl) return;

    this.rulesMatrixEl.innerHTML = matrix ? this.renderRuleMatrix(inputs[0], inputs[1]) : this.renderRuleTable();
    for (const button of Array.from(this.rulesMatrixEl.querySelectorAll<HTMLElement>("[data-remove-rule]"))) {
      button.addEventListener("click", () => {
        this.invalidateSurface();
        this.draft.rules.splice(Number(button.getAttribute("data-remove-rule")), 1);
        this.renderRulesSection();
      });
    }
  }

  private renderRuleTable(): string {
    const columns = [
      ...this.draft.input_variables.map(v => ({ v, role: "input" as const, label: "SE" })),
      ...this.draft.output_variables.map(v => ({ v, role: "output" as const, label: "ENTÃO" })),
    ];
    const headers = columns.map(({v, label}) => `<th scope="col">${label} ${escapeHtml(v.name)}</th>`).join("");
    const rows = this.draft.rules.map((rule, index) => {
      const cells = columns.map(({v, role}) => {
        const selected = (role === "input" ? rule.antecedents : rule.consequents)[v.name];
        const options = v.terms.map(t => `<option value="${escapeHtml(t.name)}"${t.name === selected ? " selected" : ""}>${escapeHtml(t.name)}</option>`).join("");
        return `<td><select class="touch-control" aria-label="${escapeHtml(rule.name)}: ${escapeHtml(v.name)}" data-rule-row="${index}" data-rule-side="${role}" data-rule-variable="${escapeHtml(v.name)}">${selected === undefined ? '<option selected disabled>—</option>' : ''}${options}</select></td>`;
      }).join("");
      return `<tr><th scope="row">${escapeHtml(rule.name)}</th>${cells}<td><button type="button" class="touch-control" data-remove-rule="${index}" aria-label="Excluir regra ${escapeHtml(rule.name)}">Excluir</button></td></tr>`;
    }).join("");
    return `<table class="accessible-data-table" aria-label="Construtor de regras"><thead><tr><th>Regra</th>${headers}<th>Ação</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  private renderMatrixConsequents(
    cellId: string,
    description: string,
    terms: [string, string],
    index?: number,
  ): string {
    const rule = index === undefined ? undefined : this.draft.rules[index];
    const indexAttr = index === undefined ? "" : ` data-matrix-rule-index="${index}"`;
    const premiseAttrs = `data-rule-t0="${escapeHtml(terms[0])}" data-rule-t1="${escapeHtml(terms[1])}"`;
    const controls = this.draft.output_variables.map((output, column) => {
      const id = `fuzzy-consequent-${cellId}-${column}`;
      const selected = rule?.consequents[output.name];
      const options = output.terms.map(term =>
        `<option value="${escapeHtml(term.name)}"${term.name === selected ? " selected" : ""}>${escapeHtml(term.name)}</option>`);
      return `<label for="${id}">${escapeHtml(output.name)}</label><select id="${id}" class="touch-control" ${premiseAttrs} data-matrix-output="${escapeHtml(output.name)}"${indexAttr} aria-label="${escapeHtml(output.name)} · ${escapeHtml(description)}"><option value="">—</option>${options.join("")}</select>`;
    });
    if (rule) controls.push(`<button type="button" class="touch-control btn-secondary btn-small" data-remove-rule="${index}" aria-label="Excluir ${escapeHtml(description)}">Excluir</button>`);
    return `<div class="fuzzy-rule-consequents">${controls.join("")}</div>`;
  }

  private renderRuleMatrix(in0: FuzzyVariableSpec, in1: FuzzyVariableSpec): string {
    const headCols = in1.terms
      .map((t1) => `<th scope="col">${escapeHtml(in1.name)}: ${escapeHtml(t1.name)}</th>`)
      .join("");

    const cellRules = new Map<string, number[]>();
    const partialRules: number[] = [];
    this.draft.rules.forEach((rule, index) => {
      const t0 = rule.antecedents[in0.name];
      const t1 = rule.antecedents[in1.name];
      if (t0 === undefined || t1 === undefined) {
        partialRules.push(index);
        return;
      }
      const key = JSON.stringify([t0, t1]);
      const indices = cellRules.get(key) ?? [];
      indices.push(index);
      cellRules.set(key, indices);
    });

    const bodyRows = in0.terms
      .map((t0, row) => {
        const cells = in1.terms
          .map((t1, column) => {
            const indices = cellRules.get(JSON.stringify([t0.name, t1.name])) ?? [undefined];
            const premise = `${in0.name}=${t0.name}, ${in1.name}=${t1.name}`;
            const consequents = indices.map((index, slot) => {
              const rule = index === undefined ? undefined : this.draft.rules[index];
              const description = rule ? `${rule.name} · ${premise}` : premise;
              const name = rule && indices.length > 1 ? `<strong>${escapeHtml(rule.name)}</strong>` : "";
              return name + this.renderMatrixConsequents(`${row}-${column}-${slot}`, description, [t0.name, t1.name], index);
            }).join("");
            return `<td>${consequents}</td>`;
          })
          .join("");
        return `<tr><th scope="row">${escapeHtml(in0.name)}: ${escapeHtml(t0.name)}</th>${cells}</tr>`;
      })
      .join("");

    const extraRows = partialRules.map(index => {
      const rule = this.draft.rules[index];
      const t0 = rule.antecedents[in0.name];
      const t1 = rule.antecedents[in1.name];
      const description = `${rule.name} · ${t0 ?? "Qualquer " + in0.name}, ${t1 ?? "Qualquer " + in1.name}`;
      return `<tr><th scope="row">${escapeHtml(description)}</th><td colspan="${in1.terms.length}">${this.renderMatrixConsequents(`partial-${index}`, description, [t0 ?? "", t1 ?? ""], index)}</td></tr>`;
    }).join("");
    return `<table class="accessible-data-table fuzzy-rule-table" aria-label="Matriz de regras 2D"><thead><tr><th scope="col">${escapeHtml(in0.name)} \\ ${escapeHtml(in1.name)}</th>${headCols}</tr></thead><tbody>${bodyRows}${extraRows}</tbody></table>`;
  }

  private numericInput(selector: string, variable: FuzzyVariableSpec): number {
    const raw = this.container.querySelector<HTMLInputElement>(selector)?.value.trim();
    const value = raw === undefined ? (variable.universe[0] + variable.universe[1]) / 2 : parseDecimalInput(raw);
    if (!Number.isFinite(value)) throw new ControlLabBridgeError("VALIDATION_ERROR", `Valor de '${variable.name}' deve ser finito.`);
    return value;
  }

  private sliceSelection(): { axes: string[]; output: string } {
    const inputs = this.draft.input_variables;
    const select = (id: string) => this.container.querySelector<HTMLSelectElement>(id)?.value;
    const x = select("#fuzzy-axis-x") || inputs[0].name;
    const y = inputs.length > 1 ? select("#fuzzy-axis-y") || inputs[1].name : null;
    return { axes: y ? [x, y] : [x], output: select("#fuzzy-surface-output") || this.draft.output_variables[0].name };
  }

  private invalidateSurface(): void {
    this.surfaceRequest++;
    this.surfaceModel = null;
    this.renderSurfaceSection();
  }

  private renderEvaluationFields(): void {
    const inputs = this.draft.input_variables;
    const outputs = this.draft.output_variables;
    const signature = JSON.stringify([inputs.map(v => [v.name, v.universe]), outputs.map(v => v.name)]);
    if (this.sliceSignature === signature) return;
    this.sliceSignature = signature;
    this.invalidateSurface();
    const points = this.container.querySelector<HTMLElement>("#fuzzy-point-fields");
    if (points) points.innerHTML = inputs.map((v, i) => {
      const value = v.name === "erro" ? 2.5 : v.name === "derivada" ? -1 : (v.universe[0] + v.universe[1]) / 2;
      return `<label>${escapeHtml(v.name)} <input type="text" inputmode="decimal" data-decimal id="fuzzy-point-x${i}" class="touch-control id-param-input" step="any" value="${escapeHtml(decimalInputText(value))}"></label>`;
    }).join("");
    const controls = this.container.querySelector<HTMLElement>("#fuzzy-slice-controls");
    if (!controls) return;
    const options = (vars: FuzzyVariableSpec[], index: number) => vars.map((v, i) =>
      `<option value="${escapeHtml(v.name)}"${i === index ? " selected" : ""}>${escapeHtml(v.name)}</option>`).join("");
    controls.innerHTML = [
      `<label>Eixo X <select id="fuzzy-axis-x" class="touch-control">${options(inputs, 0)}</select></label>`,
      inputs.length > 1 ? `<label>Eixo Y <select id="fuzzy-axis-y" class="touch-control">${options(inputs, 1)}</select></label>` : "",
      `<label>Saída <select id="fuzzy-surface-output" class="touch-control">${options(outputs, 0)}</select></label>`,
      ...inputs.map((v, i) => `<label id="fuzzy-fixed-label-${i}">${escapeHtml(v.name)} fixo <input id="fuzzy-fixed-${i}" class="touch-control" type="text" inputmode="decimal" data-decimal step="any" min="${v.universe[0]}" max="${v.universe[1]}" value="${escapeHtml(decimalInputText((v.universe[0] + v.universe[1]) / 2))}"></label>`),
    ].join("");
    const x = controls.querySelector<HTMLSelectElement>("#fuzzy-axis-x");
    const y = controls.querySelector<HTMLSelectElement>("#fuzzy-axis-y");
    const out = controls.querySelector<HTMLSelectElement>("#fuzzy-surface-output");
    if (x) x.value = inputs[0].name;
    if (y) y.value = inputs[1].name;
    if (out) out.value = outputs[0].name;
    const updateAxes = (edited?: HTMLSelectElement): void => {
      if (x && y && x.value === y.value) {
        const other = edited === y ? x : y;
        other.value = inputs.find(v => v.name !== edited?.value)!.name;
      }
      const { axes } = this.sliceSelection();
      inputs.forEach((v, i) => setElHidden(controls.querySelector(`#fuzzy-fixed-label-${i}`), axes.includes(v.name)));
      this.invalidateSurface();
    };
    for (const field of [x, y, out]) field?.addEventListener("change", () => updateAxes(field));
    inputs.forEach((_, i) => controls.querySelector(`#fuzzy-fixed-${i}`)?.addEventListener("input", () => this.invalidateSurface()));
    updateAxes();
  }

  private renderSurfaceSection(): void {
    const decimals = this.shell.getDisplayDecimals();
    if (!this.surfaceModel) {
      if (this.surfaceChartSlotEl) this.surfaceChartSlotEl.innerHTML = "";
      if (this.surfaceTableSlotEl) {
        this.surfaceTableSlotEl.innerHTML = `<p>Nenhuma superfície calculada ainda.</p>`;
      }
      return;
    }
    const themeMode = this.shell.getThemeMode();
    const model: FuzzySurfaceChartModel = {
      ...this.surfaceModel,
      theme_mode: themeMode,
    };
    if (this.surfaceChartSlotEl) {
      this.surfaceChartSlotEl.innerHTML = renderFuzzySurfaceSvg(model, { decimals, themeMode });
    }
    if (this.surfaceTableSlotEl) {
      const table = buildAccessibleChartTable(model, decimals);
      this.surfaceTableSlotEl.innerHTML = renderAccessibleTableHtml(table);
    }
  }

  private renderAnfisResultState(): void {
    setElHidden(this.container.querySelector("#fuzzy-anfis-results"), !this.anfisSummary);
    setElHidden(this.container.querySelector("#fuzzy-anfis-results-stale"),
      this.anfisSummary?.configurationRevision === this.anfisConfigurationRevision);
  }

  private renderAnfisSection(): void {
    this.refreshAnfisSources();
    if (!this.anfisTable && this.anfisDatasetEl?.value) this.previewAnfisText();
    if (!this.anfisMetricsEl || !this.anfisRmseChartEl) return;
    this.renderAnfisResultState();
    if (!this.anfisSummary) return;
    const decimals = this.shell.getDisplayDecimals();
    const { trainRmse, valRmse, bestEpoch, epochsExecuted, trainHistory, valHistory, warnings } =
      this.anfisSummary;

    this.anfisMetricsEl.innerHTML = [
      `<div class="fuzzy-anfis-kpi-row">`,
      `<span class="badge badge-stable">train_rmse: <strong>${escapeHtml(formatNumericDisplay(trainRmse, decimals))}</strong></span>`,
      `<span class="badge badge-stable">val_rmse: <strong>${escapeHtml(formatNumericDisplay(valRmse, decimals))}</strong></span>`,
      `<span class="badge">best_epoch: <strong>${bestEpoch}</strong> / ${epochsExecuted}</span>`,
      `</div>`,
      ...warnings.map(message => `<p class="warning-callout">${escapeHtml(message)}</p>`),
    ].join("");

    const allVals = [...trainHistory, ...valHistory].filter((v) => Number.isFinite(v));
    if (allVals.length === 0) {
      this.anfisRmseChartEl.innerHTML = `<p>Histórico RMSE indisponível.</p>`;
      return;
    }

    const theme = getThemeTokens(this.shell.getThemeMode());
    const widthPx = 560;
    const heightPx = 210;
    const padLeft = 54;
    const padRight = 20;
    const padTop = 30;
    const padBottom = 36;
    const plotW = widthPx - padLeft - padRight;
    const plotH = heightPx - padTop - padBottom;

    const nPts = Math.max(trainHistory.length, valHistory.length, 1);
    const minY = Math.min(...allVals);
    const maxY = Math.max(...allVals);
    const spanY = Math.max(1e-9, maxY - minY);
    const toPxX = (epochIdx: number) =>
      nPts === 1 ? padLeft + plotW / 2 : padLeft + (epochIdx / (nPts - 1)) * plotW;
    const toPxY = (val: number) => padTop + (1 - (val - minY) / spanY) * plotH;

    const trainPts = trainHistory
      .map((v, i) => `${toPxX(i).toFixed(1)},${toPxY(v).toFixed(1)}`)
      .join(" ");
    const valPts = valHistory
      .map((v, i) => `${toPxX(i).toFixed(1)},${toPxY(v).toFixed(1)}`)
      .join(" ");

    const bestIdx = Math.max(0, Math.min(nPts - 1, bestEpoch - 1));
    const bestX = toPxX(bestIdx).toFixed(1);

    this.anfisRmseChartEl.innerHTML = [
      `<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Curva de convergência RMSE ANFIS" class="scientific-chart-svg fuzzy-anfis-rmse-svg" viewBox="0 0 ${widthPx} ${heightPx}" width="${widthPx}" height="${heightPx}">`,
      `<rect x="0" y="0" width="${widthPx}" height="${heightPx}" fill="${theme.surface}" />`,
      `<rect x="${padLeft}" y="${padTop}" width="${plotW}" height="${plotH}" fill="${theme.surfaceAlt}" stroke="${theme.border}" stroke-width="1" />`,
      `<line x1="${bestX}" y1="${padTop}" x2="${bestX}" y2="${padTop + plotH}" stroke="${theme.accent}" stroke-width="1.4" stroke-dasharray="3 3" />`,
      trainPts
        ? `<polyline fill="none" stroke="${theme.chartClosedLoop}" stroke-width="2.2" points="${trainPts}" data-series="train_rmse" />`
        : "",
      valPts
        ? `<polyline fill="none" stroke="${theme.chartOpenLoop}" stroke-width="2.2" stroke-dasharray="6 3" points="${valPts}" data-series="val_rmse" />`
        : "",
      `<text x="${padLeft + 8}" y="18" font-size="10" font-weight="bold" fill="${theme.chartClosedLoop}">— Treino RMSE</text>`,
      `<text x="${padLeft + 115}" y="18" font-size="10" font-weight="bold" fill="${theme.chartOpenLoop}">-- Validação RMSE</text>`,
      `<text x="${padLeft + 245}" y="18" font-size="10" fill="${theme.accent}">| Melhor época (${bestEpoch})</text>`,
      `<text x="${padLeft - 6}" y="${padTop + 10}" text-anchor="end" font-size="10" fill="${theme.textSecondary}">${escapeHtml(formatNumericDisplay(maxY, decimals))}</text>`,
      `<text x="${padLeft - 6}" y="${padTop + plotH}" text-anchor="end" font-size="10" fill="${theme.textSecondary}">${escapeHtml(formatNumericDisplay(minY, decimals))}</text>`,
      `<text x="${padLeft}" y="${padTop + plotH + 16}" text-anchor="middle" font-size="10" fill="${theme.textSecondary}">1</text>`,
      `<text x="${padLeft + plotW}" y="${padTop + plotH + 16}" text-anchor="middle" font-size="10" fill="${theme.textSecondary}">${nPts}</text>`,
      `<text x="${(padLeft + plotW / 2).toFixed(1)}" y="${heightPx - 6}" text-anchor="middle" font-size="10" fill="${theme.textSecondary}">Época</text>`,
      `</svg>`,
    ].join("");
  }

  public render(): void {
    const isFuzzy = this.shell.getActiveTab() === "fuzzy_ts";
    setElHidden(this.panelEl, !isFuzzy);
    if (!isFuzzy) return;

    if (this.inferenceSelectEl && this.inferenceSelectEl.value !== this.draft.inference_type) {
      this.inferenceSelectEl.value = this.draft.inference_type;
    }
    this.renderMfSection();
    this.renderRulesSection();
    this.renderEvaluationFields();
    this.renderSurfaceSection();
    this.renderAnfisSection();
  }
}
