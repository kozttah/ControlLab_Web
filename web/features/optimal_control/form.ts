import { decimalInputText, parseDecimalInput } from "../../app/decimal_input.ts";
import type { OptimalControlProblemDto as Problem, OptimalControlObservationDto as Observation } from "../../bridge/protocol/optimal_control.ts";

export type Sample = { title: string; description: string; problem: Problem; observation: Observation };
export const samples: readonly Sample[] = [{
  title: "Integrador 1D · tempo mínimo",
  description: "De x₀ = 0,5, com |u| ≤ 1 e alvo em zero: J = 0,5 s e V̄ = 1/3.",
  problem: {
    states: [{ name: "x", lower: -1, upper: 1, unit: "m" }],
    actions: [{ name: "u", lower: -1, upper: 1, unit: "m/s" }],
    dynamics: ["u"], target: { lower: [0], upper: [0] }, dt: 0.125,
    grid: { kind: "uniform", points: [17], action_points: [3] },
  },
  observation: { initial_state: [0.5], horizon: 1 },
}, {
  title: "Sistema acoplado 2D · custo variável",
  description: "Posição e velocidade com amortecimento e custo de trajetória e ação. Compare as malhas uniforme e adaptativa.",
  problem: {
    states: [{ name: "x", lower: -1, upper: 1, unit: "m" }, { name: "v", lower: -1, upper: 1, unit: "m/s" }],
    actions: [{ name: "u", lower: -1, upper: 1, unit: "m/s²" }],
    dynamics: ["v", "-x - 0.5*v + u"], target: { lower: [-0.25, -0.25], upper: [0.25, 0.25] },
    cost: { constant: 1, state_weights: [1, 0], action_matrix: [[0.1]] }, dt: 0.125,
    grid: { kind: "uniform", points: [9, 9], action_points: [3] },
  },
  observation: { initial_state: [0.5, 0], horizon: 4 },
}];

export function expressionToWire(raw: string): string {
  // The backend's restricted grammar uses dot decimals. Commas between digits are decimal only.
  // Allowed math functions are unary; no vector/argument separator is accepted by this editor.
  return raw.trim().replace(/(\d),(?=\d)/gu, "$1.").replace(/(^|[^\w\d.]),(?=\d)/gu, (_match, prefix: string) => `${prefix}0.`);
}

export function numberFrom(input: HTMLInputElement): number {
  const value = parseDecimalInput(input.value);
  if (!Number.isFinite(value)) {
    input.setAttribute("aria-invalid", "true");
    input.focus();
    throw new Error(`${input.labels?.[0]?.textContent ?? "Valor"}: informe um número finito.`);
  }
  return value;
}

/** A blank custom horizon preserves the saved diagnostic battery's timing. */
export function readOptionalSimulationHorizon(input: HTMLInputElement): number | undefined {
  if (!input.value.trim()) return undefined;
  const value = numberFrom(input);
  if (value <= 0) {
    input.setAttribute("aria-invalid", "true");
    input.focus();
    throw new Error("Tempo de simulação: informe um valor positivo em segundos ou deixe em branco.");
  }
  return value;
}

export const numberText = decimalInputText;


/** A blank optional ceiling delegates stopping to tolerance and resource guards. */
export function readAdaptiveRefinementLimit(input: HTMLInputElement): number | null {
  if (!input.value.trim()) return null;
  const value = numberFrom(input);
  if (!Number.isSafeInteger(value) || value < 0) {
    input.setAttribute("aria-invalid", "true");
    input.focus();
    throw new Error("Limite de refinamentos: informe um inteiro não negativo ou deixe em branco.");
  }
  return value;
}

export function adaptiveRefinementText(saved: number | null | undefined, reopened: boolean): string {
  if (saved === null || (saved === undefined && !reopened)) return "";
  return numberText(saved ?? 2);
}
