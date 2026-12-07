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

### 5. Observador TS Não Medido, Registro PDC/Observador e Presets LMI — Abas 6 e 7 (`control_lab/fuzzy/`, `control_lab/optimization/` e `web/`)
- **Decomposição automática em base medida $(\bar{A}_i, \bar{C}_i)$ + vértices de perturbação $(\Delta A_k, \Delta C_k)$:**
  - Extração automática das matrizes $\bar{A}(z_m), \bar{C}(z_m)$ contendo exclusivamente os termos constantes e dependentes de premissas medidas ($r_m = 2^{|\mathcal{P}_m|}$ regras agendáveis pelo observador), separando os termos não medidos em $\phi(z_m, x, u)$ e $\psi(z_m, x, u)$.
  - **3 modos explícitos na Aba 7 (`#lmi-ts-obs-method`):**
    1. `dmvt_nonlinearity` — cálculo automático dos vértices setoriais via Teorema do Valor Médio Diferencial (Zemouche & Boutayeb, 2013; Nguyen et al., 2021) sobre $\partial \phi / \partial x_{\mathcal{U}}$ e $\partial \psi / \partial x_{\mathcal{U}}$.
    2. `gradient_factorization` — cálculo automático via fatoração algébrica incremental do gradiente com extração de acoplamento direcional (Quintana, Estrada-Manzo & Bernal, *FSS* 2020, `10.1016/j.fss.2020.04.012`).
    3. `user_defined` — vértices $\Delta A_k, \Delta C_k$ informados manualmente pelo usuário sobre a base medida $(\bar{A}_i, \bar{C}_i)$.
- **Registro no Workspace de leis de controle PDC e Observadores TS:**
  - Registro completo de `PDCController` e de Observadores TS (`DynamicController` `observer_based` com metadados `ts_observer`) em `TypedObjectWorkspace` e exibição dedicada no Workspace Dock, tanto a partir do editor principal de LMIs (`K[i]` / `L[i]`) quanto do painel de observador TS.
- **Presets LMI adicionais na Aba 7:**
  - `regional_pole_placement_lmi` ($\mathcal{D}$-estabilidade / alocação regional de polos) e `hinf_brl_lmi` (síntese $H_\infty$ via Bounded Real Lemma).

## Critérios de aceite

| ID | Evidência |
| --- | --- |
| T-PH15-01 | Todas as novas operações RPC em `control_lab/core/rpc.py` passam em `ruff`, `mypy` e testes unitários F1 com validação estrita de schema, finitude e passividade ADR-013. |
| T-PH15-02 | Contratos TypeScript (`protocol.ts`, `client.ts`, `mock_adapter.ts`, `payload_references.ts`) cobrem todas as operações novas e legadas sem UI, com `typecheck` e testes F7 100% verdes. |
| T-PH15-03 | Aba 1 expõe seleção automática de ordem (com tabela recolhível e indicação SVD de subespaços), pré-processamento/split, checagem PE, gerador PRBS e exportação CSV; Aba 2 expõe síntese analítica PID/Lead/Lag/Lead-Lag com registro no Workspace. |
| T-PH15-04 | Aba 3 expõe alocação de polos, LQI, Kalman, discretização ZOH, painel PBH/Gramianos e calculadora CARE/DARE/Lyapunov/Sylvester com testes F8. |
| T-PH15-05 | Workspace expõe Interconexão e importação passiva `.pvm` + extração LTI; Aba 7 decompõe automaticamente $(\bar{A}_i, \bar{C}_i)$ e $(\Delta A_k, \Delta C_k)$ nos modos DMVT e Fatoração do Gradiente (além do modo manual `user_defined`), registra `PDCController` e Observadores TS no Workspace Dock e expõe presets LMI $\mathcal{D}$-estabilidade e $H_\infty$ BRL. |
| T-PH15-05F | **Obrigatório para aceitar o WP-PH15-05F e encerrar a Fase 15 pela F9.** A prévia, os blocos canônicos e as exportações CVXPY/YALMIP do observador TS devem reproduzir o caso analítico abaixo. Viabilidade do solver não substitui essa evidência. |
| T-PH15-06 | Oráculos independentes F9, suíte Playwright E2E da Fase 15, regressões de segurança/passividade e manual Markdown/PDF atualizados e aprovados no CI (Jobs A–G). |

### T-PH15-05F — Oráculo independente dos termos cruzados do observador TS

**Caso de referência (aritmético, não um projeto de observador).** Use um estado, uma entrada, uma saída, duas regras medidas e dois vértices de perturbação: $\bar A=(-1,-4)$, $\bar C=(5,7)$, $\Delta A=(1,-2)$, $\Delta C=(11,13)$ e $\alpha=0.2$. A planta bruta tem quatro regras; há apenas dois ganhos de decisão, $N_1$ e $N_2$. O teste também usa um terceiro vértice $(\Delta A_3,\Delta C_3)=(2,17)$ para distinguir $K$ de $N_m$.

