# Handoff F9 — WP-V2-P02-03-F6-TRANSPORT

Parecer limitado ao transporte em um passo, malha uniforme e orçamento numérico. Não constitui aceite do laço de política, refinamento, simulação ou Worker.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Três arquivos nos caminhos da F6, sem mudanças de produto em outra frente, orçamento do projeto ou deploy. |
| 2. | Erro tipado no passo implícito sem raiz real inclui x, u e Δt. Custo integrado não positivo inclui estado, sucessor e ação; valor inválido não é truncado ou convertido em custo válido. |
| 3. | Prova afim congelada: x⁺=(43/44, 3/4), g=0,6017561983471075. Prova não linear x'=-x², x=1, Δt=.2 confere com raiz fechada de z+.1z²=.9 e sua quadratura. Caso x'=1+x², x=0, Δt=1 rejeitado sem fallback explícito. |
| 4. | Sondagem semeada independente com 121 pontos internos, dois vértices e um ponto fora em cada dimensão de 1 a 5; d+1 pesos não negativos de soma 1, reconstrução afim exata a 1e−13, vizinhos válidos e sem extrapolação. |
| 5. | Erro em magnitude pequena conferido em x=0 com Δt=1e−20 e em x=1 com Δt=ulp(1): ambos avançam pelo deslocamento representável. O segundo caso falhava na variante anterior e passou em nova verificação do commit final. A tentativa inicial explícita não é substituto: o resíduo trapezoidal do candidato continua obrigatório. |
| 6. | Sem validar navegador aqui. Cancelamento cooperativo e manuseio de erro são testados sem prometer política de recuperação ou cancelamento de Worker. |
| 7. | Formato compacto respeita orçamento n+1 (simplex Freudenthal) nas tabelas; alvo absorvente não ganha ação de saída; sucessor fora do domínio é inadmissível e não é projetado. Regra de extremidade discreta não é afirmação sobre trajetória contínua dentro do passo. |
| 8. | Comando exato python -m pytest -q tests/unit/f6/test_optimal_control_transport.py tests/oracles/test_optimal_control_oracles.py: 20 passaram sem skips em 0,90 s. Sondagem independente em scratch e git diff --check passaram. |
| 9. | Perfil de 3.125 nós em 5D executado com três ações e seis pesos por par. Pedido de 101^5 nós recusado pelo cálculo prévio; isso não é medição de pico de RAM em página. |
| 10. | Os WPs seguintes devem verificar mínimo de Bellman, resíduo ótimo, cancelamento, política em malha fechada, adaptatividade e pico real. Nenhuma promessa de existência ou unicidade global da raiz do trapezoidal para Δt arbitrário. |

## 5. Registro da revisão

- Revisor independente: F9 (oráculos e transporte).
- Commit SHA auditado: 13b5c54d76dd8b128ac570a53622a357fe7cdaad.
- Base: 5fd535859c69109666371e39f84a2d419a6851ca.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
