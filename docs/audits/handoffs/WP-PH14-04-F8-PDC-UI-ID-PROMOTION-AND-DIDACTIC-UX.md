# Handoff e Parecer F9 — `WP-PH14-04-F8-PDC-UI-ID-PROMOTION-AND-DIDACTIC-UX`

- **WorkPackage**: `WP-PH14-04-F8-PDC-UI-ID-PROMOTION-AND-DIDACTIC-UX`
- **Frente Produtora**: `F8 (f8-ui-charts)`
- **Frente Revisora / Auditoria Independente**: `F9 (f9-integration-qa)`
- **Base HEAD SHA**: `11585f9f57c81668abab3e2f9918470a130d8b4d`
- **Critérios de Aceite Cobertos**: `T-PH14-01` (UI expandida `.pvm` TS/PDC na Aba 7 para TPMT/FEMT/rastreamento/discreto sob ADR-013), `T-PH14-03` (promoção da bancada de Identificação para `maturity: "stable"` e visualização dos diagnósticos estatísticos endurecidos na Aba 1) e `T-PH14-04` (Galeria de Exemplos Prontos em 1 clique no Workspace Dock com confirmação não destrutiva + Relatório Técnico da Sessão HTML/PDF A4 com `escapeHtml`)
- **Referências Normativas**: `AGENTS.md` (Seção 13.11 e Apêndice E), `docs/architecture/ADR-013-pvm-nonlinear-boundary-and-pathsim-export.md`, `docs/architecture/Phase14-PDC-Expansion-Id-And-Didactic-UX.md`, `docs/architecture/ControlLab_Web_Design_Diretor_v1.0.md`

---

## 1. Escopo Auditado e Isolamento de Propriedade (`allowed_paths`)

Todos os arquivos modificados ou adicionados pertencem estritamente aos caminhos da Frente `F8` (`web/app/`, `web/features/`, `web/charts/`, `tests/unit/f8/`), sem alterações em `contracts/`, `control_lab/`, `web/bridge/`, `web/storage/`, `tests/oracles/`, `tests/security/`, `PROJECT_STATE.json` ou outras frentes:

