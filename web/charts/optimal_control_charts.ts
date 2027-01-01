import type { OptimalControlProblemDto, OptimalControlTargetDto, OptimalControlSolveResult as Result,
  OptimalControlPolicyProgress as History, OptimalControlRolloutResult as Rollout } from "../bridge/protocol/optimal_control.ts";
type Problem = OptimalControlProblemDto<OptimalControlTargetDto>;
import { element, show } from "../app/optimal_control_ui_util.ts";

import { cartesianValueTriangles, contourPaths, harmonicLevels, harmonicPalette,
  indexedValueTriangles } from "./value_contours.ts";

type Point = readonly [number, number];
const NS = "http://www.w3.org/2000/svg";
const W = 640, H = 275, left = 65, right = 20, top = 20, bottom = 50;
function svgNode(doc: Document, tag: string, props: Record<string, string | number>, val?: string): SVGElement {
  const node = doc.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(props)) node.setAttribute(key, String(value));
  if (val !== undefined) node.textContent = val;
  return node;
}

function frame(doc: Document, title: string, xLabel: string, yLabel: string,
  bounds: readonly [number, number, number, number], timeGrid = false) {
  const [xmin, xmax, ymin, ymax] = bounds;
  const x = (v: number) => left + (W-left-right)*(v-xmin)/(xmax-xmin || 1);
  const y = (v: number) => H-bottom - (H-bottom-top)*(v-ymin)/(ymax-ymin || 1);
  const svg = svgNode(doc, "svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": title, class: "optimal-plot" });
  const plot = svgNode(doc, "g", {});
  const endX = W-right, endY = H-bottom;
  if (timeGrid) {
    const grid = [0.25, 0.5, 0.75].map(f => {
      const px = left + f * (endX-left), py = endY - f * (endY-top);
      return `M${px} ${top}V${endY} M${left} ${py}H${endX}`;
    });
    svg.append(svgNode(doc, "path", {
      d: grid.join(" "), class: "optimal-time-grid", fill: "none",
      "vector-effect": "non-scaling-stroke", "aria-hidden": "true",
    }));
  }
  if (!timeGrid) svg.append(plot);
  svg.append(svgNode(doc, "path", { d: `M${left} ${top}V${endY}H${endX}`, fill: "none", stroke: "currentColor" }));
  if (timeGrid) svg.append(plot);
  const labels: [number, number, string, string][] = [[left, endY+20, show(xmin), "start"], [endX,endY+20,show(xmax),"end"],
    [left-8,top+4,show(ymax),"end"], [left-8,endY,show(ymin),"end"], [W/2,H-4,xLabel,"middle"], [left,14,yLabel,"start"]];
  if (timeGrid) {
    const mx = (left + endX)/2, my = (top + endY)/2;
    svg.append(svgNode(doc, "path", {
      d: `M${mx} ${endY}v5 M${left} ${my}h-5`, class: "optimal-time-mid-ticks",
      fill: "none", stroke: "currentColor", "aria-hidden": "true",
    }));
    labels.push([mx,endY+20,show(xmin/2 + xmax/2),"middle"],
      [left-8,my+5,show(ymin/2 + ymax/2),"end"]);
  }
  for (const [px, py, str, anchor] of labels) svg.append(svgNode(doc,"text", { x:px, y:py, "text-anchor":anchor, fill:"currentColor" }, str));
  return { svg, plot, x, y };
}

function chartTable(doc: Document, title: string, headers: string[], rows: (number | null)[][]): HTMLElement {
  const details = element(doc, "details");
  const summary = element(doc, "summary", "Dados acessíveis do gráfico");
  const wrapper = element(doc, "div", undefined, "accessible-table-container optimal-table");
  const table = element(doc, "table", undefined, "accessible-data-table");
  table.append(element(doc, "caption", title));
  const th = table.createTHead().insertRow();
  for (const header of headers) {
    const cell = element(doc,"th",header); cell.scope = "col"; th.append(cell);
  }
  details.addEventListener("toggle", () => {
    if (!details.open || table.tBodies.length > 0) return;
    const body = table.createTBody();
    for (const row of rows) {
      const tr = body.insertRow();
      for (const value of row) tr.insertCell().textContent = show(value);
    }
  });
  wrapper.append(table);
  details.append(summary, wrapper);
  return details;
}

