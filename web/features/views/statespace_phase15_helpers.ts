import { makeFloat64Tensor as makeFloat64TensorHelper } from "../tensor_payload.ts";
import { parseDecimalInput, numericInputTokens } from "../../app/decimal_input.ts";
/**
 * Helpers e renderização HTML dos painéis da Fase 15 na Aba 3 (Espaço de Estados):
 * 1. Síntese Adicional: Alocação de Polos, LQI e Filtro de Kalman (#ss-advanced-synthesis-panel)
 * 2. Discretização ZOH (#ss-zoh-panel)
 * 3. Diagnóstico Estrutural PBH (modo a modo) e Gramianos / Hankel (#ss-structural-panel)
 * 4. Calculadora de Equações Matriciais CARE / DARE / Lyapunov / Sylvester (#ss-matrix-eq-panel)
 *
 * 100% compatível com TypeScript strict, erasableSyntaxOnly, verbatimModuleSyntax e FakeDocument.
 */

import {
  ControlLabBridgeError,
  isPlainObject,
  type ComplexVectorPair,
  type RealTensor,
} from "../../bridge/protocol.ts";
import {
  escapeHtml,
  formatMatrixDisplay,
  formatNumericDisplay,
} from "../../app/accessibility.ts";
import type { CanonicalStateSpaceModel } from "../lqr_workspace.ts";

export type MatrixEquationType = "care" | "dare" | "lyapunov" | "sylvester";

export interface PbhModeRow {
  index: number;
  label: string;
  real: number;
  imag: number;
  ctrlRank: string;
  ctrlSigmaMin: string;
  obsRank: string;
  obsSigmaMin: string;
}

export function extractRealTensor(raw: unknown): RealTensor | null {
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
  if (
    Array.isArray(raw) &&
    raw.length > 0 &&
    Array.isArray(raw[0])
  ) {
    const rows = raw as unknown[][];
    const nCols = rows[0]?.length ?? 0;
    if (nCols === 0) return null;
    const flat: number[] = [];
    for (const row of rows) {
      if (!Array.isArray(row) || row.length !== nCols) return null;
      for (const item of row) {
        const num = Number(item);
        if (!Number.isFinite(num)) return null;
        flat.push(num);
      }
    }
    return makeFloat64TensorHelper([rows.length, nCols], flat);
  }
  if (
    Array.isArray(raw) &&
    raw.length > 0 &&
    raw.every((v) => typeof v === "number" && Number.isFinite(v))
  ) {
    return makeFloat64TensorHelper([raw.length], (raw as number[]).map(Number));
  }
  return null;
}

