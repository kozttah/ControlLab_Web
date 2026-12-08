import { parseDecimalInput, decimalInputText } from "../app/decimal_input.ts";
import { escapeHtml, formatNumericDisplay } from "../app/accessibility.ts";
import { ControlLabBridgeError, isPlainObject } from "../bridge/protocol.ts";

export type Phase17TuningMethod =
  | "manual" | "crossover" | "simc" | "cohen_coon" | "ziegler_nichols" | "amigo"
  | "optimize" | "direct";
export type Phase17TuningStructure = "PI" | "PID";
type Field = { key: string; label: string; initial: string; optional?: boolean; min?: number; max?: number; integer?: boolean };

export const PHASE17_TUNING_METHODS: ReadonlyArray<{
  id: Phase17TuningMethod; label: string; continuousOnly?: boolean; description: string;
}> = [
  { id: "manual", label: "Ganhos manuais", description: "Monta o controlador a partir dos ganhos informados. Não sintoniza nem converte a planta." },
  { id: "crossover", label: "Por cruzamento", description: "Ajusta ganho e fase no ponto pedido com a estrutura selecionada, incluindo o filtro derivativo. Isso não garante que o ponto seja o cruzamento crítico; confira alvo e valores obtidos." },
  { id: "simc", label: "SIMC (Skogestad)", continuousOnly: true, description: "SIMC requer realimentação negativa e planta estável de fase mínima. Use redução automática ou informe o modelo reduzido (primeira ordem com atraso para PI; segunda ordem com dois polos reais para PID). O resultado é avaliado na planta selecionada." },
  { id: "amigo", label: "AMIGO (Åström–Hägglund)", continuousOnly: true, description: "Regra para modelo de primeira ordem com atraso positivo, planta estável de fase mínima e realimentação negativa. Aqui se usa a versão de uma entrada de erro, sem ponderação adicional do ponto de ajuste." },
  { id: "cohen_coon", label: "Cohen–Coon", continuousOnly: true, description: "Regra de curva de reação: modelo de primeira ordem com atraso positivo, planta estável de fase mínima e realimentação negativa." },
  { id: "ziegler_nichols", label: "Ziegler–Nichols (curva de reação)", continuousOnly: true, description: "Variante de curva de reação, não ganho último. Requer modelo de primeira ordem com atraso positivo, planta estável de fase mínima e realimentação negativa." },
  { id: "optimize", label: "Otimização de IAE, ISE ou ITAE", description: "Refina um PI/PID inicial estabilizante no cenário nominal, a partir do degrau unitário. O índice obtido vale para o horizonte selecionado, não certifica robustez ou ótimo global." },
  { id: "direct", label: "Síntese direta (controlador dinâmico)", description: "Para realimentação negativa unitária: C = T_d/[G(1 − T_d)]. O perfil exige planta estável, controlador próprio e BIBO-estável e estabilidade interna. Para planta de fase não mínima, informe T_d contendo os zeros não mínimos. Ganho unitário em regime normalmente exige um integrador e não satisfaz o perfil BIBO." },
];

const kp: Field = { key: "Kp", label: "Kp", initial: "1" };
const ki: Field = { key: "Ki", label: "Ki", initial: "0.2" };
const kd: Field = { key: "Kd", label: "Kd", initial: "0.05" };
const derivativeFilter: Field = { key: "N", label: "Filtro derivativo N (s⁻¹)", initial: "20", min: 0.000001 };
export const isEmpiricalPhase17Method = (method: Phase17TuningMethod): boolean => ["simc", "amigo", "cohen_coon", "ziegler_nichols"].includes(method);
const empiricalKeys = new Set(["process_gain", "tau1", "tau2", "delay"]);
const empiricalFields: Field[] = [
  { key: "process_gain", label: "Ganho estático do modelo reduzido", initial: "1" },
  { key: "tau1", label: "Constante de tempo dominante τ₁ (s)", initial: "1", min: 0.000001 },
  { key: "delay", label: "Atraso do modelo reduzido (s)", initial: "0.2", min: 0 },
];

