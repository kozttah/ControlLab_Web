# WP-HYG13-06-F6-OPT-SDP-STATIC-HYGIENE — Auditoria Independente F9

Base auditada: `adb2f6cb716c8f9a8d5051fc7e460ffba2e4a046` (com delta não-commitado da frente `f6-optimization-lmi` em 14 arquivos). Data (UTC): `2026-12-02`. Norma: `CL-DIR-001` (§13.1, §13.2, §13.11 e Apêndice E), `ADR-010` e `docs/architecture/Phase13-Code-Hygiene-And-Static-Quality.md` (`T-HYG-01`, `T-HYG-02`).

## 1. Escopo e conformidade de ownership

A entrega da frente `f6-optimization-lmi` abrange exclusivamente 14 arquivos (`158 insertions(+), 160 deletions(-)`), todos estritamente contidos nos caminhos autorizados (`control_lab/optimization/`, `control_lab/experimental/sdp_educational/`, `tests/unit/f6/`):

- `control_lab/experimental/sdp_educational/`: `solver.py`.
- `control_lab/optimization/backends/`: `base.py`, `clarabel_direct.py`, `native_core.py`, `scipy_linprog.py`.
- `control_lab/optimization/modeling/`: `canonical.py`, `dsl.py`, `svec.py`.
- `control_lab/optimization/verification/`: `recovery.py`, `verifier.py`.
- `tests/unit/f6/`: `test_native_sdp_and_exports.py`, `test_phase9_cycle3_f1f2_preprocess.py`, `test_sdp_audit_remediation.py`, `test_sdp_modeling_and_verification.py`.

Nenhum arquivo de outras frentes (`F1`–`F5`, `F7`–`F8`), `contracts/`, `pyproject.toml`, `PROJECT_STATE.json` ou suítes `F9` foi modificado pelo produtor. A verificação em `git diff` confirmou zero adições de `# noqa` ou `# type: ignore`.

## 2. Análise técnica e semântica das alterações

- **Remoção de imports não utilizados e re-exportação explícita (`solver.py`, `base.py`, `native_core.py`, `recovery.py`, `tests/unit/f6/`)**:
  - Remoção de imports mortos (`F401`): `dataclass`, `math`, `time`, `Sequence` em `control_lab/experimental/sdp_educational/solver.py`; `TypedError` em `base.py`; `ensure_finite_float64` em `native_core.py`; `DimensionMismatchError` em `recovery.py`; e imports não utilizados nos 4 arquivos de teste unitário em `tests/unit/f6/`.
  - Re-exportação explícita `IterationRecord as IterationRecord` em `control_lab/experimental/sdp_educational/solver.py`, preservando integralmente a API pública experimental.
- **Anotações explícitas e estreitamento de tipos para `mypy` (`clarabel_direct.py`, `scipy_linprog.py`, `canonical.py`, `dsl.py`, `svec.py`, `recovery.py`, `verifier.py`, `native_core.py`)**:
  - Anotações explícitas `np.ndarray`, `list[np.ndarray]` e `Iterable[tuple[int, Any]]` em buffers pré-alocados e variáveis locais (`A_blk`, `zero_q`, `A_b`, `items`, `change`, `E_arr`, `d_arr`, `H_arr`, `h_arr`, `mat`, `c_vec`, `row`, `B`, `const0`, `out`, `x_vec`, `w`, `adj`, além dos workspaces do solver nativo em `native_core.py`).
  - Remoção de sombras/redefinições de variáveis locais (`alpha_val` → `alpha_opt` em `recovery.py`; `c` → `c_idx` em `_chordal_clique_tree_and_merge`, `d_x` → `d_x_rec` e variáveis temporárias `ds_lp_c`/`dz_lp_c` em `native_core.py`) e estreitamento de invariantes com `assert` (`objective` não-`AffineExpr` em `canonical.py`; `blk._F_cols is not None`, `r_F0_lp is not None`, `N_eq is not None` e checagem `N_eq is None` em `native_core.py`).
- **Preservação de liberação explícita de memória no solver nativo (`native_core.py`)**:
  - Em `_run_primal_dual_cone_loop` (linhas 2713–2716), os buffers em lista `cols_bufs`, `tmp2_bufs`, `tmp3_bufs` e `G_invT_psd` deixaram de constar em `del (...)` e passaram a ser esvaziados explicitamente via `.clear()` imediatamente antes do `return`.
  - Em `_run_hsde_cone_loop`, no bloco `finally:` (linhas 4095–4104), `s_lp`, `z_lp` e `s_lp_safe` passaram a receber `= None` e as listas de buffers `cols_bufs`, `Z_psd_list`, `tmp1_bufs`, `tmp2_bufs`, `tmp3_bufs`, `G_invT_psd` e `lam_psd` passaram a ser esvaziadas via `.clear()`.
  - Ambas as rotinas de limpeza executam estritamente na saída da função (pós-resolução), preservando a liberação explícita de referências aos arrays NumPy de workspace sem qualquer impacto sobre numérica, tolerâncias, critérios de parada ou convergência do solver SDP.

Nenhuma alteração de algoritmo numérico, tolerância, certificado dual/Farkas, contrato de entrada/saída, diagnósticos ou API pública foi introduzida.

## 3. Verificações executadas pela F9

