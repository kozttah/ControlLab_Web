import { renderNyquistDomain } from "../siso_nyquist_domain.ts";
import { setElHidden } from "../../app/dom_state.ts";
import { parseDecimalInput, decimalInputText, numericInputTokens, numericInputListText } from "../../app/decimal_input.ts";
/**
 * Bancada da Aba 2 — Análise e Projeto SISO na Frequência (Estilo MATLAB `sisotool`)
 * seguindo CL-UX-DIR-001 v1.0.0 Seção 4.2 (`WP-UX-REFACTOR-02-IDENT-SISO-LQR`).
 *
 * Responsabilidades estritas de UI/Apresentação (F8):
 * - Diagrama de blocos da malha fechada (`#siso-loop-diagram-bar`) com pílulas de margens em tempo real.
 * - Sintonizador do compensador `C(s) = K` (`#siso-gain-slider`) com Fast-Preview no arraste
 *   (`pointermove`) e commit autoritativo Python no `pointerup` / teclado (R-23).
 * - Detecção de planta MIMO (`#siso-mimo-guard-callout`) com redirecionamento em 1 clique para a Aba 4.
 * - Grade 2×2 sincronizada (`.siso-charts-grid`) com datatips interativos por clique no SVG
 *   (Bode, Nyquist e Lugar das Raízes congelando todos os polos em malha fechada no ganho K).
 *
 * 100% compatível com erasableSyntaxOnly, verbatimModuleSyntax e FakeElement/FakeDocument.
 */

import {
  ControlLabBridgeError,
  isPlainObject,
  RPC_API_VERSION,
  type RpcResponse,
  type SisoCompensatorDesignResult,
} from "../../bridge/protocol.ts";
import {
  escapeHtml,
  formatNumericDisplay,
  getSliderAriaAttributes,
  handleSliderKeyDown,
  type AccessibleSliderConfig,
} from "../../app/accessibility.ts";
import type { ControlLabShell } from "../../app/shell.ts";
import { formatDockObjectSummary } from "../../app/workspace_dock.ts";
import {
  NYQUIST_SEGMENT_DASHES,
  NYQUIST_SEGMENT_LABELS,
  buildAccessibleChartTable,
  inspectBodeAtSvgPoint,
  inspectNyquistAtSvgPoint,
  inspectRootLocusAtSvgPoint,
  parseSvgDimensions,
  renderAccessibleTableHtml,
  renderBodeSvg,
  renderNyquistSvg,
  renderRootLocusSvg,
  renderTimeResponseSvg,
  type BodeChartModel,
  type BodeDatatipInspection,
  type NyquistChartModel,
  type NyquistDatatipInspection,
  type RootLocusChartModel,
  type RootLocusDatatipInspection,
} from "../../charts/scientific_chart.ts";
import { createSecondOrderRegionOverlay } from "../../charts/overlays.ts";
import type { CanonicalObjectRef, RegisteredTypedObject } from "../typed_workspace.ts";
import {
  PHASE17_TUNING_METHODS,
  phase17TuningEvidenceHtml,
  phase17TuningFields,
  phase17TuningFieldsHtml,
  phase17TuningInput,
  phase17TuningMethodOptions,
  phase17TuningPanelHtml,
  type Phase17TuningMethod,
  type Phase17TuningStructure,
} from "../phase17_tuning_panel.ts";

export interface SisoViewOptions {
  shell: ControlLabShell;
  container: HTMLElement;
}

export function renderNyquistCriterionHtml(model: NyquistChartModel, decimals: number): string {
  const contour = model.contour;
  if (!contour) {
    const message = model.chart_id === "siso-nyquist-preview"
      ? "A prévia mostra a faixa selecionada. A análise do contorno é feita ao confirmar."
      : "Contorno completo indisponível. A curva exibe a resposta na faixa selecionada.";
    return `<p id="siso-nyquist-criterion" data-nyquist-conclusion="inconclusive">${message}</p>`;
  }

  const critical = contour.critical_point.real === 1 ? "+1" : "-1";
  const signedN = contour.n === null ? "—" : contour.n > 0 ? `+${contour.n}, sentido horário`
    : contour.n < 0 ? `${contour.n}, sentido anti-horário` : "0";
  const conclusion = {
    stable: "Estável no modelo de malha analisado.",
    unstable: "Instável no modelo de malha analisado.",
    inconclusive: "Análise inconclusiva.",
  }[contour.conclusion];
  const legend = [...new Set(contour.segments.map((segment) => segment.kind))].map((kind) =>
    `<li><svg aria-hidden="true" width="36" height="10"><line x1="0" y1="5" x2="32" y2="5" stroke="currentColor" stroke-width="2" stroke-dasharray="${NYQUIST_SEGMENT_DASHES[kind]}" /></svg> ${NYQUIST_SEGMENT_LABELS[kind]}</li>`,
  ).join("");
  const limit = model.dt !== null
    ? `<p>Frequência de Nyquist π/Tₛ = ${escapeHtml(formatNumericDisplay(Math.PI / model.dt, decimals))} rad/s.</p>`
    : "";
  return [
    `<div id="siso-nyquist-criterion" data-nyquist-conclusion="${contour.conclusion}" data-p="${contour.p ?? ""}" data-n="${contour.n ?? ""}" data-z="${contour.z ?? ""}">`,
    `<p><strong>Critério de Nyquist</strong> · ${conclusion}</p>`,
    `<p><strong>P = ${contour.p ?? "—"}</strong> (polos de malha aberta no domínio instável) · <strong>N = ${signedN}</strong> (voltas em torno de ${critical}, horário positivo) · <strong>Z = ${contour.z ?? "—"}</strong> (polos de malha fechada no domínio instável, Z = P + N)</p>`,
    contour.reason ? `<p data-nyquist-reason="${escapeHtml(contour.reason_code ?? "")}">${escapeHtml(contour.reason)}</p>` : "",
    model.delay_representation === "pade" ? `<p>Critério aplicado ao modelo com atraso aproximado por Padé.</p>` : "",
    limit,
    legend ? `<ul aria-label="Legenda do contorno de Nyquist">${legend}</ul>` : "",
    `</div>`,
  ].join("");
}

function closedLoopStatus(
  chart: NyquistChartModel | null,
  marginsStable: boolean | null | undefined,
  feedbackSign: "negative" | "positive",
): boolean | null {
  if (chart?.feedback_sign && chart.feedback_sign !== feedbackSign) return null;
  if (chart?.contour) {
    if (chart.contour.conclusion === "inconclusive") return null;
    return chart.contour.conclusion === "stable";
  }
  return feedbackSign === "negative" ? marginsStable ?? null : null;
}

