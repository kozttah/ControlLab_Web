# Fase 15 — Paridade Motor → Interface (Exposição de Funcionalidades Científicas Ocultas)

Após o encerramento das Fases 13 e 14, um inventário sistemático cruzando as exportações públicas de `control_lab/`, as 59 operações de `SUPPORTED_OPERATIONS` em `control_lab/core/rpc.py` e as chamadas reais em `web/features/` e `web/app/` revelou um conjunto expressivo de capacidades científicas já implementadas e testadas no motor Python que ainda não estavam expostas na interface Web.

A Fase 15 elimina essas lacunas de paridade sem reimplementar matemática no frontend: toda função científica continua executando exclusivamente no motor Python/Pyodide sob contratos RPC tipados e política passiva ADR-013.

## Inventário das lacunas levantadas

### 1. Identificação de Sistemas — Aba 1 (`control_lab/identification/` e `control_lab/io/`)
- **Sem RPC nem UI:**
  - `select_model_order` / `select_arx_order` — varredura automática de ordens candidatas (`ARX`, `OE`, `MOESP`/`N4SID`) com tabela comparativa **AIC / AICc / BIC / FPE** e recomendação determinística.
  - `preprocess_dataset` e `split_train_validation` — pré-processamento explícito (remoção de média/tendência, padronização sem vazamento de validação) e divisão cronológica configurável.
  - `check_persistence_of_excitation` — diagnóstico pré-estimação da ordem de excitação do dataset.
  - `generate_prbs` — gerador de sinal PRBS configurável para criação de datasets didáticos/sintéticos.
  - `dataset_to_csv` — exportação de dataset (original, pré-processado ou PRBS) em `.csv`.

### 2. Frequência SISO — Aba 2 (`control_lab/frequency/siso/`)
- **Sem RPC nem UI:**
  - `design_pid`, `design_lead`, `design_lag`, `design_lead_lag` — síntese analítica assistida por especificações (margem de fase, frequência de cruzamento, erro estacionário) com registro direto do compensador no Workspace.

### 3. Espaço de Estados — Aba 3 (`control_lab/statespace/`)
- **RPC já existente em `rpc.py`, mas sem UI:**
  - `statespace.design_pole_placement` — alocação de polos por realimentação de estados.
  - `statespace.design_lqi` — controlador ótimo com ação integral para rastreamento sem erro estacionário.
  - `statespace.design_kalman` — filtro de Kalman estacionário ($Q_n, R_n$).
  - `statespace.discretize_zoh` — discretização ZOH ($T_s$) gerando novo modelo discreto no Workspace.
  - `statespace.check_pbh` e `statespace.gramians` — diagnóstico estrutural PBH modo a modo, Gramianos $W_c, W_o$ e valores singulares de Hankel.
  - `statespace.solve_care`, `statespace.solve_dare`, `statespace.solve_lyapunov`, `statespace.solve_sylvester` — calculadora de equações matriciais de controle com verificação de resíduo.

### 4. Workspace — Interconexão e Importação Passiva `.pvm` (`control_lab/core/` e `control_lab/io/`)
- **RPC já existente em `rpc.py`, mas sem UI:**
  - `core.interconnect` — composição de sistemas do Workspace em série, paralelo ou realimentação gerando novo modelo no Workspace.
  - `io.import_pvm` — importação estritamente passiva de arquivos `.pvm` (ADR-013) para inspeção de grafo e metadados.
- **Sem RPC nem UI:**
  - `extract_lti_from_pvm` — extração de modelo `StateSpace` LTI a partir de `.pvm` linear compatível para o Workspace.

### 5. Observador TS Não Medido e Presets LMI — Abas 6 e 7 (`control_lab/fuzzy/` e `control_lab/optimization/`)
- **Sem RPC nem UI:**
  - `ts_unmeasured_observer_lmi` e `simulate_ts_unmeasured_observer` — síntese LMI e simulação do erro de estimação para observador Takagi–Sugeno com premissas não medidas (`ts_partially_observed`).
