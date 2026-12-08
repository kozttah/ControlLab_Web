/** Declarative Workspace Dock markup. Runtime state and DOM bindings live in workspace_dock.ts. */
import { EXAMPLE_PROJECT_CATALOG } from "../storage/example_gallery.ts";
import { escapeHtml } from "./accessibility.ts";
import { renderPhase17LoopModalHtml } from "./phase17_loop.ts";

interface DockPresetSpec {
  id: string;
  label: string;
  A: number[][];
  B: number[][];
  C: number[][];
  D: number[][];
  dt: number | null;
}

export const DOCK_SS_PRESETS: Record<string, DockPresetSpec> = {
  double_integrator: {
    id: "double_integrator",
    label: "Integrador Duplo (2×1)",
    A: [[0, 1], [0, 0]],
    B: [[0], [1]],
    C: [[1, 0]],
    D: [[0]],
    dt: null,
  },
  mass_spring_damper: {
    id: "mass_spring_damper",
    label: "Massa-Mola-Amortecedor (2×1)",
    A: [[0, 1], [-2, -0.5]],
    B: [[0], [1]],
    C: [[1, 0]],
    D: [[0]],
    dt: null,
  },
};

export function formatDockObjectDisplayName(id: string): string {
  if (id === "plant-double-integrator" || id === "double-integrator") {
    return "Integrador Duplo 1/s²";
  }
  if (id === "ss-double_integrator") {
    return "Integrador Duplo (SS)";
  }
  if (id === "mass-spring-damper" || id === "ss-mass_spring_damper") {
    return "Massa-Mola-Amortecedor";
  }
  if (id === "first-order-stable") {
    return "1ª Ordem Estável 2/(s+3)";
  }
  if (id === "mimo-2x2-coupled" || id === "ss-mimo-distillation-2x2") {
    return "Planta MIMO 2×2 Acoplada";
  }
  if (id === "poly-2v-demo") {
    return "Politópico 2 Vértices (±15%)";
  }
  if (id === "ts-unmeasured-2r-demo") {
    return "Takagi-Sugeno 2 Regras (Não Medida)";
  }
  if (id.startsWith("ctrl-sf-") || id.startsWith("ctrl-lqr-") || id.startsWith("K_lqr_")) {
    return "Controlador LQR";
  }
  if (id.startsWith("pdc-")) {
    return "Controlador PDC";
  }
  if (id.startsWith("obs-ts-")) {
    return "Observador TS";
  }
  if (id.startsWith("obs-")) {
    return "Observador de Estados";
  }
  if (id.startsWith("ctrl-lqg-")) {
    return "Controlador LQG";
  }
  if (id.startsWith("ctrl-hinf-")) {
    return "Controlador H∞";
  }
  if (id === "ds-b-arx-prbs-train") {
    return "Dataset PRBS (Treino)";
  }
  if (id === "ds-b-arx-prbs-val") {
    return "Dataset PRBS (Holdout)";
  }
  if (id === "ds-b-arx-prbs") {
    return "Dataset PRBS (Benchmark)";
  }
  return id;
}

export function renderDockCardTitleHtml(id: string, revision: number | null): string {
  const friendly = formatDockObjectDisplayName(id);
  const revSuffix = revision !== null ? `#r${revision}` : "";
  const techRef = `${id}${revSuffix}`;
  if (friendly !== id) {
    return `<span class="dock-item-name">${escapeHtml(friendly)}</span> <small class="dock-item-ref">${escapeHtml(techRef)}</small>`;
  }
  return `<span class="dock-item-name">${escapeHtml(id)}</span>${revSuffix ? ` <small class="dock-item-ref">${escapeHtml(revSuffix)}</small>` : ""}`;
}

