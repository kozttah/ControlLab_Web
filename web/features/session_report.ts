/**
 * Gerador de Relatório Técnico Reproduzível da Sessão (HTML/PDF imprimível)
 * da Fase 14 (`WP-PH14-04-F8-PDC-UI-ID-PROMOTION-AND-DIDACTIC-UX`).
 *
 * - Função pura `buildSessionReportHtml(snapshot)` autocontida com CSS `@media print` A4;
 * - Sanitização estrita com `escapeHtml` em TODAS as strings dinâmicas ou derivadas do projeto;
 * - Zero `<script>`, zero manipuladores inline, zero dependências de rede ou servidor externo.
 *
 * 100% compatível com navegador, Node 24 TypeScript stripping, `erasableSyntaxOnly` e `verbatimModuleSyntax`.
 */

import { escapeHtml } from "../app/accessibility.ts";

export interface SessionReportSystemItem {
  readonly id: string;
  readonly revision: number;
  readonly kind: string;
  readonly domain: string;
  readonly dimensions: string;
  readonly summary?: string;
}

export interface SessionReportControllerItem {
  readonly id: string;
  readonly revision: number;
  readonly kind: string;
  readonly feedback_sign?: string;
  readonly gains_summary?: string;
  readonly summary?: string;
}

export interface SessionReportDatasetItem {
  readonly id: string;
  readonly revision: number;
  readonly samples?: number | null;
  readonly dt?: number | null;
  readonly summary?: string;
}

export interface SessionReportMetricPair {
  readonly label: string;
  readonly value: string;
}

export interface SessionReportCertificateItem {
  readonly section: string;
  readonly title: string;
  readonly status: string;
  readonly metrics: readonly SessionReportMetricPair[];
  readonly parameters?: Record<string, unknown>;
  readonly notes?: string;
}

export interface SessionReportSnapshot {
  readonly projectTitle: string;
  readonly projectId: string;
  readonly projectRevision: number;
  readonly generatedAtUtc: string;
  readonly appVersion?: string;
  readonly activeTab: string;
  readonly activeTabLabel?: string;
  readonly systems: readonly SessionReportSystemItem[];
  readonly controllers: readonly SessionReportControllerItem[];
  readonly datasets: readonly SessionReportDatasetItem[];
  readonly certificates: readonly SessionReportCertificateItem[];
}

export function buildSessionReportFilename(projectTitle: string): string {
  const slug = projectTitle
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64);
  return `${slug || "controllab"}-relatorio.html`;
}

