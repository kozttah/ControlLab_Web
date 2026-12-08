import { parseDecimalInput } from "../../app/decimal_input.ts";
/**
 * Bancada da Aba 1 — Identificação de Sistemas (Estilo MATLAB `ident`)
 * seguindo CL-UX-DIR-001 v1.0.0 Seção 4.1 (`WP-UX-REFACTOR-02-IDENT-SISO-LQR`).
 *
 * Responsabilidades estritas de UI/Apresentação (F8):
 * - Fluxo guiado em 3 etapas: (1) Dados & Partição -> (2) Estimação ARX / Subespaços -> (3) Comparar & Promover.
 * - Quadro de comparação de modelos da sessão (`#id-models-session-list`) com distinção explícita entre
 *   Simulação Livre (Holdout) e Previsão 1-Passo (Holdout), status de Excitação Persistente (PE) e
 *   promoção em 1 clique para SISO (`id-reuse-to-siso`) e SS/LQR (`id-reuse-to-lqr`).
 * - Delega todo cálculo científico ao motor Python via `tabsCtrl.executeTool(...)` e `IdentificationWorkspace`.
 *
 * 100% compatível com erasableSyntaxOnly, verbatimModuleSyntax e FakeElement/FakeDocument.
 */

import {
  computeCanonicalSha256,
  ControlLabBridgeError,
  isPlainObject,
  RPC_API_VERSION,
  type CheckPersistenceOfExcitationResult,
  type DatasetToCsvResult,
  type GeneratePrbsResult,
  type PreprocessDatasetResult,
  type RpcResponse,
  type SelectModelOrderResult,
  type SplitTrainValidationResult,
} from "../../bridge/protocol.ts";
import { escapeHtml, formatNumericDisplay } from "../../app/accessibility.ts";
import type { ControlLabShell } from "../../app/shell.ts";
import {
  buildAccessibleChartTable,
  renderAccessibleTableHtml,
  renderResidualCorrelationSvg,
  renderTimeResponseSvg,
} from "../../charts/scientific_chart.ts";
import type { IdentificationReportView } from "../identification_workspace.ts";
import {
  confirmArxHoldout,
  equalArxRefs,
  readGuidedArxFit,
  requireExperimentPlant,
  requireValidatedArxResult,
  type GuidedArxFit,
} from "../experiment_arx_flow.ts";

export interface IdentificationViewOptions {
  shell: ControlLabShell;
  container: HTMLElement;
}

interface SessionIdentifiedModelEntry {
  entryId: string;
  label: string;
  report: IdentificationReportView;
  checkedForCompare: boolean;
}

function setElHidden(el: Element | null | undefined, hidden: boolean): void {
  if (!el) return;
  if (hidden) el.setAttribute("hidden", "true");
  else el.removeAttribute("hidden");
}

function readUploadedTextFile(file: File): Promise<string> {
  if (typeof file.text === "function") {
    return file.text();
  }
  if (typeof FileReader !== "undefined") {
    return new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : "");
      reader.onerror = () => reject(reader.error ?? new Error("Falha ao ler arquivo CSV."));
      reader.readAsText(file);
    });
  }
  return Promise.reject(new Error("Leitura de arquivo não suportada neste ambiente."));
}

export interface SubspaceSvdRow {
  k: number;
  sigma: number;
  normalized: number;
  gapRatio: number | null;
  significant: boolean;
}

export interface SubspaceSvdSuggestion {
  suggestedOrder: number;
  maxGapRatio: number | null;
  sigma1: number;
  rows: SubspaceSvdRow[];
}

export function computeSubspaceSvdOrderSuggestion(
  singularValues: readonly number[],
): SubspaceSvdSuggestion | null {
  const clean = singularValues.filter((v) => typeof v === "number" && Number.isFinite(v) && v >= 0);
  if (clean.length === 0) return null;
  const sigma1 = clean[0];
  const sigThreshold = sigma1 > 0 ? 1e-3 * sigma1 : 0;
  const rows: SubspaceSvdRow[] = [];
  let suggestedOrder = 1;
  let bestGap = -1;

  for (let i = 0; i < clean.length; i += 1) {
    const sigma = clean[i];
    const normalized = sigma1 > 0 ? sigma / sigma1 : 0;
    const significant = sigma1 > 0 ? sigma > sigThreshold : i === 0;
    let gapRatio: number | null = null;
    if (i + 1 < clean.length) {
      const next = clean[i + 1];
      if (next <= 1e-15 * Math.max(sigma1, 1e-30)) {
        gapRatio = sigma > 0 ? 1e12 : 1;
      } else {
        gapRatio = sigma / next;
      }
    }
    rows.push({
      k: i + 1,
      sigma,
      normalized,
      gapRatio,
      significant,
    });
    if (significant && gapRatio !== null && gapRatio > bestGap) {
      bestGap = gapRatio;
      suggestedOrder = i + 1;
    }
  }

  return {
    suggestedOrder,
    maxGapRatio: bestGap > 0 ? bestGap : null,
    sigma1,
    rows,
  };
}

function renderSubspaceSvdScreeSvg(suggestion: SubspaceSvdSuggestion, decimals: number): string {
  const rows = suggestion.rows;
  const width = 520;
  const height = 160;
  const padLeft = 46;
  const padRight = 18;
  const padTop = 18;
  const padBottom = 30;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;
  const n = rows.length;
  const slotW = plotW / Math.max(1, n);
  const barW = Math.max(8, Math.min(34, slotW * 0.62));
  const minLog = -6;
  const maxLog = 0;

  const logVals = rows.map((r) => {
    const ratio = Math.max(r.normalized, Math.pow(10, minLog));
    return Math.max(minLog, Math.min(maxLog, Math.log10(ratio)));
  });

  const yForLog = (lv: number): number => {
    const frac = (lv - minLog) / (maxLog - minLog);
    return padTop + plotH * (1 - frac);
  };

  const bars = rows.map((r, idx) => {
    const cx = padLeft + slotW * (idx + 0.5);
    const x = cx - barW / 2;
    const y = yForLog(logVals[idx]);
    const h = Math.max(2, padTop + plotH - y);
    const isSuggested = r.k === suggestion.suggestedOrder;
    const fill = isSuggested ? "#2563eb" : r.significant ? "#0ea5e9" : "#94a3b8";
    const labelY = padTop + plotH + 16;
    const valStr = formatNumericDisplay(r.sigma, Math.min(3, decimals));
    return [
      `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" fill="${fill}" rx="2" data-svd-k="${r.k}">`,
      `<title>k=${r.k}: σ=${escapeHtml(valStr)}</title></rect>`,
      `<text x="${cx.toFixed(1)}" y="${labelY.toFixed(1)}" text-anchor="middle" font-size="11" fill="currentColor">${r.k}</text>`,
    ].join("");
  });

  const cutoffLine =
    suggestion.suggestedOrder < n
      ? (() => {
          const cutX = padLeft + slotW * suggestion.suggestedOrder;
          return `<line x1="${cutX.toFixed(1)}" y1="${padTop}" x2="${cutX.toFixed(1)}" y2="${(padTop + plotH).toFixed(1)}" stroke="#dc2626" stroke-width="1.5" stroke-dasharray="4 3" />`;
        })()
      : "";

  const yTicks = [0, -2, -4, -6].map((lv) => {
    const y = yForLog(lv);
    return [
      `<line x1="${padLeft}" y1="${y.toFixed(1)}" x2="${width - padRight}" y2="${y.toFixed(1)}" stroke="currentColor" stroke-opacity="0.15" />`,
      `<text x="${padLeft - 6}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="10" fill="currentColor">10^${lv}</text>`,
    ].join("");
  });

  return [
    `<svg class="id-svd-chart-svg" viewBox="0 0 ${width} ${height}" width="100%" height="${height}" role="img" aria-label="Valores singulares de Hankel em escala logarítmica; ordem sugerida n=${suggestion.suggestedOrder}">`,
    ...yTicks,
    ...bars,
    cutoffLine,
    `</svg>`,
  ].join("");
}

function triggerCsvTextDownload(csvText: string, filename: string, doc: Document | null): void {
  if (
    !doc ||
    typeof Blob === "undefined" ||
    typeof URL === "undefined" ||
    typeof URL.createObjectURL !== "function"
  ) {
    return;
  }
  const blob = new Blob([csvText], { type: "text/csv;charset=utf-8" });
  const objectUrl = URL.createObjectURL(blob);
  const anchor = doc.createElement("a") as HTMLAnchorElement;
  anchor.href = objectUrl;
  anchor.download = filename;
  if (anchor.style) {
    anchor.style.display = "none";
  }
  doc.body?.appendChild(anchor);
  if (typeof anchor.click === "function") {
    anchor.click();
  }
  if (typeof anchor.remove === "function") {
    anchor.remove();
  }
  if (typeof URL.revokeObjectURL === "function") {
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  }
}

function isCanonicalDatasetDto(raw: unknown): raw is Record<string, unknown> {
  return (
    isPlainObject(raw) &&
    raw.kind === "Dataset" &&
    isPlainObject(raw.t) &&
    isPlainObject(raw.u) &&
    isPlainObject(raw.y)
  );
}

function buildDatasetDtoFromPrbsResult(res: GeneratePrbsResult): Record<string, unknown> {
  const rawDs: unknown = res.dataset;
  if (isCanonicalDatasetDto(rawDs)) {
    return rawDs;
  }
  const tArr = Array.isArray(res.t) ? res.t : [];
  const rawU = Array.isArray(res.u) ? res.u : [];
  const nSamples = tArr.length > 0 ? tArr.length : rawU.length;
  const flatU: number[] = [];
  let nCols = 1;
  if (rawU.length > 0 && Array.isArray(rawU[0])) {
    nCols = (rawU[0] as number[]).length || 1;
    for (const row of rawU as number[][]) {
      for (const val of row) flatU.push(val);
    }
  } else {
    for (const val of rawU as number[]) flatU.push(val);
  }
  const tData = tArr.length === nSamples ? tArr : Array.from({ length: nSamples }, (_, i) => i * (res.dt || 0.1));
  const yData = new Array<number>(nSamples).fill(0);
  const dsId =
    (typeof res.dataset_ref?.id === "string" && res.dataset_ref.id.trim()) ||
    (isPlainObject(rawDs) && typeof rawDs.id === "string" && rawDs.id.trim()) ||
    "prbs_dataset";
  return {
    schema_version: "1.0.0",
    kind: "Dataset",
    id: dsId,
    revision: 1,
    dt: res.dt || 0.1,
    t: { dtype: "float64", order: "C", shape: [nSamples], data: tData },
    u: { dtype: "float64", order: "C", shape: [nSamples, nCols], data: flatU },
    y: { dtype: "float64", order: "C", shape: [nSamples, 1], data: yData },
    input_names: Array.from({ length: nCols }, (_, idx) => `u${idx + 1}`),
    output_names: ["y1"],
    units: { time: "s", inputs: Array.from({ length: nCols }, () => "u"), outputs: ["y"] },
    provenance: {
      algorithm: "identification.generate_prbs",
      library: "control_lab",
      seed: res.seed ?? null,
    },
  };
}

