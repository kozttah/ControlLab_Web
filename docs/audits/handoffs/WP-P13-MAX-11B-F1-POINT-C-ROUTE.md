# Handoff — WP-P13-MAX-11B-F1-POINT-C-ROUTE

## Escopo

Aceite restrito à fronteira interna F1, RPC CPython com injeção de kernels Rust nativos verificados para refit VI point LQR de ator MLP, C isolada ou R+B+C, crítico congelado. Requer seleção explícita Rust e capacidade interna confiável; não habilita o Worker real sem a entrega F7, não qualifica desempenho, Automático, treinamento conjunto, enumeração ou demais perdas.

Base `72a777823da39fd77690983435e052b6ba363636` (MAX11A aceito); F9 reaplicou a versão corrigida do patch SHA-256 `8976982e801d5c0480f9a35be9c7ddad69a289d65ade904d86bf84ab27b63722` em árvore independente. Commit remoto de identidade da árvore auditada `91c6e21ef5405ddea91ab67f7f7c923254c979c3`, tree `dd4fe00cf389bee1c15c798bfcfcf858e404f1a7`, filho exato da base. A integração deve preservar os três pós-estados byte a byte; handoff e atualização do status não integram a árvore original avaliada.

| Pós-imagem | SHA-256 |
|---|---|
| optimal_kernel_dispatch.py | `126b263d1fd7b20f17100fa15733ae25caa4ac4ed4d552f30349f9be356cf4d6` |
| rpc_meshless.py | `b368426297dd460b6bcade0297e19d073d5043e20a4cf4e073d097ac11ffde49` |
| test_rust_cov_point_vi_c_refit.py | `ca0136c6e8b1d478cf202af579dbbd2d1bac9176d4a4857eb290af80ff8d3ccb` |

## Checklist de aceite

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API/contrato | RPC interno F1 | Quatro RPCs point C/R+B+C sobre crítico assinado consumido por refit, terminal zero/quadrático. Marcadores internos fora do DTO, versão inteira literal 1, kernel domínio/retido/VJP/MLP/LQR; sem novo schema. | CONFORME |
| 2 | Status/diagnóstico/proveniência | CPython injetado | Professor e ator devem ter trabalho principal, terminal e cinco contadores específicos C na etapa ator. Diagnóstico não recebe crédito C; recusa se faltar marcador, callback ou execução. | CONFORME |
| 3 | Testes analíticos | Ciência aprovada F6 | Referência e FD/Adam do MAX11A preservadas. Rota F1 não redefine função objetivo, derivadas nem escolha de política. | CONFORME |
| 4 | Oráculo independente | RPC Python | F9 repetiu os quatro cruzamentos, pesos/histórico/target LQR e duas trajetórias diagnósticas por caso na tolerância vigente. Crítico fornecido imutável e idêntico; weights_hash final Python/Rust é diferente nos quatro casos, portanto não se alega identidade bitwise do ator. | CONFORME |
| 5 | Ownership | F1 | Somente dois módulos F1 e teste novo; três pós-imagens e patch conferidos. Sem alteração de fixtures, tolerâncias ou oráculo científico. | CONFORME |
| 6 | CPython/Pyodide | Handoff localizado | Gate F1 CPython com kernels reais; ligação real F7/Pyodide e comparação independente Worker constituem os gates 11C/D subsequentes, não este aceite. | N/A |
| 7 | Schema | Sem alteração | Nenhuma migração/alteração contratual ou serialização de handles; legado R/B e seleção Auto preservados. | N/A |
| 8 | Artefatos/testes | Gate F1 | Governança 342/33/367, formato e 4 regressões antigas + 24 casos novos passaram, JUnit sem erros/falhas/skips. Log e JUnit identificados abaixo; sem benchmark. | CONFORME |
| 9 | Experimental | Inativo no Worker | A capacidade privada não existe na ponte atual; o marcador não é autoconcedido. Não promove Auto, não altera stable ou demais casos. | CONFORME |
| 10 | Limitações e falhas | Recusa explícita | C fora de escopo, versão/marcador faltante/malformado, contadores ausentes/zero/outra etapa, execução contraditória do professor ou ator (false, 1, string, None, ausente) e cancelamento após VJP rejeitados na fatia pertinente; snapshot incorreto recusado e cancelamento não modifica crítico assinado. | CONFORME |

A correção V2 resolve o falso positivo sintético identificado pela F9 na primeira versão: para adaptador C qualificado, toda exigência de contagem no professor ou ator requer também `executed_in_rust is True` literal na etapa correspondente. As mesmas regras antigas permanecem fora do adaptador C; a F9 repetiu os falsificadores e as quatro comparações RPC nesta revisão.

Comando normativo `acceptance_cmd` do pacote executado em árvore independente com biblioteca Rust SHA-256 `f46f85bc69454864b0cff3beaf8eff2e9ab28623a17162f50632a39fa43506f7`. Quatro regressões em 1,12 s e 24 testes dedicados em 12,71 s (JUnit: 24, 0 skipped, 0 errors, 0 failures). Log SHA-256 `cbdaea876d81f220f13661978ec47dbd64673158b30dd2e33cbb0e868726dd09`; JUnit SHA-256 `0f0b5ae544b82e12ea920304252d9033454be24b2b9d901ed89d405e6718ec22`. As testemunhas reproduzíveis são os testes e comandos versionados, sem logs privados publicados.

## 5. Revisão independente

- Revisor independente: F9, distinto da autoria F1.
- Commit SHA auditado: 91c6e21ef5405ddea91ab67f7f7c923254c979c3.
- Data (UTC): 2026-12-22.
- Veredito F9: accepted exclusivamente para RPC CPython com os kernels nativos e para a árvore auditada.

A ponte Worker, a matriz funcional real e o corpus normativo permanecem pendentes em MAX11C/D. Não é aceite de desempenho, Auto, MAX06/11/12 ou COV15.