function safeJsonText(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function renderSystemsTableHtml(systems: readonly SessionReportSystemItem[]): string {
  if (systems.length === 0) {
    return `<p class="empty-note">Nenhum sistema ou modelo registrado no Workspace.</p>`;
  }
  const rows = systems
    .map(
      (s) =>
        `<tr>` +
        `<td><code>${escapeHtml(s.id)}#r${escapeHtml(String(s.revision))}</code></td>` +
        `<td>${escapeHtml(s.kind)}</td>` +
        `<td>${escapeHtml(s.domain)}</td>` +
        `<td>${escapeHtml(s.dimensions)}</td>` +
        `<td>${escapeHtml(s.summary ?? "—")}</td>` +
        `</tr>`,
    )
    .join("");
  return [
    `<table>`,
    `<thead><tr><th>ID / Revisão</th><th>Tipo</th><th>Domínio</th><th>Dimensões</th><th>Resumo</th></tr></thead>`,
    `<tbody>${rows}</tbody>`,
    `</table>`,
  ].join("");
}

function renderControllersTableHtml(controllers: readonly SessionReportControllerItem[]): string {
  if (controllers.length === 0) {
    return `<p class="empty-note">Nenhum controlador registrado na sessão.</p>`;
  }
  const rows = controllers
    .map(
      (c) =>
        `<tr>` +
        `<td><code>${escapeHtml(c.id)}#r${escapeHtml(String(c.revision))}</code></td>` +
        `<td>${escapeHtml(c.kind)}</td>` +
        `<td>${escapeHtml(c.feedback_sign ?? "—")}</td>` +
        `<td><code>${escapeHtml(c.gains_summary ?? c.summary ?? "—")}</code></td>` +
        `</tr>`,
    )
    .join("");
  return [
    `<table>`,
    `<thead><tr><th>ID / Revisão</th><th>Tipo</th><th>Realimentação</th><th>Ganhos / Resumo</th></tr></thead>`,
    `<tbody>${rows}</tbody>`,
    `</table>`,
  ].join("");
}

function renderDatasetsTableHtml(datasets: readonly SessionReportDatasetItem[]): string {
  if (datasets.length === 0) {
    return `<p class="empty-note">Nenhum conjunto de dados (Dataset) registrado na sessão.</p>`;
  }
  const rows = datasets
    .map(
      (d) =>
        `<tr>` +
        `<td><code>${escapeHtml(d.id)}#r${escapeHtml(String(d.revision))}</code></td>` +
        `<td>${escapeHtml(d.samples !== null && d.samples !== undefined ? String(d.samples) : "N/D")}</td>` +
        `<td>${escapeHtml(d.dt !== null && d.dt !== undefined ? `${d.dt} s` : "N/D")}</td>` +
        `<td>${escapeHtml(d.summary ?? "—")}</td>` +
        `</tr>`,
    )
    .join("");
  return [
    `<table>`,
    `<thead><tr><th>ID / Revisão</th><th>Amostras</th><th>dt</th><th>Resumo</th></tr></thead>`,
    `<tbody>${rows}</tbody>`,
    `</table>`,
  ].join("");
}

function renderCertificatesHtml(certificates: readonly SessionReportCertificateItem[]): string {
  if (certificates.length === 0) {
    return `<p class="empty-note">Nenhum certificado de análise, síntese ou validação disponível nesta sessão.</p>`;
  }
  return certificates
    .map((cert) => {
      const metricsHtml =
        cert.metrics.length > 0
          ? `<dl class="metrics-grid">${cert.metrics
              .map(
                (m) =>
                  `<div class="metric-cell"><dt>${escapeHtml(m.label)}</dt><dd><code>${escapeHtml(m.value)}</code></dd></div>`,
              )
              .join("")}</dl>`
          : "";
      const paramsHtml =
        cert.parameters && Object.keys(cert.parameters).length > 0
          ? `<div class="params-block"><strong>Parâmetros registrados:</strong><pre>${escapeHtml(safeJsonText(cert.parameters))}</pre></div>`
          : "";
      const notesHtml = cert.notes
        ? `<p class="cert-notes">${escapeHtml(cert.notes)}</p>`
        : "";
      return [
        `<article class="cert-card">`,
        `<div class="cert-head">`,
        `<div><span class="cert-section">${escapeHtml(cert.section)}</span><h3>${escapeHtml(cert.title)}</h3></div>`,
        `<span class="status-pill">${escapeHtml(cert.status)}</span>`,
        `</div>`,
        metricsHtml,
        paramsHtml,
        notesHtml,
        `</article>`,
      ].join("");
    })
    .join("\n");
}

export function buildSessionReportHtml(snapshot: SessionReportSnapshot): string {
  const safeTitle = escapeHtml(snapshot.projectTitle || "Projeto ControlLab");
  const safeProjectId = escapeHtml(snapshot.projectId || "proj-controllab");
  const safeRevision = escapeHtml(String(snapshot.projectRevision));
  const safeGeneratedAt = escapeHtml(snapshot.generatedAtUtc);
  const safeVersion = escapeHtml(snapshot.appVersion ?? "ControlLab Web 1.0.0");
  const safeTab = escapeHtml(snapshot.activeTabLabel ?? snapshot.activeTab);

  return [
    `<!DOCTYPE html>`,
    `<html lang="pt-BR">`,
    `<head>`,
    `<meta charset="utf-8" />`,
    `<meta name="viewport" content="width=device-width, initial-scale=1" />`,
    `<title>Relatório Técnico — ${safeTitle}</title>`,
    `<style>`,
    `:root { --ink: #0f172a; --muted: #475569; --line: #cbd5e1; --bg-soft: #f8fafc; --accent: #0f4c81; }`,
    `* { box-sizing: border-box; }`,
    `body { margin: 0; padding: 24px; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; color: var(--ink); background: #ffffff; line-height: 1.45; }`,
    `.report-wrap { max-width: 960px; margin: 0 auto; }`,
    `.print-banner { background: var(--bg-soft); border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; margin-bottom: 16px; font-size: 0.9rem; color: var(--muted); }`,
    `header.report-header { border-bottom: 2px solid var(--accent); padding-bottom: 12px; margin-bottom: 20px; }`,
    `header.report-header h1 { margin: 0 0 6px 0; font-size: 1.55rem; color: var(--accent); }`,
    `.meta-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 8px 16px; font-size: 0.9rem; margin-top: 8px; }`,
    `.meta-item strong { color: var(--muted); font-weight: 600; }`,
    `section.report-section { margin: 22px 0; }`,
    `section.report-section h2 { font-size: 1.15rem; margin: 0 0 10px 0; padding-bottom: 4px; border-bottom: 1px solid var(--line); color: var(--accent); }`,
    `h3 { font-size: 1rem; margin: 4px 0 8px 0; }`,
    `table { width: 100%; border-collapse: collapse; margin: 8px 0 14px 0; font-size: 0.88rem; }`,
    `th, td { border: 1px solid var(--line); padding: 6px 8px; text-align: left; vertical-align: top; }`,
    `th { background: var(--bg-soft); font-weight: 600; }`,
    `code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.86em; }`,
    `pre { background: var(--bg-soft); border: 1px solid var(--line); border-radius: 6px; padding: 8px 10px; overflow-x: auto; font-size: 0.82rem; white-space: pre-wrap; word-break: break-word; }`,
    `.cert-card { border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; margin-bottom: 12px; break-inside: avoid; }`,
    `.cert-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 8px; }`,
    `.cert-section { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); font-weight: 600; }`,
    `.status-pill { display: inline-block; padding: 2px 8px; border-radius: 999px; border: 1px solid var(--accent); color: var(--accent); font-size: 0.8rem; font-weight: 600; }`,
    `.metrics-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 8px; margin: 8px 0; }`,
    `.metric-cell { background: var(--bg-soft); border: 1px solid var(--line); border-radius: 6px; padding: 6px 8px; }`,
    `.metric-cell dt { font-size: 0.78rem; color: var(--muted); margin: 0 0 2px 0; }`,
    `.metric-cell dd { margin: 0; font-weight: 600; }`,
    `.empty-note { color: var(--muted); font-style: italic; font-size: 0.9rem; }`,
    `.cert-notes { margin: 8px 0 0 0; font-size: 0.88rem; color: var(--muted); }`,
    `footer.report-footer { margin-top: 28px; padding-top: 10px; border-top: 1px solid var(--line); font-size: 0.8rem; color: var(--muted); }`,
    `@media print {`,
    `  @page { size: A4; margin: 16mm; }`,
    `  body { padding: 0; }`,
    `  .no-print { display: none !important; }`,
    `  table, .cert-card { break-inside: avoid; page-break-inside: avoid; }`,
    `}`,
    `</style>`,
    `</head>`,
    `<body>`,
    `<div class="report-wrap">`,
    `<div class="print-banner no-print">Relatório técnico autocontido gerado localmente pelo ControlLab Web. Para exportar em PDF A4, utilize <strong>Imprimir → Salvar como PDF</strong> no navegador.</div>`,
    `<header class="report-header">`,
    `<h1>${safeTitle}</h1>`,
    `<div class="meta-grid">`,
    `<div class="meta-item"><strong>Projeto ID:</strong> <code>${safeProjectId}</code></div>`,
    `<div class="meta-item"><strong>Revisão:</strong> <code>r${safeRevision}</code></div>`,
    `<div class="meta-item"><strong>Gerado em (UTC):</strong> <code>${safeGeneratedAt}</code></div>`,
    `<div class="meta-item"><strong>Versão:</strong> ${safeVersion}</div>`,
    `<div class="meta-item"><strong>Aba Ativa:</strong> ${safeTab}</div>`,
    `</div>`,
    `</header>`,
    `<section class="report-section" aria-label="Inventário do Workspace">`,
    `<h2>1. Inventário do Workspace</h2>`,
    `<h3>Sistemas e Modelos (${snapshot.systems.length})</h3>`,
    renderSystemsTableHtml(snapshot.systems),
    `<h3>Controladores (${snapshot.controllers.length})</h3>`,
    renderControllersTableHtml(snapshot.controllers),
    `<h3>Conjuntos de Dados / Datasets (${snapshot.datasets.length})</h3>`,
    renderDatasetsTableHtml(snapshot.datasets),
    `</section>`,
    `<section class="report-section" aria-label="Certificados e Análises da Sessão">`,
    `<h2>2. Certificados Numéricos, Análises e Parâmetros</h2>`,
    renderCertificatesHtml(snapshot.certificates),
    `</section>`,
    `<footer class="report-footer">Documento passivo gerado localmente sem dependências externas (${safeVersion} · ${safeGeneratedAt}).</footer>`,
    `</div>`,
    `</body>`,
    `</html>`,
  ].join("\n");
}
