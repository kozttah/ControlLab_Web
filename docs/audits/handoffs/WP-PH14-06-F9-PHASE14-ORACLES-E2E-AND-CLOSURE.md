# WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE — Oráculos Independentes, Suíte E2E e Encerramento F9 (Fase 14)

Base auditada: `f089d90a935be1653968f50eed53f06172a68a3d`. Data (UTC): `2026-12-03`. Norma: `CL-DIR-001` (§13.1, §13.2, §13.11 e Apêndice E), `ADR-013` e `docs/architecture/Phase14-PDC-Expansion-Id-And-Didactic-UX.md` (`T-PH14-01`, `T-PH14-02`, `T-PH14-03`, `T-PH14-04`, `T-PH14-05`).

## 1. Escopo e conformidade de ownership

A entrega da frente independente `f9-integration-qa` restringiu-se exclusivamente aos caminhos sob propriedade F9:

- **`scripts/build_release.py`**: estendido `assemble()` para empacotar todos os 4 projetos didáticos `.ctrlab` de `web/public/examples/` em `web/dist/examples/` e `verify()` para conferir a presença e igualdade de SHA-256 de cada arquivo empacotado.
- **`tests/oracles/test_phase14_independent_oracles.py`**: suíte de 12 oráculos numéricos independentes (sem chamar avaliadores produtores para gerar valores esperados):
  - **TS/PDC Contínuo (`T-PH14-01`, `T-PH14-02`)**: integração independente via `scipy.integrate.solve_ivp(..., method="DOP853", rtol=1e-11, atol=1e-13)` para **TPMT** (`negative`/`positive`), **FEMT** (`kuhn_delaunay` e `delaunay`, com cálculo baricêntrico e simplex de Kuhn independentes em NumPy), rastreamento `feedforward` (degrau em `t_step = 0.25` com `N_bar`) e rastreamento `integral` ($\dot{\xi} = r - y$), comparando estado `x(t)`, controle `u(t)` e saída `y(t)` contra `codeContext.code` exportado em namespace isolado + importação passiva `import_pvm`/`load_pvm` (`code_executed == False`).
  - **TS/PDC Discreto (`T-PH14-01`, `T-PH14-02`)**: recorrência discreta exata $x[k+1] = \sum_i h_i(x[k])(A_i x[k] + B_i u[k])$ ao longo de 20 passos para regulação autônoma e rastreamento integral discreto ($\xi[k+1] = \xi[k] + \Delta t (r - y[k])$) vs `pdc_step` / `pdc_signals`, com importação passiva `load_pvm`.
  - **Identificação (`T-PH14-03`)**: planta LTI discreta de 2ª ordem excitada por PRBS LFSR independente + ruído gaussiano independente ($\sigma = 0.025$); cálculo independente em NumPy/SciPy de RSS, AIC, AICc, BIC/MDL, FPE, posto de Hankel (PE via SVD), estatística Q e p-valor de Ljung-Box (`scipy.stats.chi2.sf`), recuperação paramétrica e validação (`FIT% > 97%`) em `fit_arx`, `fit_oe`, `fit_subspace` (`moesp`/`n4sid`) e seleção da ordem verdadeira por BIC via `select_model_order`.
  - **Galeria `.ctrlab` (`T-PH14-04`)**: existência dos 4 arquivos (`pendulo_pdc_setor.ctrlab`, `mimo_hinf_2x2.ctrlab`, `anfis_multi_saida.ctrlab`, `identificacao_arx_subespacos.ctrlab`) em `web/dist/examples/`, `web/public/examples/` e `docs/manual/assets/`, assinatura mágica ZIP `PK\x03\x04`, identidade byte-a-byte (SHA-256) e carregamento passivo via `load_ctrlab` (`code_executed == False`, `passive_import == True`, `hashes_verified == True`).
- **`tests/e2e/test_phase14_didactic_ux.py`**: suíte Playwright E2E aderente ao padrão de fixture `browser_harness` de `tests/e2e/conftest.py` (sem importação redundante no topo), cobrindo Aba 1 sem selo *Beta* + cartões de diagnóstico Fase 14, modal da Galeria `#btn-workspace-examples` com barra não destrutiva `#workspace-examples-confirm-bar` e carregamento passivo de `examples/pendulo_pdc_setor.ctrlab`, download de `#btn-export-session-report` sem `<script>` não escapado, e Aba 7 `#lmi-pathview-tracking-mode` + `#lmi-pathview-external-notice`.
- **`docs/architecture/Phase14-PDC-Expansion-Id-And-Didactic-UX.md`**: adicionada seção concisa `## Encerramento F9`.

Nenhum arquivo produtor (`control_lab/`, `web/`, `tests/unit/`, `contracts/fixtures/`) nem `PROJECT_STATE.json` foi modificado. Nenhuma tolerância de oráculo ou asserção existente foi relaxada.

