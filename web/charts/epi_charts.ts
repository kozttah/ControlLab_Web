/**
 * Visualizações didáticas e acessíveis do método EPI WebGPU (F8 — WP-EPI-26).
 *
 * Implementadas com SVG nativo (`createElementNS`) e tabelas acessíveis
 * sob `<details>` — zero uso de `innerHTML` ou DOM sinks.
 */

import { element, show } from "../app/optimal_control_ui_util.ts";
import type { EpiHistoryEntry, EpiWorkbenchSelectorMode } from "../worker/epi/index.mjs";
import type {
  EpiNormalizedRun,
  EpiSelectorComparisonResult,
} from "../worker/epi_protocol.ts";
import { describeEpiSelector } from "../features/optimal_control/epi_record.ts";

const SVG_NS = "http://www.w3.org/2000/svg";
const W = 640;
const H = 250;
const LEFT = 72;
const RIGHT = 24;
const TOP = 24;
const BOTTOM = 48;

function svgNode(
  doc: Document,
  tag: string,
  attrs: Record<string, string | number>,
  text?: string,
): SVGElement {
  const node = doc.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  if (text !== undefined) node.textContent = text;
  return node;
}

function accessibleTable(
  doc: Document,
  captionText: string,
  headers: readonly string[],
  rows: readonly (readonly string[])[],
): HTMLElement {
  const details = element(doc, "details");
  details.append(element(doc, "summary", "Dados acessíveis do gráfico"));
  const wrap = element(doc, "div", undefined, "accessible-table-container optimal-table");
  const table = element(doc, "table", undefined, "accessible-data-table");
  table.append(element(doc, "caption", captionText));
  const theadRow = table.createTHead().insertRow();
  for (const h of headers) {
    const th = element(doc, "th", h);
    th.scope = "col";
    theadRow.append(th);
  }
  const tbody = table.createTBody();
  for (const row of rows) {
    const tr = tbody.insertRow();
    for (const cell of row) {
      tr.insertCell().textContent = cell;
    }
  }
  wrap.append(table);
  details.append(wrap);
  return details;
}

/**
 * Evolução do custo físico da campeã ao longo das gerações do EPI,
 * destacando visualmente as gerações em que houve melhoria aceita.
 */
