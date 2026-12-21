import type { NyquistChartModel, NyquistContourSegment } from "../charts/scientific_chart.ts";

// Use the very same parameter samples as the mapped contour, including the
// shifted seam for a boundary pole at z = -1. Never infer a path from L.
export function renderNyquistDomain(model: NyquistChartModel): string {
  const pieces = model.contour?.segments;
  if (!pieces?.length || pieces.some(p => !p.domain_real?.length ||
    p.domain_real.length !== p.domain_imag?.length)) return "";
  const discrete = model.dt !== null;
  const variable = discrete ? "z" : "s";
  const arcs = pieces.filter(p => p.kind === "indentation");
  function diagram(parts: readonly NyquistContourSegment[], detail?: NyquistContourSegment) {
    const cx = detail?.pole_real ?? 0;
    const cy = detail?.pole_imag ?? 0;
    let radius = 0;
    for (const p of parts) {
      p.domain_real!.forEach((a, i) => {
        radius = Math.max(radius, Math.hypot(a - cx, p.domain_imag![i] - cy));
      });
    }
    if (!Number.isFinite(radius) || radius <= 0) return "";
    const k = 100 / radius;
    const origin = discrete || detail ? 160 : 106;
    const X = (x: number) => origin + k * (x - cx);
    const Y = (y: number) => 120 - k * (y - cy);
    const paths = parts.map(p => {
      const a = p.domain_real!, b = p.domain_imag!;
      const color = p.kind === "indentation" ? "#d97706" : "currentColor";
      const points = a.map((v,i) => X(v).toFixed(3) + "," + Y(b[i]).toFixed(3)).join(" ");
      let arrow = "";
      const m = Math.floor(a.length / 2);
      if (m && k * Math.hypot(a[0]-a[m],b[0]-b[m]) > 16) {
        const angle = Math.atan2(b[m-1]-b[m],a[m]-a[m-1])*180/Math.PI;
        arrow = `<path transform="translate(${X(a[m])} ${Y(b[m])}) rotate(${angle})" fill="${color}" d="M-6 -4L3 0L-6 4Z"/>`;
      }
      return `<polyline points="${points}" fill="none" stroke="${color}" stroke-width="2"/>${arrow}`;
    }).join("");
    const label = detail ? `Polo (${cx.toPrecision(4)}, ${cy.toPrecision(4)}) · raio ${radius.toPrecision(3)}` :
      `Plano ${variable} · ${discrete ? "|z| = 1" : "R = " + radius.toPrecision(4)}`;
    return `<svg role="img" aria-label="${label}" viewBox="0 0 320 260" width="320" style="max-width:100%;height:auto">
      <path d="M12 120H308M${origin} 8V230" stroke="currentColor" opacity=".32"/>
      ${paths}${detail ? '<path d="M155 115l10 10m-10 0l10 -10" stroke="currentColor" stroke-width="2"/>' : ""}
      <g fill="currentColor" font-size="12"><text x="284" y="114">Re</text><text x="${origin+7}" y="14">Im</text>
      <text text-anchor="middle" x="160" y="250">${label}</text></g></svg>`;
  }
  return `<details class="siso-domain"><summary>Contorno original no plano ${variable} e desvios (${arcs.length})</summary>
    <p>As setas indicam o percurso antes de aplicar L(${variable}). Os desvios em laranja excluem polos ${discrete ? "no círculo unitário" : "no eixo imaginário"}. Zeros de L não exigem desvio.</p>
    ${diagram(pieces)}${arcs.length ? "<p>Detalhes ampliados com eixos locais centrados em cada polo.</p>" + arcs.map(p => diagram([p], p)).join("") : ""}
    </details>`;
}
