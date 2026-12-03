# Fase 14 — Expansão TS/PDC para PathView, Consolidação da Identificação e Ergonomia Didática

A Fase 14 evolui os três eixos deixados abertos no encerramento da [Fase 12](Phase12-TS-PDC-PathView.md): expansão da exportação `.pvm` TS/PDC para receitas TPMT/FEMT e novos regimes de operação, consolidação da bancada de Identificação (Aba 1) fora do status *beta*, e recursos didáticos de produtividade no Workspace (galeria de exemplos prontos e relatório reproduzível da sessão).

## Escopo

1. **Expansão TS/PDC → PathView (sob política passiva da [ADR-013](ADR-013-pvm-nonlinear-boundary-and-pathsim-export.md))**:
   - Estender o perfil experimental `.pvm` (PathView 0.21.0 / PathSim 0.31.0) para suportar modelos TS contínuos derivados via **TPMT** (interpolação determinística das funções de pertinência exportadas) e **FEMT** (avaliação baricêntrica sobre a triangulação Delaunay exportada), com verificação de domínio e revisão exata entre planta e controlador PDC.
   - Suportar **rastreamento de referência constante/degrau** (com ação integral aumentada ou pré-compensação explícita quando declarada) e **TS/PDC em tempo discreto** dentro do perfil verificado, mantendo o bloqueio científico da ADR-006 para politopos incertos com premissas indisponíveis e a passividade estrita na importação/reabertura no ControlLab.
2. **Consolidação da Bancada de Identificação (Aba 1)**:
   - Endurecer `control_lab/identification/` (`ARX`, `OE`, `MOESP/N4SID` e `validation.py`) com diagnósticos estatísticos completos (critérios de ordem AIC/BIC, verificação de persistência de excitação, limites de confiança de autocorrelação dos resíduos e correlação cruzada entrada-resíduo, separação treino/validação reprodutível).
   - Atualizar a Aba 1 com visualização clara dos diagnósticos e remover o rótulo *beta* da bancada de Identificação após aprovação de oráculos independentes e E2E pela F9.
3. **Ergonomia Didática no Workspace**:
   - **Galeria de Exemplos Prontos (1 clique)**: carregar projetos didáticos `.ctrlab` validados (Pêndulo TS/PDC setorial, Planta MIMO H∞, ANFIS multi-saída, Identificação ARX/Subespaços) diretamente a partir do Workspace Dock, com aviso não destrutivo quando houver projeto em edição.
   - **Relatório Técnico da Sessão (HTML/PDF imprimível)**: gerar relatório autocontido no navegador com metadados do projeto, resumo de modelos e controladores, certificados numéricos e parâmetros utilizados, sem dependência de servidor externo.
4. **Documentação e Auditoria Independente (`F9`)**:
   - Atualizar manual ilustrado Markdown, PDF A4 e `docs/README.md` com os novos fluxos.
   - Auditar cada entrega com oráculos independentes (SciPy/DOP853 contra o PathView oficial para TPMT/FEMT/rastreamento e referência independente de identificação), testes Playwright E2E e regressões de segurança/passividade.

## Critérios de aceite

| ID | Evidência |
| --- | --- |
| T-PH14-01 | Exportação `.pvm` determinística e passiva para receitas TPMT e FEMT, rastreamento de referência e TS/PDC discreto, com validação de revisão, domínio, finitude e segurança contra injeção em rótulos/metadados. |
| T-PH14-02 | Comparação independente (SciPy/DOP853) das trajetórias de estado, atuação e saída executadas no PathView oficial 0.21.0 / PathSim 0.31.0 dentro da tolerância fixada antes da auditoria. |
| T-PH14-03 | Estimadores ARX, OE e MOESP/N4SID e testes de resíduos (AIC/BIC, whiteness/independence) validados contra oráculo independente em dados sintéticos com ruído conhecido; Aba 1 promovida fora do status *beta*. |
| T-PH14-04 | Galeria de Exemplos Prontos carrega cada `.ctrlab` didático em 1 clique com confirmação não destrutiva e validação passiva; Relatório da Sessão exporta HTML imprimível com escape seguro (`escapeHtml`) e dados fiéis ao Workspace. |
| T-PH14-05 | Manual Markdown, PDF A4 e `docs/README.md` atualizados com roteiros reproduzíveis e capturas dos novos fluxos. |

