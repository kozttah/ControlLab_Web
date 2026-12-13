import { formatNumericDisplay } from "../../app/accessibility.ts";
import { isPlainObject, type RpcResponse } from "../../bridge/protocol.ts";

interface Point {
  omega: number | null;
  real: number;
  imag: number;
}

const REASONS = {
  inconclusive_realization: "Curvas ilustrativas: use realizações em espaço de estados para conferir todos os modos internos da planta e do controlador.",
  inconclusive_boundary_poles: "Contagem inconclusiva: há polo ou singularidade no contorno, ou um modo perto da fronteira de estabilidade. Não foi feita indentação.",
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
    <button type="button" id="mimo-nyquist-run" class="touch-control">Calcular Nyquist MIMO</button>
    <p id="mimo-nyquist-status" aria-live="polite">Aguardando cálculo.</p>
    <div id="mimo-nyquist-output"></div>
  </details>`;
}

function determinantPlot(segments: Point[][], endpoint: Point | null, symbol: string, decimals: number, nyquistFrequency: number | null): DocumentFragment {
  const out = document.createDocumentFragment();
  const points = segments.flat();
  if (points.length === 0) {
    const p = document.createElement("p");
    p.textContent = "Nenhum ponto finito na faixa selecionada.";
    out.append(p);
    return out;
  }
  let extent = 0;
  for (const p of endpoint ? [...points, endpoint] : points) {
    extent = Math.max(extent, Math.abs(p.real), Math.abs(p.imag));
  }
  if (extent === 0) extent = 1;
  const x = (value: number): number => 244 + 130 * (value / extent);
  const y = (value: number): number => 160 - 130 * (value / extent);
  const fmt = (value: number): string => value !== 0 && (Math.abs(value) < 1e-5 || Math.abs(value) >= 1e6)
    ? value.toExponential(3).replace(".", ",") : formatNumericDisplay(value, decimals);
  const svgEl = <T extends keyof SVGElementTagNameMap>(name: T, attrs: Record<string, string | number>): SVGElementTagNameMap[T] => {
    const el = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, String(value));
    return el;
  };
  const svg = svgEl("svg", {
    viewBox: "0 0 488 322", width: "100%", role: "img",
    "aria-label": `Nyquist MIMO nominal: ${symbol}, ponto crítico na origem`,
  });
  svg.append(svgEl("path", {
    d: "M26 160 H462 M244 21 V299 M114 155 V165 M374 155 V165 M239 30 H249 M239 290 H249",
    stroke: "currentColor", "stroke-width": 1, opacity: ".55",
  }));
  for (const segment of segments) {
    if (!segment.length) continue;
    const negative = segment[0].omega !== null && segment[0].omega < 0;
    const stroke = negative ? "currentColor" : "var(--accent)";
    const points = segment.map((p, i) => `${i ? "L" : "M"}${x(p.real).toFixed(3)} ${y(p.imag).toFixed(3)}`).join(" ");
    svg.append(svgEl("path", {
      d: points, fill: "none", stroke, "stroke-width": 2.5,
      ...(negative ? { "stroke-dasharray": "6 4" } : {}),
    }));
    if (segment.length === 1) svg.append(svgEl("circle", {
      cx: x(segment[0].real), cy: y(segment[0].imag), r: 2.5, fill: stroke,
    }));
  }
  if (endpoint) svg.append(svgEl("circle", {
    cx: x(endpoint.real), cy: y(endpoint.imag), r: 4, fill: "none", stroke: "currentColor", "stroke-width": 1.3,
  }));
  svg.append(svgEl("path", { d: "M239 155 L249 165 M239 165 L249 155", stroke: "currentColor", "stroke-width": 2 }));
  for (const [tx, ty, l] of [[447, 147, "Re"], [255, 29, "Im"], [252, 180, "0"], [368, 180, fmt(extent)], [84, 180, fmt(-extent)]]) {
    const label = svgEl("text", { x: tx, y: ty, fill: "currentColor", "font-size": 15 });
    label.textContent = String(l);
    svg.append(label);
  }
  const figure = document.createElement("figure");
  const caption = document.createElement("figcaption");
  caption.textContent = `${symbol} no plano complexo. Traço contínuo: ω ≥ 0. Tracejado: ω < 0. ×: origem. ${endpoint ? "Círculo: limite em alta frequência, sem ligar artificialmente os extremos." : nyquistFrequency !== null ? `Contorno discreto até ±π/Tₛ (±${fmt(nyquistFrequency)} rad/s).` : "Limite em alta frequência indisponível."}`;
  figure.append(svg, caption);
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
    for (const value of [point.omega === null ? "∞" : fmt(point.omega), fmt(point.real), fmt(point.imag)]) {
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
      this.output.replaceChildren(determinantPlot(segments, parsePoint(d.limit_infinity), symbol, this.precision(), edge));
    } catch (err: unknown) {
      if (current === this.generation) this.status.textContent = err instanceof Error ? err.message : String(err);
    } finally {
      if (current === this.generation) this.trigger.disabled = false;
    }
  }
}
