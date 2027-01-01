import { meshlessThermalExample, type MeshlessProblem, type MeshlessRecord } from "./meshless.ts";
import type { ActorLoss } from "./actor_loss.ts";

/** Explicit experimental option, not a value of the legacy engine enum. */
export const WEBGPU_EXPERIMENTAL = "webgpu_experimental";
export const webgpuOps = {
  prepare: "optimal_control.meshless_webgpu_prepare",
  train: "optimal_control.meshless_webgpu_train",
} as const;
export const webgpuScope = "Pré-validação experimental: a execução deste perfil generalizado em GPU física ainda não foi comprovada. Pode não funcionar neste dispositivo. Perfil inicial: VI harmônica conjunta, 6 estados, 2 ações, redes 14×14, tempo mínimo, alvo caixa, limites dentro de [-1,1], Gauss–Newton desligado, 1 subpasso, 1536 pontos de treino, 96 de validação, lote 64 e bloco 5; 1–40 atualizações, 1–80 épocas somente com gradiente determinístico (peso 1, horizonte 16). A admissão pode recusar a configuração ou o dispositivo; não há fallback automático. A simulação e o diagnóstico são em Python.";

export function webgpuDeterministicLoss(epochs=8): ActorLoss {
  return {
    pretrain:{epochs,weights:{r:0,b:0,c:1,d:0,e:0}},
    refinement:{epochs:0,weights:{r:0,b:0,c:0,d:0,e:0}},
    horizon:16,sigma:0.12,
  };
}

/** These parameters are intrinsic to the first GPU layout, not user-editable defaults. */
export function webgpuTrainingLayout(problem: MeshlessProblem): MeshlessProblem {
  return {...problem,training:{...problem.training,validation_points:96,batch_size:64,block_size:5,warmup:0}};
}

export function meshlessWebgpuThermalExample(profile: MeshlessProblem["profile"]): MeshlessRecord {
  const record=meshlessThermalExample(profile);
  const problem=record.problem;
  // Compact thermal-ring variant: linear edge conduction, cubic heat loss in
  // each zone, and the same two actuators; fits the mobile graph budget.
  const dynamics=problem.states.map(({name},i)=>{
    const left=problem.states[(i+5)%6].name,right=problem.states[(i+1)%6].name;
    return `${left}+${right}-2.2*${name}-0.16*${name}*${name}*${name}${i===0?"+1.6*u1":i===3?"+1.6*u2":""}`;
  });
  return {...record,problem:webgpuTrainingLayout({...problem,dynamics,
    training_method:"harmonic_vi",actor_hidden_layers:[14,14],critic_hidden_layers:[14,14],
    actor_loss:webgpuDeterministicLoss(8),
    training:{...problem.training,points:1536,updates:4},
    test_battery:{...problem.test_battery,action_selection:"actor"},
  })};
}

const refusalReasons:Record<string,string>={
  software_refused:"O adaptador foi identificado como software/emulação.",
  adapter_unidentified:"Não foi possível identificar um adaptador candidato a hardware.",
  adapter_unavailable:"Nenhum adaptador WebGPU disponível.",
  api_unavailable:"API WebGPU indisponível neste navegador.",
  insecure_context:"A execução requer um contexto seguro.",
  unsupported_profile:"A configuração não pertence ao perfil experimental inicial.",
  resource_limit:"A configuração excede os limites de recursos.",
  device_lost:"O dispositivo WebGPU foi perdido durante o treino.",
  timeout:"Tempo limite da operação WebGPU.",
  compute_failed:"Falha na execução de cálculo WebGPU.",
  invalid_readback:"Os resultados retornados pelo dispositivo não passaram na validação.",
};
const refusalFields:Record<string,string>={
  dimensions:"número de estados e ações", network:"arquitetura das redes",
  training_method:"método de treino",use_gauss_newton:"Gauss–Newton", target:"tipo de alvo",
  cost:"função de custo",substeps:"subpassos", "training.layout":"configuração dos lotes e amostras",
  "training.updates":"atualizações do crítico","test_battery.action_selection":"regra de ação na simulação",
  actor_loss:"perda do ator","actor_loss.epochs":"épocas do ator","actor_loss.horizon":"horizonte da perda",
  "actor_loss.pretrain.weights":"pesos da perda (somente gradiente determinístico)",dt:"passo da síntese",
  states:"limites dos estados",actions:"limites das ações",dynamics:"expressões da dinâmica",
  "dynamics.graph_nodes":"tamanho do grafo da dinâmica","dynamics.operator":"operadores da dinâmica",
  "dynamics.constant":"constantes da dinâmica","dynamics.denominator":"denominador da dinâmica",
};
export function webgpuRefusalText(error:unknown):string {
  const {parameters}=error as {parameters?:{reason?:string;field?:string}}??{};
  const reason=parameters?.reason;
  const field=parameters?.field;
  return [reason&&Object.hasOwn(refusalReasons,reason)?refusalReasons[reason]:"",
    field&&Object.hasOwn(refusalFields,field)?`Confira: ${refusalFields[field]}.`:""].filter(Boolean).join(" ");
}
