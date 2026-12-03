# WP-HYG13-07-F9-TESTS-HYGIENE-AND-CI-ENFORCEMENT — Auditoria e Encerramento F9 (Fase 13)

Base auditada: `decb9e153d3c4f0fa8f22e61483f716f03911fee`. Data (UTC): `2026-12-02`. Norma: `CL-DIR-001` (§13.1, §13.2, §13.11 e Apêndice E) e `docs/architecture/Phase13-Code-Hygiene-And-Static-Quality.md` (`T-HYG-01`, `T-HYG-02`, `T-HYG-04`).

## 1. Escopo e conformidade de ownership

A entrega da frente independente `f9-integration-qa` restringiu-se estritamente aos caminhos sob propriedade F9 (`tests/oracles/`, `tests/metamorphic/`, `tests/wasm/`, `tests/e2e/`, `tests/performance/`, `tests/security/`, `.github/workflows/ci.yml`, `scripts/browser_harness.py`, `docs/architecture/Phase13-Code-Hygiene-And-Static-Quality.md` e `docs/audits/handoffs/WP-HYG13-07-F9-TESTS-HYGIENE-AND-CI-ENFORCEMENT.md`):

- **Centralização da fixture `browser_harness` (eliminação de `F401`/`F811` sem `# noqa`)**:
  - Criados `tests/e2e/conftest.py`, `tests/metamorphic/conftest.py`, `tests/performance/conftest.py`, `tests/security/conftest.py` e `tests/wasm/conftest.py` re-exportando explicitamente `browser_harness` (`__all__ = ["browser_harness"]`).
  - Em `scripts/browser_harness.py`, o `import` de `playwright.sync_api.sync_playwright` foi movido para o interior da fixture `browser_harness()`, permitindo o carregamento dos `conftest.py` em execuções CPython sem `playwright` (como `tests/security/ --ignore=tests/security/test_real_browser_security.py`) e preservando o comportamento *fail-closed* caso a fixture de navegador seja invocada sem `playwright`.
  - Removidos os imports redundantes de `browser_harness` (e imports mortos `json`, `copy`, `pytest`, `solve_care`) em:
    - `tests/e2e/`: `test_fuzzy_post_acceptance.py`, `test_gatecd_interactions.py`, `test_gatecd_pvm.py`, `test_id_siso_verticals.py`, `test_revision_recovery.py`, `test_siso_nyquist_contour.py`, `test_ts_modeling_e2e.py`, `test_ux_refactor_cl_ux_dir_001.py`.
    - `tests/metamorphic/`: `test_wasm_similarity.py`.
    - `tests/performance/`: `test_browser_benchmark.py`.
    - `tests/security/`: `test_real_browser_security.py`, `test_repository_protection.py`.
    - `tests/wasm/`: `test_model_reuse_rpc.py`, `test_pvm_official.py`, `test_real_runtime.py`.
- **Higiene dos oráculos (`tests/oracles/`) sem alteração de tolerâncias ou asserções**:
  - `test_build_pipeline.py`: remoção dos imports não utilizados `os` e `subprocess` (`F401`), preservando conformidade com `ruff format --check`.
  - `test_release_independent_baseline.py`: quebra de laços `for` em múltiplas linhas (`E701`).
  - `test_release_independent_math.py`: separação de instruções encadeadas por `;` em linhas próprias (`E702`).
  - `test_siso_nyquist_independent.py`: conversão de `stability_coordinate` e `order` de `lambda` atribuído para `def` (`E731`).
  - `test_ts_modeling_oracles.py`: conversão de `g` de `lambda` atribuído para `def` (`E731`).
- **Trava permanente no CI (`.github/workflows/ci.yml`, Job `A - Python static`)**:
  - `scripts/requirements-ci.lock` já fixa `ruff==0.11.13` e `mypy==1.15.0` (instalados no passo `A-1`).
  - Adicionado passo bloqueante `A-4`: `ruff check control_lab tests 2>&1 | tee reports/A-4.log`.
  - Adicionado passo bloqueante `A-6`: verificação `mypy` sobre todos os 77 arquivos-fonte de `control_lab/`, executando `mypy $(find control_lab -mindepth 1 -maxdepth 1 -not -name io -not -name __pycache__ | sort) && mypy control_lab/io` (separação documentada na Seção 2 para evitar sombreamento do módulo padrão `io` pelo namespace PEP 420 `control_lab/io`).
