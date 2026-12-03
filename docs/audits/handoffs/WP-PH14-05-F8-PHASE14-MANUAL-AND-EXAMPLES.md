# Handoff e Parecer F9 — `WP-PH14-05-F8-PHASE14-MANUAL-AND-EXAMPLES`

- **WorkPackage**: `WP-PH14-05-F8-PHASE14-MANUAL-AND-EXAMPLES`
- **Frente Produtora**: `F8 (f8-ui-charts)`
- **Frente Revisora / Auditoria Independente**: `F9 (f9-integration-qa)`
- **Base HEAD SHA**: `7225891eda0a9feee27e9eeb2446c8e92a878b30`
- **Critérios de Aceite Cobertos**: `T-PH14-04` (ativos físicos `.ctrlab` da Galeria de Exemplos Prontos em `web/public/examples/` e espelho em `docs/manual/assets/` sob importação estritamente passiva `code_executed == False`) e documentação oficial da Fase 14 (`docs/manual/Manual_de_Uso_ControlLab_Web.md` Seção 10, `docs/manual/Manual_de_Uso_ControlLab_Web.pdf` A4 válido e `docs/README.md` sem links quebrados)
- **Referências Normativas**: `AGENTS.md` (Seção 13.11 e Apêndice E), `docs/architecture/ADR-013-pvm-nonlinear-boundary-and-pathsim-export.md`, `docs/architecture/Phase14-PDC-Expansion-Id-And-Didactic-UX.md`, `docs/architecture/ControlLab_Web_Design_Diretor_v1.0.md`

---

## 1. Escopo Auditado e Isolamento de Propriedade (`allowed_paths`)

`git status --short` confirma que todos os arquivos modificados ou adicionados pertencem estritamente aos caminhos permitidos da Frente `F8` (`docs/manual/`, `docs/README.md`, `web/public/`, `tests/unit/f8/`), sem qualquer alteração em `contracts/`, `control_lab/`, `web/bridge/`, `web/storage/`, `scripts/`, `tests/oracles/`, `tests/security/`, `PROJECT_STATE.json` ou outras frentes:

| Arquivo F8 Auditado | Tamanho | SHA-256 | Resumo da Auditoria |
|---|---:|---|---|
| `docs/README.md` | 4.813 B | `643e657fc9420990e44b206d4afceeeb3dcfac6617b8eb6d7008365d04b9dbc3` | Atualiza tabela de roteiros com links para Seção 10 / 10.2 e para os novos projetos `.ctrlab`; 28/28 links relativos e âncoras válidos. |
| `docs/manual/Manual_de_Uso_ControlLab_Web.md` | 42.060 B | `6e774d6b6951018b872739be9a9fec612c6f54ccb8619f5e6907dfa3cc65bf4a` | Adiciona Seção 10 (`10.1` a `10.4`) cobrindo TPMT/FEMT/rastreamento/discreto (`ADR-013`), Identificação estável (`AIC`/`AICc`/`BIC`/`FPE`, `PE`, Ljung-Box e bandas 95%/99%), Galeria de Exemplos e Relatório da Sessão, além de atualizar a Seção 11; 44/44 links relativos válidos. |
| `docs/manual/Manual_de_Uso_ControlLab_Web.pdf` | 4.272.329 B | `4e3a417633fb6e8eb95052ac735d6f9455f6ec9f45b4c6c5b456303a122b290a` | PDF válido (`%PDF-1.4`, marcador `%%EOF` presente, não vazio) recompilado a partir do manual atualizado. |
| `web/public/examples/identificacao_arx_subespacos.ctrlab` | 9.765 B | `af6d570dd06754a85b2733af470f6e17f749443995c005f0077f74ce0e2be963` | Projeto `.ctrlab` PRBS para Aba 1 (`PK\x03\x04`, `status="success"`, `code_executed=False`), idêntico byte a byte ao espelho em `docs/manual/assets/`. |
| `web/public/examples/mimo_hinf_2x2.ctrlab` | 1.352 B | `05f36f9cbba6c5232604a856d7d8601b4a2f4268a842a35257d68ec659942e22` | Projeto `.ctrlab` MIMO 2×2 para Aba 4 (`PK\x03\x04`, `status="success"`, `code_executed=False`), idêntico byte a byte ao espelho em `docs/manual/assets/`. |
| `web/public/examples/anfis_multi_saida.ctrlab` | 3.295 B | `40bcfaa057bae633adcacf211b92bf9ff3f4fcbcd9798f487a209f597db4c0e0` | Projeto `.ctrlab` ANFIS multi-saída para Aba 5 (`PK\x03\x04`, `status="success"`, `code_executed=False`), idêntico byte a byte ao espelho em `docs/manual/assets/`. |
| `web/public/examples/pendulo_pdc_setor.ctrlab` | 9.151 B | `e82929c95844cda5f385daa71f08d1ed0443069f13b1c59c0c557e042bf7a205` | Projeto `.ctrlab` Pêndulo TS/PDC setorial para Abas 6–7 (`PK\x03\x04`, `status="success"`, `code_executed=False`), idêntico byte a byte ao espelho pré-existente em `docs/manual/assets/`. |
| `docs/manual/assets/identificacao_arx_subespacos.ctrlab` | 9.765 B | `af6d570dd06754a85b2733af470f6e17f749443995c005f0077f74ce0e2be963` | Espelho documental com paridade byte a byte confirmada. |
| `docs/manual/assets/mimo_hinf_2x2.ctrlab` | 1.352 B | `05f36f9cbba6c5232604a856d7d8601b4a2f4268a842a35257d68ec659942e22` | Espelho documental com paridade byte a byte confirmada. |
| `docs/manual/assets/anfis_multi_saida.ctrlab` | 3.295 B | `40bcfaa057bae633adcacf211b92bf9ff3f4fcbcd9798f487a209f597db4c0e0` | Espelho documental com paridade byte a byte confirmada. |
| `tests/unit/f8/phase14_gallery_assets.test.ts` | 5.011 B | `43a47241cd2d49a8b8590929ea7f465038dfbaadff1e1daba739540f857cd190` | Suíte unitária F8 verificando presença, assinatura ZIP, limite de 16 MiB, espelho em `docs/manual/assets/` e carregamento passivo via `loadGalleryExampleProject`. |

