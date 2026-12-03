# Handoff e Parecer F9 — `WP-PH14-02-F4-IDENTIFICATION-HARDENING`

- **WorkPackage**: `WP-PH14-02-F4-IDENTIFICATION-HARDENING`
- **Frente Produtora**: `F4 (f4-identification)`
- **Frente Revisora / Auditoria Independente**: `F9 (f9-integration-qa)`
- **Base HEAD SHA**: `3f5db58a19459e439a065872438f3a85f5967f1a`
- **Critério de Aceite Coberto**: `T-PH14-03` (escopo F4: endurecimento estatístico de `ARX`, `OE`, `MOESP/N4SID`, critérios de ordem `AIC/AICc/BIC/MDL/FPE`, persistência de excitação, testes de resíduos com Ljung-Box e bandas de 95%/99%, e divisão cronológica treino/validação sem vazamento)
- **Referências Normativas**: `AGENTS.md` (Seção 13.11 e Apêndice E), `docs/architecture/Phase14-PDC-Expansion-Id-And-Didactic-UX.md`

---

## 1. Escopo Auditado e Isolamento de Propriedade (`allowed_paths`)

Todos os arquivos modificados ou adicionados pertencem estritamente aos caminhos da Frente `F4` (`control_lab/identification/`, `tests/unit/f4/`), sem alterações em `contracts/`, `tests/oracles/`, `tests/security/`, `control_lab/core/`, `PROJECT_STATE.json` ou outras frentes:

| Arquivo F4 Auditado | SHA-256 | Resumo da Auditoria |
|---|---|---|
| `control_lab/identification/__init__.py` | `08d7dbce3a8620fff4f18f686177f755735abd1439ec4aaed650efbf676eff2c` | Exporta `split_train_validation`, `build_diagnostics_summary` e `select_model_order` mantendo compatibilidade retroativa integral de `__all__`. |
| `control_lab/identification/arx.py` | `3d060135c7f0ce38c989a4d324cecc28b962ac1e1b04e6213b5927a52af9605f` | Integra `evaluate_pe_for_estimator`, métricas padronizadas (`fit_percent`, `r2`, `rmse`, `nrmse`), `aicc`/`mdl`/`information_criteria`/`pe_diagnostics`/`residual_diagnostics`/`diagnostics_summary`, e estende `select_arx_order` para `aicc` e `mdl`. |
| `control_lab/identification/oe.py` | `322b84750ac412a834fa2a3a4253d3107de636adabdda1eadf60f02588966226` | Integra `evaluate_pe_for_estimator`, proteção contra contaminação treino/validação (`HypothesisViolatedError`), métricas padronizadas e `diagnostics_summary` JSON-finito. |
| `control_lab/identification/preprocessing.py` | `56d1ed4212682deaa75531a7fcccc9f7b9d61f7a09614516d54e50d397cd0f75` | Endurece `check_persistence_of_excitation` (Hankel bruto/centrado via SVD, `covariance_eigenvalues`, `max_order_satisfied` exato sem inflação de posto), adiciona `evaluate_pe_for_estimator`, `preprocess_dataset(..., fit_stats=...)` com ajuste linear/média/escala sem vazamento, e `split_train_validation` cronológico determinístico. |
| `control_lab/identification/subspace.py` | `be81098d1c2868c3867dbbfebecf22f1fce1fc5d7bc52c28b8437a4f83be9a4e` | Integra `evaluate_pe_for_estimator`, proteção contra contaminação treino/validação (`HypothesisViolatedError`), métricas padronizadas (`r2`, `nrmse`) e `diagnostics_summary` JSON-finito para `MOESP` e `N4SID`. |
| `control_lab/identification/validation.py` | `886af6cbd62dbeb0f20253f9c8f41dc31a2ede96e68a07bab04f4acf0029bb8b` | Endurece `compute_information_criteria` (`aic`, `aicc`, `bic`, `mdl`, `fpe`, `rss`, `n_params`, `n_eff`), `analyze_residuals` (Ljung-Box Q/p-valor via `scipy.stats.chi2.sf`, bandas 95%/99%, frações/lags excedentes, `whiteness_passed`/`independence_passed`), `build_diagnostics_summary` (JSON-finito) e `select_model_order` unificado. |
| `tests/unit/f4/test_phase14_identification_hardening.py` | `ff2036a0da11bf24ae1c8ffccef1c2f33dacc3aeb65ea0a1dd339cf026e9c1d3` | Nova suíte unitária cobrindo fórmulas exatas de AIC/AICc/BIC/MDL/FPE, `select_model_order` (ARX/MOESP), PE (PRBS/multisseno vs senoide/constante), Ljung-Box/bandas 95%/99% (branco vs colorido/correlacionado), divisão cronológica com zero vazamento e finitude JSON (`allow_nan=False`). |