export function epiCostEvolutionChart(
  doc: Document,
  history: readonly EpiHistoryEntry[],
): HTMLElement {
  const section = element(doc, "section", undefined, "epi-chart-section");
  const title = "Evolução do custo físico da campeã (EPI)";
  section.append(element(doc, "h4", title));
  if (history.length === 0) {
    section.append(element(doc, "p", "Sem histórico de gerações registrado."));
    return section;
  }

  const validPhys = history.map((h) => h.champMeanPhys).filter((v) => Number.isFinite(v));
  const yMinRaw = validPhys.length > 0 ? Math.min(...validPhys) : 0;
  const yMaxRaw = validPhys.length > 0 ? Math.max(...validPhys) : 1;
  const pad = Math.max(1e-6, (yMaxRaw - yMinRaw) * 0.12);
  const yMin = Math.max(0, yMinRaw - pad);
  const yMax = yMaxRaw + pad;
  const xMin = history[0].gen;
  const xMax = Math.max(xMin + 1, history[history.length - 1].gen);

  const sx = (v: number) => LEFT + ((W - LEFT - RIGHT) * (v - xMin)) / (xMax - xMin || 1);
  const sy = (v: number) => H - BOTTOM - ((H - BOTTOM - TOP) * (v - yMin)) / (yMax - yMin || 1);

  const svg = svgNode(doc, "svg", {
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": title,
    class: "optimal-plot epi-cost-plot",
  });
  svg.append(
    svgNode(doc, "path", {
      d: `M${LEFT} ${TOP}V${H - BOTTOM}H${W - RIGHT}`,
      fill: "none",
      stroke: "currentColor",
    }),
  );

  const pts = history
    .filter((h) => Number.isFinite(h.champMeanPhys))
    .map((h) => `${sx(h.gen).toFixed(1)},${sy(h.champMeanPhys).toFixed(1)}`);
  if (pts.length > 1) {
    svg.append(
      svgNode(doc, "polyline", {
        points: pts.join(" "),
        fill: "none",
        class: "optimal-series",
        "vector-effect": "non-scaling-stroke",
      }),
    );
  }
  for (const h of history) {
    if (!Number.isFinite(h.champMeanPhys)) continue;
    svg.append(
      svgNode(doc, "circle", {
        cx: sx(h.gen),
        cy: sy(h.champMeanPhys),
        r: h.accepted ? 4.5 : 2.5,
        class: h.accepted ? "epi-accepted-point" : "optimal-point",
      }),
    );
  }

  const labels: readonly [number, number, string, string][] = [
    [LEFT, H - BOTTOM + 20, `Gen ${xMin}`, "start"],
    [W - RIGHT, H - BOTTOM + 20, `Gen ${history[history.length - 1].gen}`, "end"],
    [LEFT - 8, TOP + 4, show(yMax), "end"],
    [LEFT - 8, H - BOTTOM, show(yMin), "end"],
    [W / 2, H - 6, "Geração", "middle"],
    [LEFT, 15, "Custo médio J (campeã)", "start"],
  ];
  for (const [px, py, txt, anchor] of labels) {
    svg.append(
      svgNode(doc, "text", { x: px, y: py, "text-anchor": anchor, fill: "currentColor" }, txt),
    );
  }

  section.append(
    svg,
    element(
      doc,
      "p",
      "Pontos destacados indicam gerações com melhoria aceita da campeã. O histórico é empírico e não certifica otimalidade global.",
    ),
    accessibleTable(
      doc,
      title,
      ["Geração", "J físico (campeã)", "V̄ harmônico (campeã)", "Taxa de chegada (%)", "Melhoria aceita"],
      history.map((h) => [
        String(h.gen),
        show(h.champMeanPhys),
        show(h.champMeanV),
        show(h.champArrival * 100),
        h.accepted ? "Sim" : "Não",
      ]),
    ),
  );
  return section;
}

/**
 * Linha do tempo didática mostrando o especialista ativo ao longo do tempo
 * e destacando explicitamente os instantes de chaveamento.
 */
