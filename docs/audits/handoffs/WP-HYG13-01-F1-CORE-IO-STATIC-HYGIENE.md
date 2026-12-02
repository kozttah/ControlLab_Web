# WP-HYG13-01-F1-CORE-IO-STATIC-HYGIENE — Auditoria Independente F9

Base auditada: `e96d4137383dad4b10befe381f9196ad9e71d5e1` (com delta não-commitado da frente `f1-core-io` em 16 arquivos). Data (UTC): `2026-12-02`. Norma: `CL-DIR-001` (§13.1, §13.2, §13.11 e Apêndice E) e `docs/architecture/Phase13-Code-Hygiene-And-Static-Quality.md` (`T-HYG-01`, `T-HYG-02`).

## 1. Escopo e conformidade de ownership

A entrega da frente `f1-core-io` abrange exclusivamente 16 arquivos (`108 insertions(+), 53 deletions(-)`), todos estritamente contidos nos caminhos autorizados (`control_lab/core/`, `control_lab/diagnostics/`, `control_lab/io/`, `tests/unit/f1/`):

- `control_lab/core/`: `interconnect.py`, `model_reuse.py`, `models.py`, `rpc.py`, `serialization.py`, `tensors.py`.
- `control_lab/diagnostics/`: `errors.py`, `provenance.py`.
- `control_lab/io/`: `ctrlab.py`, `pvm.py`, `pvm_official.py`.
- `tests/unit/f1/`: `test_core_models_and_interconnect.py`, `test_core_rpc_and_immutability.py`, `test_io_ctrlab_and_pvm.py`, `test_model_reuse_rpc.py`, `test_pvm_official_adapter.py`.

Nenhum arquivo de outras frentes (`F2`–`F8`), `contracts/`, `pyproject.toml`, `PROJECT_STATE.json` ou suítes `F9` foi modificado pelo produtor. A busca em `git diff` confirmou zero adições de `# noqa` ou `# type: ignore`.

## 2. Análise técnica e semântica das alterações

- **Anotações e estreitamento de tipos**: anotações explícitas (`np.ndarray`, `Literal`, `dict`/`list`, `TypeGuard[int]` em `_is_non_bool_int`, estreitamento de `None` em `rpc.py` e `provenance.py`, desambiguação de variáveis de laço `get_args`/`alpha_opt`/`conn_key` e checagem explícita `isinstance(self._model, (StateSpace, TransferFunction, TSStateSpace))` em `IdentifiedModel.to_dict`). Nenhuma alteração de contrato RPC, serialização ou semântica numérica.
- **Divisão escalar em `TransferFunction` (`control_lab/core/models.py`)**: `float(np.max(nz)) / float(np.min(nz))` preserva divisão IEEE 754 `float64` idêntica à versão anterior `float(np.max(nz) / np.min(nz))`.
- **Sobrecargas `@overload` em `make_pvm` (`control_lab/io/pvm.py`)**: as três assinaturas `@overload` (`return_result: Literal[False] = False -> dict[str, Any]`, `return_result: Literal[True] -> Result`, `return_result: bool = False -> dict[str, Any] | Result`) correspondem integralmente aos parâmetros, valores padrão e tipos de retorno da implementação real de `make_pvm`, sem impacto em tempo de execução.
- **Importação `from _io import BytesIO, StringIO` em `control_lab/io/ctrlab.py`**: adotada para evitar sombreamento/resolução ambígua de `import io` sob `control_lab/io/` no `mypy`. Verificado em CPython que `_io.BytesIO is io.BytesIO` (`True`) e `_io.StringIO is io.StringIO` (`True`). Como Pyodide compila o próprio CPython com o módulo C embutido `_io`, a compatibilidade CPython/Pyodide é mantida (nota não-bloqueante: `_io` é módulo interno do CPython; `from io import BytesIO, StringIO` em tempo de execução aponta para os mesmos objetos).
- **Higiene de testes F1**: remoção de imports não utilizados (`F401`), adição de `from typing import Any` em `test_io_ctrlab_and_pvm.py` e substituição de atribuição `lambda` (`E731`) por `def H(...)` em `test_model_reuse_rpc.py`, sem enfraquecer asserções ou tolerâncias.

## 3. Verificações executadas pela F9