function poly(doc: Document, points: readonly Point[], x: (v: number) => number, y: (v: number) => number, cssClass: string) {
  return svgNode(doc, "polyline", { points: points.map(([a,b]) => `${x(a)},${y(b)}`).join(" "),
    fill:"none", class:cssClass, "vector-effect":"non-scaling-stroke" });
}

export function historyChart(doc: Document, history: History[]): HTMLElement {
  const title = "Média nodal do valor harmônico (V̄)";
  const box = element(doc,"section");
  box.append(element(doc,"h4",title));
  const count = Math.max(1, history.length);
  const { svg, plot, x, y } = frame(doc,title,"Amostra de iteração (em ordem)","média de V̄",[1,count === 1 ? 2 : count,0,1]);
  const levels = new Map<number, Point[]>();
  history.forEach((step,i) => {
    const points = levels.get(step.level) ?? [];
    points.push([i+1,step.mean_value]); levels.set(step.level,points);
  });
  for (const points of levels.values()) {
    plot.append(poly(doc,points,x,y,"optimal-series"));
    for (const [a,b] of points) plot.append(svgNode(doc,"circle",{cx:x(a),cy:y(b),r:3,class:"optimal-point"}));
  }
  box.append(svg, element(doc,"p","Cada trecho corresponde a um nível de malha. Mudar os nós altera a média; o gráfico sozinho não mede a convergência."),
    chartTable(doc,title,["Nível","Iteração","Média V̄","Resíduo global","Resíduo de política fixa","Fração saturada"],
      history.map(h => [h.level,h.iteration,h.mean_value,h.bellman_residual,h.fixed_residual,h.saturated_fraction])));
  return box;
}

