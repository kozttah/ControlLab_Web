# Retenção da última política válida no refinamento adaptativo

## Correção funcional — parecer independente F9

Data: 23/12/2026. Escopo: integração funcional na main, não aceite de release ou de desempenho. A stable não é alterada.

- Candidato: `ad44c0f0d28ae7cbb215e7c8bc79a0ac2cf70087`, árvore `5784e39035e85257592b390c9669487f875eba69`.
- Gate integrado V3: [run 51333229095](https://github.com/kozttah/ControlLab_Web/actions/runs/51333229095), job 158585530425, sucesso. Artefato sanitizado 17663302338, SHA256 ZIP `00d6499885052679166fece24eb8a463c1e56ea6f0d06be7795181156b88b6e8`; recibo `3567c79a264ef5653e0e4a6c2c78666888538812da52f86c29c8f8b71d549a8d`. Manifesto `096c546c24cd556217fe4f786ad0fb74bdd62fdd8d5c6a46e7ea247e309b79b2`, 48 ativos verificados pelo gate. F9 confirmou CRC, lista de sete entradas permitidas, identidade, manifesto e os quatro rosters pseudonimizados; F7/F8 por atestação do verificador in-run.
- Build oficial 13 comandos, 84 F6 + 33 F1 + 19 F7 + 6 F8 + 4 Worker + 2 UI, sem falhas; 19 RPCs no Chromium 151.0.7922.34.

## Comportamento comprovado

F6: último nível estacionário completamente avaliado é preservado em falha tardia numérica ou de recurso; primeira malha inválida continua erro. F1: retorno parcial explícito, geometria/valor/política corretos, sessão e token simuláveis. F7: prazo cooperativo de 105 s com guarda dura de 120 s na malha adaptativa (margem de 15 s, melhor esforço), cancelamento e falhas antes da primeira política continuam tipados. F8: interface distingue resultado parcial de convergência e permite simulação quando o token é válido.

O teste natural em Python, com tolerâncias do parser, preservou exatamente o nível 12 com 57.355 nós ante falha numérica nos indicadores do nível 13. Prazos cooperativos diagnósticos de 10 s preservaram o nível 10 em Python e 12 em Rust, com comparação contra o resultado limitado no mesmo nível, proveniência Rust e rollouts próprios. Antes da primeira política, RESOURCE_LIMIT; entrada inválida, VALIDATION_ERROR; cancelamento, CANCELLED. UI real a 390/1180 px: as duas forçam Python, alteram tolerâncias, deixam o limite de refinamentos em branco e observam envelope 105/120; resultados parciais node_limit e numerical_inconclusive respectivamente, com função valor e simulação.

Não se altera o algoritmo matemático, limites de memória, aceites anteriores nem seleção Automático. Uma interrupção dura do Worker não pode ser garantidamente recuperada; o prazo cooperativo é uma tentativa de concluir antes dela, não uma garantia de latência. Nenhuma alegação de aceleração.

## Release

Parecer F9: aceito integrar os 17 arquivos exatos na main, não autorizado a declarar release concluído por este gate isolado. Exigem-se CI A–G do SHA de integração e manifesto da preview publicada, além da verificação do fluxo da galeria **Sistema acoplado 2D**, adaptativo, Automático, tolerâncias padrão intocadas e limite em branco, com motor efetivo, razão de término e simulação do próprio resultado. Resultado parcial utilizável não equivale a atingir a tolerância adaptativa.

### Verificação do release — 23/12/2026

- [CI A–G](https://github.com/kozttah/ControlLab_Web/actions/runs/51357879918), tentativa 2: 8/8 jobs aprovados. D 660/660 e G 794/794, sem erros, falhas ou skips. A primeira tentativa E falhou apenas no teste Firefox de largura 1180; uma única reexecução específica do job E, sem alteração de teste, prazo ou código, passou. A correção isolou as fixtures Playwright dos testes Worker e UI em dois módulos, preservando o corpo das nove funções; a execução dos seis casos foi confirmada no CI.
- [Pages](https://github.com/kozttah/ControlLab_Web/actions/runs/51386118609) sucesso; preview servindo commit `594b4bc36e17e1acc7424ca377a0a631181896dd`. F9 verificou manifesto público de 48 ativos, SHA256 `096c546c24cd556217fe4f786ad0fb74bdd62fdd8d5c6a46e7ea247e309b79b2` idêntico ao gate V3, incluindo Worker, wheel, WASM, app e service worker; o gate Pages verificou os ativos e identidades dos dois canais. Stable `42a0811792c3f160f73b42e14dbf6de52f88e591` intacta. A identidade dos binários advém do manifesto e da atestação CI/Pages; não se afirma novo hash individual pela rede.
- F7 confirmou em browser real [preview online](https://kozttah.github.io/ControlLab_Web/preview/#tab=optimal_control), galeria Sistema acoplado 2D · custo variável, malha adaptativa 9×9, três ações, dt=.125, Automático, tolerâncias UI originais: política 1e-7, indicador .02, limite de refinamentos em branco. Resultado em 102.542 s, nível 39, 91.663 nós, 183.139 células, 112 iterações, resíduo nodal 5.17e-9, saturação 10.421871%; próximo nível rejeitado pelo limite de nós. Defeito amostrado .287051 > .02, portanto **resultado parcial**, não convergência adaptativa. Motor efetivo híbrido: 5965 chamadas de avanço Rust, 40 Howard Rust e 40 tabelas de estêncil Python.
- A interface exibiu a interrupção por recursos e retenção da última política. Simulação imediatamente com o próprio token: alvo atingido em .84375 s, valor harmônico inicial .515708, custo acumulado 1.021581, rollout Python. Nenhum novo solve ou save. A mensagem nova comprova runtime atualizado. É um smoke funcional, não benchmark ou promessa de que hard kill é recuperável.
