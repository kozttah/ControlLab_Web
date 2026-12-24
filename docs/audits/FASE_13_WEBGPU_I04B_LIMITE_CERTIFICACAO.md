# Fase 13 — I04B: limite da certificação mista WebGPU (parecer F9)

**24/12/2026 UTC. Diagnóstico não normativo, sem aceite.** Base de produto: `40ff7c4c47970ed9aa426716dfd7402049c5d1e3` (I04A aceito). O ADR-WG-P13 exige comparação exata com a VI Python f64 no shape original, incluindo a queda escalar de um slot integral, e prova de trabalho intensivo efetivamente dispensado em perfil representativo. Este diagnóstico não altera a fila, critérios de aceite, histórico, UI, Automático, stable ou a frente EPI. Nenhum kernel WebGPU produtivo foi executado; não há benchmark físico.

## 1. Rejeição de slots inteiramente inválidos: resultado negativo

F9 envolveu a chamada **original** `BatchObjective.evaluate` para observar a máscara de admissibilidade retornada, preservando argumentos, formas, ordem e resultados. Executou `train_harmonic_vi(..., critic_only=True)` de seis configurações já registradas, com seus pontos, sementes, modelos, topologias e critérios originais. Os corpos das funções de fixture foram obtidos diretamente do código histórico (AST), sem modificar os parâmetros. Um certificado de invalidade integral só pode dispensar um slot cujo resultado original não tenha nenhuma linha válida.

| Perfil (custo unitário, sem GN) | Treino/validação; épocas; seed | Slots originais | Avaliações lógicas | Slots inteiramente inválidos |
|---|---:|---:|---:|---:|
| COV VANT 6×2 | 137/14; 3; 9 | 88 | 3.628 | 0 |
| COV anel 12×4 | 137/14; 3; 9 | 228 | 6.837 | 0 |
| COV anel 20×8 | 137/14; 3; 9 | 540 | 11.566 | 0 |
| PERF VANT 6×2 | 1.536/96; 2; 0 | 304 | 29.472 | 0 |
| PERF anel 12×4 | 1.536/96; 2; 0 | 1.512 | 56.352 | 0 |
| PERF anel 20×8 | 1.536/96; 2; 0 | 4.220 | 94.611 | 0 |
| **Total** | | **6.892** | **202.466** | **0** |

As seis execuções terminaram. O resultado exclui a economia por rejeição de slots inteiros nesses perfis, mesmo se o certificado de domínio fosse perfeito. Não exclui outros problemas ou uma certificação de dominância entre ações. Excluir apenas linhas e reagrupar o restante não é equivalente: a dimensão na BLAS e a exceção em uma única linha podem mudar o caminho de referência para todo o slot.

### Teto ideal de omissão por dominância (oráculo, não solução)

Um segundo levantamento do produtor, reproduzido integralmente por F9 com os mesmos resultados (sem alteração dos parâmetros), executou todos os slots originais e identificou o vencedor final por linha em cada grupo, respeitando o desempate e o incumbente da descida. Contou slots que não contêm nenhum vencedor final; isso é o teto ideal de eliminação integral por dominância de candidatos dentro desses grupos, conhecido *a posteriori*, não um critério utilizável para selecionar sem a referência.

| PERF original | Slots sem nenhum vencedor final / total | Linhas desses slots / total | Slots que nunca melhoraram o incumbente |
|---|---:|---:|---:|
| VANT 6×2 | 0/304 | 0/29.472 (0%) | 0 |
| Anel 12×4 | 129/1.512 | 4.684/56.352 (8,31%) | 12 |
| Anel 20×8 | 1.306/4.220 | 29.316/94.611 (30,99%) | 677 |

O limite de contagem varia muito por perfil; o VANT não admite nenhuma eliminação integral por essa estratégia. Se cada avaliação fosse igualmente cara e a omissão gratuita (hipótese apenas ilustrativa), a razão de contagens do anel 20×8 seria 1,45×. Isso **não** é teto temporal: os slots reais têm custos heterogêneos, com distintas máscaras, formas e caminhos. O oráculo de contagem não é usado na escolha do slot do testemunho adiante.

## 2. Certificação de dominância: testemunho positivo isolado

