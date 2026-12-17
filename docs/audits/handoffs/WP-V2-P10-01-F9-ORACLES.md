# WP-V2-P10-01-F9-ORACLES · Parecer F9

Aceite exclusivo dos oráculos analíticos para VI harmônica e perdas do ator; não aprova os motores de produção, seleção de padrão, desempenho no VANT ou publicação.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Referências independentes para perda pathwise, estimativa desprendida da derivada estocástica e minimização projetada sobre caixa. |
| 2. | Os ramos de truncamento, contato com zero, contato quadrático e violação têm referências explícitas. |
| 3. | Trajetória afim fechada e derivada comparadas a uma implementação escalar não produtiva e diferenças centrais; gradiente estocástico em esperança avaliado por quadratura Gauss–Hermite. |
| 4. | Sem dependência de funções do motor; comparações entre fórmulas fechadas, diferenças centrais e minimizadores esperados. |
| 5. | Alteração confinada a tests/oracles/test_actor_loss_oracles.py, sem relaxar testes ou tolerâncias históricas. |
| 6. | Oito referências passam em CPython; ligação ao motor e Pyodide pertencem aos próximos gates. |
| 7. | Nenhuma alteração de contrato, persistência ou projeto legado neste pacote. |
| 8. | Comando oficial python -m pytest -q tests/oracles/test_actor_loss_oracles.py: 8/8. SHA-256 053e027376575cefb4fb4ea92ee14644be0133b6d0e64c213014ecf5cd205ec0. |
| 9. | Exatidão das referências locais não estabelece convergência, qualidade dos presets ou estabilidade. |
| 10. | Quinas de contato não são diferenciadas; testes cobrem o ramo ativo e deixam limites de trabalho, presets e refit aos gates próprios. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 57f8f662b4ef12824ae77db3822edfcbd8738eba.
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