| Verificação | Comando | Resultado |
| --- | --- | --- |
| Ruff (T-HYG-01 escopo F1) | `ruff check control_lab/core control_lab/diagnostics control_lab/io tests/unit/f1` | `All checks passed!` (exit 0, 0 erros) |
| Mypy (T-HYG-02 escopo F1) | `mypy control_lab/core control_lab/diagnostics control_lab/io` | `Success: no issues found in 19 source files` (exit 0) |
| Supressões no diff | `git diff \| grep -E '^\+.*(#\s*noqa\|#\s*type:\s*ignore)'` | `NO_SUPPRESSIONS_ADDED` (0 supressões adicionadas) |
| Testes unitários F1 | `pytest tests/unit/f1/ -q` | `196 passed in 9.97s` (0 falhas, 0 skips) |
| Oráculos e segurança (não-browser) | `pytest tests/oracles/ tests/security/ --ignore=tests/security/test_real_browser_security.py -q` | `365 passed in 57.54s` (0 falhas, 0 skips) |
| Contratos e fixtures congelados | `python3 scripts/verify_fixtures.py` | 11 schemas Draft 2020-12, 7 fixtures SHA-256 e 4 exemplos válidos |
| Identidade `_io` vs `io` | `python3 -c "import _io, io; print(_io.BytesIO is io.BytesIO, _io.StringIO is io.StringIO)"` | `True True` |

Observação de ambiente: `tests/security/test_real_browser_security.py` exige `playwright` (ausente no `.venv` local de CPython) e foi excluído explicitamente na execução de não-regressão CPython acima; o pacote não altera código de browser (`web/`) nem runtime Wasm.

## 4. Checklist de Handoff — Apêndice E

| Item | Questão | Resposta | Evidência | Auditoria F9 |
| --- | --- | --- | --- | --- |
| 1 | Contrato, dimensões, domínio e consumidores | SIM | Contratos RPC, schemas e assinaturas públicas preservados; `@overload` em `make_pvm` espelha a implementação e `196` testes F1 + `365` testes de oráculos/segurança passam integralmente. | CONFORME |
| 2 | Status, diagnósticos e proveniência | SIM | `control_lab/diagnostics/errors.py` e `provenance.py` receberam apenas anotações/estreitamento estático; formatos `Result`, códigos de erro e `Provenance` inalterados. | CONFORME |
| 3 | Caso analítico antes da otimização | N/A | Pacote estritamente de higiene estática (`ruff`/`mypy`), sem introdução ou modificação de algoritmo numérico ou de otimização. | N/A |
| 4 | Oráculo independente | SIM | Suíte independente de oráculos e segurança executada pela F9 (`365 passed`), confirmando ausência de regressão numérica ou de contrato sem alteração de tolerâncias. | CONFORME |
| 5 | Ownership e ouro | SIM | `git status --short` lista apenas 16 arquivos dentro de `control_lab/core/`, `control_lab/diagnostics/`, `control_lab/io/` e `tests/unit/f1/`; `scripts/verify_fixtures.py` valida 7 fixtures ouro e 11 schemas intactos. | CONFORME |
| 6 | CPython e Pyodide no domínio anunciado | SIM | Verificado em CPython (`196` F1 + `365` oráculos/segurança); `from _io import BytesIO, StringIO` resolve para os mesmos objetos do módulo embutido CPython/Pyodide (`True True`), sem dependências novas. | CONFORME |
| 7 | Versionamento, schema e revisão | SIM | Nenhuma versão de schema, envelope RPC (`api_version=1.0`) ou política de revisão foi alterada; 11 schemas JSON e 4 exemplos validados por `verify_fixtures.py`. | CONFORME |
| 8 | Logs, matrizes e benchmark | SIM | Evidências registradas com comandos exatos, contagens (`196 passed`, `365 passed`, `19 source files`, `0` erros `ruff`/`mypy`) e SHA base auditado. | CONFORME |
| 9 | Experimental e maturidade | N/A | Nenhuma alteração em módulos experimentais ou nível de maturidade de funcionalidades científicas. | N/A |
| 10 | Limitações e acompanhamento | SIM | Registrado que `test_real_browser_security.py` não pôde ser coletado localmente por ausência de `playwright` no `.venv` e que `_io` é módulo interno CPython compatível com Pyodide; trava global de CI permanece no escopo de `WP-HYG13-07-F9-TESTS-HYGIENE-AND-CI-ENFORCEMENT`. | CONFORME |

## 5. Assinatura da auditoria

- **Veredito F9**: accepted
- **Revisor independente**: f9-integration-qa
- **Commit SHA auditado**: e96d4137383dad4b10befe381f9196ad9e71d5e1
- **Data (UTC)**: 2026-12-02
- **Escopo de aceite**: Higiene estática (`ruff` e `mypy` zerados sem supressões genéricas) e preservação funcional/numérica em `control_lab/core/`, `control_lab/diagnostics/`, `control_lab/io/` e `tests/unit/f1/` (`WP-HYG13-01-F1-CORE-IO-STATIC-HYGIENE`).
