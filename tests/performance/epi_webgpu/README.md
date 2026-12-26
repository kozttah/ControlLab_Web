# EPI mono-objetivo em WebGPU

**Frente reaberta em 22/12/2026 para EPI-11 a EPI-15.** Consulte o [plano e os critérios de aceite](REABERTURA_EPI_11_15.md) e siga a [fila atual](study.json). O encerramento do EPI-10 vale para o primeiro ciclo. A integração continua pendente.

Estudo independente iniciado em 22/12/2026 a partir de 5074f0caa45572e1e501f9745cee93f17014bc26. A fila local em [study.json](study.json) é a referência de progresso. Não habilita produção.

| Frente paralela | Responsabilidade | Registro |
| --- | --- | --- |
| Fuzzy | Rust/WASM, SIMD, GN, worker, roteamento | PROJECT_STATE.json e MAX |
| WebGPU de busca | RK4, crítico, VI/GPI e comparações | tests/performance/webgpu/study.json |
| EPI | População e comutação de políticas em FP32 | tests/performance/epi_webgpu/study.json |

Não há dependência de execução entre as filas. Aqui se escreve exclusivamente em tests/performance/epi_webgpu/. Os demais caminhos, inclusive o documento de coordenação após o anúncio inicial, são somente leitura. Não adicionar dependência dinâmica dos outros pilotos. Para compartilhar interfaces, documentar proposta local com SHA e impacto, aguardar coordenação antes de integrar. Sem alteração de produção, CI, stable ou fila global.

## Prompt para outro agente

> No repositório kozttah/ControlLab_Web, atue exclusivamente no estudo EXT-EPI-WEBGPU. Consulte AGENTS.md, CL-DIR-001, docs/architecture/WEBGPU_CONTROLE_OTIMO.md, tests/performance/epi_webgpu/README.md e a fila study.json desse mesmo diretório na main atual. Trabalhe em checkout isolado. Siga a fila local, sem consumir pacotes de PROJECT_STATE ou WG. Escreva somente em tests/performance/epi_webgpu/. Confira titular e dependências. Assuma apenas se livre ou com transferência explícita do titular. Reserve o pacote na main antes de implementar, registrando agente, data e SHA base em study.json. Em conflito releia a fila. Execute o primeiro pacote elegível, valide os critérios, peça revisão F9 independente e publique evidência, limites e próximo passo na fila local. Faça commit e push na main com atualização condicional, sem force. Se a ponta avançar, reaplique apenas seu delta, confira titular, repita testes e preserve as outras frentes. Se interrompido, registre o ponto de retomada, pendências e libere a reserva. Não integrar na bancada.

Um titular por vez. Se a sessão cair com reserva ativa, o coordenador pode transferi-la explicitamente após parar a sessão anterior. Não inferir abandono pelo tempo. Usar o histórico do diretório para localizar o último commit. Nenhum agente depende deste chat.

## EPI-01 · Especificação e teste do seletor