export type ValueChartView = { axes: readonly [number, number]; mode: "section" | "projection"; fixedState: readonly number[]; approximate: boolean; hiddenSamples: number };
export function valueTargetIsVisible(problem: Pick<Problem,"states"|"target">, view?: ValueChartView): boolean {
  if(!view || view.mode==="projection") return true;
  const spec=problem.target;
  const lo="point" in spec?spec.point:spec.lower;
  const hi="point" in spec?spec.point:spec.upper;
  return problem.states.every((_,i)=>view.axes.includes(i)||(view.fixedState[i]>=lo[i]&&view.fixedState[i]<=hi[i]));
}
export function valueChart(doc: Document, problem: Pick<Problem,"states"|"target">, data: NonNullable<Result["plot"]>, rollout?: Pick<Rollout,"states">, showMesh = false, view?: ValueChartView): HTMLElement {
  const [ix,iy]=view?.axes??[0,1];
  const stateX=problem.states[ix],stateY=problem.states[iy];
  const title = view ? (view.mode==="section"?"Seção 2D da função valor harmônica":"Projeção 2D dos conjuntos de nível") : "Função valor harmônica em 2D";
  const box = element(doc,"section");
  const meshValues = data.mesh?.values;
  const exactMesh = data.mesh && meshValues?.length === data.mesh.nodes.length ? data.mesh : null;
  const sampled = data.interpolation === "sampled" || (data.mesh !== null && !exactMesh);
  box.append(element(doc,"h4",title),element(doc,"p",
    "Curvas de nível de V̄, em passos de 0,1. Caixa tracejada: alvo; ponto: condição inicial."));
  if (view?.mode==="projection") box.append(element(doc,"p",view.approximate
    ? `Projeção aproximada: mínimo amostrado sobre os demais estados (${view.hiddenSamples} amostras por ponto). Não certifica o conjunto projetado.`
    : "Projeção sem estados ocultos."));
  if (view?.mode==="section") {
    const hidden = problem.states.flatMap((st,i)=>i===ix||i===iy?[]:[`${st.name} = ${show(view.fixedState[i])}`]);
    if(hidden.length) box.append(element(doc,"p",`Estados fixos: ${hidden.join("; ")}.`));
  }
  if(view && rollout?.states.length && problem.states.length>2) box.append(element(doc,"p",view.mode==="section"?"Trajetória projetada nos eixos escolhidos; não necessariamente contida na seção.":"Trajetória projetada nos eixos escolhidos."));
  if (sampled) box.append(element(doc,"p",
    "Visualização amostrada para limitar o tamanho do gráfico. A malha usada no cálculo não foi alterada."));
  const attribute = (v: Problem["states"][number]) => v.unit ? `${v.name} (${v.unit})` : v.name;
  const { svg, plot, x, y } = frame(doc,title,attribute(stateX),attribute(stateY),[stateX.lower,stateX.upper,stateY.lower,stateY.upper]);
  const rows = exactMesh && meshValues
    ? exactMesh.nodes.map(([a, b], i) => [a, b, meshValues[i]])
    : data.y.flatMap((sy, j) => data.x.map((sx, i) => [sx, sy, data.values[j][i]]));
  const triangles = exactMesh && meshValues
    ? indexedValueTriangles(exactMesh.nodes, exactMesh.triangles, meshValues)
    : cartesianValueTriangles(data.x, data.y, data.values);
  const { bands, isolines } = contourPaths(triangles, x, y);
  for (const [i, d] of bands.entries()) {
    if (d) plot.append(svgNode(doc, "path", { d, fill: harmonicPalette[i], "data-contour-band": i }));
  }
  for (const [i, d] of isolines.entries()) {
    if (d) plot.append(svgNode(doc, "path", {
      d, fill: "none", stroke: i < 5 ? "#25465d" : "#edf6ff", opacity: 0.82,
      "stroke-width": 1, "vector-effect": "non-scaling-stroke", "data-isoline": harmonicLevels[i],
    }));
  }
  svg.setAttribute("viewBox", `0 0 ${W} ${H + 58}`);
  svg.prepend(svgNode(doc, "desc", {},
    "Curvas de nível e bandas da função valor harmônica. De zero, claro, até um, escuro."));
  const legend = svgNode(doc, "g", { "aria-hidden": "true" });
  const legendX = left + 50, width = (W - right - 20 - legendX) / harmonicPalette.length;
  legend.append(svgNode(doc, "text", { x: left, y: H + 23, fill: "currentColor" }, "V̄"));
  harmonicPalette.forEach((fill, i) => legend.append(svgNode(doc, "rect", {
    x: legendX + i * width, y: H + 10, width: width + 0.1, height: 14, fill,
  })));
  for (const i of [0,2,4,6,8,10]) legend.append(svgNode(doc, "text", {
    x: legendX + i * width, y: H + 45, "text-anchor": "middle", fill: "currentColor",
  }, show(i / 10)));
  svg.append(legend);
  if (data.mesh) {
    const mesh = data.mesh;
    const path = mesh.triangles.map(t => {
      const [a,b,c] = t.map(i => mesh.nodes[i]);
      return `M${x(a[0])},${y(a[1])}L${x(b[0])},${y(b[1])}L${x(c[0])},${y(c[1])}Z`;
    }).join(" ");
    const geometry = svgNode(doc,"path",{ d:path,class:"optimal-mesh",fill:"none" });
    geometry.setAttribute("display",showMesh?"inline":"none"); plot.append(geometry);
    const label = element(doc,"label",undefined,"optimal-toggle");
    const check = element(doc,"input"); check.type="checkbox"; check.checked=showMesh;
    check.dataset.optimalMeshToggle="";
    check.addEventListener("change",()=>geometry.setAttribute("display",check.checked?"inline":"none"));
    label.append(check," Mostrar elementos da malha adaptativa"); box.append(label);
  }
  const spec=problem.target;
  const lo="point" in spec?spec.point:spec.lower;
  const hi="point" in spec?spec.point:spec.upper;
  const [a,b]=[lo[ix],lo[iy]], [c,d]=[hi[ix],hi[iy]];
  const targetVisible = valueTargetIsVisible(problem,view);
  const target = { x:x(a)-1, y:y(d)-1, width:Math.max(2,x(c)-x(a)+2), height:Math.max(2,y(b)-y(d)+2), fill:"none" };
  if (targetVisible && "point" in spec) plot.append(svgNode(doc,"circle",{cx:x(a),cy:y(b),r:5,class:"optimal-target",fill:"none"}));
  else if(targetVisible) plot.append(svgNode(doc, "rect", { ...target, stroke:"#fff", "stroke-width":4, opacity:0.85 }),
    svgNode(doc, "rect", { ...target, class:"optimal-target" }));
  if (rollout?.states.length) {
    const trace = rollout.states.map(state => [state[ix], state[iy]] as const);
    plot.append(poly(doc,trace,x,y,"optimal-trajectory-halo"), poly(doc,trace,x,y,"optimal-trajectory"));
    plot.append(svgNode(doc,"circle",{cx:x(rollout.states[0][ix]),cy:y(rollout.states[0][iy]),r:5,class:"optimal-initial"}));
  }
  box.append(svg,chartTable(doc,title,[attribute(stateX),attribute(stateY),"V̄"],rows));
  return box;
}