export function epiActiveSpecialistChart(
  doc: Document,
  run: EpiNormalizedRun,
  actorIds: readonly string[],
  dt: number,
): HTMLElement {
  const section = element(doc, "section", undefined, "epi-chart-section");
  const title = `Especialista ativo e instantes de chaveamento · Partida ${run.originIndex + 1}`;
  section.append(element(doc, "h4", title));
  if (run.actorTimeline.length === 0) {
    section.append(element(doc, "p", "Trajetória sem passos de controle registrados."));
    return section;
  }

  const uniqueActors = actorIds.length > 0 ? [...actorIds] : Array.from(new Set(run.actorTimeline));
  const actorIndex = new Map(uniqueActors.map((id, idx) => [id, idx]));
  const nActors = Math.max(1, uniqueActors.length);
  const steps = run.actorTimeline.length;
  const maxTime = Math.max(dt, steps * dt);
  const chartH = Math.max(190, 96 + nActors * 24);
  const leftPad = 112;
  const endX = W - RIGHT;
  const endY = chartH - BOTTOM;

  const sx = (t: number) => leftPad + ((endX - leftPad) * t) / (maxTime || 1);
  const sy = (idx: number) =>
    nActors === 1 ? (TOP + endY) / 2 : endY - ((endY - TOP) * idx) / (nActors - 1);

  const svg = svgNode(doc, "svg", {
    viewBox: `0 0 ${W} ${chartH}`,
    role: "img",
    "aria-label": title,
    class: "optimal-plot epi-specialist-plot",
  });

  // Faixas horizontais e rótulos por especialista
  uniqueActors.forEach((id, idx) => {
    const py = sy(idx);
    svg.append(
      svgNode(doc, "line", {
        x1: leftPad,
        x2: endX,
        y1: py,
        y2: py,
        class: "optimal-time-grid",
        "aria-hidden": "true",
      }),
    );
    const displayLabel = idx === 0 ? `${id} (campeã)` : id;
    svg.append(
      svgNode(
        doc,
        "text",
        { x: leftPad - 8, y: py + 4, "text-anchor": "end", fill: "currentColor" },
        displayLabel,
      ),
    );
  });

  svg.append(
    svgNode(doc, "path", {
      d: `M${leftPad} ${TOP}V${endY}H${endX}`,
      fill: "none",
      stroke: "currentColor",
    }),
  );

  // Traçado em degrau do especialista ativo
  const stepPoints: string[] = [];
  for (let i = 0; i < steps; i++) {
    const idx = actorIndex.get(run.actorTimeline[i]) ?? 0;
    const t0 = i * dt;
    const t1 = (i + 1) * dt;
    stepPoints.push(`${sx(t0).toFixed(1)},${sy(idx).toFixed(1)}`);
    stepPoints.push(`${sx(t1).toFixed(1)},${sy(idx).toFixed(1)}`);
  }
  svg.append(
    svgNode(doc, "polyline", {
      points: stepPoints.join(" "),
      fill: "none",
      class: "optimal-series",
      "vector-effect": "non-scaling-stroke",
    }),
  );

  // Marcadores explícitos nos instantes de chaveamento
  for (const swStep of run.switchSteps) {
    const tx = sx(swStep * dt);
    const nextIdx = actorIndex.get(run.actorTimeline[swStep]) ?? 0;
    svg.append(
      svgNode(doc, "line", {
        x1: tx,
        x2: tx,
        y1: TOP,
        y2: endY,
        class: "epi-switch-marker",
        "stroke-dasharray": "4 3",
      }),
    );
    svg.append(
      svgNode(doc, "circle", {
        cx: tx,
        cy: sy(nextIdx),
        r: 4.5,
        class: "epi-accepted-point",
      }),
    );
  }

  const axisLabels: readonly [number, number, string, string][] = [
    [leftPad, endY + 20, "0", "start"],
    [endX, endY + 20, show(maxTime), "end"],
    [(leftPad + endX) / 2, chartH - 6, "tempo (s)", "middle"],
  ];
  for (const [px, py, txt, anchor] of axisLabels) {
    svg.append(
      svgNode(doc, "text", { x: px, y: py, "text-anchor": anchor, fill: "currentColor" }, txt),
    );
  }

  const switchNote =
    run.switchSteps.length === 0
      ? "Nenhum chaveamento ocorreu após o passo inicial nesta trajetória."
      : `${run.switchSteps.length} chaveamento(s) nos instantes t = ${run.switchSteps
          .map((s) => `${show(s * dt)} s`)
          .join(", ")}.`;

  section.append(
    svg,
    element(doc, "p", switchNote),
    accessibleTable(
      doc,
      title,
      ["Passo", "Tempo (s)", "Região", "Especialista ativo", "Chaveamento"],
      run.actorTimeline.map((actor, i) => [
        String(i),
        show(i * dt),
        String(run.regionTimeline[i] ?? 0),
        actor,
        run.switchSteps.includes(i) ? "Sim" : "Não",
      ]),
    ),
  );
  return section;
}

/**
 * Comparação visual e tabular dos seletores EPI sobre a(s) mesma(s) condição(ões) inicial(is),
 * sem retreinamento.
 */