export function extractComplexPair(raw: unknown): ComplexVectorPair | null {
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

export function buildDiagonalMatrixTensor(diag: number[]): RealTensor {
  const n = diag.length;
  const data = new Array<number>(n * n).fill(0);
  for (let i = 0; i < n; i += 1) {
    data[i * n + i] = diag[i] ?? 0;
  }
  return makeFloat64TensorHelper([n, n], data);
}

export function parseMatrixTextareaInput(raw: string, label: string): number[][] {
  const trimmed = raw.trim();
  if (trimmed.length === 0) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Informe a matriz ${label} (ex: 0 1; -2 -0,5 ou JSON).`,
    );
  }

  if (trimmed.startsWith("[")) {
    let parsed: unknown;
    try {
      parsed = JSON.parse(trimmed);
    } catch {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `JSON inválido na matriz ${label}.`,
      );
    }
    if (!Array.isArray(parsed) || parsed.length === 0) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Matriz ${label} deve ser um array 2D não vazio.`,
      );
    }
    if (parsed.every((v) => typeof v === "number" && Number.isFinite(v))) {
      return [(parsed as number[]).map(Number)];
    }
    const rows: number[][] = [];
    let expectedCols = -1;
    for (const row of parsed) {
      if (!Array.isArray(row) || row.length === 0) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Linhas da matriz ${label} devem ser arrays numéricos não vazios.`,
        );
      }
      if (expectedCols === -1) expectedCols = row.length;
      if (row.length !== expectedCols) {
        throw new ControlLabBridgeError(
          "DIMENSION_MISMATCH",
          `Matriz ${label} possui linhas com comprimentos inconsistentes.`,
        );
      }
      const numRow = row.map((v) => Number(v));
      if (numRow.some((v) => !Number.isFinite(v))) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Matriz ${label} contém valores não finitos.`,
        );
      }
      rows.push(numRow);
    }
    return rows;
  }

  const rawRows = trimmed
    .split(/[;\n]+/)
    .map((r) => r.trim())
    .filter((r) => r.length > 0);
  if (rawRows.length === 0) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Matriz ${label} está vazia.`,
    );
  }
  const rows: number[][] = [];
  let expectedCols = -1;
  for (const r of rawRows) {
    const tokens = numericInputTokens(r)
      .map((t) => t.trim())
      .filter((t) => t.length > 0);
    if (tokens.length === 0) continue;
    if (expectedCols === -1) expectedCols = tokens.length;
    if (tokens.length !== expectedCols) {
      throw new ControlLabBridgeError(
        "DIMENSION_MISMATCH",
        `Matriz ${label} possui linhas com comprimentos inconsistentes.`,
      );
    }
    const numRow = tokens.map((tok) => {
      const v = parseDecimalInput(tok);
      if (!Number.isFinite(v)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Valor inválido na matriz ${label}: '${tok}'.`,
        );
      }
      return v;
    });
    rows.push(numRow);
  }
  if (rows.length === 0) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Matriz ${label} está vazia.`,
    );
  }
  return rows;
}

export function formatTensorAsJsonMatrix(tensor: RealTensor): string {
  const rows = tensor.shape[0] ?? 1;
  const cols = tensor.shape[1] ?? tensor.data.length;
  const mat: number[][] = [];
  for (let r = 0; r < rows; r += 1) {
    const row: number[] = [];
    for (let c = 0; c < cols; c += 1) {
      row.push(tensor.data[r * cols + c] ?? 0);
    }
    mat.push(row);
  }
  return JSON.stringify(mat);
}

export function formatCompactMatrix(tensor: RealTensor | null, decimals: number): string {
  if (!tensor || tensor.data.length === 0) return "N/D";
  if (tensor.shape.length <= 1) {
    return `[${tensor.data.map((v) => formatNumericDisplay(v, decimals)).join(", ")}]`;
  }
  const rows = tensor.shape[0] ?? 1;
  const cols = tensor.shape[1] ?? Math.max(1, Math.floor(tensor.data.length / Math.max(1, rows)));
  return formatMatrixDisplay(tensor.data, rows, cols, decimals)
    .map((row) => `[${row.join(", ")}]`)
    .join("; ");
}

export function formatScalarMetric(val: unknown, decimals: number): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "N/D";
  if (val !== 0 && (Math.abs(val) < 1e-4 || Math.abs(val) >= 1e6)) {
    return val.toExponential(Math.min(Math.max(decimals, 2), 4));
  }
  return formatNumericDisplay(val, decimals);
}

export function formatComplexValue(re: number, im: number, decimals: number): string {
  const d = Math.min(Math.max(decimals, 2), 4);
  const reStr = formatNumericDisplay(re, d);
  if (Math.abs(im) <= 1e-9) return reStr;
  return `${reStr} ${im >= 0 ? "+" : "-"} j${formatNumericDisplay(Math.abs(im), d)}`;
}

export function formatComplexPairList(pair: ComplexVectorPair | null, decimals: number): string {
  if (!pair || pair.real.length === 0) return "N/D";
  return pair.real
    .map((re, idx) => formatComplexValue(re, pair.imag[idx] ?? 0, decimals))
    .join(", ");
}

export function normalizeDiscreteZohPlant(
  res: Record<string, unknown>,
  basePlant: CanonicalStateSpaceModel,
  dtFallback: number,
): CanonicalStateSpaceModel {
  const rawModel = isPlainObject(res.model)
    ? (res.model as Record<string, unknown>)
    : isPlainObject(res.discrete_plant)
      ? (res.discrete_plant as Record<string, unknown>)
      : null;

  const rawMats = rawModel && isPlainObject(rawModel.matrices)
    ? (rawModel.matrices as Record<string, unknown>)
    : rawModel;

  const A = extractRealTensor(rawMats?.A ?? res.A_d ?? res.Ad) ?? basePlant.matrices.A;
  const B = extractRealTensor(rawMats?.B ?? res.B_d ?? res.Bd) ?? basePlant.matrices.B;
  const C = extractRealTensor(rawMats?.C ?? res.C_d ?? res.Cd) ?? basePlant.matrices.C;
  const D = extractRealTensor(rawMats?.D ?? res.D_d ?? res.Dd) ?? basePlant.matrices.D;

  const n = A.shape[0] ?? basePlant.matrices.A.shape[0];
  const m = B.shape[1] ?? basePlant.matrices.B.shape[1];
  const p = C.shape[0] ?? basePlant.matrices.C.shape[0];
  const dtRaw = rawModel?.dt ?? res.dt ?? dtFallback;
  const dt = typeof dtRaw === "number" && Number.isFinite(dtRaw) && dtRaw > 0 ? dtRaw : dtFallback;

  const id =
    typeof rawModel?.id === "string" && rawModel.id.trim().length > 0
      ? rawModel.id
      : `${basePlant.id}-zoh-dt${String(dt).replace(".", "_")}`;
  const revision =
    typeof rawModel?.revision === "number" && Number.isInteger(rawModel.revision) && rawModel.revision >= 0
      ? rawModel.revision
      : 0;

  return {
    schema_version: "1.0.0",
    id,
    revision,
    kind: "StateSpace",
    dt,
    state_names: Array.isArray(rawModel?.state_names)
      ? (rawModel.state_names as unknown[]).map(String)
      : basePlant.state_names.length === n
        ? [...basePlant.state_names]
        : Array.from({ length: n }, (_, i) => `x${i + 1}`),
    input_names: Array.isArray(rawModel?.input_names)
      ? (rawModel.input_names as unknown[]).map(String)
      : basePlant.input_names.length === m
        ? [...basePlant.input_names]
        : Array.from({ length: m }, (_, i) => `u${i + 1}`),
    output_names: Array.isArray(rawModel?.output_names)
      ? (rawModel.output_names as unknown[]).map(String)
      : basePlant.output_names.length === p
        ? [...basePlant.output_names]
        : Array.from({ length: p }, (_, i) => `y${i + 1}`),
    matrices: { A, B, C, D },
    units: {
      time: basePlant.units.time || "s",
      states: Array.from({ length: n }, (_, i) => basePlant.units.states?.[i] ?? ""),
      inputs: Array.from({ length: m }, (_, i) => basePlant.units.inputs?.[i] ?? ""),
      outputs: Array.from({ length: p }, (_, i) => basePlant.units.outputs?.[i] ?? ""),
    },
    provenance: {
      ...(isPlainObject(rawModel?.provenance) ? (rawModel.provenance as Record<string, unknown>) : {}),
      source: "statespace.discretize_zoh",
      parent_id: basePlant.id,
      parent_revision: basePlant.revision,
      dt,
    },
  };
}

function complexContains(
  pair: ComplexVectorPair | null,
  re: number,
  im: number,
  tol = 1e-5,
): boolean {
  if (!pair) return false;
  for (let i = 0; i < pair.real.length; i += 1) {
    if (
      Math.hypot((pair.real[i] ?? 0) - re, (pair.imag[i] ?? 0) - im) <= tol
    ) {
      return true;
    }
  }
  return false;
}

export function extractPbhModeRows(
  res: Record<string, unknown>,
  diag: Record<string, unknown>,
  n: number,
  decimals: number,
): PbhModeRow[] {
  if (Array.isArray(res.modes) && res.modes.length > 0) {
    return res.modes.map((rawMode, idx) => {
      const m = isPlainObject(rawMode) ? (rawMode as Record<string, unknown>) : {};
      let re = 0;
      let im = 0;
      if (isPlainObject(m.eigenvalue)) {
        re = Number((m.eigenvalue as Record<string, unknown>).real ?? 0);
        im = Number((m.eigenvalue as Record<string, unknown>).imag ?? 0);
      } else if (typeof m.real === "number") {
        re = m.real;
        im = typeof m.imag === "number" ? m.imag : 0;
      } else if (typeof m.eigenvalue === "number") {
        re = m.eigenvalue;
      }
      const cRankRaw = m.controllability_rank ?? m.ctrl_rank ?? m.rank_c;
      const oRankRaw = m.observability_rank ?? m.obs_rank ?? m.rank_o;
      const cSvRaw = m.controllability_min_sv ?? m.ctrl_sigma_min ?? m.sigma_min_c;
      const oSvRaw = m.observability_min_sv ?? m.obs_sigma_min ?? m.sigma_min_o;
      return {
        index: idx + 1,
        label: formatComplexValue(re, im, decimals),
        real: re,
        imag: im,
        ctrlRank:
          typeof cRankRaw === "number"
            ? `${cRankRaw}/${n}`
            : typeof cRankRaw === "string"
              ? cRankRaw
              : m.controllable === false
                ? `< ${n} (deficiente)`
                : `${n}/${n}`,
        ctrlSigmaMin: formatScalarMetric(cSvRaw, decimals),
        obsRank:
          typeof oRankRaw === "number"
            ? `${oRankRaw}/${n}`
            : typeof oRankRaw === "string"
              ? oRankRaw
              : m.observable === false
                ? `< ${n} (deficiente)`
                : `${n}/${n}`,
        obsSigmaMin: formatScalarMetric(oSvRaw, decimals),
      };
    });
  }

  const poles = extractComplexPair(res.open_loop_poles);
  if (!poles || poles.real.length === 0) return [];

  const unctrl = extractComplexPair(res.uncontrollable_modes);
  const unobs = extractComplexPair(res.unobservable_modes);
  const minSvCtrl = diag.min_sv_controllability;
  const minSvObs = diag.min_sv_observability;

  return poles.real.map((re, idx) => {
    const im = poles.imag[idx] ?? 0;
    const isUnctrl = complexContains(unctrl, re, im) || res.controllable === false && (!unctrl || unctrl.real.length === 0);
    const isUnobs = complexContains(unobs, re, im) || res.observable === false && (!unobs || unobs.real.length === 0);
    return {
      index: idx + 1,
      label: formatComplexValue(re, im, decimals),
      real: re,
      imag: im,
      ctrlRank: isUnctrl ? `< ${n} (deficiente)` : `${n}/${n} (pleno)`,
      ctrlSigmaMin: isUnctrl ? "≈ 0" : formatScalarMetric(minSvCtrl, decimals),
      obsRank: isUnobs ? `< ${n} (deficiente)` : `${n}/${n} (pleno)`,
      obsSigmaMin: isUnobs ? "≈ 0" : formatScalarMetric(minSvObs, decimals),
    };
  });
}

export function renderStatespacePhase15PanelsHtml(): string {
  return [
    `<details id="ss-advanced-synthesis-panel" class="subcard ss-phase15-panel" open>`,
    `<summary class="ss-phase15-summary">Síntese Adicional: Alocação de Polos, LQI e Filtro de Kalman</summary>`,
    `<div class="ss-phase15-grid">`,
    // 1a. Pole Placement
    `<section class="ss-phase15-card" aria-label="Alocação de Polos">`,
    `<h4>Alocação de Polos (<code>design_pole_placement</code>)</h4>`,
    `<div class="tool-field">`,
    `<label for="ss-pp-poles">Polos desejados (reais ou conjugados, ex: -2+2j, -2-2j ou -3, -4)</label>`,
    `<input id="ss-pp-poles" type="text" class="touch-control" value="-2; -3" aria-label="Polos desejados para alocação de polos" />`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-ss-design-pole-placement" class="touch-control btn-primary btn-small" data-action="ss-design-pole-placement">Alocar Polos</button>`,
    `</div>`,
    `<div id="ss-pp-result" class="ss-phase15-result" role="region" aria-live="polite" aria-label="Resultado Alocação de Polos">`,
    `<p class="ss-muted">Informe os polos desejados e execute a alocação.</p>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-ss-register-pp" class="touch-control btn-secondary btn-small" data-action="ss-register-pp" disabled aria-disabled="true">Registrar Controlador no Workspace</button>`,
    `</div>`,
    `</div>`,
    `</section>`,
    // 1b. LQI
    `<section class="ss-phase15-card" aria-label="LQI — Ação Integral Ótima">`,
    `<h4>LQI — Ação Integral Ótima (<code>design_lqi</code>)</h4>`,
    `<div class="ss-phase15-fields-row">`,
    `<div class="tool-field">`,
    `<label for="ss-lqi-q-diag">Diagonal de Q aumentada [x; ξ]</label>`,
    `<input id="ss-lqi-q-diag" type="text" class="touch-control" value="1 1 1" aria-label="Diagonal de Q aumentada para LQI" />`,
    `</div>`,
    `<div class="tool-field">`,
    `<label for="ss-lqi-r-diag">Diagonal de R</label>`,
    `<input id="ss-lqi-r-diag" type="text" class="touch-control" value="1" aria-label="Diagonal de R para LQI" />`,
    `</div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-ss-design-lqi" class="touch-control btn-primary btn-small" data-action="ss-design-lqi">Sintetizar LQI</button>`,
    `</div>`,
    `<div id="ss-lqi-result" class="ss-phase15-result" role="region" aria-live="polite" aria-label="Resultado LQI">`,
    `<p class="ss-muted">Configure pesos [x; ξ] e R para projetar ação integral ótima.</p>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-ss-register-lqi" class="touch-control btn-secondary btn-small" data-action="ss-register-lqi" disabled aria-disabled="true">Registrar Controlador LQI no Workspace</button>`,
    `</div>`,
    `</div>`,
    `</section>`,
    // 1c. Stationary Kalman Filter
    `<section class="ss-phase15-card" aria-label="Filtro de Kalman Estacionário">`,
    `<h4>Filtro de Kalman Estacionário (<code>design_kalman</code>)</h4>`,
    `<div class="ss-phase15-fields-row">`,
    `<div class="tool-field">`,
    `<label for="ss-kalman-qn-diag">Diagonal Qn (ruído de processo)</label>`,
    `<input id="ss-kalman-qn-diag" type="text" class="touch-control" value="0,1 0,1" aria-label="Diagonal Qn de ruído de processo" />`,
    `</div>`,
    `<div class="tool-field">`,
    `<label for="ss-kalman-rn-diag">Diagonal Rn (ruído de medição)</label>`,
    `<input id="ss-kalman-rn-diag" type="text" class="touch-control" value="0,05" aria-label="Diagonal Rn de ruído de medição" />`,
    `</div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-ss-design-kalman" class="touch-control btn-primary btn-small" data-action="ss-design-kalman">Calcular Ganho de Kalman</button>`,
    `</div>`,
    `<div id="ss-kalman-result" class="ss-phase15-result" role="region" aria-live="polite" aria-label="Resultado Filtro de Kalman">`,
    `<p class="ss-muted">Informe covariâncias Qn e Rn para sintetizar o estimador estacionário.</p>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-ss-register-kalman" class="touch-control btn-secondary btn-small" data-action="ss-register-kalman" disabled aria-disabled="true">Registrar Observador no Workspace</button>`,
    `</div>`,
    `</div>`,
    `</section>`,
    `</div>`,
    `</details>`,
    // 2. ZOH Discretization
    `<details id="ss-zoh-panel" class="subcard ss-phase15-panel" open>`,
    `<summary class="ss-phase15-summary">Discretização ZOH (<code>discretize_zoh</code>)</summary>`,
    `<div class="ss-phase15-inline-bar">`,
    `<div class="tool-field">`,
    `<label for="ss-zoh-dt">Período de amostragem Ts (s &gt; 0)</label>`,
    `<input id="ss-zoh-dt" type="text" inputmode="decimal" data-decimal min="0" step="any" value="0,1" class="touch-control" aria-label="Período de amostragem Ts para discretização ZOH" />`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-ss-discretize-zoh" class="touch-control btn-primary btn-small" data-action="ss-discretize-zoh">Discretizar (ZOH)</button>`,
    `</div>`,
    `</div>`,
    `<div id="ss-zoh-result" class="ss-phase15-result" role="region" aria-live="polite" aria-label="Resultado Discretização ZOH">`,
    `<p class="ss-muted">Defina Ts &gt; 0 para discretizar a planta ativa via Segurador de Ordem Zero.</p>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-ss-register-zoh" class="touch-control btn-secondary btn-small" data-action="ss-register-zoh" disabled aria-disabled="true">Registrar Modelo Discreto no Workspace</button>`,
    `</div>`,
    `</div>`,
    `</details>`,
    // 3. Structural Diagnostics PBH + Gramians / Hankel
    `<details id="ss-structural-panel" class="subcard ss-phase15-panel" open>`,
    `<summary class="ss-phase15-summary">Diagnóstico Estrutural PBH e Gramianos / Valores Singulares de Hankel</summary>`,
    `<div class="ss-phase15-two-col">`,
    `<section class="ss-phase15-card" aria-label="Teste PBH modo a modo">`,
    `<div class="ss-phase15-card-head">`,
    `<h4>Teste Estrutural PBH (<code>check_pbh</code>)</h4>`,
    `<button type="button" id="btn-ss-check-pbh" class="touch-control btn-primary btn-small" data-action="ss-check-pbh">Executar Teste PBH</button>`,
    `</div>`,
    `<div id="ss-pbh-result" class="ss-phase15-result" role="region" aria-live="polite" aria-label="Resultado PBH modo a modo">`,
    `<p class="ss-muted">Execute o teste PBH para inspecionar posto e σ_min modo a modo.</p>`,
    `</div>`,
    `</section>`,
    `<section class="ss-phase15-card" aria-label="Gramianos e Hankel">`,
    `<div class="ss-phase15-card-head">`,
    `<h4>Gramianos Wc, Wo &amp; Hankel (<code>gramians</code>)</h4>`,
    `<button type="button" id="btn-ss-compute-gramians" class="touch-control btn-primary btn-small" data-action="ss-compute-gramians">Calcular Gramianos / Hankel</button>`,
    `</div>`,
    `<div id="ss-gramians-result" class="ss-phase15-result" role="region" aria-live="polite" aria-label="Resultado Gramianos e Hankel">`,
    `<p class="ss-muted">Calcule os Gramianos de controlabilidade/observabilidade e os valores singulares de Hankel σ_H.</p>`,
    `</div>`,
    `</section>`,
    `</div>`,
    `</details>`,
    // 4. Matrix Equations Calculator
    `<details id="ss-matrix-eq-panel" class="subcard ss-phase15-panel" open>`,
    `<summary class="ss-phase15-summary">Calculadora de Equações Matriciais (CARE, DARE, Lyapunov, Sylvester)</summary>`,
    `<div class="ss-phase15-inline-bar">`,
    `<div class="tool-field">`,
    `<label for="ss-eq-type">Equação matricial</label>`,
    `<select id="ss-eq-type" class="touch-control" aria-label="Tipo de equação matricial">`,
    `<option value="care">CARE — AᵀP + PA − PBR⁻¹BᵀP + Q = 0</option>`,
    `<option value="dare">DARE — AᵀPA − P − AᵀPB(R + BᵀPB)⁻¹BᵀPA + Q = 0</option>`,
    `<option value="lyapunov">Lyapunov — AᵀX + XA + Q = 0 (ou discreta)</option>`,
    `<option value="sylvester">Sylvester — AX + XB = C</option>`,
    `</select>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-ss-solve-matrix-eq" class="touch-control btn-primary btn-small" data-action="ss-solve-matrix-eq">Resolver Equação Matricial</button>`,
    `</div>`,
    `</div>`,
    `<div class="ss-matrix-eq-inputs-grid">`,
    `<div id="ss-eq-field-a" class="tool-field">`,
    `<label for="ss-eq-a">Matriz A</label>`,
    `<textarea id="ss-eq-a" rows="2" class="touch-control ss-eq-textarea" aria-label="Matriz A da equação matricial">[[0,1],[-2,-0.5]]</textarea>`,
    `</div>`,
    `<div id="ss-eq-field-b" class="tool-field">`,
    `<label for="ss-eq-b">Matriz B</label>`,
    `<textarea id="ss-eq-b" rows="2" class="touch-control ss-eq-textarea" aria-label="Matriz B da equação matricial">[[0],[1]]</textarea>`,
    `</div>`,
    `<div id="ss-eq-field-q" class="tool-field">`,
    `<label for="ss-eq-q">Matriz Q</label>`,
    `<textarea id="ss-eq-q" rows="2" class="touch-control ss-eq-textarea" aria-label="Matriz Q da equação matricial">[[1,0],[0,1]]</textarea>`,
    `</div>`,
    `<div id="ss-eq-field-r" class="tool-field">`,
    `<label for="ss-eq-r">Matriz R</label>`,
    `<textarea id="ss-eq-r" rows="2" class="touch-control ss-eq-textarea" aria-label="Matriz R da equação matricial">[[1]]</textarea>`,
    `</div>`,
    `<div id="ss-eq-field-c" class="tool-field" hidden>`,
    `<label for="ss-eq-c">Matriz C (lado direito de AX + XB = C)</label>`,
    `<textarea id="ss-eq-c" rows="2" class="touch-control ss-eq-textarea" aria-label="Matriz C da equação de Sylvester">[[1,0],[0,1]]</textarea>`,
    `</div>`,
    `</div>`,
    `<div id="ss-matrix-eq-result" class="ss-phase15-result" role="region" aria-live="polite" aria-label="Resultado da Equação Matricial">`,
    `<p class="ss-muted">Selecione a equação, ajuste as matrizes (JSON ou linhas separadas por ponto-e-vírgula) e clique em Resolver.</p>`,
    `</div>`,
    `</details>`,
  ].join("\n");
}

