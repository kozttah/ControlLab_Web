# Handoff — WP-P13-MAX-08B-F7-ACTOR-RESIDENT

## Escopo e limite

Residência experimental privada e limitada do ator MLP na arena WASM, ABI ptr inalterada, switch de build OFF por padrão. Não ativa o mecanismo no produto ou no Automático. MAX08C deve comprovar ciência e ganho de tempo no Worker real antes de ativação. Não equivalem a prova de RSS, cold-start, ganho de tempo ou fechamento MAX08 original.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato | F7 | Capacidades live forward/VJP, lease e geração privadas, sem DTO novo nem alteração da ABI matemática. | CONFORME |
| 2 | Proveniência | F7 | Hits/misses e bytes completados somente após kernel, publicação de saída e release; falhas/attempted separados. | CONFORME |
| 3 | Oráculo | Nativo / mesmo backend | F6 independente preservado; ABI forward/VJP real e Node/Pyodide mesmo backend, bits dos estados Adam/gradientes iguais. | CONFORME |
| 4 | Paridade | Node/Pyodide | Microtestemunho 529 pontos, 2 atualizações Adam, 4 forward/8 VJP, 1058/2116 linhas, nove hits. | CONFORME |
| 5 | Ownership | F7 | Quatro módulos Worker e um teste; sem alteração da ciência F6, UI, seleção pública ou CI. | CONFORME |
| 6 | Gates | Build e Node | 175/175 TAP completo, 26/26 dedicado, nenhum skip/fail/todo/cancel; typecheck e build oficial de 48 ativos. | CONFORME |
| 7 | Schema | Preservado | Sem mudança DTO, handle efêmero, invalidação por tarefa/geração, sem parâmetro cacheado em armazenamento público. | CONFORME |
| 8 | Artefatos | Local | Slot útil limitado a 2.097.192 B; capacidade/temporários contabilizados, bytes reais conferidos. Sem prova de heap/RSS/Worker real. | CONFORME |
| 9 | Experimental | OFF | Mecanismo desligado por padrão; não há promoção Auto, novo perfil, desempenho ou encerramento amplo. | CONFORME |
| 10 | Falhas e recuperação | F7 | Shape/NaN, signed zero, leases e gerações, memória grow, orçamento, erro alocação/liberação/kernel, reentrada, cancel/retry e falta de exportação. | CONFORME |

## Evidência exata e revisão

Patch F7 final bbb60f2ef98688dae425485ea379b08ca8cb42e47393507544bc826a257c73ab; cinco postimages exatos confirmados no rebase. Na microtestemunha Node/Pyodide (não Worker real), os 9 hits evitaram 9×568=5.112 bytes de cópia JS→WASM; total de bytes de ponte completados 593.040 legado, 587.928 residente e 593.040 com orçamento zero e fallback legado. Trabalho numérico idêntico; identidade forjada recusada, sem crédito. A conversão/borrow não demonstra zero tráfego interno do Pyodide. A parcela temporal e o impacto de preparação/snapshot/validação são objeto de MAX08C. Não atribuir ao hit ganhos de grafo/scratch anteriores ou economia Py→JS não medida.

Objeto científico remoto auditado `39a2e1442030889f6e8e616ed10a54b672f85c8c`, árvore `f21313f499296e74645e78fbbbc2047878780ce1`; plano rebased `ab8c966d58e193731fc338137c99fa7377cbcee4`. Segunda revisão F9 confirmou a identidade exata dos postimages e o rebase, sem alteração dos aceites prévios.

Parecer F9: accepted exclusivamente para WP-P13-MAX-08B-F7-ACTOR-RESIDENT.
