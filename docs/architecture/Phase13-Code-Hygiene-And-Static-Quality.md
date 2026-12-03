# Fase 13 — Higiene Estática, Tipagem e Endurecimento Numérico

A Fase 13 consolida a qualidade estática da base Python do ControlLab Web após o encerramento das Fases 1–12. O objetivo é eliminar os alertas acumulados de `ruff` e `mypy` em `control_lab/` e `tests/`, corrigir a deduplicação exata de polos de fronteira em `nyquist.py` e ativar verificação estática obrigatória no CI para impedir regressões.

## Escopo

- **Higiene estática (`ruff` e `mypy`) por frente produtora (`F1`–`F6`)**:
  - Zerar erros de `ruff check control_lab` (atualmente 81 ocorrências, incluindo `F401`, `F821`, `E731`, `F841`, `E741`) e `mypy control_lab` (atualmente 259 ocorrências em 33 arquivos, sobretudo `var-annotated`, `union-attr` e estreitamento de `None`) respeitando o isolamento estrito de propriedade (`allowed_paths`).
  - Nenhuma alteração pode modificar resultados numéricos, contratos de saída ou tolerâncias de oráculos.
- **Endurecimento numérico no Nyquist (`F3`)**:
  - Em `control_lab/frequency/siso/nyquist.py`, substituir a deduplicação de polos de fronteira baseada em igualdade exata de ponto flutuante (`sorted(set(projected))`) por agrupamento por tolerância numérica (`tol`), preservando a semântica conservadora de multiplicidade e de *fallback* para `inconclusive` quando aplicável, com testes unitários dedicados.
- **Higiene de testes e trava permanente no CI (`F9`)**:
  - Zerar `ruff check tests` nos diretórios sob propriedade `F9` (`tests/oracles/`, `tests/metamorphic/`, `tests/wasm/`, `tests/e2e/`, `tests/performance/`, `tests/security/`).
  - Ativar `ruff check control_lab tests` e `mypy control_lab` no workflow `.github/workflows/ci.yml` como gate de qualidade.

## Critérios de aceite

| ID | Evidência |
| --- | --- |
| T-HYG-01 | `ruff check control_lab` retorna código 0 (0 erros) sem supressões amplas (`# noqa` sem justificativa técnica). |
| T-HYG-02 | `mypy control_lab` retorna código 0 (0 erros) sobre toda a árvore `control_lab/`. |
| T-HYG-03 | Polos de fronteira numericamente próximos (dentro da tolerância configurada) são agrupados de forma determinística no contorno de Nyquist, mantendo 100% de paridade nos testes existentes e nos novos casos de borda. |
| T-HYG-04 | `ruff check control_lab tests` e `mypy control_lab` executam em `.github/workflows/ci.yml`, sem regressão na suíte unitária, de oráculos, de segurança e de governança. |

## WorkPackages

| WorkPackage | Frente | Entrega |
| --- | --- | --- |
| `WP-HYG13-01-F1-CORE-IO-STATIC-HYGIENE` | F1 | Zerar `ruff` e `mypy` em `control_lab/core/`, `control_lab/diagnostics/`, `control_lab/io/` e `tests/unit/f1/`. |
| `WP-HYG13-02-F2-STATESPACE-STATIC-HYGIENE` | F2 | Zerar `ruff` e `mypy` em `control_lab/statespace/` e `tests/unit/f2/`. |
| `WP-HYG13-03-F3-FREQ-HYGIENE-AND-NYQUIST-DEDUP` | F3 | Zerar `ruff` e `mypy` em `control_lab/frequency/` e `tests/unit/f3/`; deduplicação por tolerância de polos de fronteira em `nyquist.py`. |
| `WP-HYG13-04-F4-ID-STATIC-HYGIENE` | F4 | Zerar `ruff` e `mypy` em `control_lab/identification/` e `tests/unit/f4/`. |
| `WP-HYG13-05-F5-FUZZY-STATIC-HYGIENE` | F5 | Zerar `ruff` e `mypy` em `control_lab/fuzzy/` e `tests/unit/f5/`. |
| `WP-HYG13-06-F6-OPT-SDP-STATIC-HYGIENE` | F6 | Zerar `ruff` e `mypy` em `control_lab/optimization/`, `control_lab/experimental/sdp_educational/` e `tests/unit/f6/`. |
| `WP-HYG13-07-F9-TESTS-HYGIENE-AND-CI-ENFORCEMENT` | F9 | Zerar `ruff` em `tests/`, ativar `ruff` + `mypy` no CI, validar não-regressão e encerrar a Fase 13. |

## Encerramento F9

A Fase 13 foi encerrada em 02/12/2026 após a conclusão e auditoria independente de todos os pacotes produtores (`F1`–`F6`) e da higiene final das suítes `F9` (`WP-HYG13-07-F9-TESTS-HYGIENE-AND-CI-ENFORCEMENT`). Todos os 75 alertas remanescentes de `ruff` em `tests/oracles/`, `tests/metamorphic/`, `tests/wasm/`, `tests/e2e/`, `tests/performance/` e `tests/security/` foram eliminados sem relaxar tolerâncias nem enfraquecer asserções, com a fixture `browser_harness` centralizada nos `conftest.py` das suítes de navegador e o `import` de `playwright` adiado para o setup da fixture em `scripts/browser_harness.py`.

O workflow `.github/workflows/ci.yml` (Job `A - Python static`) passou a impor `ruff check control_lab tests` e `mypy` sobre todos os 77 arquivos-fonte de `control_lab/` (`70` nos demais subpacotes + `7` em `control_lab/io`, separados para evitar que o pacote de namespace PEP 420 `control_lab/io` faça sombra ao módulo `io` da biblioteca padrão no `mypy`) como verificações bloqueantes. O [parecer de encerramento](../audits/handoffs/WP-HYG13-07-F9-TESTS-HYGIENE-AND-CI-ENFORCEMENT.md) consolida as evidências de `ruff`, `mypy`, oráculos, segurança, fixtures e governança.

O [estado do projeto](../../PROJECT_STATE.json) registra dependências, caminhos permitidos, comandos de aceite e pareceres F9.
