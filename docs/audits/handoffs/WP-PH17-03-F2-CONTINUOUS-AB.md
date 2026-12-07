# Handoff F9 — WP-PH17-03-F2-CONTINUOUS-AB

Ensaios A/B SISO LTI contínuos.

A/B contínuo exato em solução fechada fora da implementação; ambos os ganhos, carga/ref. amostradas na grade, ação e IAE avaliados. Chromium real: dois PIs → A/B pelo descritor → exportar .ctrlab → restaurar no projeto vazio → reexecutar revisão antiga mesmo com nova revisão presente, preservando evidência original.

[CI A–G](https://github.com/kozttah/ControlLab_Web/actions/runs/47868629797) (dois perfis B).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Campos aditivos e descritor passivo; planta, controlador e portas identificados por revisão. |
| 2. | Incompatibilidade de domínio ou de portas, saturação contínua e perfis externos não suportados geram diagnóstico. |
| 3. | Oráculos por equações fechadas, recorrências em z, resposta alvo e execução externa independente. |
| 4. | F9 verificou referências analíticas e RK4 independente; sem recalcular valores ouro com o produto. |
| 5. | Interfaces e testes organizados nas frentes previstas; sem alteração de workflows ou tolerâncias. |
| 6. | CI exato aprovou CPython, Chromium e Firefox; Chromium local passou 4/4. |
| 7. | Preserva o modo discreto legado e o significado distinto de grade e período. |
| 8. | Passagem do build exato em CI e evidências locais revisadas por F9; veja o escopo específico acima. |
| 9. | Beta; resultados nominais não são certificados de robustez ou de ótimo global. |
| 10. | Realimentação negativa unitária, planta estritamente própria, realização SISO LTI, sem saturação contínua e métricas na grade. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `69911bd952a78d0029a7e064c64c29802c42073c`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
