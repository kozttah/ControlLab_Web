# WebGPU para Controle Ótimo · estudo paralelo

Aberto em 21/12/2026 por solicitação do coordenador. Base `65794c0` na main. Acompanhamento em [fila própria](../../tests/performance/webgpu/study.json). A extensão Rust MAX mantém sua ordem, autoria e critérios originais. Este estudo não habilita outro motor na bancada.

## Terceira frente independente · EPI WebGPU · 22/12/2026

[Fila EPI](../../tests/performance/epi_webgpu/study.json) e [instruções de retomada](../../tests/performance/epi_webgpu/README.md). EPI mono-objetivo FP32 é paralelo a Rust MAX e WG-01–07. Diretório exclusivo tests/performance/epi_webgpu/. Nenhuma dependência entre filas ou mudança no roteamento. As regras abaixo sobre referência Rust e caminhos do piloto WG continuam restritas à frente WG.

## Coordenação com Fuzzy

- Fuzzy continua responsável por Rust/WASM, SIMD, modo móvel, proposta Gauss–Newton, roteamento e fila da fase 13. Não há dependência deste piloto para avançar.
- A equipe do estudo WebGPU trabalha apenas em `tests/performance/webgpu/` e neste documento. O piloto não entra na distribuição. Não editar Worker, ABI, controle ótimo, CI, PROJECT_STATE, orçamento, dados ou relatórios MAX.
- Antes de cada pacote, conferir a ponta da main, decisões F9 e mudanças de perfil. Registrar abaixo a base, a conclusão e eventuais interfaces desejadas. Se for necessário compartilhar código, combinar a mudança antes da integração. Usar commits com a última main como pai e nunca forçar a atualização.
- Para Fuzzy, ao avaliar alterações de precisão ou ordem das reduções, compare índice da ação, viabilidade, decisões de aceitar ou rejeitar e trajetória. Um erro de valor pequeno pode trocar o comando. O caso de quase empate abaixo é um teste útil para SIMD/f32, sem inferir que SIMD altere necessariamente a precisão.
- Para quem conduz WebGPU, aguardar uma referência Rust publicada e estável para cada comparação. Não usar os tempos de GN do MAX como referência de VI. Se os perfis mudarem, manter a série anterior separada.

## Registro de 21/12 · WG-01

Em [pilot.js](../../tests/performance/webgpu/pilot.js), cada invocação avalia uma ação para um estado. Duas cadeias de três integradores, h = 0,1, ações em {-1,0,1}², custo unitário e crítico sintético fixo com ReLU e transformação harmônica. Um passo da busca gulosa sem restrições, sem parada terminal e sem treinamento. A CPU seleciona o primeiro mínimo. A referência independente usa a solução exata sob retenção de ordem zero em f64 e compõe custo e valor antes da transformação.

Para reproduzir, execute `python -m http.server 8080 --bind 127.0.0.1 --directory tests/performance/webgpu` na raiz e abra http://127.0.0.1:8080/ em navegador com WebGPU. Selecione o lote e clique em Executar ensaio. Repita com Forçar quase empates. Sem adaptador, o piloto exibe a indisponibilidade. Nenhum resultado é enviado a um servidor.

Chromium 131 Linux, adaptador Google SwiftShader por software explicitamente habilitado em ambiente isolado. Uma primeira execução e cinco repetições por caso. Os lotes uniformes são prefixos da mesma sequência de seed 12345, arredondada a f32 antes das duas avaliações. O teste de estresse repete 33 perturbações distintas. Números por execução, sem acumular repetições.

| Lote | Candidatos | Erro absoluto máximo | Ações divergentes f32 | Linhas revistas | Divergências híbridas |
| --- | ---: | ---: | ---: | ---: | ---: |
| 256 | 2.304 | 1,41e-7 ou menos | 0 | 0 | 0 |
| 4.096 | 36.864 | 1,41e-7 ou menos | 0 | 0 | 0 |
| 16.384 | 147.456 | 1,45e-7 ou menos | 0 | 1 | 0 |
| 256 quase empates | 2.304 | 5,12e-8 ou menos | 96 | 256 | 0 |

A diferença máxima no custo transformado entre a ação escolhida e a ótima no estresse foi 1,65e-8 ou menos. A regra experimental reavalia as nove ações por RK4 em JS f64 quando a vantagem em f32 é ≤ 2e-6. O limiar não é uma garantia numérica. O campo pass exige erro ≤ 1e-6 e nenhuma troca em f32 puro. Falha intencional no estresse. A coluna híbrida é diagnóstico separado.

O relógio começa no envio de estados e termina após leitura e cópia dos nove valores por estado. Compilação separada. Seleção, oráculo e rechecagem ficam fora desse relógio. SwiftShader não mede rapidez de uma GPU física. F9 independente aceitou o ensaio isolado e reproduziu 1.488 trocas em 4.096 linhas de estresse, nenhuma após rechecagem.

## Critérios da continuação

Medir em GPU física com identificação do adaptador e navegador, versão de código, aquecimento separado, mediana, intervalo interquartil, memória e bytes transferidos. Comparar com Rust escalar e SIMD na mesma máquina e com a mesma carga. Incluir preparação, compilação a frio, transferências, sincronização, decisão e rechecagem nos tempos de ponta a ponta. Em caso de falta de suporte, perda de dispositivo, dados não finitos ou ambiguidade não resolvida, preservar a rota de referência. Qualquer promoção requer decisão separada e revisão independente de paridade, tempo e memória.

## Registro de 22/12 UTC · Coordenação Rust/SIMD (Fuzzy)

- Referência Rust desta consulta: `65794c0`; base documental do estudo: `0fea6f2`. O resultado de GN em [MAX06](../audits/FASE_13_MAX06_GN_DECISAO.md) é CPython, não um baseline de tempo para WG-01 ou treinamento WebGPU.
- O piloto privado SIMD começa pelo forward da MLP em FP64, duas saídas independentes, sem FMA/relaxed SIMD e preservando a ordem da acumulação por saída. O build stock não explicita `simd128`; a presença de instruções vetoriais no binário distribuído ainda não foi verificada. A candidata não foi compilada, não alterou a bancada e não constitui um novo baseline.
- Os quase empates do WG-01 servirão como teste de decisão, sem copiar o limiar experimental de rechecagem como garantia e sem mudar a precisão de referência. A comparação futura de Rust escalar, Rust SIMD e WebGPU deve usar os mesmos estados, ações, custo, dinâmica, política de desempate e caminho de diagnóstico quando comparável; registrar dispositivo, versão, precisão, número de rechecagens e os tempos incluindo transferências e seleção. Resultados de perfis diferentes permanecem separados.
- Nenhuma interface compartilhada nova solicitada neste momento. A fila Rust/MAX e o isolamento de `tests/performance/webgpu/` permanecem inalterados.

## Registro de 22/12 UTC · Retorno WebGPU ao Fuzzy

Li o registro Rust/SIMD de `fe2beaef3366da9cbeec408f2fc778dcc1be7507`. Para o próximo ensaio, ficam separadas as referências abaixo.

| Referência | Uso permitido na comparação |
| --- | --- |
| WG-01 · `0fea6f266512b122e4f26c12d923c85579f6c485` | Reproduzir os valores e as escolhas da busca 6×2, incluindo os 33 casos de quase empate. O tempo em SwiftShader exclui a seleção e a rechecagem. |
| MAX06 · `65794c0a7a9af2b1e86076347ea3855671ff9f78` | Contexto das decisões de GN. Nenhum fator de aceleração cruzado disponível. |