export function renderWorkspaceDockHtml(): string {
  return [
    `<aside id="workspace-dock-aside" class="workspace-dock" aria-label="Workspace da Sessão">`,
    `<div class="dock-header">`,
    `<h2 class="dock-title">Workspace</h2>`,
    `<div class="dock-header-actions">`,
    `<button type="button" id="btn-dock-clear-workspace" class="touch-control btn-secondary btn-small" data-action="dock-clear-workspace" title="Limpar todos os objetos registrados da sessão">Limpar</button>`,
    `<button type="button" id="btn-open-new-object-modal" class="touch-control btn-primary btn-small" data-action="open-new-object-modal">+ Novo</button>`,
    `</div>`,
    `</div>`,
    `<div class="dock-examples-bar" aria-label="Exemplos rápidos">`,
    `<select id="dock-example-select" class="touch-control dock-preset-select" aria-label="Selecionar sistema de exemplo">`,
    `<option value="double_integrator">Integrador Duplo 1/s² (SS)</option>`,
    `<option value="mass_spring_damper">Massa-Mola-Amortecedor (TF)</option>`,
    `<option value="first_order_delay">1ª Ordem Estável 2/(s+3) (TF)</option>`,
    `<option value="mimo_2x2">Planta MIMO 2×2 Acoplada (SS)</option>`,
    `<option value="polytopic_2v">Politópico 2 Vértices ±15%</option>`,
    `<option value="ts_unmeasured_2r">Takagi-Sugeno 2 Regras com Premissa Não Medida</option>`,
    `<option value="prbs_dataset">Dataset PRBS Treino/Holdout</option>`,
    `</select>`,
    `<button type="button" id="btn-dock-load-example" class="touch-control btn-secondary btn-small" data-action="dock-load-example">Carregar Exemplo</button>`,
    `<button type="button" id="btn-workspace-examples" class="touch-control btn-primary btn-small" data-action="open-workspace-examples">Exemplos Prontos</button>`,
    `</div>`,
    `<div class="dock-tools-bar" aria-label="Ferramentas de composição e importação passiva">`,
    `<button type="button" id="btn-workspace-interconnect" class="touch-control btn-secondary btn-small" data-action="open-workspace-interconnect">Interconectar</button>`,
    `<button type="button" id="btn-workspace-compare" class="touch-control btn-secondary btn-small">Comparar controladores</button>`,
    `<button type="button" id="btn-workspace-loop" class="touch-control btn-secondary btn-small">Ver malha fechada</button>`,
    `<button type="button" id="btn-workspace-import-pvm" class="touch-control btn-secondary btn-small" data-action="open-workspace-import-pvm">Importar .pvm</button>`,
    `</div>`,
    `<div id="workspace-dock-content" class="dock-content"></div>`,
    `</aside>`,
  ].join("\n");
}

export function renderWorkspaceInterconnectModalHtml(): string {
  return [
    `<section id="workspace-interconnect-modal" class="modal-dialog workspace-tool-modal" role="dialog" aria-modal="true" aria-labelledby="workspace-interconnect-modal-title" hidden>`,
    `<div class="modal-header">`,
    `<h2 id="workspace-interconnect-modal-title">Interconexão de Sistemas</h2>`,
    `<button type="button" id="workspace-interconnect-modal-close" class="touch-control btn-secondary btn-small" data-action="close-workspace-interconnect">Fechar</button>`,
    `</div>`,
    `<p class="json-format-hint">Componha dois modelos do Workspace em série, paralelo ou realimentação, ou combine um PDC e um observador TS.</p>`,
    `<div class="typed-tf-builder-grid">`,
    `<div class="tool-field"><label id="interconnect-model-a-label" for="interconnect-model-a">Modelo A / Planta</label><select id="interconnect-model-a" class="touch-control" aria-label="Selecionar Modelo A para interconexão"></select></div>`,
    `<div class="tool-field"><label id="interconnect-model-b-label" for="interconnect-model-b">Modelo B / Controlador</label><select id="interconnect-model-b" class="touch-control" aria-label="Selecionar Modelo B ou Controlador para interconexão"></select></div>`,
    `<div class="tool-field"><label for="interconnect-scheme">Esquema de Interconexão</label><select id="interconnect-scheme" class="touch-control" aria-label="Esquema de interconexão"><option value="series">Série (Cascata)</option><option value="parallel">Paralelo (Soma)</option><option value="feedback">Realimentação (Malha Fechada)</option><option value="pdc_observer_nonlinear">Compor PDC + Observador TS (não linear)</option><option value="pdc_observer">PDC + Observador TS (prévia nominal)</option></select></div>`,
    `<div id="interconnect-feedback-sign-wrap" class="tool-field" hidden><label for="interconnect-feedback-sign">Sinal de Realimentação</label><select id="interconnect-feedback-sign" class="touch-control" aria-label="Sinal da realimentação"><option value="negative">Negativa (u = r − y)</option><option value="positive">Positiva (u = r + y)</option></select></div>`,
    `<div class="tool-field"><label for="interconnect-output-id">ID do modelo resultante (opcional)</label><input id="interconnect-output-id" type="text" class="touch-control" placeholder="ex: cl-interconectado" aria-label="ID opcional do modelo composto" /></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-interconnect-run" class="touch-control btn-primary" data-action="interconnect-run">Interconectar e Registrar</button>`,
    `</div>`,
    `<div id="interconnect-ts-warning" class="warning-callout" role="note" hidden>Para sistemas TS ou não lineares, o princípio da separação não garante estabilidade da composição. Na prévia nominal as regras agendadas não são executadas.</div>`,
    `<div id="interconnect-result" class="workspace-modal-result" role="status" aria-live="polite"></div>`,
    `</section>`,
    renderPhase17LoopModalHtml(),
  ].join("\n");
}

