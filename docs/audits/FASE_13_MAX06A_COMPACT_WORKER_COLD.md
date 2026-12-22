# MAX06A — diagnóstico cold interrompido por observação de processos

**Disposição F9: inconclusivo, sem par A/B válido; MAX06A continua bloqueado para aceite integral.** O [diagnóstico quente verificado](FASE_13_MAX06A_COMPACT_WORKER_WARM.md) permanece válido em seu escopo, sem promoção do Automático.

## Identidade e integridade

| Execução | Fonte A (main) | Candidato B (commit local) | Artefato (bytes / SHA-256 ZIP) |
|---|---|---|---|
| [50966090531](https://github.com/kozttah/ControlLab_Web/actions/runs/50966090531) | `6bf8341178b90f84db31d6ce7a4c77af93532b5c` | `5acf7049c7726e98285125417b9a4c1fffef268e` | [17508975919](https://github.com/kozttah/ControlLab_Web/actions/runs/50966090531/artifacts/17508975919), 43.871 / `9d15667f90ba8c46b08d7c4f23c96c9473a6cdc98d73f4842194776e66397686` |
| [50967002430](https://github.com/kozttah/ControlLab_Web/actions/runs/50967002430), job 157342966476 | `1c7f7fb4445b51c39d1d3674d341778189c785ea` | `98cdc15edbc3a868edd53e6cac2a018815dd85d3` | [17508729336](https://github.com/kozttah/ControlLab_Web/actions/runs/50967002430/artifacts/17508729336), 44.194 / `f74086cc0f475910fce96761d91577e7067c9fd6a9fec25dab4e63bf9aad1959` |

Ambos ZIPs foram baixados e verificados independentemente em F9. O instrumento usa Chromium 151.0.7922.34, contexto novo, origem localhost por braço, HTTP no-store, sem warmup; cache do sistema operacional não controlado. O único braço iniciado em cada execução foi o controle Python A do perfil `point-zero-gn-1`; seu manifesto A foi `c6129d6e5ce6552c3366e0c7f55878dedb121d5f763086cb8785e5f688143019`, com o mesmo DTO canônico verificado independentemente (`48beb1fd41c8cfb155918cf8fa6b0abc28bfaa40acc72eb9865b696f809e1eb4`). O braço B ainda não foi executado nessa coleta (nem Python B nem Rust B).

| Registro interno | Primeiro ZIP SHA-256 | Repetição SHA-256 |
|---|---|---|
| diagnostic.json | `1d804be6d7055f8cc37b43bfb06ea58810292016bb98a6d0fd08835d75860e4e` | `1d804be6d7055f8cc37b43bfb06ea58810292016bb98a6d0fd08835d75860e4e` |
| result.json | `b53329f18891b1d1be47396db69696724a86c3990bcf9b68d9820177b8446ade` | `7839133760a73a0499c3fbfbd69fd70a73d861e7023781343cf2546cd2c121d0` |
| ownership.json | `a12ca46880162c9a9adce80104da4b98a841543948701c8a07c3c2819257377c` | `5834172a270467a41331de69f6c4e02812389bb435ab27c94d74f9b36d1879a9` |

## O que ocorreu

As duas execuções completas de RPC do primeiro controle Python (treino com diagnóstico obrigatório e replay separado) retornaram status warning, sem erro RPC; motor solicitado/efetivo Python, sem trabalho Rust creditado. O filho Python encerrou com código zero e o oráculo científico V2 foi reexecutado independentemente sobre as respostas. Passou, com mesmo SHA-256 da projeção científica pública JSON nas duas tentativas: `0a9842566402eb0f0683879920b35abbd40fee44f213a6bd0f7df31cdebe7892`. Isso não estabelece paridade A/B, pois B não rodou.

| Medida observacional do único Python A | Primeiro | Repetição |
|---|---:|---:|
| Preparação (s) | 0,398 | 0,426 |
| Lançamento do navegador (s) | 0,353 | 0,737 |
| Contexto/montagem/inicialização Worker (s) | 7,272 | 7,895 |
| RPC treino (s) | 2,296 | 2,731 |
| Replay separado (s) | 0,264 | 0,286 |
| Pipeline até fim da RPC (s) | 10,583 | 12,076 |
| Até teardown (s) | 11,043 | 12,193 |
| Varreduras ownership | 203 | 216 |
| Identidades Chromium observadas | 8 | 8 |
| Identidades observadas sobreviventes ao final | 0 | 0 |
| Varreduras com erro de ownership | 1 | 1 |
| Erros de leitura de executável na varredura | 2 | 2 |
| Intervalo entre fim da RPC e varredura com erro (ms) | 52,955 | 50,381 |
| Pares Rust A/B concluídos | 0 | 0 |

A primeira varredura problemática aconteceu durante teardown, após o fim das RPCs: duas identidades Chrome anteriormente observadas ainda apareciam no conjunto de processos atribuídos, mas a leitura de seu executável retornou `FileNotFoundError`. Ambas estavam ausentes na varredura seguinte, sem sobreviventes conhecidos ao final. Como o observador estava incompleto naquele instante, o guardião falhou explicitamente em `Incomplete process ownership observation`, encerrou o corpus e não armazenou nenhuma razão A/B.

Foi feita uma única correção delimitada do observador: só contabilizar saída confirmada se a releitura imediata de identidade comprovar desaparecimento, sem relaxar o requisito de zero lacunas. Na repetição, o diário corrigido voltou a registrar duas falhas de leitura de executável na única varredura de teardown com erro; **zero saídas confirmadas** por essa nova regra. Ambas as identidades já tinham sido observadas e estavam ausentes na varredura posterior; essa observação posterior não comprova identidade no instante da releitura. O mesmo guardião interrompeu a coleta. Em ambas, o log do filho estava vazio; a execução do job falhou por diagnóstico incompleto, conforme a regra deliberada de isolamento.

## Decisão e limites

O resultado distingue lacuna da observação periódica da árvore de processos de falha científica ou de RPC. Os dados não demonstram regressão de controle, desempenho, memória ou defeito substantivo do candidato — que não chegou a ser executado. Nem a ausência de sobreviventes observados prova limpeza absoluta. As durações da tabela são observações únicas do controle, não benchmarks comparáveis. **Nenhum quociente cold, mediana, dispersão ou efeito da correção no tempo é atribuível.**

Encerrar novas tentativas deste instrumento de cold/process ownership nesta frente, sem afrouxar o guardião e sem terceira repetição. O ensaio normativo de partida fria permanece não demonstrado, bem como RSS/PSS do candidato, prova IEEE-754 anterior à serialização, cancelamento/negativos/corpus; aceite integral MAX06A e Auto não autorizados. Manter o ganho quente isolado descrito no relatório da execução separada. Não publicar os brutos, identificadores de processo ou caminhos do runner.