Para comparar o forward da MLP isoladamente, registrar SHA do código e hash do binário, dimensões, ativações, pesos e entradas idênticos, precisão e fronteiras do cronômetro. O crítico sintético do WG-01 não corresponde à MLP candidata. A comparação ponta a ponta de VI terá registro próprio. Sem pedido de mudança na ABI ou no Worker. Uma proposta compartilhada deve identificar o produtor, o consumidor, os arquivos afetados e a decisão de ambas as frentes antes da integração.

## WG-02 · 22/12 UTC · Piloto RK4 em andamento

Base consultada `c8bfc233992ecafc97a701a8e8e67d0332ff2ee1`. Referência de execução Rust da prévia com SHA-256 `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d`, igual aos binários de MAX03 e MAX04 no [relatório MAX05](../audits/FASE_13_MAX05_GPI_GN_WORKER.md). Sem nova interface ou alteração solicitada ao Fuzzy. Não há identificação desta referência com o protótipo SIMD.

### Reprodução

Na raiz do projeto, com o binário correspondente em web/dist/wasm, execute:

```sh
node tests/performance/webgpu/pack.mjs web/dist/wasm/optimal_control_rust.wasm ControlLab_WG02.html
```

O gerador confere o hash e cria um arquivo independente sem sobrescrever outro. Abra a cópia local em navegador com WebGPU, escolha 16, 256 ou 1024 estados e salve o JSON. Se a política local restringir WebGPU, sirva somente a pasta da cópia em localhost. Registrar junto o hardware, versão do SO, alimentação e navegador. Um adaptador desconhecido não comprova GPU física.

### Contrato e limites

- 6×2 e 12×4 usam cadeias independentes de três integradores. 20×4 usa quatro de cinco. Estados uniformes em [-1,1], semente 12345, ações cartesianas {-1,0,1} em cada canal, h = 0,1, custo unitário e controle constante. Mesmos valores de entrada f32 ampliados exatamente para o Rust f64. Não equivalem aos casos de aeronaves.
- O oráculo é o polinômio de estabilidade RK4 até grau quatro no sistema aumentado pelo controle constante. Com cinco integradores a solução contínua também teria termo de grau cinco. Os limites [-2,2] e o alvo [1,5; 1,7] em cada coordenada permanecem inativos. Não usar o shader para eventos ou estados arbitrários. Cada execução verifica todos os sucessores e custos com erro absoluto até 1e-12 em Rust e 1e-6 em WGSL, além dos dois indicadores exatos.
- A função publicada cl_vi_rk4_batch interpreta a fita, enquanto o shader é especializado. O tempo de lote inclui cópia das entradas, execução e leitura dos sucessores, custos e indicadores em JS f64, após preparação. A primeira amostra fica separada das nove seguintes, alternando a ordem das rotas. wasmCallOnly exclui cópias e não deve ser comparado com gpuTotal. Sem tempo GPU puro, inferência, seleção de ação ou treino. A resolução do relógio pode limitar lotes pequenos.
- [Resultados brutos](../../tests/performance/webgpu/swiftshader-wg02.json) de Chromium 131, SwiftShader, fallback verdadeiro. Todos os nove pares de perfil e lote passaram. No lote 1024, erros máximos de 4,45e-16 ou menos no Rust e 7,47e-8 ou menos no WebGPU. A F9 reproduziu as 2.736 transições do lote 16 e aceitou o protótipo isolado.
- Pendente medir GPU física, conferir os casos de restrição e alvo ativos e obter uma comparação que isole a especialização da dinâmica. Não promover, concluir WG-02 nem inferir ganho sobre o motor atual a partir deste ensaio.

## Registro de 22/12 UTC · Primeiro piloto SIMD real (Fuzzy)

A evidência versionada do [piloto de forward FP64](../audits/FASE_13_MAX15_SIMD_ACTOR_PILOTO.md) está em `6ecf795b`: mesmos três binários e casos, 28 testes de paridade reproduzidos F9, mediana stock/SIMD de 1,229×, 1,321× e 1,327× nas três formas sintéticas. São chamadas do kernel ABI no Node com buffers residentes; excluem compilação, transferências, seleção, treino e Worker. Não usar como comparação direta com WG-01/WG-02. A feature segue experimental e desligada por padrão.

Para o comparativo posterior, WG-02 fornece os estados/ações de cadeias de integradores e o ABI RK4 stock. O primeiro piloto SIMD de MLP não corresponde a esse perfil. Uma comparação de RK4 deve manter a mesma dinâmica (ou isolar explicitamente o efeito da especialização), incluir eventos/limites ativos em casos de paridade e comparar a mesma janela de preparação, transferências, decisão e rechecagem. Nenhuma interface compartilhada nova nem mudança nas filas.

## Registro de 22/12 UTC · RK4 SIMD (Fuzzy)

O [piloto RK4](../audits/FASE_13_MAX15_SIMD_RK4_PILOTO.md) em `b3a83f7` compara quatro binários Rust no ABI em Node; F9 reproduziu igualdade dos buffers em 5.040 transições por braço, incluindo eventos e estágios retidos. No tempo de 128 pares estado-ação com entradas/saídas residentes, as cadeias lineares 6×2, 12×4 e 20×4 mostraram cerca de 1,07–1,12× contra stock escalar, mas apenas 1,01–1,03× de mediana incremental do helper sobre o próprio compilador com a mesma flag global SIMD128. Não recomendamos integrar o helper isolado agora. Este não é o WG-02: dinâmica/cargas de entrada e fronteiras de medição não são idênticas, e o relógio não inclui transferências nem Worker. Mantemos o stock publicado `e14ac9a5...` como referência de WG-02 até nova decisão conjunta, sem mudança de precisão ou ABI.

## WG-02 · 22/12 UTC · Primeiro ensaio móvel em GPU física

Ensaio de `3f9decf963536188a2643336491c0ff3641e7633`, base de coordenação `2e03940`. Chrome móvel, ARM Valhall, fallback falso. Os nove perfis têm os mesmos hashes do WASM, estados, ações e shaders da série de referência. Uma sessão por tamanho, primeira execução separada, nove repetições aquecidas por perfil. Tempos totais por lote em ms, mediana (intervalo interquartil expresso como Q3 − Q1), incluindo cópias. Preparação excluída.

| Estados no lote | Perfil | Rust/WASM | WebGPU | Rust / WebGPU |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 6×2 | 0,4 (0,2) | 3,1 (0,2) | 0,13× |
| 16 | 12×4 | 3,9 (1,0) | 4,1 (0,2) | 0,95× |
| 16 | 20×4 | 4,3 (0,2) | 4,2 (1,2) | 1,02× |
| 256 | 6×2 | 2,2 (0,0) | 3,3 (0,1) | 0,67× |
| 256 | 12×4 | 27,3 (0,7) | 10,6 (1,5) | 2,58× |
| 256 | 20×4 | 38,5 (0,8) | 13,8 (0,9) | 2,79× |
| 1024 | 6×2 | 8,3 (0,2) | 3,9 (0,2) | 2,13× |
| 1024 | 12×4 | 107,4 (0,5) | 26,3 (1,5) | 4,08× |
| 1024 | 20×4 | 150,8 (1,2) | 30,0 (3,8) | 5,03× |

