/** Presentation-only adapters for reproducible discrete and continuous experiments. All scientific outputs come from the worker. */
import { escapeHtml } from "../app/accessibility.ts";
import { ControlLabBridgeError, computeCanonicalSha256, isPlainObject } from "../bridge/protocol.ts";
import type {
  ExperimentCell, ExperimentDefinitionDto, ExperimentMetric, ExperimentObjectRef,
  ExperimentResultDto, ExperimentScenario,
} from "../bridge/protocol.ts";
export type { ExperimentCell, ExperimentMetric, ExperimentScenario } from "../bridge/protocol.ts";
import type { SessionReportCertificateItem } from "./session_report.ts";

export const EXPERIMENT_METRICS = {
  iae: "IAE",
  peak_u: "Pico de atuação",
  peak_v: "Pico do comando",
  overshoot_percent: "Sobressinal",
  settling_time: "Acomodação",
} as const;
export type ExperimentRef<K extends string = string> = ExperimentObjectRef<K>;
export type ExperimentDefinitionView = ExperimentDefinitionDto;
export type ExperimentResultView = ExperimentResultDto;
export type ExperimentRequirement = NonNullable<ExperimentScenario["requirements"]>[number];
export type ExperimentStatus = ExperimentCell["requirements"][number]["status"];
export const RESULT_LABEL: Record<ExperimentStatus, string> = {
  met: "Atendeu",
  not_met: "Não atendeu",
  not_applicable: "Não aplicável",
  no_result: "Sem resultado",
};

export const referenceLabel = (ref: ExperimentRef): string => `${ref.id}#r${ref.revision}`;
export const metricLabel = (key: ExperimentMetric): string => EXPERIMENT_METRICS[key] ?? key;
export function experimentMetricUnit(key: ExperimentMetric, units: ExperimentDefinitionView["units"]): string {
  switch (key) {
    case "iae": return units.output === "1" ? "s" : `${units.output}·s`;
    case "peak_u": case "peak_v": return units.input;
    case "overshoot_percent": return "%";
    case "settling_time": return "s";
    default: return "—";
  }
}
const sampleFormatter = new Intl.NumberFormat("pt-BR", { maximumSignificantDigits: 8 });
export const formatSample = (n: number | null | undefined): string =>
  typeof n === "number" && Number.isFinite(n) ? sampleFormatter.format(n) : "—";
const refToken = (ref: ExperimentRef): string => JSON.stringify([ref.kind, ref.id, ref.revision]);
const isRef = (ref: unknown): ref is ExperimentRef =>
  isPlainObject(ref) && typeof ref.kind === "string" && typeof ref.id === "string" &&
  ref.id.length > 0 && Number.isSafeInteger(ref.revision) && Number(ref.revision) >= 0;
const isPlantKind = (kind: unknown): boolean => kind === "StateSpace" || kind === "TransferFunction";
const invalid = (): never => {
  throw new ControlLabBridgeError("VALIDATION_ERROR", "O motor retornou um ensaio ou resultado incompatível.");
};

/** Bind the in-flight run to its exact source DTOs before those revisions are pinned in storage. */
export function experimentSourceFingerprint(sources: readonly Record<string, unknown>[]): string {
  return computeCanonicalSha256(sources.map((value) => ({
    kind: value.kind, id: value.id, revision: value.revision, sha: computeCanonicalSha256(value),
  })).sort((a, b) => {
    const keyA = JSON.stringify([a.kind, a.id, a.revision]);
    const keyB = JSON.stringify([b.kind, b.id, b.revision]);
    return keyA < keyB ? -1 : keyA > keyB ? 1 : 0;
  }));
}

