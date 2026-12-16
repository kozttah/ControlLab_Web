# WP-V2-P05-06-F1-RPC · Parecer F9

Aceite independente de escopo, sem publicação ou promoção da Fase 5.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Prepare/train/diagnose, estimativa autoritativa e persistência passiva. |
| 2. | 18 testes RPC (novo e legado). Mesmo problema 20D, 4.096 pontos e 8 subpassos aceito desktop com 9.913.664 avaliações estimadas e recusado mobile antes da execução. Orçamento inclui refinamento, proposta refletida e avaliação do conjunto de validação. Identidade dos pesos, diagnóstico e revisão são preservadas, inclusive após round-trip JS de zero com sinal; curvas ficam na resposta imediata e diagnóstico pode ser repetido sem treinar. |
| 3. | Oráculos WP01 precedem a implementação e não foram modificados. |
| 4. | F9 executou probes independentes além dos testes de produtor. |
| 5. | Escopo de mudança por frente, sem alteração no método legado nem relaxamento de fixture. |
| 6. | Parecer de CPython; navegador, memória medida e dispositivos reais ficam no WP09. |
| 7. | Contrato independente versionado, diagnóstico separado dos pesos; nenhuma migração de projetos legados. |
| 8. | 18 testes RPC novos e legados após o ajuste de canonicalização passaram; testes-oráculo e Worker têm evidência separada. |
| 9. | Aproximação empírica; não se anuncia otimalidade, estabilidade ou viabilidade garantida. |
| 10. | Falhas distinguíveis e limites documentados. Pendência de evidência final da Fase 5 no WP09. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: de743c558a5345f91863974a7d16745202369b10 (base do candidato; SHA-256 do módulo principal auditado: 8ff8d5a57ee54ad182896136379227fea90c02747d2b0daa95ce7d073eeaa657).
- Data (UTC): 2026-12-16.
- Veredito F9: accepted.