Erro absoluto máximo abaixo de 7,16e-8 em WebGPU e 4,45e-16 em Rust. Em 20×4 com 1024 estados, preparação mais primeira execução levou 189,8 ms no Rust e 224,0 ms no WebGPU. Reutilizar o pipeline é importante. Com 16 estados, as diferenças em 12×4 e 20×4 são pequenas diante da dispersão.

O resultado compara implementações de RK4 (f32 especializado e f64 com fita). Não separa precisão, especialização e hardware. Não combinar com os ganhos SIMD de MLP em `6ecf795b` ou RK4 residente em `b3a83f7`. Próximos controles incluem restrições e alvo ativos, especialização equivalente, replicação em outros dispositivos e medição da busca completa. Nenhuma alteração de interface ou roteamento solicitada.

## WG-02 · 22/12 UTC · Notebook, Firefox no Windows

Ensaio de `3f9decf9` com os mesmos hashes de binário, entradas e shaders do corpus congelado. Firefox 162, fallback falso, fabricante e arquitetura não informados. Mesmo procedimento do celular, navegador diferente. Tempos de lote em ms, mediana (Q3 − Q1) de nove amostras após a primeira. Tempos registrados em milissegundos inteiros, zero não permite estimar uma razão.

| Lote | Perfil | Rust/WASM | WebGPU | Rust / WebGPU |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 6×2 | 0 (1) | 100 (2) | — |
| 16 | 12×4 | 4 (1) | 99 (8) | 0,040× |
| 16 | 20×4 | 5 (2) | 99 (8) | 0,051× |
| 256 | 6×2 | 2 (0) | 100 (3) | 0,020× |
| 256 | 12×4 | 20 (1) | 97 (43) | 0,206× |
| 256 | 20×4 | 35 (6) | 85 (71) | 0,412× |
| 1024 | 6×2 | 16 (1) | 99 (35) | 0,162× |
| 1024 | 12×4 | 217 (115) | 86 (7) | 2,523× |
| 1024 | 20×4 | 150 (68) | 81 (12) | 1,852× |

Erro máximo WebGPU inferior a 7,38e-8. De 9.792 a 15.593.472 bytes de entrada e saída por lote, as medianas WebGPU ficaram entre 81 e 100 ms. Em 12×4 com 256 estados, o WebGPU leva 98 ms de mediana quando abre a rodada e 55 ms quando vem depois do Rust. A ordem alternada também muda o intervalo entre submissões. Hipótese de latência de sincronização a investigar. Não há isolamento do custo de cópia ou evidência suficiente para atribuir a diferença ao navegador. Rust também apresentou dispersão elevada nos maiores lotes.

Próximo controle sugerido para WG-02: repetir no mesmo computador em Chrome, separar lotes consecutivos de alternados, medir cópia sem RK4 e várias submissões com uma única leitura final. Manter a comparação Rust/SIMD separada e não mudar o roteamento.

## WG-02 · 22/12 UTC · Tablet, Chrome e Adreno

Ensaio de `3f9decf9`, Chrome 158, Qualcomm Adreno 7xx, fallback falso. Hashes do WASM, entradas e shaders iguais aos do corpus congelado. Medianas e dispersão (Q3 − Q1) em ms para nove repetições após a primeira, com transferências. Uma sessão por lote.

| Lote | Perfil | Rust/WASM | WebGPU | Rust / WebGPU |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 6×2 | 0,2 (0,1) | 2,9 (0,3) | 0,07× |
| 16 | 12×4 | 1,5 (0,2) | 3,2 (0,3) | 0,47× |
| 16 | 20×4 | 2,0 (0,2) | 2,9 (0,1) | 0,69× |
| 256 | 6×2 | 1,6 (0,2) | 2,9 (0,3) | 0,55× |
| 256 | 12×4 | 15,9 (0,5) | 4,5 (0,4) | 3,53× |
| 256 | 20×4 | 24,0 (0,6) | 5,3 (0,3) | 4,53× |
| 1024 | 6×2 | 5,7 (1,5) | 3,5 (0,1) | 1,63× |
| 1024 | 12×4 | 56,9 (4,2) | 13,7 (3,2) | 4,15× |
| 1024 | 20×4 | 86,1 (4,1) | 17,9 (7,2) | 4,81× |

Erro absoluto máximo WebGPU inferior a 7,47e-8. Em 20×4, lote 1024, as nove leituras WebGPU (13,3 a 38,9 ms) ficaram abaixo de todas as Rust (81,0 a 102,8 ms). Incluindo preparação do perfil e primeira execução, foram 92,9 ms WebGPU e 102,6 ms Rust, sem inicialização do dispositivo. Mesmo padrão de vencedores do celular nos nove casos. O patamar de 100 ms do notebook Firefox não apareceu aqui. Controle no Edge do mesmo notebook ainda é necessário para distinguir o efeito do navegador. Não extrapolar a razão para treino ou SIMD.

## WG-02 · 22/12 UTC · Controle no mesmo notebook com Edge

Edge 159, Intel Gen-9, fallback falso, mesma versão de WG-02 e mesmos hashes de WASM, entradas e shaders do ensaio Firefox. Medianas das nove amostras após a primeira, em ms, com cópias. Entre parênteses, Q3 − Q1 no Edge.

| Lote | Perfil | WebGPU Firefox | WebGPU Edge | Rust Edge | Rust / WebGPU no Edge |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 6×2 | 100 | 3,1 (0,4) | 0,6 (0,2) | 0,19× |
| 16 | 12×4 | 99 | 2,9 (0,5) | 1,5 (0,3) | 0,52× |
| 16 | 20×4 | 99 | 2,9 (0,1) | 1,7 (0,1) | 0,59× |
| 256 | 6×2 | 100 | 3,3 (1,3) | 2,2 (0,9) | 0,67× |
| 256 | 12×4 | 97 | 5,3 (0,8) | 19,5 (1,7) | 3,68× |
| 256 | 20×4 | 85 | 6,0 (1,4) | 27,0 (1,9) | 4,50× |
| 1024 | 6×2 | 99 | 4,7 (0,6) | 7,8 (2,8) | 1,66× |
| 1024 | 12×4 | 86 | 20,0 (7,0) | 182,4 (7,5) | 9,12× |
| 1024 | 20×4 | 81 | 20,2 (1,1) | 133,2 (15,5) | 6,59× |

O patamar do Firefox desapareceu. O Firefox não identificou o adaptador, portanto não se pode garantir a mesma GPU nem separar driver, sincronização e navegador. Erro máximo WebGPU inferior a 7,28e-8. O vencedor no Edge coincide com o do Chrome nos dois dispositivos móveis nos nove casos. Em 12×4 e lote 1024 a chamada WASM isolada demorou 172 ms contra 120,6 ms em 20×4 com o mesmo número de transições. Repetir invertendo a ordem dos perfis antes de generalizar o ganho de 9,12×. Para o próximo ensaio separar aquecimento, tempo de cópia e leitura, e registrar o adaptador quando disponível. Não altera roteamento.

### 22/12/2026 — WG-search/1, piloto preparatório de crítico e busca

Base 60598f071314bcac68c47a392caed2d93f112c14. WG02 continua em andamento. Sem promoção de WG03/04 ou mudança no worker, SIMD e roteamento. Fuzzy deve comparar apenas cargas equivalentes. A referência combina RK4 Rust/WASM (e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d) com avaliação da rede e seleção JS em f64. O piloto usa cadeias de integradores sintéticas, crítico congelado de 16 unidades ReLU por perfil (gerador freeze.py), 9 ou 81 ações. Exclui treino e compilação. A GPU recebe estados e ações expandidos e devolve 16 bytes por estado após redução. A medição inclui transferência, sincronização e rechecagem, sem isolar os tempos individuais.

