# WP-V2-P08-01-F9-ORACLES · Parecer F9

Aceite exclusivo das referências analíticas pré-implementação.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Referências independentes correspondem à §9; contratos RPC de produção ficam nos pacotes seguintes. |
| 2. | Casos separam primeiro contato, início interno, parcela terminal e segurança entre amostras. |
| 3. | Riccati escalar deduzida por completar quadrados: Qd=2, S=1, Rd=2, P=raiz de três. |
| 4. | Nenhum oráculo ou resultado esperado depende de código de produção. |
| 5. | Alteração limitada a tests/oracles; nenhum teste ou tolerância existente alterado. |
| 6. | Três oráculos executados em CPython. Paridade com fluxo real Pyodide fica no fechamento. |
| 7. | Não altera arquivos de usuário nem revisões de schema neste pacote. |
| 8. | python -m pytest -q tests/oracles/test_terminal_lqr_oracles.py: 3 passaram. |
| 9. | Contraexemplo distingue invariância em instantes de amostragem e restrições entre amostras. |
| 10. | Aceite não aprova construção numérica, estabilidade da planta não linear ou implantação. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 4aac83346a1ae6e1a95c973b26591d22d4a26506.
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