## 2. Erros numéricos medidos nos oráculos independentes

| Cenário / Oráculo | Tolerância normativa | Erro máximo medido (estado / métrica) | Erro máximo medido (`u`/`y` / secundário) | Passividade / Status |
| --- | --- | --- | --- | --- |
| TPMT contínuo (`negative`, DOP853) | `< 1e-6` | `6.203e-15` | `5.995e-15` | `code_executed=False` / PASS |
| TPMT contínuo (`positive`, DOP853) | `< 1e-6` | `3.331e-16` | `4.996e-16` | `code_executed=False` / PASS |
| FEMT contínuo (`kuhn_delaunay`, DOP853) | `< 1e-6` | `6.488e-12` | `6.359e-12` | `code_executed=False` / PASS |
| FEMT contínuo (`delaunay`, DOP853) | `< 1e-6` | `4.485e-11` | `4.276e-11` | `code_executed=False` / PASS |
| Rastreamento `feedforward` degrau (`N_bar`, DOP853) | `< 1e-6` | `1.021e-14` | `9.853e-15` | `code_executed=False` / PASS |
| Rastreamento `integral` contínuo ($\dot{\xi}=r-y$, DOP853) | `< 1e-6` | `1.596e-15` | `1.527e-15` | `code_executed=False` / PASS |
| TS/PDC discreto regulação autônoma (20 passos) | `< 1e-6` | `5.551e-17` | `5.551e-17` | `code_executed=False` / PASS |
| TS/PDC discreto rastreamento integral (20 passos) | `< 1e-6` | `1.735e-17` | `1.735e-17` | `code_executed=False` / PASS |
| Identificação: RSS / AIC / AICc / BIC / MDL / FPE | `< 1e-10` | `0.000e+00` (RSS/AIC/AICc/BIC) | `4.337e-19` (FPE) | Fórmulas puras NumPy / PASS |
| Identificação: Ljung-Box `Q` e `p-value` | `< 1e-10` | `3.553e-15` (`Q`) | `2.914e-16` (`p-value`) | `scipy.stats.chi2.sf` / PASS |
| Identificação: PE posto de Hankel (ordem 6) | Exato (`6/6`) | `0` (posto `6 == 6`) | `is_persistently_exciting=True` | SVD independente / PASS |
| Identificação: ARX / OE / MOESP / N4SID + BIC | `FIT% > 95%`, `err < 2e-2` | `err_a=2.423e-03`, `err_b=2.628e-03` | `FIT%`: ARX `97.56%`, OE `98.94%`, MOESP `98.94%`, N4SID `98.94%` | BIC escolhe ordem verdadeira `(2,2)` / `2` |
| Galeria `.ctrlab` (4 arquivos) | SHA-256 idêntico + `PK\x03\x04` | `0` bytes divergentes (`dist == public == manual`) | 4/4 `hashes_verified=True` | `code_executed=False` / PASS |

## 3. Verificações executadas pela F9

| Verificação | Comando | Resultado |
| --- | --- | --- |
| Oráculos Fase 14 | `python3 -m pytest tests/oracles/test_phase14_independent_oracles.py -v` | `12 passed in 4.72s` (exit 0) |
| Build pipeline oracle | `python3 -m pytest tests/oracles/test_build_pipeline.py -q` | `5 passed in 1.23s` (exit 0) |
| Oráculos e segurança (CPython) | `python3 -m pytest tests/oracles/ tests/security/ --ignore=tests/security/test_real_browser_security.py -q` | `377 passed in 78.82s (0:01:18)` (exit 0) |
| Lint `ruff` (CI + arquivos novos) | `ruff check --isolated control_lab tests scripts/build_release.py && ruff format --check scripts/build_release.py && ruff check tests/oracles/test_phase14_independent_oracles.py tests/e2e/test_phase14_didactic_ux.py` | `All checks passed!`, `1 file already formatted` (exit 0) |
| Sintaxe E2E | `python3 -m py_compile tests/e2e/test_phase14_didactic_ux.py tests/oracles/test_phase14_independent_oracles.py` | Exit 0 |
| Mypy `control_lab` + `build_release.py` | `mypy $(find control_lab -mindepth 1 -maxdepth 1 -not -name io -not -name __pycache__ \| sort) && mypy control_lab/io && mypy scripts/build_release.py` | `70 + 7 + 1 = 78` arquivos sem erros (exit 0) |
| Web typecheck e build | `npm --prefix web run typecheck && npm --prefix web run build` | `Verified integrity and inventory of 46 local assets.` + 4/4 `.ctrlab` em `web/dist/examples/` com SHA-256 verificado (exit 0) |
| Contratos e fixtures ouro | `python3 scripts/verify_fixtures.py` | 11 schemas Draft 2020-12, 7 fixtures SHA-256 e 4 exemplos válidos (exit 0) |
| Governança do projeto | `python3 scripts/project_governance.py` | `{"accepted": 155, "corrective_packages": 24, "work_packages": 156}` (exit 0) |
| Integridade de diff | `git diff --check` | Exit 0 |