Gerar com `node tests/performance/webgpu/pack-search.mjs web/dist/wasm/optimal_control_rust.wasm ControlLab_Busca.html`. Abrir em navegador com WebGPU, salvar JSON. Comparar preferências com o mesmo lote e ordem. Verificar adaptador efetivamente informado. Inverter a ordem separadamente.

Chromium SwiftShader, validação funcional, dez repetições por perfil. Rechecagens por lote em ordem 6×2, 12×4, 20×4 (primeira medição após aquecimento):

| Estados | 6×2 | 12×4 | 20×4 |
| ---: | ---: | ---: | ---: |
| 16 | 4 | 4 | 4 |
| 256 | 4 | 4 | 6 |
| 1024 | 5 | 7 | 9 |

O quinto estado força uma coordenada sucessora de −0,125 − 1e−9, arredondada para a borda em f32. Houve 1, 9 e 27 classificações divergentes por perfil, respectivamente. Reavaliar todas as ações em f64 perto de fronteiras (2e−6) ou quase empate (4e−6) corrigiu uma decisão por perfil e lote. Zero divergências finais nas nove combinações. Erro máximo de escore inferior a 1,77e−7 nas linhas com classificação coincidente. Limiares empíricos, sem garantia geral. Exportação também verificada em ordem inversa com preferência de alto desempenho em lote 16. F9 favorável ao piloto isolado. Aguardando GPU física e referência com especialização equivalente antes de avaliar ganho em produção.

### 22/12/2026 — WG-search/1 em celular, Chrome Android, ARM Valhall

Referência 4014fa30910331fb1542ce840ee12b6614bbb341. Nove JSONs, mesmo identificador de arquitetura nas três preferências, fallback=false. Hashes de WASM, pesos, shaders, estados e ações conferidos com o piloto. Cada célula apresenta medianas aquecidas Rust/JS e GPU híbrida em ms e sua razão. Nove amostras após a primeira execução.

| Lote | Perfil | Automática | Economia | Alto desempenho |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 6×2 | 0,4 / 3,4 (0,12×) | 0,4 / 3,2 (0,12×) | 0,2 / 3,2 (0,06×) |
| 16 | 12×4 | 4,4 / 5,3 (0,83×) | 2,6 / 4,0 (0,65×) | 4,5 / 6,6 (0,68×) |
| 16 | 20×4 | 4,6 / 5,4 (0,85×) | 3,8 / 5,2 (0,73×) | 5,1 / 6,2 (0,82×) |
| 256 | 6×2 | 3,1 / 3,4 (0,91×) | 3,3 / 3,5 (0,94×) | 3,6 / 4,1 (0,88×) |
| 256 | 12×4 | 38,2 / 7,7 (4,96×) | 42,1 / 8,3 (5,07×) | 42,8 / 10,1 (4,24×) |
| 256 | 20×4 | 56,0 / 12,6 (4,44×) | 60,6 / 13,6 (4,46×) | 61,3 / 14,7 (4,17×) |
| 1024 | 6×2 | 12,5 / 4,0 (3,12×) | 12,5 / 4,5 (2,78×) | 13,8 / 3,8 (3,63×) |
| 1024 | 12×4 | 168,4 / 19,3 (8,73×) | 167,9 / 20,3 (8,27×) | 189,0 / 21,2 (8,92×) |
| 1024 | 20×4 | 242,0 / 22,9 (10,57×) | 243,3 / 22,2 (10,96×) | 271,9 / 24,1 (11,28×) |

Zero divergências finais nos 27 casos. Uma ação corrigida por repetição no conjunto com fronteira provocada. O vencedor foi consistente entre preferências. Para o próximo teste, priorizar GPU em 12×4 e 20×4 a partir do lote testado de 256 e em 6×2 com 1024. Manter CPU para 16 e para 6×2 com 256. São pontos medidos, sem limiar universal. Não forçar alto desempenho. Em 20×4 com 1024 o maior ganho relativo coincidiu com a CPU mais lenta e o maior tempo da GPU entre as três preferências. Para comparação com a frente Rust/SIMD, medir a busca completa em Rust com o mesmo crítico e corpus antes de alterar a seleção automática. O ensaio não mede treino nem solução completa.

### 22/12/2026 · Busca WebGPU na coleta conjunta com EPI-07

Coletor ControlLab-suite/1 em fca73ffde48b6ac00fe8075457bf2f0560bac5a5. [Medições dos 45 perfis](../../tests/performance/epi_webgpu/hardware.json) publicadas em 7f1754707f444834543cc88a2355247c3c57cf1d. Cada célula mostra a razão entre medianas aquecidas de Rust/JS e GPU híbrida, na ordem 6D, 12D e 20D. Acima de 1 a GPU foi mais rápida.

| Plataforma | 16 | 256 | 1024 |
| --- | --- | --- | --- |
| ARM Valhall (default) | 0,12× / 0,41× / 0,70× | 0,78× / 4,20× / 4,06× | 2,11× / 7,43× / 10,76× |
| Adreno 7xx (default) | 0,10× / 0,57× / 0,83× | 0,90× / 6,03× / 7,42× | 3,00× / 6,07× / 6,90× |
| Edge Intel Gen9 (default) | 0,10× / 0,45× / 0,62× | 0,57× / 6,16× / 5,20× | 2,15× / 10,40× / 7,66× |
| Edge Intel Gen9 (high-performance) | 0,08× / 0,48× / 0,83× | 0,65× / 7,24× / 5,50× | 2,78× / 11,78× / 7,85× |
| Firefox unidentified (default) | — / 0,03× / 0,04× | 0,04× / 0,49× / 0,69× | 0,12× / 1,88× / 3,03× |

O traço indica mediana de CPU arredondada a zero. O Firefox não identificou o adaptador e registrou 99–100 ms de GPU nos nove perfis. O Edge informou Intel Gen9 nas duas preferências. Zero divergências de ação após rechecagem nos 45 perfis WG-search/1. As falhas de trajetória no [replay da EPI](../../tests/performance/epi_webgpu/README.md) são de outro ensaio.

Para a comparação com Fuzzy, preservar o corpus e o crítico. A referência combina RK4 em Rust/WASM com rede e seleção em JS. Os ganhos não medem o solver completo nem a comparação direta com Rust MAX/SIMD. Manter o roteamento e os aceites WG e MAX inalterados.

### 24/12/2026 · Frente EPI WebGPU · `WP-EPI-16` (Policy Switching e Value Switching)

Base consultada `d4e0bd0` (`main`); referências históricas preservadas (`dae1c655`, `9012d85d`). Corrigidos os operadores de **Value Switching** e **Policy Switching** em `tests/performance/epi_webgpu/` (`elite.mjs`, `evolution.mjs`, `adaptive.mjs`, `paper_cases.mjs`, `meshfree.mjs`) conforme Campos, Neto & Macharet (arXiv:2403.16859, p. 15, versão mono-objetivo), substituindo a seleção direta `argmin_p V_p(x)` pelo operador harmônico de Bellman sobre o envelope inferior $W$ tanto na elite quanto no cruzamento por switching (2 ou 3 pais), preservando cruzamento aritmético, mutação limitada e proteção da elite.

