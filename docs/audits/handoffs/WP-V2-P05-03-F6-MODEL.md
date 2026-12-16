# WP-V2-P05-03-F6-MODEL · Handoff e parecer F9

Transição RK4 em retenção, custo trapezoidal e colocação. Revisão independente local; não autoriza publicação ou aceite integral da Fase 5.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Transição RK4 em retenção, custo trapezoidal e colocação. Somente API do pacote; interfaces posteriores serão verificadas nos respectivos WPs. |
| 2. | Paridade com referências racionais; cada estágio e extremo do RK4 é validado; fim de retenção é a regra amostrada de contato. Custos inválidos, ação inválida e saída têm causas distintas; cancelamento propaga. Divisões por sementes e exclusão da bateria. |
| 3. | Fixtures racionais independentes do WP01 congeladas antes destes pacotes. |
| 4. | Validação conjugada reexecutada pela F9; testes legados de contrato e RPC preservados. |
| 5. | Mudanças nos caminhos do WP, sem alterações de valores ouro ou tolerâncias. |
| 6. | Apenas CPython neste parecer; paridade e navegador ficam no WP09. |
| 7. | Registro novo versionado em WP02; nenhuma migração é necessária nos demais WPs. |
| 8. | 93 testes combinados passaram; gate verify_fixtures validou 16 schemas e todos os goldens e exemplos. Nenhum resultado de desempenho atribuído ao produto. |
| 9. | Nenhuma modificação de UI ou anúncio de capacidade neste pacote. |
| 10. | Escopo incompleto registrável e rastreável nos WPs dependentes; Cache pertence à fase de treinamento WP05; esta transição não mantém cache. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: c67e35f462cfb52923bde6338fdd31b88d81a3c8.
- Data (UTC): 2026-12-16.
- Veredito F9: accepted.