export function renderWorkspaceImportPvmModalHtml(): string {
  return [
    `<section id="workspace-import-pvm-modal" class="modal-dialog workspace-tool-modal" role="dialog" aria-modal="true" aria-labelledby="workspace-import-pvm-modal-title" hidden>`,
    `<div class="modal-header">`,
    `<h2 id="workspace-import-pvm-modal-title">Importar Arquivo .pvm (Passivo · ADR-013)</h2>`,
    `<button type="button" id="workspace-import-pvm-modal-close" class="touch-control btn-secondary btn-small" data-action="close-workspace-import-pvm">Fechar</button>`,
    `</div>`,
    `<div id="pvm-import-passive-notice" class="warning-callout" role="note">`,
    `<strong>Importação Estritamente Passiva (ADR-013):</strong> Todo código embutido em <code>codeContext.code</code> é tratado exclusivamente como texto/dados inertes e <strong>NUNCA é executado</strong> (<code>code_executed: false</code>).`,
    `</div>`,
    `<div class="tool-field"><label for="pvm-import-file">Carregar arquivo .pvm ou .json</label><input type="file" id="pvm-import-file" accept=".pvm,.json" class="touch-control" aria-label="Carregar arquivo .pvm passivo do computador" /></div>`,
    `<div class="tool-field"><label for="pvm-import-textarea">Ou cole o conteúdo JSON do arquivo .pvm</label><textarea id="pvm-import-textarea" class="touch-control" rows="6" spellcheck="false" placeholder='{"version":"1.0.0","metadata":{"name":"Planta"},"graph":{"nodes":[],"connections":[]},"codeContext":{"code":""}}' aria-label="Conteúdo JSON do arquivo .pvm"></textarea></div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-pvm-inspect" class="touch-control btn-secondary" data-action="pvm-inspect">Inspecionar .pvm (Passivo)</button>`,
    `<button type="button" id="btn-pvm-extract-lti" class="touch-control btn-primary" data-action="pvm-extract-lti">Extrair Modelo LTI para Workspace</button>`,
    `</div>`,
    `<div id="pvm-import-result" class="workspace-modal-result" role="status" aria-live="polite"></div>`,
    `</section>`,
  ].join("\n");
}