| Arquivo F8 Auditado | SHA-256 | Resumo da Auditoria |
|---|---|---|
| `web/features/session_report.ts` | `04e60c64fa1b5dbdb91a440cda2a692c9124ab71b897df544c803a4f8faa186a` | Novo gerador puro `buildSessionReportHtml` + `buildSessionReportFilename`: HTML autocontido com `@media print` (`size: A4`), inventário completo (sistemas, controladores, datasets, certificados) e sanitização estrita via `escapeHtml` em todas as strings dinâmicas, sem `<script>`, sem manipuladores inline e sem dependências externas. |
| `web/features/views/lmi_view.ts` | `06f94e4f291d32bb5eeead1d109e4255fc4b11846eedffb0685b21bc5705e647` | Expande painel `.pvm` TS/PDC (Aba 7) para receitas `sector_nonlinearity`, `tpmt`/`tpmt_interpolated`, `femt_simplicial`, domínios contínuo e discreto (`SampleHold`, passo padrão `dt`), e modos de rastreamento (`regulation`, `feedforward` com `N_bar`, `integral` com `K_i`/`x_i0`). Preserva aviso de execução externa ADR-013, rótulo `Experimental`, guarda de revisão `assertCurrent()` e `escapeHtml` nos badges `#lmi-pathview-meta`. |
| `web/features/tool_catalog.ts` | `83ffdb3f6ae82e44a8523b9b5552e17a4e92d9aaaf1743642b974a4c5f23bda8` | Promove exclusivamente as ferramentas de Identificação (`identification.fit_arx`, `identification.fit_oe`, `identification.fit_subspace`, `identification.validate_model`) para `maturity: "stable"`, mantendo a maturidade inalterada nas demais frentes. |
| `web/app/tool_descriptor.ts` | `5453e377e6effb6a9ee102bb3b0c88eaa044915bdd32d3cebb0ffc14d69e1c62` | Torna `resolveEffectiveMaturity` estritamente conservador via `maturityRank` (`stable < beta < experimental < unavailable_wasm`), impedindo promoção silenciosa acima do que o descritor ou a capacidade do runtime permitem. |
| `web/features/identification_workspace.ts` | `0a1250c6cda572b823b79950ec4c5db9560a8ef890fbcf513a44fed64826bf26` | Mapeia métricas estendidas da Fase 14 (`r2`, `nrmse`, `aicc`, `mdl`, `rss`, `n_params`, `n_eff`, `is_persistently_exciting`, `numerical_rank`, `max_order_satisfied`, `condition_number`, `ljung_box_q`, `ljung_box_pvalue`, `ljung_box_df`, `conf_95`/`conf_99`, `whiteness_passed`, `independence_passed`). |
| `web/features/views/identification_view.ts` | `eaa50c1c36da42f914dd9b7f520877e729ea2f61457232a03892469251c3b271` | Renderiza cartões estruturados `#id-train-val-metrics-card`, `#id-information-criteria-card`, `#id-pe-diagnostics-card` e `#id-residual-diagnostics-card` com escape completo via `escapeHtml` e preservação integral dos IDs DOM existentes. |
| `web/app/workspace_dock.ts` | `8f1ecbbfe0053010d098c120699c89b7f7171fe7f4ac24d3944cf972c3a08cee` | Adiciona botão `#btn-workspace-examples` no Workspace Dock e modal acessível `renderWorkspaceExamplesModalHtml()` com os 4 projetos de `EXAMPLE_PROJECT_CATALOG`, nota explícita de passividade `io.import_ctrlab`, barra inline de confirmação não destrutiva `#workspace-examples-confirm-bar` (`role="alertdialog"`) e `escapeHtml` em todos os campos. |
| `web/app/shell.ts` | `de36373a0472f99f341ef7be904094a608130189566ad5f3a81b1123a9c59d3f` | Atualiza assinatura `exportTsPdcPvm(..., scenario: TsPdcExportScenario)` e adiciona `loadGalleryExample` delegando estritamente a `loadGalleryExampleProject`, verificando `code_executed === false`, registrando objetos passivamente e anunciando via `AriaLiveAnnouncer`. |
| `web/app/main.ts` | `ae82aa66de80306dc3da36cbd240c2e3b20c8060504b1391f82bbe7e8f8a86ed` | Conecta `#btn-export-session-report`, modal da Galeria de Exemplos (abertura, `Escape` com retorno de foco ao disparador, confirmação não destrutiva quando o Workspace não está vazio, cancelamento preservando objetos) e coleta fiel do snapshot da sessão. |
| `web/app/styles.css` | `926aee07d609ea6eb27453dfb6abec8702503dff25cc88749e8a3e6587185eb9` | Estilos responsivos para os cartões de diagnósticos da Aba 1, metadados PathView TS/PDC na Aba 7 e grade/barra de confirmação da Galeria de Exemplos. |
| `tests/unit/f8/phase14_pdc_id_gallery_report.test.ts` | `7bb66d2d2e50b81b45da212dec2631984356fa67851650bc0bcb95fb9baae218` | Nova suíte unitária cobrindo Aba 7 (TPMT feedforward e FEMT discreto integral), Aba 1 (promoção `stable` + 4 cartões diagnósticos), Galeria de Exemplos (4 cartões, Escape + foco, confirmação não destrutiva e importação passiva) e Relatório da Sessão (CSS A4 + neutralização XSS). |
| `tests/unit/f8/ts_modeling_view.test.ts` | `cc169ad6f8070ab07db095c95995188bf5606b3bcd90a8f1f88037d7a5d214d0` | Atualiza asserção da Fase 12 (`WP-TSMOD-06`) para refletir que FEMT agora habilita exportação `.pvm` TS/PDC na Fase 14. |

---

## 2. Revisão Técnica: Segurança XSS, Passividade ADR-013, Acessibilidade e Promoção

