# Handoff F9 — WP-PH17-04-F3-SISO-TUNING

Sintonia SISO PI/PID em s e z e síntese direta.

Resposta em frequência independente dos PI/PID explícitos em s/z; Euler implícito em z e filtro; alvo complexo de cruzamento e rejeição de Nyquist; SIMC (forma série convertida), Cohen–Coon, Z–N curva de reação, AMIGO, PI e PID; índices IAE/ISE/ITAE e pico verificados por recorrência digital à mão, sempre comparados ao candidato inicial. Alvo direto de ordem dois em s/z reconstruído por (GC/(1+GC)); não inverter planta instável. Foram ainda exercitadas rejeições de zero não-mínimo e alvo que torna C impróprio em teste suplementar, sem alterar produto.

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
| 10. | Regras empíricas contínuas com parâmetros da aproximação preenchidos, não estimados nem convertidos silenciosamente. Otimização local, nominal, finita. Síntese direta exige planta racional estável/de fase mínima e alvo realizável. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `69911bd952a78d0029a7e064c64c29802c42073c`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