---

## 2. Revisão Técnica: Passividade `.ctrlab`, Acurácia Documental e Integração de Release

1. **Verificação Passiva dos 4 Arquivos `.ctrlab` (`control_lab.io.ctrlab.load_ctrlab`)**:
   - Todos os 4 arquivos de `web/public/examples/` possuem assinatura mágica ZIP válida (`PK\x03\x04`), tamanhos entre `1.352 B` e `9.765 B` (muito abaixo do limite de `16 MiB`), e paridade byte a byte (`SHA-256` idêntico) com os respectivos arquivos em `docs/manual/assets/`.
   - A execução direta de `control_lab.io.ctrlab.load_ctrlab(...)` sobre os bytes de cada arquivo retornou `status == "success"` e `code_executed == False`, contendo exclusivamente manifestos JSON e datasets CSV (`manifest.json`, `controllers.json`, `experiments.json`, `models.json` e `datasets/*.csv` nos casos aplicáveis).
2. **Acurácia Técnica do Manual (Seção 10), PDF e `docs/README.md`**:
   - **Seção 10.1 (`ADR-013` / `ADR-006`)**: documenta corretamente TPMT (`ts_tpmt`), FEMT (`ts_femt` — Kuhn e Delaunay), rastreamento (*feedforward* e ação integral aumentada) e tempo discreto (`SampleHold` sincronizado a $T_s > 0$), reafirmando explicitamente a fronteira passiva `ADR-013` (nenhuma execução automática no ControlLab Web; execução externa pelo usuário no PathView `0.21.0` / PathSim `0.31.0`) e o bloqueio de politopos incertos sem estimador explícito (`ADR-006`).
   - **Seção 10.2 (Aba 1 Estável)**: documenta `ARX`, `OE`, `MOESP`/`N4SID`, critérios `AIC`/`AICc`/`BIC`/`FPE`, persistência de excitação (`PE`), teste de Ljung-Box ($Q_{\text{LB}}$ e $p$-valor) e bandas de 95% ($\pm 1{,}96/\sqrt{N}$) e 99% ($\pm 2{,}58/\sqrt{N}$) em $R_{ee}(\tau)$ e $R_{ue}(\tau)$.
   - **Seções 10.3 e 10.4**: documentam fielmente a Galeria de Exemplos Prontos (os 4 projetos `.ctrlab`, confirmação não destrutiva inline, `Esc` com retorno de foco e passividade `code_executed = false`) e o Relatório Técnico da Sessão (HTML autocontido com `@media print` A4, proveniência R-27 e sanitização `escapeHtml`).
   - **Integridade de Links e PDF**: verificação automatizada confirmou `0` links relativos ou âncoras quebrados em `docs/README.md` (`28/28`) e em `docs/manual/Manual_de_Uso_ControlLab_Web.md` (`44/44`), além de cabeçalho `%PDF-1.4` e marcador `%%EOF` válidos em `docs/manual/Manual_de_Uso_ControlLab_Web.pdf` (`4.272.329 B`).
3. **Observação Explícita F9 para `WP-PH14-06` (`scripts/build_release.py`)**:
   - Confirmou-se durante a auditoria que `scripts/build_release.py` (de propriedade exclusiva da Frente `F9`) ainda **não** referencia `web/public/examples/` e, portanto, `npm --prefix web run build` não popula `web/dist/examples/` nesta entrega (o que respeita estritamente o isolamento de ownership da Frente `F8`).
   - **Ação registrada para `WP-PH14-06` (`F9`)**: `scripts/build_release.py` deve ser atualizado em `WP-PH14-06` para copiar os arquivos `web/public/examples/*.ctrlab` para `web/dist/examples/` (incluindo-os no manifesto/inventário de build estático) antes dos ensaios E2E Playwright e publicação de release.

---

## 3. Evidências de Execução Independente (F9)

Comandos executados com `PATH="/home/antigravity/.venv/bin:$PATH"` sobre a árvore auditada (`HEAD 7225891eda0a9feee27e9eeb2446c8e92a878b30`):

