import { element } from "../../app/optimal_control_ui_util.ts";
import { numberFrom, numberText } from "./form.ts";

const terms = {
  r: "R · Regressão para o comando guloso",
  b: "B · Diferença de escore de Bellman",
  c: "C · Gradiente determinístico",
  d: "D · Retropropagação na trajetória",
  e: "E · REINFORCE",
} as const;
const stageNames={pretrain:"Pré-treino",refinement:"Refinamento"} as const;
type Term=keyof typeof terms;
type Stage=keyof typeof stageNames;
const termKeys=Object.keys(terms) as Term[];
const stageKeys=Object.keys(stageNames) as Stage[];
type LossStage={epochs:number;weights:Record<Term,number>};
export type ActorLoss={pretrain:LossStage;refinement:LossStage;horizon:number;sigma:number};
export function suggestedActorLoss(quadratic:boolean):ActorLoss {
  const penalty=quadratic?50:0.5;
  return {
    pretrain:{epochs:80,weights:{r:1,b:penalty,c:0,d:0,e:0}},
    refinement:{epochs:100,weights:{r:1,b:penalty,c:0,d:penalty,e:0}},
    horizon:16,sigma:0.12,
  };
}

const presets=["A","B","C","C+","D2","D4","D8","D16","E","F"] as const;
const presetLabels: Record<typeof presets[number], string> = {
  A:"A · Regressão (R)",
  B:"B · Regressão + Bellman (R+B)",
  C:"C · Regressão → regressão + gradiente determinístico (R → R+C)",
  "C+":"C+ · Regressão + Bellman → acrescentar gradiente determinístico (R+B → R+B+C)",
  D2:"D2 · Regressão + Bellman → acrescentar retropropagação no tempo (R+B → R+B+D; horizonte 2)",
  D4:"D4 · Regressão + Bellman → acrescentar retropropagação no tempo (R+B → R+B+D; horizonte 4)",
  D8:"D8 · Regressão + Bellman → acrescentar retropropagação no tempo (R+B → R+B+D; horizonte 8)",
  D16:"D16 · Regressão + Bellman → acrescentar retropropagação no tempo (R+B → R+B+D; horizonte 16)",
  E:"E · Regressão + Bellman → acrescentar REINFORCE (R+B → R+B+E)",
  F:"F · Regressão + Bellman → acrescentar retropropagação no tempo e REINFORCE (R+B → R+B+D+E)",
};

export function actorLossPreset(name:typeof presets[number],quadratic:boolean):ActorLoss {
  const loss=suggestedActorLoss(quadratic), weight=quadratic?50:0.5;
  for(const stage of stageKeys) {
    const w=loss[stage].weights;
    w.b=name==="A"||name==="C"?0:weight;
    w.c=stage==="refinement"&&(name==="C"||name==="C+")?weight:0;
    w.d=stage==="refinement"&&(name.startsWith("D")||name==="F")?weight:0;
    w.e=stage==="refinement"&&(name==="E"||name==="F")?weight:0;
  }
  if(name.startsWith("D"))loss.horizon=Number(name.slice(1));
  return loss;
}

const formulas:Record<Term,string>={
  r:"média de (π − u guloso)²",
  b:"média da parte positiva de Q̄(x,π) − Q̄(x,u guloso)",
  c:"média de Q̄(x,π) nos estados visitados, sem derivar sua distribuição",
  d:"retorno harmônico Jₙ diferenciado pela trajetória",
  e:"retorno centrado vezes log da densidade; só a log-densidade recebe gradiente",
};

