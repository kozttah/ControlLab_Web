# WP-V2-P09-01-F9-ORACLES · Parecer F9

Aceite exclusivo do oráculo independente; não aprova implementação do treino ou a publicação da Fase 9.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Contrato matemático da §10: comando retido, RK4, custo com ambas as pontas e transporte harmônico. |
| 2. | Referências distinguem ramo exterior, valor terminal zero, extensão quadrática e ação inválida com sentinela. |
| 3. | Polinômio fechado de RK4 para dinâmica afim diagonal e adjunto de entrada derivado sem importar código da aplicação. |
| 4. | Confronto independente entre polinômio, integração explícita de referência e diferença central direcional, fora das quinas. |
| 5. | Apenas tests/oracles/test_reverse_gpi_oracles.py; não há alteração de código de produção, fixture antiga ou tolerância existente. |
| 6. | Matriz 6×2/12×4/20×8 com 1/3/5 subpassos; paridade real com o Worker e vínculo ao adjunto de produção pertencem aos pacotes de integração. |
| 7. | Nenhuma alteração de contrato persistido ou migração neste pacote. |
| 8. | Comando oficial python -m pytest -q tests/oracles/test_reverse_gpi_oracles.py: 12/12. SHA-256 do arquivo 953c6339c8f38ca63f5f18d37e79843ffddcc04d08f4c0f3f681d3bcb03da14b. |
| 9. | Referência analítica do cálculo local, sem alegação de desempenho, estabilidade ou otimalidade do treino. |
| 10. | Casos em quinas, composição não linear, memória e cobertura das trajetórias ficam nas verificações do kernel e no fechamento. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: bb9928fd8d729c81cb853233e8545abb4440d1d4.
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
