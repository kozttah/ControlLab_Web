import { planeTicks, planeTrace } from "../../charts/scientific_chart.ts";
import { planeBounds } from "../../charts/scientific_chart_interaction.ts";
import { formatNumericDisplay } from "../../app/accessibility.ts";
import { isPlainObject, type RpcResponse } from "../../bridge/protocol.ts";

interface Point {
  omega: number | null;
  real: number;
  imag: number;
}

const REASONS = {
  inconclusive_realization: "Curvas ilustrativas: use realizações em espaço de estados para conferir todos os modos internos da planta e do controlador.",
  inconclusive_boundary_poles: "Contagem inconclusiva: há polo ou singularidade no contorno, ou um modo perto da fronteira de estabilidade. Consulte o caminho no domínio original.",
  inconclusive_feedthrough: "Contagem inconclusiva: retorno no infinito singular ou não verificado.",
  inconclusive_grid: "Contagem inconclusiva: a volta amostrada não bate com os polos internos. Amplie a faixa ou refine a malha.",
  inconclusive_conditioning: "Contagem inconclusiva: fechamento algébrico ou contagem modal mal condicionada.",
} as const;

function parsePoint(raw: unknown): Point | null {
  if (!isPlainObject(raw)) return null;
  const { omega, real, imag } = raw;
  if ((omega !== null && (typeof omega !== "number" || !Number.isFinite(omega)))
    || typeof real !== "number" || !Number.isFinite(real)
    || typeof imag !== "number" || !Number.isFinite(imag)) return null;
  return { omega, real, imag };
}

export function renderMimoNyquistHtml(): string {
  return `<details id="mimo-nyquist-panel" class="subcard">
    <summary>Nyquist MIMO da malha nominal (beta)</summary>
    <p>Usa a planta, o controlador K e o sinal selecionados acima. Mostra o determinante de retorno, não a função de transferência em malha fechada. O ponto crítico é a origem.</p>
    <label><input type="checkbox" id="mimo-nyquist-auto" checked> Faixa automática de frequências</label>
    <button type="button" id="mimo-nyquist-run" class="touch-control">Calcular Nyquist MIMO</button>
    <p id="mimo-nyquist-status" aria-live="polite">Aguardando cálculo.</p>
    <div id="mimo-nyquist-output"></div>
  </details>`;
}

interface Piece {
  kind: string;
  points: Point[];
  domain: Point[];
}

export function mimoContour(raw: unknown, legacy: Point[][]): Piece[] {
  const fallback = legacy.map(points => ({ kind: "frequency", points, domain: [] }));
  if (!Array.isArray(raw) || !raw.length) return fallback;
  const pieces: Piece[] = [];
  for (const part of raw) {
    if (!isPlainObject(part)) return fallback;
    const {kind, real, imag, omega, domain_real, domain_imag} = part;
    if (typeof kind !== "string" || !Array.isArray(real) || !Array.isArray(imag) || real.length !== imag.length) return fallback;
    const piece: Piece = {kind, points: [], domain: []};
    for (let i = 0; i < real.length; i++) {
      const w = Array.isArray(omega) ? omega[i] : null;
      const p = parsePoint({real: real[i], imag: imag[i], omega: w});
      if (!p) return fallback;
      piece.points.push(p);
      if (Array.isArray(domain_real) && Array.isArray(domain_imag)) {
        const d = parsePoint({real: domain_real[i], imag: domain_imag[i], omega: w});
        if (d) piece.domain.push(d);
      }
    }
    pieces.push(piece);
  }
  return pieces;
}

