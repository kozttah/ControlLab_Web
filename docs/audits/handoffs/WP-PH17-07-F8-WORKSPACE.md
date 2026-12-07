# Handoff F9 — WP-PH17-07-F8-WORKSPACE

Inspeção, simulação e A/B contínuo no Workspace.

Chromium 390×844 abre por teclado, prova diagrama/lista de quatro ligações, preserva planta/candidato ao entrar no A/B; saída conforme fórmula e arquivo reaberto. PDC regula sem referência, apresenta y/u/erro e recusa x0 fora do domínio. Download UI oficial (12.197 bytes), PathView 0.21.0 → PathSim 0.31.0, RK4 h=0,01 s e erro máximo 5,95954×10⁻¹⁰ contra referência contínua.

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
| 10. | Diagrama genérico só de estruturas registradas, não revela fiação interna não declarada. .pvm exige comando explícito no PathView e integrador diferente do traço interno. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `69911bd952a78d0029a7e064c64c29802c42073c`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
