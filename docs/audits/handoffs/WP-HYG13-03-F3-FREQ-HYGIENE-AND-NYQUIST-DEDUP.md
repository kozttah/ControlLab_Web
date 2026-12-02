# WP-HYG13-03-F3-FREQ-HYGIENE-AND-NYQUIST-DEDUP — Auditoria Independente F9

Base auditada: `aeabb7cca20f53d388ffc5c9da7b52c82b13af08` (com delta não-commitado da frente `f3-frequency` em 9 arquivos). Data (UTC): `2026-12-02`. Norma: `CL-DIR-001` (§13.1, §13.2, §13.11 e Apêndice E) e `docs/architecture/Phase13-Code-Hygiene-And-Static-Quality.md` (`T-HYG-01`, `T-HYG-02`, `T-HYG-03`).

## 1. Escopo e conformidade de ownership

A entrega da frente `f3-frequency` abrange exclusivamente 9 arquivos (`230 insertions(+), 40 deletions(-)`), todos estritamente contidos nos caminhos autorizados (`control_lab/frequency/siso/`, `control_lab/frequency/mimo/`, `tests/unit/f3/`):

- `control_lab/frequency/mimo/`: `analysis.py`, `synthesis.py`.
- `control_lab/frequency/siso/`: `_utils.py`, `design.py`, `nyquist.py`, `response.py`, `root_locus.py`.
- `tests/unit/f3/`: `test_frequency_siso_and_mimo.py`, `test_nyquist_contour.py`.

Nenhum arquivo de outras frentes (`F1`, `F2`, `F4`–`F8`), `contracts/`, `pyproject.toml`, `PROJECT_STATE.json` ou suítes `F9` foi modificado pelo produtor. A verificação de `git diff` confirmou zero adições de `# noqa` ou `# type: ignore`.

## 2. Análise técnica e matemática das alterações

- **Higiene estática (`ruff` e `mypy`) em `control_lab/frequency/` e `tests/unit/f3/`**:
  - Remoção de imports não utilizados (`F401`) em `mimo/analysis.py` (`scipy.linalg`, `NumericalInconclusiveError`, `Provenance`), `mimo/synthesis.py` (`HypothesisViolatedError`, `DEFAULT_N_OMEGA`), `siso/_utils.py` (`scipy.linalg`), `siso/design.py` (`StateSpace`), `siso/response.py` (`TransferFunction`), `siso/root_locus.py` (`complex_to_pair`) e `tests/unit/f3/test_frequency_siso_and_mimo.py` (`interconnect`, `eval_mimo_response`, `mimo`).
  - Anotações explícitas de tipo para eliminar erros `var-annotated` e de inferência no `mypy` (`A_c: np.ndarray` em `mimo/synthesis.py`; `num_asc`, `den_asc: np.ndarray` em `siso/_utils.py`; `Callable[[np.ndarray], np.ndarray]`, `np.ndarray` e `float` em `siso/nyquist.py`; conversão explícita `float(np.sum(...))` em `siso/root_locus.py`).
  - Substituição de atribuições `lambda` (`E731`) em `siso/nyquist.py` por funções nomeadas (`_shifted_frequency`, `_continuous_domain`, `_continuous_frequency`, `_discrete_domain`, `_discrete_frequency`, `_indent_arc`, `_outer_arc`), preservando a semântica de contorno e captura por valor (`p: complex = pole`, `r: float = radius`).
- **Endurecimento numérico em `control_lab/frequency/siso/nyquist.py` (`_dedup_boundary_poles`, `T-HYG-03`)**:
  - Substitui a deduplicação exata (`sorted(set(projected))`) por agrupamento determinístico por tolerância (`tol = _ROOT_TOL = 1e-9`) com retorno `(boundary_poles, assigned_centers)`.
  - **Domínio contínuo (eixo $j\omega$)**: ordena por parte imaginária, agrupa por âncora do cluster (`abs(current - anchor) <= tol * max(1.0, abs(anchor), abs(current))`, evitando deriva por encadeamento) e projeta o representante exatamente no eixo imaginário (`complex(0.0, mean_imag)`).
  - **Domínio discreto (círculo unitário e corte em $\pm\pi$)**: ordena por `np.angle`, agrupa com escala unitária (`scale = 1.0`), funde clusters extremos junto ao corte em $-1$ verificando a distância euclidiana entre os extremos externos (`abs(last_member - first_member) <= tol`, garantindo diâmetro total $\le \text{tol}$), e calcula o representante pela média cartesiana renormalizada ao círculo unitário (`mean_val / norm` com guarda `norm > 0.0`), evitando artefatos de média angular em $\pm\pi$.
  - **Preservação do fallback conservador**: o mapeamento `assigned_centers` + `indent_radius_by_center = dict(indents)` assegura que todo polo de fronteira original em `open_poles[boundary_mask]` continue submetido ao guarda `abs(pole - center) > 0.05 * indent_radius_by_center[center]`, mantendo o retorno `inconclusive("unresolved_indentation")` quando polos estão separados acima de `tol` (ex.: $2\times 10^{-8}$) ou distantes demais do raio de desvio disponível.
- **Cobertura de testes unitários (`tests/unit/f3/test_nyquist_contour.py`)**:
  - 4 novas funções de teste (5 casos parametrizados) cobrindo agrupamento determinístico e invariância a permutação no contínuo, círculo unitário e costura $\pm\pi$ no discreto, contraste entre agrupamento válido ($2\times 10^{-10}$) e fallback conservador `inconclusive` ($2\times 10^{-8}$), e polos discretos quase coincidentes em $+1$ e $-1$.

