# WP-V2-P06-02-F6-ENGINE · Parecer F9

Aceite do motor generalizado e de sua paridade numérica dirigida.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Entradas e saídas fixadas pela planta; a topologia independente atravessa alocação, forward, retropropagação, logits, diagnóstico e serialização. |
| 2. | Cobertura é checada antes de construir a rede e após exclusões do professor; não se anuncia sucesso de treino quando insuficiente. |
| 3. | O oráculo fixou logits e integração de um estado por álgebra direta, com três camadas ocultas no ator e caixa assimétrica. |
| 4. | Ação e próximo estado comparados no Worker real a `u=-0.5+1.5*tanh(2*x0-0.1)` e `x1=x0+0.5*u`, tolerâncias 1e-12. Gradientes de ator e crítico também confrontados com diferenças finitas nos testes F6. |
| 5. | Nenhum ajuste no algoritmo de melhoria da política nem relaxamento de fixture ouro. |
| 6. | CPython exercitou topologias de 1, 2 e 3 camadas; Chromium/Pyodide verificou o ator analítico e o treino real com profundidades diferentes por rede. |
| 7. | As matrizes usam a cadeia de dimensões do contrato F1; atores antigos de largura 32x32 continuam interpretados da mesma forma. |
| 8. | 95 testes CPython, incluindo GPI, contrato e oráculos; provas novas em Chromium com dados reais do Worker. |
| 9. | Escolher arquitetura não transforma a aproximação em garantia, inclusive para o integrador sextuplo. |
| 10. | O teto de memória é estimativa de trabalho, não RSS certificado nem afirmação sobre todo hardware móvel. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 90e251f013c51000380715a3769f7d48a2d7b0c1 (árvore candidata `40755b48415ec9bbcef87d3929276166efa08fb9`).
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
- Escopo: aceite dos pacotes produtores e liberação do candidato para a CI da main. Não conclui o pacote de fechamento.
