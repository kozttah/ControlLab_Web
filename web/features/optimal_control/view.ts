import type { ControlLabEngineClient } from "../../bridge/client.ts";
import { RPC_API_VERSION, type RpcResponse } from "../../bridge/protocol.ts";
import { MESHLESS_BATTERY_ACTION_LIMITS, MESHLESS_TRAINING_LIMITS, OPTIMAL_CONTROL_OPERATIONS as ops, optimalControlToken,
  type MeshlessCriticRefitDto, type OptimalControlObservationDto as Observation, type OptimalControlPrepareResult,
  type OptimalControlProblemDto, type OptimalControlTargetDto, type OptimalControlRecordDto,
  type OptimalControlRolloutResult as Rollout, type OptimalControlSolveResult,
  type OptimalControlProgressEvent as ProgressEvent, type OptimalControlPolicyProgress as PolicyProgress } from "../../bridge/protocol/optimal_control.ts";
import { historyChart, timeCharts, valueChart } from "../../charts/optimal_control_charts.ts";
import { adaptiveStopNotice } from "./adaptive_status.ts";
import { optimalTimeoutPolicy } from "./timeout_policy.ts";
import { adaptiveRefinementText, readAdaptiveRefinementLimit, readOptionalSimulationHorizon, expressionToWire, numberFrom, numberText, samples } from "./form.ts";
import { batteryDefaults,batteryLabels,diagnosticActionLabel,diagnosticActionSettings,maximumDiagnosticActions,directMeshlessTraining,meshlessExample,meshlessThermalExample,meshlessOps,meshlessTraining,readBatteryStates,type MeshlessProblem,type MeshlessRecord,type MeshlessResult,type MeshlessProductProvenance,type MeshlessRun as MeshlessResultRun } from "./meshless.ts";
import { contactMetrics, terminalEvidence } from "./terminal_view.ts";
import { ActorLossPanel } from "./actor_loss.ts";
import { WEBGPU_EXPERIMENTAL, webgpuScope, webgpuOps, webgpuTrainingLayout, meshlessWebgpuThermalExample, webgpuDeterministicLoss, webgpuRefusalText } from "./webgpu_product.ts";
import { NetworkArchitecture } from "./network_architecture.ts";
import { meshlessVantExample, vantExampleDescription, vantExampleTitle } from "./vant_longitudinal.ts";
import { element, show } from "../../app/optimal_control_ui_util.ts";
import {
  adaptiveStageTimings,
  applyEngineSelection,
  buildEngineSelectorOptions,
  describeEngineCapabilities,
  describeEngineSelection,
  engineChoiceLabel,
  formatExecutionProvenance,
  restoreEngineSelection,
  serializeEngineSelection,
} from "./engine_status.ts";
import type { OptimalEngineChoice } from "../../worker/optimal_wasm_runtime.ts";
import type { OptimalEngineProvenanceDto } from "../../bridge/protocol/optimal_control.ts";
import { EpiWebGpuClient } from "../../bridge/epi_client.ts";
import type {
  EpiDeviceDiagnostic,
  EpiNormalizedRun,
  EpiProgressNotification,
  EpiSelectorComparisonResult,
  EpiSimulationSummary,
  EpiTrainingConfig,
} from "../../worker/epi_protocol.ts";
import type { EpiUserProblemInput, EpiWorkbenchSelectorMode } from "../../worker/epi/index.mjs";
import {
  epiActiveSpecialistChart,
  epiCostEvolutionChart,
  epiSelectorComparisonChart,
} from "../../charts/epi_charts.ts";
import { EpiConfigPanel } from "./epi_panel.ts";
import {
  describeEpiSelector,
  EPI_WORKBENCH_RECORD_SCHEMA,
  isEpiRecordStale,
  type EpiWorkbenchRecord,
} from "./epi_record.ts";

type Problem = OptimalControlProblemDto<OptimalControlTargetDto>;
type Preparation = OptimalControlPrepareResult<OptimalControlTargetDto>;
type RecordDto = OptimalControlRecordDto<OptimalControlTargetDto>;
type Result = OptimalControlSolveResult<OptimalControlTargetDto>;
const pointTarget=(target:OptimalControlTargetDto): target is Extract<OptimalControlTargetDto,{kind:"point_lqr"}> => "kind" in target && target.kind==="point_lqr";
type Identity = { project_id: string; project_revision: number };
type Settings = NonNullable<Problem["options"]>;
const stops: Record<string,string> = {
  converged:"Política discreta estabilizada", value_iteration_limit:"Limite da avaliação de valores",
  policy_iteration_limit:"Limite de iterações de política", policy_cycle:"Ciclo de política",
  indicator_tolerance:"Indicador amostrado de refinamento dentro da tolerância",
  numerical_inconclusive:"Refinamento numérico inconclusivo", refinement_limit:"Limite de refinamentos", resource_limit:"Limite de recursos", mesh_resolution:"Limite de resolução",
  policy_partial:"Política parcial", target_reached:"Alvo atingido", simulation_horizon:"Fim do tempo de observação",
  domain_exit:"Saída do domínio", initial_state_outside_domain:"Condição inicial fora da malha",
  saturated:"Valor inicial saturado; simulação não iniciada", no_admissible_action:"Sem ação discreta admissível",
  numerical_failure:"Falha numérica", step_limit:"Limite de passos de observação", cancelled:"Operação cancelada",
};
const adaptiveResourceNames:Record<string,string>={
  adaptive_deadline:"prazo de cálculo adaptativo", adaptive_peak_memory:"memória estimada durante o refinamento",node_limit:"nós",pair_limit:"pares nó–ação",
  action_limit:"ações",transport_memory:"memória estimada de transporte",geometry_memory:"memória estimada de geometria",
};
const adaptiveResourceFields:Record<string,string>={
  nodes:"nós",max_nodes:"máximo de nós",pairs:"pares nó–ação",max_pairs:"máximo de pares nó–ação",
  actions:"ações",max_actions:"máximo de ações",estimated_bytes:"estimativa dos dados",
  estimated_peak_bytes:"pico estimado",retained_bytes:"dados retidos",memory_budget_bytes:"orçamento de memória",
  max_bytes:"limite estimado de memória",
};
const budgetNames:Record<string,string>={estimated_bytes:"Ressalva: bytes estimados, não RAM medida",parameters:"Parâmetros",training_points:"Amostras de treino",validation_points:"Amostras de validação",diagnostic_steps:"Passos estimados da bateria"};
const runReasons:Record<string,string>={simulation_horizon:"Tempo de simulação concluído",observation_complete:"Janela concluída",arrival_timeout:"Prazo encerrado sem chegar",domain_exit:"Saída do domínio",invalid_action:"Comando inválido",no_admissible_action:"Nenhuma ação admissível no catálogo",numerical_failure:"Falha numérica",cancelled:"Cancelada",infrastructure_error:"Erro de infraestrutura"};
const runNames:Record<string,string>={reached:"Chegou",stayed:"Permanência ininterrupta",outside_time:"Tempo fora do alvo (s)",window_completed:"Janela concluída",final_in_target:"No alvo ao final",max_distance:"Máximo afastamento",first_contact:"Primeiro contato (s)",arrival_time:"Tempo de chegada (s)",cost_until_contact:"Custo até contato",arrival_cost:"Custo de chegada",uninterrupted:"Permanência ininterrupta",out_of_target_time:"Tempo fora do alvo (s)",time_outside:"Tempo fora do alvo (s)",exits:"Saídas",returns:"Retornos",in_target_at_end:"No alvo ao final",max_target_distance:"Máximo afastamento",arrived:"Chegou",observation_complete:"Janela concluída"};
const describe = (value: string): string => Object.hasOwn(stops,value) ? stops[value] : value;
const settings: { key: keyof Settings; label: string; initial: number; adaptiveOnly?: boolean }[] = [
  { key:"tolerance",label:"Tolerância da política",initial:1e-7 },
  { key:"max_policy_iterations",label:"Limite de iterações de política",initial:100 },
  { key:"max_value_iterations",label:"Limite de varreduras da avaliação",initial:10000 },
  { key:"adaptive_tolerance",label:"Tolerância do indicador adaptativo",initial:0.02,adaptiveOnly:true },
  { key:"max_refinements",label:"Limite de refinamentos (opcional)",initial:3,adaptiveOnly:true },
];
interface Row { name: HTMLInputElement; unit: HTMLInputElement; lower: HTMLInputElement; upper: HTMLInputElement; points: HTMLInputElement; }
interface StateRow extends Row { expression: HTMLInputElement; targetPoint: HTMLInputElement; targetReference: HTMLInputElement; targetLower: HTMLInputElement; targetUpper: HTMLInputElement; initial: HTMLInputElement; }
interface Options {
  client: ControlLabEngineClient; container: HTMLElement; context: () => Identity;
  onRecordChange: () => void;
  onMeshlessRecordChange?: () => void;
  onEpiRecordChange?: () => void;
  epiClient?: EpiWebGpuClient;
}
export class OptimalControlView {
  private readonly doc: Document;
  private readonly panel: HTMLElement;
  private readonly status: HTMLElement;
  private readonly preview: HTMLElement;
  private readonly progress: HTMLElement;
  private readonly resultView: HTMLElement;
  private readonly liveHistoryView: HTMLElement;
  private liveHistory: PolicyProgress[] = [];
  private lastProgressDraw = 0;
  private readonly observationView: HTMLElement;
  private readonly variables: HTMLElement;
  private readonly dynamics: HTMLElement;
  private readonly dynamicsPreview: HTMLElement;
  private readonly targetHelp: HTMLElement;
  private readonly targetKind: HTMLSelectElement;
  private readonly pointFields: HTMLElement;
  private readonly localOptions: HTMLElement;
  private readonly terminalValue: HTMLSelectElement;
  private readonly localEnabled: HTMLInputElement;
  private readonly targets: HTMLElement;
  private readonly meshRows: HTMLElement;
  private readonly initialRows: HTMLElement;
  private readonly costHelp: HTMLElement;
  private readonly structured: HTMLElement;
  private readonly free: HTMLElement;
  private readonly costs: HTMLInputElement;
  private readonly costMode: HTMLSelectElement;
  private readonly gridType: HTMLSelectElement;
  private readonly gridSolverMethod: HTMLSelectElement;
  private readonly profile: HTMLSelectElement;
  private readonly exampleStatus: HTMLElement;
  private readonly dt: HTMLInputElement;
  private readonly horizon: HTMLInputElement;
  private readonly meshlessHorizon: HTMLInputElement;
  private readonly step: HTMLInputElement;
  private readonly mode: HTMLSelectElement;
  private readonly meshFields: HTMLElement;
  private readonly approximation: HTMLElement;
  private readonly gridObservation: HTMLElement;
  private readonly observationHelp: HTMLElement;
  private readonly valuePanel: HTMLElement;
  private readonly valueAxisX: HTMLSelectElement;
  private readonly valueAxisY: HTMLSelectElement;
  private readonly valueMode: HTMLSelectElement;
  private readonly valueFixed: HTMLElement;
  private readonly valueUpdate: HTMLButtonElement;
  private readonly valuePlot: HTMLElement;
  private valueFields: HTMLInputElement[] = [];
  private valueOwner: object | undefined;
  private latestTrace: Pick<Rollout,"states"> | undefined;
  private readonly trainingMethod: HTMLSelectElement;
  private readonly traditionalMeshlessFields: HTMLElement;
  private readonly engineRow: HTMLElement;
  private readonly epiPanel: EpiConfigPanel;
  private readonly epiClient: EpiWebGpuClient;
  private readonly ownsEpiClient: boolean;
  private epiRecord: EpiWorkbenchRecord | undefined;
  private epiComparison: EpiSelectorComparisonResult | undefined;
  private epiDeviceDiag: EpiDeviceDiagnostic | null = null;
  private epiProbed = false;
  private epiActive = false;
  private epiLiveHistory: { gen: number; bestMeanV: number; champMeanV: number; champMeanPhys: number; champArrival: number; accepted: boolean }[] = [];
  private readonly directBlock: HTMLSelectElement;
  private readonly directHelp: HTMLElement;
  private readonly gn: HTMLInputElement;
  private readonly budgetHelp: HTMLElement;
  private readonly actorLoss: ActorLossPanel;
  private readonly architecture: NetworkArchitecture;
  private readonly trainingPoints: HTMLInputElement;
  private readonly trainingSeed: HTMLInputElement;
  private readonly updates: HTMLInputElement;
  private readonly arrival: HTMLInputElement;
  private readonly window: HTMLInputElement;
  private readonly verifySubsteps: HTMLInputElement;
  private readonly trainSubsteps: HTMLInputElement;
  private readonly testSeed: HTMLInputElement;
  private readonly diagnosticRule: HTMLSelectElement;
  private readonly diagnosticLevels: HTMLSelectElement;
  private readonly diagnosticCatalog: HTMLParagraphElement;
  private readonly starts: HTMLTextAreaElement;
  private readonly batteryFields: HTMLElement;
  private readonly refitActor: HTMLButtonElement;
  private refitSource?: MeshlessCriticRefitDto;
  private readonly criticView: HTMLElement;
  private criticHistory: MeshlessResult["history"];
  private viPhase?: "critic"|"actor";
  private readonly rerun: HTMLButtonElement;
  private meshlessRecord: MeshlessRecord|undefined;
  private meshlessResult: MeshlessResult|undefined;
  private meshlessIdentity:Identity|undefined;
  private meshlessPrepared: MeshlessProblem|undefined;
  private meshlessTemplate:MeshlessProblem|undefined;
  private meshlessArchive: MeshlessRecord|undefined;
  private readonly shapeStates: HTMLSelectElement;
  private readonly shapeActions: HTMLSelectElement;
  private readonly solve: HTMLButtonElement;
  private readonly prepare: HTMLButtonElement;
  private readonly cancel: HTMLButtonElement;
  private readonly engineSelect: HTMLSelectElement;
  private readonly webgpuOption: HTMLOptionElement;
  private conventionalEngine:OptimalEngineChoice="auto";
  private readonly engineDiagnostic: HTMLElement;
  private lastProvenance: OptimalEngineProvenanceDto | undefined;
  private readonly rollout: HTMLButtonElement;
  private readonly recordButton: HTMLButtonElement;
  private readonly configOnly: HTMLInputElement;
  private readonly settingFields = new Map<keyof Settings,HTMLInputElement>();
  private readonly diagnosticFields = new Map<string,HTMLElement>();
  private readonly unsubscribeProgress: () => void;
  private readonly unsubscribeMeshless: () => void;
  private readonly unsubscribeLifecycle: () => void;
  private states: StateRow[] = [];
  private actions: Row[] = [];
  private costConstant!: HTMLInputElement;
  private costWeights: HTMLInputElement[] = [];
  private costMatrix: HTMLInputElement[][] = [];
  private revision = 0;
  private active: { id: string; identity: Identity; operation: string } | null = null;
  private prepared: Preparation | null = null;
  private session: { result: Result; identity: Identity; token: string | null } | null = null;
  private lastObservation: Observation | undefined;
  private record: RecordDto | undefined;
  private probe: Identity | undefined;
  private busy = false;
  private restartRequired = false;
  private disposed = false;