---

## 2. Revisão Técnica: Precisão Matemática, Estatística e Qualidade

1. **Critérios de Informação e Seleção de Ordem (`compute_information_criteria`, `select_model_order`)**:
   - Covariância empírica $\hat{\Sigma}_e = \frac{1}{N_{\text{eff}}} E^T E$ (com piso numérico `1e-30` em SISO e `slogdet` regularizado em MIMO), $\text{AIC} = N_{\text{eff}}\ln\det(\hat{\Sigma}_e) + 2d$, $\text{BIC} = \text{MDL} = N_{\text{eff}}\ln\det(\hat{\Sigma}_e) + d\ln(N_{\text{eff}})$, $\text{AICc} = \text{AIC} + \frac{2d(d+1)}{N_{\text{eff}}-d-1}$ (para $N_{\text{eff}} > d+1$, senão `None`) e $\text{FPE} = \det(\hat{\Sigma}_e)\frac{N_{\text{eff}}+d}{N_{\text{eff}}-d}$ (para $N_{\text{eff}} > d$, senão `None`).
   - Contagem de parâmetros consistente por família: ARX $p(n_a + \sum n_b)$, OE $p(n_f + \sum n_b)$, Subespaços $n^2 + nm + pn + (pm \text{ se } D \neq 0)$.
   - `select_model_order` suporta `arx`, `oe`, `subspace`/`moesp`/`n4sid` e critérios `bic`, `mdl`, `aic`, `aicc`, `fpe`, `val_free_sim_fit`, `val_one_step_fit`, com desempate determinístico por `(score, n_params, idx)`.
2. **Persistência de Excitação (`check_persistence_of_excitation`, `evaluate_pe_for_estimator`)**:
   - Constrói matrizes de Hankel bruta $H_{\text{raw}}$ e centrada $H_{\text{cent}}$ e avalia valores singulares diretamente via `scipy.linalg.svdvals` sem formar $(H^T H)^{-1}$; os autovalores da covariância empírica satisfazem $\lambda_i = \sigma_i^2 / N_{\text{eff}}$.
   - O posto efetivo $\min(\text{rank}(H_{\text{raw}}), \text{rank}(H_{\text{cent}}))$ (ou `0` em canal constante) previne inflação artificial de posto por média residual em senoides de período não inteiro, e `max_order_satisfied` determina exatamente a maior ordem em $\{0, \dots, L\}$ (0 para constante, 2 para senoide única, $L$ para PRBS/multisseno).
3. **Testes de Resíduos (`analyze_residuals`)**:
   - Estatística de Ljung-Box exata $Q = N_{\text{eff}}(N_{\text{eff}}+2)\sum_{\tau=1}^{L_{\max}} \frac{R_{ee}(\tau)^2}{N_{\text{eff}}-\tau}$ e p-valor via `scipy.stats.chi2.sf(q_stat, df=max(1, lag_max - fit_dof))`.
   - Bandas assintóticas gaussianas $\pm z_{\alpha/2}/\sqrt{N_{\text{eff}}}$ para 95% e 99% via `scipy.stats.norm.ppf`, com relatório explícito de lags/frações excedentes e sinalizadores `whiteness_passed` e `independence_passed`.
