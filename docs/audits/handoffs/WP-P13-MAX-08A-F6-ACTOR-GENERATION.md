# Handoff — WP-P13-MAX-08A-F6-ACTOR-GENERATION

## Escopo e limite

Revisão F6 localizada da identidade e geração imutável do ator MLP. A época dos parâmetros é distinta da geração de transporte; falha de transporte sem mutação permite recuperar o VJP, mas uma mutação real invalida ativações antigas. O contrato privado mantém callbacks legados, Adam e referência científica. Não ativa residência no Worker, não prova aceleração, memória, Automático, fechamento MAX06/MAX08 original ou fase.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato | F6 | Identidade/geração privada e snapshots de parâmetros imutáveis, sem novo DTO ou API pública. | CONFORME |
| 2 | Proveniência | F6 | Época científica muda com mutação; geração de transporte separada permite invalidação sem alteração de pesos, preservando fallback e callback legado. | CONFORME |
| 3 | Oráculo científico | CPython/Rust | Gradientes, ações, parâmetros e recuperação de VJP verificados contra referência independente, incluindo mutação real e falha sem alteração. | CONFORME |
| 4 | Paridade | Mesma álgebra | 51 casos dedicados, 45 regressões históricas e 10 Rust, sem mudança científica deliberada. | CONFORME |
| 5 | Ownership | F6 | Somente actor_network.py e teste dedicado F6. | CONFORME |
| 6 | Gates | Nativo | Comando literal F6 aprovado; JUnit 51 casos distintos sem skip/falha/erro. | CONFORME |
| 7 | Schema | Preservado | Geração de transporte privada; nenhum handle persistido em DTO/snapshot público. | CONFORME |
| 8 | Artefatos | Nesta fatia | Patches e postimages exatos, governança e Ruff conferidos no rebase. Nenhuma prova de Worker ou deploy é atribuída a este pacote. | CONFORME |
| 9 | Experimental | Sem promoção | Não modifica Auto ou rota pública; integração e gate de desempenho separados. | CONFORME |
| 10 | Falhas e recuperação | F6 | Falha parcial, cancelamento, reconstrução, instâncias distintas, invalidação e recuperação de VJP verificadas. | CONFORME |

## Evidência exata e revisão

Patch F6 V2 SHA-256 dcf66505784fecfae71d4ce90a7eaa4d180d18e09b2aeaba3683fabb22a0e0d2. Postimages actor_network.py 1b7bea6434125b23c6d5b355fa873acb83ea062a5630b5731727de10eec4277f e teste 2706201f6180ddf7b8ff8fadf708b1b388c8927fa5f08e0c3a8ec6e0ec33b8e4 conferidos. Rebase científico preserva esses postimages e todas as aceitações anteriores. Objeto científico remoto auditado `30fd2be8accbe65e05d38cfa33f261413a52d1a6`, árvore `5df04f2bcb0da4b645e3a4606f9b59b6776968c7`; plano rebased `ab8c966d58e193731fc338137c99fa7377cbcee4`. Segunda revisão F9 confirmou a identidade exata dos postimages e o rebase, sem alteração dos aceites prévios.

Parecer F9: accepted exclusivamente para WP-P13-MAX-08A-F6-ACTOR-GENERATION.
