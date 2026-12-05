# Handoff e Auditoria F9 — WP-PH15-05B-F5-TS-OBS-AUTO-DECOMP

**WorkPackage:** `WP-PH15-05B-F5-TS-OBS-AUTO-DECOMP`  
**Frente produtora:** F5 (`f5-fuzzy-ts`)  
**Fase:** `Phase15-Engine-To-UI-Feature-Parity`  
**Normas aplicáveis:** `CL-DIR-001` (Seções 13.1, 13.2, 13.11, `R-05`, `R-10`, `R-21` e Apêndice E), `ADR-013`, `docs/architecture/Phase15-Engine-To-UI-Feature-Parity.md` (`T-PH15-05`)  
**Commit base (HEAD):** `1389c48f0ce8ae37befc3859324fc2d34e0a6fbd` (+ incremento local F5 em `control_lab/fuzzy/` e `tests/unit/f5/test_phase15_ts_observer_auto_decomp.py`)  
**Data (UTC):** `2026-12-05`

## 1. Escopo da entrega auditada

A entrega da frente F5 implementa a decomposição automática de modelos Takagi–Sugeno (`TSStateSpace`, simbólicos qLPV via Setor/TPMT/FEMT ou puramente por vértices) na base medida $(\bar{A}_i, \bar{C}_i)_{i=1}^{r_m}$ agendável pelo observador ($r_m = 2^{|\mathcal{P}_m|}$) e nos vértices de perturbação $(\Delta A_k, \Delta C_k)$, além dos callbacks de simulação fiel sem vazamento de estados não medidos:

1. **Extensão do motor simbólico determinístico (`control_lab/fuzzy/symbolic_qlpv.py`):**
   - Primitivas suaves $C^\infty$ na origem para derivadas analíticas: `dsinc_rad(u)` e `dcos1m_div_u(u)` (expansões de Taylor estáveis para $|u| < 10^{-3}$), além das identidades exatas de simplificação `sinc_rad(u) * u -> sin(u)` e `cos1m_div_u(u) * u -> 1 - cos(u)` em `simplify_ast`.
   - Diferenciação simbólica exata sobre AST tipada (`differentiate_expression`), substituição algébrica (`substitute_variables`), construção canônica (`build_parsed_expression`) e partição aditiva exata (`split_additive_by_variables`) separando termos constantes/medidos de termos dependentes de variáveis não medidas.
2. **Decomposição automática e 3 modos de síntese (`control_lab/fuzzy/ts_observer.py`):**
   - `derive_ts_unmeasured_observer_spec` e `SUPPORTED_TS_OBSERVER_METHODS = {"dmvt_nonlinearity", "gradient_factorization", "user_defined"}`:
     - Extração da base medida $(\bar{A}_i, \bar{B}_i, \bar{C}_i)$ exclusivamente sobre premissas medidas ($r_m = 2^{|\mathcal{P}_m|}$ na convenção binária canônica idêntica a `derive_ts_sector`, ou agrupamento/média de regras medidas para modelos apenas por vértices, com $r_m = 1$ quando $|\mathcal{P}_m| = 0$).
     - Isolamento das parcelas não medidas $\phi(z_m, x, u)$ e $\psi(z_m, x, u)$ com detecção segura de estados isolados em sensores lineares constantes sem não linearidade de saída (`_infer_sensor_isolated_states`).
     - Modo `dmvt_nonlinearity` (Zemouche & Boutayeb, 2013; Nguyen et al., 2021): extremos globais certificados das derivadas parciais $\partial \phi / \partial x_{\mathcal{U}}$ e $\partial \psi / \partial x_{\mathcal{U}}$ gerando os cantos setoriais entrada a entrada.
     - Modo `gradient_factorization` (Quintana, Estrada-Manzo & Bernal, *Fuzzy Sets and Systems* 2020, `10.1016/j.fss.2020.04.012`): construção telescópica coordenada a coordenada de $G(x, \tilde{x})$ nas colunas não medidas (com quadratura de Simpson das derivadas exatas para $|\delta| \le 10^{-6}$), extração de acoplamento direcional via SVD centrada ($d_{\text{eff}}$ modos ortonormais) e polimento contínuo dos intervalos modais gerando $2^{d_{\text{eff}}}$ vértices acoplados.
     - Modo `user_defined`: aplicação e validação estrita de vértices $(\Delta A_k, \Delta C_k)$ fornecidos pelo usuário sobre a base medida $(\bar{A}_i, \bar{C}_i)$ extraída automaticamente.
   - Rejeição tipada de `TSStateSpace(kind="polytopic_uncertain")` com `HypothesisViolatedError` e de modelos discretos (`dt is not None`) com `UnsupportedModelError`.
3. **Simulação fiel planta vs. observador medido (`build_ts_observer_simulation_callbacks`, `simulate_ts_unmeasured_observer`) e exportações públicas (`control_lab/fuzzy/__init__.py`, `tests/unit/f5/test_phase15_ts_observer_auto_decomp.py`):**
   - Evolução RK4 da planta completa contra o observador agendado estritamente por $(y, \hat{x}, u)$, reconstruindo $\tilde{x}$ a partir de $y$ apenas nos sensores lineares isolados e preservando retrocompatibilidade total com callbacks explícitos legados.

