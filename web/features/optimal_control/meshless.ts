import { parseDecimalInput } from "../../app/decimal_input.ts";
import { MESHLESS_BATTERY_ACTION_LIMITS, type MeshlessBatteryActionSelectionDto, type MeshlessCriticRefitDto, type MeshlessTrainingMethodDto, type MeshlessNetworkArchitectureDto, type OptimalControlTargetDto, type OptimalControlProblemDto, type OptimalEngineSelectionDto, type OptimalEngineProvenanceDto } from "../../bridge/protocol/optimal_control.ts";

export const meshlessOps={prepare:"optimal_control.meshless_prepare",train:"optimal_control.meshless_train",diagnose:"optimal_control.meshless_diagnose"} as const;
export type Battery=MeshlessBatteryActionSelectionDto & {initial_states:number[][]; arrival_timeout:number; post_contact_window:number; substeps:number; seed:number};
export type Training={points?:number; validation_points?:number; updates:number; warmup?:number; block_size?:number; batch_size?:number; seed:number};
type Problem = OptimalControlProblemDto<OptimalControlTargetDto>;
import type { ActorLoss } from "./actor_loss.ts";
export type MeshlessProblem=Omit<MeshlessTrainingMethodDto,"actor_loss"> & MeshlessNetworkArchitectureDto & Pick<Problem,"states"|"actions"|"dynamics"|"target"|"dt"|"model_revision">&{
  version:"1.0";mode:"meshless"; use_gauss_newton:boolean; profile:"desktop"|"mobile";substeps:number;
  actor_loss?:ActorLoss;
  nominal_action?:number[];
  training:Training;test_battery:Battery;
  cost?:string|null|{constant:number;q:number[][];r:number[][];state_reference:number[];action_reference:number[]};
};
export type MeshlessRun=Record<string,unknown>&{reason:string};
export type MeshlessDiagnostic={status:"pending"|"incomplete"|"completed_with_issues"|"completed_without_issues";battery_hash?:string;runs?:MeshlessRun[]};
export type MeshlessSnapshot={synthesis_hash:string;weights_hash:string;critic_config_hash?:string;critic_weights_hash?:string;actor:unknown;critic:unknown;history:unknown[]};
export type MeshlessRecord={version:"1.0";problem:MeshlessProblem;snapshot?:MeshlessSnapshot|null;diagnostic?:MeshlessDiagnostic;target_lqr?:Readonly<Record<string,unknown>>;
  engine_selection?:OptimalEngineSelectionDto;engine_provenance?:OptimalEngineProvenanceDto};
export type MeshlessProductProvenance={adapter?:string;native_counters?:Record<string,Record<string,number>>};
export type MeshlessResult={product_provenance?:MeshlessProductProvenance;critic_snapshot?:MeshlessCriticRefitDto;vi_history?:Record<string,unknown>[];problem?:MeshlessProblem;config_hash?:string;budget?:Record<string,unknown>;target_lqr?:Readonly<Record<string,unknown>>;weights?:MeshlessSnapshot;weights_hash?:string;
  diagnostic?:MeshlessDiagnostic;workspace_snapshot?:MeshlessRecord;history?:Record<string,unknown>[]};
export const batteryLabels:Record<MeshlessDiagnostic["status"],string>={
  pending:"Pendente",incomplete:"Incompleto",completed_with_issues:"Concluído com ocorrências",completed_without_issues:"Concluído sem ocorrências",
};
export function readBatteryStates(raw:string,n:number):number[][] {
  const rows=raw.trim().split(/\r?\n/u).map(line=>line.split(";").map(s=>s.trim()?parseDecimalInput(s):NaN));
  if(rows.length<2||rows.length>32||rows.some(line=>line.length!==n||line.some(x=>!Number.isFinite(x))))
    throw new Error(`Partidas: informe 2 a 32 linhas, com ${n} números separados por ponto e vírgula em cada linha.`);
  return rows;
}
export function batteryDefaults(states:Problem["states"],target:Extract<Problem["target"],{ lower: number[] }>):number[][] {
  const middle=states.map((s,i)=>s.lower===s.upper?s.lower:(target.lower[i]+target.upper[i])/2);
  for(const f of [0.35,0.65]) for(let i=0;i<states.length;i++){
    const low=target.lower[i]-states[i].lower,high=states[i].upper-target.upper[i];
    if(Math.max(low,high)<=0)continue;
    const near=middle.slice(),far=middle.slice();
    near[i]=low>=high?target.lower[i]-f*low:target.upper[i]+f*high;
    far[i]=low>=high?states[i].lower:states[i].upper;
    if(near[i]!==far[i])return [near,far];
  }
  return [];
}

