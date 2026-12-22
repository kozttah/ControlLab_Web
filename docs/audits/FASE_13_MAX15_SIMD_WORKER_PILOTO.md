# MAX15 — Piloto SIMD de MLP no Worker real: sem ganho detectável em 6D

**Parecer de evidência diagnóstica, sem aceite de integração ou promoção ao Automático.** O piloto de forward FP64 em Node mostrou ganho isolado de 1,23–1,33× ([estudo anterior](FASE_13_MAX15_SIMD_ACTOR_PILOTO.md)). Para verificar o que acontece na aplicação, com sua comunicação e demais etapas, comparamos Rust stock com o candidato SIMD usando o Worker real, sem alterar o produto. Neste perfil, não houve ganho detectável na janela completa nem na etapa do ator. Não integramos a feature por este resultado.

## Proveniência e protocolo

- Revisão `4ff7cd5dd37688f821935e431ec34b478b50222b`, [run 50965707177](https://github.com/kozttah/ControlLab_Web/actions/runs/50965707177), job 157338715108 concluído com sucesso, Chromium 151.0.7922.34, Linux x86-64 do runner GitHub. Artefato 17508053181, ZIP SHA-256 `d905b0fd47f3018023704d2c88cec673318e48e09bed6ff63d84e71f73835356`, JSON bruto SHA-256 `eea0a9f41cfe0e3198d77533b03a472f07e3228aabfc5f6ec6e53e7dfd5cf881`. A F9 baixou e verificou os bytes, fez replay offline, não executou novo navegador nem repetiu cronômetros.
- Stock Wasm `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d`, candidato `de950019055194badbd01a645e8e0543873723d7a314443e95103601aa1e2b91`. Manifestos stock `c6129d6e5ce6552c3366e0c7f55878dedb121d5f763086cb8785e5f688143019` e cópia privada `56c03aa64cc7b3dd622ad76860a4bb031ab4b4aef3f8a639cac468c58058a3af`. Cópia separada, troca apenas do binário e de sua entrada no manifesto, nenhum release publicado. HTTP 200 e proveniência real de execução híbrida em todos os braços Rust. Trata-se de stock contra candidato compilado completo; não repete o terceiro braço escalar do estudo isolado.
- Carga VI harmônica do fixture 6D×2, seed 9, 3.072 pontos de treino, 14 de validação, 3 atualizações do crítico, lote 32, crítico [4], ator [32,32], sem GN. Ator pré-treinado uma época com B=1, refinado uma época com B=1, D=0,5, E=0,2, horizonte 2. Bateria de quatro partidas, prazo 1 s e janela pós-contato 0,25 s; não é o VANT literal longo. Valor 3.072 substitui 137 para atender a admissão de amostras frente aos 1.346 parâmetros do ator, simetricamente em todos os braços.
- Cinco pares alternados (stock → SIMD, SIMD → stock, stock → SIMD, SIMD → stock, stock → SIMD), novo processo Chromium/contexto/Worker/origem por braço e um aquecimento completo do perfil antes da medição. Um braço Python separado (também aquecido) serve como oráculo científico, não como denominador de desempenho. Janela total: soma das RPCs medidas de crítico, ator (inclui diagnóstico incorporado) e diagnóstico separado. A etapa ator inclui construção do professor e refinamento, não é tempo puro de inferência MLP. Inicialização do Worker, aquecimento e preparação dos artefatos estão fora da razão. Não há PSS/RSS ou comparação formal de partida fria; tempos de init são apenas registrados.

## Paridade e contadores

Nas dez execuções Rust (aquecimento e medição de cada braço), todas as chamadas das três etapas retornaram resultado, sem erro RPC. A F9 reproduziu o comparador do oráculo Python para todos os braços e o comparador científico do resultado completo stock/SIMD de todas as etapas. Entre stock e SIMD, os objetos de snapshot do crítico, validação, pesos e corridas das baterias foram iguais exatamente (tanto no aquecimento quanto na medição); os comparadores com Python usam as tolerâncias existentes (`rtol=1e-7`, `atol=1e-8`). A igualdade aqui não é uma garantia geral nem auditoria separada dos gradientes internos do treinamento.

Todos os nomes e valores dos contadores de trabalho agregados e por estágio coincidiram, exceto o valor do contador temporal `bridge_measured_us`, que segue preservado no JSON. Exemplo medido: 17.044 linhas de forward da MLP do ator, 11.509 linhas de VJP do ator, 612 chamadas de forward e 408 de VJP; 50.465.408 bytes no contador de cópia da ponte da etapa ator. São contadores do ABI, não prova de cada instrução SIMD executada nem consumo de RAM. O diagnóstico embutido e o separado não foram omitidos.

## Resultados

Tempos em segundos, razões pareadas stock/SIMD (>1 seria aceleração). Sem arredondar antes de calcular medianas/quartis inclusivos.

| Par | Ordem | Total stock | Total SIMD | Total razão | Ator stock | Ator SIMD | Ator razão |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | S→V | 2,857450 | 2,975858 | 0,960211 | 1,562256 | 1,621295 | 0,963585 |
| 2 | V→S | 2,845045 | 2,821610 | 1,008306 | 1,574676 | 1,560055 | 1,009372 |
| 3 | S→V | 2,858200 | 2,943222 | 0,971113 | 1,556596 | 1,577771 | 0,986579 |
| 4 | V→S | 2,862675 | 2,927371 | 0,977900 | 1,566896 | 1,623910 | 0,964891 |
| 5 | S→V | 2,919789 | 2,896835 | 1,007924 | 1,590498 | 1,561706 | 1,018436 |

| Janela | Mediana da razão | IQR (Q3−Q1) | Mín–máx | SIMD mais rápido |
|---|---:|---:|---:|---:|
| Total | 0,977900 | 0,036811 | 0,960211–1,008306 | 2/5 |
| Ator | 0,986579 | 0,044481 | 0,963585–1,018436 | 2/5 |

Desempenho muito próximo de 1 nas duas janelas, e dispersão inclui ganhos e perdas pequenos. Não há evidência de aceleração consistente. Isso é compatível com ganho do kernel isolado diluído pelos custos restantes, mas o experimento não identifica o gargalo causal. Não extrapolar a 12D, 20D, GPI, GN, VANT completo, dispositivo móvel, outros navegadores ou tempos de partida fria. Evidência sanitizada com os cinco pares, tempos e contadores/hash de trabalho por braço: [JSON](evidence/FASE_13_MAX15_SIMD_WORKER_PILOTO.json). O SHA do DTO canônico UTF-8 (ordenação de chaves, sem espaços) é registrado no JSON para reprodução. O arquivo público não contém pesos, trajetórias individuais nem requisições brutas.

## Histórico de falhas preservado

1. [50963847700](https://github.com/kozttah/ControlLab_Web/actions/runs/50963847700), fonte `c306cd0e…`: ambos os Wasm compilados com hashes corretos, mas 137 pontos não admitiam a arquitetura larga. Contrato CPython reproduzido independentemente; o oráculo Python não completou as etapas. Nenhum braço de tempo Rust executado. Harness corrigido para configuração admissível, sem mudar regra de contrato.
2. [50964593637](https://github.com/kozttah/ControlLab_Web/actions/runs/50964593637), fonte `20fffece…`: todos os braços executaram, porém o comparador exigia igualdade do tempo variável `bridge_measured_us`. Replay mostrou paridade científica e contadores de trabalho iguais. Correção estrita excluiu somente esse valor da igualdade; chaves e demais contadores, inclusive por estágio, continuam obrigatórios. Execução anterior permanece reprovada, sem reclassificação ou uso das suas medições na tabela.

Reprodução: workflow **SIMD actor Worker pilot (diagnostic)** manual, dimensão `6`, pares `5`, revisão indicada; falhar em divergência de hashes. Apenas o diagnóstico foi validado. Não altera as dependências/aceites MAX15/MAX16, feature de produção, Automático, stable ou critérios finais da Fase 13. Avaliar novos perfis somente se uma hipótese de ganho justificar o custo; preservar os resultados de kernel isolado como evidência distinta.