F6 propôs uma prova de logit por intervalos inteiros diádicos (80 bits fracionários, acumulador explicitamente limitado), incluindo erro adverso de produtos, somas e FMA em f64, restrição de dimensões e limites de faixa. Os limites de ReLU são propagados pelas camadas; não se supõe monotonicidade bitwise do sigmoid. Para a versão específica de SciPy cujo loop expit chama função escalar por elemento, enumeram-se **todos** os binary64 possíveis no intervalo de logit (ou recusa-se intervalo muito largo). A composição harmônica recebe um limite inferior por aritmética com arredondamento externo. A prova é condicional ao modelo de aritmética e percurso de runtime verificados: o produtor verificou arredondamento ao mais próximo e assumiu redução f64 convencional para o OpenBLAS pinado, sem comprovação de todas as variantes de instruções. Não é um teorema universal sobre BLAS ou bibliotecas sigmoid.

F9 repetiu o diagnóstico de F6 em CPython, NumPy 2.3.5 / SciPy 1.17.0. Configuração original PERF 20×8, seed 0, 1.536 pontos, 96 de validação, 2 épocas, redes 14×14, batch Adam 64, dt 0,18, um subpasso. Trata-se do primeiro grupo inicial natural, **antes da primeira atualização Adam**, com a inicialização do crítico intacta. Não é um crítico pós-treinado e não se observou a frequência de omissões ao longo de épocas.

O simulador CPU de proposta FP32 indicou que o slot nominal 0 de 23 linhas do primeiro grupo de 17 slots não continha vencedor. A indicação não autorizou a decisão. O diagnóstico avaliou os outros 16 slots pelo caminho f64 original e construiu limites para o slot proposto: endpoints exatos batch e escalar, 36 intervalos de crítico, 73.182 entradas expit enumeradas. Todos os limites admitiram a decisão de descarte segundo o desempate original (estrito para candidato anterior, não estrito para posterior). Só **após** a prova, uma execução separada do slot originalmente omitido verificou o resultado: 18 linhas admissíveis, nenhum vencedor perdido, todos os resultados efetivamente admissíveis acima dos limites e margem mínima 0,00307178010808995. Essa execução do oráculo não foi computada como trabalho da candidata.

Isto reproduz uma possibilidade matemática condicional de dispensar uma operação intensiva f64 em um slot natural, não a integração da operação no mecanismo de retomada do treinamento. A experiência emite prova local e depois consulta o oráculo para falsificação; não executa uma época inteira com omissões e não apresenta paridade de história de treinamento sob essa nova regra. A proposta foi simulada em CPU, não em GPU, e não há omissão efetiva na rota de produto.

## 3. Custo de certificação: limite prático

Cronômetros diagnósticos de uma execução F9 (ms), não benchmark padronizado: estimativa do hint FP32 em CPU 37,67; preparação 0,81; prova 79,94; outros 16 slots f64 147,68; replay integral do slot omitido 9,18. A prova isolada custa cerca de **8,7×** o replay que evitaria, mesmo sem o hint. O teto ideal do primeiro grupo, se a omissão fosse gratuita, é aproximadamente **1,06×** (156,86/147,68); não é teto para outras configurações ou para uma estratégia melhor. Neste diagnóstico, a soma dos outros slots, preparação, prova e hint é cerca de 266 ms, versus a soma dos slots f64 de 157 ms. Essas somas não são um ensaio emparelhado de duas rotas completas e não qualificam nenhum motor.

Instrumentação F9 em três novas execuções com verificação do binário expit previamente aquecida (ms, faixas observadas):

| Componente | Faixa |
|---|---:|
| Prova completa | 68,12–68,37 |
| Endpoint escalar original por linha | 49,23–49,84 |
| Intervalos inteiros da rede | 13,36–13,93 |
| Enumeração expit (73.182 valores) | 1,98–2,00 |
| Limite inferior da composição | 0,29–0,37 |
| Replay integral do slot | 8,99–9,42 |

O custo dominante é reconstruir a trajetória escalar obrigatória por causa da possível queda do slot todo. Mesmo zerando o custo da aritmética inteira, sigmoid e hint, a etapa escalar isolada permanece mais de cinco vezes mais cara que o replay do slot. Estes valores são de processos CPython locais, não do Worker, não incluem WebGPU, transferência, partida fria, memória ou solução completa. A primeira medição sem pré-aquecimento do verificador de biblioteca é mantida separada das três observações aquecidas; não há inferência a partir de uma GPU física.

## 4. Identidades e rastreabilidade

