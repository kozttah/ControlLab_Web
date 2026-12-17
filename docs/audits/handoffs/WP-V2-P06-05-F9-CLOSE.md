# WP-V2-P06-05-F9-CLOSE · Parecer F9

Fechamento da Fase 6 para a prévia 2.0, sem promoção da versão estável.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Contrato F1/F7/F8 aprovado nos quatro pareceres precedentes. Campos opcionais, topologias e tensores efetivos conferidos pela jornada real de preparação, treino e reabertura. |
| 2. | RPC preserva orçamento, erros estruturados e diagnóstico obrigatório; soma de parâmetros e dimensões dos tensores conferidas separadamente para ator e crítico. |
| 3. | Oráculo de ator com três camadas: logit analítico, tanh, caixa de comando assimétrica e transição de integrador. Não usa saídas de rede treinada para fixar os resultados esperados. |
| 4. | Dois testes reais adicionais em Chromium/Pyodide passaram: jornada de 390 px com exportação/reabertura sem retreino e confronto analítico de ação/transição a 1e-12. Em 5D o painel permanece oculto. |
| 5. | Escopos e aceites F1, F6, F7 e F8 registrados separadamente. F9 acrescentou testes, schema e arquivo legado; nenhuma tolerância foi relaxada para obter aceite. |
| 6. | 95 testes CPython focados passaram na candidata. A CI A–G do commit publicado e o workflow de publicação terminaram com sucesso. |
| 7. | O arquivo 1.0 legado com pesos conserva hashes ao omitir larguras ou ao indicar o padrão [32,32]. Topologias personalizadas persistem em .ctrlab, e sua edição invalida pesos do ensaio anterior. |
| 8. | CI [49941469514](https://github.com/kozttah/ControlLab_Web/actions/runs/49941469514); publicação [49944868661](https://github.com/kozttah/ControlLab_Web/actions/runs/49944868661); provas em tests/oracles/test_meshless_architecture.py, tests/wasm/test_meshless.py e tests/e2e/test_meshless.py. |
| 9. | A publicação mantém o modo experimental e a distinção entre diagnóstico empírico, estabilidade e otimalidade. A falha no integrador sextuplo não é tratada como resolvida pelo painel. |
| 10. | README, índice e suplemento MD/PDF atualizados. [Wiki, Manual didático](https://github.com/kozttah/ControlLab_Web/wiki/Manual-did%C3%A1tico), revisão 108fe07cdd58fe9eeafd2cdf5655839d1caf202f, confirma o roteiro da rede térmica e da configuração das redes. O exemplo térmico não constitui garantia de convergência em outros modelos. |

## Publicação verificada

[Índice de canais](https://kozttah.github.io/ControlLab_Web/pages-channels.json) e hashes dos manifestos verificados independentemente pela F9:

- Prévia: `8fa4bfa19fcb576ed350deb287235272dbe45d51`, manifesto `3fb1a7d25324c3e1b03ae94c295c9e0d7755f8660dc804b0b97107c797de9550`.
- Estável: `42a0811792c3f160f73b42e14dbf6de52f88e591`, manifesto `2bc6a2f928f16cf415c0e199dc6795f98f42e57850e3e0d138eea0eef2991f4d`; sem promoção ou mudança.

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: 8fa4bfa19fcb576ed350deb287235272dbe45d51.
- Data (UTC): 2026-12-17.
- Veredito F9: accepted.
