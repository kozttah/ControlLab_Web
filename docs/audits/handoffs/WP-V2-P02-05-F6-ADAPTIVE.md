# Handoff F9 — WP-V2-P02-05-F6-ADAPTIVE

Aceite restrito à malha adaptativa conforme em duas dimensões, prolongação e indicador empírico inspirado em Grüne. Não há cota de erro, certificação de alcance, extrapolação para mais dimensões ou regra alternativa na borda.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Dois arquivos da F6 dentro de ownership; sem mudanças no contrato, oráculos congelados, governança, Web ou deploy. |
| 2. | Paradas distinguem indicador atingido, limite de refinamento, orçamento, resolução geométrica e política parcial. Cancelamento lança diagnóstico tipado, verificado após o primeiro progresso. Em política parcial, não anuncia um indicador calculado/atingido. |
| 3. | Indicador conferido em quatro pontos estritamente interiores por triângulo, usando expressões fechadas para duas ações e conversão para custo ordinário. Difere da amostragem com ação única fixa, e coincide com o mínimo discreto em todos os triângulos a 1e−13. |
| 4. | Refinamento direto de triângulo marcado acrescentou somente os três pontos médios de suas arestas e preservou os nós existentes. No resultado completo a soma das áreas cobre o domínio, multiplicidades das arestas internas/externas são corretas e não há nós pendurados. |
| 5. | Interpolação positiva de soma 1 reproduz as coordenadas amostradas e não extrapola. Prolongação reproduziu os valores nos vértices prévios e o alvo permanece zero. |
| 6. | Perfil móvel e recusa antes de Delaunay cobertos pelo produtor; F9 testou de forma independente a precedência da recusa à geometria. Sem medir tempo/pico de memória ou cancelar Worker no navegador nesta frente. |
| 7. | Cinco sondas congeladas fora dos nós: MAE em relação à solução uniforme fina 9×9 caiu de 0,05686733 para 0,01739499 após duas rodadas locais, com 25 nós contra 81 da referência. A referência é validada analiticamente por H(x₁) dentro da tolerância especificada. |
| 8. | Comando normativo python -m pytest -q tests/unit/f6/test_optimal_control_adaptive.py: cinco passaram sem skips em 0,81 s. Sondagens independentes, árvore limpa e git diff check passaram no hash auditado. |
| 9. | Ensaio de acurácia parou por refinement_limit, não por indicador atingido. Refinar a primeira faixa abaixo de Δt pode criar nós sem ação admissível para o exemplo; não há recorte do passo, e nem o erro das sondas nem o defeito máximo precisam melhorar a cada rodada. |
| 10. | Séries por estágio guardam nós, células, média, defeito e tempo. Média entre malhas não substitui ensaio em sondas fixas. Propagar o motivo adaptativo separadamente do resultado nodal para UI e fechamento. |

## 5. Registro da revisão

- Revisor independente: F9 (malha e indicador).
- Commit SHA auditado: 1d7fe9b78508ab7696d7bb9f16408f4eec673434.
- Base: 66fcb877ee387ef7f7322cfb3c7ae6e5c1d1bd1b.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
