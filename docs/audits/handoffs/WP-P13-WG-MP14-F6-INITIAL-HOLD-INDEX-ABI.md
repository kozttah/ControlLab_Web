# Handoff F9 — WP-P13-WG-MP14-F6-INITIAL-HOLD-INDEX-ABI

**Parecer:** ACCEPTED — gate literal independente e evidências científicas/ABI verificados no candidato exato. Escopo estritamente corretivo de ABI do cache privado MP11; não reabre aceites CPython MP11/MP12, não aceita MP13, MP04 ou hardware, não altera EPI/MAX/stable/Automático.

## 1. Identidade e diagnóstico reproduzido

Candidato isolado `c80a172c03202d0ecdfa3481a8c98203f5e4af4a`, árvore `4532df8af87b065afa300f835db7fd1035cd8c1e`, parent main `6023b450de1112d580561bfd3253642f194ebb91` (WP14 pendente, consistência de planejamento). F9 verificou commit/API e diff de exatamente dois caminhos:

| Arquivo | Blob | SHA-256 |
|---|---|---|
| `control_lab/optimization/optimal_control/webgpu_initial_hold_cache.py` | `a37d6262b000b43c98dcf3bb749addd92f7509dd` | `ef6e0a62f7989b984896788487aab93dcf436599bee5a35adfb6b010e81dfdcb` |
| `tests/unit/f6/test_webgpu_mp_initial_hold_cache.py` | `d7463817fd114e32e086a65fe4d7749d92fa4a02` | `f10372b55009bbf0bc9ead29fa249bf6afe99eb1531967030affa99234b26257` |

A fonte original MP11 `9e0796b57b86295bf9a154c362dc54037c770436` aceitava exclusivamente índices int64 com oito bytes por linha. MP13 V3 `a53ae1b179baa9b64c590ee206a5e5fc42644bc9` (árvore `7c9409a1b7b58db2a91f8b9033da68fc7afb8503`) falhou no run `51720230743`; recibo diagnóstico limitado `51721781386` (ZIP `17822894994`, SHA-256 `c3e6cd6151ccd54e16dc5621d539ccad583066ed67beb9fecd9a41a2cd63fa90`) reportou 69/69 casos, 67 pass e dois AssertionError: par positivo MP13/cache e adversários habilitados; caso cap=0, sete MP03 anteriores e offline aprovados. A linha exata das asserções não foi divulgada nem é inferida do recibo genérico. Independentemente a F9 e F7 reproduziram a incompatibilidade: `np.flatnonzero` preservado na captura produz intp32 no WASM32; a elegibilidade original recusava essa representação nativa. NumPy 2.0.2 real do release, emscripten, itemsize4; em CPython 64 bits, o slot congelado de 131 linhas int64 (1.048 B) passa, e os mesmos valores em int32 (524 B) são recusados. O caso curto reproduz a consequência para cancelamento antes do segundo grupo: int64 retém 2.062.505 B; int32 retém 0, cinco recusas. Não houve evidência de mudança matemática. Os resultados negativos dos runs anteriores são preservados.

## 2. Correção e invariantes

Alteração F6 mínima em `_slot_fits`: exigir `np.dtype(np.intp)` nativo da plataforma em vez de int64 fixo, comprimento físico `dtype.itemsize * prod(shape)`; nenhum cast ou normalização de índices e nenhuma troca de valores da enumeração, tamanho/ordem do lote, tipo f64 de estados/ações, chave, máscara, cálculo/adjoint, guarda, fallback, reserva ou transporte. O modelo conservador de scratch permanece oito bytes por índice. Chave continua dtype/shape/strides/bytes exatos, sem mistura de ABIs. As regras anteriores de elegibilidade, imutabilidade, fechamento e fail-closed permanecem inalteradas. Todos os statements AST históricos do arquivo de teste permanecem idênticos; apenas um teste parametrizado novo com largura nativa 32/64, miss/hit com score exato, recusa de largura/shape/bytes incorretos e limpeza. F9 adicionalmente recusou tipos uint64, float64, endian não nativo >i8 e largura i4 em CPython 64. Não amplia aceitação de representações não nativas.

## 3. Testes CPython e confrontação científica independente

F9 executou os quatro arquivos literais (MP11/MP12, composto com correção F1 test-only sem Playwright), usando wheel verificado do release mais dois blobs corretivos; **92/92** passaram, Ruff 0.11.13 format/lint dos dois arquivos passou. Este ensaio local não substitui governança/format completos do CI. Recibo literal CI em checkout imutável: **PASS** (run `51725432950`, job `159901839518`, workflow main `532d679fd33c585937904a84dca6386eff63b1c2`, árvore `8cd2a4323f1bbf0e30dfebc8d9fe04344f9a84de`; todos os steps concluíram com sucesso). ZIP `17825375391`, 488 B, SHA-256 `f7c8b0a435e3f575a83167b0ed7905c5a10b1fe36ef6cc628150a9b219fa8533`, CRC 2/2 íntegros; identidade commit/árvore exata acima, 414 pacotes e 379 aceites pré-execução. Status cpython_complete, success=true, 92 testes, 0 skips, 0 falhas; mp14_accepted=false e physical_performance=false no recibo antes deste parecer. Workflow blob `140085863571b48ed148b964a12802a69b0fd2d5` executa toda a sequência literal governança, formato e quatro arquivos, sem omissões.