function determinantPlot(pieces: Piece[], endpoint: Point | null, symbol: string, decimals: number, nyquistFrequency: number | null): DocumentFragment {
  const out = document.createDocumentFragment();
  const points = pieces.flatMap(piece => piece.points);
  if (points.length === 0) {
    const p = document.createElement("p");
    p.textContent = "Nenhum ponto finito na faixa selecionada.";
    out.append(p);
    return out;
  }
  const fmt = (value: number): string => value !== 0 && (Math.abs(value) < 1e-5 || Math.abs(value) >= 1e6)
    ? value.toExponential(3).replace(".", ",") : formatNumericDisplay(value, decimals);
  const svgEl = <T extends keyof SVGElementTagNameMap>(name: T, attrs: Record<string, string | number>): SVGElementTagNameMap[T] => {
    const el = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, String(value));
    return el;
  };
  const figure = document.createElement("figure");
  const caption = document.createElement("figcaption");
  const bar = document.createElement("div");
  const tip = document.createElement("output");
  const svg = svgEl("svg", {viewBox: "0 0 640 400", width: "100%", role: "img"});
  const modeButtons = new Map<string, HTMLButtonElement>();
  let mode = pieces.some(p => p.kind === "indentation") ? "focus" : "full", zoom = 1, panX = 0, panY = 0;
  const variable = nyquistFrequency === null ? "s" : "z";
  const selected = svgEl("circle", { r: 5, fill: "currentColor" });
  let samples: {x: number; y: number; index: number}[] = [];
  const label = (x: number, y: number, text: string, anchor = "middle") => {
    const el = svgEl("text", {x, y, "text-anchor": anchor, "font-size": 12, fill: "currentColor"});
    el.textContent = text;
    svg.append(el);
  };
  function draw() {
    svg.replaceChildren();
    samples = [];
    tip.textContent = "Clique no traçado para inspecionar uma amostra.";
    for (const [key, button] of modeButtons) button.setAttribute("aria-pressed", String(key === mode));
    const domain = mode === "domain" || mode.startsWith("arc");
    const name = domain ? `Caminho no plano ${variable} antes da transformação` : `${symbol} no plano complexo. × marca a origem crítica`;
    svg.setAttribute("aria-label", name);
    svg.setAttribute("data-view", mode);
    const fit = mode.startsWith("arc") ? pieces[Number(mode.slice(3))].domain
      : domain ? pieces.flatMap(piece => piece.domain) : points;
    const re = fit.map(p => p.real), im = fit.map(p => p.imag);
    if (mode === "full" && endpoint) { re.push(endpoint.real); im.push(endpoint.imag); }
    if (mode === "full" || mode === "domain") { re.push(0); im.push(0); }
    if (mode === "focus") { re.splice(0, re.length, -1, 1); im.splice(0, im.length, -1, 1); }
    const { xBounds: a, yBounds: b } = planeBounds({zoom, panX, panY}, re, im, 544, 336);
    const x = (v: number) => 72 + (v - a.min) * 544 / a.span;
    const y = (v: number) => 24 + (b.max - v) * 336 / b.span;
    const visible = (px: number, py: number) => px >= 72 && px <= 616 && py >= 24 && py <= 360;
    for (const horizontal of [false, true]) {
      for (const v of planeTicks(horizontal ? b : a, horizontal ? 336 : 544, !horizontal)) {
        const d = horizontal ? `M72 ${y(v)} H616` : `M${x(v)} 24 V360`;
        svg.append(svgEl("path", { d, stroke: "currentColor", opacity: v ? 0.16 : 0.6 }));
        label(horizontal ? 65 : x(v), horizontal ? y(v) + 4 : 378, String(Number(v.toPrecision(6))), horizontal ? "end" : "middle");
      }
    }
    label(72, 15, "Im"); label(624, 360, "Re");
    let clipped = false;
    let index = 0;
    for (const part of pieces) {
      const series = domain ? part.domain : part.points;
      const negative = series.some(p => p.omega !== null && p.omega < 0);
      const stroke = part.kind === "indentation" ? "#d97706" : negative ? "currentColor" : "var(--accent)";
      const trace = planeTrace({padLeft: 72, padTop: 24, plotW: 544, plotH: 336, toPxX: x, toPxY: y},
        series.map(p => p.real), series.map(p => p.imag), stroke);
      clipped ||= trace.clipped;
      svg.append(svgEl("path", {d: trace.path, fill: "none", stroke, "stroke-width": 2,
        "data-nyquist-segment": part.kind, "stroke-dasharray": part.kind === "outer_arc" ? "2 3" : negative ? "6 4" : "none"}));
      if (trace.transform) svg.append(svgEl("path", {d: "M6 0 L-5 -4 L-3 0 L-5 4 Z", transform: trace.transform, fill: stroke, "data-direction": "forward"}));
      const single = series.every(q => q.real === series[0].real && q.imag === series[0].imag);
      for (const p of series) {
        const px = x(p.real), py = y(p.imag);
        if (visible(px, py)) {
          samples.push({x: px, y: py, index});
          if (single && p === series[0]) {
            svg.append(svgEl("circle", {cx: px, cy: py, r: 3, fill: stroke}));
          }
        }
        index++;
      }
    }
    if (!domain && endpoint && visible(x(endpoint.real), y(endpoint.imag))) {
      svg.append(svgEl("circle", {cx: x(endpoint.real), cy: y(endpoint.imag), r: 4, fill: "none", stroke: "currentColor"}));
    }
    if (!domain && visible(x(0), y(0))) svg.append(svgEl("path", {d: "M-5 -5 L5 5 M-5 5 L5 -5",
      transform: `translate(${x(0)} ${y(0)})`, stroke: "currentColor", "stroke-width": 2, "data-critical-point": "origin"}));
    caption.textContent = `${name}. Setas indicam o percurso. Tracejado para ω negativo, pontilhado para o arco externo e laranja para desvios de polos. ${!domain && endpoint ? "Círculo no limite em alta frequência." : ""} ${nyquistFrequency !== null ? "π/Tₛ = " + fmt(nyquistFrequency) + " rad/s." : ""} ${clipped ? "Trechos fora da vista. Use Completo para ver toda a resposta." : ""}`;
  }
  svg.addEventListener("click", event => {
    const matrix = svg.getScreenCTM();
    if (!matrix || !samples.length) return;
    const click = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    const dist = (p: typeof samples[number]) => Math.hypot(p.x - click.x, p.y - click.y);
    const best = samples.reduce((a, b) => dist(a) < dist(b) ? a : b);
    const p = points[best.index], d = pieces.flatMap(piece => piece.domain)[best.index];
    selected.setAttribute("cx", String(best.x));
    selected.setAttribute("cy", String(best.y));
    svg.append(selected);
    const pair = (v: Point) => `(${fmt(v.real)}, ${fmt(v.imag)})`;
    tip.textContent = `${p.omega === null ? "" : "ω = " + fmt(p.omega) + " rad/s · "}${d ? variable + " = " + pair(d) + " → " : ""}${symbol} = ${pair(p)} · distância à origem = ${fmt(Math.hypot(p.real, p.imag))}`;
  });
  function control(key: string, text: string, action?: () => void) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "touch-control";
    button.dataset.mimoNyquist = key;
    button.textContent = text;
    if (!action) modeButtons.set(key, button);
    button.addEventListener("click", () => {
      if (action) action();
      else { mode = key; zoom = 1; panX = panY = 0; }
      draw();
    });
    bar.append(button);
  }
  control("focus", "Origem crítica");
  control("full", "Completo");
  control("curve", "Curva");
  if (pieces.every(p => p.domain.length === p.points.length)) {
    control("domain", `Caminho em ${variable}`);
    let arc = 0;
    pieces.forEach((p,i) => { if (p.kind === "indentation") control("arc" + i, `Desvio ${++arc}`); });
  }
  control("in", "Ampliar", () => {zoom = Math.min(zoom * 2, 1024);});
  control("out", "Reduzir", () => {zoom = Math.max(zoom / 2, 1 / 1024);});
  control("left", "←", () => {panX -= 0.2;});
  control("right", "→", () => {panX += 0.2;});
  control("up", "↑", () => {panY += 0.2;});
  control("down", "↓", () => {panY -= 0.2;});
  draw();
  figure.append(bar, svg, caption, tip);
  out.append(figure);
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = "Tabela acessível do Nyquist MIMO (amostra)";
  const table = document.createElement("table");
  table.className = "accessible-data-table";
  const heading = table.createTHead().insertRow();
  for (const label of ["ω (rad/s)", "Re", "Im"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = label;
    heading.append(th);
  }
  const body = table.createTBody();
  const shown = points.length <= 32 ? points : points.filter((_, i) =>
    i === points.length - 1 || i % Math.ceil(points.length / 30) === 0);
  for (const point of endpoint ? [...shown, endpoint] : shown) {
    const row = body.insertRow();
    for (const value of [point.omega === null ? point === endpoint ? "∞" : "—" : fmt(point.omega), fmt(point.real), fmt(point.imag)]) {
      row.insertCell().textContent = value;
    }
  }
  details.append(summary, table);
  out.append(details);
  return out;
}