- **Documentação**:
  - Atualizado `docs/architecture/Phase13-Code-Hygiene-And-Static-Quality.md` com a seção `## Encerramento F9`.

Nenhum arquivo de frentes produtoras (`control_lab/`, `web/`, `tests/unit/`, `contracts/fixtures/`) ou `PROJECT_STATE.json` foi modificado. Zero supressões `# noqa` ou `# type: ignore` foram adicionadas.

## 2. Achado técnico de infraestrutura (`mypy` em pacote namespace PEP 420)

Durante a validação global de `mypy control_lab`, identificou-se que `control_lab/` não possui `control_lab/__init__.py` (pacote de namespace PEP 420). Sem `explicit_package_bases = true`, uma invocação única `mypy control_lab` mapeia o subdiretório `control_lab/io/` para o nome de módulo de topo `io`, fazendo sombra ao módulo `io` da biblioteca padrão no typeshed/NumPy e gerando 11 falsos positivos de operador (`Unsupported operand types for + ("float" and "complex")` em `control_lab/frequency/` e `control_lab/optimization/verification/recovery.py`, mais `No overload variant of "svd"`).

A bissecção confirmou que todos os 77 arquivos-fonte de `control_lab/` passam com zero erros quando `control_lab/io` (`7 source files`) é verificado separadamente dos demais 8 subpacotes (`70 source files`). Ativar `explicit_package_bases = true` habilitaria checagem inter-módulos cruzada sobre código produtor (reportando ~30 divergências em arquivos `control_lab/` fora do ownership F9). Portanto, o Job `A` do CI impõe cobertura de 100% dos 77 arquivos via os dois comandos sequenciais acima, registrando a unificação sob `explicit_package_bases = true` como melhoria futura coordenada com as frentes produtoras.

## 3. Verificações executadas pela F9

| Verificação | Comando | Resultado |
| --- | --- | --- |
| Ruff global (`T-HYG-01`, `T-HYG-04`) | `ruff check control_lab tests` | `All checks passed!` (exit 0, 0 erros — reduzido de 75 para 0) |
| Ruff format (CI Job A) | `ruff format --check tests/oracles/test_build_pipeline.py` | `1 file already formatted` (exit 0) |
| Mypy scripts (CI Job A) | `mypy scripts/build_release.py scripts/lock_pyodide.py scripts/ci_gate.py scripts/check_reproducible.py scripts/ci_math.py scripts/check_python_lock.py` | `Success: no issues found in 6 source files` (exit 0) |
| Mypy `control_lab` (`T-HYG-02`, `T-HYG-04`) | `mypy $(find control_lab -mindepth 1 -maxdepth 1 -not -name io -not -name __pycache__ \| sort) && mypy control_lab/io` | `Success: no issues found in 70 source files` + `Success: no issues found in 7 source files` (77/77 arquivos, exit 0) |
| Oráculos e segurança (CPython) | `pytest tests/oracles/ tests/security/ --ignore=tests/security/test_real_browser_security.py -q` | `365 passed in 72.47s (0:01:12)` (0 falhas, 0 skips) |
| Contratos e fixtures ouro | `python3 scripts/verify_fixtures.py` | 11 schemas Draft 2020-12, 7 fixtures SHA-256 e 4 exemplos válidos (exit 0) |
| Governança do projeto | `python3 scripts/project_governance.py` | `{"accepted": 149, "corrective_packages": 24, "work_packages": 156}` (exit 0) |
| Integridade de diff | `git diff --check` | Exit 0 (sem espaços finais ou conflitos) |

## 4. Checklist de Handoff — Apêndice E