type StageFields={formula:HTMLElement;epochs:HTMLInputElement;weights:Record<Term,{enabled:HTMLInputElement;weight:HTMLInputElement}>};
export class ActorLossPanel {
  readonly panel:HTMLDetailsElement;
  private readonly stages:Record<Stage,StageFields>;
  private readonly horizon:HTMLInputElement;
  private readonly sigma:HTMLInputElement;
  private configured=false;
  private quadratic=false;
  constructor(doc:Document, register:(field:string,node:HTMLElement)=>void, onReset:()=>void) {
    const el=<K extends keyof HTMLElementTagNameMap>(tag:K,text?:string,className?:string)=>element(doc,tag,text,className);
    this.panel=el("details");
    this.panel.id="optimal-actor-loss";
    this.panel.append(el("summary","Personalizar perda do ator"),el("p","Selecione os termos de cada etapa e seus pesos absolutos. As somas não são renormalizadas. Zero épocas desativa a etapa."));
    this.panel.addEventListener("input",()=>{this.configured=true;this.refresh();});
    this.panel.addEventListener("change",()=>{this.configured=true;});
    const reset=el("button","Restaurar configuração sugerida","touch-control btn-secondary");
    reset.type="button";
    reset.dataset.optimalPending="";
    reset.addEventListener("click",()=>{this.restore(undefined,this.quadratic);onReset();});
    this.panel.append(reset);
    const choices=el("select",undefined,"touch-control"), presetLabel=el("label","Atalho de reprodução");
    choices.id="optimal-loss-preset";presetLabel.htmlFor=choices.id;
    const custom=el("option","Personalizado");custom.value="";choices.append(custom);
    for(const name of presets){const option=el("option",presetLabels[name]);option.value=name;choices.append(option);}
    choices.addEventListener("change",event=>{
      if(!choices.value)return;
      event.stopPropagation();
      this.restore(actorLossPreset(choices.value as typeof presets[number],this.quadratic),this.quadratic);
      choices.value="";
      onReset();
    });
    this.panel.append(presetLabel,choices);
    const outer=el("div",undefined,"optimal-fields");
    this.panel.append(outer);
    const numeric=(parent:HTMLElement,id:string,label:string,key:string,integers=false)=>{
      const group=el("div",undefined,"tool-field"),field=el("input",undefined,"touch-control"),caption=el("label",label);
      field.id=`optimal-loss-${id}`;caption.htmlFor=field.id;
      field.type="text";field.inputMode=integers?"numeric":"decimal";field.maxLength=32;
      if(!integers)field.dataset.decimal="";
      group.append(caption,field);parent.append(group);register(key,field);
      return field;
    };
    const build=(stage:Stage):StageFields=>{
      const group=el("fieldset");outer.append(group);group.append(el("legend",stageNames[stage]));
      const epochs=numeric(group,`${stage}-epochs`,`Épocas · ${stageNames[stage]}`,`actor_loss.${stage}.epochs`,true);
      const weights=Object.fromEntries(termKeys.map(k=>{
        const toggle=el("label",undefined,"optimal-toggle"), enabled=el("input");
        enabled.type="checkbox";enabled.id=`optimal-loss-${stage}-use-${k}`;
        toggle.append(enabled,` ${terms[k]}`);group.append(toggle,el("small",formulas[k]));
        const weight=numeric(group,`${stage}-weight-${k}`,`Peso ${k.toUpperCase()} · ${stageNames[stage]}`,`actor_loss.${stage}.weights.${k}`);
        enabled.addEventListener("change",()=>this.refresh());
        return [k,{enabled,weight}] as const;
      })) as StageFields["weights"];
      const formula=el("p");group.append(formula);
      return {epochs,weights,formula};
    };
    this.stages={pretrain:build("pretrain"),refinement:build("refinement")};
    this.horizon=numeric(this.panel,"horizon","Horizonte dos termos de trajetória (passos)","actor_loss.horizon",true);
    this.sigma=numeric(this.panel,"sigma","Desvio da exploração estocástica (σ)","actor_loss.sigma");
    this.restore(undefined,false);
  }

  setCost(quadratic:boolean):void {
    if(this.quadratic===quadratic)return;
    this.quadratic=quadratic;
    if(!this.configured)this.restore(undefined,quadratic);
  }

  restore(spec:ActorLoss|undefined,quadratic:boolean):void {
    this.configured=spec!==undefined;
    this.quadratic=quadratic;
    const loss=spec??suggestedActorLoss(quadratic);
    for(const stage of stageKeys) {
      const fields=this.stages[stage], definition=loss[stage];
      fields.epochs.value=numberText(definition.epochs);
      for(const term of termKeys) {
        const {enabled,weight}=fields.weights[term];
        enabled.checked=definition.weights[term]>0;
        weight.value=numberText(definition.weights[term]||1);
      }
    }
    this.horizon.value=numberText(loss.horizon);this.sigma.value=numberText(loss.sigma);
    this.refresh();
  }

  refresh():void {
    for(const stage of stageKeys) {
      const fields=this.stages[stage], sum:string[]=[];
      for(const term of termKeys) {
        const {enabled,weight}=fields.weights[term];
        weight.parentElement!.hidden=!enabled.checked;
        if(enabled.checked)sum.push(`${weight.value||"?"} × ${term.toUpperCase()}`);
      }
      fields.formula.textContent=numberFrom(fields.epochs)===0?"Etapa desativada.":`Perda efetiva: ${sum.join(" + ")||"0"}.`;
    }
  }

  read():ActorLoss {
    const invalid=(field:string,message:string):never=>{throw Object.assign(new Error(message),{parameters:{field}});};
    const readStage=(stage:Stage):LossStage=>{
      const fields=this.stages[stage],name=stageNames[stage],epochs=numberFrom(fields.epochs);
      if(!Number.isInteger(epochs)||epochs<0||epochs>256)invalid(`actor_loss.${stage}.epochs`,`${name}: informe de 0 a 256 épocas.`);
      const weights=Object.fromEntries(termKeys.map(term=>{
        const {enabled,weight}=fields.weights[term], n=enabled.checked?numberFrom(weight):0;
        if(!Number.isFinite(n)||n<0)invalid(`actor_loss.${stage}.weights.${term}`,`${name}: o peso ${term.toUpperCase()} deve ser finito e não negativo.`);
        return [term,n];
      })) as LossStage["weights"];
      if(epochs>0&&!Object.values(weights).some(n=>n>0))invalid(`actor_loss.${stage}.epochs`,`${name}: selecione um termo com peso positivo ou informe zero épocas.`);
      return {epochs,weights};
    };
    const pretrain=readStage("pretrain"),refinement=readStage("refinement");
    if(pretrain.epochs===0&&refinement.epochs===0)invalid("actor_loss.pretrain.epochs","Ative pelo menos uma etapa do treino do ator.");
    const horizon=numberFrom(this.horizon),sigma=numberFrom(this.sigma);
    if(!Number.isInteger(horizon)||horizon<1||horizon>64)invalid("actor_loss.horizon","Informe de 1 a 64 passos.");
    if(!Number.isFinite(sigma)||sigma<=0)invalid("actor_loss.sigma","Informe um desvio de exploração positivo.");
    return {pretrain,refinement,horizon,sigma};
  }
}
