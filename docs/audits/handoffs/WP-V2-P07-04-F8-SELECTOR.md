# WP-V2-P07-04-F8-SELECTOR · Parecer F9

Painel de seleção e jornada de reabertura

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Opções MLP (ator) e enumeração (crítico) entram no modo sem malha; seletor oculto em 5D. |
| 2. | Jornada não confunde alteração diagnóstica com troca dos pesos do projeto. |
| 3. | Teste navegador reusa arquivo autenticamente treinado offline; não usa novos pesos para comparar regra. |
| 4. | Chromium a 390 px: ator, troca para enumeração e reabertura; ações da segunda trajetória pertencem ao catálogo e não houve RPC de treino. |
| 5. | Interface e testes F8 respeitam seus escopos; evidência de navegador criada por F9. |
| 6. | Mesmos pesos e configuração de síntese, hash diagnóstico novo em Worker Pyodide real. |
| 7. | Arquivo salvo reabre no seletor de enumeração; o arquivo antigo importa no ator. |
| 8. | Evidência principal em tests/e2e/test_meshless.py::test_switch_action_policy_without_retraining_and_reopen. |
| 9. | Rótulo experimental e distinção entre regra executada e treinamento mantidos. |
| 10. | O teste com layout de 390 px não é prova de desempenho em aparelho físico. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: cb941607baf050fd7f9975880e4dd348971135c0.
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
- Escopo: pré-publicação; o fechamento depende de CI, prévia e documentação pública.