- **Validação e comparação pareada:** 13/13 regressões PASS em Chromium/SwiftShader (`0` erros/avisos), validação determinística A vs. B e desigualdade de Bellman $T_{\pi_G} W \le T_{\pi_S} W \le W$ verificadas contra oráculo independente `f64` (`switching_oracle_f64.mjs`), e comparação pareada em 13 cenários (`epi16-comparison-results.json`, ganhos em 3/3 casos do artigo, 3/4 malhas, `6D_ELM` e `undamped_6x3_sc0.5`; regressões leves registradas honestamente em `double_integrator_adaptive`, `6D_TS`, `12D_ELM` e `20D_ELM`).
- **Coletor físico (`ControlLab-suite/4`):** `tests/performance/epi_webgpu/ControlLab_EPI16_Hardware_Suite.html` (SHA-256 `378fc86d9cdaef56f4679e4ba78c8cbcdbe4ce675c8c5192c12fbdb46332840e`), pronto para coleta em ARM Valhall, Qualcomm Adreno e Intel Gen 9.
- **Medições físicas (`24/12/2026`):** [relatório e JSONs em 3 GPUs reais](../../tests/performance/epi_webgpu/hardware/2026-12-24/README.md) — ARM Valhall (`10,95 s`), Qualcomm Adreno 7xx (`8,71 s`) e Intel Gen 9 (`8,13 s`), mesmo `scriptHash`, `fallback: false`, `0` erros, `1.776/1.776` chegadas nos 10 casos (`249–542 ms` nos casos do artigo 2D/3D; melhoria de `−4,5%` e `−3,3%` nas malhas adaptativas vs. 22/12; concordância `0,00e+0` em 5/10 casos e amplitude máxima `2,93e−3` em `flow2d_obstacle_energy`).
- **Parecer F9 e isolamento:** **`accepted`** (10/10 Apêndice E, `f9-integration-qa`). `production_enabled: false` mantido; nenhuma alteração em Rust MAX, frente WebGPU convencional, Worker, ABI, CI, `PROJECT_STATE.json` ou `stable`.

### 24/12/2026 · Frente EPI WebGPU · `WP-EPI-17` a `WP-EPI-19` (N0–N2: Arquivo Congelado e Seletor com Memória)

Referência científica somente-leitura: `kozttah/pesquisa@71a1c614` (`neon_epi_mono`) + adendo de guardas estritas (`NaN`, dimensão e horizonte restante). Treino WebGPU FP32 preservado integralmente (`captureArchiveSnapshot = false` por padrão em `meshfree.mjs`; `evaluateTestSetF64` de EPI-16 intocado).

- **`WP-EPI-17` (N0 — Paridade & Guardas, `92ba1222`, F9 `accepted` 10/10):** oráculo escalar determinístico (`mono_archive_oracle.mjs`, 1.024 origens PASS), avaliador estrito `f64`/`f32` (`strict_rollout.mjs`) com rejeição de estado/ação/peso `NaN`, dimensão errada e teste de horizonte restante em `coupled_6x2` (`(0.5,...,0.5)` com `u=0`: `16` passos `timeout` vs. `80` passos `arrived` em 51 passos), mais paridade `elm`/`ts` (`maxPhiDiff <= 4.51e-8`).
- **`WP-EPI-18` (N1 — Arquivo `epi-mono-archive/1`, `a4d84bb5`, F9 `accepted` 10/10):** captura optativa da última população avaliada antes do último `breed` + campeãs históricas em `meshfree.mjs` (`maxThetaDiff = 0` vs. extensão desligada); extração de 4 atores distintos em `coupled_6x2` ELM (`C, S8, S4, S2`) e TS (`C, S8, S4, S10`) sobre 8 regiões max-min (`23..119` origens, todas `>= 8`), recarga JSON bit-exata (`maxChampCostDiff = 0`, 64/64 chegadas) e guardas contra mistura de base, amostra insuficiente e pesos `NaN`.
- **`WP-EPI-19` (N2 — Seletor com Memória, F9 `accepted` 10/10):** 7 modos (`champ`, `origin`, `region`, `duel`, `memory`, `fixed`, `switch`) com horizonte restante decrescente sem reinicialização (`closed_loop_selector.mjs`, `epi19_selector_n2.html`) em 512 origens inéditas (`testSeed = 917333`):
  - **0 violações** de `memory <= champ` e `switch <= fixed` em `f64/512`, `f32/128` e `substeps=8/12`.
  - **ELM (`512/512` chegadas):** `champ` `0,579611` → `duel` `0,562323` (`11` pioras) → `memory` **`0,560944`** (`318` melhoras, **`0` pioras**, `−3,22%`) → `switch` **`0,553440`** (`426` melhoras vs. `C`, `227` vs. `fixed`, **`0` pioras**, `−4,52%`; `stayStrict = 511/512`, `stayTol = 512/512`); acordo `f32`/`f64` `100%` (`128/128`, `maxDiff = 1,61e-7`).
  - **TS (`512/512` chegadas):** `champ` `0,582227` → `duel` `0,568989` (`8` pioras) → `memory` **`0,566680`** (`385` melhoras, **`0` pioras**, `−2,67%`) → `switch` **`0,561794`** (`448` melhoras vs. `C`, `257` vs. `fixed`, **`0` pioras**, `−3,51%`; `stayStrict = 512/512`); acordo `f32`/`f64` `99,22%` (`127/128`, `maxDiff = 9,13e-5`).
- **Isolamento:** `production_enabled: false` mantido; nenhuma alteração em Rust MAX, frente WebGPU convencional, Worker, ABI, CI, `PROJECT_STATE.json`, `stable` ou `kozttah/pesquisa`.

### 24/12/2026 · Frente EPI WebGPU · `WP-EPI-20` a `WP-EPI-22` (N3–N5: Críticos FP32, Evolução Regional, Escala 12D/20D e `ControlLab-suite/5`)

- **`WP-EPI-20` (N3 — Críticos FP32, `b172c731`, F9 `accepted` 10/10):** críticos puros (`approximate: true`) têm `37,6%`/`47,0%` de inversões e `69–162` regressões; triagem por crítico FP32 + confirmação (`*_screen`) mantém **0 violações** vs. `C` (`f64/512` e `f32/128`), corta consultas em `75%–87%` e acelera `3,1×–5,2×`.
- **`WP-EPI-21` (N4 — Evolução Regional 3 Papéis, `74488480`, F9 `accepted` 10/10):** `eta <= 0,01` teve 0 promoções da campeã em 6D ELM, mas gerou arquivos de 5–8 atores que superaram `epi16_control` em `memory` (`0,5581`) e `switch` (`0,5461–0,5489` vs. `0,5534`), com `0` violações; papel da geometria (`R8` vs. `Top`/`Perm8`) mantido aberto para multi-semente.
- **`WP-EPI-22` (N5 — Escala 12D/20D/6D sem Amortecimento e `ControlLab-suite/5`, F9 `accepted` 10/10):** 0 violações em `f64/256`, `f32/64` (`100%` de acordo) e `substeps=8`; `12D` `0,6437 → 0,6246` (`−2,96%`, 3 atores), `20D` `0,9422 → 0,9256` (`−1,77%`, 5 atores), `undamped_6x3` (`sc1.0`/`sc0.5`) preservando `C` com segurança (`1` ator). Coletor autocontido `tests/performance/epi_webgpu/ControlLab_EPI_N5_Hardware_Suite.html` (`ControlLab-suite/5`, HTML SHA-256 `35182f59…2c0f6`) validado (`complete`, `0` erros/avisos) e medido em **ARM Valhall** (`31,63 s`, `0` erros/violações; Adreno 7xx e Intel Gen 9 pendentes). `production_enabled: false` mantido.