## 3. Verificações executadas pela F9

| Verificação | Comando | Resultado |
| --- | --- | --- |
| Ruff (T-HYG-01 escopo F3) | `ruff check control_lab/frequency tests/unit/f3` | `All checks passed!` (exit 0, 0 erros) |
| Mypy (T-HYG-02 escopo F3) | `mypy control_lab/frequency` | `Success: no issues found in 11 source files` (exit 0) |
| Supressões no diff | `git diff \| grep -E '^\+.*(#\s*noqa\|#\s*type:\s*ignore)'` | `ZERO_SUPPRESSIONS` (0 supressões adicionadas) |
| Testes unitários F3 (incl. T-HYG-03) | `pytest tests/unit/f3/ -q` | `59 passed in 3.96s` (0 falhas, 0 skips) |
| Oráculos e segurança (não-browser) | `pytest tests/oracles/ tests/security/ --ignore=tests/security/test_real_browser_security.py -q` | `365 passed in 56.44s` (0 falhas, 0 skips) |
| Contratos e fixtures congelados | `python3 scripts/verify_fixtures.py` | 11 schemas Draft 2020-12, 7 fixtures SHA-256 e 4 exemplos válidos |

Observação de ambiente: `tests/security/test_real_browser_security.py` exige `playwright` (ausente no `.venv` local de CPython) e foi excluído explicitamente na execução de não-regressão CPython acima; o pacote não altera código de browser (`web/`) nem runtime Wasm.

## 4. Checklist de Handoff — Apêndice E

| Item | Questão | Resposta | Evidência | Auditoria F9 |
| --- | --- | --- | --- | --- |
| 1 | Contrato, dimensões, domínio e consumidores | SIM | Assinaturas públicas SISO/MIMO, contratos de `nyquist_contour_siso`, resposta em frequência, lugar das raízes e síntese preservados; `59` testes F3 e `365` testes de oráculos/segurança passam integralmente. | CONFORME |
| 2 | Status, diagnósticos e proveniência | SIM | `boundary_pole_count`, `segments`, `p`/`n`/`z`, `conclusion` e fallback `inconclusive("unresolved_indentation")` preservados e validados; nenhuma alteração em `Result` ou `Provenance`. | CONFORME |
| 3 | Caso analítico antes da otimização | SIM | Agrupamento `_dedup_boundary_poles` validado analiticamente no eixo $j\omega$ (polo duplo na origem perturbado por $\pm 2\times 10^{-10}j$) e no círculo unitário ($z=+1$ e $z=-1$ com costura $\pm\pi$), com 4 novos testes determinísticos em `tests/unit/f3/test_nyquist_contour.py`. | CONFORME |
| 4 | Oráculo independente | SIM | Suíte independente de oráculos e segurança executada pela F9 (`365 passed`, incluindo oráculos SISO/MIMO e Nyquist) sem alteração de fixtures ou tolerâncias. | CONFORME |
| 5 | Ownership e ouro | SIM | `git status --short` lista apenas 9 arquivos dentro de `control_lab/frequency/siso/`, `control_lab/frequency/mimo/` e `tests/unit/f3/`; `scripts/verify_fixtures.py` valida 7 fixtures ouro e 11 schemas intactos. | CONFORME |
| 6 | CPython e Pyodide no domínio anunciado | SIM | Verificado em CPython (`59` F3 + `365` oráculos/segurança); apenas NumPy/Python puro e anotações estáticas (`from __future__ import annotations`), sem novas dependências ou impacto em Pyodide. | CONFORME |
| 7 | Versionamento, schema e revisão | SIM | Nenhuma versão de schema, envelope RPC (`api_version=1.0`) ou política de revisão foi alterada; 11 schemas JSON e 4 exemplos validados por `verify_fixtures.py`. | CONFORME |
| 8 | Logs, matrizes e benchmark | SIM | Evidências registradas com comandos exatos, contagens (`59 passed`, `365 passed`, `11 source files`, `0` erros `ruff`/`mypy`, `0` supressões) e SHA base auditado (`aeabb7cca20f53d388ffc5c9da7b52c82b13af08`). | CONFORME |
| 9 | Experimental e maturidade | N/A | Nenhuma alteração em módulos experimentais ou nível de maturidade de funcionalidades científicas. | N/A |
| 10 | Limitações e acompanhamento | SIM | Registrado que `test_real_browser_security.py` não foi coletado localmente por ausência de `playwright` no `.venv` e que a trava global de CI permanece no escopo de `WP-HYG13-07-F9-TESTS-HYGIENE-AND-CI-ENFORCEMENT`. | CONFORME |

## 5. Assinatura da auditoria

- **Veredito F9**: accepted
- **Revisor independente**: f9-integration-qa
- **Commit SHA auditado**: aeabb7cca20f53d388ffc5c9da7b52c82b13af08
- **Data (UTC)**: 2026-12-02
- **Escopo de aceite**: Higiene estática (`ruff` e `mypy` zerados sem supressões genéricas) e deduplicação determinística por tolerância de polos de fronteira no contorno de Nyquist (`_dedup_boundary_poles`) em `control_lab/frequency/` e `tests/unit/f3/` (`WP-HYG13-03-F3-FREQ-HYGIENE-AND-NYQUIST-DEDUP`).
