import { parseDecimalInput, decimalInputText, numericInputTokens } from "../../app/decimal_input.ts";
/**
 * Bancada da Aba 3 — Espaço de Estados & Síntese LQR
 * seguindo CL-UX-DIR-001 v1.0.0 Seção 4.3 (`WP-UX-REFACTOR-02-IDENT-SISO-LQR`).
 *
 * Responsabilidades estritas de UI/Apresentação (F8):
 * - Cartões de KPIs (`#lqr-kpi-cards`: Ganho Ótimo K, Polos A ± BK, Custo Ótimo J*) e
 *   badges estruturais PBH (`#lqr-pbh-badges`: Controlável, Observável, CARE/DARE).
 * - Barra interativa LQR (`#lqr-q-slider` Fast-Preview 60 FPS -> commit autoritativo R-23).
 * - Editor matricial interativo com abas de filtro (`Todas | Planta (A,B,C,D) | Pesos (Q,R,x0)`)
 *   mantendo todas as células no DOM, além de presets clássicos e modal JSON documentado
 *   (`#btn-open-lqr-json-modal` / `#lqr-json-modal`).
 * - Preservação de `#lqr-json-advanced` e `#pvm-export-options` para compatibilidade total E2E/F9.
 *
 * 100% compatível com erasableSyntaxOnly, verbatimModuleSyntax e FakeElement/FakeDocument.
 */

import {
  ControlLabBridgeError,
  generateUuid,
  isPlainObject,
  RPC_API_VERSION,
  type ComplexVectorPair,
  type Provenance,
  type RealTensor,
} from "../../bridge/protocol.ts";
import {
  escapeHtml,
  formatMatrixDisplay,
  formatNumericDisplay,
  getSliderAriaAttributes,
  type AccessibleSliderConfig,
} from "../../app/accessibility.ts";
import { DEFAULT_DYNAMIC_EXPORT_CONTROLLER, type ControlLabShell } from "../../app/shell.ts";
import {
  buildAccessibleChartTable,
  renderAccessibleTableHtml,
  renderTimeResponseSvg,
  type TimeResponseChartModel,
} from "../../charts/scientific_chart.ts";
import type { CanonicalStateSpaceModel } from "../lqr_workspace.ts";
import { encodeObjectRefKey } from "../typed_workspace.ts";
import {
  extractGeneralizedChannels,
  formatDockObjectDisplayName,
} from "../../app/workspace_dock.ts";
import {
  buildDiagonalMatrixTensor,
  extractComplexPair,
  extractPbhModeRows,
  extractRealTensor,
  formatCompactMatrix,
  formatComplexPairList,
  formatScalarMetric,
  formatTensorAsJsonMatrix,
  makeFloat64TensorHelper,
  normalizeDiscreteZohPlant,
  parseMatrixTextareaInput,
  renderPbhModeTableHtml,
  renderStatespacePhase15PanelsHtml,
  type MatrixEquationType,
} from "./statespace_phase15_helpers.ts";

export interface LqrPresetSpec {
  id: string;
  label: string;
  n: number;
  m: number;
  p: number;
  dt: number | null;
  A: number[];
  B: number[];
  C: number[];
  D: number[];
  Q: number[];
  R: number[];
  x0: number[];
}

export const LQR_PRESETS: Record<string, LqrPresetSpec> = {
  double_integrator: {
    id: "double_integrator",
    label: "Integrador Duplo (2x1)",
    n: 2,
    m: 1,
    p: 1,
    dt: null,
    A: [0, 1, 0, 0],
    B: [0, 1],
    C: [1, 0],
    D: [0],
    Q: [1, 0, 0, 1],
    R: [1],
    x0: [1, 0],
  },
  mass_spring_damper: {
    id: "mass_spring_damper",
    label: "Massa-Mola-Amortecedor (2x1)",
    n: 2,
    m: 1,
    p: 1,
    dt: null,
    A: [0, 1, -2, -0.5],
    B: [0, 1],
    C: [1, 0],
    D: [0],
    Q: [4, 0, 0, 1],
    R: [1],
    x0: [1, 0],
  },
  three_state_mimo: {
    id: "three_state_mimo",
    label: "Sistema 3 estados (3x2)",
    n: 3,
    m: 2,
    p: 2,
    dt: null,
    A: [-1, 0.5, 0, 0, -2, 1, 0, 0, -0.5],
    B: [1, 0, 0, 1, 1, 1],
    C: [1, 0, 0, 0, 1, 0],
    D: [0, 0, 0, 0],
    Q: [1, 0, 0, 0, 1, 0, 0, 0, 1],
    R: [1, 0, 0, 1],
    x0: [1, 0, 0],
  },
};

export interface StatespaceExportModalRequest {
  title: string;
  filename: string;
  mimeType: string;
  content: string;
  bytes?: Uint8Array;
  offlineDesign?: boolean;
  description?: string;
  assertDownloadAllowed?: () => void;
  projectRevision?: number;
  projectId?: string;
  requestId?: string;
  configurationRevision?: number;
  pvmControllerKind?: "lqr" | "dynamic";
  nativeExperimentArchive?: boolean;
}

export interface StatespaceViewOptions {
  shell: ControlLabShell;
  container: HTMLElement;
  onOpenExportModal: (payload: StatespaceExportModalRequest, trigger: HTMLElement | null) => void;
  onOpenEditPlantModal?: (refKey?: string) => void;
  onOpenNewPlantModal?: () => void;
}

export type MatrixFilterMode = "all" | "plant" | "weights";

function setElHidden(el: Element | null | undefined, hidden: boolean): void {
  if (!el) return;
  if (hidden) el.setAttribute("hidden", "true");
  else el.removeAttribute("hidden");
}

function toggleElCssClass(
  el: Element | null | undefined,
  className: string,
  active: boolean,
): void {
  if (!el) return;
  const current = (el.getAttribute("class") ?? "").split(/\s+/).filter(Boolean);
  const has = current.includes(className);
  if (active && !has) {
    current.push(className);
    el.setAttribute("class", current.join(" "));
  } else if (!active && has) {
    el.setAttribute(
      "class",
      current.filter((c) => c !== className).join(" "),
    );
  }
}

function makeFloat64Tensor(shape: number[], data: number[]): RealTensor {
  return { shape, dtype: "float64", order: "C", data };
}

function isNumberMatrix2D(val: unknown): val is number[][] {
  return (
    Array.isArray(val) &&
    val.length > 0 &&
    val.every(
      (row) =>
        Array.isArray(row) &&
        row.length === (val[0] as unknown[]).length &&
        row.every((item) => typeof item === "number" && Number.isFinite(item)),
    )
  );
}

function matrix2DToTensor(mat: number[][]): RealTensor {
  const rows = mat.length;
  const cols = mat[0]?.length ?? 0;
  return makeFloat64Tensor([rows, cols], mat.flat());
}

export function normalizePlantJsonInput(
  raw: unknown,
  currentPlant: CanonicalStateSpaceModel,
): CanonicalStateSpaceModel {
  if (
    raw &&
    typeof raw === "object" &&
    !("matrices" in raw) &&
    "A" in raw &&
    "B" in raw &&
    "C" in raw &&
    "D" in raw
  ) {
    const obj = raw as Record<string, unknown>;
    if (
      isNumberMatrix2D(obj.A) &&
      isNumberMatrix2D(obj.B) &&
      isNumberMatrix2D(obj.C) &&
      isNumberMatrix2D(obj.D)
    ) {
      const n = obj.A.length;
      const m = obj.B[0]?.length ?? 1;
      const p = obj.C.length;
      const dt = obj.dt === undefined ? currentPlant.dt : (obj.dt as number | null);
      return {
        schema_version: "1.0.0",
        id: typeof obj.id === "string" && obj.id.trim() ? obj.id : currentPlant.id,
        revision: currentPlant.revision + 1,
        kind: "StateSpace",
        dt,
        state_names: Array.from({ length: n }, (_, i) => `x${i + 1}`),
        input_names: Array.from({ length: m }, (_, i) => `u${i + 1}`),
        output_names: Array.from({ length: p }, (_, i) => `y${i + 1}`),
        matrices: {
          A: matrix2DToTensor(obj.A),
          B: matrix2DToTensor(obj.B),
          C: matrix2DToTensor(obj.C),
          D: matrix2DToTensor(obj.D),
        },
        units: {
          time: currentPlant.units.time,
          states: Array.from({ length: n }, () => ""),
          inputs: Array.from({ length: m }, () => ""),
          outputs: Array.from({ length: p }, () => ""),
        },
        provenance: { source: "ui_json_simple" },
      };
    }
  }
  return raw as CanonicalStateSpaceModel;
}

export function normalizeWeightsJsonInput(
  raw: unknown,
): { Q?: RealTensor; R?: RealTensor; x0?: RealTensor; feedbackSign?: "negative" | "positive" } {
  if (!raw || typeof raw !== "object") {
    return raw as { Q?: RealTensor; R?: RealTensor; x0?: RealTensor };
  }
  const obj = raw as Record<string, unknown>;
  const out: {
    Q?: RealTensor;
    R?: RealTensor;
    x0?: RealTensor;
    feedbackSign?: "negative" | "positive";
  } = {};
  if (obj.Q !== undefined) {
    out.Q = isNumberMatrix2D(obj.Q) ? matrix2DToTensor(obj.Q) : (obj.Q as RealTensor);
  }
  if (obj.R !== undefined) {
    out.R = isNumberMatrix2D(obj.R) ? matrix2DToTensor(obj.R) : (obj.R as RealTensor);
  }
  if (obj.x0 !== undefined) {
    if (
      Array.isArray(obj.x0) &&
      obj.x0.length > 0 &&
      obj.x0.every((v) => typeof v === "number" && Number.isFinite(v))
    ) {
      out.x0 = makeFloat64Tensor([obj.x0.length, 1], [...obj.x0]);
    } else if (isNumberMatrix2D(obj.x0)) {
      out.x0 = matrix2DToTensor(obj.x0);
    } else {
      out.x0 = obj.x0 as RealTensor;
    }
  }
  if (obj.feedbackSign === "positive" || obj.feedbackSign === "negative") {
    out.feedbackSign = obj.feedbackSign;
  }
  return out;
}

export type ObserverMode = "kalman_lqg" | "luenberger";

export function parseObserverPolesInput(
  raw: string,
): Array<{ real: number; imag: number }> {
  const tokens = raw
    .split(/;|,(?=\s)/u)
    .map((t) => t.replace(/\s+/g, ""))
    .filter((t) => t.length > 0);
  if (tokens.length === 0) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      "Informe os polos desejados do observador (ex: -4; -5).",
    );
  }
  return tokens.map((tok) => {
    const normalized = tok.replace(/i/gi, "j").replace(/,/g, ".");
    if (!normalized.includes("j")) {
      const re = Number(normalized);
      if (!Number.isFinite(re)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Polo inválido para observador: '${tok}'.`,
        );
      }
      return { real: re, imag: 0 };
    }
    // Match optional real part followed by signed imaginary part ending in 'j', or pure imaginary
    const match = normalized.match(/^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)?([+-]?(?:\d+\.?\d*|\.\d+)?(?:[eE][+-]?\d+)?)j$/);
    if (!match) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Polo complexo inválido para observador: '${tok}'. Use ex: -3+2j; -3-2j.`,
      );
    }
    const rePart = match[1];
    const imPart = match[2];
    let real = 0;
    let imagStr = imPart;
    if (rePart && (imPart === "+" || imPart === "-")) {
      imagStr = `${imPart}1`;
      real = Number(rePart);
    } else if (rePart && (imPart.startsWith("+") || imPart.startsWith("-"))) {
      real = Number(rePart);
    } else if (rePart && !imPart) {
      // Pure imaginary like "2j" or "-2j" captured in group 1
      imagStr = rePart;
      real = 0;
    } else if (rePart) {
      real = Number(rePart);
    }
    if (imagStr === "" || imagStr === "+") imagStr = "1";
    if (imagStr === "-") imagStr = "-1";
    const imag = Number(imagStr);
    if (!Number.isFinite(real) || !Number.isFinite(imag)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Polo complexo inválido para observador: '${tok}'.`,
      );
    }
    return { real, imag };
  });
}

export function parseNumericVectorInput(
  raw: string,
  expectedLen: number,
  label: string,
): number[] {
  const text = raw.trim();
  if (text.startsWith("[") && text.endsWith("]")) {
    // Explicit JSON vectors retain JSON comma semantics.
    try {
      const json: unknown = JSON.parse(text);
      if (Array.isArray(json) && json.length && json.every((value) => typeof value === "number" && Number.isFinite(value)) &&
          (expectedLen === 0 || expectedLen === json.length)) return json as number[];
    } catch { /* A bracketed localized vector still uses the loose grammar below. */ }
  }
  const cleaned = text.replace(/[\[\]]/g, "").trim();
  if (cleaned.length === 0) {
    return new Array<number>(expectedLen).fill(0);
  }
  const tokens = numericInputTokens(cleaned)
    .map((t) => t.trim())
    .filter((t) => t.length > 0);
  const vals = tokens.map((tok) => {
    const v = parseDecimalInput(tok);
    if (!Number.isFinite(v)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Valor numérico inválido em ${label}: '${tok}'.`,
      );
    }
    return v;
  });
  if (expectedLen > 0 && vals.length !== expectedLen) {
    throw new ControlLabBridgeError(
      "DIMENSION_MISMATCH",
      `${label} deve ter ${expectedLen} elemento(s), recebido ${vals.length}.`,
    );
  }
  return vals;
}

function extractRealTensorFromUnknown(raw: unknown): RealTensor | null {
  if (
    isPlainObject(raw) &&
    Array.isArray(raw.shape) &&
    Array.isArray(raw.data)
  ) {
    return {
      shape: (raw.shape as unknown[]).map((s) => Number(s)),
      dtype: "float64",
      order: "C",
      data: (raw.data as unknown[]).map((v) => Number(v)),
    };
  }
  if (isNumberMatrix2D(raw)) {
    return matrix2DToTensor(raw);
  }
  return null;
}

function extractComplexPairFromUnknown(raw: unknown): ComplexVectorPair | null {
  if (
    isPlainObject(raw) &&
    Array.isArray(raw.real) &&
    Array.isArray(raw.imag)
  ) {
    return {
      real: (raw.real as unknown[]).map((v) => Number(v)),
      imag: (raw.imag as unknown[]).map((v) => Number(v)),
    };
  }
  return null;
}

function formatComplexPairSummary(pair: ComplexVectorPair | null, decimals: number): string {
  if (!pair || pair.real.length === 0) return "N/D";
  return pair.real
    .map((re, idx) => {
      const im = pair.imag[idx] ?? 0;
      const reStr = formatNumericDisplay(re, Math.min(decimals, 2));
      if (Math.abs(im) <= 1e-9) return reStr;
      return `${reStr} ${im >= 0 ? "+" : "-"} j${formatNumericDisplay(Math.abs(im), Math.min(decimals, 2))}`;
    })
    .join(", ");
}

function buildAugmentedObserverClosedLoop(
  plant: CanonicalStateSpaceModel,
  L: RealTensor,
  K: RealTensor | null,
  feedbackSign: "negative" | "positive",
): CanonicalStateSpaceModel {
  const n = plant.matrices.A.shape[0];
  const m = plant.matrices.B.shape[1];
  const p = plant.matrices.C.shape[0];
  const A = plant.matrices.A.data;
  const B = plant.matrices.B.data;
  const C = plant.matrices.C.data;
  const D = plant.matrices.D.data;
  const Ldata = L.data;
  const Kdata = K ? K.data : new Array<number>(m * n).fill(0);
  const s = feedbackSign === "positive" ? -1 : 1;

  // A_aug = [[A, -s * B * K], [L * C, A - L * C - s * (B - L * D) * K]]
  const n2 = 2 * n;
  const Aaug = new Array<number>(n2 * n2).fill(0);

  const matMul = (
    M1: number[],
    r1: number,
    c1: number,
    M2: number[],
    c2: number,
  ): number[] => {
    const out = new Array<number>(r1 * c2).fill(0);
    for (let i = 0; i < r1; i += 1) {
      for (let j = 0; j < c2; j += 1) {
        let sum = 0;
        for (let k = 0; k < c1; k += 1) {
          sum += (M1[i * c1 + k] ?? 0) * (M2[k * c2 + j] ?? 0);
        }
        out[i * c2 + j] = sum;
      }
    }
    return out;
  };

  const BK = matMul(B, n, m, Kdata, n);
  const LC = matMul(Ldata, n, p, C, n);
  const LD = matMul(Ldata, n, p, D, m);
  const BminusLD = B.map((val, idx) => val - (LD[idx] ?? 0));
  const BLDK = matMul(BminusLD, n, m, Kdata, n);

  for (let i = 0; i < n; i += 1) {
    for (let j = 0; j < n; j += 1) {
      const idx = i * n + j;
      // Top-left: A
      Aaug[i * n2 + j] = A[idx] ?? 0;
      // Top-right: -s * B * K
      Aaug[i * n2 + (n + j)] = -s * (BK[idx] ?? 0);
      // Bottom-left: L * C
      Aaug[(n + i) * n2 + j] = LC[idx] ?? 0;
      // Bottom-right: A - L * C - s * (B - L * D) * K
      Aaug[(n + i) * n2 + (n + j)] = (A[idx] ?? 0) - (LC[idx] ?? 0) - s * (BLDK[idx] ?? 0);
    }
  }

  const eye2n = new Array<number>(n2 * n2).fill(0);
  for (let i = 0; i < n2; i += 1) eye2n[i * n2 + i] = 1;

  return {
    schema_version: "1.0.0",
    id: `${plant.id}-obs-cl`,
    revision: plant.revision,
    kind: "StateSpace",
    dt: plant.dt,
    state_names: [
      ...plant.state_names,
      ...plant.state_names.map((sn) => `${sn}_hat`),
    ],
    input_names: plant.input_names,
    output_names: [
      ...plant.state_names,
      ...plant.state_names.map((sn) => `${sn}_hat`),
    ],
    matrices: {
      A: makeFloat64Tensor([n2, n2], Aaug),
      B: makeFloat64Tensor([n2, m], new Array<number>(n2 * m).fill(0)),
      C: makeFloat64Tensor([n2, n2], eye2n),
      D: makeFloat64Tensor([n2, m], new Array<number>(n2 * m).fill(0)),
    },
    units: {
      time: plant.units.time,
      states: new Array<string>(n2).fill(""),
      inputs: plant.units.inputs,
      outputs: new Array<string>(n2).fill(""),
    },
    provenance: { source: "observer_augmented_closed_loop" },
  };
}