export function phase17TuningFields(method: Phase17TuningMethod, structure: Phase17TuningStructure): Field[] {
  const filter = structure === "PID" && method !== "direct" ? [derivativeFilter] : [];
  switch (method) {
    case "manual":
      return [kp, ki, ...(structure === "PID" ? [kd] : []), ...filter];
    case "crossover":
      return [
        { key: "omega_gc", label: "Frequência de cruzamento alvo ωgc (rad/s)", initial: "2", min: 0.000001 },
        { key: "target_phase_margin_deg", label: "Margem de fase alvo (°)", initial: "55", min: 0.000001, max: 180 },
        ...filter,
      ];
    case "simc":
      return [
        ...empiricalFields,
        ...(structure === "PID" ? [{ key: "tau2", label: "Segunda constante de tempo τ₂ (s)", initial: "0.2", min: 0.000001 }] : []),
        { key: "tau_c", label: "Constante de tempo desejada τc (s), opcional", initial: "", optional: true, min: 0.000001 },
        ...filter,
      ];
    case "amigo":
    case "cohen_coon":
    case "ziegler_nichols":
      return empiricalFields.map((field) => field.key === "delay" ? { ...field, min: 0.000001 } : field).concat(filter);
    case "optimize":
      return [
        kp, ki, ...(structure === "PID" ? [kd] : []), ...filter,
        { key: "horizon", label: "Horizonte do ensaio (s, opcional)", initial: "", optional: true, min: 0.000001 },
        { key: "control_limit", label: "Limite para |u| (opcional)", initial: "", optional: true, min: 0.000001 },
      ];
    case "direct":
      return [
        { key: "target_dc_gain", label: "Ganho DC da resposta desejada", initial: "0.9", optional: true },
        { key: "target_time_constant", label: "Constante de tempo desejada (s)", initial: "1", min: 0.000001 },
        { key: "target_order", label: "Ordem da resposta desejada (1 ou 2)", initial: "1", min: 1, max: 2, integer: true },
      ];
  }
}

export function phase17TuningMethods(discrete: boolean): typeof PHASE17_TUNING_METHODS {
  return PHASE17_TUNING_METHODS.filter((method) => !discrete || !method.continuousOnly);
}

export function phase17TuningMethodOptions(discrete: boolean): string {
  return phase17TuningMethods(discrete)
    .map(({ id, label }) => `<option value="${id}">${escapeHtml(label)}</option>`)
    .join("");
}

export function phase17TuningPanelHtml(): string {
  return [
    '<details id="phase17-siso-tuning" class="subcard siso-analytical-panel" open>',
    '<summary class="siso-advanced-summary">Sintonia PI/PID e síntese direta <span class="badge badge-beta">Beta</span></summary>',
    '<p id="phase17-tune-domain" aria-live="polite"></p>',
    '<div class="siso-params-compact-grid">',
    '<div id="phase17-tune-structure-field" class="tool-field"><label for="phase17-tune-structure">Estrutura</label><select id="phase17-tune-structure" class="touch-control"><option value="PI">PI</option><option value="PID">PID com filtro derivativo</option></select></div>',
    `<div class="tool-field"><label for="phase17-tune-method">Método de sintonia</label><select id="phase17-tune-method" class="touch-control" aria-describedby="phase17-tune-domain phase17-tune-help">${phase17TuningMethodOptions(false)}</select></div>`,
    '</div><p id="phase17-tune-help"></p>',
    '<div id="phase17-tune-fields" class="siso-params-compact-grid"></div>',
    '<div class="panel-actions"><button type="button" id="btn-phase17-siso-tune" class="touch-control btn-primary" data-action="phase17-siso-tune">Calcular controlador</button></div>',
    '<p id="phase17-tune-status" role="status"></p><div id="phase17-tune-result" class="siso-analytical-result" aria-live="polite"></div>',
    '</details>',
  ].join("");
}