1. **Segurança e Prevenção de XSS (`web/features/session_report.ts` e templates F8)**:
   - Inspeção linha a linha de `web/features/session_report.ts` (278 linhas) confirma que **todas** as interpolações dinâmicas (`projectTitle`, `projectId`, `projectRevision`, `generatedAtUtc`, `appVersion`, `activeTab`, sistemas, controladores, datasets, certificados, métricas, JSON de parâmetros e notas) passam por `escapeHtml(...)` de `web/app/accessibility.ts`.
   - O documento gerado contém zero `<script>`, zero atributos `on*=`, e zero requisições externas; os testes validam neutralização completa de `<script>`, `<img onerror=...>` e quebra de atributo (`" onclick="`).
   - Em `lmi_view.ts` (`pathViewMetaEl.innerHTML`), `identification_view.ts` e `workspace_dock.ts`, toda interpolação em HTML usa `escapeHtml(...)` e os textos dinâmicos simples usam `textContent`.
2. **Passividade ADR-013 e Aviso de Execução Externa**:
   - Na Aba 7 (`web/features/views/lmi_view.ts`), o painel `#lmi-pathview-pdc-export` mantém o rótulo `Experimental`, exibe o aviso permanente `#lmi-pathview-external-notice` (`Exportação passiva (ADR-013): execução externa iniciada pelo usuário no PathView 0.21.0 / PathSim 0.31.0. O ControlLab Web não executa o código Python gerado.`) e repete a advertência no modal de prévia.
   - Na Galeria de Exemplos (`web/app/workspace_dock.ts`, `web/app/shell.ts`), o carregamento delega exclusivamente a `loadGalleryExampleProject` (`io.import_ctrlab` com `passive_import: true`) e recusa qualquer resposta sem `code_executed === false`.
3. **Acessibilidade e Ergonomia Didática**:
   - Modal `#workspace-examples-modal` possui `role="dialog"`, `aria-modal="true"`, `aria-labelledby`, fechamento por tecla `Escape` com retorno de foco ao botão `#btn-workspace-examples` via `shell.openModal`/`shell.closeModal`.
   - Quando `hasNonEmptyWorkspace()` é verdadeiro, a barra inline `#workspace-examples-confirm-bar` (`role="alertdialog"`) solicita confirmação não destrutiva; cancelar preserva integralmente os objetos existentes.
   - Todos os IDs DOM pré-existentes da Aba 1, Aba 7, Workspace Dock e cabeçalho foram preservados.
4. **Promoção Conservadora de Maturidade**:
   - `DEFAULT_TOOL_DESCRIPTORS` promove apenas `identification.fit_arx`, `identification.fit_oe`, `identification.fit_subspace` e `identification.validate_model` para `maturity: "stable"`.
   - `resolveEffectiveMaturity` usa `maturityRank` para selecionar sempre o nível mais restritivo entre o descritor e as capacidades reportadas pelo runtime.

---

## 3. Evidências de Execução Independente (F9)

Comandos executados com `PATH="/home/antigravity/.venv/bin:$PATH"` sobre a árvore auditada (`HEAD 11585f9f57c81668abab3e2f9918470a130d8b4d`):

1. `npm --prefix web run typecheck` -> `tsc -p web/tsconfig.json` sem erros (exit `0`).
2. `node scripts/run_web_tests.mjs --scope f8` -> execução completa dos 18 arquivos de teste F8: **`114 passed, 0 failed`** (`# tests 114`, `# pass 114`, `# fail 0`, `duration_ms 288015.37`), incluindo a nova suíte `tests/unit/f8/phase14_pdc_id_gallery_report.test.ts` e regressão completa das demais abas e `WP-TSMOD-06` (exit `0`).
3. `npm --prefix web run build` -> build completo da aplicação web + empacotamento `control_lab-1.0.0-py3-none-any.whl` + `Verified integrity and inventory of 42 local assets.` (exit `0`).
4. `git diff --check` -> sem erros de espaçamento/whitespace ou marcadores de conflito (exit `0`).

---

## 4. Checklist do Apêndice E (10 Itens Obrigatórios)