  private readonly opts: Options;
  constructor(opts: Options) {
    this.opts = opts;
    this.doc = opts.container.ownerDocument;
    this.epiClient = opts.epiClient ?? new EpiWebGpuClient();
    this.ownsEpiClient = !opts.epiClient;
    this.panel = this.el("section",undefined,"panel-card optimal-control-bench");
    this.panel.id="optimal-control-bench"; this.panel.hidden=true; this.panel.setAttribute("aria-label","Bancada de controle ótimo");
    this.panel.append(this.el("h3","Síntese estacionária por transformação harmônica"),this.el("span","Beta · estudo e demonstração","badge"),
      this.el("p","HJB estática de horizonte infinito com alvo absorvente. O tempo de observação só limita a simulação, não a síntese."));
    const gallery = this.section("Galeria de exemplos");
    const meshlessExamples = new Map([
      ["meshless-thermal", {
        title: "Rede térmica não linear 6D · aproximação sem malha", create: meshlessThermalExample,
        description: "Seis zonas trocam calor de forma não linear. Só as zonas 1 e 4 têm atuação direta; as outras respondem pelo acoplamento. Seis partidas, GN desligado.",
      }],
      ["meshless-webgpu-thermal", {
        title:"WebGPU experimental · variante térmica acoplada 6D",create:meshlessWebgpuThermalExample,
        description:"Variante compacta da rede térmica: seis zonas em anel com dissipação cúbica, apenas duas atuadas. Perfil inicial de treino conjunto por gradiente determinístico; verifique a admissão antes de treinar.",
      }],
      ["meshless-vant", {
        title: vantExampleTitle, create: meshlessVantExample, description: vantExampleDescription,
      }],
      ["meshless-demo", {
        title: "Teste rápido · 6D dissipativo desacoplado", create: meshlessExample,
        description: "Teste rápido do fluxo: só o primeiro estado é atuado e os outros decaem sozinhos. Não é um teste de controle acoplado.",
      }],
    ]);
    const example = this.select(gallery, "example", "Exemplo", [
      ["", "Selecione para carregar"],
      ...samples.map((item, i): [string, string] => [String(i), item.title]),
      ...Array.from(meshlessExamples, ([key, item]): [string, string] => [key, item.title]),
    ]);
    this.exampleStatus = this.el("p");
    const vantGuide = this.el("a", "Comparação e ensaio já treinado");
    vantGuide.href = "https://github.com/kozttah/ControlLab_Web/blob/main/docs/audits/Controle_Otimo_VANT_Longitudinal_6D.md";
    vantGuide.target = "_blank";
    vantGuide.rel = "noopener noreferrer";
    vantGuide.hidden = true;
    gallery.append(this.exampleStatus, vantGuide);
    const loadExample=this.button(gallery,"load-example","Carregar exemplo",()=>{
      if (!example.value) { this.say("Escolha um exemplo da galeria."); example.focus(); return; }
      const meshless = meshlessExamples.get(example.value);
      vantGuide.hidden = example.value !== "meshless-vant";
      if (meshless) {
        const original = this.meshlessArchive;
        const profile = (this.doc.defaultView?.innerWidth ?? 900) < 700 ? "mobile" : "desktop";
        this.setMeshlessRecord(meshless.create(profile),false);
        this.meshlessArchive = original;
        if(example.value==="meshless-webgpu-thermal"){
          this.conventionalEngine=this.selectedEngine();
          this.engineSelect.value=WEBGPU_EXPERIMENTAL;
          this.updateControls();this.refreshEngineNote();
        }
        this.exampleStatus.textContent = meshless.description;
        this.say("Exemplo sem malha carregado. Verifique o orçamento ou treine e teste.");
        return;
      }
      const item=samples[Number(example.value)];
      this.load(item.problem,item.observation);
      this.exampleStatus.textContent=item.description;
      this.say("Exemplo carregado. Confira o orçamento e calcule a política.");
    });
    loadExample.dataset.optimalPending = "";
    const symbols = this.section("1. Estados e ações");
    const counts = this.el("div",undefined,"optimal-fields"); symbols.append(counts);
    this.mode=this.select(counts,"mode","Modo de síntese",[["grid","Malha · 1 a 5 estados"],["meshless","Experimental · sem malha, 6 a 20 estados"]]);
    const dims = Array.from({length:20},(_,i):[string,string]=>[String(i+1),String(i+1)]);
    this.shapeStates=this.select(counts,"states-count","Número de estados",dims);
    this.shapeActions=this.select(counts,"actions-count","Número de ações",dims.slice(0,4));
    this.mode.addEventListener("change",()=>this.applyMode(true));
    this.variables=this.el("div"); symbols.append(this.variables);
    const equations=this.section("2. Dinâmica");
    equations.append(this.el("p","Uma derivada para cada estado. Use apenas os símbolos declarados e operações matemáticas; não é um editor de código. Exemplo: −x + 0,5*u (digite o sinal de menos como -)."));
    this.dynamics=this.el("div",undefined,"optimal-fields"); this.dynamicsPreview=this.el("output",undefined,"optimal-equations");
    equations.append(this.dynamics,this.dynamicsPreview);
    const objective=this.section("3. Alvo e custo instantâneo");
    this.targetHelp=this.el("p"); objective.append(this.targetHelp);
    this.targetKind=this.select(objective,"target-kind","Forma do alvo",[["box","Caixa manual"],["point_lqr","Ponto com estabilização local"]],"target.kind");
    this.targets=this.el("div",undefined,"optimal-fields"); objective.append(this.targets);
    this.pointFields=this.el("div",undefined,"optimal-fields");objective.append(this.pointFields);
    this.localOptions=this.el("details");this.localOptions.append(this.el("summary","Referências constantes e comparação local"));
    objective.append(this.localOptions);
    const labelLocal=this.el("label",undefined,"optimal-toggle");
    this.localEnabled=this.el("input");this.localEnabled.type="checkbox";this.localEnabled.checked=true;
    this.localEnabled.id="optimal-use-local-lqr";
    labelLocal.append(this.localEnabled," Aplicar LQR local dentro da região");
    this.localOptions.append(labelLocal,this.el("p","Desmarque para manter a lei externa após o primeiro contato. Referências constantes ficam fixas durante cada ensaio."));
    this.terminalValue=this.select(this.localOptions,"terminal-value","Valor terminal",[["zero","Zero no primeiro contato"],["quadratic","Extensão quadrática (altera o problema)"]],"target.terminal_value");
    this.costMode=this.select(objective,"cost-mode","Forma do custo",[["expression","Expressão (vazio = tempo mínimo)"],["quadratic","Quadrático estruturado"]]);
    this.free=this.el("div"); this.structured=this.el("div"); objective.append(this.free,this.structured);
    this.costs=this.field(this.free,"cost","Custo ℓ(x,u)","",false,512,"cost");
    this.costHelp=this.el("p"); objective.append(this.costHelp);
    const grid=this.section("4. Malha e cálculo");
    this.meshFields=this.el("div"); grid.append(this.meshFields);
    this.meshFields.append(this.el("p","Na síntese, estado e custo usam o passo trapezoidal com ação constante. O método compara um conjunto discreto de ações."));
    const gridFields=this.el("div",undefined,"optimal-fields"); this.meshFields.append(gridFields);
    this.gridType=this.select(gridFields,"grid-kind","Tipo de malha",[["uniform","Uniforme"],["adaptive","Adaptativa (1 a 3 estados)"]],"grid.kind");
    this.gridSolverMethod=this.select(gridFields,"grid-solver-method","Método em malha",[
      ["traditional_dp","DP / VI tradicional (padrão)"],
      ["epi_grid","EPI em malha — Iteração Evolucionária (experimental)"],
    ]);
    this.gridSolverMethod.addEventListener("change",()=>{
      if(this.isGridEpi()&&!this.epiProbed) void this.probeEpiDevice(false);
      this.updateControls();
    });
    const common=this.el("div",undefined,"optimal-fields"); grid.append(common);
    this.profile=this.select(common,"profile","Perfil de recursos",[["desktop","Desktop"],["mobile","Móvel (menor)"]],"grid.profile");
    this.dt=this.field(common,"dt","Passo da síntese Δt (s)","0,125",true,32,"dt");
    this.meshRows=this.el("div",undefined,"optimal-fields"); this.meshFields.append(this.meshRows);
    const advanced=this.el("details"); advanced.append(this.el("summary","Tolerâncias e limites de iteração"));
    const optionFields=this.el("div",undefined,"optimal-fields"); advanced.append(optionFields); this.meshFields.append(advanced);
    for (const item of settings) {
      const field=this.field(optionFields,item.key,item.label,numberText(item.initial),true,32,`options.${item.key}`);
      this.settingFields.set(item.key,field);
      if(item.key==="max_refinements"){
        field.placeholder="Até o orçamento";
        field.inputMode="numeric";
        const note=this.el("p","Em branco: até atingir a tolerância ou o orçamento da bancada. Informe um inteiro para limitar as rodadas.");
        note.id="optimal-adaptive-refinement-help";
        note.dataset.optimalAdaptive="";
        field.setAttribute("aria-describedby",note.id);
        optionFields.append(note);
      }
    }
    this.approximation=this.el("div");grid.append(this.approximation);
    this.approximation.append(this.el("p","Aproximação experimental sem malha. Escolha entre VI harmônica, GPI ou EPI (Iteração Evolucionária de Políticas em WebGPU). Os diagnósticos são empíricos e não certificam estabilidade, alcance nem otimalidade."));
    this.trainingMethod=this.select(this.approximation,"meshless-training-method","Método de treino",
      [
        ["harmonic_vi","VI harmônica + refinamento do ator"],
        ["gpi","GPI com ajuste por alvos (legado)"],
        ["direct_gpi","GPI direto (experimental)"],
        ["epi_webgpu","EPI — Iteração Evolucionária de Políticas (experimental)"],
      ],"training_method");
    this.traditionalMeshlessFields=this.el("div");this.approximation.append(this.traditionalMeshlessFields);
    this.directBlock=this.select(this.traditionalMeshlessFields,"meshless-direct-block","Épocas do crítico por bloco",
      MESHLESS_TRAINING_LIMITS.directBlockSizes.map(n=>[String(n),n===1?"1 época":`${n} épocas`]),"training.block_size");
    this.directHelp=this.el("p"); this.traditionalMeshlessFields.append(this.directHelp);
    const gnLabel=this.el("label",undefined,"optimal-toggle");
    this.gn=this.el("input");this.gn.type="checkbox";this.gn.id="optimal-use-gauss-newton";
    gnLabel.append(this.gn," Refinar ações com Gauss–Newton");this.traditionalMeshlessFields.append(gnLabel,this.el("p","Desligado por padrão. Refinar aumenta o trabalho de treino e pode piorar a malha fechada."));
    const train=this.el("div",undefined,"optimal-fields");this.traditionalMeshlessFields.append(train);
    this.trainingPoints=this.field(train,"meshless-points","Pontos de treino","3072",true,16,"training.points");
    this.trainingSeed=this.field(train,"meshless-seed","Semente do treino","0",true,16,"training.seed");
    this.updates=this.field(train,"meshless-updates","Atualizações do crítico","64",true,8,"training.updates");
    this.trainSubsteps=this.field(train,"meshless-substeps","Subpassos RK4 no treino","1",true,8,"substeps");
    this.architecture = new NetworkArchitecture(this.doc, (key, node) => this.diagnosticFields.set(key, node));
    this.traditionalMeshlessFields.append(this.architecture.panel);
    this.actorLoss=new ActorLossPanel(this.doc,(key,node)=>this.diagnosticFields.set(key,node),()=>this.invalidate(true));
    this.traditionalMeshlessFields.append(this.actorLoss.panel);
    this.budgetHelp=this.el("div");
    this.budgetHelp.hidden=true;
    this.traditionalMeshlessFields.append(this.budgetHelp);
    this.epiPanel = new EpiConfigPanel(this.doc, {
      onSelectorResimulate: (mode, customStartText) => void this.resimulateEpi(mode, customStartText),
      onCompareSelectors: () => void this.compareEpiSelectors(),
      onExportScientific: (format) => void this.exportEpiScientific(format),
      onProbeRefresh: () => void this.probeEpiDevice(true),
    });
    grid.append(this.epiPanel.root);
    this.batteryFields=this.el("details");this.batteryFields.append(this.el("summary","Partidas e janela da bateria obrigatória"));this.approximation.append(this.batteryFields);
    this.batteryFields.append(this.el("p","Uma partida por linha. Separe coordenadas por ponto e vírgula. Em branco, use duas partidas determinísticas fora do alvo; os valores usados aparecem na prévia."));
    const startsLabel=this.el("label","Partidas inéditas (opcional)");
    this.starts=this.el("textarea");this.starts.id="optimal-meshless-starts";this.starts.rows=3;this.starts.maxLength=24000;
    startsLabel.htmlFor=this.starts.id;this.batteryFields.append(startsLabel,this.starts);
    this.diagnosticFields.set("test_battery.initial_states",this.starts);
    const bfields=this.el("div",undefined,"optimal-fields");this.batteryFields.append(bfields);
    this.diagnosticRule=this.select(bfields,"meshless-action-selection","Regra de ação em malha fechada",
      [["actor","MLP (ator)"],["enumeration","Enumeração (crítico)"]],"test_battery.action_selection");
    this.diagnosticLevels=this.select(bfields,"meshless-action-points","Níveis por atuador",
      MESHLESS_BATTERY_ACTION_LIMITS.actionPoints.map(n=>[String(n),`${n} níveis`]),"test_battery.action_points");
    this.diagnosticCatalog=this.el("p");
    this.diagnosticCatalog.setAttribute("role","status");
    this.batteryFields.append(this.diagnosticCatalog, this.el("p",
      "A enumeração compara as ações de um catálogo finito com o crítico; não usa Gauss–Newton em malha fechada. Trocar a regra não muda o treino: use Repetir testes sem retreinar."));
    this.arrival=this.field(bfields,"meshless-arrival","Prazo de chegada (s)","3",true,32,"test_battery.arrival_timeout");
    this.window=this.field(bfields,"meshless-window","Janela após primeiro contato (s)","1",true,32,"test_battery.post_contact_window");
    this.verifySubsteps=this.field(bfields,"meshless-verify-substeps","Subpassos RK4 do diagnóstico","4",true,8,"test_battery.substeps");
    this.testSeed=this.field(bfields,"meshless-test-seed","Semente da bateria","1",true,16,"test_battery.seed");
    const engineRow=this.el("div",undefined,"optimal-fields optimal-engine-row");
    this.engineRow=engineRow;
    const engineLabel=this.el("label","Motor de cálculo","field-label");
    engineLabel.htmlFor="optimal-engine-select";
    this.engineSelect=this.el("select",undefined,"touch-control");
    this.engineSelect.id="optimal-engine-select";
    this.engineSelect.setAttribute("aria-label","Motor de cálculo de controle ótimo");
    for (const opt of buildEngineSelectorOptions({ selected: "auto", wasmAvailable: true, rustEligible: false })) {
      const optionEl=this.el("option",opt.label);
      optionEl.value=opt.value;
      optionEl.disabled=opt.disabled;
      optionEl.selected=opt.selected;
      this.engineSelect.append(optionEl);
    }
    this.webgpuOption=this.el("option","WebGPU (experimental)");
    this.webgpuOption.value=WEBGPU_EXPERIMENTAL;
    this.webgpuOption.hidden=true;
    this.engineSelect.append(this.webgpuOption);
    this.engineDiagnostic=this.el("div",undefined,"optimal-engine-diagnostic");
    this.engineDiagnostic.id="optimal-engine-diagnostic";
    this.engineDiagnostic.setAttribute("role","status");
    this.engineDiagnostic.setAttribute("aria-live","polite");
    this.engineSelect.setAttribute("aria-describedby",this.engineDiagnostic.id);
    engineRow.append(engineLabel,this.engineSelect,this.engineDiagnostic);
    this.engineSelect.addEventListener("change",()=>{
      if(!this.webgpuSelected())this.conventionalEngine=this.selectedEngine();
      this.updateControls();
      if(this.webgpuSelected()){this.refreshEngineNote();return;}
      const observed=this.engineDiagnostic.querySelector(".optimal-engine-execution");
      if(!observed){this.refreshEngineNote();return;}
      this.engineDiagnostic.querySelector(".optimal-next-engine")?.remove();
      this.engineDiagnostic.prepend(this.el("small",
        `Motor selecionado para a próxima operação: ${this.webgpuSelected()?"WebGPU (experimental)":engineChoiceLabel(this.selectedEngine())}.`,
        "optimal-next-engine"));
    });
    this.refreshEngineNote();
    grid.append(engineRow);
    const commands=this.el("div",undefined,"panel-actions"); grid.append(commands);
    this.prepare=this.button(commands,"prepare","Verificar configuração",()=>void this.check(false));
    this.solve=this.button(commands,"solve","Calcular política",()=>void this.check(true),true);
    this.cancel=this.button(commands,"cancel","Cancelar",()=>void this.stop());
    this.preview=this.el("p"); this.preview.id="optimal-preview";
    this.status=this.el("p"); this.status.id="optimal-status"; this.status.setAttribute("role","status"); this.status.setAttribute("aria-atomic","true");
    this.progress=this.el("p"); this.progress.id="optimal-progress";
    this.liveHistoryView=this.el("div"); this.liveHistoryView.id="optimal-live-history";
    grid.append(this.preview,this.status,this.progress,this.liveHistoryView);
    const output=this.section("5. Resultados e simulação");
    this.resultView=this.el("div"); this.resultView.id="optimal-solve-result";
    this.gridObservation=this.el("div");output.append(this.resultView,this.gridObservation);
    this.criticView=this.el("div");this.criticView.id="optimal-critic-result";output.prepend(this.criticView);
    this.refitActor=this.button(output,"meshless-refit-actor","Treinar e refinar o ator",()=>void this.checkMeshless("train","actor"));
    this.rerun=this.button(output,"meshless-rerun","Repetir testes sem retreinar",()=>void this.checkMeshless("diagnose"));
    this.observationHelp=this.el("p");
    this.gridObservation.append(this.el("h4","Observar a política em malha fechada"),this.observationHelp);
    this.initialRows=this.el("div",undefined,"optimal-fields"); this.gridObservation.append(this.initialRows);
    const obs=this.el("div",undefined,"optimal-fields"); this.gridObservation.append(obs);
    this.horizon=this.field(obs,"horizon","Tempo máximo de observação (s)","1",true,32,"horizon");
    this.meshlessHorizon=this.field(obs,"meshless-horizon","Tempo de simulação (s, opcional)","",true,32);
    this.step=this.field(obs,"step","Subpasso de integração (s, opcional)","",true,32,"step");
    const obsActions=this.el("div",undefined,"panel-actions"); this.gridObservation.append(obsActions);
    this.rollout=this.button(obsActions,"rollout","Simular em malha fechada",()=>void this.simulate(),true);
    this.observationView=this.el("div"); this.observationView.id="optimal-rollout-result"; output.append(this.observationView);
    this.valuePanel=this.el("section");this.valuePanel.hidden=true;output.append(this.valuePanel);
    this.valuePanel.append(this.el("h4","Visualizar conjuntos de nível"));
    const valueOptions=this.el("div",undefined,"optimal-fields");this.valuePanel.append(valueOptions);
    this.valueAxisX=this.select(valueOptions,"value-axis-x","Eixo horizontal",[]);
    this.valueAxisY=this.select(valueOptions,"value-axis-y","Eixo vertical",[]);
    this.valueMode=this.select(valueOptions,"value-mode","Visualização",[["section","Seção (fixar demais estados)"],["projection","Projeção dos conjuntos de nível (mínimo)"]]);
    this.valueFixed=this.el("div",undefined,"optimal-fields");this.valuePanel.append(this.valueFixed);
    this.valueUpdate=this.button(this.valuePanel,"value-update","Atualizar gráfico",()=>void this.updateValueView());
    this.valuePlot=this.el("div");this.valuePanel.append(this.valuePlot);
    const editView=()=>{this.refreshValueFields();this.valuePlot.replaceChildren();};
    for(const control of [this.valueAxisX,this.valueAxisY,this.valueMode])control.addEventListener("change",editView);
    this.valueFixed.addEventListener("input",()=>this.valuePlot.replaceChildren());
    const workspace=this.section("Registro no Workspace");
    workspace.append(this.el("p","Use Salvar .ctrlab no cabeçalho para gravar o ensaio. Em malha, a política precisa ser recalculada ao reabrir. Sem malha (incluindo EPI), o ensaio completo guarda os especialistas/pesos e permite simular novamente sem retreinar."));
    const label=this.el("label",undefined,"optimal-toggle");
    this.configOnly=this.el("input"); this.configOnly.type="checkbox"; label.append(this.configOnly," Incluir só a configuração");
    this.recordButton=this.button(workspace,"workspace-save","Guardar ensaio na sessão",()=>this.saveRecord());
    workspace.append(label);
    opts.container.append(this.panel);
    this.unsubscribeProgress=opts.client.subscribeOptimalControlProgress?.(ev=>this.onProgress(ev))??(()=>{});
    this.unsubscribeMeshless=(opts.client as ControlLabEngineClient & {
      subscribeMeshlessProgress?: (cb:(ev:{request_id:string;progress:{kind:string;completed:number;total:number}})=>void)=>()=>void;
    }).subscribeMeshlessProgress?.(ev=>this.onMeshlessProgress(ev))??(()=>{});
    this.unsubscribeLifecycle=opts.client.subscribe(ev=>{
      if(ev.type!=="lifecycle"||ev.current!=="recovering"||!this.session)return;
      this.session=null;
      this.restartRequired=true;
      this.say("O motor foi reiniciado. A política anterior não está mais disponível; recalcule para simular.");
      this.updateControls();
    });
    this.shapeStates.addEventListener("change",()=>this.resize());
    this.shapeActions.addEventListener("change",()=>this.resize());
    this.trainingMethod.addEventListener("change",event=>{
      if (this.isEpi()) {
        this.refreshStateOptionsForMethod();
        this.refreshActionOptions();
        this.updateControls();
        void this.probeEpiDevice(false);
        this.say("EPI WebGPU (experimental) selecionado. Configure os parâmetros ou clique em Treinar EPI em WebGPU.");
        return;
      }
      this.refreshStateOptionsForMethod();
      if (!this.useWideActions()&&this.actions.length>MESHLESS_TRAINING_LIMITS.legacyMaxActions) {
        this.trainingMethod.value=this.lastWideMethod;
        event.stopPropagation();
        this.say("Reduza para até quatro ações antes de voltar ao treino legado.");
        return;
      }
      const direct=this.isDirect();
      if(this.useWideActions())this.lastWideMethod=this.isVi()?"harmonic_vi":"direct_gpi";
      this.updates.value=direct?"40":this.isVi()?"160":"64";
      if(direct)this.gn.checked=false;
      this.directBlock.value="1";
      this.refreshActionOptions();
    });
    this.costMode.addEventListener("change",()=>this.refreshHints());
    const onEdit=(event:Event):void=>{
      const target = event.target;
      if (target instanceof this.doc.defaultView!.HTMLSelectElement && event.type!=="change") return;
      if (event.type==="change" && !(target instanceof this.doc.defaultView!.HTMLSelectElement)) return;
      if (target instanceof this.doc.defaultView!.HTMLElement) target.removeAttribute("aria-invalid");
      if (target===example||target===this.configOnly||target===this.shapeStates||target===this.shapeActions||target===this.mode||target===this.engineSelect||
          (target instanceof this.doc.defaultView!.Node && (this.resultView.contains(target)||this.valuePanel.contains(target)))) return;
      if (this.isEpi() && target instanceof this.doc.defaultView!.Node && this.epiPanel.root.contains(target)) {
        // Alterações em seletor pós-treino ou entrada de partida extra não invalidam o controlador treinado.
        if (this.epiPanel.postTrainBar.contains(target)) return;
        this.preview.textContent="";
        this.refreshEpiStaleState();
        this.updateControls();
        return;
      }
      if (this.isEpi() && this.epiRecord) {
        this.refreshEpiStaleState();
        this.updateControls();
        this.refreshHints();
        return;
      }
      if (this.isMeshless() && target instanceof this.doc.defaultView!.Node && (this.batteryFields.contains(target)||target===this.localEnabled)) {
        if(this.meshlessResult) {
          this.meshlessResult={...this.meshlessResult,diagnostic:{status:"pending"}};
          this.meshlessRecord=undefined;this.drawMeshless(this.meshlessResult);
        }
        this.refreshDiagnosticActions();
        this.meshlessPrepared=undefined;this.preview.textContent="";this.updateControls();
        this.say("Bateria alterada. A política continua disponível; repita os testes.");
        return;
      }
      if ((target instanceof this.doc.defaultView!.HTMLElement) &&
          (this.initialRows.contains(target)||target===this.horizon||target===this.meshlessHorizon||target===this.step||target===this.localEnabled)) {
        this.lastObservation=undefined; this.latestTrace=undefined; this.observationView.replaceChildren();this.valuePlot.replaceChildren();
        if (this.session) this.draw(this.session.result);
      } else {
        const actorOnly=this.isVi()&&target instanceof this.doc.defaultView!.HTMLElement&&
          (this.actorLoss.panel.contains(target)||target.id.startsWith("optimal-actor-hidden-"));
        this.invalidate(actorOnly);
      }
      this.refreshHints();
    };
    this.panel.addEventListener("input",onEdit);
    this.panel.addEventListener("change",onEdit);
    this.load(samples[0].problem,samples[0].observation);
    this.exampleStatus.textContent=samples[0].description;
    this.say("Confira o orçamento ou calcule a política do integrador de exemplo.");
  }

