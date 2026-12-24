# Handoff F9 — WP-P13-WG-MP11-F6-INITIAL-HOLD-CACHE

**Parecer:** accepted, limitado à implementação CPython privada do cache de integração inicial exata para VI MP, desativada por padrão. MP12 reserva/composição RPC e MP13 Worker independentes ainda PENDING. MP04 permanece PENDING/inconclusivo; nenhuma aceleração temporal/física, mudança pública, Automático, EPI/MAX ou stable.

## 1. Identidade, escopo e revisão

Candidato isolado `a35a344130e6912dce36cfcac3481e8e1f963cc3`, árvore `b0d5c867ee845a5097d071ee0642e8106f00ea3f`, base main `2e45c616` com plano prospectivo. F9 verificou API commit com exatamente seis caminhos e fetch imutável de cada blob:

| Arquivo | Blob |
|---|---|
| `control_lab/optimization/optimal_control/actor_loss_train.py` | `25985bbcf61a9c36e4583a7221b52206a9b225b6` |
| `control_lab/optimization/optimal_control/harmonic_batch.py` | `35beb3283bde818b9a14326742fb93e0c8dd2fad` |
| `control_lab/optimization/optimal_control/webgpu_batch_continuation.py` | `60dde6a881d9b5fb78bcfbd8c9bcb8b3251ca0da` |
| `control_lab/optimization/optimal_control/webgpu_initial_hold_cache.py` | `9e0796b57b86295bf9a154c362dc54037c770436` |
| `control_lab/optimization/optimal_control/webgpu_mp_stage.py` | `de8a632537aab59a3e03cfb199466e87438dc8cd` |
| `tests/unit/f6/test_webgpu_mp_initial_hold_cache.py` | `39a27d7a99e7ea9ee9d6ed240138cdba9d2385de` |

F6 é produtora, F9 independente. Gate literal local confirmado pelo Maestro: governança 377/413, Ruff 0.11.13 strict 418/1982 blocos legados em 141 arquivos, pytest 52/52 em 24,15s. F9 repetiu os três arquivos pytest: 52/52 passed, usando `-s -p no:cacheprovider` exclusivamente para impedir temporary-file/cache writes no executor read-only; nenhum teste alterado. 14 novos testes, restantes científicos/contrato históricos.

## 2. Implementação e correção de falhas

Capacidade opt-in privada em `harmonic_vi_mp_training(... initial_hold_cache_bytes=0)`; nenhuma RPC pública. Somente Group.replay inicial no lote normal, modelo/custo unitário, caixa, substeps=1, perfis suportados; demais elegibilidades conservadoramente recusadas. Chaves exatas (identidade planta/sessão, limites, dt, substeps, estrutura e conteúdos da fita, posição local/row IDs/estado/ação dtype/shape/strides/bytes), sem hash-only. A integração existente é capturada no miss, admitida somente após score bem-sucedido, sem precálculo; cache não contém critic tail, gradiente, adjunto ou seleção antigos. Todos estes recalculados no crítico corrente; ordem e desempates lógicos mantidos. Máscara anterior ao score copiada; arrays/tapes retidos como views readonly de bases congeladas, tuples, sem alias mutável no caminho normal. Encerramento/cancelamento limpa geração e contadores de bytes retidos; miss/hit e falha respeitam caminho original/escalares.

F9 falsificou V1: request unitário cacheado e custo mudado para constante2 antes de avaliação resultavam hit indevido e erro de score max0,11216350947158524. V2 corrigiu elegibilidade em request/use/finish e invalidação da geração estática, recusas após fechamento e política de read-only. F9 identificou em V2 serialização de arrays físicos malformados sem pré-check de shape/dtype/strides/nbytes; V3 usa `_key_matches` antes de serializar, e vistas não proprietárias readonly resistem à tentativa direta de mudar writeability. Regressões negativas cobrem custo/tape/dt alterados, critic diferente, slot global variável, identidade de batch, array shape/dtype/strides (incluindo trap >2MiB), máscara e alias, invalidação, fechamento tardio, MemoryError opcional, fallback e cancelamento. Nenhuma redução de guardas para obter hits. O modelo de memória separa retenção C e transiente T=2MiB com preflight conservador de estrutura/fita/rows; isto não é RSS/pico físico e MP12 deve reservar ambos, transporte original e demais simultâneos antes de ativar uma capacity. Se não houver orçamento demonstrado, cap=0. Este aceite não valida ainda reserva RPC/Worker.