Defina $G_{ijk}=\operatorname{He}(P(\bar A_i+\Delta A_k)-N_j(\bar C_i+\Delta C_k))+2\alpha P$. As desigualdades são $P>0$, $G_{iik}<0$ e $G_{ijk}+G_{jik}<0$ para $j>i$. Os termos da tabela estão no sinal do cone PSD e na ordem $(P,N_1,N_2)$, **sem** o deslocamento da margem estrita:

| Bloco | $k=1$ | $k=2$ | $k=3$ (caso adicional) |
| --- | --- | --- | --- |
| $-G_{11k}$ | $(-0.4,32,0)$ | $(5.6,36,0)$ | $(-2.4,44,0)$ |
| $-G_{22k}$ | $(5.6,0,36)$ | $(11.6,0,40)$ | $(3.6,0,48)$ |
| $-(G_{12k}+G_{21k})$ | $(5.2,36,32)$ | $(17.2,40,36)$ | $(1.2,48,44)$ |

O bloco de positividade tem coeficientes $(1,0,0)$. São **7 blocos** no caso principal e **10** com três vértices, incluindo $P>0$. É válida a normalização que divide a soma cruzada inteira por dois, desde que aplicada a todos os vértices e preservada nas exportações. Não são equivalentes: trocar os índices de $\bar C$ nos termos cruzados, congelar $k$ ou omitir a contribuição duplicada de $\Delta A_k$ na soma completa.

**Execução e evidência obrigatórias:**

1. Na raiz do repositório, rode o [teste automatizado da F9](../../tests/oracles/phase15_ts_observer_cross.test.mjs) com Node 24:
   ```sh
   CL_REQUIRE_PHASE15_05F=1 node --test tests/oracles/phase15_ts_observer_cross.test.mjs
   ```
   Ele compara a contagem da prévia e todos os coeficientes e margens dos blocos nos formatos denso e *packed*, sem chamar um solver. A autochecagem usa uma formulação expandida e demonstra que trocar os índices de saída ou fixar a contribuição de $\Delta C_k$ é detectado. O teste quantificado deve passar. A suíte geral roda a autochecagem sem a condição futura; rodar apenas a autochecagem não satisfaz o critério, e a variável acima é obrigatória no comando de aceite.
2. Na Aba 7, crie ou carregue uma planta TS parcialmente observada de quatro regras na ordem binária `00, 01, 10, 11`, primeira premissa medida. Use $(A,C)=(-2,4),(0,6),(-5,6),(-3,8)$, com $B=1,D=0$ em todas as regras. As médias por premissa medida reproduzem $\bar A$ e $\bar C$ do caso. No modo manual (`user_defined`), informe `[[[1]], [[-2]]]` em `dA` e `[[[11]], [[13]]]` em `dC`. Gere a DSL pelo botão do observador, sem editar as restrições, confira os **7 blocos** na prévia e exporte a DSL como `observador.lmi`. Valide o texto produzido pela própria interface:
   ```sh
   TS_OBS_05F_DSL=observador.lmi node --test tests/oracles/phase15_ts_observer_cross.test.mjs
   ```
3. Exporte **CVXPY** e **YALMIP** da mesma sessão. Execute os scripts offline até a montagem das restrições, sem chamar o solver. Se a exportação trouxer espaços reservados para as matrizes, preencha apenas os dados do caso; não corrija índices, laços ou desigualdades nos arquivos gerados. Para cada formato, avalie a folga escalar de cada uma das sete restrições com $(P,N_1,N_2)=(0,0,0)$ e com os três vetores unitários. Pode-se usar `constraint.args[0].value` em cones PSD do CVXPY (ou lado direito menos o esquerdo em uma desigualdade `<=`) e `assign` / `check(Constraints)` para as restrições escalares no YALMIP. Subtraia a avaliação na origem para isolar cada coeficiente; compare com o cone canônico, com erro absoluto máximo $10^{-9}$. Na origem, confira separadamente o sinal e o valor da margem declarada pelo exportador. Registre a normalização efetivamente usada e a correspondência dos sete blocos. Executar o MATLAB/YALMIP é parte da evidência de fechamento; se não estiver disponível, registre a pendência em vez de dar o critério por satisfeito.

O handoff do 05F deve anexar o resultado do oráculo e a evidência das exportações. O parecer de encerramento da Fase 15 deve repetir ou referenciar essas evidências no commit candidato e registrar **T-PH15-05F aprovado**; ausência de evidência ou qualquer divergência impede o fechamento.

## WorkPackages

