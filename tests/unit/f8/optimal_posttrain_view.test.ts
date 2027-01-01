import assert from "node:assert/strict";
import { test } from "node:test";
import { valueTargetIsVisible, type ValueChartView } from "../../../web/charts/optimal_control_charts.ts";

const states = Array.from({length:4},(_,i)=>({name:`x${i}`,unit:"",lower:0,upper:10}));
const box={states,target:{lower:[1,2,3,4],upper:[2,3,4,5]}};
const section: ValueChartView={axes:[3,1],mode:"section",fixedState:[1.5,0,3.5,0],approximate:false,hiddenSamples:1};

test("seção de eixos arbitrários só mostra o alvo quando as coordenadas fixas o interceptam",()=>{
  assert.equal(valueTargetIsVisible(box,section),true);
  assert.equal(valueTargetIsVisible(box,{...section,fixedState:[1.5,0,5,0]}),false);
});
test("projeção mantém a projeção do alvo, independentemente da seção escolhida",()=>{
  assert.equal(valueTargetIsVisible(box,{...section,mode:"projection",fixedState:[0,0,0,0],approximate:true,hiddenSamples:32}),true);
  assert.equal(valueTargetIsVisible(box),true);
});