export function phase17TuningFieldsHtml(method: Phase17TuningMethod, structure: Phase17TuningStructure, values: Readonly<Record<string, string>>): string {
  const targetMode = values.target_mode === "transfer_function" ? "transfer_function" : "time_constant";
  const targetSelector = method === "direct" ? [
    '<div class="tool-field"><label for="phase17-tune-field-target_mode">Resposta desejada</label>',
    '<select id="phase17-tune-field-target_mode" class="touch-control" data-tuning-param="target_mode">',
    `<option value="time_constant"${targetMode === "time_constant" ? " selected" : ""}>Primeira ou segunda ordem</option>`,
    `<option value="transfer_function"${targetMode === "transfer_function" ? " selected" : ""}>Função de transferência alvo</option>`,
    '</select></div>',
  ].join("") : "";
  if (method === "direct" && targetMode === "transfer_function") {
    return targetSelector + ["target_num", "target_den"].map((key) =>
      `<div class="tool-field"><label for="phase17-tune-field-${key}">${key === "target_num" ? "Numerador" : "Denominador"} de T_d (ordem decrescente; separe por espaços)</label><input type="text" id="phase17-tune-field-${key}" data-tuning-param="${key}" class="touch-control" placeholder="${key === "target_num" ? "1" : "1 1"}" value="${escapeHtml(values[key] ?? "")}" required></div>`,
    ).join("");
  }
  const empirical = isEmpiricalPhase17Method(method);
  const automatic = empirical && values.reduction_mode === "automatic";
  const reduction = empirical ? [
    '<div class="tool-field"><label for="phase17-tune-field-reduction_mode">Modelo reduzido</label>',
    '<select id="phase17-tune-field-reduction_mode" class="touch-control" data-tuning-param="reduction_mode">',
    `<option value="manual"${automatic ? "" : " selected"}>Informar parâmetros</option>`,
    `<option value="automatic"${automatic ? " selected" : ""}>Reduzir a planta selecionada</option>`,
    '</select></div>',
    ...(automatic ? ['<p>Redução para plantas contínuas compatíveis. A regra escolhida determina a ordem aceita; confira os erros do ajuste no resultado.</p>'] : []),
  ].join("") : "";
  const numeric = phase17TuningFields(method, structure).filter((field) => !automatic || !empiricalKeys.has(field.key)).map((field) => {
    const id = `phase17-tune-field-${field.key}`;
    return `<div class="tool-field"><label for="${id}">${escapeHtml(field.label)}</label><input ${field.integer ? 'type="number"' : 'type="text" inputmode="decimal" data-decimal'} id="${id}" data-tuning-param="${field.key}" class="touch-control" step="${field.integer ? "1" : "any"}" value="${escapeHtml(decimalInputText(values[field.key] ?? field.initial))}"${field.min === undefined ? "" : ` min="${field.min}"`}${field.max === undefined ? "" : ` max="${field.max}"`}${field.optional ? "" : " required"}></div>`;
  }).join("");
  if (method !== "optimize") return targetSelector + reduction + numeric;
  const selected = values.index ?? "IAE";
  return numeric + '<div class="tool-field"><label for="phase17-tune-field-index">Índice do erro</label>' +
    '<select id="phase17-tune-field-index" data-tuning-param="index" class="touch-control">' +
    [["IAE", "IAE — integral de |e|"], ["ISE", "ISE — integral de e²"], ["ITAE", "ITAE — integral de t·|e|"]]
      .map(([id, label]) => `<option value="${id}"${id === selected ? " selected" : ""}>${label}</option>`).join("") +
    '</select></div>';
}