## 2. Verificações técnicas, consistência matemática, segurança (R-21 / ADR-013) e ownership

- **Isolamento estrito de ownership (`git status --short`):** modificados apenas `control_lab/fuzzy/__init__.py`, `control_lab/fuzzy/symbolic_qlpv.py`, `control_lab/fuzzy/ts_observer.py` e adicionado `tests/unit/f5/test_phase15_ts_observer_auto_decomp.py`. Zero arquivos tocados fora de `control_lab/fuzzy/` e `tests/unit/f5/`.
- **Higiene estática e segurança (`R-21`, `ADR-013`):** varredura direta nos arquivos tocados confirmou zero ocorrências de `# noqa`, `# type: ignore`, `eval(`, `exec(`, `compile(` ou `linalg.inv`. Toda manipulação simbólica opera sobre AST imutável recursiva descendente.
- **Auditoria matemática independente (F9):**
  - **Extração medida $(\bar{A}_i, \bar{C}_i)$ e alinhamento de convenção binária:** verificado que `bit == 0` corresponde a $z_k = z_{k,\max}$ com peso $w_{k,0}(z_k) = (z_k - z_{k,\min})/(z_{k,\max} - z_{k,\min})$ tanto em `derive_ts_sector` quanto em `derive_ts_unmeasured_observer_spec` e `_measured_premise_sym`, garantindo $\sum_{i=1}^{r_m} h_i^{\text{meas}}(z_m) \bar{A}_i = \bar{A}(z_m)$ sem inversão de regras nem dupla contagem das premissas não medidas.
  - **Identidade de erro e acoplamento direcional em `gradient_factorization`:** como $\tilde{x}_j = x_j$ para $j \in \mathcal{M}$ (sensores lineares constantes isolados sem $\psi_\gamma$) e $\tilde{x}_j = \hat{x}_j$ para $j \in \mathcal{U}$, zerar as colunas $j \in \mathcal{M}$ de $G(x, \tilde{x})$ garante a identidade exata $G(x, \tilde{x})(x - \hat{x}) = G(x, \tilde{x})(x - \tilde{x}) = F(x, u) - F(\tilde{x}, u)$ mesmo durante o transitório em que $\hat{x}_{\mathcal{M}} \neq x_{\mathcal{M}}$. Oráculo numérico independente da F9 sobre 500 pares aleatórios $(x, \hat{x})$ fora da diagonal confirmou pertinência exata ao casco convexo acoplado ($2^1 = 2$ vértices com $d\phi_2 = -2\,d\phi_1$, resíduo $< 10^{-9}$).
  - **Não-vazamento de estados não medidos na simulação:** verificado por inspeção de escopo léxico/assinaturas em `simulate_ts_unmeasured_observer` (`meas_prem_cb(y_p, xh_cur, u_val)`, `tilde_x_cb(y_p, xh_cur)`, `obs_nl_cb(tilde_x, u_val)`, `obs_out_nl_cb(tilde_x, u_val)` jamais recebem `x_cur`) e por teste independente F9 em planta TPMT de 3 estados confirmando invariância à máquina (`atol=1e-14`) de `measured_premise_fn` frente a perturbações arbitrárias nos estados estimados não medidos.

## 3. Evidências de execução independente (F9)

| Verificação | Comando | Resultado |
| --- | --- | --- |
| Lint (`ruff`) | `ruff check control_lab tests` | `All checks passed!` (exit 0) |
| Tipagem estática (`mypy`) | `mypy $(find control_lab -mindepth 1 -maxdepth 1 -not -name io -not -name __pycache__ \| sort) && mypy control_lab/io` | `Success: no issues found in 70 source files` + `Success: no issues found in 7 source files` (exit 0) |
| Unitários F5 + regressões F6/F1 | `pytest tests/unit/f5/ tests/unit/f6/test_ts_unmeasured_observer_lmi.py tests/unit/f1/test_phase15_missing_engine_rpcs.py -q` | `173 passed in 31.95s` (`160` F5 + `13` F6/F1, exit 0) |
| Oráculo convexo/não-vazamento + fixtures ouro | Ensaio independente F9 (500 pares $(x, \hat{x})$ + TPMT 3 estados) + `python3 scripts/verify_fixtures.py` | `INDEPENDENT_ORACLE_OK` + 11 schemas e 7 fixtures ouro íntegros (exit 0) |
| Higiene de diff | `git diff --check` | Limpo (exit 0) |

## 4. Checklist de Handoff — Apêndice E