1. `git diff --check` -> sem erros de whitespace ou marcadores de conflito (exit `0`).
2. `npm --prefix web run typecheck` -> `tsc -p tsconfig.json --noEmit` sem erros (exit `0`).
3. `node --test tests/unit/f8/phase14_gallery_assets.test.ts` -> **`2 passed, 0 failed`** (`# tests 2`, `# pass 2`, `# fail 0`, `duration_ms 307.30`, exit `0`).
4. `npm --prefix web run build` -> build completo da aplicação web + wheel `control_lab-1.0.0-py3-none-any.whl` + `Verified integrity and inventory of 42 local assets.` (exit `0`).
5. `python3 scripts/project_governance.py` -> `{"accepted": 154, "corrective_packages": 24, "work_packages": 156}` (exit `0`).
6. Verificação passiva Python (`control_lab.io.ctrlab.load_ctrlab` + paridade byte a byte + `%PDF-1.4`) -> `ALL PASSIVE BINARY CHECKS PASSED` (exit `0`).

---

## 4. Checklist do Apêndice E (10 Itens Obrigatórios)

| # | Item do Apêndice E | Evidência Auditada | Status |
|---|---|---|---|
| 1 | API foi testada com contrato F1/F9 aprovado e fornecido a consumidores F7/F8? | Os 4 arquivos `.ctrlab` foram validados diretamente com `control_lab.io.ctrlab.load_ctrlab` (contrato F1) e com `loadGalleryExampleProject` / `EXAMPLE_PROJECT_CATALOG` (contrato F7 auditado em `WP-PH14-03`). | CONFORME |
| 2 | Saída contém status, diagnósticos e proveniência, inclusive casos de falha? | Todos os 4 `.ctrlab` retornam `status == "success"` com `code_executed == False`, manifesto estruturado e SHA-256 verificado no carregador da galeria; a documentação descreve explicitamente os diagnósticos e mensagens de bloqueio (`ADR-013`/`ADR-006`). | CONFORME |
| 3 | Testes analíticos foram escritos antes da otimização prematura? | `tests/unit/f8/phase14_gallery_assets.test.ts` valida deterministicamente presença física, assinatura ZIP `PK\x03\x04`, teto de 16 MiB, espelho em `docs/manual/assets/` e importação passiva de cada um dos 4 projetos. | CONFORME |
| 4 | Existe confronto independente da implementação, em vez de autorreferência? | A auditoria F9 executou verificação independente em Python com `control_lab.io.ctrlab.load_ctrlab`, conferiu hashes SHA-256 de paridade byte a byte, auditou 72 links relativos/âncoras em Markdown, verificou o cabeçalho/EOF do PDF e rodou `typecheck`, `node --test`, `build`, `git diff --check` e `project_governance.py`. | CONFORME |
| 5 | O PR respeita ownership e não modificou mocks/expected values para esconder defeito? | `git status --short` comprova alterações estritamente em `docs/manual/`, `docs/README.md`, `web/public/` e `tests/unit/f8/`. Nenhum arquivo de `scripts/`, `contracts/`, `control_lab/` ou `tests/oracles/` foi tocado. | CONFORME |
| 6 | O mesmo teste funciona em CPython e Pyodide no domínio anunciado? | Os projetos `.ctrlab` são arquivos ZIP estritamente passivos (JSON/CSV) validados em CPython (`load_ctrlab`) e via carregador web compatível com Pyodide (`loadGalleryExampleProject`), sem dependências de plataforma. | CONFORME |
| 7 | Alterações de schema tiveram migração/versão e revisão F9? | Nenhuma alteração em `contracts/schemas/`; os 4 `.ctrlab` seguem integralmente o schema vigente do formato `.ctrlab` aprovado por F1/F9. | CONFORME |
| 8 | Logs, matrizes de fixture e resultados de benchmark foram anexados? | Tabela completa de tamanhos, SHA-256 e resultados de `load_ctrlab`, link-check, PDF, `typecheck`, `node --test`, `build` e `project_governance.py` registrados nas Seções 1, 2 e 3. | CONFORME |
| 9 | Um método experimental permanece visualmente classificado como tal? | A Seção 10.1 do manual mantém o aviso explícito de execução externa sob `ADR-013` para a exportação `.pvm` TS/PDC e documenta o bloqueio `ADR-006`, enquanto a Seção 10.2 reflete a promoção validada da Aba 1 para status estável. | CONFORME |
| 10 | Qualquer limitação conhecida tem issue e mensagens de falha adequadas? | Registrado explicitamente na Seção 2 que `scripts/build_release.py` (propriedade F9) precisa copiar `web/public/examples/*.ctrlab` para `web/dist/examples/` durante `WP-PH14-06` para disponibilizar os arquivos no bundle estático final. | CONFORME |

---

## 5. Assinatura da auditoria

- **Veredito F9**: `accepted`
- **Revisor independente**: `F9 (f9-integration-qa)`
- **Commit SHA auditado**: `7225891eda0a9feee27e9eeb2446c8e92a878b30`
- **Data (UTC)**: `2026-12-03`
