import { element, show } from "../../app/optimal_control_ui_util.ts";

const evidenceLabels: Record<string,string> = {
  point:"Ponto desejado", x:"Ponto de equilíbrio", x_star:"Ponto de equilíbrio", u:"Entrada de equilíbrio",
  u_star:"Entrada de equilíbrio", equilibrium_input:"Entrada de equilíbrio", constant_references:"Referências constantes",
  Q:"Peso de estado Q", R:"Peso de comando R", Qd:"Peso discreto de estado", Rd:"Peso discreto de comando",
  q:"Peso de estado Q", r:"Peso de comando R", gain:"Ganho local", K:"Ganho local", k:"Ganho local",
  P:"Matriz da região", p:"Matriz da região", rho:"Raio ρ (W ≤ ρ)", validation:"Verificação", verification:"Verificação",
  a:"Matriz A do mapa linearizado", b:"Matriz B do mapa linearizado", active:"Índices dos estados físicos", riccati_residual:"Resíduo da Riccati",
  spectral_radius:"Raio espectral local", dynamics_residual:"Resíduo da dinâmica", map_residual:"Resíduo do mapa integrado",
  method:"Método", verified:"Verificação concluída", alpha:"Margem de decréscimo α", samples:"Sondas",
  worst_point:"Pior ponto encontrado", dt:"Período de comando", substeps:"Subpassos de integração",
};
const beforeLabels = {
  reached:"Chegou", arrival_time:"Tempo até primeiro contato (s)", first_contact:"Primeiro contato (s)",
  accumulated_cost:"Custo externo até contato", arrival_cost:"Custo externo até contato", cost_until_contact:"Custo externo até contato",
  terminal_cost:"Parcela terminal", terminal_value:"Parcela terminal", pre_contact_violations:"Violações antes do contato",
  arrival_timeout:"Prazo vencido",
};
const afterLabels = {
  control_modes:"Lei aplicada a cada comando", final_target_value:"Valor quadrático W ao final",
  target_exits:"Saídas", target_returns:"Reentradas", stayed:"Permanência ininterrupta", uninterrupted:"Permanência ininterrupta", exits:"Saídas", returns:"Reentradas",
  switches:"Trocas registradas", switch_count:"Número de trocas", final_in_target:"Dentro da região ao final",
  max_target_distance:"Maior afastamento da região", final_error_norm:"Erro final em relação ao ponto",
  converged_to_point:"Convergência ao ponto observada", post_contact_violations:"Violações após contato",
  out_of_target_time:"Tempo fora da região (s)", window_completed:"Janela concluída",
};
function valueText(value:unknown):string {
  if(value==null||typeof value==="number") return show(value);
  if(typeof value==="boolean") return value?"Sim":"Não";
  if(typeof value==="string") return value;
  if(Array.isArray(value)) return value.map(entry=>Array.isArray(entry)?`[${valueText(entry)}]`:valueText(entry)).join("; ");
  if(typeof value==="object") return Object.entries(value).map(([k,v])=>`${evidenceLabels[k]??k}: ${valueText(v)}`).join(" · ");
  return "—";
}
function appendEntries(doc:Document, root:HTMLElement, fields:Readonly<Record<string,unknown>>, labels:Record<string,string>, includeOther=false):boolean {
  const list=element(doc,"dl");
  for(const [key,value] of Object.entries(fields)) {
    if(!includeOther&&!Object.hasOwn(labels,key)) continue;
    if(key==="control_modes"&&Array.isArray(value)) {
      const changes=value.flatMap((mode,i)=>i===0||value[i-1]!==mode?[`passo ${i+1}: ${mode==="lqr"?"LQR local":"lei externa"}`]:[]);
      list.append(element(doc,"dt","Sequência de trocas"),element(doc,"dd",changes.join("; ")));
      continue;
    }
    list.append(element(doc,"dt",labels[key]??key),element(doc,"dd",valueText(value)));
  }
  if(!list.childElementCount) return false;
  root.append(list);
  return true;
}

export function terminalEvidence(doc:Document, evidence?:object|null):HTMLElement|undefined {
  if (!evidence) return undefined;
  const section=element(doc,"details");
  section.append(element(doc,"summary","Equilíbrio e região do LQR local"),
    element(doc,"p","Verificação numérica. Sondas na planta não certificam todo o conjunto."));
  appendEntries(doc,section,{...evidence},evidenceLabels,true);
  return section;
}
export function contactMetrics(doc:Document, evidence:Readonly<Record<string,unknown>>):HTMLElement {
  const section=element(doc,"div");
  for(const [title,labels] of [
    ["Até o primeiro contato · controle externo",beforeLabels],
    ["Depois do primeiro contato · permanência e aproximação do ponto",afterLabels],
  ] as const) {
    section.append(element(doc,"h5",title));
    if(!appendEntries(doc,section,evidence,labels)) section.append(element(doc,"p","Sem métricas retornadas para este trecho."));
  }
  return section;
}