| # | Item do Apêndice E | Evidência Auditada | Status |
|---|---|---|---|
| 1 | API foi testada com contrato F1/F9 aprovado e fornecido a consumidores F7/F8? | A UI F8 consome exclusivamente os contratos tipados de F7 (`TsPdcExportScenario`, `EXAMPLE_PROJECT_CATALOG`, `loadGalleryExampleProject`, diagnósticos de identificação) já auditados em `WP-PH14-01`, `WP-PH14-02` e `WP-PH14-03`, validados por `tsc -p web/tsconfig.json` e pela suíte `tests/unit/f8/`. | CONFORME |
| 2 | Saída contém status, diagnósticos e proveniência, inclusive casos de falha? | `LmiView` exibe status, badges de receita/domínio/modo e mensagens `ControlLabBridgeError` para cenários inválidos; `IdentificationView` apresenta os 4 cartões diagnósticos (Treino/Holdout, AIC/AICc/BIC/MDL/FPE, PE e Ljung-Box/resíduos); Galeria e Relatório emitem status acessível (`role="status"` / `AriaLiveAnnouncer`) e propagam erros para `shell.presentError`. | CONFORME |
| 3 | Testes analíticos foram escritos antes da otimização prematura? | `tests/unit/f8/phase14_pdc_id_gallery_report.test.ts` verifica deterministicamente os 4 eixos do WorkPackage: payloads `.pvm` TPMT feedforward e FEMT discreto integral, maturidade `stable` + 4 cartões estatísticos da Aba 1, fluxo completo da Galeria (4 cartões, Escape/foco, confirmação não destrutiva) e neutralização XSS + CSS `@media print` A4 do Relatório. | CONFORME |
| 4 | Existe confronto independente da implementação, em vez de autorreferência? | A auditoria F9 inspecionou independentemente os diffs de todos os 12 arquivos F8, conferiu todas as interpolações HTML/XSS e executou toda a suíte F8 (`114/114`, que inclui testes com transporte Node/CPython real), `typecheck`, `build` e `git diff --check`. Oráculos externos PathView e Playwright E2E estão escopados em `WP-PH14-06`. | CONFORME |
| 5 | O PR respeita ownership e não modificou mocks/expected values para esconder defeito? | `git status --short` confirma alterações estritamente dentro de `web/app/`, `web/features/` e `tests/unit/f8/`. A única alteração em teste pré-existente (`tests/unit/f8/ts_modeling_view.test.ts`) atualiza a asserção de FEMT conforme o novo requisito explícito da Fase 14 (`WP-PH14-04`). Nenhum fixture ouro ou código fora de F8 foi alterado. | CONFORME |
| 6 | O mesmo teste funciona em CPython e Pyodide no domínio anunciado? | Todos os módulos `web/app/*` e `web/features/*` mantêm conformidade `erasableSyntaxOnly` e zero dependências de Node.js (verificado inclusive pelo subteste #89 da suíte F8 e pelo build completo `npm --prefix web run build` com 42 assets locais íntegros). | CONFORME |
| 7 | Alterações de schema tiveram migração/versão e revisão F9? | Nenhuma alteração em `contracts/schemas/`; todas as interfaces de UI e o snapshot do relatório da sessão são estritamente aditivos e preservam todos os IDs DOM existentes. | CONFORME |
| 8 | Logs, matrizes de fixture e resultados de benchmark foram anexados? | Hashes SHA-256 dos 12 arquivos F8 auditados e saídas completas de `typecheck`, `run_web_tests.mjs --scope f8` (`114/114`), `npm --prefix web run build` e `git diff --check` registrados nas Seções 1 e 3. | CONFORME |
| 9 | Um método experimental permanece visualmente classificado como tal? | O painel `.pvm` TS/PDC na Aba 7 permanece rotulado como `Experimental` com aviso explícito de execução externa sob ADR-013; apenas os métodos validados de Identificação na Aba 1 foram promovidos para `stable`, enquanto `resolveEffectiveMaturity` impede reclassificações não conservadoras. | CONFORME |
| 10 | Qualquer limitação conhecida tem issue e mensagens de falha adequadas? | Os arquivos `.ctrlab` físicos da galeria e a documentação ilustrada estão explicitamente escopados em `WP-PH14-05`, e os testes E2E Playwright / oráculos independentes em `WP-PH14-06`; falhas de carregamento da galeria ou validação de cenário `.pvm` exibem mensagens claras em português sem corromper o Workspace. | CONFORME |

---

## 5. Assinatura da auditoria

- **Veredito F9**: `accepted`
- **Revisor independente**: `F9 (f9-integration-qa)`
- **Commit SHA auditado**: `11585f9f57c81668abab3e2f9918470a130d8b4d`
- **Data (UTC)**: `2026-12-03`
