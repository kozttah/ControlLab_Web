# Handoff F9 — WP-PH17-02-F2-LOOP

Descritor e execução da mesma malha fechada.

Inspeção e execução compartilham descritor e revisões. Referência fechada negativa, positiva e instável verificadas; estados e sinais comparados por fórmula. Regulação TS de dois estados acoplados confrontei por RK4 de passo 20 µs com pesos variando, (u) compartilhado, (y), (x-hat{x}), sem porta r e diagnóstico t=0 fora do setor. No caso discreto o teste F2 documentado usa a recorrência por amostra sem conversão; não ensaiei esse TS discreto pela UI.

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
| 10. | Sem certificação de estabilidade/robustez em traço nominal; saturação contínua e diagramas gerais fora do perfil. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: `69911bd952a78d0029a7e064c64c29802c42073c`.
- Data (UTC): 2026-12-07.
- Veredito F9: accepted.