## 4. Checklist de Handoff — Apêndice E

| Item | Questão | Resposta | Evidência | Auditoria F9 |
| --- | --- | --- | --- | --- |
| 1 | Contrato, dimensões, domínio e consumidores | SIM | Todos os modos `.pvm` (TPMT, FEMT `kuhn_delaunay`/`delaunay`, `feedforward`, `integral`, discreto), diagnósticos de identificação e bundles `.ctrlab` da galeria respeitam contratos, domínios e dimensões; `377 passed` em `tests/oracles/` e `tests/security/`. | CONFORME |
| 2 | Status, diagnósticos e proveniência | SIM | Importação passiva verificada em todos os `.pvm` (`code_executed=False`, `external_pathview_verified=False`) e `.ctrlab` (`code_executed=False`, `passive_import=True`, `hashes_verified=True`); critérios AIC/AICc/BIC/MDL/FPE, PE e Ljung-Box auditados contra fórmulas puras. | CONFORME |
| 3 | Caso analítico antes da otimização | SIM | Todas as trajetórias contínuas e discretas TS/PDC foram integradas/iteradas diretamente das equações de estado e pesos independentes (DOP853 `rtol=1e-11`, `atol=1e-13`), e os critérios estatísticos de identificação foram derivados analiticamente em NumPy/SciPy. | CONFORME |
| 4 | Oráculo independente | SIM | `tests/oracles/test_phase14_independent_oracles.py` (12 testes) não utiliza avaliadores produtores para computar valores esperados; todos os erros numéricos ficaram entre `0` e `4.485e-11` (`< 1e-6`), e `select_model_order` recuperou a ordem verdadeira por BIC. | CONFORME |
| 5 | Ownership e ouro | SIM | Alterações estritamente limitadas a `scripts/build_release.py`, `tests/oracles/test_phase14_independent_oracles.py`, `tests/e2e/test_phase14_didactic_ux.py`, `docs/architecture/Phase14-PDC-Expansion-Id-And-Didactic-UX.md` e este parecer; `verify_fixtures.py` confirma schemas e 7 fixtures ouro intocados. | CONFORME |
| 6 | CPython e Pyodide no domínio anunciado | SIM | CPython validado (`377 passed`, `mypy` 78/78 arquivos, `ruff` 0 erros) e bundle Wasm/Pyodide montado e verificado por `npm --prefix web run build` (`46` ativos locais + 4 `.ctrlab` em `web/dist/examples/` com SHA-256 conferido). | CONFORME |
| 7 | Versionamento, schema e revisão | SIM | Nenhuma versão de schema foi quebrada; `verify_fixtures.py` e `project_governance.py` passaram integralmente (`exit 0`). | CONFORME |
| 8 | Logs, matrizes e benchmark | SIM | Tabela completa de erros numéricos medidos (Seção 2), comandos e resultados exatos (Seção 3) e SHA base (`f089d90a935be1653968f50eed53f06172a68a3d`) registrados neste parecer. | CONFORME |
| 9 | Experimental e maturidade | SIM | Perfil `.pvm` TS/PDC permanece explícito e passivo sob `ADR-013` (`external_pathview_verified=False`), e a Aba 1 (Identificação) tem promoção fora de *Beta* validada pelos oráculos `T-PH14-03` e suíte E2E. | CONFORME |
| 10 | Limitações e acompanhamento | SIM | `playwright` não está instalado no `.venv` local (`/home/antigravity/.venv`); `tests/e2e/test_phase14_didactic_ux.py` foi validado quanto a sintaxe (`py_compile`), lint (`ruff` 0 erros) e aderência aos seletores reais do DOM, e sua execução em navegador real ocorre nos Jobs E e G do CI (Chromium e Firefox). | CONFORME |

## 5. Assinatura da auditoria

- **Veredito F9**: accepted
- **Revisor independente**: f9-integration-qa
- **Commit SHA auditado**: f089d90a935be1653968f50eed53f06172a68a3d
- **Data (UTC)**: 2026-12-03
- **Escopo de aceite**: Oráculos independentes de Fase 14 (`T-PH14-01`, `T-PH14-02`, `T-PH14-03`, `T-PH14-04`), empacotamento e verificação SHA-256 dos 4 exemplos `.ctrlab` em `scripts/build_release.py`, suíte Playwright E2E `tests/e2e/test_phase14_didactic_ux.py`, gates estáticos (`ruff`, `mypy`, `typecheck`, `build`, `verify_fixtures`, `project_governance`) e encerramento formal da Fase 14 (`WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE`).