Testemunho independente F9, CPython simulador FP32 com observador MP13 V3 (nenhum produto instrumentado, workload/critério congelados, 6D s0/u2): quatro braços com o dtype nativo 64 ou simulação local do ABI 32 (apenas proxy de np.intp do módulo de cache e dtype original de slots) e cache off/on. Trace canônico idêntico em todos `693c709f5ca6d73df9defd5e55ab60a16750f989747c959ab49dc63627cbe2ff`, e SHA bruto das 986 matrizes scores/gradientes/checkpoints/Adam `cd3cbab742820dac6e084bb07d94c95762ea1e9ded848fbacbbf0a77e66917b1`; erros de observador zero. Mesmas decisões e estados de otimizador/RNG, sem mudança nas contagens lógicas. Ambos os off 190 chamadas/24.000 linhas iniciais integradas; on 65 chamadas/8.160 linhas, 125 hits/65 misses/zero recusas, 15.840 linhas evitadas (66% de integrações iniciais neste perfil), retenção modelada pico int64 25.916.170 B; int32 25.883.530 B; ambos encerrados, zero após fechamento. Sem inferência de tempo ou de RSS.

## 4. Testemunho ABI real independente (Node/Pyodide)

F9 verificou ZIP release `17821662348` SHA-256 `93d4dbce60426a65a365b70d807df2dabb4b01b6a62626b4b4ee1a6efde5c2a9`, CRC íntegros; os 12 arquivos de runtime e wheel usados coincidem byte a byte com ZIP. Wheel ControlLab SHA-256 `a5ffb13ecfafc5c567d81a73dc16aee297f452e68f304affa198ef3f682b4a5f`, NumPy 2.0.2 wheel `d9cc75a959bbfb14efe05e26ca04cb2c85acbdad8b0a07a1c0140c4b820b4eec`, pyodide.asm.wasm `f7fefe563134714a17abd65516d94960e8dbd96fe6778a7a842947fc9686b3a1`, módulo pyodide.mjs `6bc4d7b4f6308c4bacd3aa784d7471ead9bf45f239aa5eb431815d6f1cffe58e`. F9 reinvocou Node real, com wheel antigo pinado para os braços off e positivo não corrigido; para o terceiro braço aplicou exclusivamente a fonte corrigida (blob acima) ao módulo privado, sem troca de runtime, carga ou demais módulos. Scripts do teste SHA-256 `0a81d2e73f77f0286f0a949e80d16bd20f59cfcf6deec0efd05e03fecb087e45` (mjs), `10a6838c551618b559d48d540f05ece41b9df7c2edf65d75dcc54751c4b631d5` (Python), fixture `c8956cf62df3aa911b93882f8ece99b60ee370ac397a02608511d891d4b80ea8`; log independente SHA-256 `edf10e07787d80b2b7b4af477c85b0563721b2746c8b0b9d57f74f1449115448`. Slots reais WASM32 int32/4 bytes. Todos os braços exatos no resultado determinístico (exclui training_seconds) SHA `bc8c3b7756428a9e8ac8b55de00094fbeb94b73bf7a0271d70551f5ce56852ad`, telemetria SHA `60f601c641c9142754091a790e045afdf3dd14a74c6d364c35a48ad50000ebe3`, sem observações de GPU.

Antes, cache positivo 190 recusas, zero hits/integrações evitadas/bytes. Corrigido, 125 hits/65 misses/zero recusas, 15.840 linhas evitadas, pico modelado 23.326.610 B <= cap 40.349.864 B, final fechado/zero. No caso curto real WASM32, cancelamento entre primeiro e segundo grupo: retenção 0 B antes da correção, 1.863.245 B depois, cinco misses/zero recusas depois, ambos fechados/zero ao cancelar. Este testemunho não usa Worker integrado ou WebGPU físico, nem tempo. A próxima prova real permanece MP13 com as mesmas cargas, guardas, comparadores, adversários e protocolo prospectivo de VANT40/12D/20D. O defeito de ABI demonstrado não autoriza reclassificar os dois testes MP13 reprovados como aprovados.

## 4.1 Checklist Apêndice E

| Item | Critério | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | F6/F9 | Somente elegibilidade privada, default off e DTO/public route intactos | CONFORME |
| 2 | Status/diagnóstico/proveniência | F6/F9 | Contadores originais, cache real, cancelamento e cap conservado | CONFORME |
| 3 | Testes prévios | F6/F9 | 92/92 local e CI literal imutável, zero skips/falhas | CONFORME |
| 4 | Confronto independente | F9 | 4 braços CPython bit a bit, Node real ABI off/antigo/corrigido | CONFORME |
| 5 | Ownership | F6/F9 | Apenas dois blobs F6, sem alteração externa | CONFORME |
| 6 | CPython/Pyodide | F6/F9 | ABI real Pyodide comprovada, sem Worker/GPU integrado | CONFORME |
| 7 | Schema/migração | F6/F9 | Sem DTO, seleção ou schema novo | CONFORME |
| 8 | Evidências | F9 | SHA fontes, runtime, logs numéricos e recibo CI verificado | CONFORME |
| 9 | Experimental | F6/F9 | Cache desativado por padrão, sem tempo físico/Auto | CONFORME |
| 10 | Limitações | F9 | MP13/MP04 pendentes; não reclassificar falhas históricas | CONFORME |

## 5. Parecer independente

Parecer F9: accepted.

Commit SHA auditado: c80a172c03202d0ecdfa3481a8c98203f5e4af4a.
Revisor independente: F9, distinto da frente produtora F6.
Data (UTC): 2026-12-25.

Integração autorizada apenas no escopo de correção privada de ABI e testemunho científico limitado (CPython e Node Pyodide; não Worker integrado), MP13 continua pendente.