function renderMatrixGridBlockHtml(
  matrixName: "A" | "B" | "C" | "D" | "Q" | "R" | "x0",
  title: string,
  rows: number,
  cols: number,
  data: number[],
): string {
  const cells: string[] = [];
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      const idx = r * cols + c;
      const val = Number.isFinite(data[idx]) ? data[idx] : 0;
      cells.push(
        `<input type="text" inputmode="decimal" data-decimal step="any" class="lqr-matrix-cell" data-matrix="${matrixName}" data-row="${r}" data-col="${c}" value="${escapeHtml(decimalInputText(String(val)))}" aria-label="${escapeHtml(matrixName)}[${r}][${c}]" />`,
      );
    }
  }
  return [
    `<div class="lqr-matrix-block" data-matrix-block="${matrixName}">`,
    `<h5>${escapeHtml(title)} (${rows}×${cols})</h5>`,
    `<div class="lqr-matrix-grid" style="grid-template-columns: repeat(${cols}, minmax(56px, 1fr));">${cells.join("")}</div>`,
    `</div>`,
  ].join("");
}

export function renderStatespaceJsonModalHtml(): string {
  return [
    `<section id="lqr-json-modal" class="modal-dialog lqr-json-modal" role="dialog" aria-modal="true" aria-labelledby="lqr-json-modal-title" hidden>`,
    `<div class="modal-header">`,
    `<h2 id="lqr-json-modal-title">Importar / Editar Planta &amp; Pesos via JSON</h2>`,
    `<button type="button" id="lqr-json-modal-close" class="touch-control btn-secondary btn-small" data-action="close-lqr-json-modal">Fechar</button>`,
    `</div>`,
    `<div id="lqr-json-modal-error" class="field-error" role="alert" hidden></div>`,
    `<div class="tool-field">`,
    `<label for="lqr-modal-plant-json">Planta StateSpace (JSON)</label>`,
    `<textarea id="lqr-modal-plant-json" class="touch-control" rows="4" aria-label="Planta StateSpace JSON no modal"></textarea>`,
    `<p class="json-format-hint">Formato simplificado ou canônico: <code>{"A": [[0,1],[0,0]], "B": [[0],[1]], "C": [[1,0]], "D": [[0]], "dt": null}</code></p>`,
    `<div class="panel-actions"><button type="button" id="btn-lqr-modal-apply-plant" class="touch-control btn-primary btn-small" data-action="lqr-modal-apply-plant">Aplicar Planta JSON</button></div>`,
    `</div>`,
    `<div class="tool-field">`,
    `<label for="lqr-modal-weights-json">Pesos LQR Q / R / x0 (JSON)</label>`,
    `<textarea id="lqr-modal-weights-json" class="touch-control" rows="3" aria-label="Pesos Q R x0 JSON no modal"></textarea>`,
    `<p class="json-format-hint">Formato esperado: <code>{"Q": [[4,0],[0,5]], "R": [[1]], "x0": [1,0]}</code></p>`,
    `<div class="panel-actions"><button type="button" id="btn-lqr-modal-apply-weights" class="touch-control btn-primary btn-small" data-action="lqr-modal-apply-weights">Aplicar Pesos JSON</button></div>`,
    `</div>`,
    `</section>`,
  ].join("\n");
}

export function renderStatespaceViewHtml(initialDims: { n: number; m: number; p: number }): string {
  const presetOptionsHtml = Object.values(LQR_PRESETS)
    .map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.label)}</option>`)
    .join("");

  return [
    `<section id="statespace-workspace-panel" class="ss-workbench-stack" aria-label="Espaço de Estados / LQR (Aba 3)">`,
    `<div id="ss-workspace-plant-bar" class="subcard ss-workspace-plant-bar" role="region" aria-label="Planta ativa do Workspace">`,
    `<div id="ss-workspace-plant-summary" class="ss-workspace-plant-summary"></div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-ss-edit-plant-workspace" class="touch-control btn-secondary btn-small" data-action="ss-edit-plant-workspace">Editar Planta no Workspace…</button>`,
    `<button type="button" id="btn-ss-new-plant-workspace" class="touch-control btn-primary btn-small" data-action="ss-new-plant-workspace">+ Nova Planta</button>`,
    `</div>`,
    `</div>`,
    `<div id="lqr-kpi-cards" class="lqr-kpi-cards" role="region" aria-label="Indicadores LQR"></div>`,
    `<div id="lqr-pbh-badges" class="lqr-pbh-badges" role="region" aria-label="Diagnóstico estrutural PBH e método Riccati"></div>`,
    `<div class="ss-top-controls-grid">`,
    `<div class="lqr-interactive-bar lqr-action-card subcard">`,
    `<div class="lqr-status-row"><p>Status: <strong id="lqr-status-text"></strong></p></div>`,
    `<div id="lqr-q-slider" class="touch-control lqr-slider" data-action="lqr-slider"></div>`,
    `<div class="tool-field">`,
    `<label for="lqr-feedback-sign">Convenção de realimentação</label>`,
    `<select id="lqr-feedback-sign" class="touch-control" data-action="feedback-sign">`,
    `<option value="negative">Negativa: u = u_ff - Kx (A - BK)</option>`,
    `<option value="positive">Positiva: u = u_ff + Kx (A + BK)</option>`,
    `</select>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" class="touch-control btn-primary" data-action="commit-lqr">Calcular LQR Autoritativo</button>`,
    `<button type="button" class="touch-control btn-secondary" data-action="analyze-open-loop">Analisar Malha Aberta (PBH)</button>`,
    `<button type="button" id="btn-lqr-cancel" class="touch-control btn-danger btn-danger-outline" data-action="cancel-lqr">Cancelar</button>`,
    `<button type="button" class="touch-control btn-secondary" data-action="undo-lqr">Desfazer</button>`,
    `<button type="button" id="btn-reset-worker" class="touch-control btn-secondary btn-subtle" data-action="reset-worker">Reiniciar Worker</button>`,
    `<button type="button" id="btn-save-experiment" class="touch-control btn-secondary" data-action="save-experiment">Salvar no Comparador</button>`,
    `</div>`,
    `</div>`,
    `<section class="lqr-export-card subcard" aria-label="Exportações e Persistência de Projeto">`,
    `<h4>Exportações &amp; Persistência de Projeto</h4>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-export-pvm" class="touch-control btn-secondary" data-action="export-pvm">Exportar .pvm</button>`,
    `<label for="ctrlab-file-input" class="compact-label">Abrir .ctrlab</label><input id="ctrlab-file-input" type="file" accept=".ctrlab,application/zip" class="touch-control" aria-label="Abrir projeto .ctrlab" />`,
    `<button type="button" id="btn-export-ctrlab" class="touch-control btn-secondary" data-action="export-ctrlab">Exportar .ctrlab</button>`,
    `<button type="button" id="btn-export-gains" class="touch-control btn-secondary" data-action="export-gains">Exportar Ganhos JSON</button>`,
    `<button type="button" id="btn-export-csv" class="touch-control btn-secondary" data-action="export-csv">Exportar CSV</button>`,
    `<button type="button" id="btn-build-report" class="touch-control btn-secondary" data-action="build-report">Relatório Científico (R-27)</button>`,
    `</div>`,
    `<details id="pvm-export-options"><summary>Configuração da simulação PathView</summary>`,
    `<div class="tool-field"><label for="pvm-controller-kind">Controlador exportado</label>`,
    `<select id="pvm-controller-kind" class="touch-control"><option value="lqr">LQR confirmado</option><option value="dynamic">Controlador dinâmico (JSON)</option></select></div>`,
    `<div class="tool-field"><label for="pvm-dynamic-controller-json">DynamicController canônico</label>`,
    `<textarea id="pvm-dynamic-controller-json" rows="12" disabled aria-describedby="pvm-controller-help"></textarea>`,
    `<p id="pvm-controller-help">Dimensões e boa-postura do controlador dinâmico são verificadas pelo motor Python antes do download. O estado inicial próprio deve constar de initial_state no JSON.</p></div>`,
    `<label for="pvm-saturation-enabled" class="checkbox-touch-label"><input id="pvm-saturation-enabled" type="checkbox" /> Saturação do atuador após o controlador</label>`,
    `<div class="tool-field"><label for="pvm-u-min">Limite inferior u_min (número ou vetor JSON)</label><input id="pvm-u-min" type="text" value="-1" disabled /></div>`,
    `<div class="tool-field"><label for="pvm-u-max">Limite superior u_max (número ou vetor JSON)</label><input id="pvm-u-max" type="text" value="1" disabled /></div>`,
    `</details>`,
    `</section>`,
    `</div>`,
    `<div class="ss-editors-grid">`,
    `<section id="lqr-matrix-editor" class="lqr-matrix-editor subcard" aria-label="Editor Matricial Interativo LQR">`,
    `<div class="lqr-matrix-editor-header">`,
    `<h3>Parâmetros de Projeto LQR (Pesos Q, R, x0) &amp; Matrizes da Planta</h3>`,
    `<button type="button" id="btn-open-lqr-json-modal" class="touch-control btn-secondary btn-small" data-action="open-lqr-json-modal">JSON…</button>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<label for="lqr-preset-select">Preset clássico:</label>`,
    `<select id="lqr-preset-select" class="touch-control" aria-label="Preset clássico StateSpace">${presetOptionsHtml}</select>`,
    `<button type="button" id="btn-lqr-apply-preset" class="touch-control btn-secondary" data-action="lqr-apply-preset">Aplicar Preset</button>`,
    `</div>`,
    `<div class="lqr-matrix-dims">`,
    `<div class="tool-field"><label for="lqr-dim-n">Estados n (1–6)</label><input id="lqr-dim-n" type="number" min="1" max="6" step="1" class="touch-control" value="${initialDims.n}" aria-label="Dimensão n de estados" /></div>`,
    `<div class="tool-field"><label for="lqr-dim-m">Entradas m (1–4)</label><input id="lqr-dim-m" type="number" min="1" max="4" step="1" class="touch-control" value="${initialDims.m}" aria-label="Dimensão m de entradas" /></div>`,
    `<div class="tool-field"><label for="lqr-dim-p">Saídas p (1–4)</label><input id="lqr-dim-p" type="number" min="1" max="4" step="1" class="touch-control" value="${initialDims.p}" aria-label="Dimensão p de saídas" /></div>`,
    `<div class="tool-field"><label for="lqr-dim-dt">dt (vazio = contínuo)</label><input id="lqr-dim-dt" type="text" inputmode="decimal" data-decimal min="0" step="any" placeholder="contínuo" class="touch-control" aria-label="Passo de amostragem dt" /></div>`,
    `</div>`,
    `<div class="lqr-matrix-filter-bar" role="group" aria-label="Filtro do editor matricial">`,
    `<button type="button" id="btn-lqr-filter-all" class="touch-control btn-primary btn-small" data-matrix-filter="all" aria-pressed="true">Todas</button>`,
    `<button type="button" id="btn-lqr-filter-plant" class="touch-control btn-secondary btn-small" data-matrix-filter="plant" aria-pressed="false">Planta (A,B,C,D)</button>`,
    `<button type="button" id="btn-lqr-filter-weights" class="touch-control btn-secondary btn-small" data-matrix-filter="weights" aria-pressed="false">Pesos (Q,R,x0)</button>`,
    `</div>`,
    `<div id="lqr-matrix-grids" class="lqr-matrix-grids"></div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-lqr-apply-matrices" class="touch-control btn-primary" data-action="lqr-apply-matrices">Aplicar Matrizes ao Workspace</button>`,
    `</div>`,
    `</section>`,
    `<section id="lqr-observer-lqg-card" class="subcard lqr-observer-card" aria-label="Observador de Estados, Kalman e Controle LQG">`,
    `<div class="lqr-matrix-editor-header">`,
    `<h3>Observador de Estados, Filtro de Kalman &amp; Controle LQG (u = -K x̂)</h3>`,
    `</div>`,
    `<div class="tool-field">`,
    `<label for="obs-mode-select">Modo de síntese do observador</label>`,
    `<select id="obs-mode-select" class="touch-control" aria-label="Modo de síntese do observador">`,
    `<option value="kalman_lqg">Filtro de Kalman + LQG (u = -K x̂)</option>`,
    `<option value="luenberger">Observador de Luenberger (Alocação de Polos)</option>`,
    `</select>`,
    `</div>`,
    `<div id="obs-kalman-fields" class="lqr-matrix-dims">`,
    `<div class="tool-field">`,
    `<label for="obs-qn-scale">Escala Qn (Ruído de Processo)</label>`,
    `<input id="obs-qn-scale" type="text" inputmode="decimal" data-decimal min="0" step="any" value="0,1" class="touch-control" aria-label="Escala Qn (Ruído de Processo)" />`,
    `</div>`,
    `<div class="tool-field">`,
    `<label for="obs-rn-scale">Escala Rn (Ruído de Medição)</label>`,
    `<input id="obs-rn-scale" type="text" inputmode="decimal" data-decimal min="0" step="any" value="0,05" class="touch-control" aria-label="Escala Rn (Ruído de Medição)" />`,
    `</div>`,
    `</div>`,
    `<div id="obs-luenberger-fields" class="tool-field" hidden>`,
    `<label for="obs-poles-input">Polos desejados de (A - LC), ex: -4; -5 ou -3+2j; -3-2j</label>`,
    `<input id="obs-poles-input" type="text" value="-4; -5" class="touch-control" aria-label="Polos desejados de (A - LC)" />`,
    `</div>`,
    `<div class="lqr-matrix-dims">`,
    `<div class="tool-field">`,
    `<label for="obs-xhat0-input">Estado inicial estimado x̂(0) (compare com x0 para ver convergência de x̂ → x)</label>`,
    `<input id="obs-xhat0-input" type="text" value="0, 0" class="touch-control" aria-label="Estado inicial estimado x̂(0)" />`,
    `</div>`,
    `<div class="tool-field">`,
    `<label for="obs-t-final">Tempo de simulação (s)</label>`,
    `<input id="obs-t-final" type="text" inputmode="decimal" data-decimal min="0.1" step="any" value="6" class="touch-control" aria-label="Tempo de simulação (s)" />`,
    `</div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-obs-synthesize" class="touch-control btn-primary" data-action="obs-synthesize">Sintetizar Observador / LQG (u = -K x̂)</button>`,
    `<button type="button" id="btn-obs-simulate" class="touch-control btn-secondary" data-action="obs-simulate" disabled aria-disabled="true">Simular x(t) vs x̂(t)</button>`,
    `<button type="button" id="btn-obs-register-ctrl" class="touch-control btn-secondary" data-action="obs-register-ctrl" disabled aria-disabled="true">Registrar Controlador LQG no Workspace</button>`,
    `</div>`,
    `<div id="obs-results-summary" class="obs-results-summary" role="region" aria-label="Resultados do Observador e LQG"></div>`,
    `</section>`,
    `</div>`,
    renderStatespacePhase15PanelsHtml(),
    `<div id="lqr-json-advanced" class="lqr-json-advanced subcard">`,
    `<h4>Entrada Avançada via JSON</h4>`,
    `<div class="tool-field">`,
    `<label for="lqr-plant-json">Planta StateSpace (JSON)</label>`,
    `<input id="lqr-plant-json" class="touch-control" type="text" data-field="plant-json" aria-label="Planta StateSpace JSON" />`,
    `<button type="button" id="btn-apply-plant" class="touch-control btn-secondary" data-action="apply-plant">Aplicar Planta</button>`,
    `<p class="json-format-hint">Formato esperado: <code>{"A": [[0,1],[0,0]], "B": [[0],[1]], "C": [[1,0]], "D": [[0]], "dt": null}</code></p>`,
    `</div>`,
    `<div class="tool-field">`,
    `<label for="lqr-weights-json">Pesos Q / R / x0 (JSON)</label>`,
    `<input id="lqr-weights-json" class="touch-control" type="text" data-field="weights-json" aria-label="Pesos Q R x0 JSON" />`,
    `<button type="button" id="btn-apply-weights" class="touch-control btn-secondary" data-action="apply-weights">Aplicar Pesos</button>`,
    `<p class="json-format-hint">Formato esperado: <code>{"Q": [[4,0],[0,5]], "R": [[1]], "x0": [1,0]}</code></p>`,
    `</div>`,
    `</div>`,
    `<div id="lqr-k-display"></div>`,
    `<div id="lqr-diagnostics-panel" class="diagnostics-panel"></div>`,
    `</section>`,
  ].join("\n");
}

export class StatespaceView {
  private readonly shell: ControlLabShell;
  private readonly container: HTMLElement;
  private readonly onOpenExportModal: (
    payload: StatespaceExportModalRequest,
    trigger: HTMLElement | null,
  ) => void;
  private readonly onOpenEditPlantModal?: (refKey?: string) => void;
  private readonly onOpenNewPlantModal?: () => void;

  private readonly panelEl: HTMLElement | null;
  private readonly workspacePlantSummaryEl: HTMLElement | null;
  private readonly kpiCardsEl: HTMLElement | null;
  private readonly pbhBadgesEl: HTMLElement | null;
  private readonly interactiveBarEl: HTMLElement | null;
  private readonly statusTextEl: HTMLElement | null;
  private readonly sliderEl: HTMLElement | null;
  private readonly feedbackSelectEl: HTMLSelectElement | null;

  private readonly matrixEditorEl: HTMLElement | null;
  private readonly presetSelectEl: HTMLSelectElement | null;
  private readonly dimNEl: HTMLInputElement | null;
  private readonly dimMEl: HTMLInputElement | null;
  private readonly dimPEl: HTMLInputElement | null;
  private readonly dimDtEl: HTMLInputElement | null;
  private readonly matrixGridsEl: HTMLElement | null;