export function readExperimentDefinition(raw: unknown): ExperimentDefinitionView {
  if (!isPlainObject(raw) || raw.kind !== "ExperimentDefinition" || !isRef({ kind: raw.kind, id: raw.id, revision: raw.revision }) ||
      raw.schema_version !== "1.0.0" || raw.metrics_version !== "1.0.0" ||
      (raw.time_domain !== undefined && raw.time_domain !== "discrete" && raw.time_domain !== "continuous") ||
      typeof raw.dt !== "number" || !Number.isFinite(raw.dt) || raw.dt <= 0 ||
      !Number.isSafeInteger(raw.n_steps) || Number(raw.n_steps) < 2 || Number(raw.n_steps) > 10000 ||
      !isRef(raw.plant_ref) || !isPlantKind(raw.plant_ref.kind) ||
      !Array.isArray(raw.controller_refs) || raw.controller_refs.length !== 2 ||
      !raw.controller_refs.every((item) => isRef(item) && item.kind === "DynamicController") ||
      refToken(raw.controller_refs[0]) === refToken(raw.controller_refs[1]) ||
      !Array.isArray(raw.scenarios) || raw.scenarios.length < 1 || raw.scenarios.length > 3 ||
      !isPlainObject(raw.units) || typeof raw.units.input !== "string" || typeof raw.units.output !== "string") {
    return invalid();
  }
  const ids = new Set<string>();
  for (const sc of raw.scenarios) {
    if (!isPlainObject(sc) || typeof sc.id !== "string" || !sc.id || ids.has(sc.id) ||
        !Array.isArray(sc.x0) || !sc.x0.every((v) => typeof v === "number" && Number.isFinite(v)) ||
        !isPlainObject(sc.reference) ||
        (raw.time_domain === "continuous" && sc.saturation != null) ||
        (sc.plant_ref !== undefined && (!isRef(sc.plant_ref) || !isPlantKind(sc.plant_ref.kind)))) {
      return invalid();
    }
    ids.add(sc.id);
  }
  return raw as unknown as ExperimentDefinitionView;
}

export function readExperimentResult(raw: unknown, definition: ExperimentDefinitionView): ExperimentResultView {
  if (!isPlainObject(raw) || raw.kind !== "ExperimentResult" || !isRef({ kind: raw.kind, id: raw.id, revision: raw.revision }) ||
      raw.schema_version !== "1.0.0" || typeof raw.engine_version !== "string" ||
      typeof raw.metrics_version !== "string" ||
      raw.metrics_version !== definition.metrics_version ||
      !isRef(raw.definition_ref) || refToken(raw.definition_ref) !== refToken(definition) ||
      !Array.isArray(raw.cells) || raw.cells.length !== 2 * definition.scenarios.length) return invalid();
  for (const [i, cell] of raw.cells.entries()) {
    const scenario = definition.scenarios[i % definition.scenarios.length]!;
    const candidate = definition.controller_refs[Math.floor(i / definition.scenarios.length)]!;
    if (!isPlainObject(cell) || !isRef(cell.controller_ref) || !isRef(cell.plant_ref) ||
        refToken(cell.controller_ref) !== refToken(candidate) ||
        refToken(cell.plant_ref) !== refToken(scenario.plant_ref ?? definition.plant_ref) ||
        cell.scenario_id !== scenario.id ||
        (cell.status !== "success" && cell.status !== "failure") ||
        !Array.isArray(cell.requirements) || !Array.isArray(cell.diagnostics)) return invalid();
    if (cell.status === "failure") {
      if (cell.series !== null || cell.metrics !== null) return invalid();
    } else {
      if (!isPlainObject(cell.series) || !isPlainObject(cell.metrics)) return invalid();
      for (const key of ["t", "r", "y", "u", "v", "d"] as const) {
        const values = cell.series[key];
        if (!Array.isArray(values) || values.length !== definition.n_steps + 1 ||
            !values.every((v) => typeof v === "number" && Number.isFinite(v))) return invalid();
      }
    }
    for (const req of cell.requirements) {
      if (!isPlainObject(req) || typeof req.metric !== "string" || typeof req.status !== "string" ||
          !Object.hasOwn(RESULT_LABEL, req.status) || typeof req.reason !== "string") return invalid();
    }
    if (!cell.diagnostics.every((diag) => isPlainObject(diag) && typeof diag.message === "string" && typeof diag.code === "string")) {
      return invalid();
    }
  }
  return raw as unknown as ExperimentResultView;
}

function csvField(value: string | number): string {
  if (typeof value === "number") return String(value);
  const safe = /^[\p{Cc}\p{Cf}\s]*[=+@-]/u.test(value) || /^[\t\r\n]/.test(value) ? "'" + value : value;
  return `"${safe.replaceAll('"', '""')}"`;
}

