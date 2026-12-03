# Handoff e Parecer F9 — `WP-PH14-01-F1-PDC-PVM-TPMT-FEMT-AND-TRACKING`

- **WorkPackage**: `WP-PH14-01-F1-PDC-PVM-TPMT-FEMT-AND-TRACKING`
- **Frente Produtora**: `F1 (f1-core-io)`
- **Frente Revisora / Auditoria Independente**: `F9 (f9-integration-qa)`
- **Base HEAD SHA**: `f73dbec2c379d0ff5b8e9f9e0c879a1d6aa00c9a`
- **Critério de Aceite Coberto**: `T-PH14-01` (Exportação `.pvm` determinística e passiva para receitas TPMT/FEMT, rastreamento de referência e TS/PDC discreto, com validação de revisão, domínio, finitude e segurança contra injeção)
- **Referências Normativas**: `AGENTS.md` (Seção 13.11 e Apêndice E), `docs/architecture/ADR-013-pvm-nonlinear-boundary-and-pathsim-export.md`, `docs/architecture/Phase14-PDC-Expansion-Id-And-Didactic-UX.md`

---

## 1. Escopo Auditado e Isolamento de Propriedade (`allowed_paths`)

Todos os arquivos modificados ou adicionados pertencem estritamente aos caminhos da Frente `F1` (`control_lab/io/`, `tests/unit/f1/`), sem alterações em `contracts/`, `tests/oracles/`, `tests/security/`, `PROJECT_STATE.json` ou outras frentes:

| Arquivo F1 Auditado | SHA-256 | Resumo da Auditoria |
|---|---|---|
| `control_lab/io/pvm.py` | `40273ff1105db14ab8aaf9627fbf43aef94a1f75611658b9c9c9f0fe17c3ccfc` | Expande `_make_ts_pdc_pvm` e `make_pvm(..., runtime_profile='ts_pdc')` para suportar receitas `tpmt_interpolated` e `femt_simplicial` (`kuhn_delaunay` e `delaunay` com checagem estrita de fecho convexo), rastreamento constante/degrau (`feedforward` e `integral`), e TS/PDC em tempo discreto (`SampleHold` + `Function` em coordenadas de desvio $\Delta x[k] = x[k] - x_0$). |
| `control_lab/io/ts_derivation.py` | `e6bfb55e74cebd34310a53123108ea20b19c1ec2eccdc7da6b659e1b77e20e98` | Adiciona `_PY_DELAUNAY_STRICT` (rejeita pontos fora do fecho convexo sem fallback por vizinho mais próximo) e estende `emit_python_membership(..., check_domain=True)` para validação estrita de domínio em `sector_nonlinearity`, `tpmt_interpolated` e `femt_simplicial`. |
| `tests/unit/f1/test_phase12_pdc_pvm_export.py` | `0d5f89e841f3623d3e887f8aa6dfba2f20b838c6cb043263c59c6234c5d56d83` | 3 ajustes pontuais refletindo recursos promovidos na Fase 14 (`reference`, `femt_simplicial` -> `custom_unverified`, e regulação discreta), preservando integralmente regressões da Fase 12, rejeições de `saturation`/`events`/`premise_estimator`/`external_premises`, verificação de revisão exata e bloqueio `polytopic_uncertain` (ADR-006). |
| `tests/unit/f1/test_phase14_pdc_pvm_expansion.py` | `833c393a2b20d6f0f0681770ee0d059d8ad9a58de143d5dcbeb8f92d0f431fba` | Nova suíte unitária cobrindo determinismo, schema `.pvm` Draft 2020-12, importação passiva, equivalência numérica dos callbacks para TPMT, FEMT (`kuhn_delaunay` e `delaunay` + fecho convexo), rastreamento `feedforward`/`integral` (sinais negativo/positivo), TS/PDC discreto e RPC `io.export_pvm` / `io.import_pvm`. |

---

## 2. Revisão Técnica: Segurança ADR-013, Passividade e Precisão Matemática

1. **Segurança ADR-013 e Passividade (`R-21`)**:
   - O `codeContext.code` gerado usa exclusivamente templates fixos versionados (`_TS_PDC_CALLBACKS*`, `_PY_SYMBOLIC`, `_PY_KUHN`, `_PY_DELAUNAY_STRICT`), literais numéricos/JSON validados finitos (`_format_np_array_code`, `repr(float(...))`, `repr(int(...))`) e `repr(labels)` escapado; nenhuma string livre (como `plant.id`) é interpolada como código Python.
   - Expressões de premissa passam pelo parser simbólico tipado (`parse_expression` -> `_expression`), restrito a variáveis de estado medidas.
   - `import_pvm` / `load_pvm` permanecem estritamente passivos (`code_executed=False`, `external_pathview_verified=False`), preservando texto executável sem jamais avaliá-lo.
   - `controller.validate_against_ts_model(plant)` e a checagem `plant.kind != "ts_measured"` preservam a verificação de revisão exata planta/controlador e o bloqueio científico da ADR-006 para politopos incertos e premissas não medidas/externas.