  private readonly filterAllBtnEl: HTMLElement | null;
  private readonly filterPlantBtnEl: HTMLElement | null;
  private readonly filterWeightsBtnEl: HTMLElement | null;

  private readonly jsonAdvancedEl: HTMLElement | null;
  private readonly plantJsonInputEl: HTMLInputElement | null;
  private readonly weightsJsonInputEl: HTMLInputElement | null;

  private readonly jsonModalEl: HTMLElement | null;
  private readonly jsonModalErrEl: HTMLElement | null;
  private readonly jsonModalPlantEl: HTMLTextAreaElement | null;
  private readonly jsonModalWeightsEl: HTMLTextAreaElement | null;
  private readonly jsonModalCloseBtnEl: HTMLElement | null;

  private readonly pvmExportOptionsEl: HTMLElement | null;
  private readonly pvmKindEl: HTMLSelectElement | null;
  private readonly pvmDynamicEl: HTMLTextAreaElement | null;
  private readonly pvmSaturationEl: HTMLInputElement | null;
  private readonly pvmMinEl: HTMLInputElement | null;
  private readonly pvmMaxEl: HTMLInputElement | null;

  private readonly kDisplaySlotEl: HTMLElement | null;
  private readonly diagnosticsPanelEl: HTMLElement | null;
  private readonly exportButtons: HTMLButtonElement[];

  private readonly observerCardEl: HTMLElement | null;
  private readonly obsModeSelectEl: HTMLSelectElement | null;
  private readonly obsKalmanFieldsEl: HTMLElement | null;
  private readonly obsLuenbergerFieldsEl: HTMLElement | null;
  private readonly obsQnScaleEl: HTMLInputElement | null;
  private readonly obsRnScaleEl: HTMLInputElement | null;
  private readonly obsPolesInputEl: HTMLInputElement | null;
  private readonly obsXhat0InputEl: HTMLInputElement | null;
  private readonly obsTFinalEl: HTMLInputElement | null;
  private readonly obsSynthBtnEl: HTMLButtonElement | null;
  private readonly obsSimBtnEl: HTMLButtonElement | null;
  private readonly obsRegisterCtrlBtnEl: HTMLButtonElement | null;
  private readonly obsResultsSummaryEl: HTMLElement | null;
  private readonly obsSimChartCardEl: HTMLElement | null;
  private readonly obsSimChartSlotEl: HTMLElement | null;
  private readonly obsSimTableDetailsEl: HTMLElement | null;
  private readonly obsSimTableSlotEl: HTMLElement | null;

  private dragStartQScale = 1.0;
  private lastSyncedLqrEditorKey = "";
  private renderedPvmExportRevision = -1;
  private matrixFilterMode: MatrixFilterMode = "all";
  private editorDims: { n: number; m: number; p: number };
  private lastPbhAnalysis: {
    modelRevision: number;
    controllable?: boolean;
    stabilizable?: boolean;
    observable?: boolean;
    detectable?: boolean;
  } | null = null;
  private lastObserverSynthesis: {
    mode: ObserverMode;
    modelRevision: number;
    L: RealTensor;
    K: RealTensor | null;
    regulatorPoles: ComplexVectorPair | null;
    observerPoles: ComplexVectorPair | null;
    closedLoopPoles: ComplexVectorPair | null;
    controller: Record<string, unknown> | null;
    closedLoopPlant: CanonicalStateSpaceModel | null;
    provenance: Provenance | null;
  } | null = null;
  private lastObserverSimChart: TimeResponseChartModel | null = null;

  // Phase 15 Tab 3 DOM refs
  private readonly advSynthPanelEl: HTMLElement | null;
  private readonly ppPolesInputEl: HTMLInputElement | null;
  private readonly ppDesignBtnEl: HTMLButtonElement | null;
  private readonly ppResultEl: HTMLElement | null;

  private readonly lqiQDiagInputEl: HTMLInputElement | null;
  private readonly lqiRDiagInputEl: HTMLInputElement | null;
  private readonly lqiDesignBtnEl: HTMLButtonElement | null;
  private readonly lqiResultEl: HTMLElement | null;

  private readonly kalmanQnDiagInputEl: HTMLInputElement | null;
  private readonly kalmanRnDiagInputEl: HTMLInputElement | null;
  private readonly kalmanDesignBtnEl: HTMLButtonElement | null;
  private readonly kalmanResultEl: HTMLElement | null;

  private readonly zohPanelEl: HTMLElement | null;
  private readonly zohDtInputEl: HTMLInputElement | null;
  private readonly zohBtnEl: HTMLButtonElement | null;
  private readonly zohResultEl: HTMLElement | null;

  private readonly structuralPanelEl: HTMLElement | null;
  private readonly checkPbhBtnEl: HTMLButtonElement | null;
  private readonly pbhResultEl: HTMLElement | null;
  private readonly computeGramiansBtnEl: HTMLButtonElement | null;
  private readonly gramiansResultEl: HTMLElement | null;

  private readonly matrixEqPanelEl: HTMLElement | null;
  private readonly eqTypeSelectEl: HTMLSelectElement | null;
  private readonly eqFieldAEl: HTMLElement | null;
  private readonly eqFieldBEl: HTMLElement | null;
  private readonly eqFieldQEl: HTMLElement | null;
  private readonly eqFieldREl: HTMLElement | null;
  private readonly eqFieldCEl: HTMLElement | null;
  private readonly eqATextareaEl: HTMLTextAreaElement | null;
  private readonly eqBTextareaEl: HTMLTextAreaElement | null;
  private readonly eqQTextareaEl: HTMLTextAreaElement | null;
  private readonly eqRTextareaEl: HTMLTextAreaElement | null;
  private readonly eqCTextareaEl: HTMLTextAreaElement | null;
  private readonly eqSolveBtnEl: HTMLButtonElement | null;
  private readonly eqResultEl: HTMLElement | null;

  // Phase 15 Tab 3 state
  private lastPolePlacementController: Record<string, unknown> | null = null;
  private lastLqiController: Record<string, unknown> | null = null;
  private lastKalmanObserverObject: Record<string, unknown> | null = null;
  private lastZohDiscretePlant: CanonicalStateSpaceModel | null = null;
  private lastSyncedPhase15DimsKey = "";

  constructor(options: StatespaceViewOptions) {
    this.shell = options.shell;
    this.container = options.container;
    this.onOpenExportModal = options.onOpenExportModal;
    this.onOpenEditPlantModal = options.onOpenEditPlantModal;
    this.onOpenNewPlantModal = options.onOpenNewPlantModal;

    const lqr = this.shell.getLqrWorkspace();
    const plant = lqr.getPlant();
    this.editorDims = {
      n: plant.matrices.A.shape[0],
      m: plant.matrices.B.shape[1],
      p: plant.matrices.C.shape[0],
    };

    this.panelEl = this.container.querySelector<HTMLElement>("#statespace-workspace-panel");
    this.workspacePlantSummaryEl = this.container.querySelector<HTMLElement>("#ss-workspace-plant-summary");
    this.kpiCardsEl = this.container.querySelector<HTMLElement>("#lqr-kpi-cards");
    this.pbhBadgesEl = this.container.querySelector<HTMLElement>("#lqr-pbh-badges");
    this.interactiveBarEl = this.container.querySelector<HTMLElement>(".lqr-interactive-bar");
    this.statusTextEl = this.container.querySelector<HTMLElement>("#lqr-status-text");
    this.sliderEl = this.container.querySelector<HTMLElement>("#lqr-q-slider");
    this.feedbackSelectEl = this.container.querySelector<HTMLSelectElement>("#lqr-feedback-sign");

    this.matrixEditorEl = this.container.querySelector<HTMLElement>("#lqr-matrix-editor");
    this.presetSelectEl = this.container.querySelector<HTMLSelectElement>("#lqr-preset-select");
    this.dimNEl = this.container.querySelector<HTMLInputElement>("#lqr-dim-n");
    this.dimMEl = this.container.querySelector<HTMLInputElement>("#lqr-dim-m");
    this.dimPEl = this.container.querySelector<HTMLInputElement>("#lqr-dim-p");
    this.dimDtEl = this.container.querySelector<HTMLInputElement>("#lqr-dim-dt");
    this.matrixGridsEl = this.container.querySelector<HTMLElement>("#lqr-matrix-grids");

    this.filterAllBtnEl = this.container.querySelector<HTMLElement>("#btn-lqr-filter-all");
    this.filterPlantBtnEl = this.container.querySelector<HTMLElement>("#btn-lqr-filter-plant");
    this.filterWeightsBtnEl = this.container.querySelector<HTMLElement>("#btn-lqr-filter-weights");

    this.jsonAdvancedEl = this.container.querySelector<HTMLElement>("#lqr-json-advanced");
    this.plantJsonInputEl = this.container.querySelector<HTMLInputElement>("#lqr-plant-json");
    this.weightsJsonInputEl = this.container.querySelector<HTMLInputElement>("#lqr-weights-json");

    this.jsonModalEl = this.container.querySelector<HTMLElement>("#lqr-json-modal");
    this.jsonModalErrEl = this.container.querySelector<HTMLElement>("#lqr-json-modal-error");
    this.jsonModalPlantEl = this.container.querySelector<HTMLTextAreaElement>("#lqr-modal-plant-json");
    this.jsonModalWeightsEl = this.container.querySelector<HTMLTextAreaElement>("#lqr-modal-weights-json");
    this.jsonModalCloseBtnEl = this.container.querySelector<HTMLElement>("#lqr-json-modal-close");

    this.pvmExportOptionsEl = this.container.querySelector<HTMLElement>("#pvm-export-options");
    this.pvmKindEl = this.container.querySelector<HTMLSelectElement>("#pvm-controller-kind");
    this.pvmDynamicEl = this.container.querySelector<HTMLTextAreaElement>("#pvm-dynamic-controller-json");
    this.pvmSaturationEl = this.container.querySelector<HTMLInputElement>("#pvm-saturation-enabled");
    this.pvmMinEl = this.container.querySelector<HTMLInputElement>("#pvm-u-min");
    this.pvmMaxEl = this.container.querySelector<HTMLInputElement>("#pvm-u-max");
    if (this.pvmDynamicEl) {
      this.pvmDynamicEl.value = JSON.stringify(DEFAULT_DYNAMIC_EXPORT_CONTROLLER, null, 2);
    }

    this.kDisplaySlotEl = this.container.querySelector<HTMLElement>("#lqr-k-display");
    this.diagnosticsPanelEl = this.container.querySelector<HTMLElement>("#lqr-diagnostics-panel");

    this.observerCardEl = this.container.querySelector<HTMLElement>("#lqr-observer-lqg-card");
    this.obsModeSelectEl = this.container.querySelector<HTMLSelectElement>("#obs-mode-select");
    this.obsKalmanFieldsEl = this.container.querySelector<HTMLElement>("#obs-kalman-fields");
    this.obsLuenbergerFieldsEl = this.container.querySelector<HTMLElement>("#obs-luenberger-fields");
    this.obsQnScaleEl = this.container.querySelector<HTMLInputElement>("#obs-qn-scale");
    this.obsRnScaleEl = this.container.querySelector<HTMLInputElement>("#obs-rn-scale");
    this.obsPolesInputEl = this.container.querySelector<HTMLInputElement>("#obs-poles-input");
    this.obsXhat0InputEl = this.container.querySelector<HTMLInputElement>("#obs-xhat0-input");
    this.obsTFinalEl = this.container.querySelector<HTMLInputElement>("#obs-t-final");
    this.obsSynthBtnEl = this.container.querySelector<HTMLButtonElement>("#btn-obs-synthesize");
    this.obsSimBtnEl = this.container.querySelector<HTMLButtonElement>("#btn-obs-simulate");
    this.obsRegisterCtrlBtnEl = this.container.querySelector<HTMLButtonElement>("#btn-obs-register-ctrl");
    this.obsResultsSummaryEl = this.container.querySelector<HTMLElement>("#obs-results-summary");
    this.obsSimChartCardEl = this.container.querySelector<HTMLElement>("#obs-sim-chart-card");
    this.obsSimChartSlotEl = this.container.querySelector<HTMLElement>("#obs-sim-chart-slot");
    this.obsSimTableDetailsEl = this.container.querySelector<HTMLElement>("#obs-sim-table-details");
    this.obsSimTableSlotEl = this.container.querySelector<HTMLElement>("#obs-sim-table-slot");

    this.exportButtons = [
      this.container.querySelector<HTMLButtonElement>("#btn-save-experiment"),
      this.container.querySelector<HTMLButtonElement>("#btn-export-ctrlab"),
      this.container.querySelector<HTMLButtonElement>("#btn-export-gains"),
      this.container.querySelector<HTMLButtonElement>("#btn-export-csv"),
      this.container.querySelector<HTMLButtonElement>("#btn-build-report"),
    ].filter((b): b is HTMLButtonElement => b !== null);

    // Phase 15 Tab 3 DOM refs
    this.advSynthPanelEl = this.container.querySelector<HTMLElement>("#ss-advanced-synthesis-panel");
    this.ppPolesInputEl = this.container.querySelector<HTMLInputElement>("#ss-pp-poles");
    this.ppDesignBtnEl = this.container.querySelector<HTMLButtonElement>("#btn-ss-design-pole-placement");
    this.ppResultEl = this.container.querySelector<HTMLElement>("#ss-pp-result");

    this.lqiQDiagInputEl = this.container.querySelector<HTMLInputElement>("#ss-lqi-q-diag");
    this.lqiRDiagInputEl = this.container.querySelector<HTMLInputElement>("#ss-lqi-r-diag");
    this.lqiDesignBtnEl = this.container.querySelector<HTMLButtonElement>("#btn-ss-design-lqi");
    this.lqiResultEl = this.container.querySelector<HTMLElement>("#ss-lqi-result");

    this.kalmanQnDiagInputEl = this.container.querySelector<HTMLInputElement>("#ss-kalman-qn-diag");
    this.kalmanRnDiagInputEl = this.container.querySelector<HTMLInputElement>("#ss-kalman-rn-diag");
    this.kalmanDesignBtnEl = this.container.querySelector<HTMLButtonElement>("#btn-ss-design-kalman");
    this.kalmanResultEl = this.container.querySelector<HTMLElement>("#ss-kalman-result");

    this.zohPanelEl = this.container.querySelector<HTMLElement>("#ss-zoh-panel");
    this.zohDtInputEl = this.container.querySelector<HTMLInputElement>("#ss-zoh-dt");
    this.zohBtnEl = this.container.querySelector<HTMLButtonElement>("#btn-ss-discretize-zoh");
    this.zohResultEl = this.container.querySelector<HTMLElement>("#ss-zoh-result");

    this.structuralPanelEl = this.container.querySelector<HTMLElement>("#ss-structural-panel");
    this.checkPbhBtnEl = this.container.querySelector<HTMLButtonElement>("#btn-ss-check-pbh");
    this.pbhResultEl = this.container.querySelector<HTMLElement>("#ss-pbh-result");
    this.computeGramiansBtnEl = this.container.querySelector<HTMLButtonElement>("#btn-ss-compute-gramians");
    this.gramiansResultEl = this.container.querySelector<HTMLElement>("#ss-gramians-result");

    this.matrixEqPanelEl = this.container.querySelector<HTMLElement>("#ss-matrix-eq-panel");
    this.eqTypeSelectEl = this.container.querySelector<HTMLSelectElement>("#ss-eq-type");
    this.eqFieldAEl = this.container.querySelector<HTMLElement>("#ss-eq-field-a");
    this.eqFieldBEl = this.container.querySelector<HTMLElement>("#ss-eq-field-b");
    this.eqFieldQEl = this.container.querySelector<HTMLElement>("#ss-eq-field-q");
    this.eqFieldREl = this.container.querySelector<HTMLElement>("#ss-eq-field-r");
    this.eqFieldCEl = this.container.querySelector<HTMLElement>("#ss-eq-field-c");
    this.eqATextareaEl = this.container.querySelector<HTMLTextAreaElement>("#ss-eq-a");
    this.eqBTextareaEl = this.container.querySelector<HTMLTextAreaElement>("#ss-eq-b");
    this.eqQTextareaEl = this.container.querySelector<HTMLTextAreaElement>("#ss-eq-q");
    this.eqRTextareaEl = this.container.querySelector<HTMLTextAreaElement>("#ss-eq-r");
    this.eqCTextareaEl = this.container.querySelector<HTMLTextAreaElement>("#ss-eq-c");
    this.eqSolveBtnEl = this.container.querySelector<HTMLButtonElement>("#btn-ss-solve-matrix-eq");
    this.eqResultEl = this.container.querySelector<HTMLElement>("#ss-matrix-eq-result");

    this.bindEvents();
  }

  public getMatrixFilterMode(): MatrixFilterMode {
    return this.matrixFilterMode;
  }

  public setMatrixFilterMode(mode: MatrixFilterMode): void {
    this.matrixFilterMode = mode;
    this.applyMatrixFilterVisibility();
  }

  private applyMatrixFilterVisibility(): void {
    const plantSet = new Set(["A", "B", "C", "D"]);
    const weightsSet = new Set(["Q", "R", "x0"]);
    if (this.matrixGridsEl) {
      for (const block of Array.from(this.matrixGridsEl.querySelectorAll<HTMLElement>(".lqr-matrix-block"))) {
        const name = block.getAttribute("data-matrix-block") ?? "";
        const visible =
          this.matrixFilterMode === "all" ||
          (this.matrixFilterMode === "plant" && plantSet.has(name)) ||
          (this.matrixFilterMode === "weights" && weightsSet.has(name));
        setElHidden(block, !visible);
      }
    }
    const btns: Array<[HTMLElement | null, boolean]> = [
      [this.filterAllBtnEl, this.matrixFilterMode === "all"],
      [this.filterPlantBtnEl, this.matrixFilterMode === "plant"],
      [this.filterWeightsBtnEl, this.matrixFilterMode === "weights"],
    ];
    for (const [btn, active] of btns) {
      toggleElCssClass(btn, "btn-primary", active);
      toggleElCssClass(btn, "btn-secondary", !active);
      btn?.setAttribute("aria-pressed", active ? "true" : "false");
    }
  }