export function epiSelectorComparisonChart(
  doc: Document,
  comparison: EpiSelectorComparisonResult,
): HTMLElement {
  const section = element(doc, "section", undefined, "epi-chart-section epi-comparison-section");
  const title = "Comparação de seletores sobre o mesmo arquivo (sem retreinamento)";
  section.append(
    element(doc, "h4", title),
    element(
      doc,
      "p",
      `Avaliação sobre ${comparison.totalOrigins} condição(ões) inicial(is). Os ganhos percentuais em relação à campeã são calculados apenas sobre o conjunto comparável de partidas com chegada em ambos os modos.`,
    ),
  );

  const validCosts = comparison.entries
    .map((e) => e.meanCostArrived)
    .filter((v): v is number => v !== null && Number.isFinite(v));
  const maxCost = validCosts.length > 0 ? Math.max(...validCosts) : 1;

  if (comparison.entries.length > 0) {
    const barH = 26;
    const gap = 10;
    const chartH = TOP + BOTTOM + comparison.entries.length * (barH + gap);
    const labelW = 160;
    const barAreaW = W - labelW - 90;
    const svg = svgNode(doc, "svg", {
      viewBox: `0 0 ${W} ${chartH}`,
      role: "img",
      "aria-label": title,
      class: "optimal-plot epi-comparison-plot",
    });

    comparison.entries.forEach((entry, idx) => {
      const y = TOP + idx * (barH + gap);
      const meta = describeEpiSelector(entry.mode as EpiWorkbenchSelectorMode);
      svg.append(
        svgNode(
          doc,
          "text",
          { x: labelW - 8, y: y + 17, "text-anchor": "end", fill: "currentColor" },
          meta.shortLabel,
        ),
      );
      const frac =
        entry.meanCostArrived !== null && maxCost > 0
          ? Math.max(0.02, entry.meanCostArrived / maxCost)
          : 0;
      svg.append(
        svgNode(doc, "rect", {
          x: labelW,
          y: y + 3,
          width: Math.max(2, frac * barAreaW),
          height: barH - 6,
          rx: 3,
          class: entry.mode === "champ" ? "epi-bar-champ" : "epi-bar-selector",
        }),
      );
      const valLabel =
        entry.meanCostArrived !== null
          ? `J=${show(entry.meanCostArrived)}`
          : "sem chegada";
      svg.append(
        svgNode(
          doc,
          "text",
          { x: labelW + frac * barAreaW + 6, y: y + 17, "text-anchor": "start", fill: "currentColor" },
          valLabel,
        ),
      );
    });
    section.append(svg);
  }

  const wrap = element(doc, "div", undefined, "accessible-table-container optimal-table");
  const table = element(doc, "table", undefined, "accessible-data-table");
  table.append(element(doc, "caption", title));
  const head = table.createTHead().insertRow();
  for (const h of [
    "Seletor",
    "Chegadas",
    "Permanência estrita",
    "Custo médio (chegadas)",
    "Δ vs campeã (%)",
    "Trocas iniciais",
    "Chaveamentos",
    "Tempo (ms)",
  ]) {
    const th = element(doc, "th", h);
    th.scope = "col";
    head.append(th);
  }
  const tbody = table.createTBody();
  for (const entry of comparison.entries) {
    const meta = describeEpiSelector(entry.mode as EpiWorkbenchSelectorMode);
    const tr = tbody.insertRow();
    const cells = [
      meta.shortLabel,
      `${entry.arrivedCount}/${comparison.totalOrigins}`,
      `${entry.stayStrictCount}/${comparison.totalOrigins}`,
      entry.meanCostArrived !== null ? show(entry.meanCostArrived) : "—",
      entry.deltaVsChampionPct !== null ? `${entry.deltaVsChampionPct >= 0 ? "+" : ""}${show(entry.deltaVsChampionPct)}%` : "—",
      String(entry.totalInitialChanges),
      String(entry.totalSwitches),
      show(entry.elapsedMs),
    ];
    for (const c of cells) tr.insertCell().textContent = c;
  }
  wrap.append(table);
  section.append(wrap);
  return section;
}