export function buildExperimentCsv(def: ExperimentDefinitionView, result: ExperimentResultView): string {
  const continuous = def.time_domain === "continuous";
  const out = [
    ["ensaio", "revisao_ensaio", "resultado", "revisao_resultado", "motor", "versao_metricas", "cenario",
      "controlador", "revisao_controlador", "planta", "revisao_planta", "tempo_s", "r", "y", "u", "v", "d",
      "unidade_r_y", "unidade_u_v_d", ...(continuous ? ["dominio", "intervalo_grade_s"] : [])].map(csvField).join(","),
  ];
  for (const c of result.cells) {
    const s = c.series;
    if (!s) continue;
    const prefix = [def.id, def.revision, result.id, result.revision, result.engine_version, result.metrics_version,
      c.scenario_id, c.controller_ref.id, c.controller_ref.revision, c.plant_ref.id, c.plant_ref.revision].map(csvField).join(",");
    const unitSuffix = [def.units.output, def.units.input, ...(continuous ? ["continuo", def.dt] : [])].map(csvField).join(",");
    s.t.forEach((t, i) => out.push(prefix + "," + [t, s.r[i], s.y[i], s.u[i], s.v[i], s.d[i]].map((x) => String(x)).join(",") + "," + unitSuffix));
  }
  return out.join("\r\n") + "\r\n";
}

export function experimentReportRows(def: ExperimentDefinitionView, result: ExperimentResultView): SessionReportCertificateItem[] {
  return result.cells.map((cell) => {
    const scenario = def.scenarios.find((item) => item.id === cell.scenario_id);
    return {
      section: "Workspace · Ensaios comparáveis (beta)",
      title: `${cell.scenario_id} · ${referenceLabel(cell.controller_ref)}`,
      status: cell.status === "success" ? "Trajetória calculada" : "Sem resultado",
      metrics: [
        ...Object.entries(cell.metrics ?? {}).map(([key, value]) => ({
          label: `${metricLabel(key as ExperimentMetric)} [${experimentMetricUnit(key as ExperimentMetric, def.units)}]`,
          value: formatSample(value),
        })),
        ...cell.requirements.map((req) => ({
          label: `Requisito: ${metricLabel(req.metric)} [${experimentMetricUnit(req.metric, def.units)}]`,
          value: `${RESULT_LABEL[req.status]} (${formatSample(req.value)}): ${req.reason}`,
        })),
      ],
      parameters: {
        ensaio: referenceLabel(def), resultado: referenceLabel(result),
        planta: referenceLabel(cell.plant_ref), controlador: referenceLabel(cell.controller_ref),
        cenário: scenario, domínio: def.time_domain === "continuous" ? "contínuo" : "discreto",
        ...(def.time_domain === "continuous" ? { grade_de_saída_s: def.dt } : { T_s: def.dt }),
        passos: def.n_steps, unidades: def.units,
        versão_motor: result.engine_version, versão_métricas: result.metrics_version,
      },
      notes: [cell.diagnostics.map(({ code, message }) => `${code}: ${message}`).join(" "),
        "Trajetória nominal; não é certificado de estabilidade, robustez ou domínio de atração."].filter(Boolean).join(" "),
    };
  });
}

export function renderExperimentMatrix(result: ExperimentResultView, units: ExperimentDefinitionView["units"]): string {
  return `<table class="accessible-data-table experiment-table"><caption>Matriz de candidatos × cenários</caption>
      <thead><tr><th scope="col">Candidato</th><th scope="col">Cenário / planta</th><th scope="col">Métricas</th><th scope="col">Requisitos e diagnósticos</th></tr></thead>
      <tbody>${result.cells.map((c) => `<tr><th scope="row">${escapeHtml(referenceLabel(c.controller_ref))}</th>
        <td>${escapeHtml(c.scenario_id)}<br><small>${escapeHtml(referenceLabel(c.plant_ref))}</small></td>
        <td>${c.metrics ? Object.entries(c.metrics).map(([key, value]) =>
          `${escapeHtml(metricLabel(key as ExperimentMetric))} [${escapeHtml(experimentMetricUnit(key as ExperimentMetric, units))}]: ${escapeHtml(formatSample(value))}`).join("<br>") : "Sem resultado"}</td>
        <td>${c.requirements.map((req) =>
          `<div><strong>${escapeHtml(metricLabel(req.metric))} [${escapeHtml(experimentMetricUnit(req.metric, units))}]: ${escapeHtml(RESULT_LABEL[req.status])}</strong><br>${escapeHtml(req.reason)}</div>`).join("")}
          ${c.diagnostics.map((diag) => `<div>${escapeHtml(diag.code)}: ${escapeHtml(diag.message)}</div>`).join("") || (c.requirements.length === 0 ? "—" : "")}</td>
        </tr>`).join("")}</tbody></table>`;
}