  private openJsonModal(trigger: HTMLElement | null): void {
    const lqr = this.shell.getLqrWorkspace();
    const plant = lqr.getPlant();
    const weights = lqr.getWeights();
    if (this.jsonModalPlantEl) {
      this.jsonModalPlantEl.value = JSON.stringify(plant, null, 2);
    }
    if (this.jsonModalWeightsEl) {
      this.jsonModalWeightsEl.value = JSON.stringify(
        { Q: weights.Q, R: weights.R, x0: weights.x0 },
        null,
        2,
      );
    }
    if (this.jsonModalErrEl) {
      this.jsonModalErrEl.textContent = "";
      setElHidden(this.jsonModalErrEl, true);
    }
    this.shell.openModal("modal-lqr-json", trigger ?? "btn-open-lqr-json-modal");
    setElHidden(this.jsonModalEl, false);
    this.jsonModalPlantEl?.focus();
  }

  private closeJsonModal(): void {
    if (this.shell.getOpenModalId() === "modal-lqr-json") {
      this.shell.closeModal("modal-lqr-json");
    }
    setElHidden(this.jsonModalEl, true);
  }

  private renderMatrixEditorGrids(
    dims: { n: number; m: number; p: number },
    values: {
      A: number[];
      B: number[];
      C: number[];
      D: number[];
      Q: number[];
      R: number[];
      x0: number[];
    },
  ): void {
    if (!this.matrixGridsEl) return;
    this.matrixGridsEl.innerHTML = [
      renderMatrixGridBlockHtml("A", "Matriz A", dims.n, dims.n, values.A),
      renderMatrixGridBlockHtml("B", "Matriz B", dims.n, dims.m, values.B),
      renderMatrixGridBlockHtml("C", "Matriz C", dims.p, dims.n, values.C),
      renderMatrixGridBlockHtml("D", "Matriz D", dims.p, dims.m, values.D),
      renderMatrixGridBlockHtml("Q", "Peso Q", dims.n, dims.n, values.Q),
      renderMatrixGridBlockHtml("R", "Peso R", dims.m, dims.m, values.R),
      renderMatrixGridBlockHtml("x0", "Estado x0", dims.n, 1, values.x0),
    ].join("");
    this.applyMatrixFilterVisibility();
  }

  private readMatrixFromEditor(
    matrixName: "A" | "B" | "C" | "D" | "Q" | "R" | "x0",
    rows: number,
    cols: number,
  ): number[] {
    const out: number[] = [];
    for (let r = 0; r < rows; r += 1) {
      for (let c = 0; c < cols; c += 1) {
        const cell = this.matrixGridsEl?.querySelector<HTMLInputElement>(
          `input[data-matrix="${matrixName}"][data-row="${r}"][data-col="${c}"]`,
        );
        const val = cell ? parseDecimalInput(cell.value) : 0;
        if (!Number.isFinite(val)) {
          throw new ControlLabBridgeError(
            "VALIDATION_ERROR",
            `Valor inválido em ${matrixName}[${r}][${c}].`,
          );
        }
        out.push(val);
      }
    }
    return out;
  }

  private syncLqrInputsFromWorkspace(): void {
    const lqr = this.shell.getLqrWorkspace();
    const doc = this.container.ownerDocument;
    const plant = lqr.getPlant();
    const weights = lqr.getWeights();
    const syncKey = JSON.stringify({
      rev: plant.revision,
      A: plant.matrices.A.data,
      B: plant.matrices.B.data,
      C: plant.matrices.C.data,
      D: plant.matrices.D.data,
      dt: plant.dt,
      Q: weights.Q.data,
      R: weights.R.data,
      x0: weights.x0.data,
    });
    if (syncKey === this.lastSyncedLqrEditorKey) return;
    this.lastSyncedLqrEditorKey = syncKey;
    this.editorDims = {
      n: plant.matrices.A.shape[0],
      m: plant.matrices.B.shape[1],
      p: plant.matrices.C.shape[0],
    };
    if (this.dimNEl && doc?.activeElement !== this.dimNEl) this.dimNEl.value = String(this.editorDims.n);
    if (this.dimMEl && doc?.activeElement !== this.dimMEl) this.dimMEl.value = String(this.editorDims.m);
    if (this.dimPEl && doc?.activeElement !== this.dimPEl) this.dimPEl.value = String(this.editorDims.p);
    if (this.dimDtEl && doc?.activeElement !== this.dimDtEl) {
      this.dimDtEl.value = plant.dt === null ? "" : decimalInputText(plant.dt);
    }
    this.renderMatrixEditorGrids(this.editorDims, {
      A: plant.matrices.A.data,
      B: plant.matrices.B.data,
      C: plant.matrices.C.data,
      D: plant.matrices.D.data,
      Q: weights.Q.data,
      R: weights.R.data,
      x0: weights.x0.data,
    });
    if (this.plantJsonInputEl && doc?.activeElement !== this.plantJsonInputEl) {
      this.plantJsonInputEl.value = JSON.stringify(plant);
    }
    if (this.weightsJsonInputEl && doc?.activeElement !== this.weightsJsonInputEl) {
      this.weightsJsonInputEl.value = JSON.stringify({
        Q: weights.Q,
        R: weights.R,
        x0: weights.x0,
      });
    }

    // Pre-populate Matrix Equation textareas from active plant & weights
    if (this.eqATextareaEl && doc?.activeElement !== this.eqATextareaEl) {
      this.eqATextareaEl.value = formatTensorAsJsonMatrix(plant.matrices.A);
    }
    if (this.eqBTextareaEl && doc?.activeElement !== this.eqBTextareaEl) {
      this.eqBTextareaEl.value = formatTensorAsJsonMatrix(plant.matrices.B);
    }
    if (this.eqQTextareaEl && doc?.activeElement !== this.eqQTextareaEl) {
      this.eqQTextareaEl.value = formatTensorAsJsonMatrix(weights.Q);
    }
    if (this.eqRTextareaEl && doc?.activeElement !== this.eqRTextareaEl) {
      this.eqRTextareaEl.value = formatTensorAsJsonMatrix(weights.R);
    }
    const dimsKey = `${this.editorDims.n}x${this.editorDims.m}x${this.editorDims.p}`;
    if (dimsKey !== this.lastSyncedPhase15DimsKey) {
      this.lastSyncedPhase15DimsKey = dimsKey;
      const { n, m, p } = this.editorDims;
      if (this.ppPolesInputEl && doc?.activeElement !== this.ppPolesInputEl) {
        this.ppPolesInputEl.value = Array.from({ length: n }, (_, i) => String(-(i + 2))).join("; ");
      }
      if (this.lqiQDiagInputEl && doc?.activeElement !== this.lqiQDiagInputEl) {
        this.lqiQDiagInputEl.value = Array.from({ length: n + p }, () => "1").join("; ");
      }
      if (this.lqiRDiagInputEl && doc?.activeElement !== this.lqiRDiagInputEl) {
        this.lqiRDiagInputEl.value = Array.from({ length: m }, () => "1").join("; ");
      }
      if (this.kalmanQnDiagInputEl && doc?.activeElement !== this.kalmanQnDiagInputEl) {
        this.kalmanQnDiagInputEl.value = Array.from({ length: n }, () => "0,1").join("; ");
      }
      if (this.kalmanRnDiagInputEl && doc?.activeElement !== this.kalmanRnDiagInputEl) {
        this.kalmanRnDiagInputEl.value = Array.from({ length: p }, () => "0,05").join("; ");
      }
      if (this.eqCTextareaEl && doc?.activeElement !== this.eqCTextareaEl) {
        const cMat = Array.from({ length: n }, (_, r) =>
          Array.from({ length: m }, (_, c) => (r === c ? 1 : 0)),
        );
        this.eqCTextareaEl.value = JSON.stringify(cMat);
      }
    }
  }

