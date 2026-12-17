# WP-V2-P09-03-F6-TAPE · Parecer F9

Aceite local do candidato, sem concluir CI e publicação.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Fita topológica para primitivas da gramática, com acumulação e rejeição de domínio não finito. Comparação de derivadas de composição e primitivas. |
| 2. | A opção legada permanece como padrão; avisos e diagnóstico obrigatório permanecem. |
| 3. | As referências matemáticas são fixadas fora do motor de produção. |
| 4. | Oráculos independentes e vínculo analítico com a implementação no arquivo test_reverse_gpi_integration.py. |
| 5. | Provas e contratos F9 separados dos módulos produtores; não se altera tolerância legada para obter aceite. |
| 6. | 58 testes Python focados e três perfis reais Chromium/Pyodide no conjunto integrado de staging. |
| 7. | Formato anterior continua válido e a opção experimental é explícita. |
| 8. | Gate test_reverse_gpi_tape.py e confrontos de derivadas de primitivas e operações compostas. No conjunto CPython auditado, 58 passaram. |
| 9. | Alcance empírico não é estabilidade provada; caso dissipativo controlável também chega sob comando nulo. |
| 10. | Não extrapolar memória medida no Chromium/Linux para dispositivo físico nem declarar vantagem de aprendizagem. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 3b749946bbc769806dbc373f35d09a269a8e1925 (árvore 8c0f8e31f796ce96a52b62ff003c2008b9752f81).
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
