# WP-V2-P05-04-F6-GREEDY · Handoff e parecer F9

Melhoria gulosa com GN opcional e repropagação. Revisão independente local; não autoriza publicação ou aceite integral da Fase 5.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Melhoria gulosa com GN opcional e repropagação. Somente API do pacote; interfaces posteriores serão verificadas nos respectivos WPs. |
| 2. | Probe independente 6/12/20D: GN off -0,5, Q=35/51 e callbacks de logit/resíduo nunca chamados. On -0,9375, Q≈0,666992 melhora Q inicial; passo normalizado limitado impede ótimo -1 em uma iteração. Todos inválidos dão (None, Q=1), contadores e GN não acionado. |
| 3. | Fixtures racionais independentes do WP01 congeladas antes destes pacotes. |
| 4. | Validação conjugada reexecutada pela F9; testes legados de contrato e RPC preservados. |
| 5. | Mudanças nos caminhos do WP, sem alterações de valores ouro ou tolerâncias. |
| 6. | Apenas CPython neste parecer; paridade e navegador ficam no WP09. |
| 7. | Registro novo versionado em WP02; nenhuma migração é necessária nos demais WPs. |
| 8. | 93 testes combinados passaram; gate verify_fixtures validou 16 schemas e todos os goldens e exemplos. Nenhum resultado de desempenho atribuído ao produto. |
| 9. | Nenhuma modificação de UI ou anúncio de capacidade neste pacote. |
| 10. | Escopo incompleto registrável e rastreável nos WPs dependentes; Derivada local e recuo não fornecem mínimo global; busca só para treino, verificação do ator online pertence aos WPs seguintes. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 5ca07dc4c8d8e5c1d3aec833f2eb58d61b19cc4c.
- Data (UTC): 2026-12-16.
- Veredito F9: accepted.