export function timeCharts(doc: Document, problem: Pick<Problem,"states"|"actions"|"target">, observation: Pick<Rollout,"times"|"states"|"actions">, fallbackInitial: number[]): HTMLElement {
  const box = element(doc,"div",undefined,"optimal-time-charts");
  const finalTime = observation.times.at(-1) ?? 0;
  const available = observation.states.length > 0;
  if (!available) return box;
  for (const [kind, variables] of [["state",problem.states],["action",problem.actions]] as const) {
    variables.forEach((variable,i)=>{
      const { name, unit, lower, upper } = variable;
      const title = `${kind === "state" ? "Estado" : "Ação"} ${name}${unit ? ` (${unit})` : ""}`;
      const values = kind === "state" ? observation.states : observation.actions;
      const section = element(doc,"section");
      section.append(element(doc,"h4",title),element(doc,"p",`Limites: ${show(lower)} a ${show(upper)}.`));
      if (values.length === 0) {
        section.append(element(doc,"p","Nenhum comando aplicado."));
        box.append(section); return;
      }
      const datums = values.map((row,j): Point => [observation.times[j]??0,row[i]??fallbackInitial[i]]);
      const spec=problem.target;
      const targetBounds = kind === "state" ? ("point" in spec?[spec.point[i]]:[...new Set([spec.lower[i], spec.upper[i]])]) : [];
      const { svg, plot, x, y } = frame(doc,title,"tempo (s)",unit ? `${name} (${unit})` : name,[0,finalTime || 1,
        datums.reduce((v,[,b])=>Math.min(v,b),Math.min(lower,...targetBounds)),
        datums.reduce((v,[,b])=>Math.max(v,b),Math.max(upper,...targetBounds))],true);
      if (targetBounds.length > 0) {
        const legend = element(doc,"p",undefined,"optimal-time-target-legend");
        const key = element(doc,"span",undefined,"optimal-time-target-key");
        key.setAttribute("aria-hidden","true");
        const summary = targetBounds.length === 1 ? `Alvo neste estado: ${show(targetBounds[0])}.`
          : `Faixa-alvo neste estado: ${show(targetBounds[0])} a ${show(targetBounds[1])}.`;
        legend.append(key,summary);
        section.append(legend);
        svg.prepend(svgNode(doc,"desc",{},summary));
        for (const bound of targetBounds) {
          plot.append(svgNode(doc,"line",{
            x1:left, x2:W-right, y1:y(bound), y2:y(bound), class:"optimal-time-target",
            "vector-effect":"non-scaling-stroke", "aria-hidden":"true",
          }));
        }
      }
      const plotPoints = kind === "action" ? datums.flatMap((p,j): Point[]=>[p,[observation.times[j+1]??finalTime,p[1]]]) : datums;
      plot.append(poly(doc,plotPoints,x,y,"optimal-series"));
      if (plotPoints.length===1) plot.append(svgNode(doc,"circle",{cx:x(plotPoints[0][0]),cy:y(plotPoints[0][1]),r:3,class:"optimal-point"}));
      section.append(svg,chartTable(doc,title,["tempo (s)",name],datums.map(([a,b])=>[a,b])));
      box.append(section);
    });
  }
  return box;
}