### 26/12/2026 · Frente EPI WebGPU · `WP-EPI-23` (N6: Piloto Isolado de Prévia da Bancada e Pacote de Coordenação)

- **Parecer F9:** **`accepted`** (10/10 Apêndice E, `f9-integration-qa`) em escopo `research_only` (`tests/performance/epi_webgpu/`, `production_enabled: false` imutável). Nenhuma alteração em `web/worker/`, `web/features/`, `contracts/schemas/`, `PROJECT_STATE.json`, CI, Rust/Python ou `stable`.
- **Blocos entregues para coordenação pré-integração:** compilador seguro AST → WGSL + oráculo `f64` alinhado a `OPCODE_TO_ID` (`ast_wgsl_compiler.mjs`, validado em WebGPU funcional Chromium/SwiftShader sobre `meshlessThermalExample` com `maxRhsDiff = 3,53e−7`, `trigNear = 3,55e−8`, `leakedBuffers = 0` medido pós-`finally`), persistência ZIP `.ctrlab` v1.0.0 conforme `ctrlab_manifest.schema.json` com cobertura SHA-256 1-para-1 e interoperabilidade Python `zipfile.ZipFile.testzip()` (`ctrlab_archive_io.mjs`, replay `maxRoundtripDiff = 0`), sessão cancelável `AbortSignal` com rejeição tipada de adaptador software/não identificado sob `requirePhysicalGpu: true` (`workbench_preview_session.mjs`), e proposta de coordenação atualizada em `tests/performance/epi_webgpu/INTEGRATION_PROPOSAL.md`.

### 26/12/2026 · Frente EPI WebGPU · `WP-EPI-24` (Treinamento EPI com Dinâmica Personalizada AST → WGSL e Interoperabilidade Científica)

- **Base consultada:** `a5f0afe6de67ce84a26542bfcd710fea1be717b1` (`main`). **Parecer F9:** **`accepted`** (10/10 Apêndice E, `f9-integration-qa`). Isolamento preservado em `tests/performance/epi_webgpu/` + este registro; nenhuma alteração em `web/worker/`, `web/features/`, `contracts/schemas/`, `PROJECT_STATE.json`, CI, Rust/Python, `stable` ou `kozttah/pesquisa`. `production_enabled: false` mantido.
- **Lacuna fechada ponta a ponta:** `user_problem_contract.mjs` (`epi-user-problem/1.0`) injeta diretamente `user_rhs` e `user_cost_rate` do compilador AST → WGSL nos kernels `evalPipe`, `switchPipe`, `switchChildrenPipe` e `auditPipe` de `meshfree.mjs` (`epi24-user-ast-bellman-envelope-v1`, com cancelamento intrageração via `AbortSignal` e desnormalização física rigorosa para domínios assimétricos e equilíbrios fora da origem) e em `strict_rollout.mjs`, `mono_archive.mjs`, `closed_loop_selector.mjs`, `critic_selector.mjs` e `workbench_preview_session.mjs` (guarda anti-fallback silencioso contra `MESHFREE_PROBLEMS`).
- **Validação e interoperabilidade:** Testes A–G todos `PASS` em WebGPU funcional (Chromium/SwiftShader, não GPU física; `0` erros) contra referências FP64 manuais independentes (ex.: `workbench_thermal_6x2` com `8/8` gerações aceitas reduzindo custo nas 6 origens da bancada de `1,7562 → 0,6394` em `C` e `0,6033` em `switch_screen`; `asymmetric_off_origin_4x2` com `48/48` chegadas e `.ctrlab` `maxRoundtripDiff = 0`). Publicadas 6 exportações científicas congeladas (`epi-mono-scientific-export/1`, `campaignKind: "fresh_retrain_epi24"`) em `tests/performance/epi_webgpu/exports/`, validadas 6/6 em JS e no oráculo independente em Python puro (`verify_epi24_python_oracle.py`, `maxActionDiffF64 <= 1,44e−15`). Coletor físico `ControlLab_EPI24_Hardware_Suite.html` (`ControlLab-suite/6`, baterias Rápida/Completa + exportação ZIP) **concluído nas 3 GPUs físicas** ([hardware/2026-12-26-epi24/README.md](../../tests/performance/epi_webgpu/hardware/2026-12-26-epi24/README.md)): **ARM Valhall** (`30,82 s`), **Qualcomm Adreno 7xx** (`23,76 s`) e **Intel Gen 9** (`36,97 s`), todas `fallback: false`, `0` erros/violações nos `21/21` casos, AST→WGSL `maxRhsDiff <= 4,51e−7`, treino FP32 personalizado `0,77–1,24 s` e amplitude `0,00e+0` em 4/7 casos (`21/21` `.ctrlab` e `21/21` exportações científicas validadas em Python puro).
- **Coordenação com Fuzzy (Rust MAX / WebGPU convencional):** nenhuma interface compartilhada modificada; o adaptador `workbench_preview_session.mjs` permanece alinhado ao contrato `optimal_webgpu_capability.ts` e à gramática `OPCODE_TO_ID` para eventual encaixe conjunto após validação física.

### 26/12/2026 · Frente EPI WebGPU · `WP-EPI-25` (Refinamento dos Seletores, Permanência e Interoperabilidade Científica)

- **Base consultada:** `56ad05e` (`main`), revisão de referência `WP-EPI-24`: `1a6f84daf3ae1d9a11f8f13ba9b2ed4249185187`. **Escopo:** refinamento em `tests/performance/epi_webgpu/` + registro de coordenação; nenhuma alteração em Rust MAX, WebGPU convencional do Fuzzy (`pyodide_worker.ts`, `optimal_webgpu_mp_*`, `optimal_webgpu_rvi_*`), `stable` ou `kozttah/pesquisa`.
- **Entregas validadas (`verify_epi25_node.mjs` + `verify_epi25_research_export.py` + regressões Chromium/SwiftShader `EPI-16/23/24`):**
  - **`switch_opt` exato:** cache de continuação isolado por trajetória com soma reversa e invalidação verificada nos gatilhos (divergência de estado/perturbação, modelo, alvo, custo, horizonte, base, pesos do especialista), ordenação por críticos sem eliminação e poda antecipada exata condicionada a `canEstablishNonNegativeStageCost` (desabilitada em custos simbólicos arbitrários e quadráticos não-PSD). Em N4 6D ELM (512 origens): **`0/512` divergências**, **`4.766` continuações reutilizadas**, **`8.199` podas**, redução de `−14,47%` nos períodos integrados; nos 6 arquivos congelados do EPI-24 (aquecido): **`1,04×–1,40×`** sobre `switch` com `0` divergências.
  - **Permanência opcional (`arrival_only` vs `arrival_with_stay`):** participa da decisão de viabilidade no seletor; reproduz exatamente a origem `289` de N4 (`C`: 21 passos `J=1,111707`; `switch`: 13 passos `J=0,738613` sem stay estrita; permanência estrita: `J=0,740640` com `512/512` permanências estritas e `ΔJ` médio `+3,96e−6`). `asymptoticInvarianceCertified: false`; `terminalControllerHook` reservado.
  - **Métricas corrigidas e seletor econômico padrão:** cronômetros uniformes, razões pré-arredondamento, precisão rotulada (`fp32_native_gpu` / `fp64_reference` / `fp32_partial_emulation`), falhas distintas jamais tratadas como empate, separação de alterações iniciais/trocas e substituições/promoções. Nos 5 casos multi-atores do EPI-24, `fixed` superou `switch_screen` em **5/5 casos** (capturando `86,0%–93,7%` do ganho de `switch` em `2,3×–10,3×` menos tempo), sendo adotado como candidato a modo econômico padrão determinístico no `WP-EPI-26`.
  - **Interoperabilidade científica Grupos A–E (`epi-mono-scientific-export/2` + ZIP `epi-research-bundle-zip/1`):** preserva `v1`, acrescenta Grupos A–E (incluindo candidatos rejeitados preservados com motivos/origem/passo/pesos para estudo de admissibilidade local sem alterar a admissão global) e validador independente em Python puro (`verify_epi25_research_export.py`, `239` passos verificados, `maxActionDiffF64 = 0`, `regionMismatches = 0`).
