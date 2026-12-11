import type { OptimalControlProblemDto as Problem, OptimalControlSolveResult as Result,
  OptimalControlPolicyProgress as History, OptimalControlRolloutResult as Rollout } from "../bridge/protocol/optimal_control.ts";
import { element, show } from "../app/optimal_control_ui_util.ts";

type Point = readonly [number, number];
const NS = "http://www.w3.org/2000/svg";
const W = 640, H = 275, left = 65, right = 20, top = 20, bottom = 50;
function svgNode(doc: Document, tag: string, props: Record<string, string | number>, val?: string): SVGElement {
  const node = doc.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(props)) node.setAttribute(key, String(value));
  if (val !== undefined) node.textContent = val;
  return node;
}

function frame(doc: Document, title: string, xLabel: string, yLabel: string, bounds: readonly [number, number, number, number]) {
  const [xmin, xmax, ymin, ymax] = bounds;
  const x = (v: number) => left + (W-left-right)*(v-xmin)/(xmax-xmin || 1);
  const y = (v: number) => H-bottom - (H-bottom-top)*(v-ymin)/(ymax-ymin || 1);
  const svg = svgNode(doc, "svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": title, class: "optimal-plot" });
  const plot = svgNode(doc, "g", {});
  svg.append(plot);
  const endX = W-right, endY = H-bottom;
  svg.append(svgNode(doc, "path", { d: `M${left} ${top}V${endY}H${endX}`, fill: "none", stroke: "currentColor" }));
  const labels: [number, number, string, string][] = [[left, endY+20, show(xmin), "start"], [endX,endY+20,show(xmax),"end"],
    [left-8,top+4,show(ymax),"end"], [left-8,endY,show(ymin),"end"], [W/2,H-4,xLabel,"middle"], [left,14,yLabel,"start"]];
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

export function valueChart(doc: Document, problem: Problem, data: NonNullable<Result["plot"]>, rollout?: Rollout): HTMLElement {
  const [stateX,stateY] = problem.states;
  const title = "Função valor harmônica em 2D";
  const box = element(doc,"section");
  box.append(element(doc,"h4",title),element(doc,"p","Escala: 0 (claro, zero no alvo) a 1 (escuro, saturação). Caixa tracejada: alvo; ponto: condição inicial."));
  const attribute = (v: Problem["states"][number]) => v.unit ? `${v.name} (${v.unit})` : v.name;
  const { svg, plot, x, y } = frame(doc,title,attribute(stateX),attribute(stateY),[stateX.lower,stateX.upper,stateY.lower,stateY.upper]);
  const bounds = (axis: number[], i: number): [number, number] => [
    i === 0 ? axis[i] : (axis[i-1]+axis[i])/2, i === axis.length-1 ? axis[i] : (axis[i]+axis[i+1])/2,
  ];
  const rows: number[][] = [];
  const cells = doc.createDocumentFragment();
  for (const [j, sy] of data.y.entries()) for (const [i, sx] of data.x.entries()) {
    const value = data.values[j][i];
    const [a,b] = bounds(data.x,i), [c,d] = bounds(data.y,j);
    const lightness = Math.round(94-68*value);
    cells.append(svgNode(doc,"rect",{ x:x(a),y:y(d),width:x(b)-x(a)+0.4,height:y(c)-y(d)+0.4,fill:`hsl(217 57% ${lightness}%)` }));
    rows.push([sx,sy,value]);
  }
  plot.append(cells);
  if (data.mesh) {
    const mesh = data.mesh;
    const path = mesh.triangles.map(t => {
      const [a,b,c] = t.map(i => mesh.nodes[i]);
      return `M${x(a[0])},${y(a[1])}L${x(b[0])},${y(b[1])}L${x(c[0])},${y(c[1])}Z`;
    }).join(" ");
    const geometry = svgNode(doc,"path",{ d:path,class:"optimal-mesh",fill:"none" });
    geometry.setAttribute("display","none"); plot.append(geometry);
    const label = element(doc,"label",undefined,"optimal-toggle");
    const check = element(doc,"input"); check.type="checkbox";
    check.addEventListener("change",()=>geometry.setAttribute("display",check.checked?"inline":"none"));
    label.append(check," Mostrar elementos da malha adaptativa"); box.append(label);
  }
  const [a,b] = problem.target.lower, [c,d] = problem.target.upper;
  plot.append(svgNode(doc,"rect",{ x:x(a)-1,y:y(d)-1,width:Math.max(2,x(c)-x(a)+2),height:Math.max(2,y(b)-y(d)+2),class:"optimal-target",fill:"none" }));
  if (rollout?.states.length) {
    plot.append(poly(doc,rollout.states.map(state=>[state[0],state[1]]),x,y,"optimal-trajectory"));
    plot.append(svgNode(doc,"circle",{cx:x(rollout.states[0][0]),cy:y(rollout.states[0][1]),r:5,class:"optimal-initial"}));
  }
  box.append(svg,chartTable(doc,title,[attribute(stateX),attribute(stateY),"V̄"],rows));
  return box;
}

export function timeCharts(doc: Document, problem: Problem, observation: Rollout, fallbackInitial: number[]): HTMLElement {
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
      const { svg, plot, x, y } = frame(doc,title,"tempo (s)",unit ? `${name} (${unit})` : name,[0,finalTime || 1,
        datums.reduce((v,[,b])=>Math.min(v,b),lower),datums.reduce((v,[,b])=>Math.max(v,b),upper)]);
      const plotPoints = kind === "action" ? datums.flatMap((p,j): Point[]=>[p,[observation.times[j+1]??finalTime,p[1]]]) : datums;
      plot.append(poly(doc,plotPoints,x,y,"optimal-series"));
      if (plotPoints.length===1) plot.append(svgNode(doc,"circle",{cx:x(plotPoints[0][0]),cy:y(plotPoints[0][1]),r:3,class:"optimal-point"}));
      section.append(svg,chartTable(doc,title,["tempo (s)",name],datums.map(([a,b])=>[a,b])));
      box.append(section);
    });
  }
  return box;
}
