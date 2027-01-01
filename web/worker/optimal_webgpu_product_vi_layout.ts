/**
 * PROD04 first-profile layout: reject unsupported combinations without
 * changing either the benchmark ABI or the public trainer. No GPU allocation,
 * shader dispatch, fixture admission or claim of execution occurs here.
 */
import { prepare, type Model, RVIError } from "./optimal_webgpu_rvi_kernel.ts";

export const PRODUCT_VI_SHAPE = Object.freeze({
  states: 6, actions: 2, hidden: Object.freeze([14,14] as const),
  train: 1536, validation: 96, batch: 64, capacity: 256, substeps: 1,
  criticParams: 323, actorParams: 338, horizon: 16,
});
const F = Math.fround;
const MAX_U32 = 0xffffffff;
const requireThat = (condition: unknown): void => {
  if (!condition) throw new RVIError("unsupported_profile");
};

type LayoutRow = readonly [label: string, offset: number, count: number];
export interface ProductPhysicalInputs {
  model: Model;
  nominal: unknown;
  split: { train: unknown; validation: unknown; test: unknown };
  physical_raw: unknown;
  physics_layout: unknown;
  physics_hi_lo: unknown;
  physics_residual: unknown;
  represented: unknown;
  actor_params: unknown;
}
export interface ProductViSchedule {
  updates: number;
  epochs: number;
  horizon: number;
  mode: "C" | "RBC";
  seed: number;
}

function vector(value: unknown, length: number, f32 = false): value is number[] {
  if (!Array.isArray(value) || value.length !== length) return false;
  for (let i = 0; i < length; i++) {
    const x: unknown = value[i];
    if (typeof x !== "number" || !Number.isFinite(x) || (f32 && F(x) !== x)) return false;
  }
  return true;
}
function checkedVector(value: unknown, length: number, f32 = false): number[] {
  if (!vector(value,length,f32)) throw new RVIError("unsupported_profile");
  return value;
}
function rows(value: unknown, count: number, seen: Set<string>,
  lower: readonly number[], upper: readonly number[], targetLower: readonly number[], targetUpper: readonly number[]) {
  requireThat(Array.isArray(value) && value.length === count);
  for (let i=0;i<count;i++) {
    const row=checkedVector((value as unknown[])[i],6,true);
    const key=JSON.stringify(row);
    requireThat(!seen.has(key)&&row.every((x,j)=>x>=lower[j]&&x<=upper[j])&&
      !row.every((x,j)=>x>=targetLower[j]&&x<=targetUpper[j]));
    seen.add(key);
  }
}
function shapeOffsets(shapes: readonly (readonly number[])[]) {
  let offset = 0;
  return Object.freeze(shapes.map(shape => {
    const count = shape.reduce((a,b)=>a*b,1);
    const row = Object.freeze({shape:Object.freeze([...shape]),offset,count});
    offset += count;
    return row;
  }));
}
function parameterTensors(value: unknown, shapes: readonly (readonly number[])[]) {
  requireThat(Array.isArray(value)&&value.length===shapes.length);
  for(let i=0;i<shapes.length;i++){
    const shape=shapes[i], tensor=(value as unknown[])[i];
    if(shape.length===1){ requireThat(vector(tensor,shape[0],true)); continue; }
    requireThat(Array.isArray(tensor)&&tensor.length===shape[0]);
    for(let j=0;j<shape[0];j++) requireThat(vector((tensor as unknown[])[j],shape[1],true));
  }
}
const physicalFields = (k: number): LayoutRow[] => [
  ["ir_constants",0,k],["state_lower",k,6],["state_upper",k+6,6],
  ["target_lower",k+12,6],["target_upper",k+18,6],["center",k+24,6],["scale",k+30,6],
  ["action_lower",k+36,2],["action_upper",k+38,2],["nominal",k+40,2],
  ["dt",k+42,1],["quadrature",k+43,3],
];
const integerRange = (v:number,lo:number,hi:number) => Number.isSafeInteger(v)&&v>=lo&&v<=hi;

