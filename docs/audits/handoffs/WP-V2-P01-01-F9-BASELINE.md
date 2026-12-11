# Handoff F9 — WP-V2-P01-01-F9-BASELINE

Inventário de dívida técnica, rastreamento de chamadores Python/TS e fixação da referência de regressão para a Fase 1 da linha 2.0 (`V2.0-Phase-1`).

Evidências estruturadas registradas em [v2_phase1_baseline.json](../v2_phase1_baseline.json), relatório técnico em [V2_PHASE1_BASELINE.md](../V2_PHASE1_BASELINE.md) e guarda estrutural em [test_v2_phase1_baseline.py](../../../tests/integration/test_v2_phase1_baseline.py). Escopo estritamente restrito a `docs/audits/` e `tests/integration/`, sem alterar código científico, contratos, tolerâncias ou workflows.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Superfície de contratos inventariada: 13 schemas JSON, 8 fixtures ouro com checksums SHA-256 e 82 operações RPC (79 literais em `web/` + 3 de sonda/capacidades). |
| 2. | Escopo de hardware e ambiente declarados explicitamente (container Linux x86_64, Python 3.12.16, Node v22.23.5, sem solvers SDP opcionais externos instalados). |
| 3. | Referência de regressão fixada no commit `2731fd784bb95ceb46671b8a8b72b0021ffd5277`, comparada a `origin/stable` (`42a0811792c3f160f73b42e14dbf6de52f88e591`) e `v1.0.1` (`4d64c30`). |
| 4. | Medições reais de tempo e memória (`tracemalloc` e RSS) coletadas em `B-CARE-12x3`, `B-DARE-12x3`, `B-ARX-PRBS` e suítes nativas de IO/SDP, sem números estimados. |
| 5. | Alterações restritas a `allowed_paths` (`docs/audits/` e `tests/integration/`); nenhuma alteração em `control_lab/`, `web/`, `contracts/fixtures/` ou tolerâncias de `tests/oracles/`. |
| 6. | `python scripts/project_governance.py`, `python -m pytest -q tests/integration/`, `node --test tests/integration/test_run_web_tests_fail_closed.test.mjs` e `tests/oracles/test_golden_fixtures.py` executados com 100% de aprovação. |
| 7. | Guardas do baseline validam integridade estrutural e existência de contratos/testes sem congelar contagens frágeis de linhas ou arquivos (`AUD-016`). |
| 8. | Inventário de dívida e chamadores documentado por frente (`F1`–`F9`), tratando tamanho de arquivo como sinal e não critério isolado. |
| 9. | Verificação de divergência com `origin/stable` confirmou zero correções de produto 1.x pendentes; commits exclusivos de canal (`c3e97f2`, `42a0811`) mantidos isolados sem mesclar 2.0 na linha de release. |
| 10. | Limitações registradas: medição CPython local não substitui CI A–G nem benchmark em notebook de referência; testes de paridade Clarabel/CVXPY dependem do extra opcional `[sdp]`. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `2731fd784bb95ceb46671b8a8b72b0021ffd5277`.
- Data (UTC): 2026-12-10.
- Veredito F9: accepted.