function renderSisoExportBarHtml(slotId: string, label: string): string {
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

function detectPlantDimensions(obj: RegisteredTypedObject | null | undefined): {
  isMimo: boolean;
  inputs: number;
  outputs: number;
} {
  if (!obj) return { isMimo: false, inputs: 1, outputs: 1 };
  const val = obj.value;
  if (obj.kind === "TransferFunction") {
    const num = val.num;
    if (Array.isArray(num)) {
      const p = num.length;
      const m = Array.isArray(num[0]) ? num[0].length : 1;
      return { isMimo: p > 1 || m > 1, inputs: m, outputs: p };
    }
  } else if (obj.kind === "StateSpace") {
    const matrices = (val.matrices as Record<string, unknown> | undefined) ?? val;
    const b = (matrices.B ?? val.B) as { shape?: number[] } | undefined;
    const c = (matrices.C ?? val.C) as { shape?: number[] } | undefined;
    const m =
      Array.isArray(b?.shape) && b.shape.length >= 2
        ? b.shape[1]
        : Array.isArray(val.input_names)
          ? (val.input_names as unknown[]).length
          : 1;
    const p =
      Array.isArray(c?.shape) && c.shape.length >= 2
        ? c.shape[0]
        : Array.isArray(val.output_names)
          ? (val.output_names as unknown[]).length
          : 1;
    return { isMimo: p > 1 || m > 1, inputs: m, outputs: p };
  }
  return { isMimo: false, inputs: 1, outputs: 1 };
}

function extractSvgClickPoint(
  slotEl: HTMLElement,
  ev: Event,
  defaultWidth: number,
  defaultHeight: number,
): { svgX: number; svgY: number } {
  const anyEv = ev as unknown as {
    svgX?: number;
    svgY?: number;
    clientX?: number;
    clientY?: number;
    offsetX?: number;
    offsetY?: number;
  };
  if (typeof anyEv.svgX === "number" && typeof anyEv.svgY === "number") {
    return { svgX: anyEv.svgX, svgY: anyEv.svgY };
  }

  const svgEl = slotEl.querySelector("svg");
  let vbWidth = defaultWidth;
  let vbHeight = defaultHeight;
  if (svgEl) {
    const vbAttr = svgEl.getAttribute("viewBox");
    if (vbAttr) {
      const parsed = parseSvgDimensions(`<svg viewBox="${vbAttr}"></svg>`);
      vbWidth = parsed.width;
      vbHeight = parsed.height;
    }
  }

  if (typeof anyEv.clientX === "number" && typeof anyEv.clientY === "number") {
    const rect =
      (svgEl as unknown as { getBoundingClientRect?: () => DOMRect })?.getBoundingClientRect?.() ??
      (slotEl as unknown as { getBoundingClientRect?: () => DOMRect })?.getBoundingClientRect?.();
    if (rect && rect.width > 0 && rect.height > 0) {
      return {
        svgX: ((anyEv.clientX - rect.left) / rect.width) * vbWidth,
        svgY: ((anyEv.clientY - rect.top) / rect.height) * vbHeight,
      };
    }
    return { svgX: anyEv.clientX, svgY: anyEv.clientY };
  }

  if (typeof anyEv.offsetX === "number") {
    return {
      svgX: anyEv.offsetX,
      svgY: typeof anyEv.offsetY === "number" ? anyEv.offsetY : vbHeight / 2,
    };
  }

  return { svgX: vbWidth / 2, svgY: vbHeight / 2 };
}

type Plane = "nyquist" | "rl";
interface PlaneView {
  viewMode: "focus" | "full" | "curve" | "domain";
  zoom: number;
  panX: number;
  panY: number;
  showMargins: boolean;
}

function defaultView(): PlaneView {
  return { viewMode: "focus", zoom: 1, panX: 0, panY: 0, showMargins: true };
}

const planeControls = [
  ["focus", "Foco", "Enquadrar a região crítica"],
  ["full", "Completo", "Enquadrar toda a curva"],
  ["curve", "Curva", "Ajustar à curva sem exigir o ponto crítico"],
  ["domain", "Caminho em s", "Ver o percurso antes da transformação"],
  ["in", "+", "Ampliar"], ["out", "−", "Reduzir"],
  ["left", "←", "Mover vista para a esquerda"], ["right", "→", "Mover vista para a direita"],
  ["up", "↑", "Mover vista para cima"], ["down", "↓", "Mover vista para baixo"],
  ["reset", "Restaurar", "Restaurar vista inicial"],
] as const;

function renderPlaneControls(plane: Plane): string {
  const label = plane === "nyquist" ? "Nyquist" : "Lugar das Raízes";
  const buttons = planeControls.filter(([action]) => plane === "nyquist" || (action !== "curve" && action !== "domain")).map(([action, text, title]) =>
    `<button type="button" id="siso-${plane}-${action}" class="touch-control btn-small btn-secondary" title="${title}" aria-label="${title}"` +
    (action === "focus" || action === "full" || action === "curve" ? ` aria-pressed="${action === "focus"}"` : "") +
    `>${text}</button>`,
  );
  if (plane === "nyquist") {
    buttons.push(`<label class="checkbox-touch-label"><input type="checkbox" id="siso-nyquist-margins" checked /> Margens</label>`);
  }
  return `<div role="group" class="panel-actions" aria-label="Vista de ${label}">${buttons.join("")}</div>`;
}

export function renderSisoViewHtml(): string {
  return [
    `<section id="siso-workspace-panel" class="panel-card workspace-section" aria-label="Análise e Projeto SISO na Frequência">`,
    `<h3>Análise &amp; Projeto SISO na Frequência</h3>`,
    `<div id="siso-loop-diagram-bar" class="siso-loop-diagram-bar" role="region" aria-label="Diagrama de blocos da malha SISO"></div>`,
    `<div id="siso-mimo-guard-callout" class="mimo-guard-callout warning-callout" role="status" hidden>`,
    `<div class="mimo-guard-text">`,
    `<strong>Modelo Multivariável (MIMO) detectado:</strong>`,
    `<span id="siso-mimo-guard-msg">A bancada SISO analisa plantas 1×1. Utilize a Aba 4 para valores singulares σ(G, S, T) e RGA.</span>`,
    `</div>`,
    `<button type="button" id="btn-siso-open-mimo" class="touch-control btn-primary" data-action="siso-open-mimo">Abrir na Aba 4 — Análise MIMO →</button>`,
    `</div>`,
    `<div class="siso-workbench-stack">`,
    `<div class="siso-controls-bar">`,
    `<div class="subcard tool-field siso-tuner-bar" id="siso-compensator-tuner">`,
    `<div class="siso-tuner-main-row">`,
    `<div class="siso-tuner-slider-group">`,
    `<label id="siso-gain-slider-label" for="siso-gain-slider">Sintonia do Compensador C(s) = K</label>`,
    `<div id="siso-gain-slider" class="touch-control lqr-slider siso-slider" data-action="siso-gain-slider"></div>`,
    `<p id="siso-tuner-status" class="siso-tuner-status">Pré-visualiza no arraste; confirma no motor Python ao soltar.</p>`,
    `</div>`,
    `<div class="siso-tuner-actions-group">`,
    `<button type="button" id="btn-siso-eval-all" class="touch-control btn-primary" data-action="siso-eval-all">Atualizar 4 Gráficos SISO (Bode / Nyquist / LR / Degrau)</button>`,
    `<button type="button" id="btn-siso-edit-compensator" class="touch-control btn-secondary" data-action="siso-open-comp-modal">Editar Compensador C(s)...</button>`,
    `<div class="siso-feedback-sign-field">`,
    `<label for="siso-feedback-sign">Sinal da Realimentação</label>`,
    `<select id="siso-feedback-sign" class="touch-control" data-action="siso-select-feedback-sign" aria-label="Sinal da realimentação">`,
    `<option value="negative">Negativa (1 + K·G = 0)</option>`,
    `<option value="positive">Positiva (1 - K·G = 0)</option>`,
    `</select>`,
    `</div>`,
    `</div>`,
    `</div>`,
    `</div>`,
    `<details id="siso-advanced-params-details" class="siso-advanced-details" open>`,
    `<summary class="siso-advanced-summary">Parâmetros de Grade, Atraso Padé &amp; Degrau</summary>`,
    `<div class="siso-advanced-grid">`,
    `<div class="subcard tool-field">`,
    `<label>Parâmetros de Resposta em Frequência (Bode / Nyquist / Margens)</label>`,
    `<small>Deixe os limites de frequência em branco para ajustar a faixa à planta.</small>`,
    `<div class="siso-params-compact-grid">`,
    `<div class="tool-field"><label for="siso-w-min">ω_min (rad/s)</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-w-min" class="touch-control" placeholder="Auto" aria-label="Frequência mínima ω_min" /></div>`,
    `<div class="tool-field"><label for="siso-w-max">ω_max (rad/s)</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-w-max" class="touch-control" placeholder="Auto" aria-label="Frequência máxima ω_max" /></div>`,
    `<div class="tool-field"><label for="siso-n-points">Pontos</label>`,
    `<input type="number" id="siso-n-points" class="touch-control" min="16" max="5000" step="10" value="200" aria-label="Número de pontos na grade de frequência" /></div>`,
    `<div class="tool-field"><label for="siso-delay">Atraso puro τ (s) — Exato e^{-jωτ}</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-delay" class="touch-control" min="0" max="100" step="0.01" value="0" aria-label="Atraso de transporte em segundos" /></div>`,
    `<div class="tool-field"><label for="siso-use-pade" class="checkbox-touch-label"><input type="checkbox" id="siso-use-pade" data-action="siso-toggle-pade" /> Aproximar via Padé</label></div>`,
    `<div class="tool-field"><label for="siso-pade-order">Ordem Padé</label>`,
    `<input type="number" id="siso-pade-order" class="touch-control" min="1" max="10" step="1" value="1" aria-label="Ordem da aproximação de Padé" /></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-siso-eval-bode" class="touch-control btn-primary" data-action="siso-eval-bode">Avaliar Bode / Nyquist / Margens</button>`,
    `</div>`,
    `</div>`,
    `<div class="subcard tool-field">`,
    `<label>Parâmetros do Lugar das Raízes &amp; Guias <span class="badge badge-heuristic">[Heurístico]</span></label>`,
    `<div class="siso-params-compact-grid">`,
    `<div class="tool-field"><label for="siso-rl-kmax">K máx</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-rl-kmax" class="touch-control" placeholder="Auto" aria-label="Ganho máximo K" /></div>`,
    `<div class="tool-field"><label for="siso-rl-zeta">Amortecimento ζ [Heurístico 2ª ordem]</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-rl-zeta" class="touch-control" min="0.05" max="0.95" step="0.05" value="0,5" aria-label="Fator de amortecimento mínimo ζ" /></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-siso-eval-rl" class="touch-control btn-primary" data-action="siso-eval-rl">Avaliar Lugar das Raízes</button>`,
    `</div>`,
    `</div>`,
    `<div class="subcard tool-field">`,
    `<label>Resposta Temporal ao Degrau (frequency.step_response)</label>`,
    `<div class="siso-params-compact-grid">`,
    `<div class="tool-field"><label for="siso-step-amp">Amplitude</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-step-amp" class="touch-control" min="-100" max="100" step="0.1" value="1" aria-label="Amplitude do degrau" /></div>`,
    `<div class="tool-field"><label for="siso-step-tfinal">Tempo Final (s)</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-step-tfinal" class="touch-control" min="0.1" max="1000" step="1" value="10" aria-label="Tempo final da simulação" /></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-siso-eval-step" class="touch-control btn-primary" data-action="siso-eval-step">Avaliar Degrau SISO</button>`,
    `</div>`,
    `</div>`,
    `</div>`,
    `</details>`,
    phase17TuningPanelHtml(),
    `<details id="siso-analytical-design-panel" class="subcard siso-analytical-panel">`,
    `<summary class="siso-advanced-summary">Compensadores clássicos e PID legado (tempo contínuo)</summary>`,
    `<div class="siso-params-compact-grid">`,
    `<div class="tool-field"><label for="siso-design-type">Tipo de Compensador</label>`,
    `<select id="siso-design-type" class="touch-control" aria-label="Tipo de compensador analítico SISO">`,
    `<option value="pid">PID legado (com filtro derivativo N)</option>`,
    `<option value="lead">Avanço de Fase (Lead)</option>`,
    `<option value="lag">Atraso de Fase (Lag)</option>`,
    `<option value="lead_lag">Avanço-Atraso (Lead-Lag)</option>`,
    `</select></div>`,
    `<div class="tool-field"><label for="siso-design-pm-deg">Margem de Fase Alvo (°)</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-design-pm-deg" class="touch-control" min="5" max="89" step="1" value="55" aria-label="Margem de fase alvo em graus" /></div>`,
    `<div class="tool-field"><label for="siso-design-wc">ω_gc / Banda Alvo (rad/s, opcional)</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-design-wc" class="touch-control" min="0.001" step="0.1" value="" placeholder="Auto" aria-label="Frequência de cruzamento alvo ω_gc" /></div>`,
    `<div class="tool-field" id="siso-design-dc-boost-field" hidden><label for="siso-design-dc-boost">Reforço de Ganho DC (Lag / Lead-Lag)</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-design-dc-boost" class="touch-control" min="1" max="1000" step="0.5" value="5" aria-label="Reforço de ganho DC" /></div>`,
    `</div>`,
    `<p id="siso-legacy-pid-help">Estimativa legada: com Kp em branco, Ki/Kd digitados não são usados. Para PID, ωgc em branco usa 2 rad/s. A margem após o filtro pode diferir do alvo. Para selecionar PI/PID e outros métodos, use o painel de sintonia acima.</p>`,
    `<div id="siso-design-pid-gains-group" class="siso-params-compact-grid">`,
    `<div class="tool-field"><label for="siso-design-kp">Kp (opcional, vazio = auto)</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-design-kp" class="touch-control" step="0.1" value="" placeholder="Auto" aria-label="Ganho proporcional Kp" /></div>`,
    `<div class="tool-field"><label for="siso-design-ki">Ki</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-design-ki" class="touch-control" step="0.1" value="0" aria-label="Ganho integral Ki" /></div>`,
    `<div class="tool-field"><label for="siso-design-kd">Kd</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-design-kd" class="touch-control" step="0.05" value="0" aria-label="Ganho derivativo Kd" /></div>`,
    `<div class="tool-field"><label for="siso-design-n">Filtro Derivativo N</label>`,
    `<input type="text" inputmode="decimal" data-decimal id="siso-design-n" class="touch-control" min="0.1" step="1" value="20" aria-label="Coeficiente do filtro derivativo N" /></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-siso-analytical-design" class="touch-control btn-primary" data-action="siso-analytical-design">Sintetizar Compensador Analítico</button>`,
    `</div>`,
    `<div id="siso-analytical-design-result" class="siso-analytical-result" aria-live="polite"></div>`,
    `</details>`,
    `</div>`,
    `<div class="siso-results-stage">`,
    `<div id="siso-diagnostics-panel" class="diagnostics-panel" aria-live="polite"></div>`,
    `<div class="siso-charts-grid">`,
    `<div class="chart-card">`,
    `<div id="siso-bode-chart-slot" class="chart-container chart-interactive-slot" title="Clique sobre o diagrama de Bode para inspecionar ω, Magnitude e Fase"></div>`,
    `<div id="siso-bode-datatip" class="chart-datatip-bar" aria-live="polite" hidden></div>`,
    renderSisoExportBarHtml("siso-bode-chart-slot", "Bode"),
    `</div>`,
    `<div class="chart-card">`,
    renderPlaneControls("nyquist"),
    `<div id="siso-nyquist-chart-slot" class="chart-container chart-interactive-slot" title="Clique sobre a curva de Nyquist para inspecionar a frequência, a distância ao ponto crítico e a sensibilidade"></div>`,
    `<div id="siso-nyquist-criterion-slot" aria-live="polite"></div>`,
    `<div id="siso-nyquist-datatip" class="chart-datatip-bar" aria-live="polite" hidden></div>`,
    renderSisoExportBarHtml("siso-nyquist-chart-slot", "Nyquist"),
    `</div>`,
    `<div class="chart-card">`,
    renderPlaneControls("rl"),
    `<div id="siso-rl-chart-slot" class="chart-container chart-interactive-slot" title="Clique sobre qualquer ramo para congelar os polos em malha fechada no ganho K"></div>`,
    `<div id="siso-rl-datatip" class="chart-datatip-bar" aria-live="polite" hidden></div>`,
    `<div id="siso-rl-singular" aria-live="polite"></div>`,
    renderSisoExportBarHtml("siso-rl-chart-slot", "Lugar das Raízes"),
    `</div>`,
    `<div class="chart-card">`,
    `<div id="siso-time-chart-slot" class="chart-container"></div>`,
    renderSisoExportBarHtml("siso-time-chart-slot", "Resposta ao Degrau"),
    `</div>`,
    `</div>`,
    `<details><summary>Tabela acessível do diagrama de Bode (WCAG 2.2 AA)</summary><div id="siso-bode-table-slot"></div></details>`,
    `<details><summary>Tabela acessível do diagrama de Nyquist (WCAG 2.2 AA)</summary><div id="siso-nyquist-table-slot"></div></details>`,
    `<details><summary>Tabela acessível do Lugar das Raízes (WCAG 2.2 AA)</summary><div id="siso-rl-table-slot"></div></details>`,
    `<details><summary>Tabela acessível da resposta ao degrau SISO (WCAG 2.2 AA)</summary><div id="siso-time-table-slot"></div></details>`,
    `</div>`,
    `</div>`,
    `<section id="siso-compensator-modal" class="modal-dialog new-object-modal" role="dialog" aria-modal="true" aria-labelledby="siso-comp-modal-title" hidden>`,
    `<div class="modal-header">`,
    `<h2 id="siso-comp-modal-title">Editor de Compensador Dinâmico C(s) [Contínuo]</h2>`,
    `<button type="button" id="btn-siso-close-comp" class="touch-control btn-secondary btn-small" data-action="siso-close-comp">Fechar</button>`,
    `</div>`,
    `<div class="new-object-mode-bar" role="tablist" aria-label="Modo de edição do compensador">`,
    `<button type="button" id="btn-siso-comp-mode-tf" class="touch-control btn-primary btn-small" data-siso-comp-mode="tf">Função de Transferência (num / den)</button>`,
    `<button type="button" id="btn-siso-comp-mode-zpk" class="touch-control btn-secondary btn-small" data-siso-comp-mode="zpk">Polos &amp; Zeros (K, z_i, p_i)</button>`,
    `</div>`,
    `<div id="siso-comp-modal-error" class="field-error" role="alert" hidden></div>`,
    `<div id="siso-comp-panel-tf" class="new-obj-panel">`,
    `<div class="typed-tf-builder-grid">`,
    `<div class="tool-field"><label id="siso-comp-num-label" for="siso-comp-num">Numerador N_c(s) (ordem decrescente, ex.: 1 2)</label><input id="siso-comp-num" type="text" class="touch-control" value="1" /></div>`,
    `<div class="tool-field"><label id="siso-comp-den-label" for="siso-comp-den">Denominador D_c(s) (ordem decrescente, ex.: 1 10)</label><input id="siso-comp-den" type="text" class="touch-control" value="1" /></div>`,
    `</div>`,
    `<p id="siso-comp-preview" class="dock-item-summary">C(s) = 1</p>`,
    `</div>`,
    `<div id="siso-comp-panel-zpk" class="new-obj-panel" hidden>`,
    `<p id="siso-comp-zpk-hint" class="dock-item-summary">Em tempo contínuo (s), polos estáveis ficam no semiplano esquerdo Re(s) &lt; 0 (ex: polo em -5, integrador em s = 0).</p>`,
    `<div class="tool-field"><label for="siso-comp-zpk-gain">Ganho K</label><input id="siso-comp-zpk-gain" type="text" inputmode="decimal" data-decimal step="0.1" class="touch-control" value="1" /></div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-siso-add-zero" class="touch-control btn-secondary btn-small" data-action="siso-add-zero">+ Adicionar Zero</button>`,
    `<button type="button" id="btn-siso-add-pole" class="touch-control btn-secondary btn-small" data-action="siso-add-pole">+ Adicionar Polo</button>`,
    `</div>`,
    `<div id="siso-comp-zeros-list" class="fuzzy-mf-params-list"></div>`,
    `<div id="siso-comp-poles-list" class="fuzzy-mf-params-list"></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-siso-apply-comp" class="touch-control btn-primary" data-action="siso-apply-comp">Aplicar Compensador C(s)</button>`,
    `<button type="button" id="btn-siso-reset-comp" class="touch-control btn-secondary" data-action="siso-reset-comp">Resetar para C(s) = K</button>`,
    `</div>`,
    `</section>`,
    `</section>`,
  ].join("\n");
}

function formatPolyExpression(coeffs: readonly number[], decimals: number, varSym: "s" | "z"): string {
  const deg = coeffs.length - 1;
  const terms: string[] = [];
  for (let i = 0; i < coeffs.length; i += 1) {
    const c = coeffs[i];
    if (Math.abs(c) < 1e-12) continue;
    const p = deg - i;
    const absC = Math.abs(c);
    const numStr =
      Number.isInteger(absC) && absC < 1e9
        ? String(absC)
        : formatNumericDisplay(absC, Math.min(decimals, 3));
    const sign = c < 0 ? (terms.length === 0 ? "-" : " - ") : (terms.length === 0 ? "" : " + ");
    if (p === 0) {
      terms.push(`${sign}${numStr}`);
    } else {
      const prefix = Math.abs(absC - 1) < 1e-9 ? "" : `${numStr}·`;
      const varPart = p === 1 ? varSym : `${varSym}^${p}`;
      terms.push(`${sign}${prefix}${varPart}`);
    }
  }
  return terms.length > 0 ? terms.join("") : "0";
}

type SisoAnalyticalDesignType = "pid" | "lead" | "lag" | "lead_lag";

interface SisoDesignMarginsSnapshot {
  gmDb: number | null;
  pmDeg: number | null;
  omegaGc: number | null;
  omegaPc: number | null;
  stable: boolean | null;
}

function extractSisoPoly1d(raw: unknown): number[] | null {
  if (isPlainObject(raw) && Array.isArray(raw.data)) {
    const nums = raw.data.filter((v): v is number => typeof v === "number" && Number.isFinite(v));
    return nums.length > 0 ? nums : null;
  }
  if (!Array.isArray(raw) || raw.length === 0) return null;
  if (raw.every((v) => typeof v === "number" && Number.isFinite(v))) {
    return raw as number[];
  }
  if (Array.isArray(raw[0])) {
    const row0 = raw[0] as unknown[];
    if (row0.every((v) => typeof v === "number" && Number.isFinite(v))) {
      return row0 as number[];
    }
    if (isPlainObject(row0[0]) && Array.isArray(row0[0].data)) {
      const nums = (row0[0].data as unknown[]).filter(
        (v): v is number => typeof v === "number" && Number.isFinite(v),
      );
      return nums.length > 0 ? nums : null;
    }
    if (Array.isArray(row0[0])) {
      const cell0 = row0[0] as unknown[];
      if (cell0.every((v) => typeof v === "number" && Number.isFinite(v))) {
        return cell0 as number[];
      }
    }
  }
  return null;
}

function extractMarginsSnapshot(raw: unknown): SisoDesignMarginsSnapshot | null {
  if (!isPlainObject(raw)) return null;
  const pickNum = (...keys: string[]): number | null => {
    for (const k of keys) {
      const v = raw[k];
      if (typeof v === "number" && Number.isFinite(v)) return v;
    }
    return null;
  };
  const gmDb = pickNum("critical_gain_margin_db", "gain_margin_db", "achieved_gain_margin_db");
  const pmDeg = pickNum("critical_phase_margin_deg", "phase_margin_deg", "achieved_phase_margin_deg");
  const omegaGc = pickNum("critical_omega_gc", "omega_gc", "achieved_omega_gc");
  const omegaPc = pickNum("critical_omega_pc", "omega_pc", "achieved_omega_pc");
  const stable =
    typeof raw.closed_loop_stable === "boolean"
      ? raw.closed_loop_stable
      : typeof raw.stable === "boolean"
        ? raw.stable
        : null;
  if (gmDb === null && pmDeg === null && omegaGc === null && omegaPc === null && stable === null) {
    return null;
  }
  return { gmDb, pmDeg, omegaGc, omegaPc, stable };
}

function normalizeSisoControllerDtoForWorkspace(
  res: SisoCompensatorDesignResult,
  designType: SisoAnalyticalDesignType,
): { dto: Record<string, unknown>; tfPolys: { num: number[]; den: number[] } | null } {
  const tfCandidate = isPlainObject(res.controller_tf)
    ? res.controller_tf
    : isPlainObject(res.controller) && res.controller.kind === "TransferFunction"
      ? res.controller
      : null;

  if (tfCandidate) {
    const num1d = extractSisoPoly1d(tfCandidate.num);
    const den1d = extractSisoPoly1d(tfCandidate.den);
    if (num1d && den1d) {
      const dt = typeof tfCandidate.dt === "number" && Number.isFinite(tfCandidate.dt) ? tfCandidate.dt : null;
      const variable =
        typeof tfCandidate.variable === "string" && tfCandidate.variable.trim()
          ? tfCandidate.variable.trim()
          : dt === null
            ? "s"
            : "z";
      const id =
        typeof tfCandidate.id === "string" && tfCandidate.id.trim()
          ? tfCandidate.id.trim()
          : `ctrl-${designType}-siso`;
      const revision =
        typeof tfCandidate.revision === "number" && Number.isInteger(tfCandidate.revision) && tfCandidate.revision >= 0
          ? tfCandidate.revision
          : 1;
      const dto: Record<string, unknown> = {
        schema_version: "1.0.0",
        kind: "TransferFunction",
        id,
        revision,
        dt,
        variable,
        poly_order: tfCandidate.poly_order === "ascending" ? "ascending" : "descending",
        num: [[{ dtype: "float64", order: "C", shape: [num1d.length], data: num1d }]],
        den: [[{ dtype: "float64", order: "C", shape: [den1d.length], data: den1d }]],
        input_names: Array.isArray(tfCandidate.input_names) ? tfCandidate.input_names : ["e"],
        output_names: Array.isArray(tfCandidate.output_names) ? tfCandidate.output_names : ["u"],
        units: isPlainObject(tfCandidate.units)
          ? tfCandidate.units
          : { time: "s", inputs: ["e"], outputs: ["u"] },
        provenance: isPlainObject(tfCandidate.provenance)
          ? tfCandidate.provenance
          : { algorithm: `frequency.design_${designType}`, library: "control_lab" },
      };
      return { dto, tfPolys: { num: num1d, den: den1d } };
    }
  }

  return {
    dto: isPlainObject(res.controller) ? structuredClone(res.controller) : {},
    tfPolys: null,
  };
}

export class SisoView {
  private readonly shell: ControlLabShell;
  private readonly container: HTMLElement;

  private readonly panelEl: HTMLElement | null;
  private readonly loopDiagramBarEl: HTMLElement | null;
  private readonly mimoGuardCalloutEl: HTMLElement | null;
  private readonly mimoGuardMsgEl: HTMLElement | null;
  private readonly gainSliderLabelEl: HTMLElement | null;
  private readonly gainSliderEl: HTMLElement | null;
  private readonly tunerStatusEl: HTMLElement | null;
  private readonly editCompBtnEl: HTMLElement | null;

  private readonly wMinEl: HTMLInputElement | null;
  private readonly wMaxEl: HTMLInputElement | null;
  private readonly nPointsEl: HTMLInputElement | null;
  private readonly delayEl: HTMLInputElement | null;
  private readonly usePadeEl: HTMLInputElement | null;
  private readonly padeOrderEl: HTMLInputElement | null;
  private readonly feedbackSignEl: HTMLSelectElement | null;
  private readonly rlKMaxEl: HTMLInputElement | null;
  private readonly rlZetaEl: HTMLInputElement | null;
  private readonly stepAmpEl: HTMLInputElement | null;
  private readonly stepTFinalEl: HTMLInputElement | null;

  private readonly diagnosticsPanelEl: HTMLElement | null;
  private readonly bodeChartSlotEl: HTMLElement | null;
  private readonly bodeDatatipEl: HTMLElement | null;
  private readonly nyquistChartSlotEl: HTMLElement | null;
  private readonly nyquistCriterionSlotEl: HTMLElement | null;
  private readonly nyquistDatatipEl: HTMLElement | null;
  private readonly rlChartSlotEl: HTMLElement | null;
  private readonly rlDatatipEl: HTMLElement | null;
  private readonly timeChartSlotEl: HTMLElement | null;

  private readonly bodeTableSlotEl: HTMLElement | null;
  private readonly nyquistTableSlotEl: HTMLElement | null;
  private readonly rlTableSlotEl: HTMLElement | null;
  private readonly timeTableSlotEl: HTMLElement | null;

  private readonly compModalEl: HTMLElement | null;
  private readonly compModalTitleEl: HTMLElement | null;
  private readonly compModalErrEl: HTMLElement | null;
  private readonly compModeTfBtnEl: HTMLElement | null;
  private readonly compModeZpkBtnEl: HTMLElement | null;
  private readonly compPanelTfEl: HTMLElement | null;
  private readonly compPanelZpkEl: HTMLElement | null;
  private readonly compNumLabelEl: HTMLElement | null;
  private readonly compDenLabelEl: HTMLElement | null;
  private readonly compNumEl: HTMLInputElement | null;
  private readonly compDenEl: HTMLInputElement | null;
  private readonly compPreviewEl: HTMLElement | null;
  private readonly compZpkHintEl: HTMLElement | null;
  private readonly compZpkGainEl: HTMLInputElement | null;
  private readonly compZerosListEl: HTMLElement | null;
  private readonly compPolesListEl: HTMLElement | null;
  private readonly compApplyBtnEl: HTMLElement | null;
  private readonly compResetBtnEl: HTMLElement | null;

  private readonly designTypeEl: HTMLSelectElement | null;
  private readonly designPmDegEl: HTMLInputElement | null;
  private readonly designWcEl: HTMLInputElement | null;
  private readonly designDcBoostFieldEl: HTMLElement | null;
  private readonly designDcBoostEl: HTMLInputElement | null;
  private readonly designPidGainsGroupEl: HTMLElement | null;
  private readonly designKpEl: HTMLInputElement | null;
  private readonly designKiEl: HTMLInputElement | null;
  private readonly designKdEl: HTMLInputElement | null;
  private readonly designNEl: HTMLInputElement | null;
  private readonly designResultEl: HTMLElement | null;
  private readonly phase17PanelEl: HTMLElement | null;
  private readonly phase17MethodEl: HTMLSelectElement | null;
  private readonly phase17StructureEl: HTMLSelectElement | null;
  private readonly phase17FieldsEl: HTMLElement | null;
  private readonly phase17StatusEl: HTMLElement | null;
  private readonly phase17ResultEl: HTMLElement | null;
  private readonly phase17SubmitEl: HTMLButtonElement | null;
  private phase17LastForm: { method: Phase17TuningMethod; structure: Phase17TuningStructure } | null = null;
  private phase17DraftValues = new Map<Phase17TuningMethod, Record<string, string>>();
  private phase17PlantKey: string | null = null;
  private phase17IsDiscrete: boolean | null = null;
  private phase17RequestGeneration = 0;
  private phase17Busy = false;


  private compEditorMode: "tf" | "zpk" = "tf";
  private draftZeros: Array<{ re: number; im: number }> = [];
  private draftPoles: Array<{ re: number; im: number }> = [];
  private lastAnalyticalDesign: {
    designType: SisoAnalyticalDesignType;
    result: SisoCompensatorDesignResult;
    marginsBefore: SisoDesignMarginsSnapshot | null;
    marginsAfter: SisoDesignMarginsSnapshot | null;
  } | null = null;

  private isGainPreviewActive = false;
  private dragStartGain = 1.0;
  private previewInFlight = false;
  private readonly views: Record<Plane, PlaneView> = { nyquist: defaultView(), rl: defaultView() };

  private lastBodeModelRef: BodeChartModel | null = null;
  private lastNyquistModelRef: NyquistChartModel | null = null;
  private lastRlModelRef: RootLocusChartModel | null = null;

  private selectedBodeTip: BodeDatatipInspection | null = null;
  private selectedNyquistTip: NyquistDatatipInspection | null = null;
  private frozenRlTip: RootLocusDatatipInspection | null = null;

  constructor(options: SisoViewOptions) {
    this.shell = options.shell;
    this.container = options.container;

    this.panelEl = this.container.querySelector<HTMLElement>("#siso-workspace-panel");
    this.loopDiagramBarEl = this.container.querySelector<HTMLElement>("#siso-loop-diagram-bar");
    this.mimoGuardCalloutEl = this.container.querySelector<HTMLElement>("#siso-mimo-guard-callout");
    this.mimoGuardMsgEl = this.container.querySelector<HTMLElement>("#siso-mimo-guard-msg");
    this.gainSliderLabelEl = this.container.querySelector<HTMLElement>("#siso-gain-slider-label");
    this.gainSliderEl = this.container.querySelector<HTMLElement>("#siso-gain-slider");
    this.tunerStatusEl = this.container.querySelector<HTMLElement>("#siso-tuner-status");
    this.editCompBtnEl = this.container.querySelector<HTMLElement>("#btn-siso-edit-compensator");

    this.wMinEl = this.container.querySelector<HTMLInputElement>("#siso-w-min");
    this.wMaxEl = this.container.querySelector<HTMLInputElement>("#siso-w-max");
    this.nPointsEl = this.container.querySelector<HTMLInputElement>("#siso-n-points");
    this.delayEl = this.container.querySelector<HTMLInputElement>("#siso-delay");
    this.usePadeEl = this.container.querySelector<HTMLInputElement>("#siso-use-pade");
    this.padeOrderEl = this.container.querySelector<HTMLInputElement>("#siso-pade-order");
    this.feedbackSignEl = this.container.querySelector<HTMLSelectElement>("#siso-feedback-sign");
    this.rlKMaxEl = this.container.querySelector<HTMLInputElement>("#siso-rl-kmax");
    this.rlZetaEl = this.container.querySelector<HTMLInputElement>("#siso-rl-zeta");
    this.stepAmpEl = this.container.querySelector<HTMLInputElement>("#siso-step-amp");
    this.stepTFinalEl = this.container.querySelector<HTMLInputElement>("#siso-step-tfinal");

    this.diagnosticsPanelEl = this.container.querySelector<HTMLElement>("#siso-diagnostics-panel");
    this.bodeChartSlotEl = this.container.querySelector<HTMLElement>("#siso-bode-chart-slot");
    this.bodeDatatipEl = this.container.querySelector<HTMLElement>("#siso-bode-datatip");
    this.nyquistChartSlotEl = this.container.querySelector<HTMLElement>("#siso-nyquist-chart-slot");
    this.nyquistCriterionSlotEl = this.container.querySelector<HTMLElement>("#siso-nyquist-criterion-slot");
    this.nyquistDatatipEl = this.container.querySelector<HTMLElement>("#siso-nyquist-datatip");
    this.rlChartSlotEl = this.container.querySelector<HTMLElement>("#siso-rl-chart-slot");
    this.rlDatatipEl = this.container.querySelector<HTMLElement>("#siso-rl-datatip");
    this.timeChartSlotEl = this.container.querySelector<HTMLElement>("#siso-time-chart-slot");

    this.bodeTableSlotEl = this.container.querySelector<HTMLElement>("#siso-bode-table-slot");
    this.nyquistTableSlotEl = this.container.querySelector<HTMLElement>("#siso-nyquist-table-slot");
    this.rlTableSlotEl = this.container.querySelector<HTMLElement>("#siso-rl-table-slot");
    this.timeTableSlotEl = this.container.querySelector<HTMLElement>("#siso-time-table-slot");

    this.compModalEl = this.container.querySelector<HTMLElement>("#siso-compensator-modal");
    this.compModalTitleEl = this.container.querySelector<HTMLElement>("#siso-comp-modal-title");
    this.compModalErrEl = this.container.querySelector<HTMLElement>("#siso-comp-modal-error");
    this.compModeTfBtnEl = this.container.querySelector<HTMLElement>("#btn-siso-comp-mode-tf");
    this.compModeZpkBtnEl = this.container.querySelector<HTMLElement>("#btn-siso-comp-mode-zpk");
    this.compPanelTfEl = this.container.querySelector<HTMLElement>("#siso-comp-panel-tf");
    this.compPanelZpkEl = this.container.querySelector<HTMLElement>("#siso-comp-panel-zpk");
    this.compNumLabelEl = this.container.querySelector<HTMLElement>("#siso-comp-num-label");
    this.compDenLabelEl = this.container.querySelector<HTMLElement>("#siso-comp-den-label");
    this.compNumEl = this.container.querySelector<HTMLInputElement>("#siso-comp-num");
    this.compDenEl = this.container.querySelector<HTMLInputElement>("#siso-comp-den");
    this.compPreviewEl = this.container.querySelector<HTMLElement>("#siso-comp-preview");
    this.compZpkHintEl = this.container.querySelector<HTMLElement>("#siso-comp-zpk-hint");
    this.compZpkGainEl = this.container.querySelector<HTMLInputElement>("#siso-comp-zpk-gain");
    this.compZerosListEl = this.container.querySelector<HTMLElement>("#siso-comp-zeros-list");
    this.compPolesListEl = this.container.querySelector<HTMLElement>("#siso-comp-poles-list");
    this.compApplyBtnEl = this.container.querySelector<HTMLElement>("#btn-siso-apply-comp");
    this.compResetBtnEl = this.container.querySelector<HTMLElement>("#btn-siso-reset-comp");

    this.designTypeEl = this.container.querySelector<HTMLSelectElement>("#siso-design-type");
    this.designPmDegEl = this.container.querySelector<HTMLInputElement>("#siso-design-pm-deg");
    this.designWcEl = this.container.querySelector<HTMLInputElement>("#siso-design-wc");
    this.designDcBoostFieldEl = this.container.querySelector<HTMLElement>("#siso-design-dc-boost-field");
    this.designDcBoostEl = this.container.querySelector<HTMLInputElement>("#siso-design-dc-boost");
    this.designPidGainsGroupEl = this.container.querySelector<HTMLElement>("#siso-design-pid-gains-group");
    this.designKpEl = this.container.querySelector<HTMLInputElement>("#siso-design-kp");
    this.designKiEl = this.container.querySelector<HTMLInputElement>("#siso-design-ki");
    this.designKdEl = this.container.querySelector<HTMLInputElement>("#siso-design-kd");
    this.designNEl = this.container.querySelector<HTMLInputElement>("#siso-design-n");
    this.designResultEl = this.container.querySelector<HTMLElement>("#siso-analytical-design-result");
    this.phase17PanelEl = this.container.querySelector<HTMLElement>("#phase17-siso-tuning");
    this.phase17MethodEl = this.phase17PanelEl?.querySelector<HTMLSelectElement>("#phase17-tune-method") ?? null;
    this.phase17StructureEl = this.phase17PanelEl?.querySelector<HTMLSelectElement>("#phase17-tune-structure") ?? null;
    this.phase17FieldsEl = this.phase17PanelEl?.querySelector<HTMLElement>("#phase17-tune-fields") ?? null;
    this.phase17StatusEl = this.phase17PanelEl?.querySelector<HTMLElement>("#phase17-tune-status") ?? null;
    this.phase17ResultEl = this.phase17PanelEl?.querySelector<HTMLElement>("#phase17-tune-result") ?? null;
    this.phase17SubmitEl = this.phase17PanelEl?.querySelector<HTMLButtonElement>("#btn-phase17-siso-tune") ?? null;


    this.bindEvents();
    this.syncAnalyticalDesignFieldVisibility();
  }

  public isPreviewActive(): boolean {
    const bode = this.shell.getSisoWorkspace().getBodeChartModel();
    return this.isGainPreviewActive || bode?.series_semantics === "preview";
  }

  private getActiveDomainInfo(): { isDiscrete: boolean; dt: number | null; varSym: "s" | "z" } {
    const dt = this.shell.getSisoWorkspace().getActivePlantDt();
    const isDiscrete = dt !== null && dt > 0;
    return {
      isDiscrete,
      dt,
      varSym: isDiscrete ? "z" : "s",
    };
  }

  private hasValidSisoPlant(): boolean {
    const sel = this.shell.getTypedWorkspace().getEffectiveSelection("frequencyPlant");
    if (!sel) return false;
    return !detectPlantDimensions(sel.object).isMimo;
  }

  private readEvalOptions() {
    return {
      customWMin: this.wMinEl?.value.trim() ? parseDecimalInput(this.wMinEl.value) : undefined,
      customWMax: this.wMaxEl?.value.trim() ? parseDecimalInput(this.wMaxEl.value) : undefined,
      customNPoints: this.nPointsEl ? parseDecimalInput(this.nPointsEl.value) : 200,
      customDelay: this.delayEl ? parseDecimalInput(this.delayEl.value) : 0,
      customUsePade: this.usePadeEl ? this.usePadeEl.checked : false,
      customPadeOrder: this.padeOrderEl ? parseDecimalInput(this.padeOrderEl.value) : 1,
    };
  }

  private triggerPreviewEvalIfReady(): void {
    if (!this.hasValidSisoPlant() || this.previewInFlight) return;
    this.previewInFlight = true;
    void this.shell
      .getSisoWorkspace()
      .evaluateBodeAndMargins({
        previewOnly: true,
        ...this.readEvalOptions(),
      })
      .catch(() => undefined)
      .finally(() => {
        this.previewInFlight = false;
      });
  }

  private updateTfPreviewText(): void {
    if (!this.compPreviewEl) return;
    const { varSym } = this.getActiveDomainInfo();
    const decimals = this.shell.getDisplayDecimals();
    const parseDraft = (raw: string | undefined): number[] => {
      if (!raw) return [1];
      const nums = numericInputTokens(raw)
        .map((s) => s.trim())
        .filter(Boolean)
        .map(parseDecimalInput);
      return nums.length > 0 && nums.every(Number.isFinite) ? nums : [1];
    };
    const numExpr = formatPolyExpression(parseDraft(this.compNumEl?.value), decimals, varSym);
    const denExpr = formatPolyExpression(parseDraft(this.compDenEl?.value), decimals, varSym);
    this.compPreviewEl.textContent = `C(${varSym}) = K · (${numExpr}) / (${denExpr})`;
  }

  private bindPlaneControls(plane: Plane): void {
    const view = this.views[plane];
    const redraw = () => {
      if (plane === "nyquist") this.renderNyquistSlotAndTip();
      else this.renderRootLocusSlotAndTip();
    };
    for (const [action] of planeControls) {
      this.container.querySelector(`#siso-${plane}-${action}`)?.addEventListener("click", () => {
        switch (action) {
          case "focus":
          case "full":
          case "curve":
          case "domain":
          case "reset":
            Object.assign(view, defaultView(), { showMargins: view.showMargins, viewMode: action === "reset" ? "focus" : action });
            for (const mode of ["focus", "full", "curve", "domain"]) {
              this.container.querySelector(`#siso-${plane}-${mode}`)?.setAttribute("aria-pressed", String(view.viewMode === mode));
            }
            break;
          case "in":
          case "out": {
            const zoom = action === "in" ? Math.min(64, view.zoom * 1.5) : Math.max(0.125, view.zoom / 1.5);
            // The offsets are fractions of the visible span. Keep the current center fixed.
            view.panX *= zoom / view.zoom;
            view.panY *= zoom / view.zoom;
            view.zoom = zoom;
            break;
          }
          case "left": view.panX -= 0.2; break;
          case "right": view.panX += 0.2; break;
          case "up": view.panY += 0.2; break;
          case "down": view.panY -= 0.2; break;
        }
        redraw();
      });
    }
    if (plane === "nyquist") {
      const margins = this.container.querySelector<HTMLInputElement>("#siso-nyquist-margins");
      margins?.addEventListener("change", () => {
        view.showMargins = margins.checked;
        redraw();
      });
    }
  }

  private bindEvents(): void {
    this.bindPlaneControls("nyquist");
    this.bindPlaneControls("rl");
    const sisoWorkspace = this.shell.getSisoWorkspace();

    this.container
      .querySelector<HTMLElement>('[data-action="siso-open-mimo"]')
      ?.addEventListener("click", () => {
        this.shell.switchTab("mimo_frequency");
      });

    const changePhase17Form = (): void => {
      this.updatePhase17Form();
      this.invalidatePhase17Result();
    };
    this.delayEl?.addEventListener("input", () => {
      const plant = this.shell.getTypedWorkspace().getEffectiveSelection("frequencyPlant")?.object ?? null;
      this.syncPhase17Plant(plant, detectPlantDimensions(plant).isMimo, sisoWorkspace.getFeedbackSign());
    });
    this.phase17MethodEl?.addEventListener("change", changePhase17Form);
    this.phase17StructureEl?.addEventListener("change", changePhase17Form);
    this.phase17FieldsEl?.addEventListener("input", () => this.invalidatePhase17Result());
    this.phase17FieldsEl?.addEventListener("change", (event) => {
      const id = (event.target as HTMLSelectElement | null)?.id;
      if (id === "phase17-tune-field-target_mode" || id === "phase17-tune-field-reduction_mode") {
        this.updatePhase17Form();
        this.phase17FieldsEl?.querySelector<HTMLSelectElement>(`#${id}`)?.focus();
      }
    });
    this.phase17SubmitEl?.addEventListener("click", () => {
      void this.handlePhase17Tune().catch((err: unknown) => {
        if (this.phase17StatusEl) this.phase17StatusEl.textContent = "";
        this.shell.presentError(err);
      });
    });

    this.designTypeEl?.addEventListener("change", () => {
      this.syncAnalyticalDesignFieldVisibility();
    });

    this.container
      .querySelector<HTMLElement>('[data-action="siso-analytical-design"]')
      ?.addEventListener("click", () => {
        void this.handleAnalyticalDesign().catch((err: unknown) => {
          this.shell.presentError(err);
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="siso-eval-all"]')
      ?.addEventListener("click", () => {
        const kMax = this.rlKMaxEl?.value.trim() ? parseDecimalInput(this.rlKMaxEl.value) : undefined;
        const zeta = this.rlZetaEl ? parseDecimalInput(this.rlZetaEl.value) : 0.5;
        const amp = this.stepAmpEl ? parseDecimalInput(this.stepAmpEl.value) : 1;
        const tf = this.stepTFinalEl ? parseDecimalInput(this.stepTFinalEl.value) : 10;
        void (async () => {
          await sisoWorkspace.evaluateBodeAndMargins(this.readEvalOptions());
          await sisoWorkspace.evaluateRootLocus({
            k_max: kMax,
            damping_ratio: zeta,
          });
          await sisoWorkspace.evaluateStepResponse({
            amplitude: amp,
            t_final: tf,
          });
        })().catch((err: unknown) => {
          this.shell.presentError(err);
        });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="siso-eval-bode"]')
      ?.addEventListener("click", () => {
        void sisoWorkspace
          .evaluateBodeAndMargins(this.readEvalOptions())
          .catch((err: unknown) => {
            this.shell.presentError(err);
          });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="siso-eval-rl"]')
      ?.addEventListener("click", () => {
        const kMax = this.rlKMaxEl?.value.trim() ? parseDecimalInput(this.rlKMaxEl.value) : undefined;
        const zeta = this.rlZetaEl ? parseDecimalInput(this.rlZetaEl.value) : 0.5;
        void sisoWorkspace
          .evaluateRootLocus({
            k_max: kMax,
            damping_ratio: zeta,
          })
          .catch((err: unknown) => {
            this.shell.presentError(err);
          });
      });

    this.container
      .querySelector<HTMLElement>('[data-action="siso-eval-step"]')
      ?.addEventListener("click", () => {
        const amp = this.stepAmpEl ? parseDecimalInput(this.stepAmpEl.value) : 1;
        const tf = this.stepTFinalEl ? parseDecimalInput(this.stepTFinalEl.value) : 10;
        void sisoWorkspace
          .evaluateStepResponse({
            amplitude: amp,
            t_final: tf,
          })
          .catch((err: unknown) => {
            this.shell.presentError(err);
          });
      });

    this.feedbackSignEl?.addEventListener("change", () => {
      const val = this.feedbackSignEl?.value === "positive" ? "positive" : "negative";
      sisoWorkspace.setFeedbackSign(val);
    });

    this.container
      .querySelector<HTMLElement>("#btn-siso-edit-compensator")
      ?.addEventListener("click", () => {
        this.openCompensatorModal();
      });

    this.container
      .querySelector<HTMLElement>("#btn-siso-close-comp")
      ?.addEventListener("click", () => {
        this.closeCompensatorModal();
      });

    this.compModeTfBtnEl?.addEventListener("click", () => {
      this.compEditorMode = "tf";
      this.syncCompensatorModal();
    });
    this.compModeZpkBtnEl?.addEventListener("click", () => {
      this.compEditorMode = "zpk";
      this.syncCompensatorModal();
    });

    this.compNumEl?.addEventListener("input", () => this.updateTfPreviewText());
    this.compDenEl?.addEventListener("input", () => this.updateTfPreviewText());

    this.container
      .querySelector<HTMLElement>('[data-action="siso-add-zero"]')
      ?.addEventListener("click", () => {
        const { isDiscrete } = this.getActiveDomainInfo();
        this.draftZeros.push({ re: isDiscrete ? 0.5 : -1, im: 0 });
        this.renderZpkLists();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="siso-add-pole"]')
      ?.addEventListener("click", () => {
        const { isDiscrete } = this.getActiveDomainInfo();
        this.draftPoles.push({ re: isDiscrete ? 0.8 : -5, im: 0 });
        this.renderZpkLists();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="siso-apply-comp"]')
      ?.addEventListener("click", () => {
        this.applyCompensatorFromModal();
      });

    this.container
      .querySelector<HTMLElement>('[data-action="siso-reset-comp"]')
      ?.addEventListener("click", () => {
        sisoWorkspace.resetCompensator();
        this.draftZeros = [];
        this.draftPoles = [];
        if (this.compNumEl) this.compNumEl.value = "1";
        if (this.compDenEl) this.compDenEl.value = "1";
        this.closeCompensatorModal();
        this.render();
        if (this.hasValidSisoPlant() && sisoWorkspace.getBodeChartModel() !== null) {
          void this.reEvaluateAllCharts();
        }
      });

    if (this.gainSliderEl) {
      this.gainSliderEl.addEventListener("pointerdown", (ev: PointerEvent) => {
        this.dragStartGain = sisoWorkspace.getCompensatorGain();
        this.isGainPreviewActive = true;
        try {
          this.gainSliderEl?.setPointerCapture?.(ev.pointerId);
        } catch {
          // Fallback em ambientes sem pointer capture
        }
        this.renderTunerControls();
      });

      this.gainSliderEl.addEventListener("pointermove", (ev: PointerEvent) => {
        if (!this.isGainPreviewActive || !this.gainSliderEl) return;
        const rect =
          (this.gainSliderEl as unknown as { getBoundingClientRect?: () => DOMRect })?.getBoundingClientRect?.();
        const ratio =
          rect && rect.width > 0
            ? Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width))
            : 0.5;
        const nextGain = Number((0.1 + ratio * (20 - 0.1)).toFixed(2));
        sisoWorkspace.setCompensatorGain(nextGain);
        this.triggerPreviewEvalIfReady();
      });

      this.gainSliderEl.addEventListener("pointerup", (ev: PointerEvent) => {
        if (!this.isGainPreviewActive) return;
        this.isGainPreviewActive = false;
        try {
          if (this.gainSliderEl?.hasPointerCapture?.(ev.pointerId)) {
            this.gainSliderEl.releasePointerCapture?.(ev.pointerId);
          }
        } catch {
          // ignore
        }
        if (this.hasValidSisoPlant()) {
          void sisoWorkspace
            .evaluateBodeAndMargins({
              previewOnly: false,
              ...this.readEvalOptions(),
            })
            .catch((err: unknown) => this.shell.presentError(err));
        } else {
          this.render();
        }
      });

      const cancelGainDrag = (): void => {
        if (!this.isGainPreviewActive) return;
        this.isGainPreviewActive = false;
        sisoWorkspace.setCompensatorGain(this.dragStartGain);
        this.render();
      };
      this.gainSliderEl.addEventListener("pointercancel", cancelGainDrag);
      this.gainSliderEl.addEventListener("blur", cancelGainDrag);

      this.gainSliderEl.addEventListener("keydown", (ev: KeyboardEvent) => {
        const { varSym } = this.getActiveDomainInfo();
        const cfg: AccessibleSliderConfig = {
          min: 0.1,
          max: 20,
          step: 0.1,
          value: sisoWorkspace.getCompensatorGain(),
          label: `Ganho do compensador C(${varSym}) = K`,
        };
        const res = handleSliderKeyDown(ev.key, cfg);
        if (!res.handled) return;
        ev.preventDefault();
        if (res.cancelled) {
          cancelGainDrag();
          return;
        }
        const safeK = Math.max(0.1, Number(res.nextValue.toFixed(2)));
        sisoWorkspace.setCompensatorGain(safeK);
        if (res.committed && this.hasValidSisoPlant()) {
          void sisoWorkspace
            .evaluateBodeAndMargins({
              previewOnly: false,
              ...this.readEvalOptions(),
            })
            .catch((err: unknown) => this.shell.presentError(err));
        }
      });
    }

    this.bodeChartSlotEl?.addEventListener("click", (ev: Event) => {
      const model = sisoWorkspace.getBodeChartModel();
      if (!model || !this.bodeChartSlotEl) return;
      const { svgX } = extractSvgClickPoint(this.bodeChartSlotEl, ev, 640, 480);
      const tip = inspectBodeAtSvgPoint(model, svgX);
      if (tip) {
        this.selectedBodeTip = tip;
        this.renderBodeSlotAndTip();
      }
    });

    this.nyquistChartSlotEl?.addEventListener("click", (ev: Event) => {
      const model = sisoWorkspace.getNyquistChartModel();
      if (!model || !this.nyquistChartSlotEl || this.views.nyquist.viewMode === "domain") return;
      const { svgX, svgY } = extractSvgClickPoint(this.nyquistChartSlotEl, ev, 640, 400);
      const tip = inspectNyquistAtSvgPoint({ ...model, ...this.views.nyquist }, svgX, svgY);
      if (tip) {
        this.selectedNyquistTip = tip;
        this.renderNyquistSlotAndTip();
      }
    });

    this.rlChartSlotEl?.addEventListener("click", (ev: Event) => {
      const model = sisoWorkspace.getRootLocusChartModel();
      if (!model || !this.rlChartSlotEl) return;
      const { svgX, svgY } = extractSvgClickPoint(this.rlChartSlotEl, ev, 640, 420);
      const tip = inspectRootLocusAtSvgPoint({ ...model, ...this.views.rl }, svgX, svgY);
      if (tip) {
        this.frozenRlTip = tip;
        this.renderRootLocusSlotAndTip();
      }
    });
  }

  private syncCompensatorDomainLabels(): void {
    const { isDiscrete, dt, varSym } = this.getActiveDomainInfo();
    const siso = this.shell.getSisoWorkspace();
    const decimals = this.shell.getDisplayDecimals();

    if (this.gainSliderLabelEl) {
      this.gainSliderLabelEl.textContent = `Sintonia do Compensador C(${varSym}) = K`;
    }
    if (this.editCompBtnEl) {
      this.editCompBtnEl.textContent = `Editar Compensador C(${varSym})...`;
    }
    if (this.compModalTitleEl) {
      this.compModalTitleEl.textContent =
        isDiscrete && dt !== null
          ? `Editor de Compensador Dinâmico C(z) [Discreto, dt = ${dt} s]`
          : `Editor de Compensador Dinâmico C(s) [Contínuo]`;
    }
    if (this.compNumLabelEl) {
      this.compNumLabelEl.textContent = isDiscrete
        ? "Numerador N_c(z) (ordem decrescente, ex: 1, -0.5)"
        : "Numerador N_c(s) (ordem decrescente, ex.: 1 2)";
    }
    if (this.compDenLabelEl) {
      this.compDenLabelEl.textContent = isDiscrete
        ? "Denominador D_c(z) (ordem decrescente, ex: 1, -0.8)"
        : "Denominador D_c(s) (ordem decrescente, ex.: 1 10)";
    }
    if (this.compZpkHintEl) {
      this.compZpkHintEl.textContent = isDiscrete
        ? "Em tempo discreto (z), polos estáveis ficam dentro do círculo unitário |z| < 1 (ex: polo em 0.8, integrador em z = 1)."
        : "Em tempo contínuo (s), polos estáveis ficam no semiplano esquerdo Re(s) < 0 (ex: polo em -5, integrador em s = 0).";
    }
    if (this.compApplyBtnEl) {
      this.compApplyBtnEl.textContent = `Aplicar Compensador C(${varSym})`;
    }
    if (this.compResetBtnEl) {
      this.compResetBtnEl.textContent = `Resetar para C(${varSym}) = K`;
    }
    if (this.compPreviewEl) {
      this.compPreviewEl.textContent = `C(${varSym}) = ${siso.formatCompensatorExpression(decimals, varSym)}`;
    }
  }

  private renderTunerControls(): void {
    const sisoWorkspace = this.shell.getSisoWorkspace();
    const decimals = this.shell.getDisplayDecimals();
    const gain = sisoWorkspace.getCompensatorGain();
    const { varSym } = this.getActiveDomainInfo();

    this.syncCompensatorDomainLabels();

    if (this.gainSliderEl) {
      const cfg: AccessibleSliderConfig = {
        min: 0.1,
        max: 20,
        step: 0.1,
        value: gain,
        label: `Ganho do compensador C(${varSym}) = K`,
      };
      const attrs = getSliderAriaAttributes(cfg, decimals);
      for (const [k, v] of Object.entries(attrs)) {
        this.gainSliderEl.setAttribute(k, v);
      }
      this.gainSliderEl.textContent = `Ganho K: ${formatNumericDisplay(gain, Math.min(decimals, 3))}`;
    }

    if (this.tunerStatusEl) {
      this.tunerStatusEl.textContent = this.isPreviewActive()
        ? "Pré-visualizando… (solte para confirmar no Python; exportação bloqueada R-23)"
        : "Sincronizado (pré-visualiza no arraste; confirma no motor Python ao soltar)";
    }

    if (this.feedbackSignEl) {
      this.feedbackSignEl.value = sisoWorkspace.getFeedbackSign();
    }
  }

  private renderLoopDiagramHeader(): void {
    if (!this.loopDiagramBarEl) return;
    const sisoWorkspace = this.shell.getSisoWorkspace();
    const typedWorkspace = this.shell.getTypedWorkspace();
    const decimals = this.shell.getDisplayDecimals();
    const sel = typedWorkspace.getEffectiveSelection("frequencyPlant");
    const fbSign = sisoWorkspace.getFeedbackSign();
    const margins = sisoWorkspace.getMarginsView();
    const { isDiscrete, dt, varSym } = this.getActiveDomainInfo();

    const sumLabel = fbSign === "positive" ? "Σ (r + y)" : "Σ (r - y)";
    const summaryText = sel ? formatDockObjectSummary(sel.object, Math.min(decimals, 2)) : "";
    const dtSuffix = isDiscrete && dt !== null && !summaryText.includes("dt") ? `, dt = ${dt} s` : "";
    const plantText = sel
      ? `${sel.object.id} (${summaryText}${dtSuffix})`
      : "Nenhuma planta SISO selecionada";

    const fmtM = (v: number | null | undefined, unit: string) =>
      typeof v === "number" && Number.isFinite(v)
        ? `${formatNumericDisplay(v, decimals)}${unit}`
        : margins
          ? "∞"
          : "—";

    const stable = closedLoopStatus(sisoWorkspace.getNyquistChartModel(), margins?.closed_loop_stable, fbSign);
    const stablePill = !margins
      ? `<span class="badge badge-sufficient">Malha Fechada: Aguardando</span>`
      : stable === true
        ? `<span class="badge badge-exact">Malha Fechada: Estável</span>`
        : stable === false
          ? `<span class="badge badge-experimental">Malha Fechada: Instável</span>`
          : `<span class="badge badge-approximate">Malha Fechada: Indeterminada</span>`;

    const syncPill = this.isPreviewActive()
      ? `<span class="badge badge-preview">Pré-visualizando…</span>`
      : `<span class="badge badge-stable">Sincronizado</span>`;

    const compExpr = sisoWorkspace.formatCompensatorExpression(decimals, varSym);

    this.loopDiagramBarEl.innerHTML = [
      `<div class="block-diagram-flow" aria-label="Estrutura da malha fechada SISO">`,
      `<span class="block-node block-signal">r</span>`,
      `<span class="block-arrow" aria-hidden="true">→</span>`,
      `<span class="block-node block-sum">${escapeHtml(sumLabel)}</span>`,
      `<span class="block-arrow" aria-hidden="true">→</span>`,
      `<button type="button" class="block-node block-comp touch-control" data-action="siso-open-comp-modal" title="Clique para editar compensador C(${varSym})">C(${varSym}) = ${escapeHtml(compExpr)}</button>`,
      `<span class="block-arrow" aria-hidden="true">→</span>`,
      `<span class="block-node block-plant" title="${escapeHtml(plantText)}">G(${varSym}): ${escapeHtml(plantText)}</span>`,
      `<span class="block-arrow" aria-hidden="true">→</span>`,
      `<span class="block-node block-signal">y</span>`,
      `</div>`,
      `<div class="loop-margins-pills">`,
      `<span class="badge badge-sufficient">MF: ${margins?.non_isolated_gain_crossovers ? "indeterminada" : escapeHtml(fmtM(margins?.critical_phase_margin_deg, "°"))}</span>`,
      `<span class="badge badge-sufficient">MG: ${escapeHtml(fmtM(margins?.critical_gain_margin_db, " dB"))}</span>`,
      stablePill,
      syncPill,
      `</div>`,
    ].join("");

    this.loopDiagramBarEl
      .querySelector<HTMLElement>('[data-action="siso-open-comp-modal"]')
      ?.addEventListener("click", () => {
        this.openCompensatorModal();
      });
  }

  private openCompensatorModal(): void {
    const siso = this.shell.getSisoWorkspace();
    const comp = siso.getCompensatorTf();
    const { varSym } = this.getActiveDomainInfo();
    this.compEditorMode = comp.mode === "zpk" ? "zpk" : "tf";
    this.draftZeros = comp.zeros.map((z) => ({ ...z }));
    this.draftPoles = comp.poles.map((p) => ({ ...p }));
    if (this.compNumEl) this.compNumEl.value = numericInputListText(comp.num);
    if (this.compDenEl) this.compDenEl.value = numericInputListText(comp.den);
    if (this.compZpkGainEl) this.compZpkGainEl.value = decimalInputText(comp.gain);
    this.syncCompensatorDomainLabels();
    if (this.compPreviewEl) {
      this.compPreviewEl.textContent = `C(${varSym}) = ${siso.formatCompensatorExpression(this.shell.getDisplayDecimals(), varSym)}`;
    }
    if (this.compModalErrEl) {
      this.compModalErrEl.textContent = "";
      setElHidden(this.compModalErrEl, true);
    }
    this.syncCompensatorModal();
    this.renderZpkLists();
    setElHidden(this.compModalEl, false);
  }

  private closeCompensatorModal(): void {
    setElHidden(this.compModalEl, true);
  }

  private syncCompensatorModal(): void {
    setElHidden(this.compPanelTfEl, this.compEditorMode !== "tf");
    setElHidden(this.compPanelZpkEl, this.compEditorMode !== "zpk");
  }

  private renderZpkLists(): void {
    const renderList = (
      el: HTMLElement | null,
      items: Array<{ re: number; im: number }>,
      kind: "zero" | "pole",
      labelPrefix: string,
    ) => {
      if (!el) return;
      if (items.length === 0) {
        el.innerHTML = `<p class="dock-empty">Nenhum ${kind === "zero" ? "zero" : "polo"} adicionado.</p>`;
        return;
      }
      el.innerHTML = items
        .map(
          (item, idx) => [
            `<div class="fuzzy-param-row" data-zpk-kind="${kind}" data-zpk-idx="${idx}">`,
            `<strong>${labelPrefix}${idx + 1}</strong>`,
            `<label class="fuzzy-param-cell"><span>Re</span><input type="text" inputmode="decimal" data-decimal step="0.5" class="touch-control id-param-input" value="${escapeHtml(decimalInputText(item.re))}" data-zpk-field="re" data-zpk-kind="${kind}" data-zpk-idx="${idx}" aria-label="${labelPrefix}${idx + 1} Re" /></label>`,
            `<label class="fuzzy-param-cell"><span>Im</span><input type="text" inputmode="decimal" data-decimal step="0.5" class="touch-control id-param-input" value="${escapeHtml(decimalInputText(item.im))}" data-zpk-field="im" data-zpk-kind="${kind}" data-zpk-idx="${idx}" aria-label="${labelPrefix}${idx + 1} Im" /></label>`,
            `<button type="button" class="touch-control btn-secondary btn-small" data-action="siso-remove-zpk" data-zpk-kind="${kind}" data-zpk-idx="${idx}" aria-label="Remover ${labelPrefix}${idx + 1}">×</button>`,
            `</div>`,
          ].join(""),
        )
        .join("");

      for (const inp of Array.from(el.querySelectorAll<HTMLInputElement>("input[data-zpk-field]"))) {
        inp.addEventListener("change", () => {
          const idx = Number(inp.getAttribute("data-zpk-idx"));
          const field = inp.getAttribute("data-zpk-field") === "im" ? "im" : "re";
          const val = parseDecimalInput(inp.value);
          if (Number.isFinite(val) && items[idx]) {
            items[idx][field] = val;
          }
        });
      }
      for (const btn of Array.from(el.querySelectorAll<HTMLElement>('[data-action="siso-remove-zpk"]'))) {
        btn.addEventListener("click", () => {
          const idx = Number(btn.getAttribute("data-zpk-idx"));
          if (Number.isInteger(idx) && idx >= 0 && idx < items.length) {
            items.splice(idx, 1);
            this.renderZpkLists();
          }
        });
      }
    };
    renderList(this.compZerosListEl, this.draftZeros, "zero", "z");
    renderList(this.compPolesListEl, this.draftPoles, "pole", "p");
  }

  private async reEvaluateAllCharts(): Promise<void> {
    const siso = this.shell.getSisoWorkspace();
    const kMax = this.rlKMaxEl?.value.trim() ? parseDecimalInput(this.rlKMaxEl.value) : undefined;
    const zeta = this.rlZetaEl ? parseDecimalInput(this.rlZetaEl.value) : 0.5;
    const amp = this.stepAmpEl ? parseDecimalInput(this.stepAmpEl.value) : 1;
    const tf = this.stepTFinalEl ? parseDecimalInput(this.stepTFinalEl.value) : 10;
    try {
      await siso.evaluateBodeAndMargins(this.readEvalOptions());
      await siso.evaluateRootLocus({ k_max: kMax, damping_ratio: zeta });
      await siso.evaluateStepResponse({ amplitude: amp, t_final: tf });
    } catch (err: unknown) {
      this.shell.presentError(err);
    }
  }

  private applyCompensatorFromModal(): void {
    const siso = this.shell.getSisoWorkspace();
    try {
      if (this.compModalErrEl) {
        this.compModalErrEl.textContent = "";
        setElHidden(this.compModalErrEl, true);
      }
      if (this.compEditorMode === "tf") {
        const parseNums = (raw: string, name: string): number[] => {
          const parts = numericInputTokens(raw)
            .map((s) => s.trim())
            .filter(Boolean);
          if (parts.length === 0) {
            throw new Error(`${name} deve conter ao menos um coeficiente.`);
          }
          const nums = parts.map(parseDecimalInput);
          if (nums.some((v) => !Number.isFinite(v))) {
            throw new Error(`${name} contém coeficiente inválido.`);
          }
          return nums;
        };
        const num = parseNums(this.compNumEl?.value ?? "1", "Numerador");
        const den = parseNums(this.compDenEl?.value ?? "1", "Denominador");
        siso.setCompensatorTf(num, den, "tf");
      } else {
        const gain = parseDecimalInput(this.compZpkGainEl?.value ?? "1");
        siso.setCompensatorZpk(gain, this.draftZeros, this.draftPoles);
      }
      this.closeCompensatorModal();
      this.render();
      if (this.hasValidSisoPlant()) {
        void this.reEvaluateAllCharts();
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      if (this.compModalErrEl) {
        this.compModalErrEl.textContent = msg;
        setElHidden(this.compModalErrEl, false);
      }
      this.shell.presentError(err);
    }
  }

  private renderBodeSlotAndTip(): void {
    const model = this.shell.getSisoWorkspace().getBodeChartModel();
    const decimals = this.shell.getDisplayDecimals();
    const themeMode = this.shell.getThemeMode();
    if (this.bodeChartSlotEl) {
      this.bodeChartSlotEl.innerHTML = model
        ? renderBodeSvg(model, {
            decimals,
            selectedSampleIndex: this.selectedBodeTip?.sampleIndex ?? null,
            themeMode,
          })
        : "";
    }
    if (this.bodeDatatipEl) {
      if (model && this.selectedBodeTip) {
        const t = this.selectedBodeTip;
        this.bodeDatatipEl.innerHTML = [
          `<span class="datatip-readout"><strong>Datatip Bode:</strong> ω = <code>${escapeHtml(formatNumericDisplay(t.omega, decimals))}</code> rad/s | Mag = <code>${escapeHtml(formatNumericDisplay(t.mag_db, decimals))}</code> dB | Fase = <code>${escapeHtml(formatNumericDisplay(t.phase_deg, decimals))}</code>°</span>`,
          `<button type="button" id="btn-siso-bode-clear-tip" class="touch-control btn-secondary btn-small" data-action="siso-clear-bode-tip">Limpar</button>`,
        ].join("");
        setElHidden(this.bodeDatatipEl, false);
        this.bodeDatatipEl
          .querySelector("#btn-siso-bode-clear-tip")
          ?.addEventListener("click", () => {
            this.selectedBodeTip = null;
            this.renderBodeSlotAndTip();
          });
      } else {
        this.bodeDatatipEl.innerHTML = "";
        setElHidden(this.bodeDatatipEl, true);
      }
    }
  }

  private renderNyquistSlotAndTip(): void {
    const sisoWorkspace = this.shell.getSisoWorkspace();
    const model = sisoWorkspace.getNyquistChartModel();
    const marginsView = sisoWorkspace.getMarginsView();
    const decimals = this.shell.getDisplayDecimals();
    const themeMode = this.shell.getThemeMode();
    const nyquistMargins = marginsView
      ? {
          gain_margin: marginsView.critical_gain_margin_linear,
          gain_margin_db: marginsView.critical_gain_margin_db,
          phase_margin_deg: marginsView.critical_phase_margin_deg,
          w_gc: marginsView.critical_omega_gc,
          w_pc: marginsView.critical_omega_pc,
        }
      : model?.margins ?? null;

    const button = this.container.querySelector<HTMLButtonElement>("#siso-nyquist-domain");
    const parts = model?.contour?.segments;
    const available = !!parts?.length && parts.every(p =>
      !!p.domain_real?.length && p.domain_real.length === p.domain_imag?.length);
    const view = this.views.nyquist;
    if (!available && view.viewMode === "domain") {
      Object.assign(view, defaultView(), { showMargins: view.showMargins });
      this.container.querySelector("#siso-nyquist-focus")?.setAttribute("aria-pressed", "true");
    }
    const domain = view.viewMode === "domain";
    if (button) {
      button.disabled = !available;
      button.textContent = "Caminho em " + ((model ? model.dt !== null : this.getActiveDomainInfo().isDiscrete) ? "z" : "s");
      button.setAttribute("aria-label", button.textContent);
      button.setAttribute("aria-pressed", String(domain));
    }
    const margins = this.container.querySelector<HTMLInputElement>("#siso-nyquist-margins");
    if (margins) margins.disabled = domain;
    if (this.nyquistChartSlotEl) {
      this.nyquistChartSlotEl.title = domain
        ? "Percurso original. Use Foco, Completo ou Curva para voltar à resposta."
        : "Clique na curva para inspecionar frequência, distância ao ponto crítico e sensibilidade.";
    }
    if (this.nyquistChartSlotEl) {
      this.nyquistChartSlotEl.innerHTML = model
        ? renderNyquistSvg({ ...model, ...this.views.nyquist }, {
            decimals,
            selectedSampleIndex: this.selectedNyquistTip?.sampleIndex ?? null,
            themeMode,
            margins: nyquistMargins,
          })
        : "";
    }
    if (this.nyquistDatatipEl) {
      if (!domain && model && this.selectedNyquistTip) {
        const t = this.selectedNyquistTip;
        const imSign = t.im >= 0 ? "+" : "-";
        const imAbs = formatNumericDisplay(Math.abs(t.im), decimals);
        const critical = model.contour?.critical_point.real ?? (model.feedback_sign === "positive" ? 1 : -1);
        const criticalLabel = critical === 1 ? "+1" : "-1";
        const sign = critical === 1 ? "−" : "+";
        const response = model.dt === null ? "L(jω)" : "L(exp(jωTₛ))";
        const distStr = formatNumericDisplay(t.distance_to_critical_point, decimals);
        const sensStr = Number.isFinite(t.sensitivity_mag)
          ? formatNumericDisplay(t.sensitivity_mag, decimals)
          : "∞";
        this.nyquistDatatipEl.innerHTML = [
          `<span class="datatip-readout"><strong>Datatip Nyquist</strong> · ω = <code>${escapeHtml(formatNumericDisplay(t.omega, decimals))}</code> rad/s · ${response} = <code>${escapeHtml(formatNumericDisplay(t.re, decimals))} ${imSign} j·${escapeHtml(imAbs)}</code> · Distância até ${criticalLabel} <code>d = |L ${sign} 1| = ${escapeHtml(distStr)}</code> · Sensibilidade pontual <code>|S| = 1/d = ${escapeHtml(sensStr)}</code></span>`,
          `<button type="button" id="btn-siso-nyquist-clear-tip" class="touch-control btn-secondary btn-small" data-action="siso-clear-nyquist-tip">Limpar</button>`,
        ].join("");
        setElHidden(this.nyquistDatatipEl, false);
        this.nyquistDatatipEl
          .querySelector("#btn-siso-nyquist-clear-tip")
          ?.addEventListener("click", () => {
            this.selectedNyquistTip = null;
            this.renderNyquistSlotAndTip();
          });
      } else {
        this.nyquistDatatipEl.innerHTML = "";
        setElHidden(this.nyquistDatatipEl, true);
      }
    }
  }

  private renderRootLocusSlotAndTip(): void {
    const rawModel = this.shell.getSisoWorkspace().getRootLocusChartModel();
    const model: RootLocusChartModel | null =
      rawModel && rawModel.dt !== null && rawModel.dt > 0
        ? {
            ...rawModel,
            overlays: rawModel.overlays.map((ov) =>
              ov.domain !== "discrete" &&
              (ov.kind === "second_order_damping" ||
                ov.kind === "second_order_natural_freq" ||
                ov.kind === "second_order_settling_time" ||
                ov.kind === "second_order_overshoot")
                ? createSecondOrderRegionOverlay({
                    id: ov.id,
                    zetaMin: ov.parameters.zeta_min,
                    wnMin: ov.kind === "second_order_natural_freq" ? ov.parameters.wn_min : undefined,
                    maxOvershootPct: ov.parameters.max_overshoot_pct,
                    maxSettlingTimeS: ov.parameters.max_settling_time_s,
                    dt: rawModel.dt,
                    classification: ov.classification === "estimated" ? "estimated" : "heuristic",
                  })
                : ov,
            ),
          }
        : rawModel;
    const decimals = this.shell.getDisplayDecimals();
    const themeMode = this.shell.getThemeMode();
    const singular = this.container.querySelector<HTMLElement>("#siso-rl-singular");
    if (singular) {
      singular.textContent = model?.singular_gains?.length
        ? `Ganho singular em K = ${model.singular_gains.map(decimalInputText).join(" e ")}. Há perda de grau e os ramos são interrompidos nesse ganho.`
        : "";
    }
    if (this.rlChartSlotEl) {
      this.rlChartSlotEl.innerHTML = model
        ? renderRootLocusSvg({ ...model, ...this.views.rl }, {
            decimals,
            frozenGainIndex: this.frozenRlTip?.gainIndex ?? null,
            themeMode,
          })
        : "";
    }
    if (this.rlDatatipEl) {
      if (model && this.frozenRlTip) {
        const t = this.frozenRlTip;
        const polesText = t.poles
          .map((p) => {
            const imSign = p.imag >= 0 ? "+" : "-";
            return `Ramo ${p.branchIndex + 1}: ${formatNumericDisplay(p.real, decimals)} ${imSign} j${formatNumericDisplay(Math.abs(p.imag), decimals)}`;
          })
          .join(" | ");
        this.rlDatatipEl.innerHTML = [
          `<span class="datatip-readout"><strong>Polos congelados em K = <code>${escapeHtml(formatNumericDisplay(t.gain_K, decimals))}</code>:</strong> ${escapeHtml(polesText)}</span>`,
          `<div class="panel-actions">`,
          `<button type="button" id="btn-siso-rl-apply-k" class="touch-control btn-secondary btn-small" data-action="siso-rl-apply-k">Aplicar K</button>`,
          `<button type="button" id="btn-siso-rl-clear-tip" class="touch-control btn-secondary btn-small" data-action="siso-clear-rl-tip">Limpar</button>`,
          `</div>`,
        ].join("");
        setElHidden(this.rlDatatipEl, false);

        this.rlDatatipEl
          .querySelector("#btn-siso-rl-apply-k")
          ?.addEventListener("click", () => {
            if (Number.isFinite(t.gain_K) && t.gain_K !== 0) {
              this.shell.getSisoWorkspace().setCompensatorGain(t.gain_K);
            }
          });
        this.rlDatatipEl
          .querySelector("#btn-siso-rl-clear-tip")
          ?.addEventListener("click", () => {
            this.frozenRlTip = null;
            this.renderRootLocusSlotAndTip();
          });
      } else {
        this.rlDatatipEl.innerHTML = "";
        setElHidden(this.rlDatatipEl, true);
      }
    }
  }

  public render(): void {
    const activeTab = this.shell.getActiveTab();
    const isSiso = activeTab === "siso_frequency";
    setElHidden(this.panelEl, !isSiso);

    const sisoWorkspace = this.shell.getSisoWorkspace();
    const typedWorkspace = this.shell.getTypedWorkspace();
    const decimals = this.shell.getDisplayDecimals();

    // MIMO guard check
    const selPlant = typedWorkspace.getEffectiveSelection("frequencyPlant")?.object ?? null;
    const dims = detectPlantDimensions(selPlant);
    setElHidden(this.mimoGuardCalloutEl, !dims.isMimo);
    if (dims.isMimo && this.mimoGuardMsgEl && selPlant) {
      this.mimoGuardMsgEl.textContent = `O modelo '${selPlant.id}' possui ${dims.inputs} entrada(s) e ${dims.outputs} saída(s). Esta bancada suporta apenas plantas SISO (1×1).`;
    }

    this.syncPhase17Plant(selPlant, dims.isMimo, sisoWorkspace.getFeedbackSign());
    this.renderLoopDiagramHeader();
    this.renderTunerControls();

    if (!isSiso) {
      return;
    }

    const bodeChart = sisoWorkspace.getBodeChartModel();
    if (bodeChart !== this.lastBodeModelRef) {
      this.lastBodeModelRef = bodeChart;
      this.selectedBodeTip = null;
    }

    const nyquistChart = sisoWorkspace.getNyquistChartModel();
    if (nyquistChart !== this.lastNyquistModelRef) {
      this.lastNyquistModelRef = nyquistChart;
      this.selectedNyquistTip = null;
    }

    const rlChart = sisoWorkspace.getRootLocusChartModel();
    if (rlChart !== this.lastRlModelRef) {
      this.lastRlModelRef = rlChart;
      this.frozenRlTip = null;
    }

    const margins = sisoWorkspace.getMarginsView();
    if (this.diagnosticsPanelEl) {
      if (!margins) {
        this.diagnosticsPanelEl.innerHTML = `<p>Aguardando avaliação de resposta em frequência (Bode / Nyquist / Margens) ou Lugar das Raízes.</p>`;
      } else {
        const fmtM = (v: number | null, unit: string) =>
          v !== null ? `${formatNumericDisplay(v, decimals)} ${unit}` : "∞";
        const pmStr = margins.non_isolated_gain_crossovers ? "indeterminada (ganho unitário em toda a faixa)" : fmtM(margins.critical_phase_margin_deg, "°");
        const gmStr = fmtM(margins.critical_gain_margin_db, "dB");
        const wgcStr = fmtM(margins.critical_omega_gc, "rad/s");
        const wpcStr = fmtM(margins.critical_omega_pc, "rad/s");
        const dmStr = fmtM(margins.critical_delay_margin_sec, "s");
        const feedbackSign = sisoWorkspace.getFeedbackSign();
        const stable = closedLoopStatus(nyquistChart, margins.closed_loop_stable, feedbackSign);
        const clStableStr =
          stable === true
            ? `<span data-cl-status="stable">Estável em Malha Fechada</span>`
            : stable === false
              ? `<strong data-cl-status="unstable">INSTÁVEL em Malha Fechada</strong>`
              : "Indeterminado";

        const multipleCrossingWarn = margins.has_multiple_crossings
          ? `<p class="warning-callout" data-warning-kind="multiple-crossings"><strong>Aviso:</strong> Múltiplas frequências de cruzamento detectadas (n_gc=${margins.gain_crossovers.length}, n_pc=${margins.phase_crossovers.length}). Todas as margens devem ser avaliadas antes de atestar robustez (T-FREQ-02).</p>`
          : "";

        this.diagnosticsPanelEl.innerHTML = [
          `<p><strong>Margens de estabilidade${feedbackSign === "positive" ? " (referência de realimentação negativa)" : ""}</strong> · MF=<code>${pmStr}</code> (em ω_gc=<code>${wgcStr}</code>) | MG=<code>${gmStr}</code> (em ω_pc=<code>${wpcStr}</code>) | Margem de atraso=<code>${dmStr}</code></p>`,
          `<p>${clStableStr}</p>`,
          multipleCrossingWarn,
        ].join("");
      }
    }

    this.renderBodeSlotAndTip();
    if (this.bodeTableSlotEl) {
      if (bodeChart) {
        const table = buildAccessibleChartTable(bodeChart, decimals);
        this.bodeTableSlotEl.innerHTML = renderAccessibleTableHtml(table);
      } else {
        this.bodeTableSlotEl.innerHTML = `<p>Sem dados de Bode para exibir.</p>`;
      }
    }

    this.renderNyquistSlotAndTip();
    if (this.nyquistCriterionSlotEl) {
      this.nyquistCriterionSlotEl.innerHTML = nyquistChart ? renderNyquistCriterionHtml(nyquistChart, decimals) + renderNyquistDomain(nyquistChart) : "";
    }
    if (this.nyquistTableSlotEl) {
      if (nyquistChart) {
        const table = buildAccessibleChartTable(nyquistChart, decimals);
        this.nyquistTableSlotEl.innerHTML = renderAccessibleTableHtml(table);
      } else {
        this.nyquistTableSlotEl.innerHTML = `<p>Sem dados de Nyquist para exibir.</p>`;
      }
    }

    this.renderRootLocusSlotAndTip();
    if (this.rlTableSlotEl) {
      if (rlChart) {
        const table = buildAccessibleChartTable(rlChart, decimals);
        this.rlTableSlotEl.innerHTML = renderAccessibleTableHtml(table);
      } else {
        this.rlTableSlotEl.innerHTML = `<p>Sem dados de Lugar das Raízes para exibir.</p>`;
      }
    }

    const timeChart = sisoWorkspace.getTimeResponseChartModel();
    if (this.timeChartSlotEl) {
      this.timeChartSlotEl.innerHTML = timeChart
        ? renderTimeResponseSvg(timeChart, { decimals, themeMode: this.shell.getThemeMode() })
        : "";
    }
    if (this.timeTableSlotEl) {
      if (timeChart) {
        const table = buildAccessibleChartTable(timeChart, decimals);
        this.timeTableSlotEl.innerHTML = renderAccessibleTableHtml(table);
      } else {
        this.timeTableSlotEl.innerHTML = `<p>Sem dados de resposta ao degrau para exibir.</p>`;
      }
    }
  }

  private getSelectedDesignType(): SisoAnalyticalDesignType {
    const raw = this.designTypeEl?.value ?? "pid";
    if (raw === "lead" || raw === "lag" || raw === "lead_lag") return raw;
    return "pid";
  }

  private syncAnalyticalDesignFieldVisibility(): void {
    const dt = this.getSelectedDesignType();
    setElHidden(this.designPidGainsGroupEl, dt !== "pid");
    setElHidden(this.container.querySelector("#siso-legacy-pid-help"), dt !== "pid");
    setElHidden(this.designDcBoostFieldEl, dt !== "lag" && dt !== "lead_lag");
  }

  private async handleAnalyticalDesign(): Promise<void> {
    const sisoWorkspace = this.shell.getSisoWorkspace();
    const active = sisoWorkspace.resolveActivePlant();
    const designType = this.getSelectedDesignType();
    const feedbackSign = sisoWorkspace.getFeedbackSign();

    const pmRaw = parseDecimalInput(this.designPmDegEl?.value ?? "55");
    const pmDeg = Number.isFinite(pmRaw) ? pmRaw : 55;
    const wcStr = this.designWcEl?.value?.trim() ?? "";
    const wcVal = wcStr.length > 0 && Number.isFinite(parseDecimalInput(wcStr)) ? parseDecimalInput(wcStr) : null;
    const dcBoostRaw = parseDecimalInput(this.designDcBoostEl?.value ?? "5");
    const dcBoost = Number.isFinite(dcBoostRaw) && dcBoostRaw > 0 ? dcBoostRaw : 5;

    const lqr = this.shell.getLqrWorkspace();
    const ctx = {
      request_id: `siso-design-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      project_id: lqr.getProjectId(),
      project_revision: lqr.getProjectRevision(),
    };
    const client = this.shell.getClient();

    const basePayload: Record<string, unknown> = {
      plant_ref: active.ref,
      target_phase_margin_deg: pmDeg,
      feedback_sign: feedbackSign,
    };

    let operation: string;
    let payload: Record<string, unknown>;
    let response: RpcResponse;

    if (designType === "pid") {
      operation = "frequency.design_pid";
      const kpStr = this.designKpEl?.value?.trim() ?? "";
      const kpVal = kpStr.length > 0 && Number.isFinite(parseDecimalInput(kpStr)) ? parseDecimalInput(kpStr) : null;
      const kiRaw = parseDecimalInput(this.designKiEl?.value ?? "0");
      const kdRaw = parseDecimalInput(this.designKdEl?.value ?? "0");
      const nRaw = parseDecimalInput(this.designNEl?.value ?? "20");
      payload = {
        ...basePayload,
        ...(kpVal !== null ? { Kp: kpVal } : {}),
        Ki: Number.isFinite(kiRaw) ? kiRaw : 0,
        Kd: Number.isFinite(kdRaw) ? kdRaw : 0,
        N: Number.isFinite(nRaw) && nRaw > 0 ? nRaw : 20,
        ...(wcVal !== null ? { target_bandwidth: wcVal } : {}),
      };
      response =
        typeof client.designPid === "function"
          ? await client.designPid(ctx, payload as never, { commitOnSuccess: false })
          : await this.executeRawSisoRpc(operation, ctx, payload);
    } else if (designType === "lead") {
      operation = "frequency.design_lead";
      payload = {
        ...basePayload,
        ...(wcVal !== null ? { target_omega_gc: wcVal } : {}),
      };
      response =
        typeof client.designLead === "function"
          ? await client.designLead(ctx, payload as never, { commitOnSuccess: false })
          : await this.executeRawSisoRpc(operation, ctx, payload);
    } else if (designType === "lag") {
      operation = "frequency.design_lag";
      payload = {
        ...basePayload,
        dc_gain_boost: dcBoost,
      };
      response =
        typeof client.designLag === "function"
          ? await client.designLag(ctx, payload as never, { commitOnSuccess: false })
          : await this.executeRawSisoRpc(operation, ctx, payload);
    } else {
      operation = "frequency.design_lead_lag";
      payload = {
        ...basePayload,
        mode: "lead_lag",
        dc_gain_boost: dcBoost,
        ...(wcVal !== null ? { target_omega_gc: wcVal } : {}),
      };
      response =
        typeof client.designLeadLag === "function"
          ? await client.designLeadLag(ctx, payload as never, { commitOnSuccess: false })
          : await this.executeRawSisoRpc(operation, ctx, payload);
    }

    if (response.status === "failure" || !response.result) {
      const err = response.error ?? {
        code: "VALIDATION_ERROR" as const,
        message: `Síntese analítica '${operation}' falhou.`,
      };
      throw new ControlLabBridgeError(err.code, err.message, {
        parameters: err.parameters,
        next_step: err.next_step,
        details: err.details,
      });
    }

    const res = response.result as SisoCompensatorDesignResult;
    const prevMarginsView = sisoWorkspace.getMarginsView();
    const marginsBefore =
      extractMarginsSnapshot(res.margins_before) ??
      (prevMarginsView
        ? {
            gmDb: prevMarginsView.critical_gain_margin_db,
            pmDeg: prevMarginsView.critical_phase_margin_deg,
            omegaGc: prevMarginsView.critical_omega_gc,
            omegaPc: prevMarginsView.critical_omega_pc,
            stable: prevMarginsView.closed_loop_stable,
          }
        : null);
    const marginsAfter =
      extractMarginsSnapshot(res.margins_after) ??
      extractMarginsSnapshot(res.margins) ??
      extractMarginsSnapshot(res);

    this.lastAnalyticalDesign = {
      designType,
      result: res,
      marginsBefore,
      marginsAfter,
    };
    this.renderAnalyticalDesignResult();
    this.shell
      .getAnnouncer()
      .announce(`Compensador analítico (${designType.toUpperCase()}) sintetizado com sucesso.`, "polite", "status");
  }

  private currentPhase17Method(): Phase17TuningMethod {
    return PHASE17_TUNING_METHODS.find(({ id }) => id === this.phase17MethodEl?.value)?.id ?? "manual";
  }

  private currentPhase17Structure(): Phase17TuningStructure {
    return this.phase17StructureEl?.value === "PID" ? "PID" : "PI";
  }

  private readPhase17Values(method: Phase17TuningMethod, structure: Phase17TuningStructure): Record<string, string> {
    const keys = phase17TuningFields(method, structure).map(({ key }) => key);
    if (method === "optimize") keys.push("index");
    keys.push("reduction_mode");
    if (method === "direct") keys.push("target_mode", "target_num", "target_den");
    const values: Record<string, string> = {};
    for (const key of keys) {
      const field = this.phase17FieldsEl?.querySelector<HTMLInputElement | HTMLSelectElement>(`#phase17-tune-field-${key}`);
      if (field) values[key] = field.value;
    }
    return values;
  }

  private updatePhase17Form(): void {
    if (!this.phase17PanelEl || !this.phase17FieldsEl) return;
    const previous = this.phase17LastForm;
    if (previous) this.phase17DraftValues.set(previous.method, {
      ...this.phase17DraftValues.get(previous.method),
      ...this.readPhase17Values(previous.method, previous.structure),
    });
    const method = this.currentPhase17Method();
    const structure = this.currentPhase17Structure();
    this.phase17LastForm = { method, structure };
    setElHidden(this.phase17PanelEl.querySelector("#phase17-tune-structure-field"), method === "direct");
    const help = this.phase17PanelEl.querySelector("#phase17-tune-help");
    if (help) {
      const description = PHASE17_TUNING_METHODS.find(({ id }) => id === method)?.description ?? "";
      help.textContent = description;
    }
    const saved = this.phase17DraftValues.get(method) ?? {};
    const dt = this.shell.getSisoWorkspace().getActivePlantDt();
    const inputs = method === "crossover" && dt !== null && saved.omega_gc === undefined
      ? { ...saved, omega_gc: String(Number(Math.min(2, 0.2 * Math.PI / dt).toPrecision(6))) }
      : saved;
    this.phase17FieldsEl.innerHTML = phase17TuningFieldsHtml(method, structure, inputs);
  }

  private invalidatePhase17Result(): void {
    this.phase17RequestGeneration++;
    if (this.phase17ResultEl) this.phase17ResultEl.innerHTML = "";
    if (this.phase17StatusEl) this.phase17StatusEl.textContent = this.phase17Busy
      ? "Parâmetros alterados. O cálculo anterior será descartado."
      : "";
  }

  private isPhase17LoopDelayFree(): boolean {
    const input = this.delayEl?.value.trim() ?? "0";
    return input.length > 0 && Number(input) === 0 && this.shell.getSisoWorkspace().getDelay() === 0;
  }

  private syncPhase17Plant(plant: RegisteredTypedObject | null, isMimo: boolean, sign: "negative" | "positive"): void {
    if (!this.phase17PanelEl) return;
    const projectId = this.shell.getLqrWorkspace().getProjectId();
    const domain = this.phase17PanelEl.querySelector("#phase17-tune-domain");
    const dt = this.shell.getSisoWorkspace().getActivePlantDt();
    const isDiscrete = dt !== null && dt > 0;
    const delayFree = this.isPhase17LoopDelayFree();
    const key = plant ? JSON.stringify([projectId, plant.id, plant.revision, dt, sign, delayFree]) : null;
    if (key !== this.phase17PlantKey) {
      this.phase17PlantKey = key;
      this.invalidatePhase17Result();
    }
    if (this.phase17MethodEl && isDiscrete !== this.phase17IsDiscrete) {
      const previous = this.currentPhase17Method();
      this.phase17IsDiscrete = isDiscrete;
      this.phase17MethodEl.innerHTML = phase17TuningMethodOptions(isDiscrete);
      this.phase17MethodEl.value = isDiscrete && PHASE17_TUNING_METHODS.find(({ id }) => id === previous)?.continuousOnly
        ? "manual"
        : previous;
      this.updatePhase17Form();
    }
    if (domain) {
      const feedback = sign === "negative" ? "negativa" : "positiva";
      domain.textContent = !plant || isMimo
        ? "Selecione uma planta SISO no Workspace para calcular."
        : !delayFree
          ? "Esta sintonia não incorpora o atraso de transporte da análise. Ajuste Atraso puro τ na seção de parâmetros de frequência para 0 antes de calcular. Regras de curva de reação têm um campo separado para o atraso do modelo reduzido."
          : isDiscrete
          ? `Projeto em z · Tₛ = ${formatNumericDisplay(dt, this.shell.getDisplayDecimals(), { trimTrailingZeros: true })} s · realimentação ${feedback}. Não há conversão implícita. Para PI/PID, a integração usa Euler implícito e o PID usa derivada filtrada. Regras de curva de reação estão disponíveis apenas no contínuo.`
          : `Projeto em s · realimentação ${feedback}. PID usa derivada filtrada. Métodos dependem das hipóteses da planta.`;
    }
    if (this.phase17SubmitEl) this.phase17SubmitEl.disabled = !plant || isMimo || !delayFree || this.phase17Busy;
  }

  private isMatchingPhase17Plant(ref: CanonicalObjectRef, projectId: string, feedbackSign: "negative" | "positive"): boolean {
    if (this.shell.getLqrWorkspace().getProjectId() !== projectId) return false;
    const siso = this.shell.getSisoWorkspace();
    if (siso.getFeedbackSign() !== feedbackSign || !this.isPhase17LoopDelayFree()) return false;
    const active = this.shell.getTypedWorkspace().getEffectiveSelection("frequencyPlant")?.ref;
    return active?.id === ref.id && active.revision === ref.revision;
  }

  private async handlePhase17Tune(): Promise<void> {
    if (this.phase17Busy || !this.phase17ResultEl) return;
    this.invalidatePhase17Result();
    if (!this.isPhase17LoopDelayFree()) {
      throw new ControlLabBridgeError("VALIDATION_ERROR", "Zere o atraso de transporte da análise para calcular nesta sintonia.");
    }
    const siso = this.shell.getSisoWorkspace();
    const { ref } = siso.resolveActivePlant();
    const lqr = this.shell.getLqrWorkspace();
    const projectId = lqr.getProjectId();
    const feedbackSign = siso.getFeedbackSign();
    const dt = siso.getActivePlantDt();
    const method = this.currentPhase17Method();
    const structure = this.currentPhase17Structure();
    const parameters = phase17TuningInput(method, structure, dt, this.readPhase17Values(method, structure));
    if (method === "crossover" && dt !== null && Number(parameters.omega_gc) >= Math.PI / dt) {
      throw new ControlLabBridgeError("VALIDATION_ERROR", "O cruzamento precisa ficar abaixo de π/Tₛ no projeto em z.");
    }
    const generation = this.phase17RequestGeneration;
    this.phase17Busy = true;
    if (this.phase17SubmitEl) this.phase17SubmitEl.disabled = true;
    if (this.phase17StatusEl) this.phase17StatusEl.textContent = "Calculando no motor científico…";
    try {
      const response = await this.executeRawSisoRpc(
        "frequency.tune_siso",
        { project_id: projectId, project_revision: lqr.getProjectRevision() },
        { plant_ref: ref, method, structure, parameters, feedback_sign: feedbackSign },
      );
      if (generation !== this.phase17RequestGeneration || !this.isMatchingPhase17Plant(ref, projectId, feedbackSign)) {
        if (this.phase17StatusEl) this.phase17StatusEl.textContent = "Resultado descartado: a configuração mudou durante o cálculo.";
        return;
      }
      if (response.status === "failure" || !isPlainObject(response.result)) {
        const err = response.error ?? { code: "VALIDATION_ERROR" as const, message: "O motor não retornou uma sintonia válida." };
        throw new ControlLabBridgeError(err.code, err.message, {
          parameters: err.parameters,
          next_step: err.next_step,
          details: err.details,
        });
      }
      const res = response.result as SisoCompensatorDesignResult;
      if (!isPlainObject(res.controller) || res.controller.kind !== "DynamicController") {
        throw new ControlLabBridgeError("VALIDATION_ERROR", "A resposta não trouxe um controlador dinâmico canônico.");
      }
      const dto = structuredClone(res.controller);
      const tf = isPlainObject(res.controller_tf) ? res.controller_tf : null;
      const rawNum = extractSisoPoly1d(tf?.num);
      const rawDen = extractSisoPoly1d(tf?.den);
      const num = rawNum && tf?.poly_order === "ascending" ? [...rawNum].reverse() : rawNum;
      const den = rawDen && tf?.poly_order === "ascending" ? [...rawDen].reverse() : rawDen;
      const applicable = num !== null && den !== null && tf?.dt === dt;
      const decimals = this.shell.getDisplayDecimals();
      const variable = dt === null ? "s" : "z";
      const expression = applicable
        ? `C(${variable}) = (${formatPolyExpression(num, decimals, variable)}) / (${formatPolyExpression(den, decimals, variable)})`
        : "Realização dinâmica disponível";
      const margin = extractMarginsSnapshot(res.margins_after) ?? extractMarginsSnapshot(res);
      const actual = (value: number | null | undefined): string => value === null || value === undefined
        ? "N/D"
        : formatNumericDisplay(value, decimals);
      const targetRow = (label: string, target: string, measured: string): string =>
        `<tr><th scope="row">${escapeHtml(label)}</th><td>${escapeHtml(target)}</td><td>${escapeHtml(measured)}</td></tr>`;
      const goal = method === "crossover" ? `<table class="accessible-data-table" aria-label="Cruzamento e margem alvo versus obtidos"><thead><tr><th scope="col">Métrica</th><th scope="col">Alvo</th><th scope="col">Obtido</th></tr></thead><tbody>${
        targetRow("Margem de fase (°)", actual(Number(parameters.target_phase_margin_deg)), actual(margin?.pmDeg))}${
        targetRow("Frequência de cruzamento (rad/s)", actual(Number(parameters.omega_gc)), actual(margin?.omegaGc))}</tbody></table>` : "";
      const name = PHASE17_TUNING_METHODS.find(({ id }) => id === method)?.label ?? method;
      const stable = typeof response.diagnostics?.closed_loop_stable === "boolean"
        ? response.diagnostics.closed_loop_stable : margin?.stable;
      const stability = stable === null || stable === undefined ? "Estabilidade interna inconclusiva"
        : stable ? "Estável no modelo analisado" : "Instável no modelo analisado";
      const warnings = Array.isArray(response.warnings) ? response.warnings
        .map((w) => isPlainObject(w) && typeof w.message === "string" ? `<li>${escapeHtml(w.message)}</li>` : "")
        .filter(Boolean).join("") : "";
      this.phase17ResultEl.innerHTML = [
        '<div class="siso-design-result-card subcard">',
        `<h5>${escapeHtml(name)} · ${escapeHtml(String(res.structure ?? (method === "direct" ? "Dinâmico" : structure)))}</h5>`,
        `<p class="siso-design-tf-expr"><code>${escapeHtml(expression)}</code></p>`,
        `<p>${escapeHtml(stability)}. Uma simulação nominal não certifica robustez.</p>`,
        goal,
        phase17TuningEvidenceHtml({
          ...(isPlainObject(res.parameters) ? res.parameters : {}),
          ...(isPlainObject(res.evidence) ? res.evidence : {}),
        }, decimals),
        warnings ? `<ul aria-label="Avisos da sintonia">${warnings}</ul>` : "",
        `<button type="button" class="touch-control btn-primary" id="btn-phase17-register-controller">Registrar no Workspace${applicable ? " e aplicar à malha" : ""}</button>`,
        '<p id="phase17-register-status" role="status"></p></div>',
      ].join("");
      const registerButton = this.phase17ResultEl.querySelector<HTMLButtonElement>("#btn-phase17-register-controller");
      registerButton?.addEventListener("click", () => {
        if (registerButton.disabled || generation !== this.phase17RequestGeneration
          || !this.isMatchingPhase17Plant(ref, projectId, feedbackSign)) return;
        registerButton.disabled = true;
        void (async () => {
          const registered = await this.shell.getTypedWorkspace().registerTypedObject(dto, { persistToIndexedDB: true });
          const stillCurrent = this.isMatchingPhase17Plant(ref, projectId, feedbackSign)
            && generation === this.phase17RequestGeneration;
          if (stillCurrent && applicable) {
            siso.setCompensatorGain(1);
            siso.setCompensatorTf(num, den, "tf");
          }
          const message = `Controlador ${registered.id}#r${registered.revision} registrado no Workspace${stillCurrent && applicable ? " e aplicado à malha" : ""}.`;
          const status = this.phase17ResultEl?.querySelector("#phase17-register-status");
          if (status && stillCurrent) status.textContent = message;
          this.shell.getAnnouncer().announce(message, "polite", "status");
        })().catch((error: unknown) => {
          registerButton.disabled = false;
          this.shell.presentError(error);
        });
      });
      if (this.phase17StatusEl) this.phase17StatusEl.textContent = "Cálculo concluído. Revise o resultado antes de registrar.";
    } catch (error) {
      if (generation === this.phase17RequestGeneration) throw error;
      if (this.phase17StatusEl) this.phase17StatusEl.textContent = "Cálculo anterior descartado.";
    } finally {
      this.phase17Busy = false;
      const plant = this.shell.getTypedWorkspace().getEffectiveSelection("frequencyPlant")?.object ?? null;
      this.syncPhase17Plant(plant, detectPlantDimensions(plant).isMimo, siso.getFeedbackSign());
    }
  }

  private async executeRawSisoRpc(
    operation: string,
    ctx: { project_id: string; project_revision: number },
    payload: Record<string, unknown>,
  ): Promise<RpcResponse> {
    return this.shell.getClient().execute(
      {
        api_version: RPC_API_VERSION,
        request_id: `siso-design-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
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

  private renderAnalyticalDesignResult(): void {
    if (!this.designResultEl) return;
    const design = this.lastAnalyticalDesign;
    if (!design) {
      this.designResultEl.innerHTML = "";
      return;
    }

    const decimals = this.shell.getDisplayDecimals();
    const { varSym } = this.getActiveDomainInfo();
    const fmt = (v: number | null | undefined): string =>
      typeof v === "number" && Number.isFinite(v) ? formatNumericDisplay(v, decimals) : "N/D";

    const normalized = normalizeSisoControllerDtoForWorkspace(design.result, design.designType);
    const tfExpr = normalized.tfPolys
      ? `C(${varSym}) = (${formatPolyExpression(normalized.tfPolys.num, decimals, varSym)}) / (${formatPolyExpression(normalized.tfPolys.den, decimals, varSym)})`
      : `Controlador ${String(design.result.controller?.kind ?? design.designType.toUpperCase())}`;

    const params = isPlainObject(design.result.parameters) ? design.result.parameters : {};
    const paramChips = Object.entries(params)
      .map(([k, v]) => {
        const valText =
          typeof v === "number" && Number.isFinite(v) ? formatNumericDisplay(v, decimals) : String(v ?? "N/D");
        return `<span class="siso-param-chip"><strong>${escapeHtml(k)}:</strong> <code>${escapeHtml(valText)}</code></span>`;
      })
      .join(" ");

    const mb = design.marginsBefore;
    const ma = design.marginsAfter;
    const typeLabel = design.designType.toUpperCase().replace("_", "-");

    this.designResultEl.innerHTML = [
      `<div class="siso-design-result-card subcard" data-design-type="${escapeHtml(design.designType)}">`,
      `<div class="id-diag-card-head">`,
      `<h5>Compensador Sintetizado (${escapeHtml(typeLabel)})</h5>`,
      `<button type="button" id="btn-siso-register-designed-controller" class="touch-control btn-primary btn-small" data-action="siso-register-designed-controller">Registrar no Workspace &amp; Aplicar na Malha</button>`,
      `</div>`,
      `<p class="siso-design-tf-expr"><code>${escapeHtml(tfExpr)}</code></p>`,
      paramChips ? `<div class="siso-design-params-row">${paramChips}</div>` : "",
      `<table class="accessible-data-table" aria-label="Comparação de margens de estabilidade antes e depois do compensador">`,
      `<thead><tr><th scope="col">Métrica</th><th scope="col">Antes (Planta)</th><th scope="col">Depois (Com Compensador)</th></tr></thead>`,
      `<tbody>`,
      `<tr><th scope="row">Margem de Ganho GM (dB)</th><td class="tabular-num">${escapeHtml(fmt(mb?.gmDb))}</td><td class="tabular-num">${escapeHtml(fmt(ma?.gmDb))}</td></tr>`,
      `<tr><th scope="row">Margem de Fase PM (°)</th><td class="tabular-num">${escapeHtml(fmt(mb?.pmDeg))}</td><td class="tabular-num">${escapeHtml(fmt(ma?.pmDeg))}</td></tr>`,
      `<tr><th scope="row">ω_gc (rad/s)</th><td class="tabular-num">${escapeHtml(fmt(mb?.omegaGc))}</td><td class="tabular-num">${escapeHtml(fmt(ma?.omegaGc))}</td></tr>`,
      `<tr><th scope="row">ω_pc (rad/s)</th><td class="tabular-num">${escapeHtml(fmt(mb?.omegaPc))}</td><td class="tabular-num">${escapeHtml(fmt(ma?.omegaPc))}</td></tr>`,
      `</tbody></table>`,
      `<div id="siso-design-register-status" class="id-tool-status" aria-live="polite"></div>`,
      `</div>`,
    ].join("");

    this.designResultEl
      .querySelector<HTMLElement>("#btn-siso-register-designed-controller")
      ?.addEventListener("click", () => {
        void this.handleRegisterDesignedController().catch((err: unknown) => {
          this.shell.presentError(err);
        });
      });
  }

  private async handleRegisterDesignedController(): Promise<void> {
    const design = this.lastAnalyticalDesign;
    if (!design) return;

    const { dto, tfPolys } = normalizeSisoControllerDtoForWorkspace(design.result, design.designType);
    const reg = await this.shell.getTypedWorkspace().registerTypedObject(dto, {
      persistToIndexedDB: true,
    });

    const sisoWorkspace = this.shell.getSisoWorkspace();
    if (tfPolys) {
      sisoWorkspace.setCompensatorGain(1);
      sisoWorkspace.setCompensatorTf(tfPolys.num, tfPolys.den, "tf");
    }

    const statusEl = this.designResultEl?.querySelector<HTMLElement>("#siso-design-register-status");
    if (statusEl) {
      statusEl.innerHTML = `<span class="badge badge-stable">Registrado</span> Compensador <code>${escapeHtml(reg.id)}#r${reg.revision}</code> salvo no Workspace${tfPolys ? " e aplicado na malha SISO" : ""}.`;
    }
    this.shell
      .getAnnouncer()
      .announce(`Compensador '${reg.id}' registrado no Workspace.`, "polite", "status");
  }
}