Base e arquivos históricos SHA256:
- `tests/performance/meshless_worker_perf.py`: 611abcb856968b7eab819aa14db54087406b62f9c2467c58893eebedd6975d92.
- `tests/performance/test_rust_cov_profiles.py`: 5b78b4a085b387a58e049559a2d5afdc760b9b381166a5b688057010063e846a.
- `docs/audits/FASE_13_PERF_RUST.md`: cdb28436e0a6e34af3cb14eb1eb3ab281aea335908f51ca7da2234e1d7ba7aea.
- `harmonic_batch.py` aceito I04A: aaee11fa170dcb7c1ab1fac9354f7523e449ae4a608fc6ff7142928e4e7e1961; `webgpu_batch_continuation.py`: 4e721fa384951addb970b50c8c9d2a901e95ae111a78dbacd3dc943beb6f6b40.
- Artefato de prova experimental F6 (não integrado à main): `webgpu_critic_bound.py` SHA256 c1dc638c5ad146ab8095beceba21b28852f1da47d91883c36742b298b3b99296; diagnóstico de F6 SHA256 36ce42ecb9077ff126c9a0014d3ffe6574865eb65e5d12d4188145807253fe3b. Binário `_special_ufuncs` verificado pelo protótipo: 6dfa3fcabac8d89d15df4f005b667741841dd9054713bbca93267f5249d2fb57. O hash e a enumeração são do runtime CPython em questão, não constituem prova de Pyodide.
- Reprodução empacotada F6 posterior (arquivos de diagnóstico sem integração): TAR.GZ SHA256 534d294acf0c9c8ff2ad47120c5c824b7dfc2fc2ebb7987f4498c7fd0bdb9b54; script de teto ideal SHA256 b080c688eb2d7330b12cb55e356a230fd63f79cda1036a9da7fde38e6489821d, prova inteira ce547fa4ae0b9d68de92a639ebc52ed246a60b19dbd0b3fa8948c125cf7585bb, teste de limite df424cbc4ba315dc01440e10a875466b20d67a482ab60ad59ea04f42a5d8121f. O produtor verificou round-to-nearest e registrou cinco repetições isoladas, com custo da prova entre 7,7 e 8,2 vezes o slot omitido; não são medições emparelhadas da rota produtiva.
- Instrumentações F9 independentes para as configurações COV e PERF: SHA256 e0fac8fd5e31a4b95e1422bec941f9d826c49175f33ce74770c81d96eaa4abe3 e eba4a9d625cb8366b0063af7529c0c95f3689d817c2009bf00500f50d2193367. Instrumentação temporal aquecida SHA256 a11d462f88d4d36c8332cff51f14b710d5401255e0fedde637aafbfbf156e087.

DTO canônico tipado do testemunho 20×8 (JSON ordenado compacto) SHA256 a523bc0e3ffa7470db02c15bac244211084173c6c24643591554c6565c9044b7. Snapshot do crítico 9dff142b787c26f74ce84b0ee886db90da037378888145b118dc19efbc24f76b. Grupo inicial, bloco zero, ordinal zero: índices (23,), i64, hash 632d419b42ca8862d252d5d083a4e61b18906b9eef31d2098744b69fd8ca9726; estados (23,20), f64, hash 29dcebb79e1d43d0967c8e2ec31688995159282bcffd57d41f326f8d95ef8ead; comandos (23,8), f64, hash 9232cc04ab27b5a912314608cd84190ca7954206063f2706b393f80d0e74ff3f (bytes little-endian). Identidades são das entradas originais, não de pesos quantizados artificialmente.

## 5. Parecer e disposição recomendada

**I04B não aceita.** Há evidência científica parcial promissora, mas não demonstra uma rota intensiva produtiva qualificável: o certificado depende de modelo BLAS/f64 e loop expit verificados para o processo CPython, não do binário WASM; falta prova de runtime e adversários completos e execução de treinamento com omissões, e o custo observado inviabiliza o mecanismo atual. I04C–E e I05 permanecem dependentes do gate. Não é conclusão de impossibilidade geral do WebGPU.

Para prosseguir sem relaxar a referência exata, a prioridade lógica seria certificar, num subconjunto real de modelos, que a avaliação batch integral não pode cair no caminho escalar (limites formais de todas as operações, adjuntos, finitude, domínio e formas; recuperação integral quando a prova falhar). Isso dispensaria a reconstituição escalar custosa. Depois avaliar um verificador inteiro nativo e o exato runtime expit/BLAS no WASM, mantendo a prova e os testes de produção; sua viabilidade e ganho não estão demonstrados. Requer reformulação arquitetural e avaliação incremental do custo. Outra possibilidade seria definir, **somente mediante decisão explícita do coordenador**, uma trilha experimental separada com tolerâncias científicas especificadas a priori e confronto independente de políticas/valores/trajetórias/estabilidade, sem modificar retrospectivamente a norma f64 ou o Automático. Alternativamente, pausar a frente; preservar I01–I04A e os resultados negativos.

F9 recomenda decisão do coordenador antes de expandir a investigação, sem reduzir trabalho artificialmente nem fixar um algoritmo menos rigoroso como padrão.
