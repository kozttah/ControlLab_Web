import type { MeshlessProblem, MeshlessRecord } from "./meshless.ts";

export const vantExampleTitle = "Controle longitudinal de um VANT";
export const vantExampleDescription =
  "Referências de altitude e velocidade, com profundor e potência. Modelo local para simulação. " +
  "O estado eh mede (h − href)/8 e rv define Vref = 18 + 0,5·rv. " +
  "Este é um desafio para o ator: os testes do perfil padrão não garantiram permanência no alvo.";

/** Local longitudinal plant, expressed about level-flight trims. See the companion audit. */
export function meshlessVantExample(profile: MeshlessProblem["profile"]): MeshlessRecord {
  const states = ["ev", "a", "q", "pitch", "eh", "rv"].map(name => ({
    name, unit: "", lower: -1, upper: 1,
  }));
  const actions = ["de", "dp"].map(name => ({ name, unit: "", lower: -1, upper: 1 }));
  return {
    version: "1.0",
    problem: {
      version: "1.0", mode: "meshless", states, actions,
      dynamics: [
        "-0.09*ev+0.65*a-0.039*q-0.981*pitch+0.00975*de+0.5656*dp",
        "-0.64*ev-11*a+5.915*q-1.3325*de+0.2352*dp",
        "-0.24615385*ev-16.769231*a-4.1*q-9.05*de+1.5593846*dp",
        "6.5*q",
        "(18+0.5*rv+ev)*sin(0.1*(pitch-a))/8",
        "0",
      ],
      target: { lower: [-0.18, -0.27, -0.36, -0.34, -0.14, -1], upper: [0.18, 0.27, 0.36, 0.34, 0.14, 1] },
      cost: null, dt: 0.18, substeps: 1, use_gauss_newton: false, profile, model_revision: 0,
      actor_hidden_layers: [14, 14], critic_hidden_layers: [14, 14], nominal_action: [0, 0],
      training: { points: 1536, validation_points: 96, updates: 40, warmup: 5, block_size: 5, batch_size: 64, seed: 0 },
      test_battery: {
        arrival_timeout: 28, post_contact_window: 3, substeps: 3, seed: 1,
        initial_states: [
          [0.4, 0, 0, 0, 0.30, -0.8],
          [-0.4, 0, 0, 0, -0.30, 0.8],
          [0.35, 0, 0, 0, -0.30, -0.6],
          [-0.35, 0, 0, 0, 0.30, 0.6],
        ],
      },
    },
    diagnostic: { status: "pending" },
  };
}