function renderIdExportBarHtml(slotId: string, label: string): string {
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

export function renderIdentificationViewHtml(): string {
  return [
    `<section id="identification-workspace-panel" class="panel-card workspace-section" aria-label="Identificação de Sistemas">`,
    `<h3>Identificação de Sistemas (Dados → Estimação → Validação)</h3>`,
    `<div id="id-pipeline-bar" class="id-pipeline-bar" role="region" aria-label="Fluxo guiado de identificação">`,
    `<div class="pipeline-step" data-pipeline-step="1" data-step-state="active"><span class="step-num">1</span><span class="step-label">Dados &amp; Partição</span></div>`,
    `<span class="pipeline-arrow" aria-hidden="true">→</span>`,
    `<div class="pipeline-step" data-pipeline-step="2" data-step-state="pending"><span class="step-num">2</span><span class="step-label">Estimação ARX / Subespaços</span></div>`,
    `<span class="pipeline-arrow" aria-hidden="true">→</span>`,
    `<div class="pipeline-step" data-pipeline-step="3" data-step-state="pending"><span class="step-num">3</span><span class="step-label">Comparar &amp; Promover</span></div>`,
    `</div>`,
    `<div class="ident-workbench-stack">`,
    `<div class="ident-controls-bar">`,
    `<div class="subcard">`,
    `<h4>1. Dados &amp; Partição Treino / Holdout</h4>`,
    `<div class="tool-field">`,
    `<label for="id-csv-input">Importar Dataset CSV (t, u, y) ou Carregar Benchmark PRBS / Entrada Constante</label>`,
    `<div class="panel-actions"><input type="file" id="id-csv-file-input" accept=".csv,.txt" class="touch-control" aria-label="Carregar arquivo CSV para identificação" /></div>`,
    `<textarea id="id-csv-input" class="touch-control" rows="2" data-field="id-csv-input" aria-label="Conteúdo CSV do Dataset (t, u, y)"></textarea>`,
    `<div class="panel-actions">`,
    `<label for="id-train-fraction">Fração Treino (0.1–0.9)</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="id-train-fraction" class="touch-control" min="0.2" max="0.85" step="0.05" value="0,7" aria-label="Fração de treino para particionamento holdout" />`,
    `<button type="button" id="btn-id-import-csv" class="touch-control btn-primary" data-action="id-import-csv">Importar CSV + Particionar</button>`,
    `<button type="button" id="btn-id-load-prbs" class="touch-control btn-primary" data-action="id-load-prbs">Benchmark PRBS (Treino + Holdout)</button>`,
    `<button type="button" id="btn-id-load-const-pe" class="touch-control btn-secondary" data-action="id-load-const-pe">Dataset Entrada Constante (Sem Excitação)</button>`,
    `<button type="button" id="btn-id-split-dataset" class="touch-control btn-secondary" data-action="id-split-dataset">Particionar Dataset Selecionado</button>`,
    `</div>`,
    `</div>`,
    `</div>`,
    `<details id="id-data-tools-panel" class="subcard id-phase15-panel" open>`,
    `<summary class="id-phase15-summary">Preparação de Dados &amp; Bancada Sintética (Pré-processamento, Split, PE, PRBS &amp; CSV)</summary>`,
    `<div class="id-data-tools-grid">`,
    `<div class="id-data-tool-box">`,
    `<strong>Pré-processamento &amp; Exportação CSV</strong>`,
    `<div class="id-params-grid">`,
    `<div class="id-param-field"><label for="id-preprocess-detrend">Tendência (detrend)</label>`,
    `<select id="id-preprocess-detrend" class="touch-control" aria-label="Modo de remoção de tendência no pré-processamento">`,
    `<option value="none">Sem remoção</option>`,
    `<option value="mean" selected>Remover média</option>`,
    `<option value="linear">Tendência linear</option>`,
    `</select></div>`,
    `<div class="id-param-field"><label for="id-preprocess-normalize" class="checkbox-touch-label"><input type="checkbox" id="id-preprocess-normalize" /> Normalizar (z-score)</label></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-id-preprocess-dataset" class="touch-control btn-secondary btn-small" data-action="id-preprocess-dataset">Pré-processar Dataset</button>`,
    `<button type="button" id="btn-id-export-csv" class="touch-control btn-secondary btn-small" data-action="id-export-csv">Exportar Dataset CSV</button>`,
    `</div>`,
    `<div id="id-preprocess-result" class="id-tool-status" aria-live="polite"></div>`,
    `<div id="id-split-dataset-result" class="id-tool-status" aria-live="polite"></div>`,
    `<div id="id-export-csv-result" class="id-tool-status" aria-live="polite"></div>`,
    `</div>`,
    `<div class="id-data-tool-box">`,
    `<strong>Diagnóstico Pré-Estimação: Excitação Persistente (PE)</strong>`,
    `<div class="id-params-grid">`,
    `<div class="id-param-field"><label for="id-pe-order">Ordem PE</label>`,
    `<input type="number" id="id-pe-order" class="touch-control id-param-input" min="1" max="32" step="1" value="4" aria-label="Ordem de excitação persistente" /></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-id-check-pe" class="touch-control btn-secondary btn-small" data-action="id-check-pe">Checar Excitação (PE)</button>`,
    `</div>`,
    `<div id="id-pe-precheck-result" class="id-tool-status" aria-live="polite"></div>`,
    `</div>`,
    `<div class="id-data-tool-box">`,
    `<strong>Gerador PRBS Sintético</strong>`,
    `<div class="id-params-grid">`,
    `<div class="id-param-field"><label for="id-prbs-n-samples">Amostras</label>`,
    `<input type="number" id="id-prbs-n-samples" class="touch-control id-param-input" min="16" max="10000" step="16" value="128" aria-label="Número de amostras PRBS" /></div>`,
    `<div class="id-param-field"><label for="id-prbs-dt">dt (s)</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="id-prbs-dt" class="touch-control id-param-input" min="0.0001" max="100" step="0.01" value="0,1" aria-label="Período de amostragem PRBS" /></div>`,
    `<div class="id-param-field"><label for="id-prbs-amplitude">Amplitude</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="id-prbs-amplitude" class="touch-control id-param-input" min="0.01" max="1000" step="0.1" value="1" aria-label="Amplitude PRBS" /></div>`,
    `<div class="id-param-field"><label for="id-prbs-register-length">Bits LFSR</label>`,
    `<input type="number" id="id-prbs-register-length" class="touch-control id-param-input" min="2" max="16" step="1" value="7" aria-label="Comprimento do registrador LFSR" /></div>`,
    `<div class="id-param-field"><label for="id-prbs-seed">Seed</label>`,
    `<input type="number" id="id-prbs-seed" class="touch-control id-param-input" step="1" value="42" aria-label="Semente aleatória PRBS" /></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-id-generate-prbs" class="touch-control btn-secondary btn-small" data-action="id-generate-prbs">Gerar PRBS</button>`,
    `</div>`,
    `<div id="id-prbs-result" class="id-tool-status" aria-live="polite"></div>`,
    `</div>`,
    `</div>`,
    `</details>`,
    `<div class="subcard" id="id-quick-estimation-card">`,
    `<h4>2. Estimação Rápida (ARX / Subespaços)</h4>`,
    `<div class="id-estimator-grid">`,
    `<div class="id-estimator-box">`,
    `<strong>Modelo ARX (QR/SVD)</strong>`,
    `<div class="id-params-grid">`,
    `<div class="id-param-field"><label for="id-arx-na">na</label>`,
    `<input type="number" id="id-arx-na" class="touch-control id-param-input" min="1" max="24" step="1" value="2" aria-label="Ordem autorregressiva na" /></div>`,
    `<div class="id-param-field"><label for="id-arx-nb">nb</label>`,
    `<input type="number" id="id-arx-nb" class="touch-control id-param-input" min="1" max="24" step="1" value="2" aria-label="Ordem da entrada nb" /></div>`,
    `<div class="id-param-field"><label for="id-arx-nk">nk</label>`,
    `<input type="number" id="id-arx-nk" class="touch-control id-param-input" min="0" max="50" step="1" value="1" aria-label="Atraso nk" /></div>`,
    `<div class="id-param-field"><label for="id-arx-detrend">Pré-proc.</label>`,
    `<select id="id-arx-detrend" class="touch-control" aria-label="Remoção de tendência ARX">`,
    `<option value="none">Sem remoção</option>`,
    `<option value="mean">Remover média</option>`,
    `<option value="linear">Remover tendência linear</option>`,
    `</select></div>`,
    `</div>`,
    `<div class="panel-actions"><button type="button" id="btn-id-fit-arx" class="touch-control btn-primary" data-action="id-fit-arx">Estimar ARX</button></div>`,
    `</div>`,
    `<div class="id-estimator-box">`,
    `<strong>Subespaços (MOESP / N4SID)</strong>`,
    `<div class="id-params-grid">`,
    `<div class="id-param-field"><label for="id-sub-method">Método</label>`,
    `<select id="id-sub-method" class="touch-control" aria-label="Método de subespaços">`,
    `<option value="moesp">MOESP</option>`,
    `<option value="n4sid">N4SID</option>`,
    `</select></div>`,
    `<div class="id-param-field"><label for="id-sub-order">Ordem n</label>`,
    `<input type="number" id="id-sub-order" class="touch-control id-param-input" min="1" max="24" step="1" value="2" aria-label="Ordem do sistema n" /></div>`,
    `<div class="id-param-field"><label for="id-sub-horizon">Horizonte</label>`,
    `<input type="number" id="id-sub-horizon" class="touch-control id-param-input" min="2" max="60" step="1" value="8" aria-label="Horizonte de Hankel" /></div>`,
    `</div>`,
    `<div class="panel-actions"><button type="button" id="btn-id-fit-subspace" class="touch-control btn-primary" data-action="id-fit-subspace">Estimar Subespaços</button></div>`,
    `</div>`,
    `</div>`,
    `</div>`,
    `<details id="id-order-selection-panel" class="subcard id-phase15-panel" open>`,
    `<summary class="id-phase15-summary">Seleção Automática de Ordem (AIC / AICc / BIC / MDL / FPE &amp; Sonda SVD)</summary>`,
    `<div class="id-params-grid">`,
    `<div class="id-param-field"><label for="id-order-family">Família</label>`,
    `<select id="id-order-family" class="touch-control" aria-label="Família de modelo para seleção de ordem">`,
    `<option value="arx">ARX</option>`,
    `<option value="oe">OE (Output-Error)</option>`,
    `<option value="subspace_moesp">Subespaços (MOESP)</option>`,
    `<option value="subspace_n4sid">Subespaços (N4SID)</option>`,
    `</select></div>`,
    `<div class="id-param-field"><label for="id-order-criterion">Critério</label>`,
    `<select id="id-order-criterion" class="touch-control" aria-label="Critério de seleção de ordem">`,
    `<option value="bic">BIC</option>`,
    `<option value="aic">AIC</option>`,
    `<option value="aicc">AICc</option>`,
    `<option value="mdl">MDL</option>`,
    `<option value="fpe">FPE</option>`,
    `</select></div>`,
    `<div class="id-param-field"><label for="id-order-min">Ordem mín.</label>`,
    `<input type="number" id="id-order-min" class="touch-control id-param-input" min="1" max="16" step="1" value="1" aria-label="Ordem mínima candidata" /></div>`,
    `<div class="id-param-field"><label for="id-order-max">Ordem máx.</label>`,
    `<input type="number" id="id-order-max" class="touch-control id-param-input" min="1" max="16" step="1" value="5" aria-label="Ordem máxima candidata" /></div>`,
    `<div class="id-param-field"><label for="id-order-nk">Atraso nk</label>`,
    `<input type="number" id="id-order-nk" class="touch-control id-param-input" min="0" max="20" step="1" value="1" aria-label="Atraso nk para ARX/OE" /></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-id-select-order" class="touch-control btn-primary btn-small" data-action="id-select-order">Selecionar Ordem Automaticamente</button>`,
    `<button type="button" id="btn-id-svd-probe" class="touch-control btn-secondary btn-small" data-action="id-svd-probe">Sonda SVD de Hankel (Subespaços)</button>`,
    `</div>`,
    `<div id="id-order-selection-results" aria-live="polite"></div>`,
    `</details>`,
    `</div>`,
    `<div class="ident-results-stage">`,
    `<div class="subcard ident-promote-bar">`,
    `<h4>3. Visualização, Validação &amp; Promoção</h4>`,
    `<div class="panel-actions ident-promote-actions">`,
    `<label for="id-chart-partition-select">Partição Visualizada nos Gráficos de Identificação</label>`,
    `<select id="id-chart-partition-select" class="touch-control" data-action="id-select-partition" aria-label="Partição visualizada nos gráficos de identificação">`,
    `<option value="validation">Validação / Holdout</option>`,
    `<option value="train">Treino</option>`,
    `</select>`,
    `<button type="button" id="btn-id-validate-model" class="touch-control btn-secondary" data-action="id-validate-model">Validar em Holdout</button>`,
    `<button type="button" id="btn-id-reuse-to-siso" class="touch-control btn-primary" data-action="id-reuse-to-siso">Projetar Controlador SISO →</button>`,
    `<button type="button" id="btn-id-reuse-to-lqr" class="touch-control btn-secondary" data-action="id-reuse-to-lqr">Enviar para SS / LQR →</button>`,
    `</div>`,
    `</div>`,
    `<section class="subcard" aria-labelledby="id-guided-arx-title">`,
    `<h4 id="id-guided-arx-title">Roteiro: do ARX ao ensaio A/B</h4>`,
    `<p>Na Galeria, abra <strong>Identificação ARX e Subespaços</strong> ou carregue o benchmark PRBS. Selecione trechos distintos de treino e holdout e estime um ARX SISO com nk ≥ 1, sem remoção de tendência.</p>`,
    `<p>Valide no holdout sem reestimar. Depois, registre dois PIs discretos com o mesmo Tₛ no comparador e execute o ensaio até o relatório.</p>`,
    `<div class="panel-actions"><button type="button" id="btn-id-compare-arx" class="touch-control btn-primary" aria-describedby="id-guided-arx-status" disabled>Validar ARX e comparar controladores →</button></div>`,
    `<p id="id-guided-arx-status" role="status">Estime um ARX para preparar a comparação.</p>`,
    `</section>`,
    `<div id="id-diagnostics-panel" class="diagnostics-panel" aria-live="polite"></div>`,
    `<div id="id-subspace-svd-card" class="id-diag-card subcard" aria-label="SVD de Hankel e Indicação de Ordem (Subespaços)" aria-live="polite" hidden></div>`,
    `<div class="ident-charts-grid">`,
    `<div class="chart-card">`,
    `<div id="id-response-chart-slot" class="chart-container"></div>`,
    renderIdExportBarHtml("id-response-chart-slot", "Resposta Temporal"),
    `</div>`,
    `<div class="chart-card">`,
    `<div id="id-residuals-chart-slot" class="chart-container"></div>`,
    renderIdExportBarHtml("id-residuals-chart-slot", "Correlação de Resíduos"),
    `</div>`,
    `</div>`,
    `<details><summary>Tabela acessível de comparação temporal da identificação (WCAG 2.2 AA)</summary><div id="id-response-table-slot"></div></details>`,
    `<details><summary>Tabela acessível de correlação de resíduos R_ee / R_ue (WCAG 2.2 AA)</summary><div id="id-residuals-table-slot"></div></details>`,
    `<div class="subcard">`,
    `<h4>Modelos Estimados na Sessão</h4>`,
    `<div id="id-models-session-list" class="id-models-board" aria-live="polite"></div>`,
    `</div>`,
    `</div>`,
    `</div>`,
    `</section>`,
  ].join("\n");
}

function buildSessionEntryLabel(report: IdentificationReportView): string {
  const p = report.parameters_summary;
  if (report.operation === "identification.fit_arx") {
    const na = typeof p.na === "number" ? p.na : "?";
    const nb = typeof p.nb === "number" ? p.nb : "?";
    const nk = typeof p.nk === "number" ? p.nk : "?";
    return `ARX(${na},${nb},${nk})`;
  }
  if (report.operation === "identification.fit_subspace") {
    const ord = typeof p.order === "number" ? p.order : "?";
    const alg = report.algorithm.toUpperCase();
    return `${alg}(n=${ord})`;
  }
  if (report.operation === "identification.validate_model") {
    return `${report.model_ref?.id ?? "Modelo"} (Validado)`;
  }
  return `${report.algorithm} (${report.inner_model_kind ?? "ID"})`;
}

export class IdentificationView {
  private readonly shell: ControlLabShell;
  private readonly container: HTMLElement;

  private readonly panelEl: HTMLElement | null;
  private readonly pipelineBarEl: HTMLElement | null;
  private readonly csvInputEl: HTMLTextAreaElement | null;
  private readonly csvFileInputEl: HTMLInputElement | null;
  private readonly trainFractionEl: HTMLInputElement | null;
  private readonly partitionSelectEl: HTMLSelectElement | null;

  private readonly arxNaEl: HTMLInputElement | null;
  private readonly arxNbEl: HTMLInputElement | null;
  private readonly arxNkEl: HTMLInputElement | null;
  private readonly arxDetrendEl: HTMLSelectElement | null;
  private readonly subMethodEl: HTMLSelectElement | null;
  private readonly subOrderEl: HTMLInputElement | null;
  private readonly subHorizonEl: HTMLInputElement | null;

  private readonly modelsSessionListEl: HTMLElement | null;
  private readonly diagnosticsPanelEl: HTMLElement | null;
  private readonly subspaceSvdCardEl: HTMLElement | null;
  private readonly responseChartSlotEl: HTMLElement | null;
  private readonly residualsChartSlotEl: HTMLElement | null;
  private readonly responseTableSlotEl: HTMLElement | null;
  private readonly residualsTableSlotEl: HTMLElement | null;

  private readonly orderFamilyEl: HTMLSelectElement | null;
  private readonly orderCriterionEl: HTMLSelectElement | null;
  private readonly orderMinEl: HTMLInputElement | null;
  private readonly orderMaxEl: HTMLInputElement | null;
  private readonly orderNkEl: HTMLInputElement | null;
  private readonly orderResultsEl: HTMLElement | null;

  private readonly preprocessDetrendEl: HTMLSelectElement | null;
  private readonly preprocessNormalizeEl: HTMLInputElement | null;
  private readonly preprocessResultEl: HTMLElement | null;
  private readonly splitDatasetResultEl: HTMLElement | null;
  private readonly peOrderEl: HTMLInputElement | null;
  private readonly pePrecheckResultEl: HTMLElement | null;
  private readonly prbsNSamplesEl: HTMLInputElement | null;
  private readonly prbsDtEl: HTMLInputElement | null;
  private readonly prbsAmplitudeEl: HTMLInputElement | null;
  private readonly prbsRegLenEl: HTMLInputElement | null;
  private readonly prbsSeedEl: HTMLInputElement | null;
  private readonly prbsResultEl: HTMLElement | null;
  private readonly exportCsvResultEl: HTMLElement | null;

  private readonly sessionModels: SessionIdentifiedModelEntry[] = [];
  private activeFocusedEntryId: string | null = null;
  private lastIngestedKey = "";
  private lastBoardRenderKey = "";
  private lastOrderSelectionResult: SelectModelOrderResult | null = null;
  private lastSvdRenderKey = "";
  private guidedArxFit: GuidedArxFit | null = null;
  private guidedArxFitGeneration = -1;
  private guidedArxMessage = "Estime um ARX para preparar a comparação.";
  private guidedArxFitSequence = 0;
  private guidedArxBusy = false;
  private readonly guidedArxButton: HTMLButtonElement | null;
  private readonly guidedArxStatus: HTMLElement | null;

  constructor(options: IdentificationViewOptions) {
    this.shell = options.shell;
    this.container = options.container;

    this.panelEl = this.container.querySelector<HTMLElement>("#identification-workspace-panel");
    this.pipelineBarEl = this.container.querySelector<HTMLElement>("#id-pipeline-bar");
    this.csvInputEl = this.container.querySelector<HTMLTextAreaElement>("#id-csv-input");
    this.csvFileInputEl = this.container.querySelector<HTMLInputElement>("#id-csv-file-input");
    this.trainFractionEl = this.container.querySelector<HTMLInputElement>("#id-train-fraction");
    this.partitionSelectEl = this.container.querySelector<HTMLSelectElement>("#id-chart-partition-select");

    this.arxNaEl = this.container.querySelector<HTMLInputElement>("#id-arx-na");
    this.arxNbEl = this.container.querySelector<HTMLInputElement>("#id-arx-nb");
    this.arxNkEl = this.container.querySelector<HTMLInputElement>("#id-arx-nk");
    this.arxDetrendEl = this.container.querySelector<HTMLSelectElement>("#id-arx-detrend");
    this.subMethodEl = this.container.querySelector<HTMLSelectElement>("#id-sub-method");
    this.subOrderEl = this.container.querySelector<HTMLInputElement>("#id-sub-order");
    this.subHorizonEl = this.container.querySelector<HTMLInputElement>("#id-sub-horizon");

    this.modelsSessionListEl = this.container.querySelector<HTMLElement>("#id-models-session-list");
    this.diagnosticsPanelEl = this.container.querySelector<HTMLElement>("#id-diagnostics-panel");
    this.guidedArxButton = this.container.querySelector<HTMLButtonElement>("#btn-id-compare-arx");
    this.guidedArxStatus = this.container.querySelector<HTMLElement>("#id-guided-arx-status");
    this.subspaceSvdCardEl = this.container.querySelector<HTMLElement>("#id-subspace-svd-card");
    this.responseChartSlotEl = this.container.querySelector<HTMLElement>("#id-response-chart-slot");
    this.residualsChartSlotEl = this.container.querySelector<HTMLElement>("#id-residuals-chart-slot");
    this.responseTableSlotEl = this.container.querySelector<HTMLElement>("#id-response-table-slot");
    this.residualsTableSlotEl = this.container.querySelector<HTMLElement>("#id-residuals-table-slot");

    this.orderFamilyEl = this.container.querySelector<HTMLSelectElement>("#id-order-family");
    this.orderCriterionEl = this.container.querySelector<HTMLSelectElement>("#id-order-criterion");
    this.orderMinEl = this.container.querySelector<HTMLInputElement>("#id-order-min");
    this.orderMaxEl = this.container.querySelector<HTMLInputElement>("#id-order-max");
    this.orderNkEl = this.container.querySelector<HTMLInputElement>("#id-order-nk");
    this.orderResultsEl = this.container.querySelector<HTMLElement>("#id-order-selection-results");

    this.preprocessDetrendEl = this.container.querySelector<HTMLSelectElement>("#id-preprocess-detrend");
    this.preprocessNormalizeEl = this.container.querySelector<HTMLInputElement>("#id-preprocess-normalize");
    this.preprocessResultEl = this.container.querySelector<HTMLElement>("#id-preprocess-result");
    this.splitDatasetResultEl = this.container.querySelector<HTMLElement>("#id-split-dataset-result");
    this.peOrderEl = this.container.querySelector<HTMLInputElement>("#id-pe-order");
    this.pePrecheckResultEl = this.container.querySelector<HTMLElement>("#id-pe-precheck-result");
    this.prbsNSamplesEl = this.container.querySelector<HTMLInputElement>("#id-prbs-n-samples");
    this.prbsDtEl = this.container.querySelector<HTMLInputElement>("#id-prbs-dt");
    this.prbsAmplitudeEl = this.container.querySelector<HTMLInputElement>("#id-prbs-amplitude");
    this.prbsRegLenEl = this.container.querySelector<HTMLInputElement>("#id-prbs-register-length");
    this.prbsSeedEl = this.container.querySelector<HTMLInputElement>("#id-prbs-seed");
    this.prbsResultEl = this.container.querySelector<HTMLElement>("#id-prbs-result");
    this.exportCsvResultEl = this.container.querySelector<HTMLElement>("#id-export-csv-result");

    this.bindEvents();
  }

  private getConfiguredTrainFraction(): number {
    const raw = parseDecimalInput(this.trainFractionEl?.value ?? "0.7");
    return Number.isFinite(raw) ? raw : 0.7;
  }

  private async executeQuickTool(
    toolId: "identification.fit_arx" | "identification.fit_subspace" | "identification.validate_model",
    params?: Record<string, unknown>,
  ): Promise<void> {
    const tabsCtrl = this.shell.getTabsController();
    const lqr = this.shell.getLqrWorkspace();
    const idWorkspace = this.shell.getIdentificationWorkspace();
    const workspace = this.shell.getTypedWorkspace();
    const arx = toolId === "identification.fit_arx";
    const generation = workspace.getSessionGeneration();
    const signature = arx || toolId === "identification.fit_subspace"
      ? ++this.guidedArxFitSequence
      : this.guidedArxFitSequence;
    const training = arx ? workspace.getEffectiveSelection("dataset") : null;
    const holdout = arx ? workspace.getEffectiveSelection("valDataset") : null;
    if (toolId !== "identification.validate_model") {
      this.guidedArxFit = null;
      this.guidedArxMessage = arx ? "Estimando o ARX…" : "Estime um ARX para preparar a comparação.";
      this.renderGuidedArx();
    }

    try {
      if (params && Object.keys(params).length > 0) {
        tabsCtrl.setToolParameters(toolId, params);
      }
      const projectId = lqr.getProjectId();
      const execRev = lqr.getProjectRevision();
      const record = await tabsCtrl.executeTool(toolId, {
        project_id: projectId,
        project_revision: execRev,
        // Bind both references before asynchronous estimation so a user
        // selection made while the worker is running cannot change this fit.
        extraPayload: training && holdout && !equalArxRefs(training.ref, holdout.ref)
          ? { dataset_ref: training.ref, val_dataset_ref: holdout.ref }
          : undefined,
        commitOnSuccess: false,
      });
      if (record.response.status === "failure" || !record.response.result) {
        const err = record.response.error ?? {
          code: "VALIDATION_ERROR" as const,
          message: `Operação '${toolId}' falhou.`,
        };
        throw new ControlLabBridgeError(err.code, err.message, {
          parameters: err.parameters,
          next_step: err.next_step,
          details: err.details,
        });
      }
      if (arx && signature === this.guidedArxFitSequence && !lqr.isFileImportPending() &&
          generation === workspace.getSessionGeneration() &&
          lqr.getProjectId() === projectId && lqr.getProjectRevision() === execRev) {
        const evaluation = readGuidedArxFit(
          record.response.result, training?.object.value ?? null, holdout?.object.value ?? null,
          params?.detrend,
        );
        this.guidedArxFit = evaluation.fit;
        this.guidedArxFitGeneration = generation;
        this.guidedArxMessage = evaluation.reason ?? "";
      }
      idWorkspace.ingestExecutionRecord(record);
      this.renderGuidedArx();
    } catch (err: unknown) {
      if (arx && signature === this.guidedArxFitSequence) {
        this.guidedArxMessage = "A estimação não produziu um ARX para este roteiro.";
        this.renderGuidedArx();
      }
      this.shell.presentError(err);
    }
  }

  private checkGuidedArxSelections(fit: GuidedArxFit): string | null {
    const workspace = this.shell.getTypedWorkspace();
    if (workspace.getSessionGeneration() !== this.guidedArxFitGeneration) {
      return "O Workspace mudou. Estime o ARX novamente nesta sessão.";
    }
    const train = workspace.getEffectiveSelection("dataset");
    const val = workspace.getEffectiveSelection("valDataset");
    if (!train || !val || !equalArxRefs(train.ref, fit.trainRef) ||
        !equalArxRefs(val.ref, fit.holdoutRef)) {
      return "A seleção de treino ou holdout mudou. Estime novamente com as duas revisões escolhidas.";
    }
    return confirmArxHoldout(train.object.value, val.object.value, fit.dt);
  }

  private renderGuidedArx(): void {
    const fit = this.guidedArxFit;
    const incompatible = fit ? this.checkGuidedArxSelections(fit) : this.guidedArxMessage;
    const label = this.guidedArxBusy ? "Validando no holdout e registrando a planta…" :
      incompatible || this.guidedArxMessage ||
      `ARX (na=${fit?.order.na}, nb=${fit?.order.nb}, nk=${fit?.order.nk}) · Tₛ=${fit?.dt} s · ` +
      `treino ${fit?.trainRef.id}#r${fit?.trainRef.revision} · holdout ${fit?.holdoutRef.id}#r${fit?.holdoutRef.revision}.`;
    if (this.guidedArxButton) {
      this.guidedArxButton.disabled = this.guidedArxBusy || !fit || !!incompatible;
    }
    if (this.guidedArxStatus && this.guidedArxStatus.textContent !== label) {
      this.guidedArxStatus.textContent = label;
    }
  }

  private async compareGuidedArx(): Promise<void> {
    const fit = this.guidedArxFit;
    if (!fit || this.guidedArxBusy || this.checkGuidedArxSelections(fit)) return;
    const workspace = this.shell.getTypedWorkspace();
    const project = this.shell.getLqrWorkspace();
    const projectId = project.getProjectId();
    const projectRevision = project.getProjectRevision();
    const assertCurrent = (): void => {
      if (this.guidedArxFit !== fit || project.isFileImportPending() || project.getProjectId() !== projectId ||
          project.getProjectRevision() !== projectRevision || this.checkGuidedArxSelections(fit)) {
        throw new ControlLabBridgeError("VALIDATION_ERROR",
          "A sessão ou as partições mudaram. Confirme as revisões antes de preparar o ensaio.");
      }
    };

    this.guidedArxBusy = true;
    this.guidedArxMessage = "";
    this.renderGuidedArx();
    try {
      const alreadyRegistered = workspace.getRegisteredObject(fit.ref);
      if (!alreadyRegistered) {
        await workspace.registerTypedObject(fit.model, { source: "identified_result" });
      } else if (computeCanonicalSha256(alreadyRegistered.value) !== computeCanonicalSha256(fit.model)) {
        throw new ControlLabBridgeError("VALIDATION_ERROR",
          "A revisão registrada não corresponde ao ARX estimado neste roteiro.");
      }
      assertCurrent();
      const record = await this.shell.getTabsController().executeTool("identification.validate_model", {
        project_id: projectId, project_revision: projectRevision, commitOnSuccess: false,
        extraPayload: { model_ref: fit.ref, train_dataset_ref: fit.trainRef, val_dataset_ref: fit.holdoutRef },
      });
      assertCurrent();
      const { response } = record;
      if ((response.status !== "success" && response.status !== "warning") || !response.result) {
        throw new ControlLabBridgeError(
          response.error?.code ?? "VALIDATION_ERROR",
          response.error?.message ?? "Não foi possível validar o ARX no holdout.",
        );
      }
      const validated = requireValidatedArxResult(response.result, fit);
      const registered = await workspace.registerTypedObject(validated, { source: "identified_result" });
      assertCurrent();
      this.shell.getIdentificationWorkspace().ingestExecutionRecord(record);
      const ref = { id: registered.id, revision: registered.revision };
      const reused = await workspace.reuseModel({ sourceRef: ref, targetKind: "StateSpace" });
      assertCurrent();
      if (!equalArxRefs(reused.sourceRef, ref)) {
        throw new ControlLabBridgeError("VALIDATION_ERROR", "A conversão retornou outra revisão do ARX.");
      }
      requireExperimentPlant(reused.derivedModel, fit.dt);
      const plant = await workspace.registerTypedObject(reused.derivedModel, { source: "derived_reuse" });
      assertCurrent();
      this.guidedArxMessage = `ARX validado sem reestimar; planta ${plant.id}#r${plant.revision} · Tₛ=${fit.dt} s.`;
      (this.guidedArxButton ?? this.container).dispatchEvent(new CustomEvent("controllab:open-comparison", {
        detail: { plantKey: plant.key }, bubbles: true,
      }));
    } catch (err: unknown) {
      this.guidedArxMessage = err instanceof Error ? err.message : "Não foi possível preparar o ensaio ARX.";
      this.shell.presentError(err);
    } finally {
      this.guidedArxBusy = false;
      this.renderGuidedArx();
    }
  }

  private bindEvents(): void {
    const idWorkspace = this.shell.getIdentificationWorkspace();

    this.guidedArxButton?.addEventListener("click", () => {
      void this.compareGuidedArx();
    });

    this.csvFileInputEl?.addEventListener("change", () => {
      const files = (this.csvFileInputEl as unknown as { files?: FileList })?.files;
      const file = files?.[0];
      if (!file) return;
      void readUploadedTextFile(file)
        .then((txt) => {
          if (this.csvInputEl) {
            this.csvInputEl.value = txt;
          }
          this.shell
            .getAnnouncer()
            .announce(`Arquivo CSV '${file.name ?? "dataset.csv"}' carregado na Etapa 1.`, "polite", "status");
        })
        .catch((err: unknown) => {
          this.shell.presentError(err);
        });
    });

    this.container
      .querySelector<HTMLElement>('[data-action="id-import-csv"]')
      ?.addEventListener("click", () => {
        const csvRaw = this.csvInputEl?.value ?? "";
        void idWorkspace
          .importCsvDataset(csvRaw, {
            splitTrainHoldout: true,
            trainFraction: this.getConfiguredTrainFraction(),
          })
          .catch((err: unknown) => {
            this.shell.presentError(err);
          });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-load-prbs"]')
      ?.addEventListener("click", () => {
        void idWorkspace
          .loadBenchmarkDataset({
            preset: "prbs",
            splitTrainHoldout: true,
            trainFraction: this.getConfiguredTrainFraction(),
          })
          .catch((err: unknown) => {
            this.shell.presentError(err);
          });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-load-const-pe"]')
      ?.addEventListener("click", () => {
        void idWorkspace
          .loadBenchmarkDataset({
            preset: "constant_input",
            splitTrainHoldout: true,
            trainFraction: this.getConfiguredTrainFraction(),
          })
          .catch((err: unknown) => {
            this.shell.presentError(err);
          });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-split-dataset"]')
      ?.addEventListener("click", () => {
        void this.handleSplitDataset().catch((err: unknown) => {
          this.shell.presentError(err);
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-preprocess-dataset"]')
      ?.addEventListener("click", () => {
        void this.handlePreprocessDataset().catch((err: unknown) => {
          this.shell.presentError(err);
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-check-pe"]')
      ?.addEventListener("click", () => {
        void this.handleCheckPe().catch((err: unknown) => {
          this.shell.presentError(err);
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-generate-prbs"]')
      ?.addEventListener("click", () => {
        void this.handleGeneratePrbs().catch((err: unknown) => {
          this.shell.presentError(err);
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-export-csv"]')
      ?.addEventListener("click", () => {
        void this.handleExportCsv().catch((err: unknown) => {
          this.shell.presentError(err);
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-select-order"]')
      ?.addEventListener("click", () => {
        void this.handleSelectModelOrder().catch((err: unknown) => {
          this.shell.presentError(err);
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-svd-probe"]')
      ?.addEventListener("click", () => {
        const method = this.subMethodEl?.value === "n4sid" ? "n4sid" : "moesp";
        const order = parseDecimalInput(this.subOrderEl?.value ?? "2");
        const horizon = parseDecimalInput(this.subHorizonEl?.value ?? "8");
        void this.executeQuickTool("identification.fit_subspace", {
          method,
          order: Number.isFinite(order) ? Math.max(1, Math.floor(order)) : 2,
          horizon: Number.isFinite(horizon) ? Math.max(2, Math.floor(horizon)) : 8,
        });
      });

    this.partitionSelectEl?.addEventListener("change", () => {
      idWorkspace.setActivePartitionView(
        this.partitionSelectEl?.value === "train" ? "train" : "validation",
      );
    });

    this.container
      .querySelector<HTMLElement>('[data-action="id-fit-arx"]')
      ?.addEventListener("click", () => {
        const na = parseDecimalInput(this.arxNaEl?.value ?? "2");
        const nb = parseDecimalInput(this.arxNbEl?.value ?? "2");
        const nk = parseDecimalInput(this.arxNkEl?.value ?? "1");
        const detrend = (this.arxDetrendEl?.value ?? "none") as "none" | "mean" | "linear";
        void this.executeQuickTool("identification.fit_arx", {
          na: Number.isFinite(na) ? Math.floor(na) : 2,
          nb: Number.isFinite(nb) ? Math.floor(nb) : 2,
          nk: Number.isFinite(nk) ? Math.floor(nk) : 1,
          detrend,
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-fit-subspace"]')
      ?.addEventListener("click", () => {
        const method = this.subMethodEl?.value === "n4sid" ? "n4sid" : "moesp";
        const order = parseDecimalInput(this.subOrderEl?.value ?? "2");
        const horizon = parseDecimalInput(this.subHorizonEl?.value ?? "8");
        void this.executeQuickTool("identification.fit_subspace", {
          method,
          order: Number.isFinite(order) ? Math.floor(order) : 2,
          horizon: Number.isFinite(horizon) ? Math.floor(horizon) : 8,
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-validate-model"]')
      ?.addEventListener("click", () => {
        void idWorkspace
          .validateModel({ autoRegisterPendingIfNeeded: true })
          .catch((err: unknown) => {
            this.shell.presentError(err);
          });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-reuse-to-lqr"]')
      ?.addEventListener("click", () => {
        void idWorkspace
          .reuseIdentifiedModel({
            targetKind: "StateSpace",
            registerIdentifiedIfPending: true,
            registerDerived: true,
            applyToDestination: "lqr",
          })
          .catch((err: unknown) => {
            this.shell.presentError(err);
          });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="id-reuse-to-siso"]')
      ?.addEventListener("click", () => {
        void idWorkspace
          .reuseIdentifiedModel({
            targetKind: "native",
            registerIdentifiedIfPending: true,
            registerDerived: true,
            applyToDestination: "siso_frequency",
          })
          .catch((err: unknown) => {
            this.shell.presentError(err);
          });
      });
  }

  private syncSessionModels(activeReport: IdentificationReportView | null): void {
    if (!activeReport) return;
    const key = `${activeReport.request_id}:${activeReport.recorded_at}`;
    if (key === this.lastIngestedKey) return;
    this.lastIngestedKey = key;

    if (activeReport.operation === "identification.validate_model" && activeReport.model_ref) {
      const existing = this.sessionModels.find(
        (m) =>
          m.report.model_ref?.id === activeReport.model_ref?.id &&
          m.report.model_ref?.revision === activeReport.model_ref?.revision,
      );
      if (existing) {
        existing.report = activeReport;
        this.activeFocusedEntryId = existing.entryId;
        return;
      }
    }

    const entryId = `id-model-${this.sessionModels.length + 1}-${activeReport.request_id}`;
    this.sessionModels.push({
      entryId,
      label: buildSessionEntryLabel(activeReport),
      report: activeReport,
      checkedForCompare: true,
    });
    this.activeFocusedEntryId = entryId;
  }

  private updatePipelineBar(activeReport: IdentificationReportView | null): void {
    if (!this.pipelineBarEl) return;
    const typed = this.shell.getTypedWorkspace();
    const hasDataset = typed.getEffectiveSelection("dataset") !== null;
    const hasModel = activeReport !== null || this.sessionModels.length > 0;
    const hasValidation = activeReport?.validation_metrics !== null && activeReport?.validation_metrics !== undefined;

    const states: Record<string, "pending" | "active" | "done"> = {
      "1": hasDataset ? "done" : "active",
      "2": hasModel ? "done" : hasDataset ? "active" : "pending",
      "3": hasValidation ? "active" : hasModel ? "active" : "pending",
    };

    const steps = Array.from(this.pipelineBarEl.querySelectorAll<HTMLElement>("[data-pipeline-step]"));
    for (const step of steps) {
      const num = step.getAttribute("data-pipeline-step");
      if (num && states[num]) {
        step.setAttribute("data-step-state", states[num]);
      }
    }
  }

  private renderSessionModelsBoard(decimals: number): void {
    if (!this.modelsSessionListEl) return;

    const boardKey = JSON.stringify({
      decimals,
      active: this.activeFocusedEntryId,
      items: this.sessionModels.map((m) => [
        m.entryId,
        m.checkedForCompare,
        m.report.request_id,
        m.report.validation_metrics?.free_simulation.fit_percent,
      ]),
    });
    if (boardKey === this.lastBoardRenderKey) return;
    this.lastBoardRenderKey = boardKey;

    if (this.sessionModels.length === 0) {
      this.modelsSessionListEl.innerHTML = `<p class="dock-empty">Nenhum modelo estimado nesta sessão ainda. Carregue dados na Etapa 1 e clique em "Estimar ARX" ou "Estimar Subespaços".</p>`;
      return;
    }

    const fmt = (v: number | null | undefined) =>
      typeof v === "number" && Number.isFinite(v) ? formatNumericDisplay(v, decimals) : "N/D";

    const cardsHtml = this.sessionModels
      .map((entry) => {
        const rep = entry.report;
        const valM = rep.validation_metrics;
        const trM = rep.train_metrics;
        const freeFit = fmt(valM?.free_simulation.fit_percent ?? trM?.free_simulation.fit_percent);
        const freeRmse = fmt(valM?.free_simulation.rmse ?? trM?.free_simulation.rmse);
        const oneStepFit = fmt(valM?.one_step_prediction.fit_percent ?? trM?.one_step_prediction.fit_percent);
        const oneStepRmse = fmt(valM?.one_step_prediction.rmse ?? trM?.one_step_prediction.rmse);
        const aicStr = fmt(rep.information_criteria.aic);
        const peBad = rep.excitation.pe_satisfied === false || rep.excitation.rank_deficient;
        const peBadge = peBad
          ? `<span class="badge badge-approximate" data-pe-badge="insufficient">PE Insuficiente</span>`
          : `<span class="badge badge-exact" data-pe-badge="satisfied">PE OK</span>`;
        const refText = rep.model_ref ? `${rep.model_ref.id}#r${rep.model_ref.revision}` : rep.algorithm;
        const isFocused = entry.entryId === this.activeFocusedEntryId;

        return [
          `<div class="id-model-card${isFocused ? " id-model-card-active" : ""}" data-session-model-id="${escapeHtml(entry.entryId)}">`,
          `<div class="id-model-card-head">`,
          `<label class="id-model-check-label">`,
          `<input type="checkbox" class="id-model-compare-checkbox" data-action="id-toggle-compare-model" data-entry-id="${escapeHtml(entry.entryId)}"${entry.checkedForCompare ? " checked" : ""} aria-label="Comparar ${escapeHtml(entry.label)}" />`,
          `<strong>${escapeHtml(entry.label)}</strong>`,
          `</label>`,
          `<span class="id-model-ref-code">${escapeHtml(refText)}</span>`,
          peBadge,
          `</div>`,
          `<div class="id-model-metrics-grid">`,
          `<span><strong>Simulação Livre (Holdout):</strong> FIT=${escapeHtml(freeFit)}% (RMSE=${escapeHtml(freeRmse)})</span>`,
          `<span><strong>Previsão 1-Passo (Holdout):</strong> FIT=${escapeHtml(oneStepFit)}% (RMSE=${escapeHtml(oneStepRmse)})</span>`,
          `<span><strong>AIC:</strong> ${escapeHtml(aicStr)} | <strong>dt:</strong> ${escapeHtml(String(rep.dt ?? "N/D"))} s</span>`,
          `</div>`,
          `<div class="panel-actions">`,
          `<button type="button" class="touch-control btn-secondary btn-small" data-action="id-focus-session-model" data-entry-id="${escapeHtml(entry.entryId)}">Inspecionar</button>`,
          `<button type="button" class="touch-control btn-secondary btn-small" data-action="id-card-promote-siso" data-entry-id="${escapeHtml(entry.entryId)}">Projetar SISO →</button>`,
          `<button type="button" class="touch-control btn-secondary btn-small" data-action="id-card-promote-lqr" data-entry-id="${escapeHtml(entry.entryId)}">Enviar SS/LQR →</button>`,
          `</div>`,
          `</div>`,
        ].join("");
      })
      .join("");

    const compared = this.sessionModels.filter((m) => m.checkedForCompare);
    const compareTableHtml =
      compared.length > 1
        ? [
            `<div class="id-compare-table-wrap">`,
            `<table class="accessible-data-table" aria-label="Comparação de modelos selecionados">`,
            `<thead><tr><th scope="col">Modelo</th><th scope="col">Sim. Livre (Holdout) FIT%</th><th scope="col">Previsão 1-Passo (Holdout) FIT%</th><th scope="col">AIC</th><th scope="col">Excitação (PE)</th></tr></thead>`,
            `<tbody>`,
            ...compared.map((entry) => {
              const rep = entry.report;
              const peOk = !(rep.excitation.pe_satisfied === false || rep.excitation.rank_deficient);
              return `<tr><th scope="row">${escapeHtml(entry.label)}</th><td>${escapeHtml(fmt(rep.validation_metrics?.free_simulation.fit_percent))}%</td><td>${escapeHtml(fmt(rep.validation_metrics?.one_step_prediction.fit_percent))}%</td><td>${escapeHtml(fmt(rep.information_criteria.aic))}</td><td>${peOk ? "OK" : "Insuficiente"}</td></tr>`;
            }),
            `</tbody></table></div>`,
          ].join("")
        : "";

    this.modelsSessionListEl.innerHTML = cardsHtml + compareTableHtml;

    for (const cb of Array.from(
      this.modelsSessionListEl.querySelectorAll<HTMLInputElement>('[data-action="id-toggle-compare-model"]'),
    )) {
      cb.addEventListener("change", () => {
        const id = cb.getAttribute("data-entry-id");
        const found = this.sessionModels.find((m) => m.entryId === id);
        if (found) {
          found.checkedForCompare = cb.checked;
          this.lastBoardRenderKey = "";
          this.renderSessionModelsBoard(decimals);
        }
      });
    }

    for (const btn of Array.from(
      this.modelsSessionListEl.querySelectorAll<HTMLElement>('[data-action="id-focus-session-model"]'),
    )) {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-entry-id");
        const found = this.sessionModels.find((m) => m.entryId === id);
        if (found) {
          this.activeFocusedEntryId = found.entryId;
          if (found.report.model_ref) {
            try {
              this.shell.getTypedWorkspace().selectRef("validationModel", found.report.model_ref, {
                allowHistoricalDowngrade: true,
              });
            } catch {
              // ignore if model is pending
            }
          }
          this.lastBoardRenderKey = "";
          this.render();
        }
      });
    }

    for (const btn of Array.from(
      this.modelsSessionListEl.querySelectorAll<HTMLElement>('[data-action="id-card-promote-siso"]'),
    )) {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-entry-id");
        const found = this.sessionModels.find((m) => m.entryId === id);
        const ref = found?.report.model_ref;
        if (ref) {
          try {
            this.shell.getTypedWorkspace().selectRef("reuseSource", ref, {
              allowHistoricalDowngrade: true,
            });
          } catch {
            // Model may still be pending registration; reuseIdentifiedModel handles pending
          }
        }
        void this.shell
          .getIdentificationWorkspace()
          .reuseIdentifiedModel({
            targetKind: "native",
            registerIdentifiedIfPending: true,
            registerDerived: true,
            applyToDestination: "siso_frequency",
          })
          .catch((err: unknown) => this.shell.presentError(err));
      });
    }

    for (const btn of Array.from(
      this.modelsSessionListEl.querySelectorAll<HTMLElement>('[data-action="id-card-promote-lqr"]'),
    )) {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-entry-id");
        const found = this.sessionModels.find((m) => m.entryId === id);
        const ref = found?.report.model_ref;
        if (ref) {
          try {
            this.shell.getTypedWorkspace().selectRef("reuseSource", ref, {
              allowHistoricalDowngrade: true,
            });
          } catch {
            // Model may still be pending registration; reuseIdentifiedModel handles pending
          }
        }
        void this.shell
          .getIdentificationWorkspace()
          .reuseIdentifiedModel({
            targetKind: "StateSpace",
            registerIdentifiedIfPending: true,
            registerDerived: true,
            applyToDestination: "lqr",
          })
          .catch((err: unknown) => this.shell.presentError(err));
      });
    }
  }

  public getSessionModels(): readonly SessionIdentifiedModelEntry[] {
    return this.sessionModels;
  }

  private buildRpcContext(prefix = "id-ph15"): { request_id: string; project_id: string; project_revision: number } {
    const lqr = this.shell.getLqrWorkspace();
    return {
      request_id: `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      project_id: lqr.getProjectId(),
      project_revision: lqr.getProjectRevision(),
    };
  }

  private async invokePhase15Rpc<TResult extends Record<string, unknown>>(
    operation: string,
    payload: Record<string, unknown>,
  ): Promise<RpcResponse & { result: TResult | null }> {
    const client = this.shell.getClient();
    const ctx = this.buildRpcContext();
    let response: RpcResponse;
    if (operation === "identification.select_model_order" && typeof client.selectModelOrder === "function") {
      response = await client.selectModelOrder(ctx, payload as never, { commitOnSuccess: false });
    } else if (operation === "identification.preprocess_dataset" && typeof client.preprocessDataset === "function") {
      response = await client.preprocessDataset(ctx, payload as never, { commitOnSuccess: false });
    } else if (operation === "identification.split_train_validation" && typeof client.splitTrainValidation === "function") {
      response = await client.splitTrainValidation(ctx, payload as never, { commitOnSuccess: false });
    } else if (
      operation === "identification.check_persistence_of_excitation" &&
      typeof client.checkPersistenceOfExcitation === "function"
    ) {
      response = await client.checkPersistenceOfExcitation(ctx, payload as never, { commitOnSuccess: false });
    } else if (operation === "identification.generate_prbs" && typeof client.generatePrbs === "function") {
      response = await client.generatePrbs(ctx, payload as never, { commitOnSuccess: false });
    } else if (operation === "io.dataset_to_csv" && typeof client.datasetToCsv === "function") {
      response = await client.datasetToCsv(ctx, payload as never, { commitOnSuccess: false });
    } else {
      response = await client.execute(
        {
          api_version: RPC_API_VERSION,
          request_id: `id-ph15-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
          project_id: ctx.project_id,
          project_revision: ctx.project_revision,
          operation,
          payload,
          options: {},
          timeout_policy: { hard_timeout_ms: 60000, cancel_on_supersede: false },
        },
        { commitOnSuccess: false },
      );
    }

    if (response.status === "failure" || !response.result) {
      const err = response.error ?? {
        code: "VALIDATION_ERROR" as const,
        message: `Operação '${operation}' falhou.`,
      };
      throw new ControlLabBridgeError(err.code, err.message, {
        parameters: err.parameters,
        next_step: err.next_step,
        details: err.details,
      });
    }
    return response as RpcResponse & { result: TResult | null };
  }

  private requireSelectedDataset(): { ref: { id: string; revision: number }; value: Record<string, unknown> } {
    const sel = this.shell.getTypedWorkspace().getEffectiveSelection("dataset");
    if (!sel || sel.object.kind !== "Dataset") {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        "Selecione ou importe um Dataset na Etapa 1 antes de executar esta operação.",
      );
    }
    return { ref: sel.ref, value: sel.object.value };
  }

  private async handlePreprocessDataset(): Promise<void> {
    const ds = this.requireSelectedDataset();
    const detrendMode = (this.preprocessDetrendEl?.value ?? "mean") as "none" | "mean" | "linear";
    const normalize = this.preprocessNormalizeEl?.checked === true;
    const resp = await this.invokePhase15Rpc<PreprocessDatasetResult>("identification.preprocess_dataset", {
      dataset_ref: ds.ref,
      detrend_mode: detrendMode,
      normalize,
    });
    const res = resp.result!;
    let registeredId =
      (isPlainObject(res.dataset_ref) && typeof res.dataset_ref.id === "string" ? res.dataset_ref.id : null) ??
      (isPlainObject(res.dataset) && typeof res.dataset.id === "string" ? res.dataset.id : `${ds.ref.id}-pre`);
    if (isCanonicalDatasetDto(res.dataset)) {
      const reg = await this.shell.getTypedWorkspace().registerTypedObject(res.dataset, {
        persistToIndexedDB: true,
        selectRole: "dataset",
      });
      registeredId = `${reg.id}#r${reg.revision}`;
    }
    if (this.preprocessResultEl) {
      this.preprocessResultEl.innerHTML = `<span class="badge badge-stable">Pré-processado</span> Dataset <code>${escapeHtml(registeredId)}</code> · detrend=<code>${escapeHtml(detrendMode)}</code> · normalize=<code>${escapeHtml(String(normalize))}</code>`;
    }
    this.shell
      .getAnnouncer()
      .announce(`Dataset pré-processado (${registeredId}, detrend=${detrendMode}).`, "polite", "status");
  }

  private async handleSplitDataset(): Promise<void> {
    const ds = this.requireSelectedDataset();
    const trainRatio = this.getConfiguredTrainFraction();
    const idWorkspace = this.shell.getIdentificationWorkspace();

    const resp = await this.invokePhase15Rpc<SplitTrainValidationResult>("identification.split_train_validation", {
      dataset_ref: ds.ref,
      train_ratio: trainRatio,
    });
    const res = resp.result!;
    const meta = (isPlainObject(res.split_metadata) ? res.split_metadata : isPlainObject(res.split_info) ? res.split_info : {}) as Record<string, unknown>;
    let nTrain = typeof meta.n_train === "number" ? meta.n_train : null;
    let nVal = typeof meta.n_val === "number" ? meta.n_val : null;
    let trainLabel =
      (isPlainObject(res.train_dataset_ref) && typeof res.train_dataset_ref.id === "string" ? res.train_dataset_ref.id : null) ??
      `${ds.ref.id}-train`;
    let valLabel =
      (isPlainObject(res.val_dataset_ref) && typeof res.val_dataset_ref.id === "string" ? res.val_dataset_ref.id : null) ??
      `${ds.ref.id}-val`;

    if (isCanonicalDatasetDto(res.train_dataset) && isCanonicalDatasetDto(res.val_dataset)) {
      const trReg = await this.shell.getTypedWorkspace().registerTypedObject(res.train_dataset, {
        persistToIndexedDB: true,
        selectRole: "dataset",
      });
      const vaReg = await this.shell.getTypedWorkspace().registerTypedObject(res.val_dataset, {
        persistToIndexedDB: true,
        selectRole: "valDataset",
      });
      trainLabel = `${trReg.id}#r${trReg.revision}`;
      valLabel = `${vaReg.id}#r${vaReg.revision}`;
    } else {
      const fallback = await idWorkspace.splitSelectedDatasetTrainHoldout({ trainFraction: trainRatio });
      nTrain = nTrain ?? fallback.trainSamples;
      nVal = nVal ?? fallback.valSamples;
      trainLabel = `${fallback.trainDataset.id}#r${fallback.trainDataset.revision}`;
      valLabel = `${fallback.valDataset.id}#r${fallback.valDataset.revision}`;
    }

    if (this.splitDatasetResultEl) {
      this.splitDatasetResultEl.innerHTML = `<span class="badge badge-stable">Particionado</span> Treino: <code>${escapeHtml(trainLabel)}</code> (n_train=<code>${escapeHtml(String(nTrain ?? "N/D"))}</code>) · Validação: <code>${escapeHtml(valLabel)}</code> (n_val=<code>${escapeHtml(String(nVal ?? "N/D"))}</code>)`;
    }
    this.shell
      .getAnnouncer()
      .announce(`Dataset particionado: treino=${nTrain ?? "?"} amostras, validação=${nVal ?? "?"} amostras.`, "polite", "status");
  }

  private async handleCheckPe(): Promise<void> {
    const ds = this.requireSelectedDataset();
    const rawOrder = parseDecimalInput(this.peOrderEl?.value ?? "4");
    const order = Number.isFinite(rawOrder) ? Math.max(1, Math.floor(rawOrder)) : 4;
    const resp = await this.invokePhase15Rpc<CheckPersistenceOfExcitationResult>(
      "identification.check_persistence_of_excitation",
      {
        dataset_ref: ds.ref,
        order,
      },
    );
    const res = resp.result!;
    const decimals = this.shell.getDisplayDecimals();
    const passed = res.is_persistently_exciting === true;
    const badge = passed
      ? `<span class="badge badge-stable" data-pe-precheck="passed">PE Satisfeita</span>`
      : `<span class="badge badge-experimental" data-pe-precheck="failed">PE Insuficiente</span>`;
    const numRank = typeof res.numerical_rank === "number" ? String(Math.round(res.numerical_rank)) : "N/D";
    const maxOrd = typeof res.max_order_satisfied === "number" ? String(Math.round(res.max_order_satisfied)) : "N/D";
    const cond =
      typeof res.condition_number === "number" && Number.isFinite(res.condition_number)
        ? formatNumericDisplay(res.condition_number, decimals)
        : "N/D";

    if (this.pePrecheckResultEl) {
      this.pePrecheckResultEl.innerHTML = [
        badge,
        ` <span>Ordem testada: <code>${escapeHtml(String(order))}</code></span>`,
        ` · <span>Posto numérico: <code>${escapeHtml(numRank)}</code></span>`,
        ` · <span>Ordem máx. PE: <code>${escapeHtml(maxOrd)}</code></span>`,
        ` · <span>κ: <code>${escapeHtml(cond)}</code></span>`,
      ].join("");
    }
    this.shell
      .getAnnouncer()
      .announce(`Checagem PE (ordem ${order}): ${passed ? "satisfeita" : "insuficiente"}.`, "polite", "status");
  }

  private async handleGeneratePrbs(): Promise<void> {
    const nSamples = Math.max(16, Math.floor(parseDecimalInput(this.prbsNSamplesEl?.value ?? "128") || 128));
    const dt = parseDecimalInput(this.prbsDtEl?.value ?? "0.1");
    const amplitude = parseDecimalInput(this.prbsAmplitudeEl?.value ?? "1");
    const registerLength = Math.max(2, Math.min(16, Math.floor(parseDecimalInput(this.prbsRegLenEl?.value ?? "7") || 7)));
    const seedRaw = this.prbsSeedEl?.value?.trim() ?? "";
    const seed = seedRaw.length > 0 && Number.isFinite(Number(seedRaw)) ? Math.floor(Number(seedRaw)) : 42;
    const datasetId = `ds-prbs-${nSamples}-s${seed}`;

    const resp = await this.invokePhase15Rpc<GeneratePrbsResult>("identification.generate_prbs", {
      n_samples: nSamples,
      dt: Number.isFinite(dt) && dt > 0 ? dt : 0.1,
      amplitude: Number.isFinite(amplitude) && amplitude > 0 ? amplitude : 1.0,
      register_length: registerLength,
      seed,
      dataset_id: datasetId,
    });
    const res = resp.result!;
    const dto = buildDatasetDtoFromPrbsResult(res);
    const reg = await this.shell.getTypedWorkspace().registerTypedObject(dto, {
      persistToIndexedDB: true,
      selectRole: "dataset",
    });

    if (this.prbsResultEl) {
      this.prbsResultEl.innerHTML = `<span class="badge badge-stable">PRBS Gerado</span> Dataset <code>${escapeHtml(reg.id)}#r${reg.revision}</code> (N=<code>${escapeHtml(String(res.n_samples ?? nSamples))}</code>, dt=<code>${escapeHtml(String(res.dt ?? dt))}</code> s, LFSR=<code>${escapeHtml(String(res.register_length ?? registerLength))}</code> bits)`;
    }
    this.shell
      .getAnnouncer()
      .announce(`Dataset PRBS '${reg.id}' gerado e selecionado no Workspace.`, "polite", "status");
  }

  private async handleExportCsv(): Promise<void> {
    const ds = this.requireSelectedDataset();
    const resp = await this.invokePhase15Rpc<DatasetToCsvResult>("io.dataset_to_csv", {
      dataset_ref: ds.ref,
      delimiter: ",",
      include_metadata_comments: true,
      filename: `${ds.ref.id}.csv`,
    });
    const res = resp.result!;
    const filename = typeof res.filename === "string" && res.filename.trim() ? res.filename.trim() : `${ds.ref.id}.csv`;
    const csvText = typeof res.csv_text === "string" ? res.csv_text : "";
    const doc = this.container.ownerDocument ?? (typeof document !== "undefined" ? document : null);
    triggerCsvTextDownload(csvText, filename, doc);

    if (this.exportCsvResultEl) {
      this.exportCsvResultEl.innerHTML = `<span class="badge badge-stable">CSV Exportado</span> Arquivo <code>${escapeHtml(filename)}</code> (<code>${escapeHtml(String(res.n_samples ?? 0))}</code> amostras)`;
    }
    this.shell
      .getAnnouncer()
      .announce(`Dataset exportado em CSV (${filename}).`, "polite", "status");
  }

  private async handleSelectModelOrder(): Promise<void> {
    const ds = this.requireSelectedDataset();
    const valSel = this.shell.getTypedWorkspace().getEffectiveSelection("valDataset");
    const rawFamily = this.orderFamilyEl?.value ?? "arx";
    const isSubspace = rawFamily === "subspace" || rawFamily === "subspace_moesp" || rawFamily === "subspace_n4sid";
    const family = isSubspace ? "subspace" : rawFamily === "oe" ? "oe" : "arx";
    const subspaceMethod = rawFamily === "subspace_n4sid" ? "n4sid" : "moesp";
    const criterion = this.orderCriterionEl?.value ?? "bic";

    const minOrd = Math.max(1, Math.floor(parseDecimalInput(this.orderMinEl?.value ?? "1") || 1));
    const maxOrd = Math.max(minOrd, Math.floor(parseDecimalInput(this.orderMaxEl?.value ?? "5") || 5));
    const nkVal = Math.max(0, Math.floor(parseDecimalInput(this.orderNkEl?.value ?? "1") || 1));
    const range = Array.from({ length: maxOrd - minOrd + 1 }, (_, i) => minOrd + i);

    const payload: Record<string, unknown> = {
      dataset_ref: ds.ref,
      family,
      criterion,
      ...(valSel?.object.kind === "Dataset" ? { val_dataset_ref: valSel.ref } : {}),
    };

    if (family === "subspace") {
      payload.subspace_method = subspaceMethod;
      payload.order_range = range;
      const horizonVal = Math.max(maxOrd + 2, Math.floor(parseDecimalInput(this.subHorizonEl?.value ?? "8") || 8));
      payload.horizon = horizonVal;
    } else if (family === "oe") {
      payload.nb_range = range;
      payload.nf_range = range;
      payload.nk_range = [nkVal];
    } else {
      payload.na_range = range;
      payload.nb_range = range;
      payload.nk_range = [nkVal];
    }

    const resp = await this.invokePhase15Rpc<SelectModelOrderResult>("identification.select_model_order", payload);
    this.lastOrderSelectionResult = resp.result;
    this.renderOrderSelectionResults();
    this.shell
      .getAnnouncer()
      .announce(`Seleção automática de ordem (${family.toUpperCase()} / ${criterion.toUpperCase()}) concluída.`, "polite", "status");
  }

  private renderOrderSelectionResults(): void {
    if (!this.orderResultsEl) return;
    const res = this.lastOrderSelectionResult;
    if (!res) {
      this.orderResultsEl.innerHTML = "";
      return;
    }
    const decimals = this.shell.getDisplayDecimals();
    const fmt = (v: unknown): string =>
      typeof v === "number" && Number.isFinite(v) ? formatNumericDisplay(v, decimals) : "N/D";
    const fmtInt = (v: unknown): string =>
      typeof v === "number" && Number.isFinite(v) ? String(Math.round(v)) : "N/D";

    const rows = Array.isArray(res.candidates)
      ? res.candidates
      : Array.isArray(res.table)
        ? res.table
        : [];
    const family = typeof res.family === "string" ? res.family : "arx";
    const criterion = typeof res.criterion === "string" ? res.criterion.toUpperCase() : "BIC";
    const bestOrder = res.best_order;

    const formatOrderSpec = (item: Record<string, unknown> | number | null | undefined): string => {
      if (typeof item === "number") return `n=${item}`;
      if (!isPlainObject(item)) return "N/D";
      if (typeof item.order === "number") {
        const m = typeof item.method === "string" ? item.method.toUpperCase() : "SUBSPACE";
        return `${m}(n=${item.order})`;
      }
      if (typeof item.nf === "number") {
        return `OE(nb=${item.nb ?? "?"}, nf=${item.nf}, nk=${item.nk ?? 1})`;
      }
      return `ARX(na=${item.na ?? "?"}, nb=${item.nb ?? "?"}, nk=${item.nk ?? 1})`;
    };

    const isBestRow = (cand: Record<string, unknown>): boolean => {
      if (typeof bestOrder === "number") {
        return cand.order === bestOrder || cand.na === bestOrder;
      }
      if (!isPlainObject(bestOrder)) return false;
      const keys = ["na", "nb", "nf", "nk", "order", "method"] as const;
      const presentKeys = keys.filter((k) => bestOrder[k] !== undefined);
      if (presentKeys.length === 0) return false;
      return presentKeys.every((k) => cand[k] === bestOrder[k]);
    };

    const bestLabel = formatOrderSpec(bestOrder);
    const bodyRowsHtml = rows
      .map((cand) => {
        const best = isBestRow(cand);
        const label = formatOrderSpec(cand);
        const nParams = cand.n_params ?? cand.n_parameters;
        return [
          `<tr${best ? ' class="id-order-row-best" data-best-order="true"' : ""}>`,
          `<th scope="row">${escapeHtml(label)}${best ? ' <span class="badge badge-stable">Recomendado</span>' : ""}</th>`,
          `<td class="tabular-num">${escapeHtml(fmt(cand.aic))}</td>`,
          `<td class="tabular-num">${escapeHtml(fmt(cand.aicc))}</td>`,
          `<td class="tabular-num">${escapeHtml(fmt(cand.bic ?? cand.mdl))}</td>`,
          `<td class="tabular-num">${escapeHtml(fmt(cand.fpe))}</td>`,
          `<td class="tabular-num">${escapeHtml(fmtInt(nParams))}</td>`,
          `</tr>`,
        ].join("");
      })
      .join("");

    this.orderResultsEl.innerHTML = [
      `<div class="id-order-summary-bar">`,
      `<span><strong>Melhor ordem (${escapeHtml(family.toUpperCase())} · ${escapeHtml(criterion)}):</strong> <code>${escapeHtml(bestLabel)}</code> (valor=<code>${escapeHtml(fmt(res.best_criterion_value))}</code>)</span>`,
      `<button type="button" id="btn-id-apply-best-order" class="touch-control btn-primary btn-small" data-action="id-apply-best-order">Aplicar Melhor Ordem</button>`,
      `</div>`,
      `<details id="id-order-selection-table-details" class="id-order-table-details">`,
      `<summary>Tabela comparativa de ordens candidatas (${rows.length} ${rows.length === 1 ? "modelo" : "modelos"}) — expandir/recolher</summary>`,
      `<div class="id-order-table-wrap">`,
      `<table class="accessible-data-table id-order-table" aria-label="Tabela comparativa de seleção automática de ordem">`,
      `<thead><tr><th scope="col">Ordem Candidata</th><th scope="col">AIC</th><th scope="col">AICc</th><th scope="col">BIC</th><th scope="col">FPE</th><th scope="col">n_params</th></tr></thead>`,
      `<tbody>${bodyRowsHtml}</tbody>`,
      `</table>`,
      `</div>`,
      `</details>`,
    ].join("");

    this.orderResultsEl
      .querySelector<HTMLElement>("#btn-id-apply-best-order")
      ?.addEventListener("click", () => {
        this.applyBestOrder(res);
      });
  }

  private applyBestOrder(res: SelectModelOrderResult): void {
    const best = res.best_order;
    if (typeof best === "number" && Number.isFinite(best)) {
      if (this.subOrderEl) this.subOrderEl.value = String(Math.max(1, Math.round(best)));
      this.shell.getAnnouncer().announce(`Ordem n=${Math.round(best)} aplicada ao estimador de subespaços.`, "polite", "status");
      return;
    }
    if (!isPlainObject(best)) return;
    if (typeof best.order === "number" && Number.isFinite(best.order)) {
      if (this.subOrderEl) this.subOrderEl.value = String(Math.max(1, Math.round(best.order)));
      if (typeof best.method === "string" && this.subMethodEl) {
        this.subMethodEl.value = best.method === "n4sid" ? "n4sid" : "moesp";
      }
      this.shell.getAnnouncer().announce(`Ordem de subespaços n=${Math.round(best.order)} aplicada.`, "polite", "status");
      return;
    }
    const naVal = typeof best.na === "number" ? best.na : typeof best.nf === "number" ? best.nf : null;
    if (naVal !== null && this.arxNaEl) this.arxNaEl.value = String(Math.max(1, Math.round(naVal)));
    if (typeof best.nb === "number" && this.arxNbEl) this.arxNbEl.value = String(Math.max(1, Math.round(best.nb)));
    if (typeof best.nk === "number" && this.arxNkEl) this.arxNkEl.value = String(Math.max(0, Math.round(best.nk)));
    this.shell
      .getAnnouncer()
      .announce(
        `Ordem aplicada: na=${naVal ?? "?"}, nb=${best.nb ?? "?"}, nk=${best.nk ?? 1}.`,
        "polite",
        "status",
      );
  }

  private renderSubspaceSvdCard(focusedReport: IdentificationReportView | null, decimals: number): void {
    if (!this.subspaceSvdCardEl) return;
    const svals = focusedReport?.excitation.hankel_singular_values ?? [];
    const suggestion = computeSubspaceSvdOrderSuggestion(svals);
    if (!suggestion) {
      setElHidden(this.subspaceSvdCardEl, true);
      this.lastSvdRenderKey = "";
      return;
    }
    setElHidden(this.subspaceSvdCardEl, false);
    const renderKey = `${decimals}:${svals.join(",")}`;
    if (renderKey === this.lastSvdRenderKey) return;
    this.lastSvdRenderKey = renderKey;

    const fmt = (v: number | null): string => {
      if (v === null || !Number.isFinite(v)) return "—";
      if (v >= 1e6) return ">1e6";
      return formatNumericDisplay(v, decimals);
    };

    const svgHtml = renderSubspaceSvdScreeSvg(suggestion, decimals);
    const rowsHtml = suggestion.rows
      .map((r) => {
        const isBest = r.k === suggestion.suggestedOrder;
        return [
          `<tr${isBest ? ' class="id-order-row-best" data-svd-suggested="true"' : ""}>`,
          `<th scope="row">${r.k}${isBest ? ' <span class="badge badge-heuristic">Salto máx.</span>' : ""}</th>`,
          `<td class="tabular-num">${escapeHtml(fmt(r.sigma))}</td>`,
          `<td class="tabular-num">${escapeHtml(fmt(r.normalized))}</td>`,
          `<td class="tabular-num">${escapeHtml(fmt(r.gapRatio))}</td>`,
          `</tr>`,
        ].join("");
      })
      .join("");

    this.subspaceSvdCardEl.innerHTML = [
      `<div class="id-diag-card-head">`,
      `<h5>SVD de Hankel / Indicação de Ordem (Subespaços)</h5>`,
      `<span class="badge badge-heuristic">Indicador exploratório · confirmar com BIC/AIC</span>`,
      `</div>`,
      `<div class="id-order-summary-bar">`,
      `<span><strong>Ordem sugerida pelo salto espectral SVD:</strong> <code>n = ${suggestion.suggestedOrder}</code> (razão máxima σ<sub>k</sub>/σ<sub>k+1</sub> = <code>${escapeHtml(fmt(suggestion.maxGapRatio))}</code>, limiar σ<sub>k</sub> &gt; 10<sup>-3</sup>·σ<sub>1</sub>)</span>`,
      `<button type="button" id="btn-id-apply-svd-order" class="touch-control btn-primary btn-small" data-action="id-apply-svd-order" data-svd-order="${suggestion.suggestedOrder}">Aplicar Ordem SVD (n=${suggestion.suggestedOrder})</button>`,
      `</div>`,
      svgHtml,
      `<table class="accessible-data-table id-svd-table" aria-label="Valores singulares de Hankel e razão de salto espectral">`,
      `<thead><tr><th scope="col">k</th><th scope="col">σ_k</th><th scope="col">σ_k / σ_1</th><th scope="col">σ_k / σ_{k+1}</th></tr></thead>`,
      `<tbody>${rowsHtml}</tbody>`,
      `</table>`,
    ].join("");

    this.subspaceSvdCardEl
      .querySelector<HTMLElement>("#btn-id-apply-svd-order")
      ?.addEventListener("click", () => {
        if (this.subOrderEl) {
          this.subOrderEl.value = String(suggestion.suggestedOrder);
        }
        this.shell
          .getAnnouncer()
          .announce(
            `Ordem sugerida pelo SVD de Hankel (n=${suggestion.suggestedOrder}) aplicada ao estimador de subespaços.`,
            "polite",
            "status",
          );
      });
  }

  public render(): void {
    const activeTab = this.shell.getActiveTab();
    const isIdentification = activeTab === "identification";
    setElHidden(this.panelEl, !isIdentification);

    const idWorkspace = this.shell.getIdentificationWorkspace();
    const decimals = this.shell.getDisplayDecimals();

    if (this.partitionSelectEl) {
      this.partitionSelectEl.value = idWorkspace.getActivePartitionView();
    }

    const activeIdReport = idWorkspace.getActiveReport();
    this.syncSessionModels(activeIdReport);
    this.updatePipelineBar(activeIdReport);
    this.renderSessionModelsBoard(decimals);
    this.renderGuidedArx();

    const focusedReport =
      this.sessionModels.find((m) => m.entryId === this.activeFocusedEntryId)?.report ??
      activeIdReport;

    if (this.diagnosticsPanelEl) {
      if (!focusedReport) {
        this.diagnosticsPanelEl.innerHTML = `<p>Aguardando estimação (ARX ou Subespaços) ou validação em holdout para exibir métricas 1-passo vs simulação livre, excitação e resíduos.</p>`;
      } else {
        const fmtMetric = (val: number | null | undefined) =>
          typeof val === "number" && Number.isFinite(val) ? formatNumericDisplay(val, decimals) : "N/D";
        const fmtInt = (val: number | null | undefined) =>
          typeof val === "number" && Number.isFinite(val) ? String(Math.round(val)) : "N/D";
        const fmtPct = (frac: number | null | undefined) =>
          typeof frac === "number" && Number.isFinite(frac)
            ? `${formatNumericDisplay(frac * 100, Math.min(2, decimals))}%`
            : "N/D";

        const trPred = focusedReport.train_metrics?.one_step_prediction;
        const trSim = focusedReport.train_metrics?.free_simulation;
        const valPred = focusedReport.validation_metrics?.one_step_prediction;
        const valSim = focusedReport.validation_metrics?.free_simulation;

        const trPredFit = fmtMetric(trPred?.fit_percent);
        const trSimFit = fmtMetric(trSim?.fit_percent);
        const trPredRmse = fmtMetric(trPred?.rmse);
        const trSimRmse = fmtMetric(trSim?.rmse);
        const trPredR2 = fmtMetric(trPred?.r2);
        const trSimR2 = fmtMetric(trSim?.r2);
        const trPredNrmse = fmtMetric(trPred?.nrmse);
        const trSimNrmse = fmtMetric(trSim?.nrmse);

        const valPredFit = fmtMetric(valPred?.fit_percent);
        const valSimFit = fmtMetric(valSim?.fit_percent);
        const valPredRmse = fmtMetric(valPred?.rmse);
        const valSimRmse = fmtMetric(valSim?.rmse);
        const valPredR2 = fmtMetric(valPred?.r2);
        const valSimR2 = fmtMetric(valSim?.r2);
        const valPredNrmse = fmtMetric(valPred?.nrmse);
        const valSimNrmse = fmtMetric(valSim?.nrmse);

        const condDisplay = fmtMetric(
          focusedReport.excitation.condition_number ?? focusedReport.excitation.condition,
        );
        const rhoDisplay = fmtMetric(focusedReport.spectral_radius);
        const numRankDisplay = fmtInt(focusedReport.excitation.numerical_rank);
        const maxOrderDisplay = fmtInt(focusedReport.excitation.max_order_satisfied);
        const rankDisplay =
          focusedReport.excitation.rank !== null
            ? `${String(focusedReport.excitation.rank)}/${String(focusedReport.excitation.expected_rank ?? "?")}`
            : numRankDisplay;
        const isPeInsufficient =
          focusedReport.excitation.is_persistently_exciting === false ||
          focusedReport.excitation.pe_satisfied === false ||
          focusedReport.excitation.rank_deficient;
        const peTag = isPeInsufficient
          ? `<strong data-pe-status="insufficient">Deficiente / PE Insuficiente (rank_deficient=true)</strong>`
          : `<span data-pe-status="satisfied">Posto completo / PE satisfeita</span>`;
        const peBadgeHtml = isPeInsufficient
          ? `<span class="badge badge-experimental" data-pe-badge="insufficient">PE Insuficiente</span>`
          : `<span class="badge badge-stable" data-pe-badge="satisfied">PE Satisfeita</span>`;

        const peDidacticBanner = isPeInsufficient
          ? `<div class="warning-callout id-pe-didactic-banner" role="status"><strong>Excitação insuficiente (posto ${escapeHtml(rankDisplay)}):</strong> um sinal constante ou degrau simples não excita todos os modos desta ordem. Use sinal PRBS/multisseno ou reduza a ordem do modelo.</div>`
          : "";

        const ic = focusedReport.information_criteria;
        const icCardHtml = [
          `<div id="id-information-criteria-card" class="id-diag-card subcard" aria-label="Critérios de Informação">`,
          `<h5>Critérios de Informação</h5>`,
          `<table class="accessible-data-table id-diag-table" aria-label="Tabela de critérios de informação">`,
          `<thead><tr><th scope="col">AIC</th><th scope="col">AICc</th><th scope="col">BIC / MDL</th><th scope="col">FPE</th><th scope="col">n_params</th><th scope="col">n_eff</th></tr></thead>`,
          `<tbody><tr>`,
          `<td class="tabular-num">${escapeHtml(fmtMetric(ic.aic))}</td>`,
          `<td class="tabular-num">${escapeHtml(fmtMetric(ic.aicc))}</td>`,
          `<td class="tabular-num">${escapeHtml(fmtMetric(ic.bic))}${ic.mdl !== null && ic.mdl !== ic.bic ? ` / ${escapeHtml(fmtMetric(ic.mdl))}` : ""}</td>`,
          `<td class="tabular-num">${escapeHtml(fmtMetric(ic.fpe))}</td>`,
          `<td class="tabular-num">${escapeHtml(fmtInt(ic.n_params))}</td>`,
          `<td class="tabular-num">${escapeHtml(fmtInt(ic.n_eff))}</td>`,
          `</tr></tbody></table>`,
          `</div>`,
        ].join("");

        const peCardHtml = [
          `<div id="id-pe-diagnostics-card" class="id-diag-card subcard" aria-label="Persistência de Excitação">`,
          `<div class="id-diag-card-head"><h5>Persistência de Excitação (PE)</h5>${peBadgeHtml}</div>`,
          `<div class="id-diag-kv-grid">`,
          `<span><strong>Posto numérico:</strong> <code>${escapeHtml(numRankDisplay)}</code></span>`,
          `<span><strong>Ordem máxima PE:</strong> <code>${escapeHtml(maxOrderDisplay)}</code></span>`,
          `<span><strong>Condicionamento κ:</strong> <code>${escapeHtml(condDisplay)}</code></span>`,
          `</div>`,
          `</div>`,
        ].join("");

        const activePart = idWorkspace.getActivePartitionView();
        const activeResid =
          activePart === "train"
            ? (focusedReport.train_residuals ?? focusedReport.validation_residuals)
            : (focusedReport.validation_residuals ?? focusedReport.train_residuals);
        const whitenessBadge =
          activeResid?.whiteness_passed === true
            ? `<span class="badge badge-stable" data-residual-whiteness="passed">Brancura OK</span>`
            : activeResid?.whiteness_passed === false
              ? `<span class="badge badge-experimental" data-residual-whiteness="failed">Brancura Reprovada</span>`
              : `<span class="badge" data-residual-whiteness="unknown">Brancura N/D</span>`;
        const independenceBadge =
          activeResid?.independence_passed === true
            ? `<span class="badge badge-stable" data-residual-independence="passed">Independência OK</span>`
            : activeResid?.independence_passed === false
              ? `<span class="badge badge-experimental" data-residual-independence="failed">Correlação u–e Detectada</span>`
              : `<span class="badge" data-residual-independence="unknown">Independência N/D</span>`;

        const residualCardHtml = activeResid
          ? [
              `<div id="id-residual-diagnostics-card" class="id-diag-card subcard" aria-label="Brancura e Independência dos Resíduos">`,
              `<div class="id-diag-card-head"><h5>Testes de Resíduos (${escapeHtml(activeResid.partition === "train" ? "Treino" : "Validação")})</h5><div class="id-diag-badges">${whitenessBadge} ${independenceBadge}</div></div>`,
              `<div class="id-diag-kv-grid">`,
              `<span><strong>Ljung-Box Q:</strong> <code>${escapeHtml(fmtMetric(activeResid.ljung_box_q))}</code></span>`,
              `<span><strong>p-valor:</strong> <code>${escapeHtml(fmtMetric(activeResid.ljung_box_pvalue))}</code></span>`,
              `<span><strong>Bandas 95% / 99%:</strong> <code>±${escapeHtml(fmtMetric(activeResid.bound_95))}</code> / <code>±${escapeHtml(fmtMetric(activeResid.bound_99))}</code></span>`,
              `<span><strong>Lags R_ee &gt; 95%:</strong> <code>${escapeHtml(fmtPct(activeResid.autocorr_exceeding_95_fraction))}</code></span>`,
              `<span><strong>Lags R_ue &gt; 95%:</strong> <code>${escapeHtml(fmtPct(activeResid.crosscorr_exceeding_95_fraction))}</code></span>`,
              `</div>`,
              `</div>`,
            ].join("")
          : "";

        const trainValTableHtml = [
          `<div id="id-train-val-metrics-card" class="id-diag-card subcard" aria-label="Métricas Treino vs Validação">`,
          `<h5>Treino vs Validação (Holdout)</h5>`,
          `<table class="accessible-data-table id-diag-table" aria-label="Métricas FIT, R², RMSE e NRMSE de treino e validação">`,
          `<thead><tr><th scope="col">Partição / Modo</th><th scope="col">FIT%</th><th scope="col">R²</th><th scope="col">RMSE</th><th scope="col">NRMSE</th></tr></thead>`,
          `<tbody>`,
          `<tr><th scope="row">Treino · 1-Passo</th><td class="tabular-num">${escapeHtml(trPredFit)}%</td><td class="tabular-num">${escapeHtml(trPredR2)}</td><td class="tabular-num">${escapeHtml(trPredRmse)}</td><td class="tabular-num">${escapeHtml(trPredNrmse)}</td></tr>`,
          `<tr><th scope="row">Treino · Sim. Livre</th><td class="tabular-num">${escapeHtml(trSimFit)}%</td><td class="tabular-num">${escapeHtml(trSimR2)}</td><td class="tabular-num">${escapeHtml(trSimRmse)}</td><td class="tabular-num">${escapeHtml(trSimNrmse)}</td></tr>`,
          `<tr><th scope="row">Validação · 1-Passo</th><td class="tabular-num">${escapeHtml(valPredFit)}%</td><td class="tabular-num">${escapeHtml(valPredR2)}</td><td class="tabular-num">${escapeHtml(valPredRmse)}</td><td class="tabular-num">${escapeHtml(valPredNrmse)}</td></tr>`,
          `<tr><th scope="row">Validação · Sim. Livre</th><td class="tabular-num">${escapeHtml(valSimFit)}%</td><td class="tabular-num">${escapeHtml(valSimR2)}</td><td class="tabular-num">${escapeHtml(valSimRmse)}</td><td class="tabular-num">${escapeHtml(valSimNrmse)}</td></tr>`,
          `</tbody></table>`,
          `</div>`,
        ].join("");

        const warnItemsHtml =
          focusedReport.warnings.length > 0
            ? `<ul class="id-warnings-list" data-testid="id-warnings-list">${focusedReport.warnings
                .map((w) =>
                  typeof w === "string"
                    ? `<li><code>WARNING</code>: ${escapeHtml(w)}</li>`
                    : `<li data-warning-code="${escapeHtml(w.code)}"><code>${escapeHtml(w.code)}</code>: ${escapeHtml(w.message)}</li>`,
                )
                .join("")}</ul>`
            : "";

        this.diagnosticsPanelEl.innerHTML = [
          peDidacticBanner,
          `<p><strong>Modelo Identificado:</strong> algoritmo <code>${escapeHtml(focusedReport.algorithm)}</code> | status <code>${escapeHtml(focusedReport.status)}</code> | representação <code>${escapeHtml(focusedReport.inner_model_kind ?? "N/D")}</code> | dt=<code>${escapeHtml(String(focusedReport.dt ?? "N/D"))}</code> | ρ(A)=<code>${escapeHtml(rhoDisplay)}</code> (${focusedReport.is_stable === false ? "INSTÁVEL" : "estável"})</p>`,
          `<p><strong>Excitação &amp; Posto:</strong> posto=<code>${escapeHtml(rankDisplay)}</code> | κ(Φ)=<code>${escapeHtml(condDisplay)}</code> | ${peTag}</p>`,
          `<p data-testid="id-train-metrics"><strong>Treino (${escapeHtml(focusedReport.train_dataset_ref?.id ?? "N/D")}):</strong> Previsão 1-Passo FIT=<code>${escapeHtml(trPredFit)}%</code> (RMSE=<code>${escapeHtml(trPredRmse)}</code>) | Simulação Livre FIT=<code>${escapeHtml(trSimFit)}%</code> (RMSE=<code>${escapeHtml(trSimRmse)}</code>)</p>`,
          `<p data-testid="id-holdout-metrics"><strong>Validação / Holdout (${escapeHtml(focusedReport.val_dataset_ref?.id ?? "N/D")}):</strong> Previsão 1-Passo FIT=<code>${escapeHtml(valPredFit)}%</code> (RMSE=<code>${escapeHtml(valPredRmse)}</code>) | Simulação Livre FIT=<code>${escapeHtml(valSimFit)}%</code> (RMSE=<code>${escapeHtml(valSimRmse)}</code>)</p>`,
          `<p><strong>Critérios de Informação:</strong> AIC=<code>${escapeHtml(fmtMetric(ic.aic))}</code> | AICc=<code>${escapeHtml(fmtMetric(ic.aicc))}</code> | BIC=<code>${escapeHtml(fmtMetric(ic.bic))}</code> | FPE=<code>${escapeHtml(fmtMetric(ic.fpe))}</code></p>`,
          `<div class="id-diagnostics-grid">${trainValTableHtml}${icCardHtml}${peCardHtml}${residualCardHtml}</div>`,
          warnItemsHtml,
        ].join("");
      }
    }

    this.renderSubspaceSvdCard(focusedReport, decimals);

    const themeMode = this.shell.getThemeMode();
    const idRespChart = idWorkspace.buildResponseChart();
    if (this.responseChartSlotEl) {
      this.responseChartSlotEl.innerHTML = idRespChart
        ? renderTimeResponseSvg(idRespChart, { decimals, themeMode })
        : "";
    }
    if (this.responseTableSlotEl) {
      if (idRespChart) {
        const respTable = buildAccessibleChartTable(idRespChart, decimals);
        this.responseTableSlotEl.innerHTML = renderAccessibleTableHtml(respTable);
      } else {
        this.responseTableSlotEl.innerHTML = `<p>Sem séries temporais de identificação para exibir.</p>`;
      }
    }

    const idResidChart = idWorkspace.buildResidualCorrelationChart();
    if (this.residualsChartSlotEl) {
      this.residualsChartSlotEl.innerHTML = idResidChart
        ? renderResidualCorrelationSvg(idResidChart, { decimals, themeMode })
        : "";
    }
    if (this.residualsTableSlotEl) {
      if (idResidChart) {
        const residTable = buildAccessibleChartTable(idResidChart, decimals);
        this.residualsTableSlotEl.innerHTML = renderAccessibleTableHtml(residTable);
      } else {
        this.residualsTableSlotEl.innerHTML = `<p>Sem diagnóstico de correlação de resíduos para exibir.</p>`;
      }
    }
  }
}