export function renderPbhModeTableHtml(rows: PbhModeRow[]): string {
  if (rows.length === 0) {
    return `<p class="ss-muted">Nenhum modo retornado para tabela PBH.</p>`;
  }
  const bodyRows = rows
    .map(
      (r) =>
        `<tr>` +
        `<td class="tabular-num">${escapeHtml(String(r.index))}</td>` +
        `<td class="tabular-num">${escapeHtml(r.label)}</td>` +
        `<td>${escapeHtml(r.ctrlRank)}</td>` +
        `<td class="tabular-num">${escapeHtml(r.ctrlSigmaMin)}</td>` +
        `<td>${escapeHtml(r.obsRank)}</td>` +
        `<td class="tabular-num">${escapeHtml(r.obsSigmaMin)}</td>` +
        `</tr>`,
    )
    .join("");
  return [
    `<div class="ss-pbh-table-wrap">`,
    `<table class="accessible-data-table ss-pbh-table" aria-label="Tabela PBH modo a modo">`,
    `<thead><tr>`,
    `<th scope="col">Modo</th>`,
    `<th scope="col">Autovalor λ_k</th>`,
    `<th scope="col">Posto PBH Ctrl</th>`,
    `<th scope="col">σ_min Ctrl</th>`,
    `<th scope="col">Posto PBH Obs</th>`,
    `<th scope="col">σ_min Obs</th>`,
    `</tr></thead>`,
    `<tbody>${bodyRows}</tbody>`,
    `</table>`,
    `</div>`,
  ].join("");
}

export { makeFloat64Tensor as makeFloat64TensorHelper } from "../tensor_payload.ts";
