# WP-V2-P08-09-F9-CLOSE · Parecer F9

Prévia 2.0; nenhuma promoção da linha estável.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Contrato de ponto com estabilização local aplicado à malha e ao modo sem malha; caixa histórica preservada. |
| 2. | Equilíbrio, resíduos, raio, método e diagnósticos de violação são separados; pedido sem uma trimagem admissível é recusado sem deslocar o ponto. |
| 3. | Referências independentes para Riccati com termo cruzado, restrições assimétricas e primeiro contato. |
| 4. | Comparação analítica e três jornadas reais: prefixo comum na malha e recusa genuína, replay legado e troca sem malha preservando pesos. |
| 5. | Correções de mypy e cálculo do suporte por Cholesky não alteram os gates; os testes preservam a referência congelada inclusive em amostras. |
| 6. | Mypy 146 módulos, 27 testes terminais, 8 SDP e três jornadas Chromium/Pyodide aprovadas localmente. |
| 7. | Caixa manual e arquivo legado continuam reabrindo; o interruptor da lei local altera diagnóstico e não refaz síntese. |
| 8. | [CI A–G de reposição](https://github.com/kozttah/ControlLab_Web/actions/runs/50166720238); todos os gates passaram, seguidos da [publicação Pages](https://github.com/kozttah/ControlLab_Web/actions/runs/50171433943) bem-sucedida na segunda tentativa. |
| 9. | Resultado local é verificação numérica por amostragem, não certificado de invariância não linear nem garantia entre instantes. Valor terminal quadrático altera o problema. |
| 10. | README, índice e suplemento MD/PDF atualizados; [Manual didático](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico) na revisão 052b7006a232b28406f8aa4c752c1dc445f0f4f5; conferir com o canal servido. |

## Publicação

Conferência independente do índice e dos arquivos servidos:

- Prévia 58165288ad8686f0997f6ba89452817fc085c1c8; manifesto aa7a4f6a8e94ff8035f6563b44d115412a33e346f9a3df7c024707f607b6bff9.
- O bundle publicado declara o seletor Ponto com estabilização local e o interruptor da lei local; SHA-256 be68fd889b24f72610a3851061e47126259b7035b6fc8e25cda15b900dffdf36 coincide com o manifesto.
- Estável 42a0811792c3f160f73b42e14dbf6de52f88e591; manifesto 2bc6a2f928f16cf415c0e199dc6795f98f42e57850e3e0d138eea0eef2991f4d, sem alteração.

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 58165288ad8686f0997f6ba89452817fc085c1c8.
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
