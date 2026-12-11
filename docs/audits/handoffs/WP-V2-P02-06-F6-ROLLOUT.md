# Handoff F9 — WP-V2-P02-06-F6-ROLLOUT

Parecer da observação nominal de uma solução estacionária em memória; não valida RPC, interface, Pyodide, nem garantia de alcance para o sistema contínuo.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Mudanças somente no código e testes autorizados da F6; sem edição de contrato, governança, orçamento, workflows ou deploy. |
| 2. | A simulação lê a solução de valor fornecida e faz apenas busca gulosa pelas ações discretas; o oráculo curto/longo foi executado com uma sentinela contra nova síntese. Horizonte não altera solução, valor inicial ou trecho comum. |
| 3. | Integrador independente x'=u, x₀=0,75: horizonte 0,25 leva a x=0,5 e custo 0,25; horizonte 0,75 chega ao alvo pontual em x=0 e custo 0,75. Um erro intermediário de arredondamento mantinha x≈3,47e−18 fora do alvo; a versão final preserva a derivada constante em RK4, sem alargar o alvo. |
| 4. | Fora dos nós, x'=-x com x₀=0,63 confirma polinômio de estabilidade do RK4; x'=-x² com x₀=0,731 reproduz x=x₀/(1+x₀t) a 2e−8 e custo pela identidade g=t+x₀−x(t), sem declarar chegada. |
| 5. | Ações por intervalo pertencem ao catálogo; índices referem-se às ações efetivamente usadas e na troca independente as amostras caem somente no relógio do esquema. Último intervalo é truncado pelo horizonte e não há comando depois da parada. |
| 6. | Verificados entrada inválida/NaN, solução NaN, chegada inicial, condição fora do domínio, saturação, limite de passos e cancelamento. Limites não geram ações inventadas nem avançam o relógio. |
| 7. | No problema x'=10x+u, x₀=.125, os dois sucessores trapezoidais ficam fora do domínio embora a interpolação seja finita; resultado é no_admissible_action. Teste independente x'=-10x, Δt=.3: sucessor trapezoidal dentro, estágio RK4 fora; o motivo domain_exit é conservador e nenhum estágio inválido é aceito. |
| 8. | Comando exato python -m pytest -q tests/unit/f6/test_optimal_control_rollout.py: 9 passaram sem skips. Suíte conjunta transporte/política/simulação/oráculos: 36 passaram. Sondagens independentes fora da árvore de produto e git diff --check passaram. |
| 9. | Chegada só observada no estado inicial e nos extremos dos subpassos aceitos; teste registra a possibilidade de alvo estreito atravessado entre amostras. Diagnósticos não afirmam alcance ou inalcançabilidade física; resultados parciais têm aviso distinto. |
| 10. | RPC deve exigir solução em memória correspondente à configuração e jamais considerar um snapshot importado como verificado. Limites e cancelamento da sessão Worker, apresentação dos avisos e gráficos precisam de verificação própria. |

## 5. Registro da revisão

- Revisor independente: F9 (simulação nominal).
- Commit SHA auditado: f0fc777a54d92fc49eced49b256d85112cf6c2a2.
- Base: 66fcb877ee387ef7f7322cfb3c7ae6e5c1d1bd1b.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