## WorkPackages

| WorkPackage | Frente | Entrega |
| --- | --- | --- |
| `WP-PH14-01-F1-PDC-PVM-TPMT-FEMT-AND-TRACKING` | F1 | Exportador `.pvm` e RPC para TPMT, FEMT, rastreamento de referência e TS/PDC discreto sob ADR-013. |
| `WP-PH14-02-F4-IDENTIFICATION-HARDENING` | F4 | Endurecimento estatístico (AIC/BIC, excitação, testes de resíduos e validação treino/teste) em `control_lab/identification/`. |
| `WP-PH14-03-F7-BRIDGE-EXAMPLES-AND-PDC-CONTRACTS` | F7 | Contratos RPC TypeScript, client/worker para os novos modos `.pvm`, diagnósticos de identificação e loader passivo da galeria `.ctrlab`. |
| `WP-PH14-04-F8-PDC-UI-ID-PROMOTION-AND-DIDACTIC-UX` | F8 | UI da Aba 7 expandida, promoção da Aba 1 fora de *beta*, Galeria de Exemplos Prontos no Workspace e Relatório de Sessão HTML/PDF imprimível. |
| `WP-PH14-05-F8-PHASE14-MANUAL-AND-EXAMPLES` | F8 | Projetos `.ctrlab` da galeria, roteiros ilustrados no manual Markdown, PDF A4 e atualização de `docs/README.md`. |
| `WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE` | F9 | Oráculos independentes (PathView TPMT/FEMT/rastreamento e Identificação), suíte E2E Playwright, regressões de segurança e parecer de encerramento da Fase 14. |

O [estado do projeto](../../PROJECT_STATE.json) registra dependências, caminhos permitidos, comandos de aceite e pareceres F9.

## Encerramento F9

A Fase 14 foi auditada e encerrada pela frente independente `f9-integration-qa` em `WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE` (parecer [`WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE.md`](../audits/handoffs/WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE.md)):

- **Oráculos independentes (`tests/oracles/test_phase14_independent_oracles.py`)**: validação de trajetórias contínuas via `scipy.integrate.solve_ivp(..., method="DOP853", rtol=1e-11, atol=1e-13)` para **TPMT**, **FEMT** (`kuhn_delaunay` e `delaunay`), rastreamento `feedforward` (degrau com `N_bar`) e `integral` ($\dot{\xi} = r - y$), além de recorrência discreta exata e rastreamento integral discreto — todos com erro absoluto máximo $< 10^{-10}$ (muito abaixo da tolerância $10^{-6}$) e importação passiva `load_pvm` (`code_executed == False`). Na Identificação (`T-PH14-03`), fórmulas puras NumPy/SciPy confirmaram RSS, AIC, AICc, BIC/MDL, FPE, posto de Hankel (PE), estatística Q e p-valor de Ljung-Box, recuperação paramétrica ARX/OE/MOESP/N4SID (`FIT% > 97%` em validação) e seleção de ordem verdadeira por BIC.
- **Galeria `.ctrlab` e Empacotamento (`scripts/build_release.py`)**: os 4 arquivos `.ctrlab` são empacotados em `web/dist/examples/` com verificação SHA-256 contra `web/public/examples/` e `docs/manual/assets/`, assinatura mágica ZIP `PK\x03\x04` e carregamento estritamente passivo (`load_ctrlab`, `code_executed == False`).
- **Suíte E2E Playwright (`tests/e2e/test_phase14_didactic_ux.py`)**: cobre promoção da Aba 1 fora de *Beta* e cartões de diagnóstico, modal da Galeria de Exemplos com confirmação não destrutiva e carregamento passivo de `pendulo_pdc_setor.ctrlab`, relatório da sessão sem `<script>` não escapado e controles de rastreamento/aviso ADR-013 na Aba 7 (executada em Chromium e Firefox nos Jobs E e G do CI).