| Item | Questão | Resposta | Evidência | Auditoria F9 |
| --- | --- | --- | --- | --- |
| 1 | Contrato, dimensões, domínio e consumidores | SIM | `TSUnmeasuredObserverSpec`, `derive_ts_unmeasured_observer_spec`, `build_ts_observer_simulation_callbacks` e `simulate_ts_unmeasured_observer` validam dimensões, finitude `float64` imutável (`write=False`), métodos suportados e compatibilidade direta com `optimization.ts_unmeasured_observer_lmi`. | CONFORME |
| 2 | Status, diagnósticos e proveniência | SIM | Erros tipados (`HypothesisViolatedError` para `polytopic_uncertain`, `UnsupportedModelError` para `dt != None`, `ValidationError`, `DimensionMismatchError`, `NumericalInconclusiveError`) e metadados `ts_model_ref` (`id`, `revision`, `kind`, `n_plant_rules`, `n_measured_rules`, `decomposition_source`) com `references` bibliográficas explícitas. | CONFORME |
| 3 | Caso analítico antes da otimização | SIM | Casos analíticos fechados verificados antes da síntese SDP: derivadas na origem de `sinc_rad`/`cos1m_div_u`, extração exata de $(\bar{A}_i, \bar{C}_i)$ para $|\mathcal{P}_m|=0$ e $|\mathcal{P}_m|=1$, limites jacobianos DMVT $\cos(x_2) \in [0.5, 1.0]$ e acoplamento direcional exato $\Delta A_{1,1} = -2\,\Delta A_{0,1}$ em `gradient_factorization`. | CONFORME |
| 4 | Oráculo independente | SIM | Ensaio independente F9 validou inclusão convexa exata de $\phi(x) - \phi(\tilde{x})$ em 500 pares transitórios aleatórios $(x, \hat{x})$ e ausência de vazamento de estados não medidos em modelo TPMT de 3 estados (`INDEPENDENT_ORACLE_OK`), além das suítes F6/F1; oráculos dedicados de encerramento da Fase 15 rastreados em `WP-PH15-07-F9-PHASE15-PARITY-AUDIT-AND-E2E`. | CONFORME |
| 5 | Ownership e ouro | SIM | Alterações estritamente restritas a `allowed_paths` da F5 (`control_lab/fuzzy/`, `tests/unit/f5/`); `scripts/verify_fixtures.py` confirmou integridade SHA-256 e schema das 7 fixtures ouro e 11 schemas JSON. | CONFORME |
| 6 | CPython e Pyodide no domínio anunciado | SIM/ESCOPO | Validado integralmente em CPython (`173 passed`) usando apenas `numpy` e `scipy` (`linalg.svd`, `linalg.lstsq`, `optimize.minimize`, `optimize.minimize_scalar`, `stats.qmc.Sobol`) 100% compatíveis com Pyodide/Wasm; exposição RPC/bridge/UI/E2E pertence a `WP-PH15-05C`–`WP-PH15-07`. | CONFORME |
| 7 | Versionamento, schema e revisão | SIM | `TSUnmeasuredObserverSpec` mantém retrocompatibilidade total dos campos posicionais/nomeados existentes, adicionando campos opcionais com default seguro (`B_vertices`, `plant_*_vertices`, `measured_premises`, `unmeasured_premises`, `ts_model_ref`). | CONFORME |
| 8 | Logs, matrizes e benchmark | SIM/ESCOPO | Comandos e resultados objetivos registrados na Seção 3 (`ruff`, `mypy`, `pytest`, `verify_fixtures.py`, `git diff --check`); não há reivindicação de novo benchmark de tempo neste WP. | CONFORME |
| 9 | Experimental e maturidade | SIM | Teto explícito `max_sector_vertices=1024` contra explosão combinatória, política `R-21` sem `eval`/`exec` e nenhuma alteração em `control_lab/experimental/sdp_educational/`. | CONFORME |
| 10 | Limitações e acompanhamento | SIM | Exposição RPC (`WP-PH15-05C-F1-TS-OBS-SPEC-RPC`), contratos TypeScript/bridge (`WP-PH15-05D-F7-TS-OBS-BRIDGE`), UI da Aba 7 + registro no Workspace (`WP-PH15-05E-F8-TS-OBS-UI-AND-WORKSPACE-REG`), manual (`WP-PH15-06`) e auditoria final E2E (`WP-PH15-07`) seguem rastreados em `PROJECT_STATE.json`. | CONFORME |

## 5. Assinatura da auditoria

- Revisor independente: `f9-integration-qa` (Frente Independente F9)
- Commit SHA auditado: `1389c48f0ce8ae37befc3859324fc2d34e0a6fbd`
- Data (UTC): `2026-12-05`
- Veredito F9: accepted
- Escopo de aceite: `WP-PH15-05B-F5-TS-OBS-AUTO-DECOMP` (`T-PH15-05`, `R-05`, `R-10`, `R-21`) aprovado em CPython quanto a ownership estrito F5, diferenciação e partição simbólica segura (zero `eval`/`exec`, zero supressões `# noqa`/`# type: ignore`), exatidão matemática da base medida $(\bar{A}_i, \bar{C}_i)$ e dos vértices de perturbação nos modos `dmvt_nonlinearity`, `gradient_factorization` (acoplamento direcional SVD, Quintana et al. *FSS* 2020) e `user_defined`, isolamento estrito de sinais medidos na simulação planta vs. observador e ausência de regressões em F5/F6/F1 e fixtures ouro.