| Verificação | Comando | Resultado |
| --- | --- | --- |
| Ruff (T-HYG-01 escopo F6) | `ruff check control_lab/optimization control_lab/experimental/sdp_educational tests/unit/f6` | `All checks passed!` (exit 0, 0 erros) |
| Mypy (T-HYG-02 escopo F6) | `mypy control_lab/optimization control_lab/experimental/sdp_educational` | `Success: no issues found in 24 source files` (exit 0) |
| Supressões no diff | `git diff \| grep -E '^\+.*(# *noqa\|# *type: *ignore)'` | `ZERO_SUPPRESSIONS_ADDED` (0 supressões adicionadas) |
| Testes unitários F6 | `pytest tests/unit/f6/ -q` | `134 passed in 43.76s` (0 falhas, 0 skips) |
| Oráculos e segurança (não-browser) | `pytest tests/oracles/ tests/security/ --ignore=tests/security/test_real_browser_security.py -q` | `365 passed in 62.90s (0:01:02)` (0 falhas, 0 skips) |
| Contratos e fixtures congelados | `python3 scripts/verify_fixtures.py` | 11 schemas Draft 2020-12, 7 fixtures SHA-256 e 4 exemplos válidos |

Observação de ambiente: `tests/security/test_real_browser_security.py` exige `playwright` (ausente no `.venv` local de CPython) e foi excluído explicitamente na execução de não-regressão CPython acima; o pacote não altera código de browser (`web/`) nem runtime Wasm.

## 4. Checklist de Handoff — Apêndice E

| Item | Questão | Resposta | Evidência | Auditoria F9 |
| --- | --- | --- | --- | --- |
| 1 | Contrato, dimensões, domínio e consumidores | SIM | Assinaturas públicas, DSL/compilação canônica (`svec`/`smat`/`SDPBlock`/`CanonicalSDPProblem`), backends (`native_core`, `clarabel_direct`, `scipy_linprog`), verificação independente em 5 dimensões e recuperação de controladores preservados; `134` testes F6 e `365` testes de oráculos/segurança passam integralmente. | CONFORME |
| 2 | Status, diagnósticos e proveniência | SIM | Nenhum status de solver, status de certificado, código de erro, estrutura `Result` ou `Provenance` foi alterado; avisos e auditorias primal/dual/Farkas permanecem idênticos. | CONFORME |
| 3 | Caso analítico antes da otimização | N/A | Pacote estritamente de higiene estática (`ruff`/`mypy`), sem introdução ou modificação de algoritmo numérico, heurística ou tolerância do solver SDP/LMI. | N/A |
| 4 | Oráculo independente | SIM | Suíte independente de oráculos e segurança executada pela F9 (`365 passed`), confirmando ausência de regressão numérica, de certificados ou de segurança sem alteração de tolerâncias. | CONFORME |
| 5 | Ownership e ouro | SIM | `git status --short` lista apenas 14 arquivos dentro de `control_lab/optimization/`, `control_lab/experimental/sdp_educational/` e `tests/unit/f6/`; `scripts/verify_fixtures.py` valida 7 fixtures ouro e 11 schemas intactos. | CONFORME |
| 6 | CPython e Pyodide no domínio anunciado | SIM | Verificado em CPython (`134` F6 + `365` oráculos/segurança); apenas anotações estáticas, estreitamentos/renomeações locais, remoção de imports mortos e limpeza explícita equivalente (`.clear()` / `= None`) na saída de `_run_primal_dual_cone_loop` e `_run_hsde_cone_loop`, sem novas dependências e preservando o orçamento de memória para Pyodide. | CONFORME |
| 7 | Versionamento, schema e revisão | SIM | Nenhuma versão de schema, envelope RPC (`api_version=1.0`) ou política de revisão foi alterada; 11 schemas JSON e 4 exemplos validados por `verify_fixtures.py`. | CONFORME |
| 8 | Logs, matrizes e benchmark | SIM | Evidências registradas com comandos exatos, contagens (`134 passed`, `365 passed`, `24 source files`, `0` erros `ruff`/`mypy`) e SHA base auditado (`adb2f6cb716c8f9a8d5051fc7e460ffba2e4a046`). | CONFORME |
| 9 | Experimental e maturidade | SIM | `control_lab/experimental/sdp_educational/solver.py` recebeu apenas remoção de imports não utilizados e re-exportação explícita `IterationRecord as IterationRecord`, mantendo intactos sua maturidade experimental, API pública e delegação conforme ADR-010. | CONFORME |
| 10 | Limitações e acompanhamento | SIM | Registrado que `test_real_browser_security.py` não foi coletado localmente por ausência de `playwright` no `.venv` e que a trava global de CI permanece no escopo de `WP-HYG13-07-F9-TESTS-HYGIENE-AND-CI-ENFORCEMENT`. | CONFORME |

## 5. Assinatura da auditoria

- **Veredito F9**: accepted
- **Revisor independente**: f9-integration-qa
- **Commit SHA auditado**: adb2f6cb716c8f9a8d5051fc7e460ffba2e4a046
- **Data (UTC)**: 2026-12-02
- **Escopo de aceite**: Higiene estática (`ruff` e `mypy` zerados sem supressões genéricas) e preservação funcional, numérica e de liberação explícita de memória em `control_lab/optimization/`, `control_lab/experimental/sdp_educational/` e `tests/unit/f6/` (`WP-HYG13-06-F6-OPT-SDP-STATIC-HYGIENE`).