export class MimoNyquistPanel {
  private readonly trigger: HTMLButtonElement | null;
  private readonly status: HTMLElement | null;
  private readonly output: HTMLElement | null;
  private readonly run: () => Promise<RpcResponse>;
  private readonly precision: () => number;
  private context = "";
  private generation = 0;

  constructor(
    root: HTMLElement,
    run: () => Promise<RpcResponse>,
    precision: () => number,
  ) {
    this.run = run;
    this.precision = precision;
    this.trigger = root.querySelector("#mimo-nyquist-run");
    this.status = root.querySelector("#mimo-nyquist-status");
    this.output = root.querySelector("#mimo-nyquist-output");
    this.trigger?.addEventListener("click", () => { void this.calculate(); });
  }

  updateContext(key: string): void {
    if (this.context === key) return;
    this.context = key;
    this.generation++;
    if (this.trigger) this.trigger.disabled = false;
    if (this.status) this.status.textContent = "Aguardando cálculo para a seleção atual.";
    this.output?.replaceChildren();
  }

  private async calculate(): Promise<void> {
    if (!this.trigger || !this.status || !this.output) return;
    const current = ++this.generation;
    this.trigger.disabled = true;
    this.status.textContent = "Calculando o contorno nominal…";
    this.output.replaceChildren();
    try {
      const reply = await this.run();
      if (current !== this.generation) return;
      if (!isPlainObject(reply.result)) {
        this.status.textContent = reply.error?.message ?? "O contorno nominal não pôde ser calculado.";
        return;
      }
      const d = reply.result;
      const f = typeof d.stability_verdict === "string" ? d.stability_verdict : "";
      const p = d.n_open_loop_unstable_poles, n = d.cw_encirclements_of_origin, z = d.estimated_closed_loop_unstable_poles;
      if ([p, n, z].every(v => typeof v === "number" && Number.isInteger(v)) &&
        (f === "stable_under_nyquist_criterion" || f === "unstable_under_nyquist_criterion")) {
        this.status.textContent = `Malha nominal ${z === 0 ? "internamente estável" : "instável"}: P = ${p}, N = ${n}, Z = ${z} (voltas horárias positivas; Z = P + N). A contagem amostrada concorda com os polos da realização interna. Não é um certificado de robustez.`;
      } else {
        this.status.textContent = Object.hasOwn(REASONS, f)
          ? REASONS[f as keyof typeof REASONS] : "Contagem inconclusiva.";
      }
      const segments = (Array.isArray(d.segments) ? d.segments : [])
        .filter(Array.isArray).map(raw => raw.map(parsePoint).filter((v): v is Point => v !== null));
      const symbol = reply.assumptions?.feedback_sign === "positive" ? "det(I − GK)" : "det(I + GK)";
      const edge = typeof d.nyquist_frequency === "number" && Number.isFinite(d.nyquist_frequency)
        ? d.nyquist_frequency : null;
      this.output.replaceChildren(determinantPlot(mimoContour(d.contour_segments, segments), parsePoint(d.limit_infinity), symbol, this.precision(), edge));
    } catch (err: unknown) {
      if (current === this.generation) this.status.textContent = err instanceof Error ? err.message : String(err);
    } finally {
      if (current === this.generation) this.trigger.disabled = false;
    }
  }
}