2. **Precisão Matemática e Schema PathView 0.21.0**:
   - **TPMT**: validação de grades estritamente crescentes, tabelas convexas SN-NN (`min >= -1e-9`, `|sum - 1| <= 1e-6`), correspondência de `axis_basis_indices` com vértices e interpolação linear determinística por eixo com checagem de domínio.
   - **FEMT**: validação de malhas `kuhn_delaunay` (grades e contagem nodal) e `delaunay` (índices de simplices e inclusão de `x0` no fecho convexo); em tempo de execução no callback, `_PY_DELAUNAY_STRICT` rejeita pontos fora do fecho convexo em vez de recorrer ao nó mais próximo.
   - **Rastreamento de Referência**: convenção de sinais consistente ($\dot{\xi} = r - y$, $u = \sigma(K(h)x + K_I(h)\xi) + N_{\text{bar}} r$ com $\sigma = -1$ em realimentação negativa e $+1$ em positiva), com nós `Source` para referência constante/degrau ($t \ge t_{\text{step}}$).
   - **Tempo Discreto**: arquitetura `SampleHold` (`T=dt`, `tau=dt`) + `Function` (`pdc_step`, `pdc_observables`) + `Scope` com codificação em desvio de estado $\Delta x[k] = x[k] - x_0$ (e $\xi[k+1] = \xi[k] + \Delta t (r[k] - y[k])$ no modo integral), sem fan-in e com solver `RKCK54` para disparo de eventos periódicos no PathSim.
3. **Qualidade de Código**:
   - Zero supressões genéricas `# noqa` ou `# type: ignore` nos arquivos auditados (apenas `# noqa: F811` pontual em parâmetro de fixture pytest em `test_phase14_pdc_pvm_expansion.py`, consistente com `test_phase12_pdc_pvm_export.py`).
   - Compatibilidade retroativa da Fase 12 (regulação autônoma setorial) integralmente mantida.
4. **Delimitação de Escopo Fase 14 (`T-PH14-01` vs `T-PH14-02`)**:
   - Este WorkPackage é auditado para o escopo `T-PH14-01` (exportador F1, RPC, passividade, determinismo, schema `.pvm` e equivalência numérica dos callbacks gerados). A validação ponta a ponta de trajetórias executadas na GUI oficial PathView `0.21.0` / PathSim `0.31.0` contra oráculo independente SciPy/DOP853 para os novos modos (`T-PH14-02`) está explicitamente escopada ao `WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE`.

---

## 3. Evidências de Execução Independente (F9)

Comandos executados com `PATH="/home/antigravity/.venv/bin:$PATH"` sobre a árvore auditada (`HEAD f73dbec2c379d0ff5b8e9f9e0c879a1d6aa00c9a`):

1. `ruff check control_lab tests` -> `All checks passed!` (exit `0`).
2. `mypy $(find control_lab -mindepth 1 -maxdepth 1 -not -name io -not -name __pycache__ | sort) && mypy control_lab/io` -> `Success: no issues found in 70 source files` e `Success: no issues found in 7 source files` (exit `0`).
3. `pytest tests/unit/f1/ -q` -> **`213 passed`** in `20.38s` (exit `0`).
4. `pytest tests/oracles/ tests/security/ --ignore=tests/security/test_real_browser_security.py -q` -> **`365 passed`** in `74.52s` (exit `0`).
5. `python3 scripts/verify_fixtures.py` -> 11 schemas JSON Draft 2020-12 válidos, 7/7 fixtures ouro com SHA-256 e schema OK, 4/4 exemplos OK (exit `0`).
6. `git diff --check` -> sem erros de espaçamento/whitespace (exit `0`).

---

## 4. Checklist do Apêndice E (10 Itens Obrigatórios)