4. **Zero Vazamento em Partição Cronológica (`split_train_validation`, `preprocess_dataset`)**:
   - Particionamento estritamente cronológico (`ds_train.t[-1] < ds_val.t[0]`) antes de qualquer pré-processamento; médias, inclinações/interceptos lineares (`lstsq`) e desvios padrão são ajustados exclusivamente sobre o treino e aplicados via `fit_stats` na validação.
   - `fit_oe` e `fit_subspace` agora rejeitam contaminação treino/validação idênticos com `HypothesisViolatedError`, alinhados a `fit_arx` e `validate_model`.
5. **Compatibilidade, Finitude JSON e Qualidade de Código**:
   - `build_diagnostics_summary` sanitiza todos os campos numéricos via `_finite_float_or_none`, garantindo serialização JSON estrita (`allow_nan=False`).
   - Compatibilidade retroativa integral com `control_lab/core/rpc.py` (`identification.fit_arx`, `fit_oe`, `fit_subspace`, `validate_model`) e com a fixture ouro `B-ARX-PRBS.json`.
   - Zero supressões `# noqa` ou `# type: ignore` nos arquivos auditados (`grep` retornou `NONE FOUND`).
6. **Delimitação de Escopo Fase 14**:
   - Este WorkPackage cobre o endurecimento estatístico F4 e sua validação unitária/regressão. A validação independente F9 com oráculos sintéticos de identificação e os testes E2E de promoção da Aba 1 fora do status *beta* (`T-PH14-03` ponta a ponta) pertencem explicitamente ao `WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE`.

---

## 3. Evidências de Execução Independente (F9)

Comandos executados com `PATH="/home/antigravity/.venv/bin:$PATH"` sobre a árvore auditada (`HEAD 3f5db58a19459e439a065872438f3a85f5967f1a`):

1. `ruff check control_lab tests` -> `All checks passed!` (exit `0`).
2. `mypy $(find control_lab -mindepth 1 -maxdepth 1 -not -name io -not -name __pycache__ | sort) && mypy control_lab/io` -> `Success: no issues found in 70 source files` e `Success: no issues found in 7 source files` (exit `0`).
3. `pytest tests/unit/f4/ tests/unit/f1/ -q` -> **`230 passed`** in `14.93s` (exit `0`).
4. `pytest tests/oracles/ tests/security/ --ignore=tests/security/test_real_browser_security.py -q` -> **`365 passed`** in `56.20s` (exit `0`).
5. `python3 scripts/verify_fixtures.py` -> 11 schemas JSON Draft 2020-12 válidos, 7/7 fixtures ouro (incluindo `B-ARX-PRBS.json`) com SHA-256 e schema OK, 4/4 exemplos OK (exit `0`).
6. `git diff --check` -> sem erros de espaçamento/whitespace (exit `0`).

---

## 4. Checklist do Apêndice E (10 Itens Obrigatórios)