export function renderWorkspaceExamplesModalHtml(): string {
  const cardsHtml = EXAMPLE_PROJECT_CATALOG.map((entry) => {
    const tagsHtml = entry.domain_tags
      .map((tag) => `<span class="badge">${escapeHtml(tag)}</span>`)
      .join(" ");
    const tabsHtml = entry.target_tabs
      .map((tab) => `<code>${escapeHtml(tab)}</code>`)
      .join(", ");
    return [
      `<article class="example-gallery-card subcard" data-example-id="${escapeHtml(entry.id)}">`,
      `<div class="example-gallery-card-head">`,
      `<h3>${escapeHtml(entry.title)}</h3>`,
      `<div class="example-gallery-tags">${tagsHtml}</div>`,
      `</div>`,
      `<p class="example-gallery-summary">${escapeHtml(entry.summary)}</p>`,
      `<div class="example-gallery-card-foot">`,
      `<small class="example-gallery-tabs">Abas: ${tabsHtml}</small>`,
      `<button type="button" id="btn-load-gallery-${escapeHtml(entry.id)}" class="touch-control btn-primary btn-small" data-action="load-gallery-example" data-example-id="${escapeHtml(entry.id)}">Carregar em 1 Clique</button>`,
      `</div>`,
      `</article>`,
    ].join("");
  }).join("\n");

  return [
    `<section id="workspace-examples-modal" class="modal-dialog examples-gallery-modal" role="dialog" aria-modal="true" aria-labelledby="workspace-examples-modal-title" hidden>`,
    `<div class="modal-header">`,
    `<h2 id="workspace-examples-modal-title">Galeria de Exemplos Prontos (.ctrlab)</h2>`,
    `<button type="button" id="workspace-examples-modal-close" class="touch-control btn-secondary btn-small" data-action="close-workspace-examples">Fechar</button>`,
    `</div>`,
    `<p class="json-format-hint">Projetos didáticos validados carregados de forma estritamente passiva via <code>io.import_ctrlab</code> (sem execução de código externo).</p>`,
    `<div id="workspace-examples-confirm-bar" class="warning-callout examples-confirm-bar" role="alertdialog" aria-labelledby="workspace-examples-confirm-text" hidden>`,
    `<p id="workspace-examples-confirm-text"></p>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-workspace-examples-confirm-proceed" class="touch-control btn-primary btn-small" data-action="confirm-gallery-load">Substituir Workspace e Carregar</button>`,
    `<button type="button" id="btn-workspace-examples-confirm-cancel" class="touch-control btn-secondary btn-small" data-action="cancel-gallery-load">Cancelar</button>`,
    `</div>`,
    `</div>`,
    `<p id="workspace-examples-status" role="status" aria-live="polite"></p>`,
    `<div id="workspace-examples-list" class="examples-gallery-grid">${cardsHtml}</div>`,
    `</section>`,
  ].join("\n");
}