Adaptar o algoritmo 2 de [Campos et al.](https://arxiv.org/abs/2403.16859) para minimização escalar. Cada indivíduo é uma política tabulada. Inicialmente usar malha uniforme, controle limitado e custo de etapa não negativo. Avaliar separadamente cada política fixa até tolerância ou limite de varreduras. Com custo integrado g e valor harmônico interpolado v do sucessor, aplicar (v + g(1−v))/(1 + g(1−v)). Alvo absorvente vale zero. Distinguir inviabilidade de saturação em um. Monitorar resíduo, saturação e falta de convergência. Não tratar uma avaliação truncada como exata.

Em cada nó i escolher o menor valor válido entre as políticas, copiar a ação inteira da vencedora e reavaliar a política composta. Em empate FP32 prevalece a anterior na coluna zero, senão o menor índice válido. Nenhum candidato gera índice −1, nunca indexar a ação nesse caso. Valores de entrada finitos, sentinela negativa para inválidos. Registrar quase empates e erros de fronteira. Não presumir melhoria monotônica com interpolação e precisão finita. Conservar a elite anterior separada até validar a nova.

Para seleção global minimizar a média dos valores harmônicos nos mesmos nós, penalizando falhas com 1 e registrando fração viável. Preservar elite, usar torneio escalar, cruzamento por comutação ou combinação convexa para conjunto convexo, mutação gaussiana limitada e exploração por políticas constantes avaliadas. Sem NSGA-II. Manter população e valores na GPU entre gerações. JS apenas para orquestração, testes e coleta. Não criar outro solver. Referências analíticas ou f64 são permitidas em testes. Para extensão multiobjetivo separar dinâmica compartilhável de custos e valores por objetivo. Medir memória e custo antes de estimar o ganho.

### Reprodução

Na raiz executar `python3 -m http.server 8080 --bind 127.0.0.1 --directory tests/performance/epi_webgpu` e abrir http://127.0.0.1:8080/switching.html em navegador com WebGPU. Exigir PASS 9/9 e índices 1,0,2,0,1,−1,0,0,2. Os três primeiros mínimos estão em colunas distintas. Seguem empate com titular, empate sem titular, nenhuma política, arredondamento de 0,50000001 para 0,5, saturação e predecessor de 1. Falha ou indisponibilidade não contam como aprovação.

Resultado local em Chromium/SwiftShader, PASS 9/9. Teste funcional de índices com três indivíduos e valores prescritos. Não avalia ações, dinâmica, convergência, desempenho físico ou gerações. A validação de cada pacote futuro deve registrar comando reproduzível, semente, ambiente, SHA, resultado e parecer independente.

## EPI-02 · População residente

Com o servidor acima, abrir http://127.0.0.1:8080/population.html e exigir PASS EPI-02. O módulo ES precisa de HTTP local ou HTTPS. Repetir switching.html.

Para EPI-03 importar initialize de population.mjs:

```js
const population = await initialize(device, {
  nodes: 65, policies: 7, bounds: [[-1,1],[0,4],[2,2]],
  seed: 12345, budgetBytes: 5500
});
try {
  // Associar population.actions como storage no mesmo device.
  // Submeter a avaliação na mesma fila antes de liberar os buffers.
} finally {
  population.destroy();
}
```

O contador i = (nó × P + política) × m + componente indexa o buffer de ações. Cada invocação calcula os 24 bits superiores de mix32(mix32(i+1) XOR semente) em aritmética u32, divide por 2²⁴ e mapeia para a caixa de controle. A semente é um inteiro sem sinal de 32 bits. O resultado independe da ordem dos grupos. Os limites são arredondados para FP32 e restritos em módulo a 1,7e38. Limites coincidentes permitem controles fixos. A última operação pode arredondar até o extremo superior. Não há garantia de igualdade bit a bit para intervalos arbitrários entre GPUs. Não reutilizar a mesma sequência para mutação. A qualidade estatística para várias gerações ainda deve ser estudada.

A função plan verifica os limites do dispositivo e exige orçamento explícito. Para N nós, P políticas e m componentes, os três buffers solicitam 4NPm + 8m + 16 bytes. Exclui alinhamento do driver, compilação, buffers futuros de valores e cópia temporária de teste (4NPm). O gerador não lê ações na CPU. O teste lê para comparar com um oráculo BigInt em caixas binárias exatas. Tratar falhas de inicialização e perda do dispositivo no chamador.

Verificação em Chromium/SwiftShader com sementes 12345, 12346 e 4294967295. Caso principal de 65 × 7 × 3, 1365 escalares, 22 grupos de 64, 5500 bytes residentes. Repetição e variação, casos de 1, 63, 64 e 65 elementos e dez rejeições de entradas ou recursos inválidos. O planejamento 2D usa limites simulados, sem medição de velocidade em GPU física.

## EPI-03 · Avaliação de políticas fixas

No mesmo servidor abrir http://127.0.0.1:8080/evaluation.html e exigir PASS EPI-03. Repetir population.html e switching.html. Importar evaluate de evaluation.mjs para uma população de duas componentes, nx × ny nós e P políticas:

```js
const result = await evaluate(device, population.actions, {
  nx, ny, policies: P, g: 1, tolerance: 1e-6, maxSweeps: 128,
  budgetBytes: 8*nx*ny*P + 24
});
try {
  // Se result.converged, submeter a próxima etapa com result.values.
  // O índice de cada escalar é (y*nx + x)*P + política.
} finally {
  result.destroy();
}
```

Dois integradores independentes em coordenadas de malha, passo espacial e temporal unitário, sucessor q = (x,y) + u e custo integrado constante g positivo normal em FP32. Ações finitas na ordem do EPI-02. Domínio fechado [0,nx−1] × [0,ny−1]. A borda x=0 é absorvente e vale zero independentemente da ação. A chegada é verificada no fim do passo. Ultrapassar a borda é saída, sem localização de evento no interior do passo.

Jacobi inicializa os demais valores em 1. Cada política interpola bilinearmente os próprios valores transformados antes da atualização harmônica. Saída ou vizinho inviável com peso positivo em FP32 produz −1. Peso zero não propaga inviabilidade. Essa regra conservadora exige todo o suporte viável. Valor 1 pode representar ciclo sem chegada, saturação numérica ou informação ainda não propagada.

A CPU lê quatro bytes por varredura com o máximo absoluto da mudança entre iteradas, incluindo mudanças da máscara. converged indica parada numérica, sem certificar chegada, erro verdadeiro ou otimalidade. Se esgotar o limite sem satisfazer o teste, não promover a política. O orçamento adicional cobre duas tabelas FP32 e 24 bytes para parâmetros, redução e leitura. Exclui população, alocações internas do driver e cópia integral exclusiva do teste. Despacho linear de 64 linhas por grupo, limitado pelo dispositivo. No EPI-04 combinar validade, valor e ações na GPU e verificar separadamente a chegada ao alvo.

Chromium/SwiftShader, semente 12345, 6 × 3 nós e 6 políticas. Controle (−1,0) dá custo gx e valor gx/(1+gx). Para g=0,5 a solução é atingida em cinco avanços e confirmada na sexta varredura. Para g=1 uma varredura dá mudança máxima 0,5 e parada truncada. Em população mista, q=(1,25; 0,5) interpola 25/48 e resulta em 48/71 após um passo de custo 1. Tolerância absoluta do oráculo 2e−6. Casos adicionais cobrem saída propagada, alvo, ciclo estacionário, custo 2²⁶ arredondado após transformação para 1, estêncil inválido e quatro rejeições de configuração. Sem medição em GPU física.

## EPI-04 · Composição e reavaliação da elite

Abrir http://127.0.0.1:8080/elite.html no servidor acima e exigir PASS EPI-04. Repetir os três testes anteriores. Importar buildElite de elite.mjs e chamar `await buildElite(device, population.actions, options)` com o contrato do EPI-03, steps (padrão 128, máximo 4096) e slack (padrão 2e−6). Para N nós e P políticas reservar 12N + 52 + 8N(P+1) + 48 bytes adicionais aos pais de entrada. O limite inclui os dois avaliadores, ações candidatas, índices, contadores, parâmetros e leitura. Exclui driver e cópias do teste.

A coluna zero é a titular. Incluir políticas constantes como colunas normais. Em cada nó escolher o menor valor admissível, preservando o primeiro índice em empate FP32. Copiar o vetor de dois controles inteiro. Se faltar vencedor em qualquer nó, marcar −1 no índice e rejeitar a composição inteira. Reavaliar com o mesmo custo e parâmetros de parada. Contar como regressão cada valor inviável ou superior ao mínimo dos pais no nó mais slack. Rejeitar avaliações truncadas.

Como verificação distinta, simular na GPU a partir de cada nó com interpolação bilinear dos controles, incluindo os controles armazenados na borda. Parar no alvo x=0 ou na saída, com passo unitário e no máximo steps transições. O orçamento de passos pode rejeitar trajetórias lentas. Não se certifica chegada para todos os estados contínuos. Apenas sequências de nós iniciais testados. A redução transfere quatro contadores de 32 bits por etapa de seleção e auditoria, além dos resíduos do EPI-03.

Usar actions e values do resultado somente quando accepted for verdadeiro. Em falha preservar a titular e consultar reason. Após submeter as operações consumidoras chamar destroy() no resultado, inclusive em rejeição. Os pais continuam sob responsabilidade do chamador. Para EPI-05 prever inicialização viável. A exigência de cobertura integral pode rejeitar toda uma população aleatória.

Ensaio determinístico sem RNG, malha 4 × 2, P em {1,2,5}. A política constante (−1,0) leva três passos de x=3. As demais ficam paradas em 3 mas saltam de 2 para o alvo trocando de linha. A composição chega em dois passos e reduz o custo harmônico de 3/4 para 2/3. Verificam-se também empates, vetores, ausência de ação, ciclo estacionário, limite de passos, truncamento, chegada com custo saturado e saída pelo controle interpolado mesmo com valores tabulares viáveis. Os pais devem permanecer inalterados em todos os cenários.

## EPI-05 · Reprodução multigeração

Abrir http://127.0.0.1:8080/evolution.html no servidor acima e exigir PASS EPI-05. Repetir elite.html, evaluation.html, population.html e switching.html. Importar evolve de evolution.mjs. O chamador fornece uma população residente finita na ordem do EPI-02 com pelo menos três políticas e duas componentes por ação. Inicializar a coluna zero com uma política viável conhecida quando disponível. A rotina não certifica a titular inicial.

```js
const result = await evolve(device, population.actions, {
  nx: 4, ny: 2, policies: 3, bounds: [[-2,1],[-1,1]],
  seed: 52, generations: 3, rate: 0.1, sigma: 0.05,
  steps: 4, budgetBytes: 4096
});
try {
  // result.history registra a decisão sobre a elite em cada geração.
  // result.actions é a nova população. A coluna zero está protegida.
} finally {
  result.destroy();
}
```

Cada geração avalia a população e testa a elite EPI-04. A seleção reutiliza parentValues até destroy(), sem repetir a avaliação. Se a avaliação dos pais truncar, a rotina falha. Se a composição falhar, mantém a titular e segue reproduzindo. Uma titular preservada pode continuar inviável. A última prole ainda não foi avaliada. Para EPI-06 avaliar a coluna protegida separadamente e distinguir preservação de aprovação.

A aptidão é a média sobre os nós, substituindo inviabilidade por 1. Cada filho recebe dois pais por torneios binários com reposição, desempate pelo menor índice. Colunas ímpares usam comutação local entre os dois pais (primeiro em empate ou ambos inválidos). Pares positivas usam interpolação convexa com coeficiente constante por filho. Mutação por vetor de controle com probabilidade rate, normal de Box–Muller, desvio sigma vezes a largura de cada intervalo e recorte na caixa. Ambos os parâmetros em [0,1]. Fluxos separados por geração, operação e índice, com semente u32. A coluna zero é copiada sem mutação. Não se promete igualdade bit a bit entre dispositivos.

Além dos buffers EPI-04, reservar 16NP + 4P + 48 bytes para duas populações alternadas, aptidões, parâmetros e validação. O orçamento exclui a entrada, driver, histórico JS e leitura integral de teste. O gerador lê apenas diagnósticos, inclusive quatro bytes por geração para detectar pais fora da caixa.

Teste determinístico 4 × 2, três pais com médias 23/48, 1/2 e 3/4. Semente 52, sem mutação, verifica ambos os cruzamentos componente a componente. Três gerações com rate=1 e sigma=0,6, sementes 52 (duas execuções) e 53, verificam caixa, repetição e variação. Com horizonte de um passo, todas as candidatas falham e a titular permanece intacta. Rejeições de orçamento insuficiente, taxa inválida, pai fora da caixa e avaliação truncada. Sem estimativa de desempenho físico.

## EPI-06 · Tempo mínimo com referência analítica

Abrir http://127.0.0.1:8080/validation.html no servidor acima. Exigir PASS EPI-06 e repetir os testes anteriores. A saída JSON após a primeira linha registra as métricas, histórico, ações nodais e trajetórias completas em [validation-results.json](validation-results.json). Execução em Chromium/SwiftShader com quatro gerações, cinco políticas, taxa e desvio 0,15. A titular inicial reduz cada coordenada controlada positiva em uma unidade. As demais usam passos pseudoaleatórios de uma ou duas unidades limitados pela distância à origem. Essa inicialização já é viável. A política ótima de referência é testada à parte, sem injeção na população.

Com origin=true o alvo é a origem. Cada controle pertence a [−2,0] e se soma à respectiva coordenada x ou y por passo. Malha 7 × 5 com nz=1 (2D) ou nz=5 (3D). No caso 3D, z inteiro passa a max(z−1,0) independentemente das ações. A interpolação bilinear usa a camada sucessora exata, e a simulação interpola controles na camada atual. O índice do nó é (z ny + y) nx + x. origin=false mantém a borda esquerda do piloto anterior e requer nz=1. A terceira dimensão testa a indexação e o tempo de chegada conjunto. A dinâmica 3D acoplada do artigo e a interpolação entre camadas continuam fora deste teste.

O mínimo de passos é max(ceil(x/2), ceil(y/2), z). Cada termo é um limite inferior e os três são atingíveis simultaneamente reduzindo x e y em até duas unidades sem ultrapassar zero. Em 2D usar z=0. A simulação JS em precisão dupla interpola a política final protegida por até 12 passos. Os totais abaixo somam custos físicos de todos os nós, incluindo a origem. As colunas de erro usam valor harmônico.

| Dimensão | Semente | Inicial | Final | Ótimo | Chegadas ótimas | Erro máx. frente ao ótimo | Diferença máx. frente à simulação |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2D | 52 | 125 | 82 | 70 | 23/35 | 0,16667 | 0,15858 |
| 2D | 53 | 125 | 73 | 70 | 32/35 | 0,05521 | 0,07261 |
| 2D | 12345 | 125 | 74 | 70 | 31/35 | 0,08333 | 0,00000006 |
| 3D | 52 | 675 | 498 | 466 | 143/175 | 0,16667 | 0,06830 |
| 3D | 53 | 675 | 476 | 466 | 165/175 | 0,08333 | 0,07261 |
| 3D | 12345 | 675 | 479 | 466 | 162/175 | 0,12528 | 0,06312 |

630 chegadas, zero violações e zero estouros de horizonte. Excluindo seis origens, 550 de 624 trajetórias foram ótimas e 74 gastaram um passo extra. São nós de treino repetidos entre sementes. Não se infere generalização ou convergência global.

O oráculo independente Gauss–Seidel em f64 calcula o ponto fixo interpolado da mesma política com tolerância 1e−12. A diferença máxima contra Jacobi FP32 foi inferior a 9,29e−8. Já no nó (2,2) com semente 52 em 2D, a trajetória passa por (0,063649,0) antes de chegar. O valor interpolado de 0,508085 difere de 2/3 para dois passos efetivos. Preservar essa distinção no EPI-07. Não usar apenas a função valor para comparar qualidade nem incluir o oráculo ou a exportação das trajetórias no tempo do solver.

## EPI-07 · Coleta conjunta em hardware

A partir da raiz gerar uma página portátil em um caminho novo:

```sh
node tests/performance/epi_webgpu/pack-suite.mjs web/dist/wasm/optimal_control_rust.wasm /tmp/ControlLab_WebGPU_EPI.html
```

SHA-256 da página entregue em 22/12/2026: 69194dbd2baee31e53e3a0bd5a9fdddc523f8e5d05d71a453f0b657f6c064c9b. Fontes WG lidas apenas no empacotamento, base 19b88c972683c1a0165acfefaf12bd51487a37fc. Sem dependência de rede na execução. Abrir a página no navegador com WebGPU, escolher Ambos e Automática, executar em primeiro plano, salvar um JSON por dispositivo. No notebook é opcional repetir com Alto desempenho. Verificar o adaptador retornado.

ControlLab-suite/1 preserva em search os três objetos WG-search/1 para 16, 256 e 1024, cada um com os perfis 6×2, 12×4 e 20×4. Em epi há duas medições EPI-hardware/1 com 16 políticas e 6 gerações, semente 12345, malhas 17×13 e 17×13×5. Mesma inicialização viável e terceira coordenada autônoma do EPI-06. As frentes rodam sequencialmente no mesmo dispositivo. Não comparar diretamente seus tempos como se fossem a mesma tarefa.

Cada amostra mede tempo de parede da geração, incluindo compilação interna e sincronizações. Primeira geração separada e mediana das cinco seguintes. wallMs inclui preparo do ciclo e reprodução. uploadMs e downloadMs abrangem respectivamente envio inicial com espera e leitura final com cópia, não medem apenas barramento. initialBytes e finalBytes são tabelas completas. configBytes é o envio inicial dos parâmetros fixos. uploadBytes e readbackBytes por geração contabilizam transferências explícitas de parâmetros, resíduos, contadores e validação. solverBufferBudgetBytes é orçamento lógico incluindo entrada, sem memória interna do driver, JS ou leitura final. quality é o replay JS da coluna protegida fora dos tempos de solução. Não certifica otimalidade.

Teste local Chromium/SwiftShader. Download JSON completo verificado, 9 perfis com hashes de entradas e shaders idênticos à rodada WG-search/1 anterior, 221/221 e 1105/1105 chegadas. Cancelamento pelo botão e perda simulada com destroy() durante o ensaio geraram arquivos parciais. Para validação física filtrar status complete, errors vazio, software falso, backgrounded falso, confirmar adaptador e revisar qualidade. F9 favorável ao coletor em revisão estática. Aguardar JSON móvel e desktop antes do aceite do EPI-07. Retomar este pacote em andamento por reserva exclusiva quando os dados chegarem.

### EPI-07 · Notebook, 22/12/2026

Coletor fca73ffde48b6ac00fe8075457bf2f0560bac5a5. Três rodadas completas em primeiro plano, sem erros de execução. Hashes do script, fontes WG, WASM, pesos, entradas, shaders e opções EPI conferidos com o ensaio local. Edge 159 mostrou Intel Gen9 nas duas preferências. Firefox 162 não identificou o adaptador. Sem evidência de uso da GTX. Medianas após aquecimento em ms.

| Navegador e preferência | Busca 1024, 6D / 12D / 20D | EPI 2D / geração | EPI 3D / geração | Saídas JS 2D / 3D |
| --- | --- | ---: | ---: | ---: |
| Edge automática | 3,9 / 11,0 / 21,9 | 117,8 | 124,0 | 0 / 2 |
| Edge alto desempenho | 3,2 / 9,9 / 21,9 | 107,1 | 115,5 | 0 / 2 |
| Firefox automática | 100 / 100 / 100 | 4180 | 4472 | 1 / 3 |

Busca sem divergência híbrida nos 27 perfis. No Firefox, 99–100 ms nos nove perfis, inclusive lotes pequenos. As seis gerações de EPI fizeram 165 e 174 varreduras, 876 e 912 bytes de diagnósticos em 183 e 192 leituras respectivamente, fora a exportação. As contagens coincidem nas três rodadas. Investigar custo por sincronização com varreduras agrupadas e resíduo verificado ao fim do bloco. Não atribuir ao driver sem medição independente.

Pendência de qualidade antes do aceite. A GPU aceitou as seis composições em cada ensaio, porém a simulação JS da titular final saiu do domínio em alguns nós. Zero estouros de horizonte. O JSON v1 não inclui trajetória por falha. No próximo coletor registrar nó, passo, ação e coordenada de saída, comparar operações FP32 e f64 na mesma tabela, sem relaxar limites. Manter os resultados móveis v1 comparáveis. Não promover a produção.

### EPI-07 · Fechamento das medições físicas em 22/12/2026

[Dados de desempenho](hardware.json) com amostras EPI e medianas da busca em ms, sem identificadores pessoais. Cinco rodadas completas em primeiro plano. As duas móveis conferem com o script, as opções EPI e os hashes WG da rodada local. Sem divergência híbrida nos 45 perfis de busca. Em 1024 estados, ganhos para 6D, 12D e 20D de 3,00×, 6,07× e 6,90× no tablet e 2,11×, 7,43× e 10,76× no celular. Ganhos relativos a Rust/JS para busca apenas.

| Chrome automático | Nós | Primeira geração (ms) | Mediana quente (ms) | Ciclo (ms) | Envio / leitura final (ms) | Chegadas | Saídas | Limite de passos |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tablet Adreno 7xx | 221 | 133,1 | 118,9 | 791,9 | 1,7 / 4,7 | 220 | 0 | 1 |
| Tablet Adreno 7xx | 1105 | 113,3 | 130,7 | 766,6 | 0,7 / 3,8 | 1101 | 1 | 3 |
| Celular ARM Valhall | 221 | 192,5 | 180,0 | 1159,7 | 1,6 / 3,2 | 221 | 0 | 0 |
| Celular ARM Valhall | 1105 | 163,9 | 201,2 | 1182,1 | 3,9 / 5,8 | 1105 | 0 | 0 |

Nos dois móveis, 166 e 174 varreduras, 880 e 912 bytes de leitura de diagnósticos, 480 bytes de envio de parâmetros por ensaio. Cada tabela inicial ou final ocupa 28288 e 141440 bytes. O orçamento de buffers foi 117784 e 588072 bytes. Uma rodada por configuração não isola o custo de sincronização. O teste de agrupamento permanece uma hipótese.

F9 aceitou a medição. A qualidade segue em aberto. No celular 3D as candidatas das gerações 3, 5 e 6 foram rejeitadas pela auditoria e a titular preservada chegou a partir de todos os nós. No tablet as seis foram aceitas em ambos os casos, mas o replay JS falhou em cinco trajetórias. Não atribuir a causa ao arredondamento sem evidência por trajetória. Para a próxima comparação registrar primeiro nó divergente, passo, estado, controle, distância ao alvo e à fronteira e motivo de rejeição. Reproduzir a malha uniforme como controle antes de avaliar os efeitos do refino. Sem promoção à bancada.

### EPI-07B · Semente e precisão

Abrir diagnostic.html no servidor local descrito acima. O teste não cronometra a evolução. Para cada geometria da coleta v1 usa 12345 duas vezes e 12346 uma vez, tanto na população inicial quanto na evolução. Calcula SHA-256 da tabela inicial e das seis populações descendentes, conserva os motivos da auditoria e exporta a política protegida final por linha (dois f32, base64 little-endian). repeatDifference e alternateDifference usam índice 0 para a população inicial e −1 para igualdade integral. A reprodução bit a bit observada no mesmo adaptador não é requisito entre fabricantes.

[Resultados locais](diagnostic-results.json), Chromium/SwiftShader. Todas as cinco coletas físicas v1 usaram 12345, mas não exportaram tabelas. Localmente 12345 repetiu todos os hashes e as trajetórias chegaram ao alvo. Com 12346, o replay FP32 da GPU e o JS f64 da mesma tabela divergiram em quatro nós 2D e seis 3D. A contagem compara desfecho e duração. Os registros guardam a primeira diferença de estado e o último passo dos casos divergentes. Saídas chegaram a −4,17e−17 e a distância ao alvo nas paradas por horizonte ficou abaixo de 4,30e−17.

No integrador de passo unitário, a interpolação bilinear reproduz as coordenadas. Portanto x + Σ wᵢ uᵢ = Σ wᵢ (xᵢ + uᵢ) em aritmética exata. A segunda forma em f64 (affine) evitou as dez divergências sem alterar a caixa. A sonda de controle negativo no nó 2 segue detectando a saída real de −2⁻²⁸ que FP32 arredondou para zero. Não generalizar a identidade a dinâmica não linear. A versão alternativa é um diagnóstico e não substitui a auditoria. A causa nos aparelhos permanece a confirmar com a nova coleta.

### EPI-07C · Varreduras agrupadas e coleta ControlLab-suite/2

Gerar com o comando de pack-suite.mjs acima, usando como destino novo ControlLab_EPI_07BC.html. SHA-256 da página testada c7573cdc6a67dc4ca296f7009536b9bbbfd7a989d4e678b994af67c0601a5d6f. Usar Automática e Só EPI para repetir 07B e 07C em um único JSON por aparelho. Ambos inclui a busca anterior. O relatório contém as tabelas de controle finais das rodadas de diagnóstico e hashes por geração. A contagem Direta ou Sucessores soma divergências de desfecho ou duração com a GPU nas três rodadas. Os diagnósticos com leitura de cada geração ficam fora dos tempos de evolução.

O avaliador aceita block em {1,8,16,32}, padrão 1. Cada despacho vê uma posição adicional na tabela de resíduos, limpa antes do bloco. Se o passo anterior convergiu, os despachos restantes deixam as duas tabelas intactas. A CPU recupera a primeira parada, com corte arredondado para baixo em f32. O último bloco respeita o limite de varreduras. Orçamento adicional por avaliador em relação ao bloco 1 igual a 8(block−1) bytes. submitted conta despachos programados, sweeps conta atualizações efetivas e reads conta leituras de resíduos. As demais sincronizações de auditoria e reprodução continuam.

Abrir blocks.html no servidor de teste. [Resultados locais](block-results.json) em Chromium/SwiftShader, sem inferência de desempenho físico. Os quatro tamanhos de bloco coincidiram para tolerâncias não nulas e truncamento. Nas malhas 64², 128² e 256² foram avaliadas duas políticas fixas com velocidade escalada para controlar o número de varreduras. Em cada malha os hashes coincidiram, 17 varreduras e erro máximo inferior a 5,97e−8 contra a solução analítica. Uma rodada de aquecimento e três cronometradas, ordem rotativa. A medição inclui a preparação do avaliador e exclui leitura integral de conferência.

Na página portátil com busca e EPI, os oito ciclos mantiveram população final e decisões iguais entre blocos para a mesma geometria. Contagens de leituras de resíduos em seis gerações:

| Nós | Varreduras efetivas | B1 | B8 | B16 | B32 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 221 | 165 | 165 | 29 | 17 | 12 |
| 1105 | 174 | 174 | 29 | 17 | 12 |

Os ciclos usam ordem fixa crescente de bloco e descartam a primeira geração na mediana. Considerar efeito de aquecimento e comparar também a ordem rotativa nas malhas maiores. Não converter redução de leituras em ganho de tempo. Aguardar medições físicas antes de recomendar bloco ou alterar o padrão. Conferir erros, visibilidade, adaptador, hashes, trajetórias e motivos de rejeição na retomada.

### Fechamento EPI-07C · 22/12/2026

[Dados de hardware](hardware-07c.json) do coletor 4b52f64a9c431beabc0f72e53a6a1f0d57a0d985. Medianas em ms por geração para 221 e 1105 nós, por avaliação de duas políticas fixas para as malhas maiores. Ganho do melhor bloco frente a B1. Firefox ficou em segundo plano em parte do teste e não identificou o adaptador, portanto seus tempos são exploratórios.

| Ambiente | Nós | B1 | B8 | B16 | B32 | Melhor bloco | Ganho |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Valhall | 221 | 154,4 | 64,1 | 59,4 | 58,2 | 32 | 2,65× |
| Valhall | 1105 | 165,5 | 65,1 | 41,6 | 34,6 | 32 | 4,78× |
| Valhall | 4096 | 53,5 | 14,6 | 11,6 | 10,5 | 32 | 5,10× |
| Valhall | 16384 | 51,1 | 14,2 | 11,4 | 11,2 | 32 | 4,56× |
| Valhall | 65536 | 131,0 | 54,6 | 55,3 | 50,4 | 32 | 2,60× |
| Adreno 7xx | 221 | 117,3 | 48,4 | 38,1 | 42,3 | 16 | 3,08× |
| Adreno 7xx | 1105 | 100,5 | 29,1 | 24,1 | 23,4 | 32 | 4,29× |
| Adreno 7xx | 4096 | 51,5 | 13,8 | 10,5 | 7,7 | 32 | 6,69× |
| Adreno 7xx | 16384 | 49,6 | 13,4 | 13,2 | 12,5 | 32 | 3,97× |
| Adreno 7xx | 65536 | 52,3 | 26,0 | 29,1 | 28,6 | 8 | 2,01× |
| Intel Gen9 | 221 | 110,0 | 34,1 | 29,6 | 26,0 | 32 | 4,23× |
| Intel Gen9 | 1105 | 113,0 | 35,0 | 28,7 | 25,6 | 32 | 4,41× |
| Intel Gen9 | 4096 | 58,6 | 11,3 | 10,3 | 6,8 | 32 | 8,62× |
| Intel Gen9 | 16384 | 58,0 | 12,2 | 9,8 | 7,1 | 32 | 8,17× |
| Intel Gen9 | 65536 | 56,8 | 16,8 | 13,0 | 12,4 | 32 | 4,58× |
| Firefox | 221 | 4057,0 | 1687,0 | 1501,0 | 1488,0 | 32 | 2,73× |
| Firefox | 1105 | 4291,0 | 1676,0 | 1453,0 | 1371,0 | 32 | 3,13× |
| Firefox | 4096 | 1937,0 | 530,0 | 412,0 | 313,0 | 32 | 6,19× |
| Firefox | 16384 | 1938,0 | 519,0 | 420,0 | 316,0 | 32 | 6,13× |
| Firefox | 65536 | 1926,0 | 513,0 | 424,0 | 315,0 | 32 | 6,11× |

F9 confirmou as medições. Cada ambiente reproduziu a mesma população final e as mesmas decisões entre blocos. Nas três malhas maiores, os blocos coincidiram nos valores e na parada em 17 varreduras. B32 teve menor mediana em 13 dos 15 casos em primeiro plano. É a primeira opção a testar no EPI-08. Manter B1 como referência e comparar B8 e B16 no Adreno. Uma rodada por configuração, sem alteração do padrão de produção.

As duas execuções de 12345 reproduziram todos os hashes dentro de cada ambiente. Entre ambientes a população inicial coincidiu e os hashes divergiram na primeira geração. O diagnóstico usa uma execução por semente (12345 e 12346) e geometria, sem duplicar a repetição de controle. Nas quatro rodadas, o replay por interpolação dos sucessores chegou em todos os nós. Persistem diferenças de duração com a GPU. No tablet os nós 702, 941, 942 e 959 do caso 3D com 12346 chegaram um passo antes em f64. No celular há três diferenças de duração excluindo a repetição de controle. Investigar no refino. A equivalência da interpolação é específica dos integradores testados. O aceite deste pacote cobre medição e paridade entre blocos, sem liberar o solver na bancada.

## EPI-08 · Malha adaptativa (Grüne) e dinâmicas não lineares

Base `6ef7de40e54ad497e12d23904df38e30802faee4`. Implementação em [adaptive.mjs](adaptive.mjs), harness em [adaptive.html](adaptive.html) e resultados em [adaptive-results.json](adaptive-results.json). Reprodução: servir `tests/performance/epi_webgpu` via `python3 -m http.server 8080 --bind 127.0.0.1 --directory tests/performance/epi_webgpu` e abrir `http://127.0.0.1:8080/adaptive.html` (exigir `PASS EPI-08` e 0 avisos WebGPU).

### Fundamentação e arquitetura GPU
- **Malha tensorial não uniforme conforme:** eixos `xs[0..nx-1]`, `ys[0..ny-1]` residentes na GPU com busca binária `O(log n)` por dimensão, interpolação bilinear positiva e regra conservadora de inviabilidade (peso positivo em nó `< 0` propaga `-1`). Sem nós pendentes (*hanging nodes*) nem retriangulação.
- **Separação dinâmica vs. custo (pronta para MEPI):** `step_dynamics` (RK2/Heun com verificação de domínio no estágio intermediário e final) é independente de `stage_cost` (regra trapezoidal). Cobre dois modelos não triviais: campo de fluxo estático não linear (`static_flow` tempo mínimo e `static_flow_energy` quadrático, classe do artigo Campos et al. 2024/2025) e duplo integrador acoplado com curva de comutação (`double_integrator`).
- **Jacobi agrupado (`B32` como primeira opção, preservando `B1`, `B8`, `B16`):** mesma preservação da primeira condição de parada do EPI-07C. Em `static_flow`, `B32` e `B1` coincidiram bit a bit (`maxDiff = 0`), reduzindo leituras de resíduo de 1.496 para 54 (~27,7× menos sincronizações).
- **Indicador de Grüne e critério de parada:** `DEFECT_SHADER` avalia o defeito amostrado de Bellman em 5 pontos internos por célula (centro + 2 por eixo, alinhado a `adaptive_tensor.py`), contraste direcional por eixo e salto de política nos cantos. Seleção de novos nós por Dörfler (60%) ponderada pelo volume e normalizada pelo custo marginal de nós. Parada sem limite arbitrário de níveis: encerra por `defect_tolerance`, `memory_or_node_budget` configurável ou resolução FP32. Prolongamento de toda a população de políticas na GPU (`PROLONG_SHADER`, erro afim máximo `3,46e−8`).
- **Aceitação da elite:** audita a titular (coluna 0) antes de `g=0` e rejeita candidatas com avaliação truncada, perda de chegadas em malha fechada ou regressão além de `slack`, preservando a titular na coluna 0.

### Comparação uniforme vs. adaptativa (64 sondas RK4 `f64` fora dos nós, Chromium/SwiftShader)

| Problema (semente) | Uniforme grossa (81n, 45 KB) | Adaptativa Grüne (nós / KB / custo) | Uniforme fina (361n, 198 KB) | Chegadas | Erro FP32 vs f64 (`maskMismatch`) |
| --- | ---: | --- | ---: | ---: | ---: |
| `static_flow` (12345) | 0,5391 | 308n · 169 KB · **0,4891** | 0,5234 | 64/64 | `1,13e−5` (0) |
| `static_flow` (12346) | 0,5312 | 320n · 176 KB · **0,4844** | 0,5203 | 64/64 | `1,13e−5` (0) |
| `static_flow_energy` (12345) | 0,5555 | 306n · 168 KB · **0,5358** | 0,5606 | 64/64 | `1,07e−5` (0) |
| `double_integrator` (12345) | 1,8016 | 320n · 176 KB · **1,4938** | 2,3484 | 64/64 | `5,99e−5` (0) |

### Parecer F9 e limitações conhecidas
- **Parecer F9:** `accepted` (22/12/2026, escopo `research_only`). Regressão limpa em `EPI-01..05` e zero violações de domínio ou controle nas sondas `f64`.
- **Assimetria multinível:** a vantagem de custo da malha adaptativa combina refino anisotrópico e aquecimento multinível (24–30 gerações acumuladas em 4–5 níveis vs. 8 gerações a frio na uniforme fina), refletido no tempo total maior (~2,2–2,4 s vs. ~1,2–1,6 s em SwiftShader).
- **Limitações registradas para EPI-09/EPI-10:** (i) acumulador `u32` em `counts[5]` (escala `1e4`) exigirá redução em float/64-bit acima de ~429k nós; (ii) pico transitório de VRAM na cópia de `finalPop` antes do `finally`; (iii) em `double_integrator`, a fronteira da região fisicamente incontrolável mantém `finalMaxDefect ≈ 0,885`, levando o refino ao orçamento de nós/memória.

## EPI-09 · Métodos sem malha (6D–20D) com bases compartilhadas

Base `a0af161b9e46d95732a72fb6e1cabbc6d285b638`. Implementação em [meshfree.mjs](meshfree.mjs), harness em [meshfree.html](meshfree.html) e resultados em [meshfree-results.json](meshfree-results.json). Reprodução: servir `tests/performance/epi_webgpu` localmente e abrir `meshfree.html` (exigir `PASS EPI-09`, `reproducibilityMaxDiff = 0` e 0 avisos WebGPU).

### Arquitetura e efeito da projeção da elite
- **Bases compartilhadas em lote na GPU:** toda a população de $P$ políticas compartilha a mesma matriz de características $\Phi(X) \in \mathbb{R}^{N \times B}$ ($B = 1 + d + H < N$), com duas famílias implementadas e validadas em `f64` e `WGSL`: **ELM** (`[1, x, tanh(W_in x + b_in)]`) e **Takagi-Sugeno com antecedentes fixos (TS-RBF)** (`[1, x, RBF_gaussiana_normalizada]`). O operador de projeção Ridge $M_{\text{proj}} = (\Phi^T\Phi + \lambda I)^{-1}\Phi^T$ é fatorado uma única vez via Cholesky `f64`, convertendo a avaliação semi-lagrangiana de toda a população ($W_{\text{new}} = M_{\text{proj}} Y$) e a projeção da elite ($\Theta_{\text{cand}} = M_{\text{proj}} U^*$) em multiplicações matriciais em lote na GPU.
- **Não presunção de monotonicidade após projeção:** cada elite projetada é reavaliada na GPU e auditada em malha fechada sobre conjunto de validação disjunto (`Xval`). Medem-se `actionProjRMSE` nos pontos de colocação e a perda fora do treino `meanOutOfSampleProjLoss` em `Xval`. Quando a projeção pura ($\alpha = 1$) degrada a titular, testa-se um recuo amortecido ($\alpha = 0{,}35$) com nova auditoria GPU; se ambos degradarem, a titular anterior é preservada integralmente.

### Resultados em teste inédito (`RK4 f64`, 64 estados disjuntos, Chromium/SwiftShader)

| Caso (semente) | Base (`B`) | Memória | Chegadas (vs `u=0`) | Custo real (vs `u=0`) | Validação `valH` (ini → fim) | Aceites (`raw`/`damp`/`rej`) | `projRMSE` / `projLoss` |
| --- | --- | ---: | ---: | ---: | --- | --- | ---: |
| `coupled_6x2` (12345) | ELM (31) | 161 KB | 64/64 (64/64) | 0,569 (0,905) | 0,3437 → 0,3420 | 0 / 1 / 7 | 0,176 / 0,0075 |
| `coupled_6x2` (12346) | ELM (31) | 161 KB | 64/64 (64/64) | 0,597 (0,953) | 0,3376 → 0,3359 | 0 / 1 / 7 | 0,155 / 0,0063 |
| `coupled_6x2` (12345) | TS-RBF (31) | 161 KB | 64/64 (64/64) | 0,570 (0,905) | 0,3437 → 0,3430 | 1 / 0 / 7 | 0,141 / 0,0065 |
| `undamped_6x3` (12345) | ELM (31) | 166 KB | 64/64 (6/64) | 0,509 (—) | 0,3510 → 0,3510 | 0 / 0 / 8 | 0,140 / 0,0101 |
| `coupled_12x4` (12345) | ELM (41) | 224 KB | 64/64 (64/64) | 0,621 (0,975) | 0,3617 → 0,3612 | 0 / 1 / 5 | 0,196 / 0,0067 |
| `coupled_20x4` (12345) | ELM (53) | 362 KB | 64/64 (64/64) | 0,813 (1,064) | 0,4234 → 0,4203 | 1 / 0 / 5 | 0,211 / 0,0049 |

### Parecer F9 e limitações registradas para EPI-10
- **Parecer F9:** `accepted` (22/12/2026, escopo `research_only`). Reprodutibilidade bit a bit (`reproMaxDiff = 0`), 4 rejeições contratuais (`d=5`, `d=21`, `B>=N`, `budgetBytes`).
- **Observações técnicas para EPI-10:** (i) explicitar guardas `m <= 8`, `H <= 96` (TS-RBF) e divisibilidade `d % m === 0` em qualquer interface de produção; (ii) em `undamped_6x3`, as 8 projeções foram rejeitadas (`0/0/8`), logo o desempenho `64/64` vem do estabilizador linear inicial — separar baseline da titular inicial no relatório final; (iii) passar `d` ao `BreedMFCfg` para alinhar a escala de mutação `b <= cfg.d`; (iv) refinar contabilidade exata de VRAM em `estimateMeshfreeBytes`; (v) zerar estados dentro do alvo ao calcular `meanOutOfSampleProjLoss`.

## EPI-10 · Auditoria independente, coletor `ControlLab-suite/3` e proposta de integração

Base `d526aa76c4d3201e2c041ed8c202a4dc099d8066`. Proposta técnica completa em [INTEGRATION_PROPOSAL.md](INTEGRATION_PROPOSAL.md). Coletor autocontido atualizado para `ControlLab-suite/3` em [pack-suite.mjs](pack-suite.mjs), [suite.html](suite.html) e [suite.mjs](suite.mjs).

### Geração da página portátil de medições físicas (`ControlLab-suite/3`)
- **Com busca `WG-search/1` + EPI completo (07B, 07C, 08 e 09):**
  ```sh
  node tests/performance/epi_webgpu/pack-suite.mjs web/dist/wasm/optimal_control_rust.wasm /tmp/ControlLab_EPI_Suite3.html
  ```
- **Somente EPI (sem exigir o binário `.wasm` da frente paralela):**
  ```sh
  node tests/performance/epi_webgpu/pack-suite.mjs --epi-only /tmp/ControlLab_EPI_Suite3.html
  ```
- Exporta um único JSON por dispositivo contendo `search`, `epi`, `diagnostics`, `grids`, `adaptive` (EPI-08 `static_flow` e `double_integrator` em `B32`) e `meshfree` (EPI-09 `coupled_6x2` ELM/TS, `coupled_12x4` ELM, `coupled_20x4` ELM), com suporte a cancelamento, detecção de perda de dispositivo (`device.lost`) e execução em segundo plano.

### Encerramento do primeiro ciclo da frente experimental `EXT-EPI-WEBGPU`
- **Parecer F9 final:** `accepted` (22/12/2026). Todos os pacotes `EPI-01` a `EPI-10` concluídos e auditados pela F9 dentro de `tests/performance/epi_webgpu/`, sem alterações em arquivos de produção, workers, ABI, Rust, Python, CI, `PROJECT_STATE.json` ou `tests/performance/webgpu/`.
- **Estado de produção:** `production_enabled: false`. A integração efetiva na bancada de Controle Ótimo segue o plano coordenado `INT-01` (compilador seguro AST → WGSL + fechamento dos ajustes menores da F9) → `INT-02` (Worker + coleta física `ControlLab-suite/3`) → `INT-03` (UI opt-in + bateria obrigatória RK4 `f64`) → `MEPI-01` (extensão multiobjetivo futura), mediante acordo explícito entre frentes.

## EPI-11 · Guardas, orçamento real, truncamento e liberação de recursos

Base `1c72525fafecbe564a4f380355b165a7e2ce521e`. Harness em [epi11_guards.html](epi11_guards.html), resultados em [epi11-results.json](epi11-results.json). Reprodução: servir `tests/performance/epi_webgpu` localmente e abrir `epi11_guards.html` (exigir `PASS EPI-11`, `uncapturedErrors = 0` e 0 avisos WebGPU).

- **Guardas pré-alocação e limites WGSL:** validados `MAX_ADAPTIVE_NODES = 400.000` e `MESHFREE_LIMITS.maxValidationPoints = 400.000` (prevenção de overflow `u32` na redução em escala `1e4`), `m ∈ [1, 8]`, `H ≤ 96` (TS-RBF), divisibilidade `d % m === 0`, `chainMode === 1 ⇒ d === 2m`, `B < N`, `maxNodes` finito positivo e `device.limits` (inclusive antes de `prolongPopulation`). Limites positivos `m = 8` (`d = 16`), `H = 96` (TS-RBF) e orçamento exato (`35.528 B` adaptativo e `41.348 B` sem malha) confirmados; 10 rejeições contratuais verificadas.
- **Orçamento real de pico e limpeza determinística:** `estimateAdaptiveMemoryBytes` inclui sobreposição `finalPop`/`tables` e staging; `estimateMeshfreeBytes` contabiliza todos os buffers GPU + `328 B` de uniforms/contadores (sem `PhiVal` da CPU). Rastreamento via `Proxy` de `createBuffer`/`destroy` comprovou `leakedBuffers = 0` em execução normal (`144/144` adaptativo, `34/34` sem malha) e em falhas induzidas pós-alocação (`14/14` adaptativo, `12/12` sem malha).
- **Truncamento e convergência explícitos:** `static_flow` 19×19 uniforme com `maxSweeps = 1` reporta `stopReason = "evaluation_truncated"`, `converged = false`, `truncated = true`, `acceptedGens = 0`, `maskMismatches = 0` e `maxValueDiff = 0,832283` contra oráculo `f64` (adaptativa não refina sobre estágio truncado). Término normal 9×9: `converged = true`, `maskMismatches = 0`, `maxValueDiff = 2,05e−5`. `meshfree.mjs` reporta explicitamente `evalMode = "fixed_sweeps_approximate"` e `allEvalConverged`.
- **Parecer F9:** `accepted` (22/12/2026), com regressões limpas em `adaptive.html` e `meshfree.html`.

## EPI-12 · Comparação pareada de malhas (gerações e trabalho equivalentes)

Base `b9d721b3797e8ba1ad007dbe9e4295cf86924a53`. Harness em [epi12_fair_mesh.html](epi12_fair_mesh.html), resultados em [epi12-results.json](epi12-results.json). Reprodução: servir `tests/performance/epi_webgpu` localmente e abrir `epi12_fair_mesh.html` em Chromium/SwiftShader (exigir `PASS EPI-12`, `console_warns = 0`; tempos em SwiftShader não inferem hardware físico).

### Tabela pareada (64 sondas RK4 `f64` fora dos nós · `B32` · `64/64` chegadas e `64/64` permanência em todos os 16 braços)

| Cenário (semente) | Uniforme grossa 81n (`J` / gens) | Adaptativa Grüne (`J` / nós / peak / work) | Uniforme fina 361n · trabalho eq. (`J` / gens / razão work) | Uniforme fina 361n · gerações eq. (`J` / gens / razão work) | Vencedor (`eqWork` / `eqGens`) |
| --- | ---: | ---: | ---: | ---: | --- |
| `static_flow` (12345) | 0,49219 (24g) | **0,48906** · 308n · 245 KB · 9,16M | 0,49844 (16g · 1,07×) | **0,48281** (24g · 1,54×) | `adaptive` / **`uniform_fine`** |
| `static_flow` (12346) | 0,50000 (24g) | **0,48438** · 320n · 255 KB · 8,75M | 0,50937 (12g · 1,11×) | 0,49219 (24g · 1,96×) | `adaptive` / `adaptive` |
| `static_flow_energy` (12345) | 0,54612 (24g) | **0,53585** · 306n · 244 KB · 9,82M | 0,54800 (13g · 1,04×) | 0,54975 (24g · 1,88×) | `adaptive` / `adaptive` |
| `double_integrator` (12345) | 1,82031 (30g) | **1,49375** · 320n · 255 KB · 8,78M | 2,34844 (9g · 1,09×) | 1,82656 (30g · 3,20×) | `adaptive` / `adaptive` |

- **Controles da auditoria reproduzidos exatamente:** `static_flow` 19×19 (24g) = `0,48281` e `double_integrator` 19×19 (30g) = `1,82656` (`maskMismatches = 0`, `maxValueDiff ≤ 9,25e−5` nos 16 braços).
- **Notas metodológicas e limitações:** `workSummary` soma `jacobiWork + auditWork + defectWork + prolongWork`, com `auditWork` usando a cota superior `n × steps`; o arredondamento inteiro de `matchedWorkGens` dá `+4%` a `+11%` de trabalho extra à uniforme fina (conservador a favor da uniforme). Todos os 4 casos adaptativos pararam por `memory_or_node_budget` (`maxNodes = 320`), sem atingir `defectTolerance = 0,025`.
- **Parecer F9:** `accepted` (22/12/2026).

## EPI-13 · Auditoria de projeção e critérios de aceitação (físico vs. harmônico)

Base `470a3e3d77dc0b477a9091af1f896025c9f0a63b`. Harness em [epi13_projection_audit.html](epi13_projection_audit.html), resultados em [epi13-results.json](epi13-results.json). Reprodução: servir `tests/performance/epi_webgpu` localmente e abrir `epi13_projection_audit.html` (exigir `PASS EPI-13`, `console_warns = 0`).

- **Inversão de Jensen (determinística e empírica):** a transformação harmônica $H(J)=J/(1+J)$ é preservada na avaliação semi-lagrangiana e preserva a ordem pontual ($0 < 2 < 6 \Rightarrow H(0) < H(2) < H(6)$), mas é estritamente côncava, invertendo a ordem das médias em `[2, 2]` vs `[0, 6]` (médias físicas `2 < 3`, médias harmônicas `2/3 > 3/7`). Em `coupled_6x2` (`ELM`, 512 estados inéditos `7771313`), o critério antigo `"harmonic"` reproduziu a inversão (`dH = −0,0007`, mas **`dJ = +0,0045`**), explicando o achado da auditoria de reabertura.
- **Critério `"both"`, viabilidade, empates e preservação da titular:** `AUDIT_MF_SHADER` acumula simultaneamente `counts[3]` (harmônico) e `counts[4]` (custo físico $J$ entre chegadas). `isBetter` impõe prioridade lexicográfica de viabilidade (`arrivals`, `exits`), margem estrita `1e−4` (rejeitando empates/quase empates) e não piora simultânea (`1e−5`) em `"both"`. Sob regressão proposital (`corruptCandidateForTest: true`, 51 saídas na 1ª geração), `acceptedGenerations = 0/4` e `incumbentMaxWeightDiff = 0` (preservação bit a bit). Escala de mutação corrigida para `b <= cfg.d` e `meanOutOfSampleProjLoss` zerada nos estados dentro de `targetRadius` (`valOutsideTargetCount = 90/96`).
- **Ablação (512 estados inéditos `RK4 f64`, `seed = 12345`):**
  - `6x2_elm_harmonic_projOnly`: `2/8` aceites (amortecidas) · `J: 0,5861 → 0,5906 (+0,0045)` · `H: 0,3267 → 0,3261 (−0,0007)`.
  - `6x2_elm_both_projOnly`: `0/8` aceites · bloqueia regressão física (`dJ = 0`).
  - `6x2_elm_both_withDirect`: `1/8` aceite (`direct_population`, erro de projeção zero) · **`J: 0,5861 → 0,5711 (−0,0150)` · `H: 0,3267 → 0,3202 (−0,0066)`** (`512/512`).
  - `6x2_ts_both_withDirect`: `3/8` aceites (`direct_population`) · **`J: 0,5861 → 0,5739 (−0,0123)` · `H: 0,3267 → 0,3203 (−0,0065)`** (`512/512`).
  - `undamped_6x3_elm_*`: `0/8` aceites em ambos os braços (resultado negativo registrado honestamente para investigação aprofundada no `EPI-14`).
- **Notas F9:** a perda da comutação antes da projeção é medida em valor aproximado fora do treino (`vProj − minParentV`) e em `actionProjRMSE` (sem rollout fechado da política comutada não projetada); alinhar `maxValidationPoints` ao teto de `counts[4]` (`42.949` com `clamp(J, 0, 100)*1000`) no `EPI-14`.
- **Parecer F9:** `accepted` (22/12/2026), com regressões limpas em `epi11_guards.html` e `meshfree.html`.

## EPI-14 · Ganho incremental real sem malha (6D–20D, 2.048 estados + teste inédito multi-semente)

Base `55761198a0b6e7deb5e1d0f69e0db4c256eccbdf`. Harness em [epi14_meshfree_gain.html](epi14_meshfree_gain.html), resultados em [epi14-results.json](epi14-results.json). Reprodução: servir `tests/performance/epi_webgpu` localmente e abrir `epi14_meshfree_gain.html` (exigir `PASS EPI-14`, `console_warns = 0`). `MESHFREE_LIMITS.maxValidationPoints` alinhado para `40.000` (elimina risco de overflow `u32` em `counts[4]`).

### Regressão na amostra da auditoria (`N = 2.048`, `testSeed = 456789`, RK4 `f64` 4 subpassos + permanência)

| Cenário (`base`, semente) | Aceites | Titular inicial `J` / `H` | Evoluída `J` / `H` | `ΔJ` pareado (`± dp`) | Chegadas (permanência) | Veredicto |
| --- | ---: | --- | --- | ---: | ---: | --- |
| `coupled_6x2` (`ELM`, 12345) | 3/8 | 0,5666 / 0,3212 | **0,5466 / 0,3124** | **−0,02003** (±0,0564) | 2048/2048 (2048) | `gain` |
| `coupled_6x2` (`ELM`, 12346) | 4/8 | 0,5666 / 0,3212 | **0,5427 / 0,3119** | **−0,02385** (±0,0498) | 2048/2048 (2048) | `gain` |
| `coupled_6x2` (`TS`, 12345) | 2/8 | 0,5666 / 0,3212 | **0,5424 / 0,3118** | **−0,02423** (±0,0521) | 2048/2048 (2048) | `gain` |
| `undamped_6x3` (`ELM`, 12345) | 0/8 | 0,5337 / 0,3201 | 0,5337 / 0,3201 | 0,00000 (±0,0000) | 2030/2048 (2028) | `no_gain` |
| `coupled_12x4` (`ELM`, 12345) | 2/6 | 0,6232 / 0,3487 | **0,6165 / 0,3460** | **−0,00669** (±0,0470) | 2048/2048 (2048) | `gain` |
| `coupled_20x4` (`ELM`, 12345) | 1/6 | 0,8749 / 0,4157 | **0,8741 / 0,4139** | **−0,00085** (±0,0389) | 2048/2048 (2048) | `gain` |

- **Amostra inédita multi-semente (`N = 1.024`, `testSeed = 987654`, 14 ensaios):** **`11/14` `gain`**, **`2/14` `no_gain`** (`undamped_6x3` com titular forte `sc = 1,0`), e **`1/14` `regression`** (`coupled_6x2` TS-RBF `seed = 54321`, `ΔJ = +0,00528` por variância amostral com `Nval = 96`).
- **Separação inicialização vs. evolução (`initialIncumbentScale = 0,5`):** em `undamped_6x3` com inicialização fraca, a evolução elevou chegadas de `990 → 1020/1024`, reduziu saídas de `34 → 4` e reduziu o custo físico em `−0,2558` (`seed 12345`) e `−0,3375` (`seed 54321`); em `coupled_6x2` (`sc = 0,5`), reduziu `J` de `0,6428 → 0,5611` / `0,5624`.
- **Limitações registradas:** (i) variância amostral com `Nval = 96` permitiu 1 regressão leve em TS-RBF (`+0,00528`) — recomendar `Nval ≥ 256` em produção; (ii) em `coupled_12x4`, ganhos médios convivem com distribuição assimétrica (`worsenedCount > improvedCount`, ganhos concentrados em estados mais custosos); (iii) em `coupled_20x4`, o ganho médio sobre a titular linear é modesto (`−0,0008` a `−0,0023`).
- **Parecer F9:** `accepted` (22/12/2026).

## EPI-15 · Reprodução representativa do artigo, regressão completa e proposta revisada

Base `742ea97f174c9e0e3b7b7aaa34e5eda8f1a5b423`. Núcleo em [paper_cases.mjs](paper_cases.mjs), harness em [epi15_paper_cases.html](epi15_paper_cases.html), resultados em [epi15-results.json](epi15-results.json) e proposta revisada em [INTEGRATION_PROPOSAL.md](INTEGRATION_PROPOSAL.md). Reprodução: servir `tests/performance/epi_webgpu` localmente e abrir `epi15_paper_cases.html` (exigir `PASS EPI-15`, `console_warns = 0`).

### Especificação matemática, discretização e adaptações (Campos et al., arXiv:2403.16859, Alg. 2 mono-objetivo)
- **Caso 2D com escoamento não linear e obstáculo interior (`flow2d_obstacle_time` / `flow2d_obstacle_energy`):** domínio $[-1, 1]^2$, malha cartesiana `17×17` (`289` nós), $\Delta t = 0,10$, horizonte `80` passos, obstáculo circular interior em $(0,05, 0,05)$ com $r = 0,22$, alvo diádico $[0,75 \pm 0,15625]^2 = [19/32, 29/32]^2$, dinâmica $\dot{x} = u_x + 0,40 \sin(\pi y)$, $\dot{y} = u_y + 0,30 \cos(\pi x)$, $\|u\|_\infty \le 1$. Custo por estágio $\ell(x,u) = \Delta t (c_0 + r_u \|u\|_2^2)$ com $(c_0, r_u) = (1,0;\ 0,0)$ em tempo mínimo e $(0,4;\ 0,6)$ em tempo+energia.
- **Caso 3D genuinamente acoplado (`coupled3d_flow_energy`):** domínio $[-1, 1]^3$, malha `9×9×9` (`729` nós), $\Delta t = 0,12$, horizonte `64` passos, alvo diádico $[-0,25, 0,25]^3$, sem obstáculo interior (`r = 0`), $(c_0, r_u) = (0,5;\ 0,25)$, dinâmica acoplada nos três eixos (sem estado countdown autônomo): $\dot{x} = u_x + 0,35 \sin(\pi y)\cos(0,5\pi z)$, $\dot{y} = u_y + 0,30 \cos(\pi x) - 0,20 z$, $\dot{z} = u_z + 0,25 \sin(\pi x)\sin(\pi y) + 0,20 x$, com interpolação trilinear completa de 8 vértices.
- **Avaliação e verificação independente:** avaliação semi-lagrangiana na GPU (FP32, RK2/Heun com checagem de domínio e obstáculo no ponto médio e final), paridade contra oráculo Gauss-Seidel `f64`, referência independente por **Iteração de Valor (VI) discreta `f64`** (grade de 9 ações em 2D e 27 ações em 3D em `{-1, 0, +1}^d`) e simulação em malha fechada **RK4 `f64` com 4 subpassos** (`48` condições iniciais reprodutíveis via `makeStarts`) + checagem de permanência (`staySteps = 6` dentro de `1,4 * targetHalf`).
- **Adaptações/lacunas frente ao Algoritmo 2 original:** especialização mono-objetivo escalar (sem fronteira de Pareto/NSGA-II), malha cartesiana fixa (`17×17` e `9³`) com interpolação multilinear em vez de triangulação/malha adaptativa em 3D, e ausência de obstáculo interior no caso 3D.

### Resultados EPI WebGPU vs. VI discreta `f64` (malha fechada RK4 `f64`, `N = 48`)

| Cenário (`dim`, nós) | Aceites EPI | EPI `J` / `H` | VI discreta `J` / `H` | Chegadas EPI / VI (permanência) | Colisões / Saídas EPI | Paridade `fp32/f64` (`mask`) |
| --- | ---: | --- | --- | --- | ---: | --- |
| `flow2d_obstacle_time` (`2D`, 289) | 9/12 | 1,2375 / 0,5270 | **1,0542 / 0,4936** | 48/48 (48) / 48/48 (48) | 0 / 0 | `6,53e−6` (`0`) |
| `flow2d_obstacle_energy` (`2D`, 289) | 9/12 | **1,0421 / 0,4760** | 1,0573 / 0,5267 | **48/48 (48)** / 44/48 (44) | 0 / 0 | `4,53e−5` (`0`) |
| `coupled3d_flow_energy` (`3D`, 729) | 12/12 | **0,4205 / 0,2904** | 0,7727 / 0,7187 | **48/48 (48)** / 23/48 (23) | 0 / 0 | `1,46e−5` (`0`) |

- **Análise honesta:** em `flow2d_obstacle_time` (tempo mínimo puro), a VI discreta de 9 ações vence (`1,0542` vs `1,2375`), resultado fisicamente coerente porque o ótimo em tempo mínimo é *bang-bang* nos vértices `{-1, 0, +1}^2` pertencentes à grade da VI. Em `flow2d_obstacle_energy` (custo misto com energia quadrática) e no 3D acoplado (`coupled3d_flow_energy`), o controle contínuo do EPI supera a VI discreta tanto em custo quanto em taxa de chegada (`48/48` vs `44/48` e `23/48`).
- **Regressão completa e `ControlLab-suite/3`:** os 12 harnesses (`switching`, `population`, `evaluation`, `elite`, `evolution`, `validation`, `blocks`, `adaptive`, `meshfree`, `epi11_guards`, `epi13_projection_audit`, `epi15_paper_cases`) passaram em Chromium/SwiftShader com `0` avisos/erros. Coletor portátil `node tests/performance/epi_webgpu/pack-suite.mjs --epi-only` verificado (SHA-256 `e7fcdd5dae468359fbf56f22d806cd3fa6a55b680f15e97527857aed95bdec6a`; export JSON `schema=ControlLab-suite/3`, `status=complete`, `errors=0`, `adaptive=2`, `meshfree=4`, `warns=0`).
- **Estado de produção:** `production_enabled: false` mantido; integração efetiva condicionada a `INT-01..INT-03`, coordenação entre frentes e coleta em GPU física.
- **Parecer F9:** `accepted` (22/12/2026), encerrando o ciclo `EPI-11..15`.

## WP-EPI-16 · Correção de Policy Switching e Value Switching (Campos et al., p. 15)

Base `1f9df42` (preservando referências históricas `dae1c6556a549309f4dbe2b65c2fbbc3c78be901` e `9012d85d693ebb994bd861e86b76511f2bf4d70c`). Oráculo independente `f64` em [switching_oracle_f64.mjs](switching_oracle_f64.mjs), validação determinística em [epi16_switching_validation.html](epi16_switching_validation.html) / [epi16-validation-results.json](epi16-validation-results.json), comparação pareada em [epi16_paired_comparison.html](epi16_paired_comparison.html) / [epi16-comparison-results.json](epi16-comparison-results.json) e coletor portátil pronto em [ControlLab_EPI16_Hardware_Suite.html](ControlLab_EPI16_Hardware_Suite.html) (`ControlLab-suite/4`).

### Divergência corrigida e implementação
- **Antes (`legacy_argmin`):** selecionava `winner = argmin_p V_p(x)` no estado atual e copiava `policy[winner](x)` (tanto na elite quanto no cruzamento); na versão sem malha, o cruzamento usava apenas mistura aritmética de pesos.
- **Agora (`bellman_envelope`, padrão · versão de kernel `epi16-bellman-envelope-v1`):**
  - **Malhas (`elite.mjs`, `evolution.mjs`, `adaptive.mjs`, `paper_cases.mjs`):** (1) constrói o envelope nodal $W(x_i) = \min_{p \in S} \bar{V}_p(x_i)$ primeiro (`build_envelope` / `child_envelope`), (2) interpola o envelope $I W[x_{\text{next}}]$ no estado sucessor, (3) avalia cada ação candidata $u \in U_S(x)$ pelo operador harmônico de Bellman $Q(x, u) = \frac{w + (1 - w) g}{1 + (1 - w) g}$, e (4) seleciona a ação minimizadora (permitindo que a vencedora pertença a política com maior valor no estado corrente). Aplicado na elite ($S = P$) e no cruzamento por switching ($S$ = subconjunto consistente de 2 ou 3 pais por descendente), preservando o cruzamento aritmético, mutação limitada e proteção da elite.
  - **Sem malha (`meshfree.mjs`):** avaliação direta do envelope funcional $W(x_{\text{next}}) = \min_{j \in S} \bar{V}_j(x_{\text{next}})$ reusando $\phi(x_{\text{next}})$ uma única vez por $(i, p)$ (sem aproximação funcional adicional do envelope), tanto na elite quanto no cruzamento por switching de filhos ímpares (`switch_children_colloc` → `project_children`), preservando ELM, TS-RBF, cruzamento aritmético nos filhos pares e reavaliação antes da aceitação.

### Validação determinística (`epi16_switching_validation.html`, Chromium/SwiftShader, 0 erros)
- **Caso A vs. B:** em `(3,0)`, $V_A = 0{,}75 < V_B = 1{,}0$; `legacy_argmin` escolhe A ($V_{\pi_S} = 0{,}75$), enquanto `bellman_envelope` escolhe B ($V_{\pi_G} = 2/3 \approx 0{,}6667$). Paridade de envelope `maxEnvDiff = 0`, desigualdade de Bellman $T_{\pi_G} W \le T_{\pi_S} W \le W$ exata (`maxViolationGvsS = 0`, `maxViolationSvsW = 0`, `strictImprovements = 1`).
- **Ordem $I(\min)$ vs. $\min(I)$:** `interpOfMin = 0` vs. `minOfInterps = 0,5`, GPU `owner(2,0) = 0` (confirma interpolação do envelope nodal $W$).
- **Cruzamento 2 e 3 pais, aritmético, mutação, proteção da elite/titular, terminais/inválidos/saturados (`g = 2^26`) e sem malha ELM/TS (`corruptMaxWeightDiff = 0`):** todos **PASS**.

### Comparação pareada antes (`legacy_argmin`) vs. depois (`bellman_envelope`)

Mesma semente (`12345`), populações iniciais e condições iniciais (RK4 `f64` 4 subpassos; permanência estrita `S` e tolerada `T` em 6 passos extras):

| Grupo | Cenário | Inicial `J` | Antes (`legacy`) `J` (ms) | Depois (`bellman`) `J` (ms) | `ΔJ` (`bel−leg`) | Melhoraram / Pioraram | Chegadas · Perm. `S`/`T` |
| --- | --- | ---: | --- | --- | ---: | --- | --- |
| Artigo | `flow2d_obstacle_time` | 1,2792 | 1,0833 (1167 ms) | **1,0042** (969 ms) | **−0,0792** | 60,4% / 0,0% | 48/48 · 48/48 |
| Artigo | `flow2d_obstacle_energy` | 1,2460 | 1,0240 (1581 ms) | **0,9705** (1230 ms) | **−0,0534** | 91,7% / 8,3% | 48/48 · 48/48 |
| Artigo | `coupled3d_flow_energy` | 0,4410 | 0,4106 (1927 ms) | **0,4075** (1810 ms) | **−0,0031** | 56,3% / 43,8% | 48/48 · 48/48 |
| Uniforme | `static_flow_uniform19` | 0,5906 | 0,5047 (1787 ms) | **0,4813** (1513 ms) | **−0,0234** | 23,4% / 0,0% | 64/64 · 64/64 |
| Uniforme | `double_integrator_uniform19` | 2,0719 | 2,1422 (2211 ms) | **1,8391** (1796 ms) | **−0,3031** | 43,8% / 6,3% | 64/64 · 63/64 |
| Adaptativa | `static_flow_adaptive` | 0,6187 | 0,4969 (2400 ms) | **0,4734** (2143 ms) | **−0,0234** | 21,9% / 0,0% | 64/64 · 64/64 |
| Adaptativa | `double_integrator_adaptive` | 2,0797 | **1,4422** (3631 ms) | 1,4609 (3135 ms) | +0,0188 | 29,7% / 28,1% | 64/64 · 60/64 |
| Sem malha | `6D_ELM` | 0,6058 | 0,5914 (3376 ms) | **0,5891** (4137 ms) | **−0,0022** | 54,9% / 36,9% | 512/512 · 512/512 |
| Sem malha | `6D_TS` | 0,6058 | **0,5835** (3484 ms) | 0,5923 (4387 ms) | +0,0088 | 43,6% / 48,0% | 512/512 · 512/512 |
| Sem malha | `12D_ELM` | 0,6512 | **0,6417** (4346 ms) | 0,6461 (5823 ms) | +0,0045 | 51,2% / 44,9% | 512/512 · 511/512 |
| Sem malha | `20D_ELM` | 0,9335 | **0,9325** (5863 ms) | 0,9359 (7993 ms) | +0,0034 | 54,7% / 43,9% | 512/512 · 511/512 |
| Sem malha | `undamped_6x3_sc1.0` | 0,5698 | 0,5698 (4493 ms) | 0,5698 (5046 ms) | 0,0000 | 0,0% / 0,0% | 502/512 · 472/502 |
| Sem malha | `undamped_6x3_sc0.5` | 0,9482 | 0,7183 (4502 ms) | **0,6755** (5143 ms) | **−0,0429** | 47,1% / 42,4% | 501/512 · 471/501 |

- **Coletor físico (`ControlLab-suite/4`):** [ControlLab_EPI16_Hardware_Suite.html](ControlLab_EPI16_Hardware_Suite.html) (SHA-256 `378fc86d9cdaef56f4679e4ba78c8cbcdbe4ce675c8c5192c12fbdb46332840e`), pronto para abrir diretamente no navegador em ARM Valhall, Qualcomm Adreno e Intel Gen 9; exporta JSON único com `operatorVersion`, `kernelVersion`, `seed`, `config` e `referenceSha`.
- **Medições físicas (`24/12/2026`, 3 GPUs reais):** [hardware/2026-12-24/README.md](hardware/2026-12-24/README.md) — ARM Valhall (`10,95 s`), Qualcomm Adreno 7xx (`8,71 s`) e Intel Gen 9 (`8,13 s`), mesmo `scriptHash`, `0` erros, `1.776/1.776` chegadas (`0` colisões/saídas/timeouts), ganhos de `−4,5%` (`static_flow`) e `−3,3%` (`double_integrator`) vs. coleta de 22/12, casos do artigo 2D/3D em `249–542 ms`, concordância `0,00e+0` em 5/10 casos (`max − min = 2,93e−3` em `flow2d_obstacle_energy`).
- **Regressão e F9:** 13/13 regressões PASS (`0` erros/avisos, incl. `epi11_guards` com `leakedBuffers = 0`). Parecer independente F9 (`f9-integration-qa`): **`accepted`** (10/10 Apêndice E, 24/12/2026). `production_enabled: false` mantido.

### WP-EPI-17 a WP-EPI-19 (N0–N2 · Arquivo Congelado e Seletor em Malha Fechada com Memória, 24/12/2026)

Referência científica somente-leitura: `kozttah/pesquisa@71a1c6142db488a1c22bd2027850a25baea196f0` (`Agentic Developments/ControleOtimo_EPI_MEPI/neon_epi_mono/`) + adendo de guardas estritas contra `NaN`, dimensão errada e reinicialização de horizonte. O treino WebGPU FP32 e `evaluateTestSetF64` (EPI-16) permanecem intactos.

- **`WP-EPI-17` (N0 — Paridade & Guardas, `92ba1222`, F9 `accepted` 10/10):**
  - Módulos: `mono_archive_oracle.mjs`, `strict_rollout.mjs`, `verify_mono_oracle.mjs`, evidência `epi17-results.json`.
  - Oráculo escalar determinístico (1.024 origens e $x_0 = 2{,}75$) idêntico a `kozttah/pesquisa@71a1c614`; guardas de estado/ação/peso `NaN`, `Infinity`, `state_dim_mismatch` e `action_dim_mismatch` retornam `status: "invalid"`, `cost: null`; horizonte restante em `coupled_6x2` partindo de `(0.5,...,0.5)` com `u=0`: `16` passos `timeout` vs. `80` passos `arrived` em 51 passos (`J = 2,682703`, dif `f32` `1,95e−7`); paridade `evalBasisFP32`/`evalPolicyStrictF32` em `elm` (`4,51e−8`) e `ts` (`5,73e−9`).
- **`WP-EPI-18` (N1 — Arquivo Reduzido e Congelado `epi-mono-archive/1`, `a4d84bb5`, F9 `accepted` 10/10):**
  - Módulos: captura optativa `captureArchiveSnapshot = false` em `meshfree.mjs` (no-op estrito quando desligada, `maxThetaDiff = 0`), `mono_archive.mjs`, `epi18_archive.html`, evidência `epi18-results.json`.
  - Partição max-min (`maxRegions = 8`, `minOccupancy = 8`, ocupações `23..119`, soma `465`), deduplicação funcional (64 origens, `1e−5`), exclusão de campeãs históricas, sondas constantes e candidatos inválidos/com saída. Extrai 4 atores distintos em `coupled_6x2` ELM (`C, S8, S4, S2`) e TS (`C, S8, S4, S10`), com recarga JSON bit-exata (`maxChampCostDiff = 0`, 64/64 chegadas) e guardas contra mistura de base, amostra insuficiente e pesos `NaN`.
- **`WP-EPI-19` (N2 — Seletor em Malha Fechada com Memória, F9 `accepted` 10/10):**
  - Módulos: `closed_loop_selector.mjs`, `epi19_selector_n2.html`, evidências `epi19-n2-results.json` e `epi19-per-origin.json` (512 origens inéditas, `testSeed = 917333`, `substeps = 4`, `staySteps = 6`).
  - **Guardas no seletor:** `horizon16Champ` (`timeout` em 16 passos), `horizon16Memory` e `horizon50Memory` (`timeout: no_feasible_continuation`), `horizon80` (`arrived` em 51 passos), `nanState` (`invalid`).
  - **Desigualdades exatas:** **0 violações** de `memory <= champ` e `switch <= fixed` em `f64/512`, `f32/128` e `substeps = 8` (12 origens críticas, `maxSub8Sub4CostDiff <= 2,44e−10`).

| Caso (`coupled_6x2`, 512 origens) | `champ` | `origin` (pioras) | `region` (pioras) | `duel` (pioras) | **`memory`** (melh / **pior**) | `fixed` | **`switch`** (vs C / vs fixed / **pior**) | Acordo `f32`/`f64` (128) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **ELM** `[C, S8, S4, S2]` | 0,579611 | 0,574649 (48) | 0,577098 (84) | 0,562323 (11) | **0,560944** (318 / **0**) | 0,555670 | **0,553440** (426 / 227 / **0**) | 100% (`1,61e−7`) |
| **TS** `[C, S8, S4, S10]` | 0,582227 | 0,578425 (47) | 0,579249 (81) | 0,568989 (8) | **0,566680** (385 / **0**) | 0,563350 | **0,561794** (448 / 257 / **0**) | 99,22% (`9,13e−5`) |

- **Observação honesta de permanência:** todas as 7 modalidades alcançaram `512/512` chegadas e `512/512` permanência tolerada; em ELM `switch`, `stayStrict = 511/512` (1 origem saiu do raio estrito durante os 6 passos extras mantendo-se no raio tolerado, pois o seletor minimiza o custo até a chegada).
- **Reprodução:** `node tests/performance/epi_webgpu/verify_mono_oracle.mjs` (N0) e abrir `epi18_archive.html` (N1) / `epi19_selector_n2.html` (N2) via servidor HTTP local em navegador com WebGPU.

### WP-EPI-20 a WP-EPI-22 (N3–N5 · Críticos FP32, Evolução Regional, Escala 12D/20D e Suíte Física `ControlLab-suite/5`, 24/12/2026)

- **`WP-EPI-20` (N3 — Críticos FP32, Triagem e Confirmação, `b172c731`, F9 `accepted` 10/10):**
  - Módulos: `critic_selector.mjs`, `epi20_critic_n3.html`, evidência `epi20-n3-results.json`.
  - Críticos FP32 recalculados sobre os atores arquivados (`buildProjectionMatrix` + `evalBasisFP32`). Críticos puros (`*_critic`, marcados `approximate: true`) aceleram `16–17×`, mas apresentam inversões par-a-par de `37,6%` (ELM) e `47,0%` (TS) e `69–162` regressões vs. `C`. Já **triagem por crítico FP32 + confirmação por simulação (`*_screen`)** obtém **0 violações** contra `C` em `f64/512` e `f32/128`, reduz consultas em **75%–87%** e acelera **3,1×–5,2×** (`switch_screen`: ELM `0,564002` com `215` melhoras / `0` pioras; TS `0,570195` com `196` melhoras / `0` pioras).
- **`WP-EPI-21` (N4 — Evolução Regional com 3 Papéis, `74488480`, F9 `accepted` 10/10):**
  - Módulos: `regional_evolution.mjs`, `epi21_regional_evolution.html`, evidência `epi21-n4-results.json` (`meshfree.mjs` EPI-16 preservado como `epi16_control`).
  - Em `coupled_6x2` ELM (`seed = 12345`, 5 braços com `11.008` rollouts exatos cada): o filtro estrito `eta <= 0,01` teve **0 promoções** da campeã (`0,597495` vs. `0,579611` no EPI-16), mas gerou arquivos mais ricos (5–8 atores vs. 4) que **superaram o EPI-16** em `memory` e `switch` com `0` violações (`Top_cool`: `switch = 0,546077`; `Perm8_cool`: `0,547075`; `R8_det_T0`: `memory = 0,558067`, `switch = 0,548818`; `R8_cool`: `0,548890` vs. EPI-16 `memory = 0,560944`, `switch = 0,553440`). O papel da geometria (`R8` vs. `Top`/`Perm8`) permanece aberto para validação multi-semente.
- **`WP-EPI-22` (N5 — Escala 12D/20D/6D sem Amortecimento e Coletor `ControlLab-suite/5`, F9 `accepted` 10/10):**
  - Módulos: `epi22_scale_n5.html`, `epi22-n5-results.json`, `pack-n5-suite.mjs` e [ControlLab_EPI_N5_Hardware_Suite.html](ControlLab_EPI_N5_Hardware_Suite.html) (HTML SHA-256 `35182f5918859efceae60c36482031b5b98c91b708f849d9d9ee4df439f2c0f6`, `scriptHash` `c9d93a050eca87b98ef2d3864184ea99f870a9ac14a4bf68ff1aac8268b4f476`, `status = complete`, `0` erros/avisos).
  - **0 violações** em `f64/256`, `f32/64` (`100%` de acordo em `memory`, `maxDiff <= 3,08e−7`) e `substeps = 8` (`maxDiff <= 1,57e−10`):
    - **`coupled_12x4` ELM** (3 atores, 270 KB): `champ` `0,643666` → `memory` **`0,627991`** (`−2,44%`, 154 melh / 0 pior) → `switch` **`0,624631`** (`−2,96%`, 189 melh / 0 pior) → `switch_screen` `0,634801` (85 melh / 0 pior).
    - **`coupled_20x4` ELM** (5 atores, 334 KB): `champ` `0,942220` → `memory` **`0,936446`** (125 melh / 0 pior) → `switch` **`0,925579`** (`−1,77%`, 204 melh / 0 pior) → `switch_screen` `0,938923` (81 melh / 0 pior).
    - **`undamped_6x3` ELM** (`sc1.0`: `0,529178`, `250/256`; `sc0.5`: `0,609994`, `249/256`): o filtro de segurança rejeitou todos os especialistas com saída do domínio e manteve apenas `C` (`1` ator, `0` violações).
  - **Medições físicas N5 (`24/12/2026`, em andamento):** [hardware/2026-12-24-n5/README.md](hardware/2026-12-24-n5/README.md) — **ARM Valhall** concluído (`31,63 s`, `fallback: false`, `0` erros, `0` violações em `f64`/`f32`/`screen` nos 6 casos; treino WebGPU FP32 `0,84–1,48 s`, `switch_screen` `3,94×–6,56×` mais rápido que `switch`); Adreno 7xx e Intel Gen 9 pendentes.

### WP-EPI-23 (N6 · Piloto Isolado de Prévia da Bancada e Pacote de Coordenação, 26/12/2026)

- **Escopo e isolamento (`F9 accepted` 10/10 Apêndice E):** preparação integral da camada de prévia dentro de `tests/performance/epi_webgpu/` sem alterar `web/worker/`, `web/features/`, `contracts/schemas/`, `PROJECT_STATE.json`, CI, Rust/Python ou `stable`; `production_enabled: false` mantido e imutável.
- **Compilador seguro AST → WGSL + oráculo `f64` (`ast_wgsl_compiler.mjs`):** compatível com `OPCODE_TO_ID` de `control_lab/core/optimal_rust_contract.py` (sem `eval`/`Function`, 7 rejeições adversariais, `cl_sinc_rad`/`cl_cos1m_div_u` com Taylor de 3 termos até `5e−2` + identidade `2·sin²(v/2)/v`, potências inteiras em `[-6, 6]`). Validado em **WebGPU funcional (Chromium/SwiftShader; GPU física pendente)**: `meshlessThermalExample` (`223` nós AST, `maxRhsDiff = 3,53e−7`, `maxCostDiff = 7,41e−8`), `trigNear` (`3,55e−8`), `trigMacro` (`1,31e−4`, norma WGSL `sin`), `leakedBuffers = 0` medido pós-`finally`.
- **Persistência `.ctrlab` v1.0.0 (`ctrlab_archive_io.mjs`):** ZIP STORE (`Object.create(null)`) com `manifest.json` conforme `contracts/schemas/ctrlab_manifest.schema.json`, cobertura SHA-256 1-para-1 obrigatória (rejeita bypass `hashes: {}`, adulteração de 1 byte e path traversal incluindo `\` e `:`), interoperabilidade validada em Python via `zipfile.ZipFile.testzip()` + SHA-256 e replay pós-reabertura bit-exato (`maxRoundtripDiff = 0`, `0` violações).
- **Sessão cancelável com fallback tipado (`workbench_preview_session.mjs`):** rejeita software/SwiftShader (`software_adapter_rejected`) e adaptador não identificado (`adapter_unidentified`) sob `requirePhysicalGpu: true`, suporta `AbortSignal` entre estágios (`cancelled_at_after_train`, `deviceDestroyed = true`) e registra o mapa de superfícies compartilhadas em [INTEGRATION_PROPOSAL.md](INTEGRATION_PROPOSAL.md).
- **Reprodução:** `node tests/performance/epi_webgpu/verify_n6_node.mjs` e `epi23_n6_workbench_pilot.html` (evidência `epi23-n6-results.json`, `consoleWarnings = 0`).

### WP-EPI-24 (Treinamento EPI com Dinâmica Personalizada AST → WGSL e Interoperabilidade Científica, 26/12/2026)

- **Diagnóstico da lacuna fechada (`F9 accepted` 10/10 Apêndice E):** na base `a5f0afe`, `workbench_preview_session.mjs` ainda selecionava `MESHFREE_PROBLEMS[problem]` e `meshfree.mjs` embutia a dinâmica fixa `MESHFREE_COMMON`. Em `WP-EPI-24`, o contrato `epi-user-problem/1.0` ([user_problem_contract.mjs](user_problem_contract.mjs)) injeta diretamente `user_rhs` e `user_cost_rate` gerados por `ast_wgsl_compiler.mjs` nos kernels `evalPipe`, `switchPipe`, `switchChildrenPipe` e `auditPipe` de [meshfree.mjs](meshfree.mjs) (`MESHFREE_USER_AST_KERNEL_VERSION = "epi24-user-ast-bellman-envelope-v1"`), propagando o modelo do usuário também por [strict_rollout.mjs](strict_rollout.mjs), [mono_archive.mjs](mono_archive.mjs), [closed_loop_selector.mjs](closed_loop_selector.mjs), [critic_selector.mjs](critic_selector.mjs), [workbench_preview_session.mjs](workbench_preview_session.mjs) e `.ctrlab`.
- **Normalização físico ↔ normalizado e rejeições explícitas:** a base compartilhada e os operadores evolucionários operam em coordenadas normalizadas `[-1, 1]^d` / `[-1, 1]^m`, enquanto `step_rk2`, `cost_rate_fn`, domínio e alvo avaliam estritamente em coordenadas físicas (sem supor origem, `[-1,1]`, `u_eq=0` ou `chainMode`). Rejeita explicitamente (`RangeError`): alvo `point_lqr`, alvo fora do domínio, `nominal_action` fora dos limites, limites invertidos, diagonais negativas em `Q`/`R`, custo negativo no ponto nominal e conflito `userProblem + problem` (guarda anti-fallback silencioso).
- **Validação ponta a ponta (Testes A–G, Chromium/SwiftShader funcional — NÃO GPU física; [epi24-results.json](epi24-results.json)):**
  - **A (`coupled_6x2_ast` vs built-in):** `dynamicSource = "user_ast_wgsl"`, GPU Bellman vs manual FP64 `maxBellmanQDiff = 5,55e−8`, malha fechada vs manual FP64 `1,11e−16`, `32/32` chegadas.
  - **B (`workbench_thermal_6x2`, 6 zonas não lineares da bancada, fora de `MESHFREE_PROBLEMS`):** `8/8` gerações aceitas; nas 6 condições iniciais canônicas da bancada o custo físico médio caiu de **`1,7562`** (nominal inicial) → **`0,6394`** (campeã `C`, `−63,6%`) → **`0,6033`** (`switch_screen`, 4 atores `[C, S7, S1, S6]`); `48/48` chegadas e `48/48` `stayStrict` no conjunto independente, `0` violações, `.ctrlab` `maxRoundtripDiff = 0`, GPU Bellman vs manual FP64 `3,89e−8`.
  - **C (`asymmetric_off_origin_4x2`):** limites assimétricos `[2,10] × [−4,8] × [1,7] × [−3,5]`, equilíbrio `(6,2,4,1)`, `u1 ∈ [−2,6]`, `u2 ∈ [0,8]`, `nominal_action = [2,4]`: `5/8` gerações aceitas, `6` atores, `48/48` chegadas, detecção explícita de saída de domínio (`x1 = 1,5 < 2`), GPU Bellman vs manual FP64 `1,34e−7`, `.ctrlab` `maxRoundtripDiff = 0`.
  - **D, E, F e G:** custos distintos (tempo mínimo vs quadrático pesado, `physCostDiff = 0,859`), mesma dimensão `4×2` com parâmetros dinâmicos distintos (`1,181` vs `0,386`), alterações isoladas de dinâmica (`ΔJ = 0,393`, `Δθ = 10,63`) e de custo (`ΔJ = 0,881`, `Δθ = 8,38`) com hashes WGSL distintos e `0` `validMismatches`/`actionChoiceMismatches` frente às referências FP64 manuais, e rejeição de conflito `userProblem + problem`.
- **Intercâmbio científico independente (`epi-mono-scientific-export/1`, [scientific_interchange.mjs](scientific_interchange.mjs)):** JSON portátil independente de `.ctrlab` contendo definição simbólica completa (inclusive para benchmarks internos), normalização, limites, alvo, custo, integrador, parâmetros da base e pesos FP32 com `ieee754Hex` bit-exatos, críticos FP32, regiões/líderes, regras de desempate, sementes, proveniência (`campaignKind: "fresh_retrain_epi24"`, `reproducesHistoricalPhysicalBitForBit: false`, `referenceSha: "a5f0afe6de67ce84a26542bfcd710fea1be717b1"`) e 8 `referenceVectors`.
  - **6 arquivos congelados em `exports/`:** `coupled_6x2_elm.json` (4 atores), `coupled_6x2_ts.json` (5), `coupled_12x4_elm.json` (3), `coupled_20x4_elm.json` (5), `undamped_6x3_elm.json` (1 ator `"C"`, 13 especialistas filtrados por saída na seleção) e `workbench_thermal_6x2_elm.json` (4 atores, `user_ast`).
  - Validados 6/6 por reimportação JS (`verifyScientificExportEquivalence`, `maxCostDiffF64 <= 1,11e−16`) e pelo oráculo independente em **Python puro** ([verify_epi24_python_oracle.py](verify_epi24_python_oracle.py), `maxActionDiffF64 <= 1,44e−15`, `regionMismatches = 0`).
- **Coletor físico portátil (`ControlLab-suite/6`):** [ControlLab_EPI24_Hardware_Suite.html](ControlLab_EPI24_Hardware_Suite.html) (gerado por [pack-epi24-suite.mjs](pack-epi24-suite.mjs), `265.361 B`, HTML SHA-256 `c975030649a59d70cf1ae328e818a4b67a88ccc297e701a4ea90dcb21babfbe1`, `scriptHash` `3f7ab449ec8e676ea87a0f5270ef8400359ab10ae2314d6f6331398755840bd5`), com seleção **Bateria Rápida** vs **Bateria Completa**, distinção explícita de adaptador software/emulado e adaptador não identificado, paridade bit-exata do PRNG Mulberry32 vs módulos ES (`B1_PRNG_PARITY_BIT_EXACT = True`) e download em **pacote ZIP único** (`device_results.json` + `exports/*.json` + `ctrlab/*.ctrlab`, validado por `zipfile.ZipFile.testzip() == None`).
- **Medições físicas `WP-EPI-24` (`26/12/2026`, 3/3 GPUs concluídas):** [hardware/2026-12-26-epi24/README.md](hardware/2026-12-26-epi24/README.md) — **ARM Valhall** (`30,82 s`), **Qualcomm Adreno 7xx** (`23,76 s`) e **Intel Gen 9** (`36,97 s`), todas `fallback: false` em bateria completa com `0` erros e `0/0/0` violações nos `21/21` casos (AST→WGSL `maxRhsDiff <= 4,51e−7`; treino AST personalizado `workbench_thermal_6x2_elm` em `1,14 s` / `0,96 s` / `0,77 s` e `asymmetric_off_origin_4x2_elm` em `1,24 s` / `1,02 s` / `0,97 s`; amplitude `0,00e+0` em 4/7 casos e `≤ 1,63e−6` em outros 2; `21/21` `.ctrlab` e `21/21` exportações científicas validadas em Python puro).
- **Reprodução:** `node tests/performance/epi_webgpu/verify_epi24_node.mjs`, `python3 tests/performance/epi_webgpu/verify_epi24_python_oracle.py`, `epi24_user_dynamics.html` e `ControlLab_EPI24_Hardware_Suite.html`.

### WP-EPI-25 (Refinamento dos Seletores, Permanência e Interoperabilidade Científica, 26/12/2026)

- **Escopo e preservação:** mantém integralmente intactos EPI-16 (`bellman_envelope`), treino ELM/TS-RBF, evolução regional opcional (`regional_evolution.mjs`), regra de admissão global no arquivo principal (§2.8), AST → WGSL, `.ctrlab`, exportações `epi-mono-scientific-export/1`, resultados históricos e coletores `ControlLab-suite/1..6`.
- **Reutilização de continuações e poda antecipada exata (`switch_opt` em [closed_loop_selector.mjs](closed_loop_selector.mjs) e [strict_rollout.mjs](strict_rollout.mjs)):**
  - Memória e cache de continuação isolados por trajetória (`predictedStates`, `predictedActions`, `stageCosts`, `remainingCosts` por soma reversa sem erro de subtração, horizonte restante, fingerprints zero-alocação de `spec`, `basis`, pesos do especialista e configuração).
  - Invalidação automática verificada para divergência de estado/perturbação, alteração de modelo (`dt`), alvo, custo, horizonte, base e pesos do especialista.
  - Poda antecipada exata habilitada exclusivamente quando a não-negatividade de custo de etapa é estabelecida matematicamente (`canEstablishNonNegativeStageCost`: `minimum_time`, quadrático com `constant >= 0` e `Q, R` simétricas semidefinidas positivas por Cholesky, e built-ins com `costParams >= 0`; automaticamente desabilitada em custo simbólico arbitrário e quadrático indefinido). Ordenação opcional por críticos FP32 sem eliminar candidatos.
  - **Equivalência e desempenho ([epi25-results.json](epi25-results.json)):**
    - Reprodução N4 (`R8_cool_eta001`, 6D ELM, 512 origens): **`0/512` divergências** vs `switch` (`maxCostDiff = 0`), **`4.766` continuações reutilizadas**, **`8.199` podas antecipadas**, redução de **`325.879 → 278.722`** períodos integrados (`−14,47%`).
    - Nos 6 arquivos congelados do EPI-24 (aquecimento + 3 repetições, `0` divergências em 6/6): `switch_opt` acelerou `1,04×–1,40×` (`coupled_12x4`: `1,40×` e `−27,61%` períodos; `coupled_20x4`: `1,20×` e `−20,73%`; `workbench_thermal`: `1,15×` e `−13,04%`).
    - **Comparação `fixed` vs `switch_screen`:** `fixed` superou `switch_screen` em custo médio em **5/5 casos multi-atores** (`coupled_6x2_elm`, `coupled_6x2_ts`, `coupled_12x4_elm`, `coupled_20x4_elm` e `workbench_thermal_6x2_elm`), capturando **86,0%–93,7%** do ganho do chaveamento completo em **2,3×–10,3×** menos tempo — fundamentando `fixed` como modo econômico padrão para simulação determinística nominal no WP-EPI-26.
- **Permanência opcional na decisão (`permanenceMode: "arrival_only" | "arrival_with_stay"`):**
  - Na modalidade B (`arrival_with_stay`), a verificação de permanência (`staySteps`, `stayLevel: "strict" | "tolerated"`, `stayCostInclusion: "admissibility_only" | "include_in_objective"`) participa diretamente da viabilidade de cada candidato no seletor (`asymptoticInvarianceCertified: false`; `terminalControllerHook` reservado).
  - **Reprodução da origem 289 de N4 (`Validacao_EPI.md` §3):** `C` chega em 21 passos (`J = 1,111707`, `stayStrict = true`); `switch` (`arrival_only`) chega em 13 passos (`J = 0,738613`, `stayStrict = false`); `switch` / `switch_opt` (`arrival_with_stay`) obtém **`J = 0,740640`** com `stayStrict = true`, atingindo **`512/512` permanências estritas** na bateria completa com acréscimo médio de apenas **`+3,96e−6`**.
- **Métricas corrigidas ([selector_metrics.mjs](selector_metrics.mjs)):** cronômetros uniformes, razões de velocidade pré-arredondamento (`computeRawSpeedup`), precisão explícita (`fp32_native_gpu`, `fp64_reference`, `fp32_partial_emulation`), falhas de naturezas distintas (`exit` vs `timeout` vs `invalid` vs `infeasible_continuation` vs `arrived_no_stay`) jamais classificadas como empate, separação de alterações iniciais vs trocas posteriores e substituições iniciais vs promoções geracionais, denominadores condicionais explícitos, latência `p50/p95/max` por passo e variação total do controle.
- **Interoperabilidade científica Grupos A–E (`epi-mono-scientific-export/2` e ZIP `epi-research-bundle-zip/1`):** preserva `epi-mono-scientific-export/1`, adiciona exportação detalhada com Grupo A (arquivo congelado), Grupo B (população pré-filtros + candidatos rejeitados preservados com motivos/origem/passo/pesos para pesquisa de admissibilidade local §2.8), Grupo C (população inicial, colocação, validação, seleção, teste, hiperparâmetros e sementes), Grupo D (traços passo-a-passo com subconjunto configurável de origens) e Grupo E (proveniência completa, `reproducesHistoricalPhysicalBitForBit: false`). Validado em Python puro por [verify_epi25_research_export.py](verify_epi25_research_export.py) (`239` passos verificados, `maxActionDiffF64 = 0`, `regionMismatches = 0`, ZIP `1.392.282 B` com SHA-256 1-para-1; **F9 `accepted`** 10/10 Apêndice E).
- **Reprodução:** `node tests/performance/epi_webgpu/verify_epi25_node.mjs` e `python3 tests/performance/epi_webgpu/verify_epi25_research_export.py tests/performance/epi_webgpu/exports_v2/n4_r8_coupled_6x2_elm_research_v2.json`.

### Medições físicas pós-EPI-15

[Comparação de três GPUs e JSONs originais de 22/12/2026](hardware/2026-12-22/README.md) · modo avançado, dois casos adaptativos e quatro sem malha.