  private el<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, cls?: string) { return element(this.doc,tag,text,cls); }
  private section(title: string): HTMLElement {
    const group=this.el("section",undefined,"optimal-section"); group.append(this.el("h3",title)); this.panel.append(group); return group;
  }
  private field(parent: HTMLElement, id: string, label: string, value: string, numeric: boolean, max: number, key?: string): HTMLInputElement {
    const wrap=this.el("div",undefined,"tool-field"); const lab=this.el("label",label); const input=this.el("input",undefined,"touch-control");
    input.id=`optimal-${id}`; lab.htmlFor=input.id; input.type="text"; input.value=value; input.maxLength=max; input.autocomplete="off";
    if(numeric) { input.inputMode="decimal"; input.dataset.decimal=""; }
    else { input.spellcheck=false; input.setAttribute("autocapitalize","off"); }
    if(key) this.diagnosticFields.set(key,input);
    wrap.append(lab,input); parent.append(wrap); return input;
  }
  private select(parent: HTMLElement,id:string,label:string,choices: [string,string][],key?:string):HTMLSelectElement {
    const wrap=this.el("div",undefined,"tool-field"); const lab=this.el("label",label); const select=this.el("select",undefined,"touch-control");
    select.id=`optimal-${id}`; lab.htmlFor=select.id;
    for(const [value,caption] of choices) { const option=this.el("option",caption); option.value=value; select.append(option); }
    if(key) this.diagnosticFields.set(key,select);
    wrap.append(lab,select); parent.append(wrap); return select;
  }
  private button(parent:HTMLElement,id:string,label:string,fn:()=>void,primary=false):HTMLButtonElement {
    const button=this.el("button",label,`touch-control btn-${primary?"primary":"secondary"}`);
    button.id=`optimal-${id}`; button.type="button"; button.addEventListener("click",fn); parent.append(button); return button;
  }

  private resize(): void {
    const olds=this.states, olda=this.actions, oldC=this.costConstant, oldW=this.costWeights, oldR=this.costMatrix;
    for(const [key,field] of this.diagnosticFields) if(!this.panel.contains(field)) this.diagnosticFields.delete(key);
    for(const slot of [this.variables,this.dynamics,this.targets,this.pointFields,this.initialRows,this.meshRows,this.structured]) slot.replaceChildren();
    const build=(kind:"state"|"action",i:number,old?:Row):Row=>{
      const label=`${kind==="state"?"Estado":"Ação"} ${i+1}`;
      const group=this.el("fieldset",undefined,"optimal-fields"); group.append(this.el("legend",label)); this.variables.append(group);
      const base=kind==="state"?`states[${i}]`:`actions[${i}]`;
      const input=(key:string,caption:string,fallback:string,numeric=false)=>this.field(group,`${kind}-${key}-${i}`,`${label}: ${caption}`,fallback,numeric,32,`${base}.${key}`);
      return {
        name:input("name","nome",old?.name.value??`${kind==="state"?"x":"u"}${i+1}`),
        unit:input("unit","unidade (opcional)",old?.unit.value??""),
        lower:input("lower","limite inferior",old?.lower.value??"-1",true),
        upper:input("upper","limite superior",old?.upper.value??"1",true),
        points:this.field(this.meshRows,`${kind}-points-${i}`,`${label}: pontos na grade`,old?.points.value??(kind==="state"?"9":"3"),true,8,
          `grid.${kind==="state"?"points":"action_points"}[${i}]`),
      };
    };
    this.localOptions.querySelectorAll(".optimal-reference-toggle").forEach(node=>node.remove());
    this.states=Array.from({length:Number(this.shapeStates.value)},(_,i)=>{
      const label=`Estado ${i+1}`;
      const reference=this.el("input");
      reference.type="checkbox";
      reference.id=`optimal-target-reference-${i}`;
      reference.checked=olds[i]?.targetReference.checked??false;
      const refLabel=this.el("label",undefined,"optimal-toggle optimal-reference-toggle");
      refLabel.append(reference,` ${label} é referência constante`);
      this.localOptions.append(refLabel);
      return {
        ...build("state",i,olds[i]),
        expression:this.field(this.dynamics,`dynamics-${i}`,`Derivada do ${label.toLowerCase()}`,olds[i]?.expression.value??"0",false,512,`dynamics[${i}]`),
        targetPoint:this.field(this.pointFields,`target-point-${i}`,`Ponto desejado · ${label}`,olds[i]?.targetPoint.value??"0",true,32,`target.point[${i}]`),
        targetReference:reference,
        targetLower:this.field(this.targets,`target-lower-${i}`,`Alvo · ${label}: inferior`,olds[i]?.targetLower.value??"0",true,32,`target.lower[${i}]`),
        targetUpper:this.field(this.targets,`target-upper-${i}`,`Alvo · ${label}: superior`,olds[i]?.targetUpper.value??"0",true,32,`target.upper[${i}]`),
        initial:this.field(this.initialRows,`initial-${i}`,`Condição inicial · ${label}`,olds[i]?.initial.value??"0",true,32,`initial_state[${i}]`),
      };
    });
    this.actions=Array.from({length:Number(this.shapeActions.value)},(_,i)=>build("action",i,olda[i]));
    this.costConstant=this.field(this.structured,"cost-constant","Constante positiva",oldC?.value??"1",true,32,"cost.constant");
    this.costWeights=this.states.map((_,i)=>this.field(this.structured,`cost-state-${i}`,`Peso do estado ${i+1} (quadrado)`,oldW[i]?.value??"0",true,32,`cost.state_weights[${i}]`));
    this.costMatrix=this.actions.map((_,i)=>this.actions.map((__,j)=>this.field(this.structured,`cost-action-${i}-${j}`,`Matriz R · linha ${i+1}, coluna ${j+1}`,oldR[i]?.[j]?.value??"0",true,32,`cost.action_matrix[${i}][${j}]`)));
    const supportsAdaptive = this.states.length <= 3;
    const supportsGridEpi = this.states.length <= 5;
    if(!supportsAdaptive&&this.gridType.value==="adaptive") this.gridType.value="uniform";
    this.gridType.options[1].disabled=!supportsAdaptive;
    if(!supportsGridEpi&&this.gridSolverMethod.value==="epi_grid") this.gridSolverMethod.value="traditional_dp";
    this.gridSolverMethod.options[1].disabled=!supportsGridEpi;
    this.invalidate(); this.refreshHints();
  }

  private load(problem:Problem,observation?:Observation,reopened=false):void {
    this.mode.value=problem.states.length>5?"meshless":"grid"; this.applyMode(false);
    this.shapeStates.value=String(problem.states.length); this.shapeActions.value=String(problem.actions.length); this.resize();
    const set=(fields: Row,value: Problem["states"][number],points:number)=>{
      fields.name.value=value.name; fields.unit.value=value.unit??""; fields.lower.value=numberText(value.lower);
      fields.upper.value=numberText(value.upper); fields.points.value=numberText(points);
    };
    const target=problem.target;
    this.targetKind.value=pointTarget(target)?"point_lqr":"box";
    this.localEnabled.checked=pointTarget(target)?target.use_local_lqr!==false:true;
    this.terminalValue.value=pointTarget(target)?target.terminal_value??"zero":"zero";
    this.states.forEach((row,i)=>{
      set(row,problem.states[i],problem.grid.points[i]);
      row.expression.value=problem.dynamics[i].replace(/(\d)\.(?=\d)/gu,"$1,"); row.targetLower.value=numberText(pointTarget(target)?target.point[i]:target.lower[i]);
      row.targetPoint.value=numberText(pointTarget(target)?target.point[i]:0);
      row.targetReference.checked=pointTarget(target)&&!!target.constant_references?.includes(problem.states[i].name);
      row.targetUpper.value=numberText(pointTarget(target)?target.point[i]:target.upper[i]); row.initial.value=numberText(observation?.initial_state[i]??0);
    });
    this.actions.forEach((row,i)=>set(row,problem.actions[i],problem.grid.action_points[i]));
    const cost=problem.cost;
    this.costMode.value=cost&&typeof cost==="object"?"quadratic":"expression";
    this.costs.value=typeof cost==="string"?cost.replace(/(\d)\.(?=\d)/gu,"$1,"):"";
    this.costConstant.value=numberText(cost&&typeof cost==="object"?cost.constant:1);
    this.costWeights.forEach((f,i)=>f.value=numberText(cost&&typeof cost==="object"?cost.state_weights[i]:0));
    this.costMatrix.forEach((row,i)=>row.forEach((f,j)=>f.value=numberText(cost&&typeof cost==="object"?cost.action_matrix[i][j]:0)));
    this.gridType.value=problem.grid.kind??"uniform";
    this.profile.value=problem.grid.profile??((this.doc.defaultView?.innerWidth??900)<700?"mobile":"desktop");
    this.dt.value=numberText(problem.dt); this.horizon.value=numberText(observation?.horizon??2);
    this.meshlessHorizon.value="";
    this.step.value=observation?.step==null?"":numberText(observation.step);
    this.revision=problem.model_revision??0;
    for(const item of settings) {
      this.settingFields.get(item.key)!.value=item.key==="max_refinements"
        ? adaptiveRefinementText(problem.options?.max_refinements,reopened&&problem.grid.kind==="adaptive")
        : numberText(problem.options?.[item.key]??item.initial);
    }
    this.refreshHints();
    this.refreshEngineNote();
    this.updateControls();
  }

  private read(): Problem {
    const get=(row:Row)=>({name:row.name.value.trim(),unit:row.unit.value.trim(),lower:numberFrom(row.lower),upper:numberFrom(row.upper)});
    const structured=this.costMode.value==="quadratic";
    const adaptive=this.gridType.value==="adaptive";
    return {
      version:"1.0",states:this.states.map(get),actions:this.actions.map(get),model_revision:this.revision,
      dynamics:this.states.map(row=>expressionToWire(row.expression.value)),
      target:this.readTarget(),
      cost:structured?{constant:numberFrom(this.costConstant),state_weights:this.costWeights.map(numberFrom),action_matrix:this.costMatrix.map(row=>row.map(numberFrom))}:expressionToWire(this.costs.value),
      dt:numberFrom(this.dt),
      grid:{kind:adaptive?"adaptive":"uniform",profile:this.profile.value==="mobile"?"mobile":"desktop",
        points:this.states.map(row=>numberFrom(row.points)),action_points:this.actions.map(row=>numberFrom(row.points))},
      options:Object.fromEntries(settings.map(({key,initial,adaptiveOnly})=>
        [key,adaptiveOnly&&!adaptive?initial:key==="max_refinements"?readAdaptiveRefinementLimit(this.settingFields.get(key)!):numberFrom(this.settingFields.get(key)!)])),
    };
  }

  private readTarget():OptimalControlTargetDto {
    if (this.targetKind.value==="point_lqr") {
      return {kind:"point_lqr",point:this.states.map(row=>numberFrom(row.targetPoint)),
        constant_references:this.states.flatMap(row=>row.targetReference.checked?[row.name.value.trim()]:[]),
        terminal_value:this.terminalValue.value==="quadratic"?"quadratic":"zero",
        use_local_lqr:this.localEnabled.checked};
    }
    return {lower:this.states.map(row=>numberFrom(row.targetLower)),upper:this.states.map(row=>numberFrom(row.targetUpper))};
  }

  private withLocalChoice(problem:Problem):Problem {
    return pointTarget(problem.target)
      ? {...problem,target:{...problem.target,use_local_lqr:this.localEnabled.checked}}
      : problem;
  }

  private refreshHints():void {
    const point=this.targetKind.value==="point_lqr";
    this.targetHelp.textContent=point
      ?"Informe as coordenadas do ponto desejado. O motor calcula o equilíbrio e testa a região local sem deslocar o ponto."
      :"Caixa fechada dentro do domínio. Uma coordenada pode ter limites iguais. No modo em malha, o alvo precisa de pelo menos um nó.";
    this.targets.hidden=point;
    this.pointFields.hidden=!point;
    this.localOptions.hidden=!point;
    if (this.isMeshless()) {
      this.architecture.render(this.states.length, this.actions.length, numberFrom(this.trainingPoints));
      this.refreshDiagnosticActions();
    }
    this.refreshDirectHelp();
    const names=[...this.states,...this.actions].map(row=>row.name.value.trim()).filter(Boolean);
    this.dynamicsPreview.textContent=`Símbolos: ${names.join("; ")||"—"}. `+
      this.states.map((row,i)=>`d(${row.name.value||`x${i+1}`})/dt = ${row.expression.value||"…"}`).join(" · ");
    this.structured.hidden=this.costMode.value!=="quadratic";
    this.free.hidden=this.costMode.value==="quadratic";
    this.costHelp.textContent=this.structured.hidden
      ? (this.costs.value.trim() ? "Expressão livre: custo finito, Lipschitz, convexo em u e estritamente positivo fora do alvo são hipóteses declaradas; amostras não as certificam.":
        "Custo vazio: ℓ = 1, problema de tempo mínimo.")
      : "ℓ = c + Σ qᵢ xᵢ² + uᵀRu. O motor verifica c > 0, qᵢ ≥ 0 e R simétrica semidefinida positiva.";
  }

  private say(message:string):void { this.status.textContent=message; }
  private current(key:Identity):boolean {
    const now=this.opts.context(); return key.project_id===now.project_id&&key.project_revision===now.project_revision;
  }
  private invalidate(keepCritic=false):void {
    if(!keepCritic)this.clearCritic();
    this.budgetHelp.hidden=true;
    this.meshlessResult=undefined;this.meshlessRecord=undefined;this.meshlessPrepared=undefined;
    if(!keepCritic)this.meshlessIdentity=undefined;
    if(!keepCritic)this.revision+=1;
    this.prepared=null; this.session=null; this.lastObservation=undefined; this.probe=undefined;
    this.preview.textContent=""; this.clearProgress(); this.resultView.replaceChildren(); this.observationView.replaceChildren();
    if(!this.busy) this.say("Configuração alterada. Verifique ou calcule novamente.");
    this.refreshEngineNote();
    this.updateControls();
  }
  private updateControls(): void {
    const epi=this.isEpi();
    const vi=this.isVi(), criticReady=vi&&!!this.refitSource;
    this.webgpuOption.hidden=!vi;this.webgpuOption.disabled=!vi;
    if(!vi&&this.engineSelect.value===WEBGPU_EXPERIMENTAL){this.engineSelect.value=this.conventionalEngine;this.refreshEngineNote();}
    const gpu=this.webgpuSelected();
    this.traditionalMeshlessFields.hidden=!this.isMeshless()||epi;
    this.epiPanel.root.hidden=!epi;
    this.engineRow.hidden=epi;
    this.diagnosticRule.parentElement!.hidden=epi;
    if(epi){
      this.diagnosticLevels.parentElement!.hidden=true;
      this.diagnosticCatalog.hidden=true;
    }
    this.refitActor.hidden=!criticReady||gpu;this.refitActor.disabled=this.busy;
    this.prepare.textContent=gpu?"Verificar perfil WebGPU":this.isGridEpi()?"Verificar sistema e malha EPI":epi?"Verificar sistema e WebGPU":vi?(criticReady?"Verificar orçamento do ator":"Verificar orçamento do crítico"):"Verificar configuração";
    this.actorLoss.panel.hidden=vi?!criticReady&&!gpu:true;
    this.architecture.setActorVisible(!vi||criticReady||gpu);
    this.criticView.hidden=!vi;
    this.solve.textContent=gpu?"Treinar crítico e ator (WebGPU)":this.isGridEpi()?"Treinar EPI em malha":epi?"Treinar EPI em WebGPU":vi?"Treinar crítico":this.isMeshless()?"Treinar e testar em malha fechada":"Calcular política";
    this.rerun.hidden=!this.isMeshless()||epi;this.rerun.disabled=this.busy||!this.meshlessResult?.weights;
    this.solve.disabled=this.busy; this.prepare.disabled=this.busy; this.cancel.disabled=!this.busy;
    this.rollout.disabled=this.busy||!(this.isMeshless()?this.meshlessResult?.weights:this.session?.token);
    this.gridObservation.hidden=epi&&this.isMeshless();
    this.horizon.parentElement!.hidden=this.isMeshless();
    this.step.parentElement!.hidden=this.isMeshless();
    this.meshlessHorizon.parentElement!.hidden=!this.isMeshless();
    this.diagnosticFields.set("horizon",this.isMeshless()?this.meshlessHorizon:this.horizon);
    this.observationHelp.textContent=this.isMeshless()
      ?"Simulação avulsa com a política treinada. Informe o tempo total de simulação ou deixe em branco para usar o prazo de chegada e a janela do último ensaio. A retenção do comando e os subpassos são os do ensaio; não altera a bateria obrigatória nem retreina."
      :"A simulação escolhe a ação gulosa no catálogo a partir do valor calculado e mantém o comando até a próxima amostra. Não resolve a HJB de novo.";
    this.refreshValuePanel();
    this.recordButton.disabled=this.busy||!(epi?!!this.epiRecord:this.isMeshless()?this.meshlessPrepared:this.prepared);
    this.panel.querySelectorAll<HTMLInputElement|HTMLSelectElement>("input, select, textarea, button[data-optimal-pending]").forEach(f=>{ f.disabled=this.busy; });
    this.gn.disabled=this.busy||this.isDirect();
    this.panel.querySelector<HTMLElement>("[data-optimal-adaptive]")!.hidden=this.gridType.value!=="adaptive";
    for (const {key,adaptiveOnly} of settings) {
      if(adaptiveOnly) this.settingFields.get(key)!.disabled=this.busy||this.gridType.value!=="adaptive";
    }
    if(epi) this.refreshEpiStaleState();
  }
  public render(active:boolean):void {
    this.panel.hidden=!active;
    if(this.session&&!this.current(this.session.identity)) {
      this.session=null; this.observationView.replaceChildren();
      this.say("O projeto mudou. Recalcule a política nesta revisão antes de simular."); this.updateControls();
    }
    if(this.meshlessIdentity&&!this.current(this.meshlessIdentity)){
      this.clearCritic();
      this.meshlessIdentity=undefined;this.meshlessPrepared=undefined;this.meshlessResult=undefined;this.meshlessRecord=undefined;
      this.resultView.replaceChildren();this.say("O projeto mudou. Reabra o ensaio nesta revisão ou treine novamente.");this.updateControls();
    }
    if(this.active&&!this.current(this.active.identity)) void this.stop();
  }
  public getRecord():RecordDto|undefined { return this.record ? structuredClone(this.record) : undefined; }
  public setRecord(record:RecordDto|undefined):void {
    this.record=record;
    if(this.busy) void this.stop();
    this.trainingMethod.value="gpi";
    if(!record){
      this.engineSelect.value="auto";this.conventionalEngine="auto";
      this.lastProvenance=undefined;
      this.refreshEngineNote();
      this.load(samples[0].problem,samples[0].observation);
      return;
    }
    this.engineSelect.value=restoreEngineSelection(record.engine_selection);this.conventionalEngine=this.selectedEngine();
    this.lastProvenance=record.engine_provenance;
    this.load(record.problem,record.observation,true);
    if(record.engine_provenance) this.renderEngineProvenance(record.engine_provenance,"Síntese salva");
    else this.refreshEngineNote();
    const terminal=terminalEvidence(this.doc,record.target_lqr);
    if(terminal)this.preview.append(terminal);
    this.exampleStatus.textContent="";
    this.say(record.result ? `Ensaio reaberto: ${describe(record.result.stop_reason)}, resíduo ${show(record.result.residual)}. Recalcule para simular.`:"Configuração reaberta. Calcule a política antes de simular.");
  }
  private webgpuSelected():boolean {return this.isVi()&&this.engineSelect.value===WEBGPU_EXPERIMENTAL;}
  private selectedEngine(): OptimalEngineChoice {
    if(this.webgpuSelected())return this.conventionalEngine;
    return serializeEngineSelection(restoreEngineSelection(this.engineSelect.value));
  }
  private refreshEngineNote(capabilities?: unknown): void {
    if(this.webgpuSelected()){
      this.engineDiagnostic.replaceChildren(this.el("strong","WebGPU (experimental) · seleção explícita"),this.el("p",webgpuScope));
      const lossPreset=this.button(this.engineDiagnostic,"gpu-loss-preset","Aplicar perda: somente gradiente determinístico",()=>{
        this.actorLoss.restore(webgpuDeterministicLoss(),this.costMode.value==="quadratic");
        this.invalidate();
      });
      lossPreset.dataset.optimalPending="";lossPreset.disabled=this.busy;
      return;
    }
    const label=engineChoiceLabel(this.selectedEngine());
    const report=this.selectedEngine()==="python"?undefined:describeEngineCapabilities(capabilities);
    const note=[describeEngineSelection(this.selectedEngine()),report??"O motor efetivo depende da operação e será informado após a execução."].join(" ");
    this.engineDiagnostic.replaceChildren(this.el("small",`Motor solicitado: ${label}. ${note}`));
  }

  private engineExecutionView(prov:OptimalEngineProvenanceDto, heading:string):HTMLElement {
    const formatted=formatExecutionProvenance(prov);
    const section=this.el("div",undefined,"optimal-engine-execution");
    section.append(this.el("p",heading),
      this.el("strong",`Motor solicitado: ${formatted.requestedLabel} · ${formatted.badge}`),
      this.el("p",formatted.detail),
      this.el("small",formatted.qualificationNote));
    if(formatted.stages.length){
      const list=this.el("ul",undefined,"optimal-engine-stages");
      for(const st of formatted.stages){
        const measured=st.elapsedSeconds===undefined?"":` · ${show(st.elapsedSeconds)} s medidos`;
        const fallback=st.fallbackDetail?` · ${st.fallbackDetail}`:"";
        list.append(this.el("li",`${st.label}: ${st.effectiveLabel}${measured} · ${st.countsSummary}${fallback}`));
      }
      section.append(list);
    }else{
      section.append(this.el("p",`Contadores agregados: ${formatted.aggregateCountsSummary}`));
    }
    return section;
  }

  private renderEngineProvenance(prov: OptimalEngineProvenanceDto | undefined, heading="Síntese em malha"): void {
    if(!prov){this.refreshEngineNote();return;}
    this.lastProvenance=prov;
    this.engineDiagnostic.replaceChildren(this.engineExecutionView(prov,heading));
    // Selection is prospective; a saved result retains its original provenance.
    if(this.webgpuSelected()||this.selectedEngine()!==prov.engine_requested){
      this.engineDiagnostic.prepend(this.el("small",
        `Motor selecionado para a próxima operação: ${this.webgpuSelected()?"WebGPU (experimental)":engineChoiceLabel(this.selectedEngine())}.`,
        "optimal-next-engine"));
    }
  }
  private saveRecord():void {
    if(this.isEpi()){this.saveEpiRecord();return;}
    if(this.isMeshless()){this.saveMeshless();return;}
    if(!this.prepared) return;
    const result=this.session?.result.workspace_snapshot;
    const prepared=this.prepared.problem;
    const problem=this.withLocalChoice(prepared);
    const engineChoice=this.selectedEngine();
    const engineField=engineChoice !== "python" ? { engine_selection: engineChoice } : {};
    this.record=this.configOnly.checked||!result
      ? {version:"1.0",problem,requires_recalculation:true,...engineField}
      : applyEngineSelection({...result,problem,...(this.lastObservation?{observation:this.lastObservation}:{})},engineChoice);
    this.say("Registro atualizado no Workspace. Para gravá-lo em arquivo, use Salvar .ctrlab no cabeçalho.");
    this.opts.onRecordChange();
  }

  private failure(error:unknown):void {
    const err=error as { code?:string; message?:string; parameters?:{field?:string}; next_step?:string };
    const field=err.parameters?.field;
    if(typeof field==="string") {
      const match=this.diagnosticFields.get(field)??([ ...this.diagnosticFields ].find(([key])=>key.startsWith(field+"[")||key.startsWith(field+"."))?.[1]);
      if(match){
        match.setAttribute("aria-invalid","true");
        queueMicrotask(()=>{
          if(match instanceof this.doc.defaultView!.HTMLElement && !this.panel.hidden) {
            const details=match.closest("details"); if(details)details.open=true;
            match.focus();
          }
        });
      }
    }
    if(err.code==="RESOURCE_LIMIT"&&this.isVi())this.showReducedEpochSuggestion();
    this.say(`${err.message??"Operação não concluída."}${err.next_step?` Próximo passo: ${err.next_step}`:""}`);
  }

  private showReducedEpochSuggestion():void {
    const current=numberFrom(this.updates);
    const half=(n:number)=>n===0?0:Math.max(1,Math.floor(n/2));
    if(this.viPhase==="critic"){
      const epochs=half(current);
      if(epochs===current)return;
      this.budgetHelp.replaceChildren(this.el("p",`Sugestão: ${epochs} épocas do crítico. Confira novamente o orçamento antes de treinar.`));
      const apply=this.button(this.budgetHelp,"apply-reduced-epochs","Aplicar orçamento menor",()=>{
        this.updates.value=numberText(epochs);
        this.invalidate();
        this.prepare.focus();
      });
      apply.dataset.optimalPending="";
      this.budgetHelp.hidden=false;
      return;
    }
    let loss:ReturnType<ActorLossPanel["read"]>;
    try { loss=this.actorLoss.read(); } catch { return; }
    const epochs=current,pretrain=half(loss.pretrain.epochs),refinement=half(loss.refinement.epochs);
    if(epochs===current&&pretrain===loss.pretrain.epochs&&refinement===loss.refinement.epochs)return;
    this.budgetHelp.replaceChildren(this.el("p",
      `Sugestão para um ensaio menor: ${epochs} épocas do crítico, ${pretrain} de pré-treino e ${refinement} de refinamento. O horizonte de ${loss.horizon} passos e os pesos ficam iguais. Confira novamente o orçamento antes de treinar.`));
    const apply=this.button(this.budgetHelp,"apply-reduced-epochs","Aplicar orçamento menor",()=>{
      this.actorLoss.restore({...loss,pretrain:{...loss.pretrain,epochs:pretrain},refinement:{...loss.refinement,epochs:refinement}},this.costMode.value==="quadratic");
      this.invalidate(true);
      this.prepare.focus();
    });
    apply.dataset.optimalPending="";
    this.budgetHelp.hidden=false;
  }

  private async execute(operation:string,payload:Record<string,unknown>,identity:Identity):Promise<RpcResponse|null> {
    const id=`optimal-${globalThis.crypto.randomUUID()}`;
    this.active={id,identity,operation};
    try {
      const response=await this.opts.client.execute({api_version:RPC_API_VERSION,request_id:id,...identity,operation,payload,
        options:{},timeout_policy:optimalTimeoutPolicy(operation,payload)},{commitOnSuccess:false});
      if(this.active?.id!==id||!this.current(identity)||this.disposed) return null;
      if(response.status==="failure"||!response.result) throw response.error??new Error("O motor não retornou um resultado válido.");
      return response;
    } finally { if(this.active?.id===id) this.active=null; }
  }
  private async check(calculate:boolean):Promise<void> {
    if(this.busy) return;
    if(this.isEpi()){await (calculate?this.trainEpi():this.prepareEpi());return;}
    if(this.webgpuSelected()){await this.checkWebgpu(calculate);return;}
    if(this.isMeshless()){await this.checkMeshless(calculate?"train":"prepare",this.isVi()?(calculate||!this.refitSource?"critic":"actor"):undefined);return;}
    let problem:Problem;
    try{ problem=this.read(); }catch(error){ this.failure(error); return; }
    const identity=this.opts.context();
    this.busy=true; this.probe=identity; this.updateControls();
    this.say(this.restartRequired?"Reconectando o motor após o cancelamento…":"Verificando configuração no motor científico…");
    try {
      await this.opts.client.init();
      if(this.probe!==identity||!this.current(identity)||this.disposed) return;
      this.restartRequired=false;
      const selection=this.selectedEngine();
      const response=await this.execute(ops.prepare,{problem,...(selection!=="python"?{engine:selection}:{})},identity); if(!response||this.probe!==identity) return;
      this.prepared=response.result as Preparation;
      this.refreshEngineNote(this.prepared.engine_capabilities);
      const { budget, cost_assurance, dynamics_is_affine_in_actions }=this.prepared;
      this.preview.textContent=`Malha inicial: ${show(budget.nodes)} nós; ${show(budget.actions)} ações conjuntas; ${show(budget.pairs)} pares nó–ação; `+
        `estêncil de ${show(budget.stencil_width)}; ${show(budget.estimated_bytes/1048576)} MiB estimados para os dados numéricos (não é medição da RAM do navegador). `+
        `${cost_assurance==="user_declared_not_certified"?"Custo livre: sem certificado global.":cost_assurance==="time_minimum"?"Tempo mínimo (ℓ = 1).":"Custo quadrático estruturado."} `+
        `${dynamics_is_affine_in_actions?"Dinâmica afim nas ações.":"Dinâmica não afim nas ações; fora desse perfil analítico."}`;
      const terminal=terminalEvidence(this.doc,this.prepared.target_lqr);
      if(terminal)this.preview.append(terminal);
      this.say("Configuração validada. A resolução do alvo e a admissibilidade das transições serão testadas pelo motor na síntese.");
      if(!calculate) return;
      this.session=null; this.lastObservation=undefined; this.resultView.replaceChildren(); this.observationView.replaceChildren();
      this.say("Calculando política no Worker…");
      const engineChoice=this.selectedEngine();
      const solved=await this.execute(ops.solve,{problem:this.prepared.problem,...(engineChoice!=="python"?{engine:engineChoice}:{})},identity);
      if(!solved||this.probe!==identity) return;
      const result=solved.result as Result;
      this.session={result,identity,token:optimalControlToken(solved)};
      this.renderEngineProvenance(result.engine_provenance);
      this.draw(result);
      const stopNotice=adaptiveStopNotice(result,Boolean(this.session?.token));
      this.say(stopNotice?`${stopNotice.heading}. ${stopNotice.retained?"Última política válida preservada. ":""}Leia os motivos abaixo antes de usar a política.`:
        result.status==="converged"?"Síntese concluída no esquema discreto.":"Síntese parcial. Leia os motivos abaixo antes de usar a política.");
      this.clearProgress();
    } catch(error){ if(this.probe===identity&&!this.disposed)this.failure(error); }
    finally{ if(this.probe===identity){ this.probe=undefined; this.busy=false; this.clearProgress(); this.updateControls(); } }
  }

  private clearProgress():void {
    this.progress.textContent=""; this.liveHistoryView.replaceChildren(); this.liveHistory=[]; this.lastProgressDraw=0;
  }
  private onProgress({request_id,progress}:ProgressEvent):void {
    if(this.active?.id!==request_id||this.active.operation!==ops.solve||!this.current(this.active.identity)) return;
    this.progress.textContent=progress.kind==="policy"
      ? `Malha ${progress.level}, iteração ${progress.iteration}: média V̄ ${show(progress.mean_value)}; resíduo ${show(progress.bellman_residual)}; saturação ${show(100*progress.saturated_fraction)}%.`
      : `Refinamento ${progress.level}: ${show(progress.nodes)} nós, ${show(progress.cells)} células; defeito amostrado ${show(progress.sampled_defect)}.`;
    if(progress.kind==="policy") {
      this.liveHistory.push(progress);
      if(this.liveHistory.length>250)this.liveHistory=this.liveHistory.filter((_,i)=>i%2===0);
      const now=performance.now();
      if(this.lastProgressDraw===0||now-this.lastProgressDraw>=500) {
        this.liveHistoryView.replaceChildren(historyChart(this.doc,this.liveHistory));
        this.lastProgressDraw=now;
      }
    }
  }
  private onMeshlessProgress({request_id,progress}:{request_id:string;progress:{kind:string;completed:number;total:number}}):void {
    if(!this.active||this.active.id!==request_id||!this.current(this.active.identity))return;
    const caption=progress.kind==="meshless_diagnose"?"Diagnóstico obrigatório em malha fechada":"Treino aproximado";
    this.progress.textContent=`${caption}: ${show(progress.completed)} de ${show(progress.total)}.`;
  }
  private isMeshless():boolean { return this.mode.value==="meshless"; }
  private isGridEpi():boolean { return !this.isMeshless()&&this.gridSolverMethod.value==="epi_grid"; }
  private isEpi():boolean { return (this.isMeshless()&&this.trainingMethod.value==="epi_webgpu")||this.isGridEpi(); }
  private lastWideMethod:"direct_gpi"|"harmonic_vi"="harmonic_vi";
  private isVi():boolean { return this.isMeshless()&&this.trainingMethod.value==="harmonic_vi"; }
  private useWideActions():boolean { return this.isDirect()||this.isVi()||this.isEpi(); }
  private isDirect():boolean { return this.isMeshless()&&this.trainingMethod.value==="direct_gpi"; }
  private refreshStateOptionsForMethod():void {
    if(!this.isMeshless()) return;
    const minStates = this.isEpi() ? 1 : 6;
    const current = Number(this.shapeStates.value) || 6;
    const clamped = Math.max(minStates, Math.min(20, current));
    this.shapeStates.replaceChildren(...Array.from({length:20 - minStates + 1},(_,i)=>{
      const v=String(i+minStates);
      const option=this.el("option",v);option.value=v;return option;
    }));
    this.shapeStates.value=String(clamped);
    if(clamped!==this.states.length) this.resize();
  }
  private refreshActionOptions():void {
    const limit=this.useWideActions()?MESHLESS_TRAINING_LIMITS.directMaxActions:MESHLESS_TRAINING_LIMITS.legacyMaxActions;
    const selected=Math.min(Number(this.shapeActions.value)||1,limit);
    this.shapeActions.replaceChildren(...Array.from({length:limit},(_,i)=>{
      const option=this.el("option",String(i+1));option.value=String(i+1);return option;
    }));
    this.shapeActions.value=String(selected);
  }
  private refreshDirectHelp():void {
    const direct=this.isDirect();
    this.directBlock.parentElement!.hidden=!direct;
    this.directHelp.hidden=!direct;

    this.actorLoss.setCost(this.costMode.value==="quadratic");
    const updates=numberFrom(this.updates);
    const block=Number(this.directBlock.value);
    const valid=Number.isInteger(updates)&&updates>0;
    this.directHelp.textContent=valid
      ? `${updates} épocas do crítico e ${2*updates} do ator, em blocos de até ${block}. Sem aquecimento ou Gauss–Newton no treino. A enumeração continua disponível para diagnóstico quando o catálogo couber no limite.`
      : "Informe o número de épocas do crítico.";
  }
  private applyMode(resize:boolean):void {
    const meshless=this.isMeshless();
    const minStates=meshless?(this.isEpi()?1:6):1;
    const maxStates=meshless?20:5;
    this.shapeStates.replaceChildren(...Array.from({length:maxStates-minStates+1},(_,i)=>{
      const option=this.el("option",String(i+minStates));option.value=option.textContent!;return option;
    }));
    this.meshFields.hidden=meshless;this.approximation.hidden=!meshless;this.gridObservation.hidden=meshless&&this.isEpi();
    this.solve.textContent=this.isEpi()?"Treinar EPI em WebGPU":meshless?"Treinar e testar em malha fechada":"Calcular política";
    if(resize){this.trainingMethod.value=meshless?"harmonic_vi":"gpi";
      if(meshless)this.updates.value="160";
      this.actorLoss.restore(undefined,this.costMode.value==="quadratic");this.directBlock.value="1";this.refreshActionOptions();this.diagnosticRule.value="actor";this.diagnosticLevels.value=String(MESHLESS_BATTERY_ACTION_LIMITS.defaultActionPoints);this.gn.checked=false;this.starts.value="";this.meshlessTemplate=undefined;this.architecture.restore();this.resize();}
    else this.refreshActionOptions();
  }
  public getMeshlessRecord():MeshlessRecord|undefined {
    return this.meshlessArchive?structuredClone(this.meshlessArchive):undefined;
  }
  public setMeshlessRecord(record:MeshlessRecord|undefined, restoreEngine=true):void {
    this.meshlessArchive=record;
    if(!record)return;
    if(this.busy)void this.stop();
    if(restoreEngine){
      this.engineSelect.value=restoreEngineSelection(record.engine_selection);
      this.conventionalEngine=this.selectedEngine();
    }
    const p=record.problem; this.meshlessTemplate=p;
    this.trainingMethod.value=p.training_method??"gpi";
    this.directBlock.value=String(p.training.block_size===5?5:1);
    this.load({...p,cost:typeof p.cost==="object"&&p.cost?{constant:p.cost.constant,state_weights:p.cost.q.map((row,i)=>row[i]),action_matrix:p.cost.r}:p.cost??undefined,
      grid:{kind:"uniform",points:p.states.map(()=>9),action_points:p.actions.map(()=>3)}});
    this.mode.value="meshless";this.applyMode(false);
    this.shapeStates.value=String(p.states.length);
    this.resize();this.revision=p.model_revision??0;
    this.profile.value=p.profile;this.gn.checked=p.use_gauss_newton;
    this.trainingPoints.value=numberText(p.training.points??3072);this.trainingSeed.value=numberText(p.training.seed);
    this.updates.value=numberText(p.training.updates);this.trainSubsteps.value=numberText(p.substeps);
    this.actorLoss.restore(p.actor_loss,this.costMode.value==="quadratic");
    if(this.useWideActions())this.lastWideMethod=this.isVi()?"harmonic_vi":"direct_gpi";
    this.refreshDirectHelp();
    this.arrival.value=numberText(p.test_battery.arrival_timeout);this.window.value=numberText(p.test_battery.post_contact_window);
    this.verifySubsteps.value=numberText(p.test_battery.substeps);this.testSeed.value=numberText(p.test_battery.seed);
    this.starts.value=p.test_battery.initial_states.map(row=>row.map(numberText).join("; ")).join("\n");
    this.diagnosticRule.value=p.test_battery.action_selection??"actor";
    this.diagnosticLevels.value=String(p.test_battery.action_points??MESHLESS_BATTERY_ACTION_LIMITS.defaultActionPoints);
    this.refreshDiagnosticActions();
    this.architecture.restore(p);
    this.architecture.render(this.states.length, this.actions.length, numberFrom(this.trainingPoints));
    this.meshlessRecord=record;this.meshlessPrepared=p;this.meshlessIdentity=this.opts.context();
    if(this.isVi()&&record.snapshot) {
      const {critic,critic_config_hash,critic_weights_hash}=record.snapshot;
      if(critic_config_hash&&critic_weights_hash) {
        this.refitSource={critic,critic_config_hash,critic_weights_hash};
        this.criticHistory=record.snapshot.history as MeshlessResult["history"];
        this.drawCritic();
      }
    }
    this.meshlessResult={problem:p,weights:record.snapshot??undefined,target_lqr:record.target_lqr,
      history:record.snapshot?.history as MeshlessResult["history"],diagnostic:record.diagnostic};
    this.drawMeshless(this.meshlessResult);
    if(restoreEngine&&record.engine_provenance)this.renderEngineProvenance(record.engine_provenance,"Execução sem malha salva");
    else this.refreshEngineNote();
    this.say(record.snapshot?"Política sem malha reaberta. É possível repetir os testes sem retreinar.":"Configuração sem malha reaberta. Treine para obter a política.");
    this.updateControls();
  }
  private readMeshless(criticOnly=false):MeshlessProblem {
    const get=(row:Row)=>({name:row.name.value.trim(),unit:row.unit.value.trim(),lower:numberFrom(row.lower),upper:numberFrom(row.upper)});
    const states=this.states.map(get),actions=this.actions.map(get);
    const target=this.readTarget();
    const previous=this.meshlessTemplate;
    const before=previous?.cost;
    const cost=this.costMode.value==="quadratic"?{constant:numberFrom(this.costConstant),q:this.costWeights.map((f,i)=>states.map((_,j)=>i===j?numberFrom(f):typeof before==="object"&&before?.q.length===states.length?before.q[i][j]:0)),r:this.costMatrix.map(row=>row.map(numberFrom)),
      state_reference:typeof before==="object"&&before?.state_reference.length===states.length?before.state_reference:states.map(()=>0),
      action_reference:typeof before==="object"&&before?.action_reference.length===actions.length?before.action_reference:actions.map(()=>0)}
      :expressionToWire(this.costs.value)||null;
    const defaultStartDomain=pointTarget(target)
      ? states.map((state,i)=>target.constant_references?.includes(state.name)?{...state,lower:target.point[i],upper:target.point[i]}:state)
      : states;
    const initial_states=this.starts.value.trim()?readBatteryStates(this.starts.value,states.length)
      :batteryDefaults(defaultStartDomain,pointTarget(target)?{lower:target.point,upper:target.point}:target);
    if(initial_states.length<2)throw new Error("Não há duas partidas padrão fora do alvo. Informe partidas admissíveis.");
    const points = numberFrom(this.trainingPoints);
    const architecture = this.architecture.read(points, states.length, actions.length, previous, criticOnly);
    return {version:"1.0",mode:"meshless",states,actions,dynamics:this.states.map(row=>expressionToWire(row.expression.value)),target,
      model_revision:this.revision,cost,dt:numberFrom(this.dt),substeps:numberFrom(this.trainSubsteps),use_gauss_newton:!this.isDirect()&&this.gn.checked,
      profile:this.profile.value==="mobile"?"mobile":"desktop",
      ...(previous?.nominal_action?.length===actions.length?{nominal_action:previous.nominal_action}:{}),
      ...architecture,
      ...(this.isDirect()?{training_method:"direct_gpi" as const}:this.isVi()?{training_method:"harmonic_vi" as const,...(!criticOnly?{actor_loss:this.actorLoss.read()}:{})}:{}),
      training:this.isDirect()
        ?directMeshlessTraining(previous?.training,points,numberFrom(this.updates),numberFrom(this.trainingSeed),this.directBlock.value==="5"?5:1)
        :this.isVi()?{...previous?.training,points,updates:numberFrom(this.updates),seed:numberFrom(this.trainingSeed),warmup:0}
          :meshlessTraining(previous?.training_method&&previous.training_method!=="gpi"?undefined:previous?.training,points,numberFrom(this.updates),numberFrom(this.trainingSeed)),
      test_battery:{...diagnosticActionSettings(this.diagnosticRule.value,this.diagnosticLevels.value,actions.length),initial_states,arrival_timeout:numberFrom(this.arrival),post_contact_window:numberFrom(this.window),
        substeps:numberFrom(this.verifySubsteps),seed:numberFrom(this.testSeed)}};
  }
  private saveMeshless():void {
    if(!this.meshlessPrepared)return;
    const record=(!this.configOnly.checked&&this.meshlessRecord)||
      {version:"1.0",problem:this.meshlessPrepared,diagnostic:{status:"pending"}};
    if(this.webgpuSelected()){
      const {engine_selection: _legacy,...withoutSelection}=record;
      this.meshlessArchive=withoutSelection;
    }else this.meshlessArchive={...record,engine_selection:this.selectedEngine()};
    this.record=undefined;this.opts.onMeshlessRecordChange?.();
    this.say("Registro sem malha atualizado. Use Salvar .ctrlab no cabeçalho para gravar.");
  }
  private refreshDiagnosticActions():void {
    const enumerate=this.diagnosticRule.value==="enumeration";
    this.diagnosticLevels.parentElement!.hidden=!enumerate;
    const count=Number(this.diagnosticLevels.value)**this.actions.length;
    this.diagnosticCatalog.hidden=!enumerate;
    this.diagnosticCatalog.textContent=count>maximumDiagnosticActions
      ? `${count} ações conjuntas excedem o máximo de ${maximumDiagnosticActions}. Escolha menos níveis por atuador ou use MLP (ator).`
      : `${count} ações conjuntas no catálogo.`;
  }
  private showMeshlessPreview(problem:MeshlessProblem,budget?:Record<string,unknown>, evidence?:Readonly<Record<string,unknown>>):void {
      // Show the exact deterministic battery used, including default values chosen above.
      const used=problem.test_battery.initial_states;
      this.preview.textContent=`Aproximação sem malha · semente do treino ${show(problem.training.seed)}, da bateria ${show(problem.test_battery.seed)} · ação: ${diagnosticActionLabel(problem.test_battery,problem.actions.length)} · ${used.length} partidas: ${used.map(row=>row.map(show).join("; ")).join(" | ")}.`;
      if(budget){
        const list=this.el("ul");
        for(const [key,val] of Object.entries(budget))if(typeof val==="number")list.append(this.el("li",`${budgetNames[key]??key}: ${show(val)}`));
        this.preview.append(list);
      }
      const terminal=terminalEvidence(this.doc,evidence);
      if(terminal)this.preview.append(terminal);
  }
  private async checkWebgpu(calculate:boolean):Promise<void>{
    if(this.busy||!this.webgpuSelected())return;
    let problem:MeshlessProblem;
    try{problem=webgpuTrainingLayout(this.readMeshless(false));}catch(error){this.failure(error);return;}
    const identity=this.opts.context();this.probe=identity;this.busy=true;this.updateControls();
    try{
      this.say("Verificando a configuração WebGPU experimental…");
      await this.opts.client.init();
      if(this.probe!==identity||!this.current(identity)||this.disposed)return;
      const pre=await this.execute(webgpuOps.prepare,{problem},identity);
      if(!pre||this.probe!==identity)return;
      const validated=pre.result as MeshlessResult;
      problem=validated.problem??problem;this.meshlessPrepared=problem;
      this.showMeshlessPreview(problem,validated.budget,validated.target_lqr);
      this.preview.append(this.el("p","Perfil admitido para o treino experimental. Disponibilidade do dispositivo só é verificada ao iniciar o treino."));
      if(!calculate){this.say("Admissão concluída. Nenhum treino executado.");return;}
      this.say("Treinando crítico e ator em WebGPU experimental…");
      const response=await this.execute(webgpuOps.train,{problem},identity);
      if(!response||this.probe!==identity)return;
      const result=response.result as MeshlessResult & {engine_effective?:string};
      if(result.engine_effective!=="webgpu"||!result.weights||!result.workspace_snapshot||!result.product_provenance)
        throw new Error("O treino WebGPU não retornou uma política e proveniência válidas.");
      this.clearCritic();this.meshlessIdentity=identity;this.meshlessPrepared=result.problem??result.workspace_snapshot.problem;
      this.meshlessRecord=result.workspace_snapshot;this.meshlessTemplate=this.meshlessPrepared;
      this.meshlessResult={...result,problem:this.meshlessPrepared};
      this.showMeshlessPreview(this.meshlessPrepared,result.budget,result.target_lqr);
      this.drawMeshless(this.meshlessResult);
      this.lastProvenance=undefined;
      this.engineDiagnostic.replaceChildren(this.webgpuExecutionView(result.product_provenance));
      this.say(`Treino WebGPU concluído. Diagnóstico: ${batteryLabels[result.diagnostic?.status??"pending"]}.`);
    }catch(error){
      if(this.probe===identity&&!this.disposed){
        this.failure(error);
        const reason=webgpuRefusalText(error);
        this.status.append(this.doc.createTextNode(` ${reason?reason+" ":""}WebGPU não foi substituído por outro motor. Se necessário, selecione Python ou Rust/WASM explicitamente.`));
      }
    }finally{if(this.probe===identity){this.probe=undefined;this.busy=false;this.clearProgress();this.updateControls();}}
  }
  private async checkMeshless(kind:keyof typeof meshlessOps,phase?:"critic"|"actor"):Promise<void> {
    if(this.busy)return;
    let problem:MeshlessProblem;
    try{problem=this.readMeshless(phase==="critic");}catch(error){this.failure(error);return;}
    const refit=phase==="actor";
    const previous=this.meshlessResult,weights=refit?this.refitSource:previous?.weights;
    if(refit&&kind!=="prepare"&&(!this.isVi()||!weights))return;
    if(phase==="critic"&&kind==="train"){
      this.clearCritic();
      this.meshlessRecord=undefined;
      this.meshlessPrepared=undefined;
      this.resultView.replaceChildren();
    }
    this.viPhase=phase;
    if(kind==="diagnose"&&!weights)return;
    this.budgetHelp.hidden=true;
    const identity=this.opts.context();this.probe=identity;this.busy=true;this.updateControls();
    if(phase==="critic"&&kind==="train")this.meshlessResult=undefined;
    else if(kind!=="prepare"){
      this.meshlessResult={...(kind==="diagnose"?previous:undefined),diagnostic:{status:"pending"}};
      this.drawMeshless(this.meshlessResult);
    }
    this.say(kind==="prepare"?"Estimando o orçamento sem malha…":phase==="critic"?"Treinando o crítico por VI harmônica…":refit?"Ajustando apenas o ator com o crítico congelado…":kind==="train"?"Treinando e executando a bateria obrigatória…":kind==="diagnose"?"Repetindo a bateria, sem retreinar…":"Estimando o orçamento sem malha…");
    try {
      await this.opts.client.init();
      if(this.probe!==identity||!this.current(identity)||this.disposed)return;
      if(kind==="train"&&!phase){
        const pre=await this.execute(meshlessOps.prepare,{problem,profile:problem.profile},identity);
        if(!pre||this.probe!==identity)return;
        const validated=pre.result as MeshlessResult;
        problem=validated.problem??problem;
        this.meshlessPrepared=problem;
        this.showMeshlessPreview(problem,validated.budget,validated.target_lqr);
      }
      const engineChoice=this.webgpuSelected()?"python":this.selectedEngine();
      const response=await this.execute(meshlessOps[kind],{problem,profile:problem.profile,...(phase?{phase}:{}),...(kind==="diagnose"||(refit&&kind==="train")?{weights}:{}),...(engineChoice!=="python"?{engine:engineChoice}:{})},identity);
      if(!response||this.probe!==identity)return;
      const result=response.result as MeshlessResult & { engine_provenance?: OptimalEngineProvenanceDto; engine_capabilities?:unknown };
      if(kind==="prepare")this.refreshEngineNote(result.engine_capabilities);
      if(kind==="prepare"&&phase){
        this.showMeshlessPreview(result.problem??problem,result.budget,result.target_lqr);
        this.say("Orçamento da etapa verificado. Nenhum treino executado.");
        return;
      }
      if(phase==="critic"){
        if(!result.critic_snapshot)throw new Error("O treino terminou sem um crítico utilizável.");
        this.refitSource=result.critic_snapshot;
        this.criticHistory=result.vi_history;
        this.meshlessIdentity=identity;
        this.showMeshlessPreview(result.problem??problem,result.budget,result.target_lqr);
        this.renderEngineProvenance(result.engine_provenance,"Treino do crítico");
        this.drawCritic();
        this.actorLoss.panel.open=true;
        this.say("Crítico pronto. Configure e treine o ator para executar a bateria em malha fechada.");
        return;
      }
      this.meshlessIdentity=identity;
      this.meshlessPrepared=result.problem??result.workspace_snapshot?.problem??problem;
      this.showMeshlessPreview(this.meshlessPrepared,result.budget,result.target_lqr);
      if(result.engine_provenance)this.renderEngineProvenance(result.engine_provenance,kind==="diagnose"?"Bateria de diagnóstico":phase==="actor"?"Treino do ator e diagnóstico":"Treino e diagnóstico");
      if(kind==="prepare"){this.say("Configuração validada; nenhum diagnóstico foi concluído.");return;}
      this.meshlessRecord=result.workspace_snapshot??(this.meshlessRecord?{...this.meshlessRecord,problem:this.meshlessPrepared,diagnostic:result.diagnostic}:undefined);
      this.meshlessResult={...previous,...result,problem:this.meshlessPrepared,weights:result.weights??(kind==="diagnose"?previous?.weights:undefined)};
      if(this.isVi()&&this.meshlessResult.weights) {
        const {critic,critic_config_hash,critic_weights_hash}=this.meshlessResult.weights;
        if(critic_config_hash&&critic_weights_hash)this.refitSource={critic,critic_config_hash,critic_weights_hash};
      }
      this.drawMeshless(this.meshlessResult);
      this.say(`Diagnóstico: ${batteryLabels[result.diagnostic?.status??"pending"]}.`);
    }catch(error){
      if(this.probe===identity&&!this.disposed){
        if(kind!=="prepare"&&phase!=="critic"){
          this.meshlessResult={...this.meshlessResult,diagnostic:{status:"incomplete"}};
          this.drawMeshless(this.meshlessResult);
        }
        this.failure(error);
      }
    }finally{if(this.probe===identity){this.probe=undefined;this.busy=false;this.viPhase=undefined;this.clearProgress();this.updateControls();}}
  }
  private clearCritic():void {
    this.refitSource=undefined;
    this.criticHistory=undefined;
    this.criticView.replaceChildren();
  }
  private drawCritic():void {
    const history=(this.criticHistory??[]).filter(row=>typeof row.epoch==="number"&&(!Object.hasOwn(row,"stage")||row.stage==="vi"));
    const output:HTMLElement[]=[this.el("h4","Crítico treinado"),this.el("p","Valor harmônico aproximado. O histórico não certifica estabilidade nem otimalidade. Antes de treinar o ator, os pesos do crítico ficam apenas nesta sessão.")];
    if(history.length) {
      const details=this.el("details");
      details.append(this.el("summary",`Histórico do crítico (${history.length} épocas)`));
      const rows=this.el("ul");
      const ordered:Record<string,string>={epoch:"Época",validation_target_change:"Variação dos alvos na validação", target_delta:"Variação dos alvos na validação",validation_unsupported:"Pontos de validação sem sucessor",train_unsupported:"Pontos de treino sem sucessor",validation_evaluations:"Avaliações de validação",stop_reason:"Parada"};
      for(const row of history){
        const cells=Object.entries(ordered).flatMap(([key,label])=>{
          const value=row[key];
          return typeof value==="number"||typeof value==="string"?[`${label}: ${typeof value==="number"?show(value):value}`]:[];
        });
        rows.append(this.el("li",cells.join(" · ")));
      }
      details.append(rows);
      output.push(details);
    }
    this.criticView.replaceChildren(...output);
  }
  private webgpuExecutionView(provenance:MeshlessProductProvenance):HTMLElement {
    const section=this.el("div",undefined,"optimal-engine-execution");
    section.append(this.el("strong","Motor efetivo do treino: WebGPU experimental"),
      this.el("p","Adaptador candidato a hardware, sem atestação física independente. Diagnóstico e simulações: Python de referência."));
    const labels={critic:{dispatches:"Despachos WebGPU do crítico",minibatches:"Minilotes do crítico"},actor:{dispatches:"Despachos WebGPU do ator",epochs:"Épocas do ator",updates:"Atualizações do ator"}} as const;
    const list=this.el("ul");
    for(const stage of ["critic","actor"] as const){
      for(const [key,label] of Object.entries(labels[stage])){
        const value=provenance.native_counters?.[stage]?.[key];
        if(typeof value==="number"&&Number.isFinite(value))list.append(this.el("li",`${label}: ${show(value)}`));
      }
    }
    if(list.childNodes.length)section.append(list);
    return section;
  }
  private drawMeshless(result:MeshlessResult):void {
    const output:HTMLElement[]=[this.el("h4","Diagnóstico obrigatório em malha fechada"),
      this.el("p",`${batteryLabels[result.diagnostic?.status??"pending"]} · Aproximação experimental, sem certificado de estabilidade.`)];
    if(result.product_provenance)output.unshift(this.webgpuExecutionView(result.product_provenance));
    const terminal=terminalEvidence(this.doc,result.target_lqr);
    if(terminal) output.push(terminal);
    if(result.diagnostic?.runs?.length){
      const runs=result.diagnostic.runs;
      const diagnosticProblem=result.problem??this.meshlessPrepared;
      if(diagnosticProblem) output.push(this.el("p",`Regra aplicada: ${diagnosticActionLabel(diagnosticProblem.test_battery,diagnosticProblem.actions.length)}.`));
      const total=diagnosticProblem?.test_battery.initial_states.length??runs.length;
      const arrived=runs.filter(r=>r.reached===true||typeof r.arrival_time==="number");
      const count=(f:(r:MeshlessResultRun)=>boolean)=>runs.filter(f).length;
      const mean=(key:string)=>{const values=arrived.map(r=>r[key]).filter((v):v is number=>typeof v==="number");return values.length?values.reduce((a,b)=>a+b,0)/values.length:null;};
      output.push(this.el("p",`Partidas com dados: ${runs.length}/${total}; chegadas: ${arrived.length}/${total}; janelas concluídas: ${count(r=>r.window_completed===true)}/${total}; permanência ininterrupta: ${count(r=>r.stayed===true||r.uninterrupted===true)}/${total}; violações: ${count(r=>["domain_exit","invalid_action","no_admissible_action","numerical_failure"].includes(r.reason))}/${total}.`),
        this.el("p",`Médias condicionadas às ${arrived.length} chegadas: tempo ${show(mean("arrival_time"))} s; custo até o contato ${show(mean("arrival_cost"))}.`));
      runs.forEach((run,i)=>{
        const details=this.el("details");details.append(this.el("summary",`Partida ${i+1}: ${runReasons[run.reason]??run.reason}`));
        const dl=this.el("dl");
        for(const [key,label] of Object.entries(runNames)){
          if(!Object.hasOwn(run,key))continue;
          const value=run[key]; if(value==null||typeof value==="number"||typeof value==="boolean")dl.append(this.el("dt",label),this.el("dd",typeof value==="boolean"?(value?"Sim":"Não"):show(value)));
        }
        details.append(diagnosticProblem&&pointTarget(diagnosticProblem.target)?contactMetrics(this.doc,run):dl);
        const problem=result.problem??this.meshlessPrepared;
        if(problem && Array.isArray(run.times)&&Array.isArray(run.states)&&Array.isArray(run.actions)&&Array.isArray(run.initial_state)){
          const trace={times:run.times as number[],states:run.states as number[][],actions:run.actions as number[][]};
          if(trace.times.length>0)details.addEventListener("toggle",()=>{
            if(details.open&&!details.querySelector(".optimal-time-charts"))
              details.append(timeCharts(this.doc,problem,trace,run.initial_state as number[]));
          });
        }
        output.push(details);
      });
    }
    if(result.history?.length){
      const flatten=(data:Record<string,unknown>,prefix=""):string[]=>Object.entries(data).flatMap(([key,value])=>{
        const label=prefix?`${prefix} · ${key}`:key;
        if(typeof value==="number"||typeof value==="string")return [`${label}: ${typeof value==="number"?show(value):value}`];
        return value&&typeof value==="object"&&!Array.isArray(value)?flatten(value as Record<string,unknown>,label):[];
      });
      const details=this.el("details");details.append(this.el("summary","Histórico de treino e sondas"));
      const list=this.el("ul");
      for(const [i,row] of result.history.entries()){
        const values=flatten(row);
        if(values.length)list.append(this.el("li",`Registro ${i+1} · ${values.join("; ")}`));
      }
      details.append(list);output.push(details);
    }
    this.resultView.replaceChildren(...output);
  }
  private async stop():Promise<void> {
    if(!this.busy)return;
    if(this.epiActive){
      this.epiActive=false;
      this.probe=undefined;
      this.say("Cancelando treinamento EPI no Worker WebGPU…");
      this.cancel.disabled=true;
      try { await this.epiClient.cancel(false); }
      catch { /* best-effort */ }
      this.busy=false;
      this.clearProgress();
      this.say("Operação EPI cancelada pelo usuário. Os buffers WebGPU foram liberados.");
      this.updateControls();
      return;
    }
    const pending=this.active; this.active=null; this.probe=undefined;
    if(pending) {
      this.prepared=null; this.session=null; this.restartRequired=true;
      this.say("Cancelando a operação no Worker…");
      this.cancel.disabled=true;
      try { await this.opts.client.cancel(pending.id,{reason:"optimal_control_user_cancel",forceTerminate:true}); }
      catch { /* A nova verificação tentará inicializar o motor. */ }
    }
    const cancelledPhase=this.viPhase;this.viPhase=undefined;
    this.busy=false; this.clearProgress();
    if(cancelledPhase==="critic"){
      this.say("Treino do crítico cancelado. Nenhum crítico novo disponível.");
      this.updateControls();return;
    }
    if(this.isMeshless()){
      this.meshlessResult={...this.meshlessResult,diagnostic:{...this.meshlessResult?.diagnostic,status:"incomplete"}};
      this.drawMeshless(this.meshlessResult);
      this.say(this.meshlessResult.weights?"Testes cancelados. Você pode repeti-los sem retreinar.":"Treino cancelado. Nenhum diagnóstico concluído.");
      this.updateControls();return;
    }
    this.say("Operação cancelada. Verifique ou recalcule a política antes de simular novamente.");
    this.updateControls();
  }
  private draw(result:Result, rollout?:Rollout):void {
    const summary=this.el("p");
    const saturated=result.history.at(-1)?.saturated_fraction;
    summary.textContent=`${result.status==="partial"?"Resultado parcial":"Resultado discreto"} · ${describe(result.policy_status)}. `+
      `${result.adaptive_status?`${describe(result.adaptive_status)}. `:""}${show(result.nodes)} nós; ${show(result.actions)} ações; `+
      `${show(result.iterations)} iterações; resíduo nodal ${show(result.residual)}; `+
      `nós saturados ${saturated==null?"—":show(100*saturated)+"%"}. `+
      `Isso não certifica otimalidade nem alcançabilidade para o sistema contínuo.`;
    const nodes:Node[]=[summary];
    const stopNotice=adaptiveStopNotice(result,Boolean(this.session?.token));
    if(stopNotice){
      const warning=this.el("p");
      warning.setAttribute("role","status");
      warning.append(this.el("strong",`${stopNotice.heading}. `),this.doc.createTextNode(stopNotice.detail));
      nodes.push(warning);
    }
    if(result.adaptive_status==="resource_limit") {
      const reason=result.adaptive_resource_reason;
      const usage=result.adaptive_resource_usage;
      const parts=usage&&typeof usage==="object"?Object.entries(usage).flatMap(([key,value])=>{
        const label=adaptiveResourceFields[key];
        if(!label||typeof value!=="number"||!Number.isFinite(value))return [];
        return [`${label}: ${key.endsWith("_bytes")?`${show(value/1048576)} MiB`:show(value)}`];
      }):[];
      if(reason||parts.length)nodes.push(this.el("p",
        `Limite de recursos${typeof reason==="string"&&adaptiveResourceNames[reason]?` (${adaptiveResourceNames[reason]})`:""}.${parts.length?` ${parts.join("; ")}. Estimativas não medem a RAM do navegador.`:""}`));
    }
    if(result.adaptive_history.length) {
      const list=this.el("ul");
      const timings=adaptiveStageTimings(result.adaptive_engine_levels);
      for(const level of result.adaptive_history){
        const measured=timings.get(level.level)?.map(stage=>`${stage.label}: ${show(stage.seconds)} s${stage.rustSeconds===undefined?"":` (avanço Rust: ${show(stage.rustSeconds)} s)`}`).join("; ");
        list.append(this.el("li",`Nível ${level.level}: ${show(level.nodes)} nós, ${show(level.cells)} células, ${show(level.elapsed_seconds)} s, defeito amostrado ${show(level.sampled_defect)}.${measured?` Tempos medidos: ${measured}.`:""}`));
      }
      nodes.push(this.el("h4","Refinamentos da malha"));
      if(result.adaptive_history_decimated&&typeof result.adaptive_history_total==="number")nodes.push(this.el("p",
        `Exibindo ${result.adaptive_history.length} de ${result.adaptive_history_total} níveis registrados.`));
      nodes.push(list);
      if(result.status==="partial"&&this.session?.token&&!stopNotice) nodes.push(this.el("p","A simulação usa a política discreta convergida na última malha disponível, mas o critério adaptativo geral não foi atendido."));
    }
    if(result.history.length) {
      if(result.history_decimated)nodes.push(this.el("p",`Exibindo ${result.history.length} de ${result.history_total} amostras do histórico.`));
      nodes.push(historyChart(this.doc,result.history));
    }
    if(result.plot) {
      const showMesh=this.resultView.querySelector<HTMLInputElement>("input[data-optimal-mesh-toggle]")?.checked??false;
      nodes.push(valueChart(this.doc,result.problem,result.plot,rollout,showMesh));
    }
    this.resultView.replaceChildren(...nodes);
  }
  private refreshValueFields():void {
    const axes=[Number(this.valueAxisX.value),Number(this.valueAxisY.value)];
    for(const [i,field] of this.valueFields.entries())field.parentElement!.hidden=this.valueMode.value==="projection"||axes.includes(i);
  }
  private refreshValuePanel():void {
    const meshless=this.isMeshless();
    const owner=meshless?this.meshlessResult?.weights:this.session?.token?this.session.result:undefined;
    const problem=meshless?this.meshlessResult?.problem:this.session?.result.problem;
    this.valuePanel.hidden=this.isEpi()||!owner||!problem||problem.states.length<2;
    if(this.valuePanel.hidden){if(this.valueOwner){this.valueOwner=undefined;this.latestTrace=undefined;this.valuePlot.replaceChildren();}return;}
    if(!problem)return;
    if(owner!==this.valueOwner){
      this.valueOwner=owner;this.latestTrace=undefined;this.valuePlot.replaceChildren();
      if(meshless && this.meshlessResult?.problem){
        const start=this.meshlessResult.problem.test_battery.initial_states[0];
        if(start?.length===this.states.length)start.forEach((v,i)=>{this.states[i].initial.value=numberText(v);});
      }
      for(const [select,index] of [[this.valueAxisX,0],[this.valueAxisY,1]] as const){
        select.replaceChildren(...problem.states.map((state,i)=>{const opt=this.el("option",state.name);opt.value=String(i);return opt;}));
        select.value=String(index);
      }
      this.valueFixed.replaceChildren();
      this.valueFields=problem.states.map((state,i)=>{
        const center="point" in problem.target?problem.target.point[i]:(problem.target.lower[i]+problem.target.upper[i])/2;
        return this.field(this.valueFixed,`value-fixed-${i}`,`Fixar ${state.name}`,numberText(center),true,32);
      });
    }
    this.refreshValueFields();this.valueUpdate.disabled=this.busy;
  }
  private async updateValueView():Promise<void>{
    if(this.busy||this.valuePanel.hidden)return;
    const meshless=this.isMeshless(),problem=meshless?this.meshlessResult?.problem:this.session?.result.problem;
    const identity=meshless?this.meshlessIdentity:this.session?.identity;
    if(!problem||!identity||!this.current(identity))return;
    const axes:[number,number]=[Number(this.valueAxisX.value),Number(this.valueAxisY.value)];
    if(axes[0]===axes[1]){this.say("Escolha dois estados distintos.");return;}
    try{
      const mode=this.valueMode.value==="projection"?"projection":"section";
      const fixed_state=this.valueFields.map((field,i)=>{
        const state=problem.states[i];
        const center="point" in problem.target?problem.target.point[i]:(problem.target.lower[i]+problem.target.upper[i])/2;
        const v=mode==="projection"||axes.includes(i)?center:numberFrom(field);
        if(!Number.isFinite(v)||v<state.lower||v>state.upper)throw new Error(`Coordenada fixa de ${state.name} fora do domínio.`);
        return v;
      });
      const proof=identity;this.probe=proof;this.busy=true;this.updateControls();this.say("Calculando visualização sem retreinar…");
      try{
        const response=await this.execute(meshless?"optimal_control.meshless_value_view":"optimal_control.value_view",
          {problem,axes,mode,fixed_state,...(meshless?{weights:this.meshlessResult!.weights}:{solution_token:this.session!.token})},identity);
        if(response&&this.probe===proof){
          const result=response.result as {plot:NonNullable<Result["plot"]>;axes:[number,number];mode:"section"|"projection";approximate:boolean;hidden_samples:number};
          this.valuePlot.replaceChildren(valueChart(this.doc,problem,result.plot,this.latestTrace,false,{axes:result.axes,mode:result.mode,fixedState:fixed_state,approximate:result.approximate,hiddenSamples:result.hidden_samples}));
          this.say("Visualização atualizada.");
        }
      }finally{if(this.probe===proof){this.probe=undefined;this.busy=false;this.updateControls();}}
    }catch(error){this.failure(error);}
  }
  private async simulateMeshless():Promise<void>{
    const result=this.meshlessResult,identity=this.meshlessIdentity;
    if(this.busy||!result?.weights||!result.problem||!identity||!this.current(identity))return;
    const problem=result.problem;let initial_state:number[],horizon:number|undefined;
    try{initial_state=this.states.map(row=>numberFrom(row.initial));horizon=readOptionalSimulationHorizon(this.meshlessHorizon);}catch(error){this.failure(error);return;}
    this.probe=identity;this.busy=true;this.updateControls();this.say("Simulando política sem malha…");
    try{
      const response=await this.execute("optimal_control.meshless_rollout",{problem,weights:result.weights,initial_state,...(horizon===undefined?{}:{horizon})},identity);
      if(!response||this.probe!==identity)return;
      const run=(response.result as {trajectory:MeshlessResultRun}).trajectory;
      this.observationView.replaceChildren(this.el("p",`Simulação avulsa: ${runReasons[run.reason]??run.reason}.`));
      if(Array.isArray(run.times)&&Array.isArray(run.states)&&Array.isArray(run.actions)){
        const trace={times:run.times as number[],states:run.states as number[][],actions:run.actions as number[][]};
        this.latestTrace=trace;this.valuePlot.replaceChildren();
        this.observationView.append(timeCharts(this.doc,problem,trace,initial_state));
      }
      if(pointTarget(problem.target))this.observationView.append(contactMetrics(this.doc,run));
      this.say("Simulação avulsa concluída.");
    }catch(error){if(this.probe===identity)this.failure(error);}
    finally{if(this.probe===identity){this.probe=undefined;this.busy=false;this.updateControls();}}
  }
  private async simulate():Promise<void> {
    if(this.isMeshless()){await this.simulateMeshless();return;}
    const session=this.session;
    if(this.busy||!session?.token||!this.current(session.identity))return;
    let observation:Observation;
    try { observation={initial_state:this.states.map(row=>numberFrom(row.initial)),horizon:numberFrom(this.horizon),
      ...(this.step.value.trim()?{step:numberFrom(this.step)}:{})}; }
    catch(error){ this.failure(error); return; }
    this.busy=true; const proof=this.opts.context(); this.probe=proof; this.updateControls();
    this.say("Simulando em malha fechada…");
    try {
      const choice=this.selectedEngine();
      const response=await this.execute(ops.rollout,{...observation,problem:this.withLocalChoice(session.result.problem),solution_token:session.token,
        ...(choice!=="python"?{engine:choice}:{})},session.identity);
      if(!response||this.probe!==proof)return;
      const result=response.result as Rollout & {engine_provenance?:OptimalEngineProvenanceDto};
      this.lastObservation=["target_reached","simulation_horizon"].includes(result.stop_reason) &&
        observation.horizon/result.step <= 100_000 ? {...observation,step:result.step} : undefined;
      const description=`${describe(result.stop_reason)}. Tempo: ${show(result.times.at(-1)??0)} s; V̄(x₀): ${show(result.initial_value)}; custo acumulado: ${show(result.accumulated_cost)}. `+
        `Integrador: ${result.method}; subpasso: ${show(result.step)} s; retenção do comando: ${show(result.hold_period)} s.`;
      const nodes:HTMLElement[]=[this.el("p",description)];
      if(result.engine_provenance)nodes.push(this.engineExecutionView(result.engine_provenance,"Simulação em malha fechada"));
      if(pointTarget(session.result.problem.target))nodes.push(contactMetrics(this.doc,result));
      if(result.detail)nodes.push(this.el("p",result.detail));
      if(result.warnings.includes("near_saturation")) nodes.push(this.el("p","Valor próximo da saturação. Valor finito não certifica chegada."));
      this.observationView.replaceChildren(...nodes,timeCharts(this.doc,session.result.problem,result,observation.initial_state));
      this.latestTrace=result;this.valuePlot.replaceChildren();this.draw(session.result,result); this.say(describe(result.stop_reason));
    }catch(error){
      if(this.probe===proof&&!this.disposed){
        const err=error as {code?:string;parameters?:{requires_recalculation?:boolean}};
        if(err.parameters?.requires_recalculation||err.code==="STALE_REVISION"||err.code==="CANCELLED"||err.code==="WORKER_RESTARTED") this.session=null;
        this.failure(error);
      }
    }
    finally{if(this.probe===proof){this.probe=undefined;this.busy=false;this.updateControls();}}
  }

  // ==================== EPI WebGPU (WP-EPI-26) ====================

  public getEpiRecord(): EpiWorkbenchRecord | undefined {
    return this.epiRecord ? structuredClone(this.epiRecord) : undefined;
  }

  public setEpiRecord(record: EpiWorkbenchRecord | undefined): void {
    this.epiRecord = record ? structuredClone(record) : undefined;
    this.epiComparison = undefined;
    if (!record) return;
    if (this.busy) void this.stop();
    const p = record.problem;
    if (record.serializedGridController && record.config.gridConfig) {
      this.mode.value = "grid";
      this.gridType.value = record.config.gridConfig.gridKind;
      this.gridSolverMethod.value = "epi_grid";
    } else {
      this.mode.value = "meshless";
      this.trainingMethod.value = "epi_webgpu";
    }
    this.applyMode(false);
    this.refreshStateOptionsForMethod();
    this.shapeStates.value = String(p.states.length);
    this.refreshActionOptions();
    this.shapeActions.value = String(p.actions.length);
    this.resize();

    this.targetKind.value = "box";
    p.states.forEach((st, i) => {
      const row = this.states[i];
      if (!row) return;
      row.name.value = st.name;
      row.unit.value = st.unit ?? "";
      row.lower.value = numberText(st.lower);
      row.upper.value = numberText(st.upper);
      row.expression.value = (p.dynamics[i] ?? "0").replace(/(\d)\.(?=\d)/gu, "$1,");
      row.targetLower.value = numberText(p.target.lower[i] ?? 0);
      row.targetUpper.value = numberText(p.target.upper[i] ?? 0);
      row.initial.value = numberText(record.initialStates[0]?.[i] ?? 0);
    });
    p.actions.forEach((ac, i) => {
      const row = this.actions[i];
      if (!row) return;
      row.name.value = ac.name;
      row.unit.value = ac.unit ?? "";
      row.lower.value = numberText(ac.lower);
      row.upper.value = numberText(ac.upper);
    });
    if (p.cost && typeof p.cost === "object") {
      this.costMode.value = "quadratic";
      this.costConstant.value = numberText(p.cost.constant);
      const qDiag = p.cost.state_weights ?? p.cost.q?.map((row, i) => row[i] ?? 0) ?? [];
      this.costWeights.forEach((f, i) => { f.value = numberText(qDiag[i] ?? 0); });
      const rMat = p.cost.action_matrix ?? p.cost.r ?? [];
      this.costMatrix.forEach((row, i) => row.forEach((f, j) => { f.value = numberText(rMat[i]?.[j] ?? 0); }));
    } else {
      this.costMode.value = "expression";
      this.costs.value = typeof p.cost === "string" ? p.cost.replace(/(\d)\.(?=\d)/gu, "$1,") : "";
    }
    this.dt.value = numberText(p.dt);
    this.arrival.value = numberText(p.dt * p.horizonSteps);
    this.starts.value = record.initialStates.map((row) => row.map(numberText).join("; ")).join("\n");

    this.epiPanel.restoreConfig(record.config, record.selectorMode);
    this.epiDeviceDiag = record.device;
    this.epiPanel.setDeviceDiagnostic(record.device);
    this.epiRecord = structuredClone(record);
    this.refreshHints();
    this.drawEpiResults(this.epiRecord);
    this.updateControls();
    this.say("Controlador EPI reaberto a partir do arquivo .ctrlab. Você pode simular, trocar o seletor ou exportar sem retreinar.");
  }

  private saveEpiRecord(): void {
    if (!this.epiRecord) return;
    this.record = undefined;
    this.meshlessArchive = undefined;
    this.opts.onEpiRecordChange?.();
    this.say("Controlador EPI registrado na sessão. Use Salvar .ctrlab no cabeçalho para gravar em arquivo.");
  }

  private async probeEpiDevice(force: boolean): Promise<EpiDeviceDiagnostic> {
    if (this.epiProbed && !force && this.epiDeviceDiag) {
      this.epiPanel.setDeviceDiagnostic(this.epiDeviceDiag);
      return this.epiDeviceDiag;
    }
    this.epiPanel.setDeviceDiagnostic(null);
    try {
      const diag = await this.epiClient.probe();
      this.epiDeviceDiag = diag;
      this.epiProbed = true;
      this.epiPanel.setDeviceDiagnostic(diag);
      return diag;
    } catch (error) {
      const fallback: EpiDeviceDiagnostic = {
        available: false,
        classification: "unavailable",
        reason: "probe_failed",
        message: error instanceof Error ? error.message : String(error),
        isSoftwareAdapter: null,
        fallbackAdapter: null,
        adapterSummary: null,
        computeProbePassed: false,
      };
      this.epiDeviceDiag = fallback;
      this.epiProbed = true;
      this.epiPanel.setDeviceDiagnostic(fallback);
      return fallback;
    }
  }

  private readEpiProblem(config: EpiTrainingConfig): EpiUserProblemInput {
    const target = this.readTarget();
    const getVar = (row: Row) => ({
      name: row.name.value.trim(),
      unit: row.unit.value.trim(),
      lower: numberFrom(row.lower),
      upper: numberFrom(row.upper),
    });
    const states = this.states.map(getVar);
    const actions = this.actions.map(getVar);
    let boxTarget: { readonly lower: number[]; readonly upper: number[] };
    if (pointTarget(target)) {
      if (!config.gridConfig) {
        throw new RangeError(
          "O método EPI experimental sem malha utiliza alvo em caixa fechada ('Caixa manual'). Altere a Forma do alvo para 'Caixa manual' para treinar em WebGPU.",
        );
      }
      boxTarget = {
        lower: states.map((s, i) => {
          const half = 0.08 * Math.max(1e-6, s.upper - s.lower);
          return Math.max(s.lower, (target.point[i] ?? 0) - half);
        }),
        upper: states.map((s, i) => {
          const half = 0.08 * Math.max(1e-6, s.upper - s.lower);
          return Math.min(s.upper, (target.point[i] ?? 0) + half);
        }),
      };
    } else {
      boxTarget = { lower: target.lower, upper: target.upper };
    }
    const dt = numberFrom(this.dt);
    const arrivalSec = numberFrom(this.arrival);
    if (!Number.isFinite(dt) || dt <= 0) throw new RangeError("Passo Δt deve ser positivo.");
    if (!Number.isFinite(arrivalSec) || arrivalSec <= 0) throw new RangeError("Prazo de chegada (s) deve ser positivo.");
    const horizonSteps = Math.max(4, Math.min(400, Math.round(arrivalSec / dt)));
    const cost =
      this.costMode.value === "quadratic"
        ? {
            constant: numberFrom(this.costConstant),
            q: this.costWeights.map((f, i) =>
              states.map((_, j) => (i === j ? numberFrom(f) : 0)),
            ),
            r: this.costMatrix.map((row) => row.map(numberFrom)),
          }
        : expressionToWire(this.costs.value) || null;
    return {
      id: `workbench_epi_${states.length}x${actions.length}`,
      label: `Bancada EPI (${states.length} estados, ${actions.length} ações)`,
      states,
      actions,
      dynamics: this.states.map((row) => expressionToWire(row.expression.value)),
      target: boxTarget,
      cost,
      dt,
      horizonSteps,
      substeps: config.substeps,
      staySteps: config.staySteps,
    };
  }

  private readEpiInitialStates(problem: EpiUserProblemInput, customSingleText?: string): number[][] {
    const d = problem.states.length;
    if (customSingleText && customSingleText.trim().length > 0) {
      const parts = customSingleText
        .trim()
        .split(";")
        .map((s) => Number(s.trim().replace(",", ".")));
      if (parts.length !== d || parts.some((v) => !Number.isFinite(v))) {
        throw new RangeError(
          `Condição inicial extra deve ter exatamente ${d} números separados por ponto e vírgula.`,
        );
      }
      return [parts];
    }
    if (this.starts.value.trim().length > 0) {
      const lines = this.starts.value
        .split(/\r?\n/u)
        .map((line) => line.trim())
        .filter(Boolean);
      const parsed = lines.map((line, idx) => {
        const vals = line.split(";").map((s) => Number(s.trim().replace(",", ".")));
        if (vals.length !== d || vals.some((v) => !Number.isFinite(v))) {
          throw new RangeError(`Partida ${idx + 1} deve ter ${d} coordenadas numéricas separadas por ';'.`);
        }
        return vals;
      });
      if (parsed.length > 0) return parsed;
    }
    const defaults = batteryDefaults(
      problem.states.map((s) => ({ ...s, unit: s.unit ?? "" })),
      { lower: [...problem.target.lower], upper: [...problem.target.upper] },
    );
    if (defaults.length === 0) {
      throw new RangeError("Informe ao menos uma condição inicial fora da caixa-alvo.");
    }
    return defaults;
  }

  private refreshEpiStaleState(): void {
    if (!this.epiRecord) {
      this.epiPanel.setTrainedState({
        hasController: false,
        activeSelector: "fixed",
        stale: false,
        staleReason: null,
        busy: this.busy,
      });
      return;
    }
    let currentProblem: EpiUserProblemInput | null = null;
    try {
      currentProblem = this.readEpiProblem(this.epiPanel.readConfig());
    } catch {
      currentProblem = null;
    }
    const check = currentProblem
      ? isEpiRecordStale(this.epiRecord, currentProblem)
      : {
          stale: true,
          reason:
            "A configuração atual do problema está incompleta ou incompatível com o controlador EPI salvo. Corrija os campos ou retreine o EPI.",
        };
    this.epiPanel.setTrainedState({
      hasController: true,
      activeSelector: this.epiRecord.selectorMode,
      stale: check.stale,
      staleReason: check.reason,
      busy: this.busy,
    });
  }

  private async prepareEpi(): Promise<void> {
    if (this.busy) return;
    let config: EpiTrainingConfig;
    let problem: EpiUserProblemInput;
    try {
      config = this.epiPanel.readConfig();
      problem = this.readEpiProblem(config);
      this.readEpiInitialStates(problem);
    } catch (error) {
      this.failure(error);
      return;
    }
    this.busy = true;
    this.epiActive = true;
    this.updateControls();
    this.say("Compilando dinâmica (AST → WGSL) e verificando dispositivo WebGPU…");
    try {
      const [est, diag] = await Promise.all([
        this.epiClient.prepare(problem, config),
        this.probeEpiDevice(true),
      ]);
      if (!this.epiActive || this.disposed) return;
      this.preview.textContent =
        `EPI WebGPU · ${est.d} estados, ${est.m} ações · base ${config.basisType.toUpperCase()} (B=${est.basisDim}) · ` +
        `${est.wgslExprCount} expressões AST→WGSL · ${this.epiPanel.formatMemoryHint(est.estimatedBytes, est.maxMemoryBytes)} · ` +
        `custo não negativo verificado: ${est.nonNegativeStageCostVerified ? "sim (poda exata habilitada)" : "não (poda conservadora desativada)"}.`;
      if (!est.withinMemoryBudget) {
        this.say("Alocação estimada excede o orçamento de memória configurado. Ajuste P, H, N ou o limite de memória.");
      } else if (!diag.available) {
        this.say(diag.message);
      } else {
        this.say("Sistema compilado para WGSL e WebGPU pronto. Clique em Treinar EPI em WebGPU para iniciar.");
      }
    } catch (error) {
      if (this.epiActive && !this.disposed) this.failure(error);
    } finally {
      this.epiActive = false;
      this.busy = false;
      this.updateControls();
    }
  }

  private readEpiTrainingConfig(): EpiTrainingConfig {
    const base = this.epiPanel.readConfig();
    if (!this.isGridEpi()) return base;
    const gridKind = this.gridType.value === "adaptive" ? "adaptive" : "uniform";
    const nodesPerAxis = this.states.map((row) => Math.max(3, Math.round(numberFrom(row.points))));
    const tolField = this.settingFields.get("adaptive_tolerance");
    const refField = this.settingFields.get("max_refinements");
    const adaptiveTolerance = tolField ? numberFrom(tolField) : 0.02;
    const maxRefinements = refField ? (readAdaptiveRefinementLimit(refField) ?? 2) : 2;
    return {
      ...base,
      evaluationMode: "fitted_bellman",
      gridConfig: {
        gridKind,
        nodesPerAxis,
        adaptiveTolerance: Number.isFinite(adaptiveTolerance) && adaptiveTolerance > 0 ? adaptiveTolerance : 0.02,
        maxRefinements,
      },
    };
  }

  private async trainEpi(): Promise<void> {
    if (this.busy) return;
    let config: EpiTrainingConfig;
    let problem: EpiUserProblemInput;
    let initialStates: number[][];
    try {
      config = this.readEpiTrainingConfig();
      problem = this.readEpiProblem(config);
      initialStates = this.readEpiInitialStates(problem);
    } catch (error) {
      this.failure(error);
      return;
    }

    this.busy = true;
    this.epiActive = true;
    this.epiLiveHistory = [];
    this.epiComparison = undefined;
    this.clearProgress();
    this.resultView.replaceChildren();
    this.observationView.replaceChildren();
    this.updateControls();
    this.say(
      config.gridConfig
        ? `Iniciando treinamento EPI em malha ${config.gridConfig.gridKind === "adaptive" ? "adaptativa" : "uniforme"} (Bellman 1 passo)…`
        : "Iniciando treinamento EPI em Worker WebGPU…",
    );

    try {
      const bundle = await this.epiClient.train(
        { problem, config, initialStates, captureResearch: false },
        (prog: EpiProgressNotification) => {
          if (!this.epiActive || this.disposed) return;
          this.progress.textContent = prog.message;
          if (prog.stage === "training" && prog.generation > 0) {
            this.epiLiveHistory.push({
              gen: prog.generation,
              bestMeanV: prog.championHarmonicCost,
              champMeanV: prog.championHarmonicCost,
              champMeanPhys: prog.championPhysicalCost,
              champArrival: prog.championArrivalRate,
              accepted: prog.accepted,
            });
            const now = performance.now();
            if (this.lastProgressDraw === 0 || now - this.lastProgressDraw >= 300) {
              this.liveHistoryView.replaceChildren(epiCostEvolutionChart(this.doc, this.epiLiveHistory));
              this.lastProgressDraw = now;
            }
          }
        },
      );
      if (!this.epiActive || this.disposed) return;

      this.epiDeviceDiag = bundle.device;
      this.epiProbed = true;
      this.epiPanel.setDeviceDiagnostic(bundle.device);

      const newRecord: EpiWorkbenchRecord = {
        schema: EPI_WORKBENCH_RECORD_SCHEMA,
        experimental: true,
        production_enabled: false,
        savedAt: new Date().toISOString(),
        problem,
        problemSpecHash: bundle.problemSpecHash,
        config,
        selectorMode: config.selectorMode,
        initialStates,
        serializedArchive: bundle.serializedArchive,
        ...(bundle.serializedBellmanArchive
          ? { serializedBellmanArchive: bundle.serializedBellmanArchive }
          : {}),
        ...(bundle.serializedGridController
          ? { serializedGridController: bundle.serializedGridController }
          : {}),
        criticsW: bundle.criticsW,
        trainingSummary: bundle.trainingSummary,
        lastSimulation: bundle.simulation,
        device: bundle.device,
      };
      this.epiRecord = newRecord;
      this.opts.onEpiRecordChange?.();
      this.drawEpiResults(newRecord);
      const gridInfo = bundle.trainingSummary.gridSummary
        ? ` · malha ${bundle.trainingSummary.gridSummary.gridKind === "adaptive" ? "adaptativa" : "uniforme"} (${bundle.trainingSummary.gridSummary.totalNodes} nós)`
        : "";
      this.say(
        `Treinamento EPI concluído em ${show(bundle.trainingSummary.elapsedMs / 1000)} s${gridInfo} · ` +
        `${bundle.trainingSummary.actorCount} especialista(s), ${bundle.trainingSummary.acceptedGenerations} melhoria(s) aceita(s). ` +
        `Chegadas: ${bundle.simulation.arrivedCount}/${bundle.simulation.totalOrigins}.`,
      );
    } catch (error) {
      if (this.epiActive && !this.disposed) this.failure(error);
    } finally {
      this.epiActive = false;
      this.busy = false;
      this.clearProgress();
      this.updateControls();
    }
  }

  private async resimulateEpi(mode: EpiWorkbenchSelectorMode, customStartText: string): Promise<void> {
    if (this.busy || !this.epiRecord) return;
    let config: EpiTrainingConfig;
    let initialStates: number[][];
    try {
      config = { ...this.readEpiTrainingConfig(), selectorMode: mode };
      const problem = this.readEpiProblem(config);
      const stale = isEpiRecordStale(this.epiRecord, problem);
      if (stale.stale) {
        throw new RangeError(stale.reason ?? "Definição alterada após o treinamento.");
      }
      initialStates = this.readEpiInitialStates(problem, customStartText);
    } catch (error) {
      this.failure(error);
      return;
    }

    this.busy = true;
    this.epiActive = true;
    this.updateControls();
    this.say(`Simulando controlador EPI com seletor "${describeEpiSelector(mode).shortLabel}" sem retreinar…`);
    try {
      const simulation = await this.epiClient.simulate({
        serializedArchive: this.epiRecord.serializedArchive,
        ...(this.epiRecord.serializedBellmanArchive
          ? { serializedBellmanArchive: this.epiRecord.serializedBellmanArchive }
          : {}),
        ...(this.epiRecord.serializedGridController
          ? { serializedGridController: this.epiRecord.serializedGridController }
          : {}),
        criticsW: this.epiRecord.criticsW,
        config,
        selectorMode: mode,
        initialStates,
      });
      if (!this.epiActive || this.disposed) return;
      this.epiRecord = {
        ...this.epiRecord,
        selectorMode: mode,
        config,
        initialStates,
        lastSimulation: simulation,
        savedAt: new Date().toISOString(),
      };
      this.opts.onEpiRecordChange?.();
      this.drawEpiResults(this.epiRecord, this.epiComparison);
      this.say(
        `Simulação EPI concluída (${describeEpiSelector(mode).shortLabel}) em ${show(simulation.elapsedMs)} ms · ` +
        `chegadas: ${simulation.arrivedCount}/${simulation.totalOrigins}.`,
      );
    } catch (error) {
      if (this.epiActive && !this.disposed) this.failure(error);
    } finally {
      this.epiActive = false;
      this.busy = false;
      this.updateControls();
    }
  }

  private async compareEpiSelectors(): Promise<void> {
    if (this.busy || !this.epiRecord) return;
    let config: EpiTrainingConfig;
    let initialStates: number[][];
    try {
      config = this.epiPanel.readConfig();
      const problem = this.readEpiProblem(config);
      const stale = isEpiRecordStale(this.epiRecord, problem);
      if (stale.stale) {
        throw new RangeError(stale.reason ?? "Definição alterada após o treinamento.");
      }
      initialStates = this.readEpiInitialStates(problem);
    } catch (error) {
      this.failure(error);
      return;
    }

    this.busy = true;
    this.epiActive = true;
    this.updateControls();
    this.say("Comparando seletores EPI sobre o mesmo arquivo de especialistas (sem retreinar)…");
    try {
      const modesToCompare: EpiWorkbenchSelectorMode[] = this.epiRecord.serializedBellmanArchive
        ? ["champ", "value_switch", "bellman_switch", "regional_bellman_switch", "fixed", "switch_opt"]
        : ["champ", "fixed", "memory", "switch_opt", "switch_screen"];
      const comparison = await this.epiClient.compareSelectors({
        serializedArchive: this.epiRecord.serializedArchive,
        ...(this.epiRecord.serializedBellmanArchive
          ? { serializedBellmanArchive: this.epiRecord.serializedBellmanArchive }
          : {}),
        criticsW: this.epiRecord.criticsW,
        config,
        modes: modesToCompare,
        initialStates,
      });
      if (!this.epiActive || this.disposed) return;
      this.epiComparison = comparison;
      this.drawEpiResults(this.epiRecord, comparison);
      this.say(`Comparação dos ${modesToCompare.length} seletores concluída em ${show(comparison.elapsedMs)} ms sem retreinamento.`);
    } catch (error) {
      if (this.epiActive && !this.disposed) this.failure(error);
    } finally {
      this.epiActive = false;
      this.busy = false;
      this.updateControls();
    }
  }

  private async exportEpiScientific(format: "v1_json" | "v2_zip"): Promise<void> {
    if (this.busy || !this.epiRecord) return;
    this.busy = true;
    this.epiActive = true;
    this.updateControls();
    this.say(format === "v2_zip" ? "Gerando pacote científico completo (ZIP v2)…" : "Gerando exportação científica (JSON v1)…");
    try {
      const exported = await this.epiClient.exportScientific({
        format,
        serializedArchive: this.epiRecord.serializedArchive,
        criticsW: this.epiRecord.criticsW,
        config: this.epiRecord.config,
        initialStates: this.epiRecord.initialStates,
        trainingSummary: this.epiRecord.trainingSummary,
        device: this.epiRecord.device,
      });
      if (!this.epiActive || this.disposed) return;
      const win = this.doc.defaultView;
      if (win && typeof Blob === "function" && typeof URL.createObjectURL === "function") {
        const bytesCopy = new Uint8Array(exported.bytes.byteLength);
        bytesCopy.set(exported.bytes);
        const blob = new Blob([bytesCopy], { type: exported.mediaType });
        const url = URL.createObjectURL(blob);
        const a = this.el("a");
        a.href = url;
        a.download = exported.filename;
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
      this.say(`Arquivo ${exported.filename} gerado (${show(exported.bytes.byteLength / 1024)} KiB · SHA-256 ${exported.sha256.slice(0, 12)}…).`);
    } catch (error) {
      if (this.epiActive && !this.disposed) this.failure(error);
    } finally {
      this.epiActive = false;
      this.busy = false;
      this.updateControls();
    }
  }

  private drawEpiResults(
    record: EpiWorkbenchRecord,
    comparison?: EpiSelectorComparisonResult,
  ): void {
    const s = record.trainingSummary;
    const sim: EpiSimulationSummary | undefined = record.lastSimulation;
    const output: HTMLElement[] = [];

    output.push(this.el("h4", "Resultados do EPI WebGPU (experimental)"));

    // Resumo conciso do treinamento
    const summaryGrid = this.el("dl", undefined, "epi-summary-dl");
    const addMetric = (term: string, val: string) => {
      summaryGrid.append(this.el("dt", term), this.el("dd", val));
    };
    addMetric("Custo físico da campeã (validação)", show(s.champMeanPhys));
    addMetric("Melhorias aceitas", `${s.acceptedGenerations} / ${s.G} gerações`);
    addMetric("Especialistas no arquivo", `${s.actorCount} (em ${s.regionCount} regiões)`);
    addMetric("Tempo de treinamento GPU", `${show(s.elapsedMs / 1000)} s`);
    addMetric("Memória GPU estimada", `${show(s.estimatedBytes / 1048576)} MiB (estimativa)`);
    addMetric("Dispositivo WebGPU", record.device.classification === "physical" ? "GPU física" : record.device.classification === "software_emulated" ? "Emulado (software)" : record.device.classification);
    output.push(summaryGrid);

    // Gráfico de evolução do custo da campeã
    output.push(epiCostEvolutionChart(this.doc, s.history));

    // Comparação de seletores (se já executada)
    if (comparison) {
      output.push(epiSelectorComparisonChart(this.doc, comparison));
    }

    // Resultados em malha fechada do seletor ativo
    if (sim) {
      const selMeta = describeEpiSelector(sim.mode);
      output.push(
        this.el("h4", `Malha fechada · Seletor: ${selMeta.shortLabel}`),
        this.el(
          "p",
          `Partidas: ${sim.totalOrigins} · Chegadas: ${sim.arrivedCount}/${sim.totalOrigins} · ` +
            `Permanência estrita: ${sim.stayStrictCount}/${sim.totalOrigins} · ` +
            `Permanência tolerada: ${sim.stayToleratedCount}/${sim.totalOrigins} · ` +
            `Violações: ${sim.violationCount}/${sim.totalOrigins} · ` +
            `Custo médio (condicionado às chegadas): ${sim.meanCostArrived !== null ? show(sim.meanCostArrived) : "—"} · ` +
            `Tempo de simulação: ${show(sim.elapsedMs)} ms.`,
        ),
      );

      const chartProblem = {
        states: record.problem.states.map((st) => ({ ...st, unit: st.unit ?? "" })),
        actions: record.problem.actions.map((ac) => ({ ...ac, unit: ac.unit ?? "" })),
        target: { lower: [...record.problem.target.lower], upper: [...record.problem.target.upper] },
      };

      sim.runs.forEach((run: EpiNormalizedRun, idx: number) => {
        const details = this.el("details");
        if (idx === 0) details.open = true;
        const stayLabel =
          run.stayStrict === true
            ? "permanência estrita"
            : run.stayTolerated === true
              ? "permanência tolerada"
              : run.arrived
                ? "chegada simples"
                : run.outcomeClass;
        details.append(
          this.el(
            "summary",
            `Partida ${idx + 1}: ${run.arrived ? "Chegou" : run.status} (${stayLabel}) · ` +
              `J=${run.cost !== null ? show(run.cost) : "—"} · ${run.steps} passos · ${run.switches} chaveamento(s)`,
          ),
        );
        const info = this.el("p",
          `Condição inicial: [${run.initialState.map(show).join("; ")}] · ` +
          `Classe: ${run.outcomeClass} · ` +
          `Troca inicial: ${run.initialChanged ? "Sim" : "Não"} · ` +
          `Chaveamentos: ${run.switches} · ` +
          `Violações: ${run.violatedConstraints.length > 0 ? run.violatedConstraints.join(", ") : "Nenhuma"}.` +
          ` (A verificação em horizonte finito não garante invariância assintótica.)`,
        );
        details.append(info);
        details.append(epiActiveSpecialistChart(this.doc, run, s.actorIds, record.problem.dt));
        if (run.times.length > 0 && run.states.length > 0) {
          details.append(
            timeCharts(
              this.doc,
              chartProblem,
              {
                times: [...run.times],
                states: run.states.map((row) => [...row]),
                actions: run.actions.map((row) => [...row]),
              },
              [...run.initialState],
            ),
          );
        }
        output.push(details);
      });
    }

    // Painel recolhível de métricas científicas de baixo nível (sem sobrecarregar a interface principal)
    const sciDetails = this.el("details", undefined, "epi-scientific-drawer");
    sciDetails.append(this.el("summary", "Métricas científicas detalhadas do arquivo e dos seletores"));
    const sciList = this.el("ul");
    sciList.append(
      this.el("li", `Kernel: ${s.kernelVersion} · Representação: ${s.basisType.toUpperCase()} (H=${s.H}, B=${s.B}, P=${s.P}, N=${s.N}, K=${s.K}, G=${s.G})`),
      this.el("li", `Especialistas ativos (${s.actorCount}): ${s.actorIds.join(", ")} · Líderes regionais (${s.regionCount} regiões): [${s.regionLeaders.join(", ")}]`),
      this.el("li", `Candidatos rejeitados globalmente preservados para análise: ${s.rejectedCandidateCount}`),
      this.el("li", `Tempos separados: treino ${show(s.elapsedMs)} ms · construção do arquivo ${show(s.archiveBuildMs)} ms · ajuste dos críticos FP32 ${show(s.criticFitMs)} ms`),
      this.el("li", `Custo não negativo verificado para poda antecipada exata: ${s.nonNegativeStageCostVerified ? "Sim" : "Não"}`),
    );
    if (sim) {
      sciList.append(
        this.el("li", `Esforço de integração (${sim.mode}): ${sim.totalPeriodsIntegrated} períodos integrados · ${sim.totalPeriodsSaved} economizados por reutilização`),
        this.el("li", `Trocas iniciais: ${sim.totalInitialChanges} · Chaveamentos posteriores: ${sim.totalSwitches}`),
      );
    }
    sciDetails.append(sciList);
    output.push(sciDetails);

    this.resultView.replaceChildren(...output);
  }

  public dispose():void {
    this.disposed=true;
    this.unsubscribeProgress();
    this.unsubscribeMeshless();
    this.unsubscribeLifecycle();
    if(this.active||this.epiActive) void this.stop();
    if(this.ownsEpiClient) this.epiClient.dispose();
  }
}