export function renderNewObjectModalHtml(): string {
  const presetOpts = Object.values(DOCK_SS_PRESETS)
    .map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.label)}</option>`)
    .join("");
  return [
    `<section id="workspace-new-object-modal" class="modal-dialog new-object-modal" role="dialog" aria-modal="true" aria-labelledby="new-object-modal-title" hidden>`,
    `<div class="modal-header">`,
    `<h2 id="new-object-modal-title">Novo Ativo no Workspace</h2>`,
    `<button type="button" id="new-object-modal-close" class="touch-control btn-secondary btn-small" data-action="close-new-object-modal">Fechar</button>`,
    `</div>`,
    `<div class="new-object-mode-bar" role="tablist" aria-label="Tipo de ativo">`,
    `<button type="button" id="btn-new-mode-tf" class="touch-control btn-primary btn-small" data-new-mode="tf">Função de Transferência</button>`,
    `<button type="button" id="btn-new-mode-ss" class="touch-control btn-secondary btn-small" data-new-mode="ss">Espaço de Estados</button>`,
    `<button type="button" id="btn-new-mode-polytopic" class="touch-control btn-secondary btn-small" data-new-mode="polytopic">Politópico Incerto</button>`,
    `<button type="button" id="btn-new-mode-ts" class="touch-control btn-secondary btn-small" data-new-mode="ts">Takagi-Sugeno (TS)</button>`,
    `<button type="button" id="btn-new-mode-csv" class="touch-control btn-secondary btn-small" data-new-mode="csv">Série Temporal (CSV)</button>`,
    `</div>`,
    `<div id="new-object-modal-error" class="field-error" role="alert" hidden></div>`,

    `<div id="new-obj-panel-tf" class="new-obj-panel">`,
    `<div class="typed-tf-builder-grid">`,
    `<div class="tool-field"><label for="new-tf-id">ID do modelo</label><input id="new-tf-id" type="text" class="touch-control" value="tf-planta" /></div>`,
    `<div class="tool-field"><label for="new-tf-num">Numerador (ordem decrescente, separado por espaços)</label><input id="new-tf-num" type="text" class="touch-control" value="1" /></div>`,
    `<div class="tool-field"><label for="new-tf-den">Denominador (ordem decrescente)</label><input id="new-tf-den" type="text" class="touch-control" value="1 1" /></div>`,
    `<div class="tool-field"><label for="new-tf-dt">dt (vazio = contínuo)</label><input id="new-tf-dt" type="text" inputmode="decimal" data-decimal min="0" step="any" placeholder="contínuo" class="touch-control" /></div>`,
    `</div>`,
    `<div class="panel-actions"><button type="button" id="btn-new-tf-submit" class="touch-control btn-primary" data-action="submit-new-tf">Criar Função de Transferência</button></div>`,
    `</div>`,

    `<div id="new-obj-panel-ss" class="new-obj-panel" hidden>`,
    `<div class="panel-actions">`,
    `<label for="new-ss-preset">Preset:</label>`,
    `<select id="new-ss-preset" class="touch-control"><option value="custom">Personalizado</option>${presetOpts}</select>`,
    `</div>`,
    `<div class="typed-tf-builder-grid">`,
    `<div class="tool-field"><label for="new-ss-id">ID da planta</label><input id="new-ss-id" type="text" class="touch-control" value="ss-planta" /></div>`,
    `<div class="tool-field"><label for="new-ss-dt">dt (vazio = contínuo)</label><input id="new-ss-dt" type="text" inputmode="decimal" data-decimal min="0" step="any" placeholder="contínuo" class="touch-control" /></div>`,
    `</div>`,
    `<div class="typed-tf-builder-grid">`,
    `<div class="tool-field"><label for="new-ss-a">Matriz A (colunas por espaço, linhas por ;, ou JSON)</label><textarea id="new-ss-a" class="touch-control" rows="2">[[0, 1], [0, 0]]</textarea></div>`,
    `<div class="tool-field"><label for="new-ss-b">Matriz B</label><textarea id="new-ss-b" class="touch-control" rows="2">[[0], [1]]</textarea></div>`,
    `<div class="tool-field"><label for="new-ss-c">Matriz C</label><textarea id="new-ss-c" class="touch-control" rows="2">[[1, 0]]</textarea></div>`,
    `<div class="tool-field"><label for="new-ss-d">Matriz D</label><textarea id="new-ss-d" class="touch-control" rows="2">[[0]]</textarea></div>`,
    `</div>`,
    `<div class="lmi-sys-checks">`,
    `<label class="lmi-check-label"><input type="checkbox" id="new-ss-enable-w" /> Canal exógeno w (Bw, Dyw)</label>`,
    `<label class="lmi-check-label"><input type="checkbox" id="new-ss-enable-z" /> Canal desempenho z (Cz, Dzu, Dzw)</label>`,
    `</div>`,
    `<div id="new-ss-gen-panel" class="typed-tf-builder-grid" hidden>`,
    `<div class="tool-field"><label for="new-ss-bw">Matriz Bw</label><textarea id="new-ss-bw" class="touch-control" rows="2">[[0], [1]]</textarea></div>`,
    `<div class="tool-field"><label for="new-ss-dyw">Matriz Dyw</label><textarea id="new-ss-dyw" class="touch-control" rows="2">[[0]]</textarea></div>`,
    `<div class="tool-field"><label for="new-ss-cz">Matriz Cz</label><textarea id="new-ss-cz" class="touch-control" rows="2">[[1, 0], [0, 1]]</textarea></div>`,
    `<div class="tool-field"><label for="new-ss-dzu">Matriz Dzu</label><textarea id="new-ss-dzu" class="touch-control" rows="2">0; 0,1</textarea></div>`,
    `<div class="tool-field"><label for="new-ss-dzw">Matriz Dzw</label><textarea id="new-ss-dzw" class="touch-control" rows="2">[[0], [0]]</textarea></div>`,
    `</div>`,
    `<div class="panel-actions"><button type="button" id="btn-new-ss-submit" class="touch-control btn-primary" data-action="submit-new-ss">Criar Espaço de Estados</button></div>`,
    `</div>`,

    `<div id="new-obj-panel-polytopic" class="new-obj-panel" hidden>`,
    `<div class="typed-tf-builder-grid">`,
    `<div class="tool-field"><label for="new-poly-id">ID do sistema politópico</label><input id="new-poly-id" type="text" class="touch-control" value="poly-planta" /></div>`,
    `<div class="tool-field"><label for="new-poly-dt">dt (vazio = contínuo)</label><input id="new-poly-dt" type="text" inputmode="decimal" data-decimal min="0" step="any" placeholder="contínuo" class="touch-control" /></div>`,
    `<div class="tool-field"><label for="new-poly-delta">Incerteza ±δ (%)</label><input id="new-poly-delta" type="text" inputmode="decimal" data-decimal min="1" max="80" step="any" value="15" class="touch-control" /></div>`,
    `</div>`,
    `<div class="panel-actions">`,
    `<button type="button" id="btn-new-poly-gen-delta" class="touch-control btn-secondary btn-small" data-action="new-poly-gen-delta">Gerar ±δ% da planta ativa</button>`,
    `<button type="button" id="btn-new-poly-add-vertex" class="touch-control btn-secondary btn-small" data-action="new-poly-add-vertex">+ Adicionar Vértice</button>`,
    `</div>`,
    `<div id="new-poly-vertices-list" class="modal-dynamic-list"></div>`,
    `<div class="panel-actions"><button type="button" id="btn-new-poly-submit" class="touch-control btn-primary" data-action="submit-new-polytopic">Criar Sistema Politópico</button></div>`,
    `</div>`,

    `<div id="new-obj-panel-ts" class="new-obj-panel" hidden>`,
    `<div class="typed-tf-builder-grid">`,
    `<div class="tool-field"><label for="new-ts-id">ID do sistema Takagi-Sugeno</label><input id="new-ts-id" type="text" class="touch-control" value="ts-planta" /></div>`,
    `<div class="tool-field"><label for="new-ts-dt">dt (vazio = contínuo)</label><input id="new-ts-dt" type="text" inputmode="decimal" data-decimal min="0" step="any" placeholder="contínuo" class="touch-control" /></div>`,
    `</div>`,
    `<div class="modal-subsection">`,
    `<div class="lmi-ts-mf-header"><strong>Premissas e Universo de Discurso (Ω)</strong><button type="button" id="btn-new-ts-add-premise" class="touch-control btn-secondary btn-small" data-action="new-ts-add-premise">+ Adicionar Premissa</button></div>`,
    `<div id="new-ts-premises-list" class="modal-dynamic-list"></div>`,
    `</div>`,
    `<div class="modal-subsection">`,
    `<div class="lmi-ts-mf-header"><strong>Funções de Ponderação Convexa h_i(z)</strong><button type="button" id="btn-new-ts-add-mf" class="touch-control btn-secondary btn-small" data-action="new-ts-add-mf">+ Adicionar Função h_i(z)</button></div>`,
    `<div id="new-ts-mf-rows" class="modal-dynamic-list"></div>`,
    `<div id="new-ts-mf-validation" class="lmi-ts-mf-validation" role="status" aria-live="polite"></div>`,
    `</div>`,
    `<div class="modal-subsection">`,
    `<div class="lmi-ts-mf-header"><strong>Regras Locais (Submodelos A[i], B[i], C[i], D[i])</strong><button type="button" id="btn-new-ts-add-rule" class="touch-control btn-secondary btn-small" data-action="new-ts-add-rule">+ Adicionar Regra</button></div>`,
    `<div id="new-ts-rules-list" class="modal-dynamic-list"></div>`,
    `</div>`,
    `<div class="panel-actions"><button type="button" id="btn-new-ts-submit" class="touch-control btn-primary" data-action="submit-new-ts">Criar Sistema Takagi-Sugeno</button></div>`,
    `</div>`,

    `<div id="new-obj-panel-csv" class="new-obj-panel" hidden>`,
    `<div class="typed-tf-builder-grid">`,
    `<div class="tool-field"><label for="new-csv-id">ID da série temporal</label><input id="new-csv-id" type="text" class="touch-control" value="ds-ensaio" /></div>`,
    `<div class="tool-field"><label for="new-csv-train-fraction">Fração de treino (0,2–0,85)</label><input id="new-csv-train-fraction" type="text" inputmode="decimal" data-decimal min="0.2" max="0.85" step="0.05" value="0,7" class="touch-control" /></div>`,
    `</div>`,
    `<div class="tool-field"><label for="new-obj-csv-file">Carregar arquivo CSV (.csv / .txt)</label><input type="file" id="new-obj-csv-file" accept=".csv,.txt" class="touch-control" aria-label="Carregar arquivo CSV do computador" /></div>`,
    `<div class="tool-field"><label for="new-csv-content">Dados CSV (colunas t, u, y)</label><textarea id="new-csv-content" class="touch-control" rows="5">t,u,y\n0.00,1.0,0.00\n0.05,1.0,0.10\n0.10,1.0,0.25\n0.15,1.0,0.42\n0.20,1.0,0.58\n0.25,1.0,0.71\n0.30,1.0,0.82\n0.35,1.0,0.90\n0.40,1.0,0.95\n0.45,1.0,0.98</textarea></div>`,
    `<div class="panel-actions"><button type="button" id="btn-new-csv-submit" class="touch-control btn-primary" data-action="submit-new-csv">Importar Série &amp; Particionar</button></div>`,
    `</div>`,
    `</section>`,
  ].join("\n");
}