| WorkPackage | Frente | Entrega |
| --- | --- | --- |
| `WP-PH15-01-F1-MISSING-ENGINE-RPCS` | F1 | Expor em `rpc.py` os handlers faltantes de Identificação, SISO (`design_pid/lead/lag/lead_lag`), I/O (`extract_lti_from_pvm`, `dataset_to_csv`) e Observador TS não medido. |
| `WP-PH15-02-F7-PHASE15-BRIDGE-CONTRACTS` | F7 | Contratos RPC TypeScript, métodos de `client.ts`, `mock_adapter.ts` e testes F7 para todas as operações da Fase 15 (novas e legadas sem UI). |
| `WP-PH15-03-F8-TAB1-ID-AND-TAB2-SISO-PARITY` | F8 | UI da Aba 1 (seleção de ordem + SVD, pré-processamento/split, PE, PRBS, CSV) e Aba 2 (síntese analítica PID/Lead/Lag/Lead-Lag). |
| `WP-PH15-04-F8-TAB3-STATESPACE-FULL-PARITY` | F8 | UI da Aba 3 (Alocação de Polos, LQI, Kalman, ZOH, PBH/Gramianos/Hankel e equações CARE/DARE/Lyapunov/Sylvester). |
| `WP-PH15-05-F8-WORKSPACE-INTERCONNECT-PVM-AND-TAB7-PRESETS` | F8 | Workspace (Interconexão e importação passiva `.pvm` + extração LTI), tabela recolhível na Aba 1 e presets LMI $\mathcal{D}$-estabilidade e $H_\infty$ BRL. |
| `WP-PH15-05B-F5-TS-OBS-AUTO-DECOMP` | F5 | Decomposição automática em matrizes medidas $(\bar{A}_i, \bar{C}_i)$ e cálculo automático de $(\Delta A_k, \Delta C_k)$ via DMVT e Fatoração Exata do Gradiente (mais modo `user_defined`) e simulação fiel planta vs. observador medido. |
| `WP-PH15-05C-F1-TS-OBS-SPEC-RPC` | F1 | Expor `fuzzy.derive_ts_unmeasured_observer_spec` e integrar base medida + DTO canônico de observador em `optimization.ts_unmeasured_observer_lmi` e `fuzzy.simulate_ts_unmeasured_observer`. |
| `WP-PH15-05D-F7-TS-OBS-BRIDGE` | F7 | Contratos RPC TypeScript, `client.ts`, `mock_adapter.ts` e `payload_references.ts` para `fuzzy.derive_ts_unmeasured_observer_spec` e payloads atualizados do observador TS. |
| `WP-PH15-05E-F8-TS-OBS-UI-AND-WORKSPACE-REG` | F8 | Aba 7 com 3 modos (`dmvt_nonlinearity`, `gradient_factorization`, `user_defined`), tokens `Am[i]`/`Cm[i]` no compilador DSL, e registro completo no Workspace Dock tanto de `PDCController` quanto de Observadores TS projetados. |
| `WP-PH15-05F-F8-LMI-DSL-3INDEX-FORALL-AND-NONLINEAR-OUTPUT-OBS` | F8 | Suportar `forall` com 3+ índices na DSL LMI (`forall i, j, k where j > i:`), prévia matemática e exportadores CVXPY/YALMIP, atualizando o gerador do Observador TS para emitir os termos cruzados exatos entre $N_i, N_j$ e $(\bar{C}_j + \Delta C_k), (\bar{C}_i + \Delta C_k)$ para saídas não lineares. |
| `WP-PH15-05G-F1-COMPOSE-PDC-OBSERVER-DYNAMIC-CTRL` | F1 | Implementar composição compatível de `PDCController` + Observador TS (premissas medidas ou não medidas) em `DynamicController` canônico (`observer_based`) e expor o RPC `core.compose_pdc_observer` com checagem dimensional e aviso do princípio da separação. |
| `WP-PH15-05H-F7-COMPOSE-PDC-OBSERVER-BRIDGE` | F7 | Contratos TypeScript, `client.composePdcObserver`, handler `beta` em `mock_adapter.ts` e resolução `pdc_ref`/`observer_ref` em `payload_references.ts`. |
| `WP-PH15-05I-F8-WORKSPACE-COMPOSE-PDC-OBSERVER-UI` | F8 | Fluxo no Workspace Dock para unir `PDCController` + Observador TS compatíveis registrados no Workspace em um `DynamicController` composto com badge dedicado. |
| `WP-PH15-06-F8-PHASE15-MANUAL-UPDATE` | F8 | Atualizar Manual Markdown, regenerar PDF A4 e atualizar `docs/README.md` com os novos fluxos da Fase 15. |
| `WP-PH15-07-F9-PHASE15-PARITY-AUDIT-AND-E2E` | F9 | Oráculos independentes, suíte Playwright E2E da Fase 15, verificação de segurança/passividade e parecer de encerramento. |

O [estado do projeto](../../PROJECT_STATE.json) registra dependências, caminhos permitidos, comandos de aceite e pareceres F9.