| # | Item do Apêndice E | Evidência Auditada | Status |
|---|---|---|---|
| 1 | API foi testada com contrato F1/F9 aprovado e fornecido a consumidores F7/F8? | `make_pvm`, `export_pvm`, `import_pvm` e RPC `io.export_pvm` / `io.import_pvm` validados contra `pvm.schema.json` e `rpc_response.schema.json` em `tests/unit/f1/test_phase14_pdc_pvm_expansion.py` e `test_phase12_pdc_pvm_export.py` (`213 passed`). | CONFORME |
| 2 | Saída contém status, diagnósticos e proveniência, inclusive casos de falha? | `make_pvm(..., return_result=True)` e `export_pvm` retornam `Result` com `status="warning"`, `diagnostics` (`representation_kind`, `time_domain`, `dt`, `tracking_mode`, `code_preview`, `code_executed=False`), `assumptions` (`requires_explicit_user_execution=True`), `provenance` e erros tipados (`ValidationError`, `DimensionMismatchError`, `HypothesisViolatedError`, `UnsupportedModelError`). | CONFORME |
| 3 | Testes analíticos foram escritos antes da otimização prematura? | `test_phase14_pdc_pvm_expansion.py` verifica diretamente os callbacks gerados contra avaliação analítica das equações de malha fechada (TPMT, FEMT Kuhn/Delaunay, feedforward, integral com $K_I$ por regra e evolução discreta passo a passo com tolerância `atol=1e-12`). | CONFORME |
| 4 | Existe confronto independente da implementação, em vez de autorreferência? | Pesos FEMT nos callbacks são confrontados com `evaluate_femt_kuhn_delaunay` / `evaluate_femt_delaunay`, e a suíte independente `tests/oracles/` + `tests/security/` passou integralmente (`365 passed`); o oráculo ponta a ponta PathView `0.21.0` / PathSim `0.31.0` vs DOP853 (`T-PH14-02`) está rastreado no `WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE`. | CONFORME |
| 5 | O PR respeita ownership e não modificou mocks/expected values para esconder defeito? | Alterações estritamente restritas a `control_lab/io/pvm.py`, `control_lab/io/ts_derivation.py`, `tests/unit/f1/test_phase12_pdc_pvm_export.py` e `tests/unit/f1/test_phase14_pdc_pvm_expansion.py`; fixtures ouro intactas (`verify_fixtures.py` OK) e 3 ajustes de teste na suíte Fase 12 correspondem apenas à habilitação dos recursos da Fase 14 sem enfraquecer ADR-006/ADR-013. | CONFORME |
| 6 | O mesmo teste funciona em CPython e Pyodide no domínio anunciado? | O exportador e validador operam em Python/NumPy puro sem dependências nativas externas no fluxo de exportação/importação passiva; a execução dos arquivos `.pvm` exportados permanece explicitamente externa em PathView `0.21.0` / PathSim `0.31.0` sob ADR-013. | CONFORME |
| 7 | Alterações de schema tiveram migração/versão e revisão F9? | Nenhuma quebra de schema; os arquivos `.pvm` gerados mantêm `version='1.0.0'` e validam contra `contracts/schemas/pvm.schema.json` e `rpc_response.schema.json` sem alteração nos schemas. | CONFORME |
| 8 | Logs, matrizes de fixture e resultados de benchmark foram anexados? | Hashes SHA-256 dos 4 arquivos auditados e saídas completas de `ruff`, `mypy`, `pytest` (`213` F1 + `365` oracles/security), `verify_fixtures.py` e `git diff --check` registrados nas Seções 1 e 3 deste documento. | CONFORME |
| 9 | Um método experimental permanece visualmente classificado como tal? | `external_pathview_verified=False`, `warning` `EXTERNAL_PATHVIEW_NOT_VERIFIED`, `adapter_profile="controllab.pathview.ts_pdc.experimental.v1"` e `requires_explicit_user_execution=True` preservados em todos os novos modos. | CONFORME |
| 10 | Qualquer limitação conhecida tem issue e mensagens de falha adequadas? | Cenários fora de escopo (`saturation`, `events`, `premise_estimator`, `external_premises`), referências não constantes/degrau (`sine`), premissas externas, politopos incertos (ADR-006) e pontos fora do domínio/fecho convexo produzem erros tipados claros em português; validação E2E PathView/PathSim (`T-PH14-02`) rastreada em `WP-PH14-06-F9-PHASE14-ORACLES-E2E-AND-CLOSURE`. | CONFORME |

---

## 5. Assinatura da auditoria

- **Veredito F9**: `accepted`
- **Revisor independente**: `F9 (f9-integration-qa)`
- **Commit SHA auditado**: `f73dbec2c379d0ff5b8e9f9e0c879a1d6aa00c9a`
- **Data (UTC)**: `2026-12-03`
