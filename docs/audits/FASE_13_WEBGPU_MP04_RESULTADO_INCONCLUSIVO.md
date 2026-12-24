# Fase 13 — WebGPU MP04: resultado científico inconclusivo

**Nota de auditoria independente F9, não normativa — 24/12/2026.** O WP-P13-WG-MP04-F9-SCIENCE-GATE permanece **PENDING**, sem parecer de aceite. O registro preserva o aceite funcional anterior de MP03 e todos os aceites históricos, sem promoção do Automático, exposição de rota pública, mudança da stable ou atribuição de aceleração física. Não altera o critério prospectivo nem a matemática.

## 1. Identidade e protocolo

A execução integral foi feita sobre o candidato `f8887cb22510973b2d849677f2db1c27a0cd99e1`, árvore `5e0daf0623641cd845a5e86a1e4ca22879ac7569`, manifesto SHA-256 `7cf749132fe74fb14a5df9ca9984e76eee4052afc000901b5e9d88e376f9406d` (48 ativos), Chromium `151.0.7922.34`, adaptador de software. O produto MP03 permaneceu fixo; a instrumentação F9 observou o Worker real construído a partir do candidato, sem criar rota RPC pública e sem substituir os algoritmos de referência.

A matriz prospectiva contém 10 células, fixadas previamente no manifesto `tests/performance/webgpu_product/mp04_frozen_manifest.json` (blob `596707ab8515b28988c805363528c2c92f0f2edd`): 6, 12 e 20 estados, sementes 0, 9 e 17, duas atualizações do crítico, mais VANT longitudinal sintético 6D, semente 0, 40 atualizações. Custo unitário, alvo caixa, sem Gauss–Newton; 1.536 pontos de colocação, 96 de validação, arquitetura 14×14, 96 pontos independentes de teste e oito condições iniciais de trajetória, conforme configuração congelada. Trata-se de VI harmônica do crítico e avaliação gulosa, não treino completo do ator. Os três braços são referência Python f64, Rust f64 e candidato MP privado. O oráculo independente F9 avalia os candidatos nas posições originais, e não apenas os vencedores sugeridos pela GPU. Registros de checkpoints, alvos, gradientes, minibatches, Adam, RNG, decisões e trajetórias são adquiridos e comparados; no primeiro caso também se verifica identidade com os braços não instrumentados.

A chegada ao alvo de todas as referências é condição prospectiva de qualificação. Uma não chegada comum não passa esse gate mesmo quando as ações, máscaras, resíduos e trajetórias coincidem numericamente. As 10 células foram executadas em jobs isolados, com os três braços de cada célula em série; não houve parada após a primeira falha. Sete casos adversariais MP03 foram executados separadamente. A cobertura distribuída é de 17 casos; não se afirma execução literal dos 17 em um único processo. O preflight validou 21 testes offline e coletou literalmente os 17 casos; o comparador preservou toda a matriz registrada.

## 2. Histórico dos pilotos (imutável)