  private bindEvents(): void {
    const lqr = this.shell.getLqrWorkspace();

    if (this.sliderEl) {
      this.sliderEl.addEventListener("pointerdown", (ev: PointerEvent) => {
        this.dragStartQScale = lqr.getCurrentScaleFactors().qScale;
        try {
          this.sliderEl?.setPointerCapture?.(ev.pointerId);
        } catch {
          // Fallback quando mock DOM não implementa pointer capture
        }
        lqr.pointerDown("lqr-q-slider");
      });
      this.sliderEl.addEventListener("pointermove", (ev: PointerEvent) => {
        if (!lqr.getPreviewState().active || !this.sliderEl) return;
        const rect = this.sliderEl.getBoundingClientRect();
        const ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width)));
        const targetScale = 0.1 + ratio * (20 - 0.1);
        const relFactor = targetScale / Math.max(1e-6, this.dragStartQScale);
        lqr.pointerMove({ qScale: relFactor });
      });
      this.sliderEl.addEventListener("pointerup", (ev: PointerEvent) => {
        if (!lqr.getPreviewState().active) return;
        try {
          if (this.sliderEl?.hasPointerCapture?.(ev.pointerId)) {
            this.sliderEl.releasePointerCapture?.(ev.pointerId);
          }
        } catch {
          // ignore
        }
        void lqr.pointerUp();
      });
      this.sliderEl.addEventListener("pointercancel", () => {
        void lqr.cancelDrag();
      });
      this.sliderEl.addEventListener("blur", () => {
        lqr.handleBlur();
      });
      this.sliderEl.addEventListener("keydown", (ev: KeyboardEvent) => {
        const currentVal = lqr.getPreviewState().active
          ? Math.min(20, Math.max(0.1, this.dragStartQScale * lqr.getPreviewState().qScale))
          : lqr.getCurrentScaleFactors().qScale;
        const sliderCfg: AccessibleSliderConfig = {
          min: 0.1,
          max: 20,
          step: 0.1,
          value: currentVal,
          label: "Fator de escala Q (arraste para preview / solte para commit)",
        };
        void lqr.handleKeyboardSlider(ev.key, "q_scale", sliderCfg).then((r) => {
          if (r.handled) {
            ev.preventDefault();
          }
        });
      });
    }

    this.feedbackSelectEl?.addEventListener("change", () => {
      const val = this.feedbackSelectEl?.value === "positive" ? "positive" : "negative";
      lqr.updateWeights({ feedbackSign: val });
      void lqr.commitCurrentDesign();
    });

    this.filterAllBtnEl?.addEventListener("click", () => this.setMatrixFilterMode("all"));
    this.filterPlantBtnEl?.addEventListener("click", () => this.setMatrixFilterMode("plant"));
    this.filterWeightsBtnEl?.addEventListener("click", () => this.setMatrixFilterMode("weights"));

    this.container
      .querySelector<HTMLElement>('[data-action="ss-edit-plant-workspace"]')
      ?.addEventListener("click", () => {
        const plant = lqr.getPlant();
        this.onOpenEditPlantModal?.(
          encodeObjectRefKey({ id: plant.id, revision: plant.revision }),
        );
      });
    this.container
      .querySelector<HTMLElement>('[data-action="ss-new-plant-workspace"]')
      ?.addEventListener("click", () => {
        this.onOpenNewPlantModal?.();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="open-lqr-json-modal"]')
      ?.addEventListener("click", (ev) => {
        this.openJsonModal(ev.currentTarget as HTMLElement | null);
      });
    this.jsonModalCloseBtnEl?.addEventListener("click", () => {
      this.closeJsonModal();
    });
    this.jsonModalEl?.addEventListener("keydown", (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        this.closeJsonModal();
      }
    });

    this.container
      .querySelector<HTMLElement>('[data-action="lqr-modal-apply-plant"]')
      ?.addEventListener("click", () => {
        try {
          if (this.jsonModalErrEl) {
            this.jsonModalErrEl.textContent = "";
            setElHidden(this.jsonModalErrEl, true);
          }
          const raw = this.jsonModalPlantEl?.value?.trim() ?? "";
          if (raw.length > 0) {
            lqr.updatePlant(normalizePlantJsonInput(JSON.parse(raw), lqr.getPlant()));
          }
          this.closeJsonModal();
        } catch (err: unknown) {
          const msg = err instanceof Error ? err.message : String(err);
          if (this.jsonModalErrEl) {
            this.jsonModalErrEl.textContent = msg;
            setElHidden(this.jsonModalErrEl, false);
          }
          this.shell.presentError(err);
        }
      });

    this.container
      .querySelector<HTMLElement>('[data-action="lqr-modal-apply-weights"]')
      ?.addEventListener("click", () => {
        try {
          if (this.jsonModalErrEl) {
            this.jsonModalErrEl.textContent = "";
            setElHidden(this.jsonModalErrEl, true);
          }
          const raw = this.jsonModalWeightsEl?.value?.trim() ?? "";
          if (raw.length > 0) {
            lqr.updateWeights(normalizeWeightsJsonInput(JSON.parse(raw)));
          }
          this.closeJsonModal();
        } catch (err: unknown) {
          const msg = err instanceof Error ? err.message : String(err);
          if (this.jsonModalErrEl) {
            this.jsonModalErrEl.textContent = msg;
            setElHidden(this.jsonModalErrEl, false);
          }
          this.shell.presentError(err);
        }
      });

    this.container
      .querySelector<HTMLElement>('[data-action="lqr-apply-preset"]')
      ?.addEventListener("click", () => {
        try {
          const presetId = this.presetSelectEl?.value ?? "double_integrator";
          const preset = LQR_PRESETS[presetId];
          if (!preset) return;
          const basePlant = lqr.getPlant();
          const nextPlant: CanonicalStateSpaceModel = {
            schema_version: "1.0.0",
            id: `plant-${preset.id}`,
            revision: basePlant.revision + 1,
            kind: "StateSpace",
            dt: preset.dt,
            state_names: Array.from({ length: preset.n }, (_, i) => `x${i + 1}`),
            input_names: Array.from({ length: preset.m }, (_, i) => `u${i + 1}`),
            output_names: Array.from({ length: preset.p }, (_, i) => `y${i + 1}`),
            matrices: {
              A: makeFloat64Tensor([preset.n, preset.n], [...preset.A]),
              B: makeFloat64Tensor([preset.n, preset.m], [...preset.B]),
              C: makeFloat64Tensor([preset.p, preset.n], [...preset.C]),
              D: makeFloat64Tensor([preset.p, preset.m], [...preset.D]),
            },
            units: {
              time: "s",
              states: Array.from({ length: preset.n }, () => ""),
              inputs: Array.from({ length: preset.m }, () => ""),
              outputs: Array.from({ length: preset.p }, () => ""),
            },
            provenance: { source: `preset:${preset.id}` },
          };
          lqr.updatePlant(nextPlant);
          lqr.updateWeights({
            Q: makeFloat64Tensor([preset.n, preset.n], [...preset.Q]),
            R: makeFloat64Tensor([preset.m, preset.m], [...preset.R]),
            x0: makeFloat64Tensor([preset.n, 1], [...preset.x0]),
          });
        } catch (err: unknown) {
          this.shell.presentError(err);
        }
      });

    const handleDimChange = (): void => {
      const clampDim = (val: number, min: number, max: number, fallback: number): number =>
        Number.isInteger(val) ? Math.min(max, Math.max(min, val)) : fallback;
      const nextN = clampDim(parseDecimalInput(this.dimNEl?.value ?? this.editorDims.n), 1, 6, this.editorDims.n);
      const nextM = clampDim(parseDecimalInput(this.dimMEl?.value ?? this.editorDims.m), 1, 4, this.editorDims.m);
      const nextP = clampDim(parseDecimalInput(this.dimPEl?.value ?? this.editorDims.p), 1, 4, this.editorDims.p);
      const prevN = this.editorDims.n;
      const prevM = this.editorDims.m;
      const prevP = this.editorDims.p;
      const resize2D = (
        oldData: number[],
        oldR: number,
        oldC: number,
        newR: number,
        newC: number,
        diagDefault = 0,
      ): number[] => {
        const res = new Array<number>(newR * newC).fill(0);
        for (let r = 0; r < newR; r += 1) {
          for (let c = 0; c < newC; c += 1) {
            if (r < oldR && c < oldC) {
              res[r * newC + c] = oldData[r * oldC + c] ?? 0;
            } else if (r === c && diagDefault !== 0) {
              res[r * newC + c] = diagDefault;
            }
          }
        }
        return res;
      };
      let oldA: number[] = [];
      let oldB: number[] = [];
      let oldC: number[] = [];
      let oldD: number[] = [];
      let oldQ: number[] = [];
      let oldR: number[] = [];
      let oldX0: number[] = [];
      try {
        oldA = this.readMatrixFromEditor("A", prevN, prevN);
        oldB = this.readMatrixFromEditor("B", prevN, prevM);
        oldC = this.readMatrixFromEditor("C", prevP, prevN);
        oldD = this.readMatrixFromEditor("D", prevP, prevM);
        oldQ = this.readMatrixFromEditor("Q", prevN, prevN);
        oldR = this.readMatrixFromEditor("R", prevM, prevM);
        oldX0 = this.readMatrixFromEditor("x0", prevN, 1);
      } catch {
        const plant = lqr.getPlant();
        const weights = lqr.getWeights();
        oldA = plant.matrices.A.data;
        oldB = plant.matrices.B.data;
        oldC = plant.matrices.C.data;
        oldD = plant.matrices.D.data;
        oldQ = weights.Q.data;
        oldR = weights.R.data;
        oldX0 = weights.x0.data;
      }
      this.editorDims = { n: nextN, m: nextM, p: nextP };
      this.renderMatrixEditorGrids(this.editorDims, {
        A: resize2D(oldA, prevN, prevN, nextN, nextN),
        B: resize2D(oldB, prevN, prevM, nextN, nextM),
        C: resize2D(oldC, prevP, prevN, nextP, nextN),
        D: resize2D(oldD, prevP, prevM, nextP, nextM),
        Q: resize2D(oldQ, prevN, prevN, nextN, nextN, 1),
        R: resize2D(oldR, prevM, prevM, nextM, nextM, 1),
        x0: resize2D(oldX0, prevN, 1, nextN, 1),
      });
    };
    this.dimNEl?.addEventListener("change", handleDimChange);
    this.dimMEl?.addEventListener("change", handleDimChange);
    this.dimPEl?.addEventListener("change", handleDimChange);

    this.container
      .querySelector<HTMLElement>('[data-action="lqr-apply-matrices"]')
      ?.addEventListener("click", () => {
        try {
          const { n, m, p } = this.editorDims;
          const dtRaw = this.dimDtEl?.value?.trim() ?? "";
          const dtVal = dtRaw === "" ? null : parseDecimalInput(dtRaw);
          if (dtVal !== null && (!Number.isFinite(dtVal) || dtVal <= 0)) {
            throw new ControlLabBridgeError(
              "VALIDATION_ERROR",
              "dt deve ser vazio (contínuo) ou um número positivo > 0.",
            );
          }
          const AData = this.readMatrixFromEditor("A", n, n);
          const BData = this.readMatrixFromEditor("B", n, m);
          const CData = this.readMatrixFromEditor("C", p, n);
          const DData = this.readMatrixFromEditor("D", p, m);
          const QData = this.readMatrixFromEditor("Q", n, n);
          const RData = this.readMatrixFromEditor("R", m, m);
          const x0Data = this.readMatrixFromEditor("x0", n, 1);

          const basePlant = lqr.getPlant();
          const nextPlant: CanonicalStateSpaceModel = {
            schema_version: "1.0.0",
            id: basePlant.id,
            revision: basePlant.revision + 1,
            kind: "StateSpace",
            dt: dtVal,
            state_names: Array.from({ length: n }, (_, i) => `x${i + 1}`),
            input_names: Array.from({ length: m }, (_, i) => `u${i + 1}`),
            output_names: Array.from({ length: p }, (_, i) => `y${i + 1}`),
            matrices: {
              A: makeFloat64Tensor([n, n], AData),
              B: makeFloat64Tensor([n, m], BData),
              C: makeFloat64Tensor([p, n], CData),
              D: makeFloat64Tensor([p, m], DData),
            },
            units: {
              time: basePlant.units.time,
              states: Array.from({ length: n }, () => ""),
              inputs: Array.from({ length: m }, () => ""),
              outputs: Array.from({ length: p }, () => ""),
            },
            provenance: { source: "ui_matrix_editor" },
          };
          lqr.updatePlant(nextPlant);
          lqr.updateWeights({
            Q: makeFloat64Tensor([n, n], QData),
            R: makeFloat64Tensor([m, m], RData),
            x0: makeFloat64Tensor([n, 1], x0Data),
          });
        } catch (err: unknown) {
          this.shell.presentError(err);
        }
      });

    this.container
      .querySelector<HTMLElement>('[data-action="apply-plant"]')
      ?.addEventListener("click", () => {
        try {
          const raw = this.plantJsonInputEl?.value?.trim() ?? "";
          const nextPlant =
            raw.length > 0
              ? normalizePlantJsonInput(JSON.parse(raw), lqr.getPlant())
              : lqr.getPlant();
          lqr.updatePlant(nextPlant);
        } catch (err: unknown) {
          this.shell.presentError(err);
        }
      });

    this.container
      .querySelector<HTMLElement>('[data-action="apply-weights"]')
      ?.addEventListener("click", () => {
        try {
          const raw = this.weightsJsonInputEl?.value?.trim() ?? "";
          const nextWeights =
            raw.length > 0
              ? normalizeWeightsJsonInput(JSON.parse(raw))
              : {
                  feedbackSign:
                    this.feedbackSelectEl?.value === "positive"
                      ? ("positive" as const)
                      : lqr.getFeedbackSign(),
                };
          lqr.updateWeights(nextWeights);
        } catch (err: unknown) {
          this.shell.presentError(err);
        }
      });

    this.container
      .querySelector<HTMLElement>('[data-action="commit-lqr"]')
      ?.addEventListener("click", () => {
        void lqr.commitCurrentDesign();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="analyze-open-loop"]')
      ?.addEventListener("click", () => {
        void lqr.analyzeOpenLoop().then((resp) => {
          if (resp.status !== "failure" && resp.result) {
            const res = resp.result;
            this.lastPbhAnalysis = {
              modelRevision: lqr.getPlant().revision,
              controllable: typeof res.controllable === "boolean" ? res.controllable : undefined,
              stabilizable: typeof res.stabilizable === "boolean" ? res.stabilizable : undefined,
              observable: typeof res.observable === "boolean" ? res.observable : undefined,
              detectable: typeof res.detectable === "boolean" ? res.detectable : undefined,
            };
            this.renderKpiAndPbh();
          }
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="cancel-lqr"]')
      ?.addEventListener("click", () => {
        void lqr.cancelDrag();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="undo-lqr"]')
      ?.addEventListener("click", () => {
        void lqr.undo();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="save-experiment"]')
      ?.addEventListener("click", () => {
        try {
          this.shell.addCommittedExperiment();
          this.shell.getAnnouncer().announce(
            `Experimento adicionado ao comparador (${this.shell.listExperiments().length} total).`,
            "polite",
            "committed",
          );
        } catch (err: unknown) {
          this.shell.presentError(err);
        }
      });

    const updatePvmExportOptions = (): void => {
      this.shell.invalidatePvmExportOptions();
      const kind = this.pvmKindEl?.value === "dynamic" ? "dynamic" : "lqr";
      const enabled = this.pvmSaturationEl?.checked === true;
      if (this.pvmDynamicEl) this.pvmDynamicEl.disabled = kind !== "dynamic";
      if (this.pvmMinEl) this.pvmMinEl.disabled = !enabled;
      if (this.pvmMaxEl) this.pvmMaxEl.disabled = !enabled;
      try {
        let dynamicController: Record<string, unknown> | undefined;
        try {
          const candidate = JSON.parse(this.pvmDynamicEl?.value ?? "");
          if (kind === "dynamic" || candidate?.kind === "DynamicController") {
            dynamicController = candidate;
          }
        } catch (error: unknown) {
          if (kind === "dynamic") throw error;
        }
        this.shell.setPvmExportOptions({
          controller_kind: kind,
          ...(dynamicController === undefined ? {} : { dynamic_controller: dynamicController }),
          saturation: {
            enabled,
            u_min: enabled ? JSON.parse(this.pvmMinEl?.value ?? "") : -1,
            u_max: enabled ? JSON.parse(this.pvmMaxEl?.value ?? "") : 1,
          },
        });
      } catch (error: unknown) {
        this.shell.presentError(
          error instanceof SyntaxError
            ? new ControlLabBridgeError(
                "VALIDATION_ERROR",
                "JSON inválido na configuração PVM. Confira o controlador e os limites.",
              )
            : error,
        );
      }
    };
    for (const input of [
      this.pvmKindEl,
      this.pvmDynamicEl,
      this.pvmSaturationEl,
      this.pvmMinEl,
      this.pvmMaxEl,
    ]) {
      input?.addEventListener("input", updatePvmExportOptions);
      input?.addEventListener("change", updatePvmExportOptions);
    }

    const openNativeFile = async (kind: "pvm" | "ctrlab", trigger: HTMLElement | null): Promise<void> => {
      const file = kind === "pvm" ? await this.shell.exportPvm() : await this.shell.exportCtrlLab();
      this.onOpenExportModal(
        {
          title: `Exportação .${kind}`,
          filename: file.filename,
          mimeType: file.media_type,
          bytes: file.bytes,
          projectRevision: file.project_revision,
          projectId: file.project_id,
          requestId: file.request_id,
          configurationRevision: file.configuration_revision,
          pvmControllerKind: file.pvm_controller_kind,
          nativeExperimentArchive: file.assert_download_allowed !== undefined,
          assertDownloadAllowed: file.assert_download_allowed,
          content: `${file.filename} · ${file.bytes.length} bytes · SHA-256 ${file.sha256}`,
        },
        trigger,
      );
    };
    for (const kind of ["pvm", "ctrlab"] as const) {
      this.container
        .querySelector<HTMLElement>(`#btn-export-${kind}`)
        ?.addEventListener("click", (ev) => {
          void openNativeFile(kind, ev.currentTarget as HTMLElement | null).catch(
            (error: unknown) => this.shell.presentError(error),
          );
        });
    }

    const importFileInput = this.container.querySelector<HTMLInputElement>("#ctrlab-file-input");
    importFileInput?.addEventListener("change", () => {
      const file = importFileInput.files?.[0];
      if (!file) return;
      void this.shell
        .importCtrlLab(file.arrayBuffer().then((buffer) => new Uint8Array(buffer)))
        .catch((error: unknown) => this.shell.presentError(error))
        .finally(() => {
          importFileInput.value = "";
        });
    });

    this.container
      .querySelector<HTMLElement>('[data-action="export-gains"]')
      ?.addEventListener("click", (ev) => {
        try {
          const gains = this.shell.exportGains();
          this.onOpenExportModal(
            {
              title: "Ganhos Confirmados LQR (JSON)",
              filename: `${gains.project_id}_gains_r${gains.project_revision}.json`,
              mimeType: "application/json",
              content: JSON.stringify(gains, null, 2),
            },
            ev.currentTarget as HTMLElement | null,
          );
        } catch (err: unknown) {
          this.shell.presentError(err);
        }
      });

    this.container
      .querySelector<HTMLElement>('[data-action="export-csv"]')
      ?.addEventListener("click", (ev) => {
        try {
          const chart = lqr.buildTimeResponseChart() ?? lqr.buildPoleZeroChart();
          const csv = this.shell.exportChartCsv(chart);
          this.onOpenExportModal(
            {
              title: "Exportação Científica CSV (com proveniência)",
              filename: `${chart.chart_id}_r${String(chart.project_revision)}.csv`,
              mimeType: "text/csv;charset=utf-8",
              content: csv,
            },
            ev.currentTarget as HTMLElement | null,
          );
        } catch (err: unknown) {
          this.shell.presentError(err);
        }
      });

    this.container
      .querySelector<HTMLElement>('[data-action="build-report"]')
      ?.addEventListener("click", (ev) => {
        try {
          const report = this.shell.buildScientificReport();
          this.onOpenExportModal(
            {
              title: "Relatório Científico Rastreável (R-27)",
              filename: `${report.project_id}_report_r${report.project_revision}.json`,
              mimeType: "application/json",
              content: JSON.stringify(report, null, 2),
            },
            ev.currentTarget as HTMLElement | null,
          );
        } catch (err: unknown) {
          this.shell.presentError(err);
        }
      });

    this.obsModeSelectEl?.addEventListener("change", () => {
      const mode: ObserverMode =
        this.obsModeSelectEl?.value === "luenberger" ? "luenberger" : "kalman_lqg";
      setElHidden(this.obsKalmanFieldsEl, mode !== "kalman_lqg");
      setElHidden(this.obsLuenbergerFieldsEl, mode !== "luenberger");
    });

    this.obsSynthBtnEl?.addEventListener("click", () => {
      void this.synthesizeObserverOrLqg();
    });

    this.obsSimBtnEl?.addEventListener("click", () => {
      void this.simulateObserverComparison();
    });

    this.obsRegisterCtrlBtnEl?.addEventListener("click", () => {
      void this.registerLqgControllerInWorkspace();
    });

    // Phase 15 Tab 3 event bindings
    this.ppDesignBtnEl?.addEventListener("click", () => {
      void this.runDesignPolePlacement();
    });
    this.ppResultEl?.addEventListener("click", (ev) => {
      const target = ev.target as HTMLElement | null;
      if (target?.id === "btn-ss-register-pp") {
        void this.registerPolePlacementInWorkspace();
      }
    });

    this.lqiDesignBtnEl?.addEventListener("click", () => {
      void this.runDesignLqi();
    });
    this.lqiResultEl?.addEventListener("click", (ev) => {
      const target = ev.target as HTMLElement | null;
      if (target?.id === "btn-ss-register-lqi") {
        void this.registerLqiInWorkspace();
      }
    });

    this.kalmanDesignBtnEl?.addEventListener("click", () => {
      void this.runDesignKalman();
    });
    this.kalmanResultEl?.addEventListener("click", (ev) => {
      const target = ev.target as HTMLElement | null;
      if (target?.id === "btn-ss-register-kalman") {
        void this.registerKalmanInWorkspace();
      }
    });

    this.zohBtnEl?.addEventListener("click", () => {
      void this.runDiscretizeZoh();
    });
    this.zohResultEl?.addEventListener("click", (ev) => {
      const target = ev.target as HTMLElement | null;
      if (target?.id === "btn-ss-register-zoh") {
        void this.registerZohInWorkspace();
      }
    });

    this.checkPbhBtnEl?.addEventListener("click", () => {
      void this.runCheckPbh();
    });
    this.computeGramiansBtnEl?.addEventListener("click", () => {
      void this.runComputeGramians();
    });

    this.eqTypeSelectEl?.addEventListener("change", () => {
      this.updateMatrixEqFieldVisibility();
    });
    this.eqSolveBtnEl?.addEventListener("click", () => {
      void this.runSolveMatrixEquation();
    });
  }

  private async synthesizeObserverOrLqg(): Promise<void> {
    const lqr = this.shell.getLqrWorkspace();
    const client = this.shell.getClient();
    const plant = lqr.getPlant();
    const weights = lqr.getWeights();
    const n = plant.matrices.A.shape[0];
    const p = plant.matrices.C.shape[0];
    const mode: ObserverMode =
      this.obsModeSelectEl?.value === "luenberger" ? "luenberger" : "kalman_lqg";

    try {
      const xhat0 = parseNumericVectorInput(
        this.obsXhat0InputEl?.value ?? "",
        n,
        "x̂(0)",
      );
      const projectId = lqr.getProjectId();
      const rev = Math.max(lqr.getProjectRevision(), client.getCommittedRevision(projectId));

      if (mode === "kalman_lqg") {
        const qnScale = parseDecimalInput(this.obsQnScaleEl?.value ?? "0.1");
        const rnScale = parseDecimalInput(this.obsRnScaleEl?.value ?? "0.05");
        if (!Number.isFinite(qnScale) || qnScale < 0) {
          throw new ControlLabBridgeError(
            "VALIDATION_ERROR",
            "Escala Qn deve ser um número finito >= 0.",
          );
        }
        if (!Number.isFinite(rnScale) || rnScale <= 0) {
          throw new ControlLabBridgeError(
            "VALIDATION_ERROR",
            "Escala Rn deve ser um número finito > 0.",
          );
        }
        const qnData = new Array<number>(n * n).fill(0);
        for (let i = 0; i < n; i += 1) qnData[i * n + i] = qnScale;
        const rnData = new Array<number>(p * p).fill(0);
        for (let i = 0; i < p; i += 1) rnData[i * p + i] = rnScale;

        const resp = await client.execute(
          {
            api_version: RPC_API_VERSION,
            request_id: `lqg-${generateUuid()}`,
            project_id: projectId,
            project_revision: rev,
            operation: "statespace.design_lqg",
            payload: {
              plant,
              Q: weights.Q,
              R: weights.R,
              Qn: makeFloat64Tensor([n, n], qnData),
              Rn: makeFloat64Tensor([p, p], rnData),
              feedback_sign: lqr.getFeedbackSign(),
              initial_state: xhat0,
            },
            options: {},
            timeout_policy: { hard_timeout_ms: 15000 },
          },
          { commitOnSuccess: false },
        );

        if (resp.status === "failure" || !isPlainObject(resp.result)) {
          throw new ControlLabBridgeError(
            resp.error?.code ?? "INTERNAL_ERROR",
            resp.error?.message ?? "Falha na síntese LQG.",
          );
        }
        const res = resp.result as Record<string, unknown>;
        const L = extractRealTensorFromUnknown(res.L_kalman ?? res.L);
        const K = extractRealTensorFromUnknown(res.K_lqr ?? res.K);
        if (!L) {
          throw new ControlLabBridgeError(
            "INTERNAL_ERROR",
            "Resposta LQG não retornou matriz de ganho L.",
          );
        }
        const controller = isPlainObject(res.controller)
          ? (res.controller as Record<string, unknown>)
          : null;

        let closedLoopPlant: CanonicalStateSpaceModel | null = null;
        if (isPlainObject(res.closed_loop) && isPlainObject((res.closed_loop as Record<string, unknown>).matrices)) {
          closedLoopPlant = res.closed_loop as unknown as CanonicalStateSpaceModel;
        } else if (res.closed_loop_matrix) {
          const clMat = extractRealTensorFromUnknown(res.closed_loop_matrix);
          if (clMat) {
            const n2 = clMat.shape[0];
            const m = plant.matrices.B.shape[1];
            const eye2n = new Array<number>(n2 * n2).fill(0);
            for (let i = 0; i < n2; i += 1) eye2n[i * n2 + i] = 1;
            closedLoopPlant = {
              schema_version: "1.0.0",
              id: `${plant.id}-lqg-cl`,
              revision: plant.revision,
              kind: "StateSpace",
              dt: plant.dt,
              state_names: [
                ...plant.state_names,
                ...plant.state_names.map((sn) => `${sn}_hat`),
              ],
              input_names: plant.input_names,
              output_names: [
                ...plant.state_names,
                ...plant.state_names.map((sn) => `${sn}_hat`),
              ],
              matrices: {
                A: clMat,
                B: makeFloat64Tensor([n2, m], new Array<number>(n2 * m).fill(0)),
                C: makeFloat64Tensor([n2, n2], eye2n),
                D: makeFloat64Tensor([n2, m], new Array<number>(n2 * m).fill(0)),
              },
              units: {
                time: plant.units.time,
                states: new Array<string>(n2).fill(""),
                inputs: plant.units.inputs,
                outputs: new Array<string>(n2).fill(""),
              },
              provenance: { source: "design_lqg_closed_loop_matrix" },
            };
          }
        }

        this.lastObserverSynthesis = {
          mode,
          modelRevision: plant.revision,
          L,
          K,
          regulatorPoles: extractComplexPairFromUnknown(res.regulator_poles),
          observerPoles: extractComplexPairFromUnknown(res.observer_poles),
          closedLoopPoles: extractComplexPairFromUnknown(res.closed_loop_poles),
          controller,
          closedLoopPlant,
          provenance: resp.provenance ?? null,
        };
      } else {
        const poles = parseObserverPolesInput(this.obsPolesInputEl?.value ?? "");
        if (poles.length !== n) {
          throw new ControlLabBridgeError(
            "DIMENSION_MISMATCH",
            `Número de polos do observador (${poles.length}) deve ser igual à ordem n=${n}.`,
          );
        }
        const resp = await client.execute(
          {
            api_version: RPC_API_VERSION,
            request_id: `obs-${generateUuid()}`,
            project_id: projectId,
            project_revision: rev,
            operation: "statespace.design_observer",
            payload: {
              plant,
              poles,
              method: "YT",
            },
            options: {},
            timeout_policy: { hard_timeout_ms: 15000 },
          },
          { commitOnSuccess: false },
        );

        if (resp.status === "failure" || !isPlainObject(resp.result)) {
          throw new ControlLabBridgeError(
            resp.error?.code ?? "INTERNAL_ERROR",
            resp.error?.message ?? "Falha na síntese do observador de Luenberger.",
          );
        }
        const res = resp.result as Record<string, unknown>;
        const L = extractRealTensorFromUnknown(res.L);
        if (!L) {
          throw new ControlLabBridgeError(
            "INTERNAL_ERROR",
            "Resposta de design_observer não retornou matriz L.",
          );
        }
        const committed = lqr.getCommittedSnapshot();
        this.lastObserverSynthesis = {
          mode,
          modelRevision: plant.revision,
          L,
          K: committed?.K ?? null,
          regulatorPoles: committed?.closed_loop_poles ?? null,
          observerPoles: extractComplexPairFromUnknown(res.observer_poles),
          closedLoopPoles: null,
          controller: null,
          closedLoopPlant: null,
          provenance: resp.provenance ?? null,
        };
      }

      this.lastObserverSimChart = null;
      this.renderObserverSection();
      this.shell.getAnnouncer().announce(
        mode === "kalman_lqg"
          ? "Controlador LQG e Filtro de Kalman sintetizados com sucesso."
          : "Observador de Luenberger sintetizado com sucesso.",
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async simulateObserverComparison(): Promise<void> {
    if (!this.lastObserverSynthesis) return;
    const lqr = this.shell.getLqrWorkspace();
    const client = this.shell.getClient();
    const plant = lqr.getPlant();
    const weights = lqr.getWeights();
    const n = plant.matrices.A.shape[0];

    try {
      const xhat0 = parseNumericVectorInput(
        this.obsXhat0InputEl?.value ?? "",
        n,
        "x̂(0)",
      );
      const tFinal = parseDecimalInput(this.obsTFinalEl?.value ?? "6");
      if (!Number.isFinite(tFinal) || tFinal <= 0) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          "Tempo de simulação deve ser > 0.",
        );
      }

      const x0Plant = weights.x0.data.slice(0, n);
      while (x0Plant.length < n) x0Plant.push(0);
      const x0Aug = [...x0Plant, ...xhat0];

      const augPlant =
        this.lastObserverSynthesis.closedLoopPlant ??
        buildAugmentedObserverClosedLoop(
          plant,
          this.lastObserverSynthesis.L,
          this.lastObserverSynthesis.K,
          lqr.getFeedbackSign(),
        );

      const projectId = lqr.getProjectId();
      const rev = Math.max(lqr.getProjectRevision(), client.getCommittedRevision(projectId));
      const resp = await client.execute(
        {
          api_version: RPC_API_VERSION,
          request_id: `obs-sim-${generateUuid()}`,
          project_id: projectId,
          project_revision: rev,
          operation: "statespace.simulate_lti",
          payload: {
            plant: augPlant,
            x0: x0Aug,
            t_final: tFinal,
            n_steps: 101,
          },
          options: {},
          timeout_policy: { hard_timeout_ms: 15000 },
        },
        { commitOnSuccess: false },
      );

      if (resp.status === "failure" || !isPlainObject(resp.result)) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha na simulação de x(t) vs x̂(t).",
        );
      }
      const res = resp.result as Record<string, unknown>;
      const tTensor = extractRealTensorFromUnknown(res.t);
      const tArr = tTensor
        ? tTensor.data
        : Array.isArray(res.t)
          ? (res.t as unknown[]).map((v) => Number(v))
          : [];
      const xTensor = extractRealTensorFromUnknown(res.x);
      const xTrueByState: number[][] = Array.from({ length: n }, () => []);
      const xHatByState: number[][] = Array.from({ length: n }, () => []);
      if (xTensor && xTensor.shape.length === 2) {
        const nRows = xTensor.shape[0];
        const nCols = xTensor.shape[1];
        for (let r = 0; r < nRows; r += 1) {
          for (let i = 0; i < n; i += 1) {
            xTrueByState[i].push(xTensor.data[r * nCols + i] ?? 0);
            xHatByState[i].push(xTensor.data[r * nCols + n + i] ?? 0);
          }
        }
      } else if (Array.isArray(res.x)) {
        const rows = res.x as number[][];
        for (const row of rows) {
          for (let i = 0; i < n; i += 1) {
            xTrueByState[i].push(Number(row[i] ?? 0));
            xHatByState[i].push(Number(row[n + i] ?? 0));
          }
        }
      }

      if (tArr.length === 0 || (xTrueByState[0]?.length ?? 0) === 0) {
        throw new ControlLabBridgeError(
          "INTERNAL_ERROR",
          "Simulação não retornou trajetórias válidas de estado.",
        );
      }

      const channels: TimeResponseChartModel["channels"][number][] = [];
      for (let i = 0; i < n; i += 1) {
        const stateName = plant.state_names[i] ?? `x${i + 1}`;
        const stateUnit = plant.units.states?.[i] || "st";
        channels.push({
          id: `obs-state-x-${i + 1}`,
          group: "y",
          label: `${stateName} (Real)`,
          unit: stateUnit,
          values: xTrueByState[i],
          shape: "circle",
          stroke_dasharray: "",
          series_semantics: "numeric_verified",
        });
        channels.push({
          id: `obs-state-xhat-${i + 1}`,
          group: "x",
          label: `${stateName}̂ (Estimado)`,
          unit: stateUnit,
          values: xHatByState[i],
          shape: "square",
          stroke_dasharray: "3 3",
          series_semantics: "numeric_verified",
        });
      }

      this.lastObserverSimChart = {
        kind: "time_response",
        chart_id: "observer-state-comparison",
        title: `Convergência do Observador: x(t) vs x̂(t) (${n} estados)`,
        model_revision: plant.revision,
        project_revision: lqr.getProjectRevision(),
        provenance: resp.provenance ?? this.lastObserverSynthesis.provenance,
        series_semantics: "numeric_verified",
        dt: plant.dt,
        t: tArr,
        units: {
          x_axis: plant.units.time || "s",
          y_axis: "estados",
        },
        channels,
        preview_channels: [],
      };
      this.renderObserverSection();
      this.shell.getAnnouncer().announce(
        "Simulação de convergência x(t) vs x̂(t) concluída.",
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async registerLqgControllerInWorkspace(): Promise<void> {
    const ctrl = this.lastObserverSynthesis?.controller;
    if (!ctrl) return;
    try {
      const reg = await this.shell.getTypedWorkspace().registerTypedObject(ctrl, {
        source: "manual",
      });
      this.shell.setPvmExportOptions({
        controller_kind: "dynamic",
        dynamic_controller: ctrl,
        saturation: this.shell.getPvmExportOptions()?.saturation ?? {
          enabled: false,
          u_min: -1,
          u_max: 1,
        },
      });
      this.shell.getAnnouncer().announce(
        `Controlador LQG (${reg.id} #r${reg.revision}) registrado no Workspace e configurado para exportação .pvm.`,
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private buildPhase15RpcContext(prefix: string): {
    request_id: string;
    project_id: string;
    project_revision: number;
    options: Record<string, unknown>;
    timeout_policy: { hard_timeout_ms: number };
  } {
    const lqr = this.shell.getLqrWorkspace();
    const client = this.shell.getClient();
    const projectId = lqr.getProjectId();
    const rev = Math.max(lqr.getProjectRevision(), client.getCommittedRevision(projectId));
    return {
      request_id: `${prefix}-${generateUuid()}`,
      project_id: projectId,
      project_revision: rev,
      options: {},
      timeout_policy: { hard_timeout_ms: 15000 },
    };
  }

  private async runDesignPolePlacement(): Promise<void> {
    const lqr = this.shell.getLqrWorkspace();
    const client = this.shell.getClient();
    const plant = lqr.getPlant();
    const n = plant.matrices.A.shape[0];
    const decimals = this.shell.getDisplayDecimals();

    try {
      const poles = parseObserverPolesInput(this.ppPolesInputEl?.value ?? "");
      if (poles.length !== n) {
        throw new ControlLabBridgeError(
          "DIMENSION_MISMATCH",
          `Número de polos (${poles.length}) deve ser igual à ordem n=${n}.`,
        );
      }
      const ctx = this.buildPhase15RpcContext("pp");
      const payload = {
        plant: plant as unknown as Record<string, unknown>,
        poles,
        feedback_sign: lqr.getFeedbackSign(),
        method: "YT" as const,
      };
      const resp =
        typeof client.designPolePlacement === "function"
          ? await client.designPolePlacement(ctx, payload, { commitOnSuccess: false })
          : await client.execute(
              {
                api_version: RPC_API_VERSION,
                ...ctx,
                operation: "statespace.design_pole_placement",
                payload,
              },
              { commitOnSuccess: false },
            );

      if (resp.status === "failure" || !isPlainObject(resp.result)) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha na alocação de polos.",
        );
      }

      const res = resp.result as Record<string, unknown>;
      const diag = isPlainObject(resp.diagnostics) ? (resp.diagnostics as Record<string, unknown>) : {};
      const K = extractRealTensor(res.K);
      const clPoles = extractComplexPair(res.closed_loop_poles);
      const maxErr = diag.pole_placement_error ?? diag.max_pole_error ?? res.max_pole_error;
      const fbSign = res.feedback_sign === "positive" ? "positive" : lqr.getFeedbackSign();

      const rawCtrl = isPlainObject(res.controller)
        ? { ...(res.controller as Record<string, unknown>) }
        : {};
      const controllerDto: Record<string, unknown> = {
        schema_version: "1.0.0",
        id:
          typeof rawCtrl.id === "string" && rawCtrl.id.trim().length > 0
            ? rawCtrl.id
            : `ctrl-pp-${plant.id}-r${plant.revision}`,
        revision: typeof rawCtrl.revision === "number" ? rawCtrl.revision : 0,
        kind: "StateFeedbackController",
        feedback_sign: fbSign,
        ...(K ? { K } : {}),
        dt: plant.dt,
        provenance: { source: "statespace.design_pole_placement" },
        ...rawCtrl,
        ...(K && rawCtrl.K === undefined ? { K } : {}),
      };
      this.lastPolePlacementController = controllerDto;

      if (this.ppResultEl) {
        const algo = resp.provenance?.algorithm ?? "statespace.design_pole_placement";
        this.ppResultEl.innerHTML = [
          `<p><strong>Ganho K:</strong> <code>${escapeHtml(formatCompactMatrix(K, decimals))}</code></p>`,
          `<p><strong>Polos atingidos (malha fechada):</strong> <span class="tabular-num">${escapeHtml(formatComplexPairList(clPoles, decimals))}</span></p>`,
          `<p><strong>Erro máximo de alocação:</strong> <code class="tabular-num">${escapeHtml(formatScalarMetric(maxErr, decimals))}</code> · <span class="badge badge-exact">${escapeHtml(algo)}</span></p>`,
          `<div class="panel-actions"><button type="button" id="btn-ss-register-pp" class="touch-control btn-secondary btn-small" data-action="ss-register-pp">Registrar Controlador no Workspace</button></div>`,
        ].join("");
      }

      this.shell.getAnnouncer().announce(
        "Alocação de polos concluída com sucesso.",
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async registerPolePlacementInWorkspace(): Promise<void> {
    if (!this.lastPolePlacementController) return;
    try {
      const reg = await this.shell.getTypedWorkspace().registerTypedObject(
        this.lastPolePlacementController,
        { source: "manual" },
      );
      this.shell.getAnnouncer().announce(
        `Controlador de Alocação de Polos (${reg.id} #r${reg.revision}) registrado no Workspace.`,
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async runDesignLqi(): Promise<void> {
    const lqr = this.shell.getLqrWorkspace();
    const client = this.shell.getClient();
    const plant = lqr.getPlant();
    const n = plant.matrices.A.shape[0];
    const m = plant.matrices.B.shape[1];
    const p = plant.matrices.C.shape[0];
    const decimals = this.shell.getDisplayDecimals();

    try {
      const qDiag = parseNumericVectorInput(
        this.lqiQDiagInputEl?.value ?? "",
        0,
        "Diagonal Q aumentada [x; ξ]",
      );
      if (qDiag.length !== n + p && qDiag.length !== n) {
        throw new ControlLabBridgeError(
          "DIMENSION_MISMATCH",
          `Diagonal Q do LQI deve ter ${n + p} elementos ([x; ξ], n+p=${n + p}), recebido ${qDiag.length}.`,
        );
      }
      if (qDiag.some((v) => v < 0)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          "Pesos da diagonal Q do LQI devem ser >= 0.",
        );
      }
      const rDiag = parseNumericVectorInput(
        this.lqiRDiagInputEl?.value ?? "",
        m,
        "Diagonal R (LQI)",
      );
      if (rDiag.some((v) => v <= 0)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          "Pesos da diagonal R do LQI devem ser > 0.",
        );
      }

      const fullQDiag =
        qDiag.length === n + p
          ? qDiag
          : [...qDiag, ...Array.from({ length: p }, () => 1)];
      const ctx = this.buildPhase15RpcContext("lqi");
      const payload = {
        plant: plant as unknown as Record<string, unknown>,
        Q: buildDiagonalMatrixTensor(fullQDiag),
        R: buildDiagonalMatrixTensor(rDiag),
        feedback_sign: lqr.getFeedbackSign(),
      };
      const resp =
        typeof client.designLqi === "function"
          ? await client.designLqi(ctx, payload, { commitOnSuccess: false })
          : await client.execute(
              {
                api_version: RPC_API_VERSION,
                ...ctx,
                operation: "statespace.design_lqi",
                payload,
              },
              { commitOnSuccess: false },
            );

      if (resp.status === "failure" || !isPlainObject(resp.result)) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha na síntese LQI.",
        );
      }

      const res = resp.result as Record<string, unknown>;
      const diag = isPlainObject(resp.diagnostics) ? (resp.diagnostics as Record<string, unknown>) : {};
      const K = extractRealTensor(res.K);
      const Kx = extractRealTensor(res.K_x);
      const Ki = extractRealTensor(res.K_i);
      const clPoles = extractComplexPair(res.closed_loop_poles);
      const residual =
        diag.care_residual_rel ?? diag.dare_residual_rel ?? diag.residual_rel ?? res.residual_rel;

      const rawCtrl = isPlainObject(res.controller)
        ? { ...(res.controller as Record<string, unknown>) }
        : {};
      const controllerDto: Record<string, unknown> = {
        schema_version: "1.0.0",
        id:
          typeof rawCtrl.id === "string" && rawCtrl.id.trim().length > 0
            ? rawCtrl.id
            : `ctrl-lqi-${plant.id}-r${plant.revision}`,
        revision: typeof rawCtrl.revision === "number" ? rawCtrl.revision : 0,
        kind: "StateFeedbackController",
        feedback_sign: lqr.getFeedbackSign(),
        ...(K ? { K } : {}),
        dt: plant.dt,
        provenance: { source: "statespace.design_lqi" },
        ...rawCtrl,
        ...(K && rawCtrl.K === undefined ? { K } : {}),
      };
      this.lastLqiController = controllerDto;

      if (this.lqiResultEl) {
        this.lqiResultEl.innerHTML = [
          `<p><strong>Ganho de Estados Kx:</strong> <code>${escapeHtml(formatCompactMatrix(Kx, decimals))}</code></p>`,
          `<p><strong>Ganho Integral Ki:</strong> <code>${escapeHtml(formatCompactMatrix(Ki, decimals))}</code></p>`,
          `<p><strong>Polos em malha fechada:</strong> <span class="tabular-num">${escapeHtml(formatComplexPairList(clPoles, decimals))}</span></p>`,
          `<p><strong>Resíduo Riccati:</strong> <code class="tabular-num">${escapeHtml(formatScalarMetric(residual, decimals))}</code></p>`,
          `<div class="panel-actions"><button type="button" id="btn-ss-register-lqi" class="touch-control btn-secondary btn-small" data-action="ss-register-lqi">Registrar Controlador LQI no Workspace</button></div>`,
        ].join("");
      }

      this.shell.getAnnouncer().announce(
        "Controlador LQI com ação integral sintetizado com sucesso.",
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async registerLqiInWorkspace(): Promise<void> {
    if (!this.lastLqiController) return;
    try {
      const reg = await this.shell.getTypedWorkspace().registerTypedObject(
        this.lastLqiController,
        { source: "manual" },
      );
      this.shell.getAnnouncer().announce(
        `Controlador LQI (${reg.id} #r${reg.revision}) registrado no Workspace.`,
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async runDesignKalman(): Promise<void> {
    const lqr = this.shell.getLqrWorkspace();
    const client = this.shell.getClient();
    const plant = lqr.getPlant();
    const n = plant.matrices.A.shape[0];
    const m = plant.matrices.B.shape[1];
    const p = plant.matrices.C.shape[0];
    const decimals = this.shell.getDisplayDecimals();

    try {
      const qnDiag = parseNumericVectorInput(
        this.kalmanQnDiagInputEl?.value ?? "",
        n,
        "Diagonal Qn (Kalman)",
      );
      if (qnDiag.some((v) => v < 0)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          "Diagonal Qn deve conter valores >= 0.",
        );
      }
      const rnDiag = parseNumericVectorInput(
        this.kalmanRnDiagInputEl?.value ?? "",
        p,
        "Diagonal Rn (Kalman)",
      );
      if (rnDiag.some((v) => v <= 0)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          "Diagonal Rn deve conter valores > 0.",
        );
      }

      const ctx = this.buildPhase15RpcContext("kalman");
      const payload = {
        plant: plant as unknown as Record<string, unknown>,
        Qn: buildDiagonalMatrixTensor(qnDiag),
        Rn: buildDiagonalMatrixTensor(rnDiag),
      };
      const resp =
        typeof client.designKalman === "function"
          ? await client.designKalman(ctx, payload, { commitOnSuccess: false })
          : await client.execute(
              {
                api_version: RPC_API_VERSION,
                ...ctx,
                operation: "statespace.design_kalman",
                payload,
              },
              { commitOnSuccess: false },
            );

      if (resp.status === "failure" || !isPlainObject(resp.result)) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha na síntese do Filtro de Kalman.",
        );
      }

      const res = resp.result as Record<string, unknown>;
      const diag = isPlainObject(resp.diagnostics) ? (resp.diagnostics as Record<string, unknown>) : {};
      const L = extractRealTensor(res.L);
      const P = extractRealTensor(res.P);
      const obsPoles = extractComplexPair(res.observer_poles);
      const residual =
        diag.care_residual_rel ?? diag.dare_residual_rel ?? diag.residual_rel ?? res.residual_rel;

      let observerObj: Record<string, unknown>;
      if (isPlainObject(res.observer_system) && (res.observer_system as Record<string, unknown>).kind === "StateSpace") {
        observerObj = res.observer_system as Record<string, unknown>;
      } else if (
        isPlainObject(res.observer) &&
        typeof (res.observer as Record<string, unknown>).kind === "string"
      ) {
        observerObj = res.observer as Record<string, unknown>;
      } else {
        // Fallback canonical observer StateSpace (A - L*C, [B, L], I, 0) for Workspace registration
        const A = plant.matrices.A.data;
        const B = plant.matrices.B.data;
        const C = plant.matrices.C.data;
        const Ldata = L ? L.data : new Array<number>(n * p).fill(0);
        const Aobs = new Array<number>(n * n).fill(0);
        for (let i = 0; i < n; i += 1) {
          for (let j = 0; j < n; j += 1) {
            let lc = 0;
            for (let k = 0; k < p; k += 1) {
              lc += (Ldata[i * p + k] ?? 0) * (C[k * n + j] ?? 0);
            }
            Aobs[i * n + j] = (A[i * n + j] ?? 0) - lc;
          }
        }
        const BobsCols = m + p;
        const Bobs = new Array<number>(n * BobsCols).fill(0);
        for (let i = 0; i < n; i += 1) {
          for (let j = 0; j < m; j += 1) Bobs[i * BobsCols + j] = B[i * m + j] ?? 0;
          for (let j = 0; j < p; j += 1) Bobs[i * BobsCols + m + j] = Ldata[i * p + j] ?? 0;
        }
        const eyeN = new Array<number>(n * n).fill(0);
        for (let i = 0; i < n; i += 1) eyeN[i * n + i] = 1;
        observerObj = {
          schema_version: "1.0.0",
          id: `kalman-obs-${plant.id}-r${plant.revision}`,
          revision: 0,
          kind: "StateSpace",
          dt: plant.dt,
          state_names: plant.state_names.map((sn) => `${sn}_hat`),
          input_names: [...plant.input_names, ...plant.output_names],
          output_names: plant.state_names.map((sn) => `${sn}_hat`),
          matrices: {
            A: makeFloat64TensorHelper([n, n], Aobs),
            B: makeFloat64TensorHelper([n, BobsCols], Bobs),
            C: makeFloat64TensorHelper([n, n], eyeN),
            D: makeFloat64TensorHelper([n, BobsCols], new Array<number>(n * BobsCols).fill(0)),
          },
          units: {
            time: plant.units.time,
            states: Array.from({ length: n }, () => ""),
            inputs: Array.from({ length: BobsCols }, () => ""),
            outputs: Array.from({ length: n }, () => ""),
          },
          provenance: { source: "statespace.design_kalman" },
        };
      }
      this.lastKalmanObserverObject = observerObj;

      if (this.kalmanResultEl) {
        this.kalmanResultEl.innerHTML = [
          `<p><strong>Ganho de Kalman L:</strong> <code>${escapeHtml(formatCompactMatrix(L, decimals))}</code></p>`,
          `<p><strong>Covariância de Erro P:</strong> <code>${escapeHtml(formatCompactMatrix(P, decimals))}</code></p>`,
          `<p><strong>Polos do Estimador:</strong> <span class="tabular-num">${escapeHtml(formatComplexPairList(obsPoles, decimals))}</span></p>`,
          `<p><strong>Resíduo Riccati:</strong> <code class="tabular-num">${escapeHtml(formatScalarMetric(residual, decimals))}</code></p>`,
          `<div class="panel-actions"><button type="button" id="btn-ss-register-kalman" class="touch-control btn-secondary btn-small" data-action="ss-register-kalman">Registrar Observador no Workspace</button></div>`,
        ].join("");
      }

      this.shell.getAnnouncer().announce(
        "Filtro de Kalman estacionário sintetizado com sucesso.",
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async registerKalmanInWorkspace(): Promise<void> {
    if (!this.lastKalmanObserverObject) return;
    try {
      const reg = await this.shell.getTypedWorkspace().registerTypedObject(
        this.lastKalmanObserverObject,
        { source: "manual" },
      );
      this.shell.getAnnouncer().announce(
        `Observador de Kalman (${reg.id} #r${reg.revision}) registrado no Workspace.`,
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async runDiscretizeZoh(): Promise<void> {
    const lqr = this.shell.getLqrWorkspace();
    const client = this.shell.getClient();
    const plant = lqr.getPlant();
    const decimals = this.shell.getDisplayDecimals();

    try {
      const dt = parseDecimalInput(this.zohDtInputEl?.value ?? "0.1");
      if (!Number.isFinite(dt) || dt <= 0) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          "Período de amostragem Ts deve ser um número finito positivo (> 0).",
        );
      }

      const ctx = this.buildPhase15RpcContext("zoh");
      const payload = { plant: plant as unknown as Record<string, unknown>, dt };
      const resp =
        typeof client.discretizeZoh === "function"
          ? await client.discretizeZoh(ctx, payload, { commitOnSuccess: false })
          : await client.execute(
              {
                api_version: RPC_API_VERSION,
                ...ctx,
                operation: "statespace.discretize_zoh",
                payload,
              },
              { commitOnSuccess: false },
            );

      if (resp.status === "failure" || !isPlainObject(resp.result)) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha na discretização ZOH.",
        );
      }

      const res = resp.result as Record<string, unknown>;
      const diag = isPlainObject(resp.diagnostics) ? (resp.diagnostics as Record<string, unknown>) : {};
      const discretePlant = normalizeDiscreteZohPlant(res, plant, dt);
      const poles = extractComplexPair(res.poles);

      let spectralRadius: number | null =
        typeof diag.spectral_radius === "number" && Number.isFinite(diag.spectral_radius)
          ? diag.spectral_radius
          : null;
      if (spectralRadius === null && poles && poles.real.length > 0) {
        spectralRadius = Math.max(
          ...poles.real.map((re, idx) => Math.hypot(re, poles.imag[idx] ?? 0)),
        );
      }
      const isStable = spectralRadius !== null ? spectralRadius < 1 - 1e-12 : null;
      const stabBadge =
        isStable === true
          ? `<span class="badge badge-exact">Estável (|z| &lt; 1) ✓</span>`
          : isStable === false
            ? `<span class="badge badge-experimental">Instável / Marginal (|z| ≥ 1)</span>`
            : `<span class="badge badge-sufficient">Discreto (Ts=${escapeHtml(String(discretePlant.dt))} s)</span>`;

      this.lastZohDiscretePlant = discretePlant;

      if (this.zohResultEl) {
        this.zohResultEl.innerHTML = [
          `<div class="ss-phase15-badges-row">${stabBadge} <span class="badge">Ts = ${escapeHtml(formatScalarMetric(discretePlant.dt, decimals))} s</span>${spectralRadius !== null ? ` <span class="badge">ρ(Ad) = ${escapeHtml(formatScalarMetric(spectralRadius, decimals))}</span>` : ""}</div>`,
          `<p><strong>Ad:</strong> <code>${escapeHtml(formatCompactMatrix(discretePlant.matrices.A, decimals))}</code></p>`,
          `<p><strong>Bd:</strong> <code>${escapeHtml(formatCompactMatrix(discretePlant.matrices.B, decimals))}</code></p>`,
          `<p><strong>Cd:</strong> <code>${escapeHtml(formatCompactMatrix(discretePlant.matrices.C, decimals))}</code></p>`,
          `<p><strong>Dd:</strong> <code>${escapeHtml(formatCompactMatrix(discretePlant.matrices.D, decimals))}</code></p>`,
          `<p><strong>Polos discretos (plano z):</strong> <span class="tabular-num">${escapeHtml(formatComplexPairList(poles, decimals))}</span></p>`,
          `<div class="panel-actions"><button type="button" id="btn-ss-register-zoh" class="touch-control btn-secondary btn-small" data-action="ss-register-zoh">Registrar Modelo Discreto no Workspace</button></div>`,
        ].join("");
      }

      this.shell.getAnnouncer().announce(
        `Discretização ZOH (Ts=${discretePlant.dt} s) concluída.`,
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async registerZohInWorkspace(): Promise<void> {
    if (!this.lastZohDiscretePlant) return;
    try {
      const reg = await this.shell.getTypedWorkspace().registerTypedObject(
        this.lastZohDiscretePlant as unknown as Record<string, unknown>,
        { source: "manual" },
      );
      this.shell.getAnnouncer().announce(
        `Modelo discreto ZOH (${reg.id} #r${reg.revision}) registrado no Workspace.`,
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async runCheckPbh(): Promise<void> {
    const lqr = this.shell.getLqrWorkspace();
    const client = this.shell.getClient();
    const plant = lqr.getPlant();
    const n = plant.matrices.A.shape[0];
    const decimals = this.shell.getDisplayDecimals();

    try {
      const ctx = this.buildPhase15RpcContext("pbh");
      const payload = { plant: plant as unknown as Record<string, unknown> };
      const resp =
        typeof client.checkPbh === "function"
          ? await client.checkPbh(ctx, payload, { commitOnSuccess: false })
          : await client.execute(
              {
                api_version: RPC_API_VERSION,
                ...ctx,
                operation: "statespace.check_pbh",
                payload,
              },
              { commitOnSuccess: false },
            );

      if (resp.status === "failure" || !isPlainObject(resp.result)) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha no teste estrutural PBH.",
        );
      }

      const res = resp.result as Record<string, unknown>;
      const diag = isPlainObject(resp.diagnostics) ? (resp.diagnostics as Record<string, unknown>) : {};
      const controllable = typeof res.controllable === "boolean" ? res.controllable : undefined;
      const stabilizable = typeof res.stabilizable === "boolean" ? res.stabilizable : undefined;
      const observable = typeof res.observable === "boolean" ? res.observable : undefined;
      const detectable = typeof res.detectable === "boolean" ? res.detectable : undefined;

      this.lastPbhAnalysis = {
        modelRevision: plant.revision,
        controllable,
        stabilizable,
        observable,
        detectable,
      };
      this.renderKpiAndPbh();

      const badge = (label: string, val: boolean | undefined): string => {
        if (val === true) return `<span class="badge badge-exact">${escapeHtml(label)}: Sim ✓</span>`;
        if (val === false) return `<span class="badge badge-experimental">${escapeHtml(label)}: Não ✗</span>`;
        return `<span class="badge badge-sufficient">${escapeHtml(label)}: N/D</span>`;
      };

      const rows = extractPbhModeRows(res, diag, n, decimals);

      if (this.pbhResultEl) {
        this.pbhResultEl.innerHTML = [
          `<div class="ss-phase15-badges-row">`,
          badge("Controlável", controllable),
          badge("Observável", observable),
          badge("Estabilizável", stabilizable),
          badge("Detectável", detectable),
          `</div>`,
          renderPbhModeTableHtml(rows),
        ].join("");
      }

      this.shell.getAnnouncer().announce(
        "Diagnóstico estrutural PBH modo a modo concluído.",
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private async runComputeGramians(): Promise<void> {
    const lqr = this.shell.getLqrWorkspace();
    const client = this.shell.getClient();
    const plant = lqr.getPlant();
    const decimals = this.shell.getDisplayDecimals();

    try {
      const ctx = this.buildPhase15RpcContext("gram");
      const payload = {
        plant: plant as unknown as Record<string, unknown>,
        kind: "both" as const,
      };
      const resp =
        typeof client.computeGramians === "function"
          ? await client.computeGramians(ctx, payload, { commitOnSuccess: false })
          : await client.execute(
              {
                api_version: RPC_API_VERSION,
                ...ctx,
                operation: "statespace.gramians",
                payload,
              },
              { commitOnSuccess: false },
            );

      if (resp.status === "failure" || !isPlainObject(resp.result)) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? "Falha no cálculo de Gramianos.",
        );
      }

      const res = resp.result as Record<string, unknown>;
      const diag = isPlainObject(resp.diagnostics) ? (resp.diagnostics as Record<string, unknown>) : {};
      const Wc = extractRealTensor(res.Wc);
      const Wo = extractRealTensor(res.Wo);
      const hsv = extractRealTensor(res.hankel_singular_values);
      const wcRes = diag.Wc_residual_rel ?? diag.residual_rel;
      const woRes = diag.Wo_residual_rel ?? diag.residual_rel;

      if (this.gramiansResultEl) {
        this.gramiansResultEl.innerHTML = [
          `<p><strong>Gramiano de Controlabilidade Wc:</strong> <code>${escapeHtml(formatCompactMatrix(Wc, decimals))}</code></p>`,
          `<p><strong>Gramiano de Observabilidade Wo:</strong> <code>${escapeHtml(formatCompactMatrix(Wo, decimals))}</code></p>`,
          `<p><strong>Valores Singulares de Hankel σ_H:</strong> <code class="tabular-num">${escapeHtml(formatCompactMatrix(hsv, decimals))}</code></p>`,
          `<p><strong>Resíduos de Lyapunov:</strong> r(Wc)=<code class="tabular-num">${escapeHtml(formatScalarMetric(wcRes, decimals))}</code> · r(Wo)=<code class="tabular-num">${escapeHtml(formatScalarMetric(woRes, decimals))}</code></p>`,
        ].join("");
      }

      this.shell.getAnnouncer().announce(
        "Gramianos Wc, Wo e valores singulares de Hankel calculados com sucesso.",
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private getSelectedMatrixEqType(): MatrixEquationType {
    const val = this.eqTypeSelectEl?.value ?? "care";
    if (val === "dare" || val === "lyapunov" || val === "sylvester") return val;
    return "care";
  }

  private updateMatrixEqFieldVisibility(): void {
    const eqType = this.getSelectedMatrixEqType();
    const isRiccati = eqType === "care" || eqType === "dare";
    const isLyap = eqType === "lyapunov";
    const isSylv = eqType === "sylvester";

    setElHidden(this.eqFieldAEl, false);
    setElHidden(this.eqFieldBEl, !(isRiccati || isSylv));
    setElHidden(this.eqFieldQEl, !(isRiccati || isLyap));
    setElHidden(this.eqFieldREl, !isRiccati);
    setElHidden(this.eqFieldCEl, !isSylv);
  }

  private async runSolveMatrixEquation(): Promise<void> {
    const lqr = this.shell.getLqrWorkspace();
    const client = this.shell.getClient();
    const plant = lqr.getPlant();
    const decimals = this.shell.getDisplayDecimals();
    const eqType = this.getSelectedMatrixEqType();

    try {
      const A = parseMatrixTextareaInput(this.eqATextareaEl?.value ?? "", "A");
      const ctx = this.buildPhase15RpcContext(`eq-${eqType}`);
      let resp;

      if (eqType === "care" || eqType === "dare") {
        const B = parseMatrixTextareaInput(this.eqBTextareaEl?.value ?? "", "B");
        const Q = parseMatrixTextareaInput(this.eqQTextareaEl?.value ?? "", "Q");
        const R = parseMatrixTextareaInput(this.eqRTextareaEl?.value ?? "", "R");
        const payload = { A, B, Q, R };
        if (eqType === "care") {
          resp =
            typeof client.solveCare === "function"
              ? await client.solveCare(ctx, payload, { commitOnSuccess: false })
              : await client.execute(
                  { api_version: RPC_API_VERSION, ...ctx, operation: "statespace.solve_care", payload },
                  { commitOnSuccess: false },
                );
        } else {
          resp =
            typeof client.solveDare === "function"
              ? await client.solveDare(ctx, payload, { commitOnSuccess: false })
              : await client.execute(
                  { api_version: RPC_API_VERSION, ...ctx, operation: "statespace.solve_dare", payload },
                  { commitOnSuccess: false },
                );
        }
      } else if (eqType === "lyapunov") {
        const Q = parseMatrixTextareaInput(this.eqQTextareaEl?.value ?? "", "Q");
        const domain = plant.dt === null ? ("continuous" as const) : ("discrete" as const);
        const payload = { A, Q, domain };
        resp =
          typeof client.solveLyapunov === "function"
            ? await client.solveLyapunov(ctx, payload, { commitOnSuccess: false })
            : await client.execute(
                { api_version: RPC_API_VERSION, ...ctx, operation: "statespace.solve_lyapunov", payload },
                { commitOnSuccess: false },
              );
      } else {
        const B = parseMatrixTextareaInput(this.eqBTextareaEl?.value ?? "", "B");
        const C = parseMatrixTextareaInput(this.eqCTextareaEl?.value ?? "", "C");
        const payload = { A, B, Q: C };
        resp =
          typeof client.solveSylvester === "function"
            ? await client.solveSylvester(ctx, payload, { commitOnSuccess: false })
            : await client.execute(
                { api_version: RPC_API_VERSION, ...ctx, operation: "statespace.solve_sylvester", payload },
                { commitOnSuccess: false },
              );
      }

      if (resp.status === "failure" || !isPlainObject(resp.result)) {
        throw new ControlLabBridgeError(
          resp.error?.code ?? "INTERNAL_ERROR",
          resp.error?.message ?? `Falha ao resolver equação ${eqType.toUpperCase()}.`,
        );
      }

      const res = resp.result as Record<string, unknown>;
      const diag = isPlainObject(resp.diagnostics) ? (resp.diagnostics as Record<string, unknown>) : {};
      const solLabel = eqType === "care" || eqType === "dare" ? "P" : "X";
      const solMat = extractRealTensor(
        eqType === "care" || eqType === "dare" ? (res.P ?? res.X) : (res.X ?? res.P),
      );
      const symErr = diag.symmetry_error ?? res.symmetry_error;
      const relRes =
        diag.care_residual_rel ??
        diag.dare_residual_rel ??
        diag.residual_rel ??
        res.rCARE ??
        res.rDARE ??
        res.residual_rel;
      const clPoles = extractComplexPair(res.closed_loop_poles);
      const K = extractRealTensor(res.K);

      if (this.eqResultEl) {
        const lines: string[] = [
          `<p><strong>Equação:</strong> <span class="badge badge-stable">${escapeHtml(eqType.toUpperCase())}</span> · <strong>Solução ${escapeHtml(solLabel)}:</strong> <code>${escapeHtml(formatCompactMatrix(solMat, decimals))}</code></p>`,
          `<p><strong>Resíduo relativo verificado:</strong> <code class="tabular-num">${escapeHtml(formatScalarMetric(relRes, decimals))}</code> · <strong>Erro de simetria:</strong> <code class="tabular-num">${escapeHtml(formatScalarMetric(symErr, decimals))}</code></p>`,
        ];
        if (eqType === "care" || eqType === "dare") {
          lines.push(
            `<p><strong>Autovalores em malha fechada:</strong> <span class="tabular-num">${escapeHtml(formatComplexPairList(clPoles, decimals))}</span>${K ? ` · <strong>Ganho K:</strong> <code>${escapeHtml(formatCompactMatrix(K, decimals))}</code>` : ""}</p>`,
          );
        }
        this.eqResultEl.innerHTML = lines.join("");
      }

      this.shell.getAnnouncer().announce(
        `Equação ${eqType.toUpperCase()} resolvida e verificada com sucesso.`,
        "polite",
        "status",
      );
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private renderObserverSection(): void {
    const decimals = this.shell.getDisplayDecimals();
    const synth = this.lastObserverSynthesis;

    if (this.obsSimBtnEl) {
      this.obsSimBtnEl.disabled = synth === null;
      if (synth === null) this.obsSimBtnEl.setAttribute("aria-disabled", "true");
      else this.obsSimBtnEl.removeAttribute("aria-disabled");
    }
    if (this.obsRegisterCtrlBtnEl) {
      const canReg = synth !== null && synth.controller !== null;
      this.obsRegisterCtrlBtnEl.disabled = !canReg;
      if (!canReg) this.obsRegisterCtrlBtnEl.setAttribute("aria-disabled", "true");
      else this.obsRegisterCtrlBtnEl.removeAttribute("aria-disabled");
    }

    if (this.obsResultsSummaryEl) {
      if (!synth) {
        this.obsResultsSummaryEl.innerHTML = `<p>Aguardando síntese do observador ou controlador LQG.</p>`;
      } else {
        const lStr = formatMatrixDisplay(
          synth.L.data,
          synth.L.shape[0] ?? 1,
          synth.L.shape[1] ?? 1,
          decimals,
        )
          .map((row) => `[${row.join(", ")}]`)
          .join("; ");
        const kStr = synth.K
          ? formatMatrixDisplay(
              synth.K.data,
              synth.K.shape[0] ?? 1,
              synth.K.shape[1] ?? 1,
              decimals,
            )
              .map((row) => `[${row.join(", ")}]`)
              .join("; ")
          : "N/D (malha aberta)";
        const regPolesStr = formatComplexPairSummary(synth.regulatorPoles, decimals);
        const obsPolesStr = formatComplexPairSummary(synth.observerPoles, decimals);
        const modeLabel =
          synth.mode === "kalman_lqg"
            ? "Filtro de Kalman + LQG (u = -K x̂)"
            : "Observador de Luenberger";

        this.obsResultsSummaryEl.innerHTML = [
          `<p><strong>Modo:</strong> ${escapeHtml(modeLabel)}</p>`,
          `<p><strong>Ganho do Observador L:</strong> <code>${escapeHtml(lStr)}</code></p>`,
          `<p><strong>Ganho de Regulação K:</strong> <code>${escapeHtml(kStr)}</code></p>`,
          `<p><strong>Polos de Regulação λ(A - BK):</strong> ${escapeHtml(regPolesStr)}</p>`,
          `<p><strong>Polos do Observador λ(A - LC):</strong> ${escapeHtml(obsPolesStr)}</p>`,
        ].join("");
      }
    }

    const showObsChart =
      this.shell.getActiveTab() === "statespace" && this.lastObserverSimChart !== null;
    setElHidden(this.obsSimChartCardEl, !showObsChart);
    setElHidden(this.obsSimTableDetailsEl, !showObsChart);

    if (this.obsSimChartSlotEl) {
      this.obsSimChartSlotEl.innerHTML = this.lastObserverSimChart
        ? renderTimeResponseSvg(this.lastObserverSimChart, {
            decimals,
            themeMode: this.shell.getThemeMode(),
          })
        : "";
    }
    if (this.obsSimTableSlotEl) {
      if (this.lastObserverSimChart) {
        const table = buildAccessibleChartTable(this.lastObserverSimChart, decimals);
        this.obsSimTableSlotEl.innerHTML = renderAccessibleTableHtml(table);
      } else {
        this.obsSimTableSlotEl.innerHTML = "";
      }
    }
  }

  private renderKpiAndPbh(): void {
    const lqr = this.shell.getLqrWorkspace();
    const decimals = this.shell.getDisplayDecimals();
    const committed = lqr.getCommittedSnapshot();
    const plant = lqr.getPlant();
    const fbSign = committed?.feedback_sign ?? lqr.getFeedbackSign();

    if (this.kpiCardsEl) {
      const kStr = committed?.K
        ? formatMatrixDisplay(
            committed.K.data,
            committed.K.shape[0] ?? 1,
            committed.K.shape[1] ?? committed.K.data.length,
            decimals,
          )
            .map((row) => `[${row.join(", ")}]`)
            .join("; ")
        : "Aguardando síntese";

      const polesStr =
        committed?.closed_loop_poles && committed.closed_loop_poles.real.length > 0
          ? committed.closed_loop_poles.real
              .slice(0, 4)
              .map((re, idx) => {
                const im = committed.closed_loop_poles?.imag[idx] ?? 0;
                const imStr =
                  Math.abs(im) > 1e-9
                    ? ` ${im >= 0 ? "+" : "-"} j${formatNumericDisplay(Math.abs(im), Math.min(decimals, 2))}`
                    : "";
                return `${formatNumericDisplay(re, Math.min(decimals, 2))}${imStr}`;
              })
              .join(", ") + (committed.closed_loop_poles.real.length > 4 ? "…" : "")
          : "Aguardando síntese";

      const jStr =
        committed?.optimal_cost !== null && committed?.optimal_cost !== undefined
          ? formatNumericDisplay(committed.optimal_cost, decimals)
          : "—";

      const signFormula = fbSign === "positive" ? "A + BK" : "A - BK";

      this.kpiCardsEl.innerHTML = [
        `<div class="kpi-card" data-kpi="gain-k">`,
        `<span class="kpi-label">Ganho Ótimo K</span>`,
        `<strong class="kpi-value">${escapeHtml(kStr)}</strong>`,
        `</div>`,
        `<div class="kpi-card" data-kpi="closed-poles">`,
        `<span class="kpi-label">Polos ${escapeHtml(signFormula)}</span>`,
        `<strong class="kpi-value">${escapeHtml(polesStr)}</strong>`,
        `</div>`,
        `<div class="kpi-card" data-kpi="optimal-cost">`,
        `<span class="kpi-label">Custo Ótimo J*</span>`,
        `<strong class="kpi-value">${escapeHtml(jStr)}</strong>`,
        `</div>`,
      ].join("");
    }

    if (this.pbhBadgesEl) {
      const pbhForPlant =
        this.lastPbhAnalysis && this.lastPbhAnalysis.modelRevision === plant.revision
          ? this.lastPbhAnalysis
          : null;
      const stabilizable =
        pbhForPlant?.stabilizable ??
        (typeof committed?.assumptions?.stabilizable === "boolean"
          ? committed.assumptions.stabilizable
          : undefined);
      const detectable =
        pbhForPlant?.detectable ??
        (typeof committed?.assumptions?.detectable === "boolean"
          ? committed.assumptions.detectable
          : undefined);
      const controllable = pbhForPlant?.controllable;
      const observable = pbhForPlant?.observable;

      const ctrlBadge =
        controllable === true
          ? `<span class="badge badge-exact" data-pbh="controllable">Controlável (PBH) ✓</span>`
          : stabilizable === true
            ? `<span class="badge badge-exact" data-pbh="stabilizable">Estabilizável (PBH) ✓</span>`
            : stabilizable === false || controllable === false
              ? `<span class="badge badge-experimental" data-pbh="uncontrollable">Não controlável / violada</span>`
              : `<span class="badge badge-sufficient" data-pbh="pending">PBH Controlabilidade: pendente</span>`;

      const obsBadge =
        observable === true
          ? `<span class="badge badge-exact" data-pbh="observable">Observável (PBH) ✓</span>`
          : detectable === true
            ? `<span class="badge badge-exact" data-pbh="detectable">Detectável (PBH) ✓</span>`
            : detectable === false || observable === false
              ? `<span class="badge badge-experimental" data-pbh="unobservable">Não observável / violada</span>`
              : `<span class="badge badge-sufficient" data-pbh="obs-pending">PBH Observabilidade: pendente</span>`;

      const riccatiBadge =
        plant.dt === null
          ? `<span class="badge badge-stable" data-riccati-method="care">CARE (Contínuo)</span>`
          : `<span class="badge badge-stable" data-riccati-method="dare">DARE (Discreto dt=${escapeHtml(decimalInputText(plant.dt))} s)</span>`;

      const riccatiVerified = committed
        ? `<span class="badge badge-numeric_verified">Solução Riccati Verificada ✓</span>`
        : "";

      this.pbhBadgesEl.innerHTML = [ctrlBadge, obsBadge, riccatiBadge, riccatiVerified]
        .filter(Boolean)
        .join(" ");
    }
  }

  public render(): void {
    const activeTab = this.shell.getActiveTab();
    const isStatespace = activeTab === "statespace";

    setElHidden(this.panelEl, !isStatespace);
    setElHidden(this.interactiveBarEl, !isStatespace);
    setElHidden(this.matrixEditorEl, !isStatespace);
    setElHidden(this.observerCardEl, !isStatespace);
    setElHidden(this.advSynthPanelEl, !isStatespace);
    setElHidden(this.zohPanelEl, !isStatespace);
    setElHidden(this.structuralPanelEl, !isStatespace);
    setElHidden(this.matrixEqPanelEl, !isStatespace);
    setElHidden(this.jsonAdvancedEl, !isStatespace);
    setElHidden(this.pvmExportOptionsEl, !isStatespace);
    setElHidden(this.kDisplaySlotEl, !isStatespace);
    setElHidden(this.diagnosticsPanelEl, !isStatespace);

    this.syncLqrInputsFromWorkspace();
    this.updateMatrixEqFieldVisibility();
    this.renderObserverSection();

    const lqr = this.shell.getLqrWorkspace();
    const doc = this.container.ownerDocument;
    const decimals = this.shell.getDisplayDecimals();
    const committed = lqr.getCommittedSnapshot();
    const preview = lqr.getPreviewState();
    const pendingCommit = lqr.isPendingCommit();
    const exportGuard = lqr.canExport();

    if (this.workspacePlantSummaryEl) {
      const plant = lqr.getPlant();
      const n = plant.matrices.A.shape[0];
      const m = plant.matrices.B.shape[1];
      const p = plant.matrices.C.shape[0];
      const domainLabel = plant.dt === null ? "Contínuo" : `Discreto (dt=${plant.dt} s)`;
      const friendly = formatDockObjectDisplayName(plant.id);
      const gen = extractGeneralizedChannels(plant.provenance);
      const genBadge =
        gen?.enable_w || gen?.enable_z
          ? ` <span class="badge badge-exact">Generalizada</span>`
          : "";
      this.workspacePlantSummaryEl.innerHTML = [
        `<strong>Planta do Workspace:</strong> ${escapeHtml(friendly)} <code>${escapeHtml(plant.id)}#r${plant.revision}</code>`,
        `<span class="badge">n=${n}, m=${m}, p=${p}</span>`,
        `<span class="badge">${escapeHtml(domainLabel)}</span>${genBadge}`,
        `<span class="ss-design-hint">Parâmetros de projeto desta aba: pesos Q, R e x0.</span>`,
      ].join(" ");
    }

    this.renderKpiAndPbh();

    if (this.statusTextEl) {
      this.statusTextEl.textContent = preview.active
        ? "Fast-Preview Transitório (não salvo)"
        : pendingCommit
          ? "pending_commit (aguardando motor Python)"
          : lqr.isControllerInvalidated()
            ? "Controlador invalidado (planta modificada)"
            : committed
              ? "Confirmado"
              : "Inicial";
    }

    const sliderValue = preview.active
      ? Math.min(20, Math.max(0.1, this.dragStartQScale * preview.qScale))
      : lqr.getCurrentScaleFactors().qScale;
    const sliderCfg: AccessibleSliderConfig = {
      min: 0.1,
      max: 20,
      step: 0.1,
      value: sliderValue,
      label: "Fator de escala Q (arraste para preview / solte para commit)",
    };

    if (this.sliderEl) {
      const sliderAttrs = getSliderAriaAttributes(sliderCfg, decimals);
      for (const [k, v] of Object.entries(sliderAttrs)) {
        this.sliderEl.setAttribute(k, v);
      }
      this.sliderEl.textContent = `Escala Q: ${formatNumericDisplay(sliderCfg.value, decimals)}`;
    }

    if (this.feedbackSelectEl) {
      this.feedbackSelectEl.value = lqr.getFeedbackSign();
    }

    for (const btn of this.exportButtons) {
      const allowed = btn.id === "btn-export-ctrlab" ? this.shell.canExportCtrlLab() : exportGuard.allowed;
      btn.disabled = !allowed;
      if (allowed) {
        btn.removeAttribute("aria-disabled");
      } else {
        btn.setAttribute("aria-disabled", "true");
      }
    }

    const pvmOptions = this.shell.getPvmExportOptions();
    if (pvmOptions && this.renderedPvmExportRevision !== this.shell.getPvmExportRevision()) {
      this.renderedPvmExportRevision = this.shell.getPvmExportRevision();
      if (this.pvmKindEl) this.pvmKindEl.value = pvmOptions.controller_kind;
      if (this.pvmDynamicEl) {
        this.pvmDynamicEl.disabled = pvmOptions.controller_kind !== "dynamic";
        if (doc?.activeElement !== this.pvmDynamicEl) {
          this.pvmDynamicEl.value = JSON.stringify(
            pvmOptions.dynamic_controller ?? DEFAULT_DYNAMIC_EXPORT_CONTROLLER,
            null,
            2,
          );
        }
      }
      if (this.pvmSaturationEl) this.pvmSaturationEl.checked = pvmOptions.saturation.enabled;
      if (this.pvmMinEl) {
        this.pvmMinEl.disabled = !pvmOptions.saturation.enabled;
        if (doc?.activeElement !== this.pvmMinEl) {
          this.pvmMinEl.value = JSON.stringify(pvmOptions.saturation.u_min);
        }
      }
      if (this.pvmMaxEl) {
        this.pvmMaxEl.disabled = !pvmOptions.saturation.enabled;
        if (doc?.activeElement !== this.pvmMaxEl) {
          this.pvmMaxEl.value = JSON.stringify(pvmOptions.saturation.u_max);
        }
      }
    }

    const pvmButton = this.container.querySelector<HTMLButtonElement>("#btn-export-pvm");
    if (pvmButton) {
      pvmButton.disabled = !this.shell.canExportPvm();
      if (pvmButton.disabled) pvmButton.setAttribute("aria-disabled", "true");
      else pvmButton.removeAttribute("aria-disabled");
    }

    if (this.kDisplaySlotEl) {
      this.kDisplaySlotEl.innerHTML = committed?.K
        ? `<pre aria-label="Matriz de ganho K">${escapeHtml(
            JSON.stringify(
              formatMatrixDisplay(
                committed.K.data,
                committed.K.shape[0] ?? 1,
                committed.K.shape[1] ?? committed.K.data.length,
                decimals,
              ),
            ),
          )}</pre>`
        : `<p>Nenhum ganho comitado ainda.</p>`;
    }

    if (this.diagnosticsPanelEl) {
      if (committed) {
        const metrics = this.shell.getExecutionMetrics();
        const rCare =
          typeof committed.diagnostics.care_residual_rel === "number"
            ? formatNumericDisplay(committed.diagnostics.care_residual_rel, decimals)
            : "N/D";
        const symErr =
          typeof committed.diagnostics.symmetry_error === "number"
            ? formatNumericDisplay(committed.diagnostics.symmetry_error, decimals)
            : "N/D";
        const jOpt =
          committed.optimal_cost !== null
            ? formatNumericDisplay(committed.optimal_cost, decimals)
            : "N/D";
        const tWarm =
          metrics.T_warm_call !== null
            ? formatNumericDisplay(metrics.T_warm_call, 2)
            : "N/D";
        diagnosticsHtml(this.diagnosticsPanelEl, [
          `<p><strong>Proveniência (R-27):</strong> algoritmo <code>${escapeHtml(committed.provenance.algorithm)}</code> | status <code>${escapeHtml(committed.status)}</code> | sinal <code>${escapeHtml(committed.feedback_sign)}</code></p>`,
          `<p><strong>Diagnósticos:</strong> J*=${escapeHtml(jOpt)} | rCARE=${escapeHtml(rCare)} | erro simetria=${escapeHtml(symErr)} | T_warm=${escapeHtml(tWarm)} ms</p>`,
        ].join(""));
      } else {
        diagnosticsHtml(
          this.diagnosticsPanelEl,
          `<p>Aguardando primeiro cálculo autoritativo Python para exibir proveniência e resíduos.</p>`,
        );
      }
    }

    if (this.jsonModalEl) {
      setElHidden(this.jsonModalEl, this.shell.getOpenModalId() !== "modal-lqr-json");
    }
  }
}

function diagnosticsHtml(el: HTMLElement, html: string): void {
  el.innerHTML = html;
}