## 3. Testemunho científico independente CPython

F9 executou o caso congelado n6-s0-u2 do MP04 com o simulador FP32 existente e cache 0 versus 32MiB, mesmos estados, semente, parâmetros, ações e comparador original. Instrumentação de observação em memória baseada no MP04Observer, sem alterar produto, fluxo, RNG ou executar oráculo dentro do treino. Única extensão: na volta do `_HoldRequest.hold` usa endpoint realmente retornado para a classificação terminal no registro original, enquanto contabiliza chamadas reais ao `BatchObjective.hold` dentro de Group.replay inicial separadamente. Canonical SHA-256 das 4.550 linhas de eventos (20.185.524 bytes) idêntico `693c709f5ca6d73df9defd5e55ab60a16750f989747c959ab49dc63627cbe2ff`, também reproduz simulação CPU anterior MP10; SHA bruto independente de dtype/shape/bytes de scores/gradientes, critic snapshots, parâmetros, m/v do Adam `07f46525a6c0036e67153b0f19af87056fbaaa575790c422c5e8e8a2657414e1` idêntico. Roster 190 slot_eval,4.089 mp_replay,76 de cada mp_group_start/observation/end,5 teacher_start/end,3 checkpoints,2 regression_start/end e 26 adam_gradient. Inclui decisões, gradientes, máscaras, terminal, histórico de crítico, RNG/permutação e Adam m/v/t; resultado final e telemetria de replay iguais excluindo training_seconds. Nenhum erro de observador; nenhuma alteração no workload. O observador não mede tempo.

| Métrica efetiva | Cache off | Cache on |
|---|---:|---:|
| Chamadas reais hold inicial | 190 | 65 |
| Linhas realmente integradas iniciais | 24.000 | 8.160 |
| Hits/linhas evitadas | 0/0 | 125/15.840 |
| Avaliações lógicas slot | 190 | 190 |
| Retenção modelada pico | 0 | 25.916.170 B |
| Retenção após encerramento | 0 | 0 |

Conservação exata: 190−65=125 hits, 24.000−8.160=15.840 linhas evitadas (66% de integrações iniciais deste perfil simulado), sem reduzir propostas, trabalho de crítico, ordem, replays lógicos ou guardas. Cache encerrado/limpo, cap32MiB. Não é resultado de GPU real, tempo, memória global, aumento de cobertura científica ou generalização de desempenho. MP13 deve fazer novo par real com dados congelados e reserva MP12, adversários, e somente ampliar roster conforme plano prospectivo. A evidência VANT40/12D/20D MP10 é histórica, não cache MP11.

## 4B. Checklist Apêndice E

| Item | Critério | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | F6/F9 | Opt-in privado, default off, contrato público intacto | CONFORME |
| 2 | Status/diagnóstico/proveniência | F6/F9 | Hits, miss/refusal e bytes modelados; forward real contado separadamente | CONFORME |
| 3 | Testes prévios | F6/F9 | 52/52, mutações V1/V2 regressões V3 | CONFORME |
| 4 | Confronto independente | F9 | Dois hashes científicos iguais e contagens reais conservadas, CPython simulado | CONFORME |
| 5 | Ownership | F6/F9 | Seis blobs F6, nenhuma modificação EPI/MAX/stable | CONFORME |
| 6 | CPython/Pyodide | F6/F9 | CPython privado apenas, Worker defere MP13 | CONFORME |
| 7 | Schema/migração | F6/F9 | Sem alteração DTO, persistência ou seleção pública | CONFORME |
| 8 | Evidências | F9 | Artefato exato, 4.550 registros, 125 hits e 15.840 linhas evitadas | CONFORME |
| 9 | Experimental | F6/F9 | Default off; sem tempo/GPU física/Auto | CONFORME |
| 10 | Limitações | F9 | Modelo de memória C+T e reserva MP12; MP04 PENDING | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Commit SHA auditado: a35a344130e6912dce36cfcac3481e8e1f963cc3.
Revisor independente: F9, distinto da frente produtora F6.
Data (UTC): 2026-12-24.

Integrar somente os seis blobs auditados e handoff/estado. Aceite privado CPython de engenharia, sem acionar cache publicamente ou no Worker até MP12/MP13, sem alterar MP04, critérios e históricos anteriores.