export function phase17TuningInput(
  method: Phase17TuningMethod,
  structure: Phase17TuningStructure,
  sampleTime: number | null,
  values: Readonly<Record<string, string>>,
): Record<string, unknown> {
  if (!phase17TuningMethods(sampleTime !== null).some(({ id }) => id === method)) {
    throw new ControlLabBridgeError("VALIDATION_ERROR", "Este método não está disponível para a planta discreta.");
  }
  if (method === "direct" && values.target_mode === "transfer_function") {
    const parse = (text: string | undefined, label: string): number[] => {
      const tokens = (text ?? "").trim().split(/\s+/);
      const nums = tokens.map(parseDecimalInput);
      if (tokens.length > 33 || nums.some((coefficient) => !Number.isFinite(coefficient))) {
        throw new ControlLabBridgeError("VALIDATION_ERROR", `${label}: use até 33 coeficientes finitos, com vírgula decimal, separados por espaços.`);
      }
      return nums.slice(nums.findIndex((coefficient) => coefficient !== 0) < 0
        ? nums.length - 1 : nums.findIndex((coefficient) => coefficient !== 0));
    };
    const numerator = parse(values.target_num, "Numerador de T_d");
    const denominator = parse(values.target_den, "Denominador de T_d");
    if (denominator[0] === 0 || numerator.length > denominator.length) {
      throw new ControlLabBridgeError("VALIDATION_ERROR", "Informe um alvo T_d próprio com denominador não nulo.");
    }
    const matrix = (data: number[]): Array<Array<Record<string, unknown>>> =>
      [[{ dtype: "float64", order: "C", shape: [data.length], data }]];
    return {
      target_tf: {
        kind: "TransferFunction", schema_version: "1.0.0", id: "phase17-target-tf", revision: 0,
        dt: sampleTime, variable: sampleTime === null ? "s" : "z", poly_order: "descending",
        num: matrix(numerator), den: matrix(denominator),
        input_names: ["r"], output_names: ["y"], units: { time: "s", inputs: [""], outputs: [""] },
        provenance: { source: "workspace_siso_tuning_target" },
      },
    };
  }
  const result: Record<string, string | number> = {};
  const automatic = isEmpiricalPhase17Method(method) && values.reduction_mode === "automatic";
  if (automatic) result.reduction_mode = "automatic";
  for (const field of phase17TuningFields(method, structure)) {
    if (automatic && empiricalKeys.has(field.key)) continue;
    const raw = (values[field.key] ?? "").trim();
    if (!raw && field.optional) continue;
    const value = parseDecimalInput(raw);
    if (!raw || !Number.isFinite(value) || (field.integer && !Number.isInteger(value))
      || (field.min !== undefined && value < field.min) || (field.max !== undefined && value > field.max)) {
      throw new ControlLabBridgeError("VALIDATION_ERROR", `Informe um valor válido para ${field.label}.`);
    }
    result[field.key] = value;
  }
  if (method === "optimize") {
    const index = values.index;
    if (index !== "IAE" && index !== "ISE" && index !== "ITAE") {
      throw new ControlLabBridgeError("VALIDATION_ERROR", "Selecione IAE, ISE ou ITAE.");
    }
    result.index = index;
  }
  return result;
}

const resultKeys: Record<string, string> = {
  target_phase_margin_deg: "Margem de fase alvo (°)", achieved_phase_margin_deg: "Margem de fase obtida (°)",
  omega_gc: "Cruzamento alvo (rad/s)", target_omega_gc: "Cruzamento alvo (rad/s)",
  achieved_omega_gc: "Cruzamento obtido (rad/s)", internally_stable: "Estabilidade interna",
  initial_value: "Índice inicial", final_value: "Índice final", initial_peak_u: "Pico de |u| inicial", final_peak_u: "Pico de |u| final",
  model_source: "Origem do modelo reduzido", reduction: "Diagnóstico da redução", reduced_model: "Modelo reduzido usado",
  target_dc_gain: "Ganho DC desejado", controller_bibo_stable: "Controlador BIBO-estável",
  equation: "Equação de sintonia", control_limit: "Limite para |u|",
  initial_cost: "Índice inicial", optimized_cost: "Índice após otimização", final_cost: "Índice após otimização",
  achieved_cost: "Índice obtido", index: "Índice selecionado", integral_method: "Método de integração",
  derivative_method: "Método da derivada", formula: "Regra de cálculo", description: "Descrição do método", assumptions: "Hipóteses",
  point_gain: "Módulo da malha no ponto solicitado", point_phase_deg: "Fase da malha no ponto solicitado (°)",
  integrator: "Integrador", derivative: "Derivada filtrada", algorithm: "Algoritmo", sample_time: "Período de amostragem (s)",
};

export function phase17TuningEvidenceHtml(raw: unknown, decimals: number): string {
  if (!isPlainObject(raw)) return "";
  const format = (value: unknown): string =>
    typeof value === "number" ? formatNumericDisplay(value, decimals)
      : typeof value === "boolean" ? (value ? "Sim" : "Não")
        : value === null || value === undefined ? "N/D"
          : typeof value === "string" ? value
            : Array.isArray(value) || isPlainObject(value) ? JSON.stringify(value) : "N/D";
  const rows = Object.entries(raw).map(([key, value]) =>
    `<dt>${escapeHtml(resultKeys[key] ?? key.replaceAll("_", " "))}</dt><dd>${escapeHtml(format(value))}</dd>`).join("");
  return rows ? `<details open><summary>Evidências e hipóteses da sintonia</summary><dl>${rows}</dl></details>` : "";
}