export function prepareProductViLayout(inputs: ProductPhysicalInputs,schedule: ProductViSchedule) {
  const {model,nominal,split}=inputs;
  const p=PRODUCT_VI_SHAPE;
  requireThat(integerRange(schedule.updates,1,40)&&integerRange(schedule.epochs,1,80)&&
    schedule.horizon===p.horizon&&["C","RBC"].includes(schedule.mode)&&integerRange(schedule.seed,0,MAX_U32));
  requireThat(model?.substeps===p.substeps&&Array.isArray(model.ir?.nodes));
  const graphNodes=model.ir.nodes.length;
  requireThat(integerRange(graphNodes,1,256));
  const fields=physicalFields(graphNodes);
  requireThat(Array.isArray(inputs.physics_layout)&&inputs.physics_layout.length===fields.length);
  for(let i=0;i<fields.length;i++) {
    const incoming=(inputs.physics_layout as unknown[])[i], expected=fields[i];
    requireThat(Array.isArray(incoming)&&incoming.length===3&&expected.every((x,j)=>incoming[j]===x));
  }
  // The existing physical shader explicitly admits state/action intervals only
  // in [-1,1], RK4 substeps=1 and supported graph operators. Its actual model
  // pack validates this profile; do not claim wider-domain support yet.
  let prepared: ReturnType<typeof prepare>;
  try { prepared=prepare(model,nominal); }
  catch { throw new RVIError("unsupported_profile"); }
  requireThat(prepared.buffer.length===graphNodes+43+p.criticParams);
  const raw=checkedVector(inputs.physical_raw,graphNodes+46);
  const represented=checkedVector(inputs.represented,raw.length,true);
  const residual=checkedVector(inputs.physics_residual,raw.length);
  requireThat(Array.isArray(inputs.physics_hi_lo)&&inputs.physics_hi_lo.length===2);
  const pair=inputs.physics_hi_lo as unknown[];
  const hi=checkedVector(pair[0],raw.length,true), lo=checkedVector(pair[1],raw.length,true);
  for(let i=0;i<raw.length;i++){
    requireThat(hi[i]===F(raw[i])&&lo[i]===F(raw[i]-hi[i])&&represented[i]===hi[i]&&
      residual[i]===raw[i]-(hi[i]+lo[i]));
    if(i<graphNodes+43) requireThat(prepared.buffer[i]===hi[i]);
  }
  for(let i=0;i<6;i++) {
    requireThat(raw[graphNodes+i]>=-1&&raw[graphNodes+6+i]<=1&&
      raw[graphNodes+6+i]-raw[graphNodes+i]>=1e-3);
  }
  for(let i=0;i<2;i++) requireThat(raw[graphNodes+36+i]>=-1&&raw[graphNodes+38+i]<=1);
  requireThat(raw[graphNodes+43]===0.5&&raw[graphNodes+44]===1/3&&raw[graphNodes+45]===1/6);
  const seen=new Set<string>(), lower=hi.slice(graphNodes,graphNodes+6), upper=hi.slice(graphNodes+6,graphNodes+12);
  const targetLower=hi.slice(graphNodes+12,graphNodes+18),targetUpper=hi.slice(graphNodes+18,graphNodes+24);
  rows(split.train,p.train,seen,lower,upper,targetLower,targetUpper);
  rows(split.validation,p.validation,seen,lower,upper,targetLower,targetUpper);
  rows(split.test,1,seen,lower,upper,targetLower,targetUpper);
  const totalRows=p.train+p.validation;
  const packWords=3*p.criticParams+2*totalRows+1;
  const criticShapes=[[6,14],[14],[14,14],[14],[14,1],[1]];
  const actorShapes=[[6,14],[14],[14,14],[14],[14,2],[2]];
  parameterTensors(model.params,criticShapes);
  parameterTensors(inputs.actor_params,actorShapes);
  return Object.freeze({
    graphNodes, dimensions:p, schedule:Object.freeze({...schedule}), totalRows, packWords,
    packBytes:4*packWords, teacherWords:28*totalRows,
    physicsWords:raw.length, modelWords:prepared.buffer.length,
    layout:Object.freeze(fields.map(row=>Object.freeze(row))),
    criticParameters:shapeOffsets(criticShapes), actorParameters:shapeOffsets(actorShapes),
    // Visit size depends on the validated horizon/batch, never fixture IDs.
    maxActorVisits:p.batch*schedule.horizon, actorVisitWords:21,
    // The old actor handoff accepts only a fixed fixture row count. Future
    // product sessions must validate actual activeRows separately.
    actorRowsCapacity:p.train,
  });
}