| # | Item do Apêndice E | Evidência Auditada | Status |
|---|---|---|---|
| 1 | API foi testada com contrato F1/F9 aprovado e fornecido a consumidores F7/F8? | `fit_arx`, `fit_oe`, `fit_subspace`, `validate_model`, `check_persistence_of_excitation`, `analyze_residuals`, `compute_information_criteria`, `select_model_order`, `split_train_validation` e `build_diagnostics_summary` validados em `tests/unit/f4/` e `tests/unit/f1/` (`230 passed`), preservando integralmente os contratos RPC em `control_lab/core/rpc.py`. | CONFORME |
| 2 | Saída contém status, diagnósticos e proveniência, inclusive casos de falha? | Todos os estimadores e utilitários (`select_model_order`, `split_train_validation`, `check_persistence_of_excitation`, `validate_model`) retornam `Result` padronizado com `status`, `assumptions`, `diagnostics` (incluindo `diagnostics_summary` JSON-finito), `provenance`, `warnings` e `handle_id_failure` com erros tipados (`ValidationError`, `DimensionMismatchError`, `HypothesisViolatedError`). | CONFORME |
| 3 | Testes analíticos foram escritos antes da otimização prematura? | `test_phase14_identification_hardening.py` confronta diretamente as fórmulas analíticas exatas de AIC, AICc, BIC/MDL, FPE, RSS, estatística Q e p-valor de Ljung-Box, bandas gaussianas 95%/99%, postos de Hankel (senoide única = 2, constante = 0) e invariância zero-leakage sob perturbação severa do conjunto de validação. | CONFORME |
| 4 | Existe confronto independente da implementação, em vez de autorreferência? | Suíte independente `tests/oracles/` e `tests/security/` passou integralmente (`365 passed`), incluindo `B-ARX-PRBS.json` (`verify_fixtures.py` OK); o oráculo independente F9 em plantas sintéticas com ruído conhecido e a validação E2E de remoção do rótulo *beta* da Aba 1 estão rastreados em `WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE`. | CONFORME |
| 5 | O PR respeita ownership e não modificou mocks/expected values para esconder defeito? | Alterações estritamente restritas a `control_lab/identification/` e `tests/unit/f4/test_phase14_identification_hardening.py`; nenhuma alteração em `contracts/`, `tests/oracles/`, `tests/security/` ou outras frentes; fixtures ouro intactas (`verify_fixtures.py` OK) e zero supressões `# noqa` / `# type: ignore`. | CONFORME |
| 6 | O mesmo teste funciona em CPython e Pyodide no domínio anunciado? | Todos os novos diagnósticos e estimadores usam exclusivamente Python padrão, NumPy e SciPy (`scipy.linalg`, `scipy.signal`, `scipy.stats`), compatíveis com o runtime CPython e Pyodide sem dependências nativas externas. | CONFORME |
| 7 | Alterações de schema tiveram migração/versão e revisão F9? | Nenhuma quebra ou alteração nos schemas em `contracts/schemas/`; todas as extensões de `diagnostics` e `data` são aditivas e retrocompatíveis, com 11/11 schemas validados por `scripts/verify_fixtures.py`. | CONFORME |
| 8 | Logs, matrizes de fixture e resultados de benchmark foram anexados? | Hashes SHA-256 dos 7 arquivos F4 auditados e resultados completos de `ruff`, `mypy`, `pytest` (`230` F4+F1 e `365` oracles+security), `verify_fixtures.py` e `git diff --check` registrados nas Seções 1 e 3 deste parecer. | CONFORME |
| 9 | Um método experimental permanece visualmente classificado como tal? | A promoção da Aba 1 fora do status *beta* não foi antecipada neste WP de núcleo F4; permanece condicionada à conclusão de `WP-PH14-04-F8-PDC-UI-ID-PROMOTION-AND-DIDACTIC-UX` e aprovação independente de oráculos/E2E em `WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE`. | CONFORME |
| 10 | Qualquer limitação conhecida tem issue e mensagens de falha adequadas? | Séries curtas em PE usam fallback explícito (`short_series_fallback=True`), `aicc`/`fpe` retornam `None` quando $N_{\text{eff}} \le d+1$ ou $N_{\text{eff}} \le d$, contaminação treino/validação levanta `HypothesisViolatedError`, parâmetros inválidos retornam `Result(status='failure')` em português, e a validação F9 de oráculo sintético/E2E está rastreada em `WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE`. | CONFORME |

---

## 5. Assinatura da auditoria

- **Veredito F9**: `accepted`
- **Revisor independente**: `F9 (f9-integration-qa)`
- **Commit SHA auditado**: `3f5db58a19459e439a065872438f3a85f5967f1a`
- **Data (UTC)**: `2026-12-03`