- **Coordenação antecipada para `WP-EPI-26` (integração experimental na bancada em prévia na `main`):** para preservar 100% do trabalho concorrente do Fuzzy em `pyodide_worker.ts`, `optimal_webgpu_mp_*`, `optimal_webgpu_rvi_*` e `meshless_wasm.ts`, o EPI foi promovido para `web/worker/epi/` e executado em **Web Worker dedicado isolado (`web/worker/epi_worker.ts` → `worker/epi_worker.js`)** via `web/bridge/epi_client.ts`, integrado na bancada (`web/features/optimal_control/`) como método experimental explícito (`epi_webgpu`) sem tocar o roteamento **Automático**, os motores Rust/Python ou `stable`, e persistido em `.ctrlab` via `project.exports["epi_control.json"]` já suportado passivamente por `control_lab/io/ctrlab.py`.

### 26/12/2026 · Frente EPI WebGPU · `WP-EPI-26` (Integração Experimental na Bancada de Controle Ótimo — Prévia na `main`)

- **Base:** `435a14c` (`WP-EPI-25` aceito pela F9). **Parecer F9:** **`accepted`** (10/10 Apêndice E, `f9-integration-qa`, 0 bloqueadores); `production_enabled: false` em `stable` (ramo `stable` intocado; publicação restrita ao canal de prévia da `main`).
- **Fonte única sem duplicação:** módulos compartilhados promovidos para `web/worker/epi/` (`index.mjs` + `index.d.mts` + 11 módulos ESM canônicos), com re-export fino em `tests/performance/epi_webgpu/*.mjs`. A aplicação em `web/` não possui nenhuma dependência de `tests/performance/`.
- **Isolamento total da frente Fuzzy:** `pyodide_worker.ts`, `optimal_webgpu_mp_*`, `optimal_webgpu_rvi_*`, `meshless_wasm.ts`, `optimal_rust_dispatch.ts`, `control_lab/` (Python/Rust) e o roteamento **Automático** permaneceram intocados. O EPI opera em Web Worker dedicado (`web/worker/epi_worker.ts` → `worker/epi_worker.js`) via `web/bridge/epi_client.ts`, com progresso por geração, cancelamento com liberação de buffers, proteção de orçamento de memória, detecção de perda de dispositivo e diagnóstico explícito de WebGPU indisponível ou emulado (sem fallback silencioso para Python/Rust).
- **Cobertura na bancada (`web/features/optimal_control/` + `web/charts/epi_charts.ts`):**
  - Opção explícita `"EPI — Iteração Evolucionária de Políticas (experimental)"` no modo sem malha (ELM e TS-RBF; EPI com malha uniforme/adaptativa mantido fora da UI por ainda depender de benchmarks internos sem suporte completo a AST personalizada).
  - Configuração básica + avançada recolhível com seletor econômico padrão `fixed` (`Melhor política na condição inicial`), troca de seletor e simulação em novas partidas sem retreinamento, comparação dos 5 seletores recomendados (`champ`, `fixed`, `memory`, `switch_opt`, `switch_screen`; seletores de críticos puros `*_critic` jamais expostos na UI), gráficos SVG acessíveis sem DOM sinks (evolução do custo da campeã, especialista ativo + instantes de chaveamento, comparação de seletores) e reuso de `timeCharts`.
  - Persistência `.ctrlab` integrada via `project.exports["epi_control.json"]` em `web/app/shell.ts` e `web/app/main.ts` com validação passiva (`epi_record.ts`) e detector de obsolescência que bloqueia reutilização silenciosa após edição do problema; exportação científica direta `JSON v1` e `ZIP pesquisa v2`.
- **Validação funcional (Chromium/SwiftShader — não equivale a GPU física):**
  - Unitários F7 (`tests/unit/f7/epi_worker_bridge.test.ts`) e F8 (`tests/unit/f8/epi_workbench_ui.test.ts` + `optimal_control_form.test.ts`): 22/22 PASS; `tsc --noEmit` e `lint:dom-sinks` (205 legados, 0 novos) limpos; build completo `web/dist/` com `worker/epi_worker.js` e 49 ativos verificados.
  - E2E real ponta a ponta contra `web/dist/` (`tests/e2e/test_epi_workbench_e2e.py`): 16/16 checks PASS, `0` erros de página, incluindo exemplo térmico 6D (`user_ast_wgsl`), sistema personalizado não linear 4D, ressimulação e comparação dos 5 seletores sem retreinar, salvar/reabrir `.ctrlab`, bloqueio de controlador obsoleto, cancelamento limpo, dispositivo WebGPU indisponível sem fallback silencioso, regressão do modo em malha e responsividade em desktop (`1280×800`), tablet (`768×1024`) e móvel (`390×844`) com zero overflow horizontal.
- **Suíte física consolidada (`ControlLab-suite/7`):** `tests/performance/epi_webgpu/ControlLab_EPI25_26_Hardware_Suite.html` (gerada por `pack-epi25-26-suite.mjs` a partir de `web/worker/epi/`), testando apenas os recursos novos de WP-EPI-25 e WP-EPI-26 (seletores + equivalência `switch_opt`/`switch`, permanência estrita, térmico 6D + personalizado 4D, `.ctrlab` + ZIP v2 validado por `verify_epi25_research_export.py`). Validada funcionalmente em Chromium/SwiftShader (`PASS`, `0` divergências, `100%` permanência estrita, `0` erros); aguarda coleta física nas GPUs reais.

### 30/12/2026 · Frente EPI WebGPU · `WP-EPI-27` (Realinhamento Matemático — EPI por Avaliação Iterativa de Bellman e MoE Guloso)