/** Passive gallery data. No training or certificate is run to construct the example. */
export function meshlessExample(profile:MeshlessProblem["profile"]):MeshlessRecord {
  const states=Array.from({length:6},(_,i)=>({name:`x${i+1}`,unit:"",lower:-1,upper:1}));
  const target={lower:states.map(()=>-0.15),upper:states.map(()=>0.15)};
  return {version:"1.0",problem:{version:"1.0",mode:"meshless",states,
    actions:[{name:"u",unit:"",lower:-0.5,upper:0.5}],
    dynamics:states.map(({name},i)=>i===0?`-${name} + u`:`-${name}`),target,dt:0.125,substeps:1,
    use_gauss_newton:false, profile, model_revision:0,
    training:{points:3072,updates:64,seed:0},test_battery:{arrival_timeout:3,post_contact_window:1,substeps:4,seed:1,
      initial_states:[[0.25,0.20,0,0,0,0],[0.70,0,-0.4,0,0.3,0]]}},diagnostic:{status:"pending"}};
}

/** Six thermal zones in a ring. Only zones 1 and 4 can be heated/cooled directly. */
export function meshlessThermalExample(profile: MeshlessProblem["profile"]): MeshlessRecord {
  const states = Array.from({ length: 6 }, (_, i) => ({
    name: `x${i + 1}`, unit: "", lower: -1, upper: 1,
  }));
  const conductance = [0.85, 1.1, 0.92, 0.72, 1.2, 1];
  const leakage = [0.20, 0.16, 0.24, 0.14, 0.22, 0.18];
  const dynamics = states.map(({ name }, i) => {
    const previous = (i + 5) % 6;
    const left = `(${states[previous].name}-${name})`;
    const right = `(${states[(i + 1) % 6].name}-${name})`;
    const actuator = i === 0 ? "+1.6*u1" : i === 3 ? "+1.6*u2" : "";
    return `${conductance[previous]}*${left}+${conductance[i]}*${right}+0.16*(${left}^3+${right}^3)-${leakage[i]}*${name}${actuator}`;
  });
  return {
    version: "1.0",
    problem: {
      version: "1.0", mode: "meshless", states,
      actions: ["u1", "u2"].map(name => ({ name, unit: "", lower: -1, upper: 1 })),
      dynamics,
      target: { lower: states.map(() => -0.18), upper: states.map(() => 0.18) },
      dt: 0.2, substeps: 1, use_gauss_newton: false, profile, model_revision: 0,
      training: { points: 3072, validation_points: 512, updates: 64, seed: 0 },
      test_battery: {
        arrival_timeout: 3.6, post_contact_window: 1, substeps: 4, seed: 1,
        initial_states: [
          [0.10, 0.65, 0.55, 0.08, 0.45, 0.60],
          [-0.10, -0.55, -0.62, -0.05, -0.65, -0.45],
          [0.45, 0.55, 0.28, -0.23, -0.38, -0.48],
          [-0.40, -0.46, -0.28, 0.22, 0.55, 0.41],
          [0.40, 0.30, 0.45, 0.48, 0.30, 0.49],
          [-0.36, -0.48, -0.29, -0.44, -0.33, -0.48],
        ],
      },
    },
    diagnostic: { status: "pending" },
  };
}

/** Short budgets still leave at least one evaluation pass. Preserve persisted identity. */
export function meshlessTraining(template:Training|undefined, points:number, updates:number, seed:number):Training {
  const warmup=template?.updates===updates&&template.warmup!==undefined
    ? template.warmup : Math.max(0,Math.min(template?.warmup??8,updates-1));
  return {...template,points,updates,seed,warmup};
}

export const maximumDiagnosticActions = MESHLESS_BATTERY_ACTION_LIMITS.maxJointActions;
export function diagnosticActionSettings(selection: string, levels: string, actuators: number): Pick<Battery, "action_selection" | "action_points"> {
  if (selection === "actor") return {};
  if (selection !== "enumeration") throw new Error("Regra de ação desconhecida.");
  const points = Number(levels);
  if ((points !== 3 && points !== 5) || points ** actuators > maximumDiagnosticActions) {
    throw Object.assign(new Error(`A enumeração admite até ${maximumDiagnosticActions} ações conjuntas. Escolha menos níveis por atuador ou use MLP (ator).`),
      { parameters: { field: "test_battery.action_points" } });
  }
  return { action_selection: "enumeration", action_points: points };
}

export function diagnosticActionLabel(battery?: Battery, actuators = 0): string {
  if (battery?.action_selection !== "enumeration") return "MLP (ator)";
  const points = battery.action_points ?? MESHLESS_BATTERY_ACTION_LIMITS.defaultActionPoints;
  return `Enumeração (crítico) · ${points} níveis por atuador, ${points ** actuators} ações conjuntas`;
}

export function directMeshlessTraining(template:Training|undefined, points:number, updates:number, seed:number, block:1|5):Training {
  return {...template,points,updates,seed,warmup:0,block_size:block};
}
