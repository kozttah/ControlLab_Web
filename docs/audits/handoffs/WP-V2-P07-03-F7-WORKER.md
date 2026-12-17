# WP-V2-P07-03-F7-WORKER · Parecer F9

Transporte, orçamento e erros estruturados

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Seleção e níveis são transportados em test_battery nas operações existentes. |
| 2. | Worker rejeita formatos inválidos e catálogos acima de 81 ações com diagnóstico estruturado. |
| 3. | Caso 3 a quarta e 5 a quarta verifica o limite antes da propagação. |
| 4. | Teste do Worker real valida orçamento de 81 e erro para 625 combinações. |
| 5. | Alterações de ponte e Worker; nenhuma expectativa numérica foi alterada para mascarar falha. |
| 6. | Jornadas Chromium/Pyodide passaram, sem simulação substituta do Worker. |
| 7. | Persistência via contrato nativo, sem migração ou campo obrigatório novo. |
| 8. | Typecheck e build passam; testes dirigidos do Worker e da jornada de reabertura. |
| 9. | Resultado permanece no painel experimental e não afirma estabilidade. |
| 10. | Limites de trabalho incluem avaliação dos candidatos; publicação e Firefox são gates de fechamento. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: cb941607baf050fd7f9975880e4dd348971135c0.
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
- Escopo: pré-publicação; o fechamento depende de CI, prévia e documentação pública.
