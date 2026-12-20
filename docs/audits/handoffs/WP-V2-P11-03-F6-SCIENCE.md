# WP-V2-P11-03-F6-SCIENCE · Parecer F9

Registro **sem alteração** conforme a Seção 12.1 da diretiva (`ControlLab_Web_2.0_Controle_Otimo_Harmonico.md`): os mecanismos científicos em `control_lab/optimization/optimal_control/` (trapézio/malha, RK4/sem malha, vetorização `1cdf914` e etapas separadas da Fase 12) possuem semânticas distintas cuja fusão por semelhança superficial é vedada pela Seção 12.2; preservar integralmente fórmulas, tolerâncias e resultados antes do porte Rust/WASM da Fase 13.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Inventário de `WP-V2-P11-01-F9-BASELINE` determinou **sem alteração** para F6, preservando a separação semântica exigida pela Seção 12.2 e a vetorização `1cdf914`. |
| 2. | Fórmulas, pesos, políticas, tolerâncias, limites, ordem de desempate, sementes e critérios de parada 100% preservados. |
| 3. | Oráculos analíticos de GPI reversa e perda do ator (`test_reverse_gpi_oracles.py`, `test_actor_loss_oracles.py`) e toda a suíte F6 (incluindo Clarabel/CVXPY e SDP nativo) validados sem regressão. |
| 4. | Nenhuma alteração de código científico ou de oráculos. |
| 5. | Alterações restritas a `docs/audits/handoffs/WP-V2-P11-03-F6-SCIENCE.md` e `PROJECT_STATE.json`. |
| 6. | Executado em CPython 3.12 com todos os backends (`numpy`, `scipy`, `clarabel`, `cvxpy-base`). |
| 7. | Compatibilidade retroativa e resultados de malha, GPI, VI/D16 e SDP preservados integralmente. |
| 8. | Comando oficial `python3 -m pytest -q tests/unit/f6 tests/oracles/test_reverse_gpi_oracles.py tests/oracles/test_actor_loss_oracles.py`: **283/283 passed** em 25,85s. |
| 9. | Aceite de F6 não substitui F7, F8 nem o fechamento `WP-V2-P11-06-F9-CLOSE`. |
| 10. | Decisão explícita de **sem alteração** alinhada à Seção 12.1. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `5b074eb87f0d02ce14a6dd3bfaa851f47d10356f`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