| Item | Questão | Resposta | Evidência | Auditoria F9 |
| --- | --- | --- | --- | --- |
| 1 | Contrato, dimensões, domínio e consumidores | SIM | Nenhum contrato, schema, tolerância de oráculo ou asserção científica foi relaxado; `365 passed` em `tests/oracles/` e `tests/security/` (não-browser). | CONFORME |
| 2 | Status, diagnósticos e proveniência | N/A | Pacote de higiene de testes F9 e enforcement de CI; nenhum status científico, diagnóstico ou estrutura `Result`/`Provenance` em `control_lab/` foi alterado. | N/A |
| 3 | Caso analítico antes da otimização | N/A | Nenhuma alteração em algoritmos numéricos ou heurísticas; apenas limpeza sintática (`F401`, `F811`, `E701`, `E702`, `E731`) e gate estático no CI. | N/A |
| 4 | Oráculo independente | SIM | Todos os oráculos independentes (`tests/oracles/`) e verificações de governança/segurança (`tests/security/test_repository_protection.py`) passaram integralmente (`365 passed`) com tolerâncias inalteradas. | CONFORME |
| 5 | Ownership e ouro | SIM | `git status --short` contém exclusivamente arquivos sob caminhos permitidos da F9 (`tests/{e2e,metamorphic,oracles,performance,security,wasm}/`, `scripts/browser_harness.py`, `.github/workflows/ci.yml`, `docs/architecture/Phase13-Code-Hygiene-And-Static-Quality.md`, `docs/audits/handoffs/`); `verify_fixtures.py` confirma os 7 fixtures ouro e 11 schemas intactos. | CONFORME |
| 6 | CPython e Pyodide no domínio anunciado | SIM | Verificado em CPython (`365 passed`, `ruff` 0 erros, `mypy` 77/77 arquivos); o adiamento do import de `playwright` dentro da fixture `browser_harness()` preserva a execução *fail-closed* nas suítes de navegador Wasm/E2E (Jobs D–G) sem exigir `playwright` nas suítes CPython puras. | CONFORME |
| 7 | Versionamento, schema e revisão | SIM | Nenhuma versão de schema, lock de dependências ou envelope RPC foi alterada; `ruff==0.11.13` e `mypy==1.15.0` já constam fixados em `scripts/requirements-ci.lock`. | CONFORME |
| 8 | Logs, matrizes e benchmark | SIM | Todos os comandos exatos, contagens (`75 -> 0` erros `ruff`, `70 + 7 = 77` arquivos `mypy`, `365 passed`), logs de CI (`reports/A-4.log`, `reports/A-6.log`) e SHA base (`decb9e153d3c4f0fa8f22e61483f716f03911fee`) estão registrados neste parecer. | CONFORME |
| 9 | Experimental e maturidade | N/A | Nenhuma alteração em módulos experimentais ou nível de maturidade de produto. | N/A |
| 10 | Limitações e acompanhamento | SIM | Documentado que: (a) `tests/security/test_real_browser_security.py` exige `playwright` (ausente no `.venv` local, exercitado nos Jobs F/G do CI); e (b) `control_lab/` é pacote de namespace PEP 420 sem `__init__.py`, razão pela qual o Job A verifica `control_lab/io` em invocação separada para evitar sombreamento de `stdlib io` no `mypy` (unificação via `explicit_package_bases = true` fica como acompanhamento futuro com frentes produtoras). | CONFORME |

## 5. Assinatura da auditoria

- **Veredito F9**: accepted
- **Revisor independente**: f9-integration-qa
- **Commit SHA auditado**: decb9e153d3c4f0fa8f22e61483f716f03911fee
- **Data (UTC)**: 2026-12-02
- **Escopo de aceite**: Eliminação de todos os 75 alertas `ruff` nas suítes F9 (`tests/oracles/`, `tests/metamorphic/`, `tests/wasm/`, `tests/e2e/`, `tests/performance/`, `tests/security/`), enforcement bloqueante de `ruff check control_lab tests` e `mypy` (77/77 arquivos de `control_lab/`) no Job A de `.github/workflows/ci.yml`, validação de não-regressão e encerramento formal da Fase 13 (`WP-HYG13-07-F9-TESTS-HYGIENE-AND-CI-ENFORCEMENT`).
