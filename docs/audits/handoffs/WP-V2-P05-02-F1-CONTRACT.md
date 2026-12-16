# WP-V2-P05-02-F1-CONTRACT · Handoff e parecer F9

Contrato declarativo, schema e registro passivo. Revisão independente local; não autoriza publicação ou aceite integral da Fase 5.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Contrato declarativo, schema e registro passivo. Somente API do pacote; interfaces posteriores serão verificadas nos respectivos WPs. |
| 2. | Casos 5/6/12/20/21, GN estrito/desligado por padrão, limites prealocação; SHA-256 invalida o diagnóstico ao mudar bateria e toda síntese ao mudar GN. Pesos finitos, ZIP e registro versionado; rejeição PSD conservadora, sem projeção. |
| 3. | Fixtures racionais independentes do WP01 congeladas antes destes pacotes. |
| 4. | Validação conjugada reexecutada pela F9; testes legados de contrato e RPC preservados. |
| 5. | Mudanças nos caminhos do WP, sem alterações de valores ouro ou tolerâncias. |
| 6. | Apenas CPython neste parecer; paridade e navegador ficam no WP09. |
| 7. | Registro novo versionado em WP02; nenhuma migração é necessária nos demais WPs. |
| 8. | 93 testes combinados passaram; gate verify_fixtures validou 16 schemas e todos os goldens e exemplos. Nenhum resultado de desempenho atribuído ao produto. |
| 9. | Nenhuma modificação de UI ou anúncio de capacidade neste pacote. |
| 10. | Escopo incompleto registrável e rastreável nos WPs dependentes; Patch auditado SHA-256 5a7b9881f9a83d0f4d60e3e8c71c933375793d916027bc8566899ca12bc0ece8. O SHA no registro identifica a base do patch; no estado da fila use o commit efetivamente integrado. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 9e0216cf2f15a12994e356c68426cbe89eb575d4.
- Data (UTC): 2026-12-16.
- Veredito F9: accepted.
