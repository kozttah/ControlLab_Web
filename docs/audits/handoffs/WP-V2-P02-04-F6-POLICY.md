# Handoff F9 — WP-V2-P02-04-F6-POLICY

Parecer limitado à solução estacionária da discretização harmônica por Howard. Não constitui aceite de simulação, refinamento adaptativo, paridade Pyodide ou desempenho. Suporte por caminhos de pesos positivos na malha não demonstra que uma trajetória contínua alcance o alvo, e a largura numérica dos dois iterados não é uma cota rigorosamente arredondada para a HJB contínua.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Mudanças somente no código/teste da F6 sob os caminhos autorizados. Sem alteração de oráculos, contrato, governança ou workflows. |
| 2. | Valores e escolhas devolvidos correspondem à política já avaliada, tanto em convergência quanto em saída com limite ou repetição; proposta não avaliada não é devolvida como resultado. Alvo e nó sem ação usam −1; alvo tem valor zero, ausência de suporte tem valor um. |
| 3. | Referência independente de precisão decimal pela transformação inversa confirma Bellman, incluindo g=1e−20, g grande e z próximo de 1. Do vetor inicial todo saturado, o integrador retorna H(abs(x)) e decisões corretas nos 17 nós. |
| 4. | Grafo independente calculável à mão distingue dois caminhos de custos 1/2, empate, laço fechado saturado e nó com todas as ações inválidas. Execuções repetidas dão a mesma política. O teste do produtor confere manter a ação incumbente em empate. |
| 5. | Contraexemplo com probabilidade de peso ao alvo p=1e−12 e g=1e−10: equação quadrática independente dá 0,9048750780. A revisão anterior incorretamente retornava 0/converged. No commit final, mesmo com resíduos pequenos, o intervalo inferior/superior permanece aberto e o solver retorna value_iteration_limit, sem promessa de valor confiável. |
| 6. | Testes cobrem limites de valor e política separadamente, além do cancelamento cooperativo que emite erro tipado. O teste de ciclo injeta propostas alternadas e confirma rótulo/período 2; não é afirmação de ciclo espontâneo em modelo físico. |
| 7. | Sem horizonte temporal no problema estacionário. Seleção percorre ações do catálogo e o menor escore, não gradiente; reporte separa largura de valor, resíduo de política fixa, resíduo de Bellman ótimo, trocas de ação e saturação. |
| 8. | Comando normativo python -m pytest -q tests/unit/f6/test_optimal_control_policy.py tests/oracles/test_optimal_control_oracles.py: 12 passaram em 0,67 s e sem skips. Sondagem independente em scratch e git diff --check passaram. |
| 9. | Sem nova alegação de convergência uniforme ou certificação de chegada; memória total da página/Worker e o custo da dupla avaliação devem ser medidos no aceite do navegador. |
| 10. | Pendente para os WPs seguintes: validar transportes fora dos nós/refinamento, simulação, propagação dos diagnósticos incluindo value_span, testes reais de navegador e recusa de memória. O efeito de cancelamento no Worker está fora do escopo. |

## 5. Registro da revisão

- Revisor independente: F9 (oráculos e solução estacionária).
- Commit SHA auditado: 4a288d774536f256f88776de143913b12dafb73c.
- Base: 98339fa4bd5b034d93c9d92c6699bf415e9b88ff.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