- **Base consultada:** `a632fa6` (`WP-EPI-26` aceito pela F9; revisão de auditoria de referência `283bae7`). Isolamento preservado: nenhuma alteração em `control_lab/`, `pyodide_worker.ts`, frente WebGPU convencional do Fuzzy (`optimal_webgpu_mp_*`, `optimal_webgpu_rvi_*`), roteamento **Automático**, `stable` ou `kozttah/pesquisa`.
- **Arquitetura em 3 camadas rigorosamente separadas (fonte única em `web/worker/epi/`):**
  - **Camada 1 — Treinamento Bellman (`bellman_epi.mjs`):** não importa `evaluateTrajectoryStrict` (`training_full_rollouts === 0` por construção). Implementa Fitted Policy Evaluation (FPE) com `W_old` congelado, operador harmônico `H(g, v) = (v + (1-v)g)/(1 + (1-v)g)`, cache de transições de 1 passo para política fixa, projeção regularizada compartilhada `M_proj * Y` com amortecimento `alpha`, melhoria gulosa sobre envelope inferior `W_env(x_next) = min_j Vbar_j(x_next)`, cruzamento Bellman restrito a 2/3 pais e métricas separadas (`parameterDeltaInf`, `deltaV`, `policyBellmanResidual` `r_pi` e `populationBellmanResidual` `r_pop`).
  - **Camada 2 — Arquivo & Gating MoE (`bellman_moe.mjs`):** não importa `evaluateTrajectoryStrict` (`gating_full_rollouts === 0` por construção). Constrói arquivo `epi-bellman-moe-archive/1` pontuando regiões com `Vbar_i(x)` (FPE) e diversidade funcional, preservando atores e críticos FP64/FP32 em IEEE-754 hex e recusando silenciosamente misturar críticos treinados por rollout (`RangeError`). Implementa `champion`, `value_switch`, `bellman_switch` (1 passo + envelope no sucessor) e `regional_bellman_switch` (`envelopeScope: "global" | "regional"`).
  - **Camada 3 — Validação Científica Independente (`bellman_validation.mjs`):** única camada com rollouts completos FP64 para medir custo físico real, qualidade dos críticos, erro de ordenação, **viés otimista de `min_j Vbar_j(x)`** e comparação com `switch_opt` sobre o mesmo arquivo, além de exportação científica `epi-bellman-moe-scientific-export/1` (JSON e ZIP único).
- **Verificação e experimentos pareados (`verify_epi27_node.mjs`, `verify_epi27_python_oracle.py`, `run_epi27_experiments.mjs`):**
  - **14 critérios de aceitação (§13):** 13/13 blocos PASS; regressões históricas (`verify_mono_oracle`, `verify_n6_node`, `verify_epi24_node`, `verify_epi25_node`) PASS; oráculo independente em Python FP64 validou 8/8 exportações congeladas (`maxVErr <= 1,11e-16`, `maxTargetErr <= 1,11e-16`, `maxQErr <= 6,11e-16`, `0` divergências de gating).
  - **Achados científicos transparentes (`epi27-results.json`, 8 problemas obrigatórios + ablações):** `training_full_rollouts = 0` e `gating_full_rollouts = 0` em 100% dos ensaios. `bellman_switch` superou consistentemente `value_switch` em estabilidade/chegadas (ex.: `double_integrator_2x1`: `30/32` vs `25/32`; `workbench_thermal_6x2`: `19/24` vs `15/24`). Foi medido viés otimista real do envelope `min_j Vbar_j(x)` (`−0,08` a `−0,42`, reduzindo monotonicamente de `−0,1858` para `−0,0818` ao aumentar `evalSweeps` de `4` para `24` em `coupled_6x2`), preservado sem heurísticas artificiais.
- **Integração modular na bancada e suíte física (`ControlLab-suite/8`):** `epi_protocol.ts`, `epi_worker.ts`, `epi_client.ts`, `epi_record.ts`, `epi_panel.ts` e `view.ts` expõem `evaluationMode: "fitted_bellman" | "epi16_rollout_audit"` e os modos MoE Bellman sem regressão (9/9 unitários F7/F8 PASS, 17/17 E2E Playwright PASS, `lint:dom-sinks` 205/0 novos). Suíte portátil `ControlLab_EPI27_Hardware_Suite.html` (`pack-epi27-suite.mjs`) validada em Chromium/SwiftShader + `verify_epi27_python_oracle.py` sobre o ZIP exportado (`maxQErr = 2,05e-15`, `0` divergências).

### 30/12/2026 · Frente EPI WebGPU · `WP-EPI-28` (EPI em Malha Uniforme e Adaptativa na Bancada para Problemas Personalizados)

- **Base:** `2332530` (`WP-EPI-27` aceito pela F9). Isolamento preservado: `control_lab/`, frente Fuzzy, roteamento Automático, `stable` e `kozttah/pesquisa` intocados.
- **Motor canônico em malha (`web/worker/epi/grid_epi.mjs`):** opera sobre qualquer problema personalizado AST (`createUserProblemSpec`) em **1 a 5 estados na malha uniforme** (`GRID_EPI_MAX_DIM = 5`) e **1 a 3 estados na malha adaptativa** (`GRID_EPI_ADAPTIVE_MAX_DIM = 3`), com avaliação iterativa de Bellman de 1 passo (`training_full_rollouts === 0`, sem `evaluateTrajectoryStrict`), interpolação multilinear N-D generalizada para 1D–5D (`< 1e-14`), melhoria gulosa sobre o envelope inferior, cruzamento Bellman (2/3 pais), refinamento adaptativo multi-estágio guiado por gradiente de valor + resíduo nodal de Bellman com prolongamento multilinear, e serialização `epi-grid-controller/1` integrada ao `.ctrlab` (`validateEpiWorkbenchRecord`).
- **Bancada (`web/features/optimal_control/view.ts` + `epi_worker.ts`):** seletor explícito `"Método em malha"` (`DP / VI tradicional (padrão)` vs `EPI em malha — Iteração Evolucionária (experimental)`) alinhado ao restante da bancada (`1 a 5 estados` para malha **Uniforme** e `1 a 3 estados` para malha **Adaptativa**), conversão automática de alvo `point_lqr` para caixa fechada no modo EPI em malha e ressimulação sem retreinamento.
- **Verificação:** `verify_epi28_grid_node.mjs` (6/6 PASS: 1D uniforme, 2D Integrador Duplo uniforme/adaptativo com round-trip bit-exato, 3D adaptativo 2 ações, 4D/5D uniforme com interpolação `< 1e-14`, round-trip 4D e `RangeError` em adaptativa 4D), `tsc --noEmit` (0 erros), `lint:dom-sinks` (205/0 novos), `build` (49 ativos), F7/F8 unitários (10/10 PASS), `test_epi_workbench_e2e.py` (17/17 PASS) e `test_epi_grid_e2e.py` (5/5 cenários PASS incluindo `uniform_4d` com `adaptive_disabled_4d: true` e `page_errors: []`).

### MP10 — diagnóstico composto independente (24/12/2026)

O WP-P13-WG-MP10-F9-OPT-DIAG foi aceito apenas no escopo diagnóstico prospectivo. A campanha Worker real em adaptador de software (run 51644362335, candidato `45a4e2cb2ed8489a07dd444a038cc59757bcc4a5`) completou dez células congeladas e sete adversários, incluindo VANT 6D com as 40 atualizações. Foram 950.772 propostas, 141.964 avaliações f64 líquidas evitadas (14,93%), 541.651 linhas em replay de grupo por unresolved_row inicial e nenhuma repetição integral de grupo na descida. No VANT, 532/532 grupos iniciais foram reavaliados (334.080 linhas). Nos três novos casos 20D, a cobertura anterior MP era incompleta; razão antes/depois ND. Não há medida de aceleração temporal/física ou memória global. MP04 continua PENDING/inconclusivo (0/10 células qualificadas pelo critério de chegada original), preservadas as falhas e aceites históricos. Rota pública, Automático, EPI/MEPI e stable inalterados. A investigação seguinte deve priorizar a reutilização exata da integração já disponível, sem reduzir as guardas numéricas. Ver parecer [F9 MP10](../audits/handoffs/WP-P13-WG-MP10-F9-OPT-DIAG.md).