| Execução | Candidato / árvore | Artefato | SHA-256 ZIP | Resultado |
|---|---|---:|---|---|
| [51597114292](https://github.com/kozttah/ControlLab_Web/actions/runs/51597114292), V1 | `63885d57eab3d8eae7f47059f18134cf66b13ced` / `08a36b657f220ec2c323284b5d95008eb12c00ae` | 17772004077 | `22488cc9197ad2cf335b28c6d3e3b74898e6f4a18899eb5a917312d02db2d716` | Incompleto; aquisição/identidade observador–stock do Rust, `ValueError` no comparador; Python e MP passaram seus testes individuais. 20 offline. |
| [51599706099](https://github.com/kozttah/ControlLab_Web/actions/runs/51599706099), V2 | `f8887cb22510973b2d849677f2db1c27a0cd99e1` / `5e0daf0623641cd845a5e86a1e4ca22879ac7569` | 17773583002 | `780bf64976316dfc0813112aa4d567d9985d9f9cef4a48c2dcadd57172bb782b` | Aquisição completa; três braços com 2/8 chegadas; piloto inconclusivo. 21 offline. |

A divergência de V1 foi localizada no campo exato `bridge_measured_us`, medição temporal não determinística acrescentada pela ponte Rust. V2 retirou somente esse campo da projeção de identidade científica, exigiu sua presença e domínio inteiro não negativo válido em Rust, preservou contagens, bytes, parâmetros, histórico e demais campos, e registrou separadamente igualdade das parcelas e variação do timer. Testes de mutação confirmam rejeição de diferenças em outros contadores, pesos, histórico e validação. V2 confirmou empiricamente identidade científica nos três braços, com variação apenas da telemetria temporal Rust entre execução observada e stock. Nenhum limiar científico, carga de trabalho ou algoritmo foi relaxado. Em V2, as diferenças pré/pós nas trajetórias comparáveis e os deltas de W/resíduo foram zero. O piloto continua negativo para qualificação.

## 3. Campanha integral — dez células

Execução [51600922559](https://github.com/kozttah/ControlLab_Web/actions/runs/51600922559). Os contadores abaixo são observações de trabalho, não tempos. Propostas evitadas líquidas = propostas observadas menos candidatos reavaliados em f64 (vencedor, linha e grupo). ND significa que a evidência MP não foi validada, jamais zero. Para as três células 20D, o número de propostas enunciado é dos dois braços de referência f64.

| Célula | Chegadas P/R/MP | Propostas | Replay vencedor | Replay linha | Replay grupo | f64 evitadas líquidas | % | Submissões/leituras nativas MP | Situação |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| 6D s0 u2 | 2/8 · 2/8 · 2/8 | 29.472 | 853 | 3.232 | 24.000 | 1.387 | 4,71 | 76/76 | inconclusivo |
| 6D s9 u2 | 1/8 · 1/8 · 1/8 | 29.274 | 1.165 | 2.101 | 24.000 | 2.008 | 6,86 | 76/76 | inconclusivo |
| 6D s17 u2 | 0/8 · 0/8 · 0/8 | 28.926 | 1.098 | 1.937 | 24.000 | 1.891 | 6,54 | 76/76 | inconclusivo |
| 12D s0 u2 | 0/8 · 0/8 · 0/8 | 56.352 | 4.199 | 22.506 | 16.821 | 12.826 | 22,76 | 252/252 | inconclusivo |
| 12D s9 u2 | 1/8 · 1/8 · 1/8 | 56.508 | 4.840 | 20.367 | 16.848 | 14.453 | 25,58 | 252/252 | inconclusivo |
| 12D s17 u2 | 6/8 · 6/8 · 6/8 | 56.427 | 4.084 | 21.219 | 19.656 | 11.468 | 20,32 | 252/252 | inconclusivo |
| 20D s0 u2 | 2/8 · 2/8 · ND | 94.611 (refs.) | ND | ND | ND | ND | ND | ND | incompleto |
| 20D s9 u2 | 1/8 · 1/8 · ND | 94.527 (refs.) | ND | ND | ND | ND | ND | ND | incompleto |
| 20D s17 u2 | 0/8 · 0/8 · ND | 94.329 (refs.) | ND | ND | ND | ND | ND | ND | incompleto |
| VANT 6D s0 u40 | 4/8 · 4/8 · 4/8 | 410.346 | 14.303 | 37.748 | 334.080 | 24.215 | 5,90 | 1.064/1.064 | inconclusivo |

Nas sete células completamente auditadas, as ações selecionadas foram as mesmas nas posições originais; arrependimento máximo e RMS (`regret`) zero, nenhuma divergência de máscaras efetivamente avaliadas e nenhuma linha com sugestão de máscara não protegida. Houve uma divergência de máscara na **sugestão FP32** em 12D s9, protegida pelo replay, sem divergência efetiva. O erro máximo observado de score contra o oráculo f64 foi 4,44×10⁻¹⁶. Todos os 21 braços dessas sete células tiveram `criteria_ok=true` em seus testes individuais; todos os checkpoints e regressões nas comparações passaram. As comparações de trajetórias retêm os testes de chegada, custo, admissibilidade e permanência: não se declara custo de chegada equivalente quando não houve chegada. A falha de qualificação dessas sete células foi precisamente a insuficiência comum de chegada das referências; não se verificou piora da política MP nem se inferiu convergência universal.

### 3.1 Deltas numéricos observados por célula

Máximos em todos os checkpoints e partições; valores absolutos para W, aumento para resíduo, e diferença máxima de gradiente e parcelas comparáveis de trajetória. `0` indica medida zero, não uma declaração de identidade bit a bit de todo o treinamento. `—` indica que não havia trecho comparável.

| Célula | Comparação MP | W máximo | W RMS | Aumento máximo resíduo | Gradiente máximo | Pré-chegada máximo | Pós-chegada máximo |
|---|---|---:|---:|---:|---:|---:|---:|
| n6-s0-u2 | python | 0 | 0 | 0 | 0 | 0 | 0 |
| n6-s0-u2 | rust | 0 | 0 | 0 | 3.469e-18 | 0 | 0 |
| n6-s9-u2 | python | 0 | 0 | 0 | 0 | 0 | 0 |
| n6-s9-u2 | rust | 0 | 0 | 0 | 8.674e-19 | 0 | 0 |
| n6-s17-u2 | python | 0 | 0 | 0 | 0 | 0 | — |
| n6-s17-u2 | rust | 1.110e-16 | 1.963e-17 | 0 | 1.388e-17 | 2.692e-15 | — |
| n12-s0-u2 | python | 0 | 0 | 0 | 0 | 0 | — |
| n12-s0-u2 | rust | 1.110e-16 | 3.205e-17 | 0 | 7.156e-18 | 2.068e-15 | — |
| n12-s9-u2 | python | 0 | 0 | 0 | 0 | 0 | 0 |
| n12-s9-u2 | rust | 2.220e-16 | 4.497e-17 | 1.110e-16 | 7.644e-18 | 2.248e-15 | 0 |
| n12-s17-u2 | python | 0 | 0 | 0 | 0 | 0 | 0 |
| n12-s17-u2 | rust | 2.220e-16 | 4.240e-17 | 0 | 6.939e-18 | 3.157e-16 | 1.700e-16 |
| n6-s0-u40 | python | 0 | 0 | 0 | 0 | 0 | 0 |
| n6-s0-u40 | rust | 3.331e-16 | 7.484e-17 | 2.220e-16 | 1.908e-17 | 6.942e-15 | 3.643e-17 |

## 4. Caso longitudinal VANT: 40 atualizações

As 40 atualizações foram observadas nos três braços, 41 checkpoints e 81 avaliações teacher por braço. Foram 410.346 propostas e 71.726 seleções, com igualdade de ação ordinal, regret zero e máscaras efetivas coincidentes. A referência Python e MP tiveram diferenças observadas zero nas medidas acima; Rust apresentou diferenças ínfimas, com regressões aprovadas. O replay de Adam dentro de cada braço reproduziu a atualização observada. Houve 4/8 chegadas em todos os motores, contra 2/8 no caso curto de mesma semente; ainda não satisfaz o gate 8/8. O trace MP ocupou 282.947.100 bytes brutos e 76.516.484 bytes comprimidos, dentro da guarda de aquisição; estes são tamanhos de arquivo de auditoria, não memória máxima do processo ou da placa de vídeo.

Há 1.064 submissões e leituras nativas, contabilizadas na campanha, com 24.215 avaliações f64 líquidas evitadas (5,90%) e 334.080 replays por grupo. O resultado justifica investigação prospectiva dos critérios de agrupamento e certificação conservadora, sem reduzir a proteção, amostras ou trabalho registrado. Não demonstra aceleração temporal, tampouco o desempenho do treino completo do ator com 80+100 épocas.

## 5. Células 20D/8 entradas: evidência incompleta

Todas as três sementes completaram as referências f64, cada qual com `criteria_ok=true`. A aquisição MP abortou no mesmo `AssertionError`, estágio `acquire`, `tests/performance/webgpu_product/mp04_browser.py:217`:

```python
assert c["pipelineRejected"] == 0 and reply["compilation"] == []
```

Antes dessa asserção verificaram-se resposta terminal `done`, reconciliação das submissões/despachos, limites de buffers e limpeza e aquisição do trace. A função não retornou a observação de aquisição; os recibos sanitizados não contêm o valor de cada lado da asserção nem o contador de módulos e não permitem concluir se houve rejeição do pipeline, diagnóstico de compilação ou indisponibilidade da consulta assíncrona após a limpeza. A inspeção estática confirmou a mesma fonte WGSL 20D para as três sementes (SHA-256 `93e9f24e97e5e1bbccc12524c2ccfb5580c3c2f37d831d2bf6cc89be92e48b17`, 18.554 caracteres, IR de 251 operações), sem localizar defeito concreto na geração. Latência/complexidade do compilador ou indisponibilidade de consulta continuam hipóteses, não resultados. O timeout do pipeline é 10 s e a coleta de `getCompilationInfo` tem janela de 1 s; nenhuma foi alterada.

A F9 preparou uma investigação isolada para `n20-s0-u2` no braço MP apenas, que preserva a asserção e a carga e salva, antes de verificá-la, contadores nativos, categorias e posições limitadas de compilação e motivos tipados de fallback. Não substitui nenhum membro da matriz, não retenta automaticamente a campanha e não publica logs brutos. O resultado independente está registrado na seção 8, sem substituir as células incompletas da matriz.

## 6. Agregado e rastreabilidade imutável

A F9 verificou CRC e SHA-256 dos ZIPs dos 12 shards e do agregado. A tabela fixa os artefatos da execução 51600922559, não de reruns posteriores. O status agregado registra 10/10 células executadas, **7/10 auditadas integralmente, 7 inconclusivas, 3 incompletas, 0 qualificadas**, 20/20 braços de referência auditados e 7/10 MP (27/30 braços auditados). Preflight e adversariais concluíram com sucesso: sete de sete, sem skip. O gate da matriz e o resultado agregado falharam, como devem. Não houve artefato inesperado. O conjunto de sete MP auditados observou 667.305 propostas, 68.248 avaliações f64 líquidas evitadas (10,23%) e 2.048 submissões/leituras nativas; os demais três estão excluídos dessa soma.

| Evidência | Artefato | SHA-256 do ZIP |
|---|---:|---|
| Preflight | 17774866723 | `8f4f30acc5b5580bbfd7b260a68784e6e284e083b4247eb5c60f578a7b0f13f0` |
| Adversariais | 17775365651 | `c87ff4e3dd6c5f10d6b34bc893a1e30e5733a676ac8e0512d2583d762fe2b6d6` |
| n6-s0-u2 | 17773229113 | `1ee7dc7f1bdc2c03388ae224c691f5d1b74949cba0b4e4bd50421da8ad9f072d` |
| n6-s9-u2 | 17772989466 | `187dff42c869c2616785421a2d2073ac83953fb67db1e78a50a8ec47fe7c0e82` |
| n6-s17-u2 | 17774862336 | `a1a8e2b173fdfdcd7425294228d0d1ddb42c024c2affbc19429052803d5f2b29` |
| n12-s0-u2 | 17775302217 | `02caa71a9f2b7ad8fcd88ec388a51c3a6f7da7aded47a76e1635883b7be3ca72` |
| n12-s9-u2 | 17775088392 | `02f3ffabcd6a45ce3a0a4b8d1a269382e0cc75dcf87ee2904e090a25f42630fa` |
| n12-s17-u2 | 17774219161 | `4ac16dcc48c52c27865764eb3802f18e17ff95997663de4f0721a35c32694b44` |
| n20-s0-u2 | 17775989206 | `bd3be815a223290e37780322a81ad0fa1db7b70eb3b578d002815e014acbbce9` |
| n20-s9-u2 | 17778105127 | `2c95631fb2bb7c7e937173032b76a9cdd2264bee96ce708e8b6130d60ab17abe` |
| n20-s17-u2 | 17776987347 | `6417869be81b9d1ac4d6bae4b559416fe48d33a03a15c9fb5a3f05f3fb190d5e` |
| n6-s0-u40 | 17776738196 | `a0e3577d0d6546d40933de6e84b49de64bec18a11e106b828789a6effbd1b8bf` |
| Agregado | 17778220979 | `e33064406cc50401b6842d2daa9cdccf69fce9d3d18c951b1f5714892dca6d30` |

O shard adversarial comprovou funcionamento nativo e fail-closed MP03: positivo, ausência de rota pública, cancelamento tardio e nova execução, corrupção, perda de dispositivo, falta de recurso e timeout. No positivo, 76 submissões/leituras nativas, 29.472 propostas, 1.387 avaliações f64 evitadas e deltas máximo/RMS zero. Isso preserva o aceite MP03; não substitui o gate MP04.

## 7. Parecer e próximos passos

**Inconclusivo / sem aceite.** O candidato privado mostrou comportamento numérico promissor nas sete células auditadas, mas as referências também não chegaram em todas as condições congeladas e a avaliação MP 20D não forneceu evidência suficiente. Nenhum perfil está qualificado por MP04; o estado permanece PENDING. Preservar os resultados negativos, critérios prospectivos e workload. Investigar a observação 20D e, sob novo protocolo prospectivo próprio, a qualidade das referências e a redução de replays. Não reinterpretar o agregado como aceite, nem completar artificialmente as células com resultados de pilotos, não promover MP a Automático, não publicar rota experimental e não afirmar vantagem temporal ou desempenho em GPU física. As atividades EPI permanecem separadas; não houve mudança de EPI por este parecer.


## 8. Adendo independente: diagnóstico isolado 20D (24/12/2026)

Execução [51609683208](https://github.com/kozttah/ControlLab_Web/actions/runs/51609683208), artefato 17777723402, ZIP 1.435 bytes, SHA-256 `575e920f9fc799aec2baee69703c9f62bdf44996129deba41609f897a51e3727`; CRC dos três membros validado independentemente. Candidato diagnóstico `0d190529e59649a22ca9da8ffa62a512f41e8b51`, árvore `d1a0961992e847d5a3408a0094d6b288ec5ca6c1`, mesmo manifesto dos 48 ativos e Chromium, mesmos kernels. Preflight: 27 testes offline aprovados, dez células congeladas verificadas; exatamente um braço MP de `n20-s0-u2` executado, sem retreinar as referências ou alterar a carga. A guarda original encontra-se na linha 361 por causa da adição da observação; asserção inalterada. Diagnóstico completo, job com falha, `mp04_accepted=false`.

| Observação | Valor |
|---|---:|
| Módulos shader | 1 |
| Pipelines assíncronos fulfilled / rejected | 0 / 1 |
| Informação compilação | `unavailable`, linha 0, coluna 0 |
| Buffers criados / destruídos | 0 / 0 |
| Despachos / submissões / mapas / leituras | 0 / 0 / 0 / 0 |
| Linhas e bytes nativos | 0 |
| Dispositivos destruídos / eventos observados de perda | 1 / 0 |
| Propostas / replays f64 por grupo | 94.611 / 94.611 |
| Fallbacks por grupo | 422 |
| Motivos tipados | `timeout`: 1; `device_lost`: 421 |
| Propostas líquidas evitando f64 | 0 |
| Término do treino | `done` por fallback, sem erro fatal tipado |

Ambos os predicados da asserção falharam: `pipelineRejected` não era zero e a lista de informação de compilação não era vazia. A execução não chegou à criação de buffers nem a uma única avaliação nativa. A rejeição aconteceu antes de haver resultado aproveitável, e a única indicação retornada de compilação foi indisponibilidade, não uma mensagem de sintaxe. O comportamento é reproduzível pela própria sequência do código (`web/worker/optimal_webgpu_mp_kernel.ts`, linhas 124, 143, 164–165, 117 e 121): a criação de pipeline assíncrona ocorre sob a corrida com o timeout global privado de 10 s; um timeout sem leitura encerra e destrói o dispositivo e torna a instância `stopped`. Chamadas posteriores recusam imediatamente com o motivo tipado `device_lost`. A rejeição observada da promessa de pipeline pode, portanto, decorrer da destruição após o prazo; não prova rejeição sintática pelo compilador. O contador nativo de perdas é zero; os 421 motivos tipados não são 421 eventos reais `GPUDevice.lost`.

A evidência distingue dois fatos: (i) o pipeline não ficou disponível no prazo do primeiro grupo, não apenas a indisponibilidade de informação posterior, e (ii) o mecanismo fail-closed executou todos os candidatos em f64 e retornou, sem creditar trabalho de GPU inexistente. A causa de compilação lenta ou indisponível ainda não está estabelecida além do timeout constatado. O caso isolado não qualifica a precisão MP 20D: não ocorreu trabalho MP nativo, nem se avaliou desempenho físico. As sementes 9 e 17 permanecem incompletas nos registros originais; é plausível a mesma falha inicial, mas não se deve atribuir contagens da semente 0 às demais.

**Encaminhamento F9:** investigar a preparação inicial do pipeline e simplificação do shader 20D, preservando matemática e proteção. Qualquer investigação nova deve distinguir a cronologia de criação, disponibilidade, timeout e destruição, com apenas categorias e contadores limitados. Não alongar retroativamente o timeout para transformar a falha em aceite, não repetir indiscriminadamente a campanha, não habilitar rota pública ou Automático. MP04 permanece PENDING e a conclusão da seção 7 permanece válida.