- **Templates já existentes no motor/RPC, mas sem preset dedicado na Aba 7:**
  - `regional_pole_placement_lmi` ($\mathcal{D}$-estabilidade / alocação regional de polos) e `hinf_brl_lmi` (síntese $H_\infty$ via Bounded Real Lemma).

## Critérios de aceite

| ID | Evidência |
| --- | --- |
| T-PH15-01 | Todas as novas operações RPC em `control_lab/core/rpc.py` passam em `ruff`, `mypy` e testes unitários F1 com validação estrita de schema, finitude e passividade ADR-013. |
| T-PH15-02 | Contratos TypeScript (`protocol.ts`, `client.ts`, `mock_adapter.ts`, `payload_references.ts`) cobrem todas as operações novas e legadas sem UI, com `typecheck` e testes F7 100% verdes. |
| T-PH15-03 | Aba 1 expõe seleção automática de ordem, pré-processamento/split, checagem PE, gerador PRBS e exportação CSV; Aba 2 expõe síntese analítica PID/Lead/Lag/Lead-Lag com registro no Workspace. |
| T-PH15-04 | Aba 3 expõe alocação de polos, LQI, Kalman, discretização ZOH, painel PBH/Gramianos e calculadora CARE/DARE/Lyapunov/Sylvester com testes F8. |
| T-PH15-05 | Workspace expõe Interconexão (série/paralelo/realimentação) e importação passiva `.pvm` + extração LTI; Abas 6/7 expõem observador TS não medido e presets LMI de $\mathcal{D}$-estabilidade e $H_\infty$ BRL. |
| T-PH15-06 | Oráculos independentes F9, suíte Playwright E2E da Fase 15, regressões de segurança/passividade e manual Markdown/PDF atualizados e aprovados no CI (Jobs A–G). |

## WorkPackages

| WorkPackage | Frente | Entrega |
| --- | --- | --- |
| `WP-PH15-01-F1-MISSING-ENGINE-RPCS` | F1 | Expor em `rpc.py` os handlers faltantes de Identificação, SISO (`design_pid/lead/lag/lead_lag`), I/O (`extract_lti_from_pvm`, `dataset_to_csv`) e Observador TS não medido. |
| `WP-PH15-02-F7-PHASE15-BRIDGE-CONTRACTS` | F7 | Contratos RPC TypeScript, métodos de `client.ts`, `mock_adapter.ts` e testes F7 para todas as operações da Fase 15 (novas e legadas sem UI). |
| `WP-PH15-03-F8-TAB1-ID-AND-TAB2-SISO-PARITY` | F8 | UI da Aba 1 (seleção de ordem, pré-processamento/split, PE, PRBS, CSV) e Aba 2 (síntese analítica PID/Lead/Lag/Lead-Lag). |
| `WP-PH15-04-F8-TAB3-STATESPACE-FULL-PARITY` | F8 | UI da Aba 3 (Alocação de Polos, LQI, Kalman, ZOH, PBH/Gramianos/Hankel e equações CARE/DARE/Lyapunov/Sylvester). |
| `WP-PH15-05-F8-WORKSPACE-INTERCONNECT-PVM-AND-TAB7-PRESETS` | F8 | Workspace (Interconexão e importação passiva `.pvm` + extração LTI) e Abas 6/7 (Observador TS não medido + presets LMI $\mathcal{D}$-estabilidade e $H_\infty$ BRL). |
| `WP-PH15-06-F8-PHASE15-MANUAL-UPDATE` | F8 | Atualizar Manual Markdown, regenerar PDF A4 e atualizar `docs/README.md` com os novos fluxos da Fase 15. |
| `WP-PH15-07-F9-PHASE15-PARITY-AUDIT-AND-E2E` | F9 | Oráculos independentes, suíte Playwright E2E da Fase 15, verificação de segurança/passividade e parecer de encerramento. |

O [estado do projeto](../../PROJECT_STATE.json) registra dependências, caminhos permitidos, comandos de aceite e pareceres F9.
