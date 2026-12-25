# Handoff F9 — WP-P13-WG-MP13-F9-INITIAL-HOLD-DIAG

**Parecer:** ACCEPTED — gate literal e as três células adicionais prospectivas concluídos e auditados. O escopo é testemunho funcional do cache privado de integrações iniciais e recusa de reserva, não qualificação científica MP04 nem desempenho físico, exposição pública ou Automático.

## 1. Identidade e histórico

Protocolo prospectivo `docs/architecture/FASE_13_WEBGPU_INTEGRACAO.md`; MP11/MP12 aceitos no escopo CPython, MP14 aceito no escopo corretivo ABI nativo, handoffs e aceites anteriores preservados. Negativos imutáveis: V2 `51718527358` (formatação), V3 `51720230743` (literal-tests), diagnóstico `51721781386` (67/69, duas falhas AssertionError no par positivo cache e adversários habilitados, sem afirmar linha exata). O defeito intp32 foi reproduzido independentemente, corrigido no MP14 e não se reclassificam esses ensaios negativos.

V4 curto: candidato `76c9defebb4db527a729a7e67372d201ac13092b`, árvore `1178e7ca8ca6e5db13211e42ea21c626fcbcd94a`, parent main `c0f1342705cf6521927cbb70e240927a981fac00`; workflow main `859d8d78d63ff4ea9c92952eca3dd62a00fd34c9`, blob `dc5e090692b03d235d074c4de90348d23b81a009`. F9 e F7 verificaram os 34 pins, 24 arquivos diagnósticos V3 inalterados, somente produto corretivo MP14 no parent. Gate literal completo congelado passou no run `51733064329`, job `159926338788`; 69 nós únicos, sem skips/falhas/erros/duplicatas/desconhecidos. ZIP `17827584276`, 5.276 B SHA-256 `31431a059a001e5b442314f09f361a7dd09c224ebbbe0cf5b2f92da6da0b1973`, CRC 6/6. Fonte/árvore, 48 assets e Chromium 151.0.7922.34, manifesto release `a6b409ecb50684db2d8b5b70ebe72001c9df58dfe2e372928c13a83a7018f884`.

Continuação prospectiva após curto aprovado: candidato `e0d154b7a9dff2dc9e17ace633e1ea94bac19ef5`, árvore `d137d5b758614c837e1506fefba625af3d9ecf3a`, parent V4 acima, uma única adição F9 `tests/wasm/test_webgpu_mp_initial_hold_continuation.py`, blob `56416941f02502b5778ff2bcbc2fe29b5d699a3d` / SHA-256 `0d89c465fd9b2a10b266805ef9233561ecf0d4e7649814aaee5581082a66dbdf4`, 35 pins exatos. Workflow main `69ba98a6df696e2c8726515b6f37e95ac8545f67`, árvore `2b6525f103137bea0eee5df6b449e25e7b241648`, blob `3942e85aea5242c646a2e760a872462e5711b7b1`; testagem de 3 nós em processos/jobs separados, com MP10 completo para cada braço e stock independente dos três engines (Python/Rust/MP). Não se alterou produto, critérios, cargas, seeds, timeouts ou oráculos. Gate original MP13 de 69 testes mantém seu comando e recibo, continuação prospectiva de 3 nós adicionais após sucesso do curto. Todas as identidades de source/tree, manifesto, 48 assets, browser e cinco hashes congelados foram verificadas nas células concluídas.

## 2. Evidências reais no Worker

**Curto desktop VANT 6D2 s0/u2 (1.536 treino/96 validação):** cache request 0/256 MiB, grant 0/40.349.864 B, transporte 64 MiB em ambos. Resultado exato off/on: 986 arrays SHA `2ae36a2a8e2e0449323884d6fef1f95351869c77f938a47938761afe72757f7b`, seis projeções, cinco teachers e trace canônico `70ee78de40a553b37bf4250dc1f1fe4b7e9c0f2f2468592e892fbb68bbe56b8b`. 190 chamadas/24.000 linhas de integração inicial real → 65/8.160; 125 hits, 65 misses, 0 recusas, 15.840 linhas evitadas (66% dessas integrações). Pico modelado 23.326.610 B <= cap, encerrado com 0 bytes/entries. 76 dispatch/readbacks, 29.472 linhas propostas/observadas, 948.920 B upload/1.650.432 B download, contadores de replay, candidatos e decisões iguais; erros/unknown/invalidações zero. Chegadas 2/8 por engine, ciência MP04 inconclusiva.

**Mobile e adversários curtos:** perfil mobile grant 0 em ambos requests, transporte 54.588.288 B; idêntico native/kernel com 76 dispatch/readbacks e 29.472 linhas, projeção científica igual; sem ganho de cache. Sete adversários MP03 intactos aprovados. Adversários habilitados adicionais request 256 MiB, grant 41.272.488 B, transporte 64 MiB; resource fallback e cancel/retry com comparador CPU original. Cancelamento após segunda solicitação nativa: cache anterior 1.863.245 B → 0 antes de retry, fresh retry 11.363.830 → 0; resource 11.363.830 → 0. Recibos fechados, nenhum entry/byte retido; active=0, opening=false, erros vazios; teste exige buffers criados/destruídos iguais, retry distinto, PyProxy ativo zero, e referência exata.

**Continuação VANT40 (n6-s0-u40):** run `51735650774`, job `159934575815` PASS, ZIP `17830809063`, 13.013 B SHA-256 `017f6cc03fcd72f9d64b5b00b084f1c437eeed1e1c14788482372c3d207b21ee`, CRC6/6 e exato nó literal aprovado. DTO SHA `a8697c0342faffb86778843a69e01093404505a534a4a01bd71da8fa0f6df92d`, cinco hashes exatos; orçamento independente critic-only 12.520.576 B igual ao curto, grant 40.349.864 B e transporte 64 MiB confirmados. 40 updates cada engine, 81 teachers, stock all true e seis projeções iguais, 15.046 arrays raw SHA `d8e63f3f5df9a6cb64b14f07a33817b6ac1a3375583183989bef495a43abd80d`, trace `3909cfb09c7f24516a1fe9452892754e66a2ec7e98077f5a2e63c422eb77b9d2`. 1.064 dispatch/readbacks, 410.346 linhas propostas/observadas e contagens lógicas de replay iguais. 532 grupos iniciais, 334.080 linhas de group replay inicial. Integrações reais off 2.660 chamadas/334.080 linhas → on 65/8.160; 2.595 hits/65 misses/0 recusas, 325.920 linhas evitadas (97,56% somente das integrações iniciais); pico modelado 23.326.610 B, encerrado/0 bytes/entries. Native upload 13.210.760 B/down 22.979.376 B iguais; sem erros/unknown/stale. Arrivals 4/8 cada engine (MP04 inconclusivo). Não constitui fator de aceleração temporal, redução de candidatos ou redução de tráfego GPU.

**Continuação desktop 12D (n12-s0-u2):** mesmo run `51735650774`, job `159934576053` PASS, ZIP `17830509289`, 5.786 B SHA-256 `199ed02cf44af4327b6bdf04e45ad05ca8a391c0df22ed9483fefc67ee7ec82f`, CRC6/6 e um nó literal aprovado. Cinco hashes congelados iguais; DTO SHA `0e1fc3123a18930631708b58c4ad30d0b24f8193d61718bee2b07daa034a1f86`. Requests0/256 MiB ambos grant0, transporte64 MiB, idênticos todos campos exceto request, sem cache em ambos. 2.122 arrays raw SHA `91b1ee8fa6dfd500664eba27d5dc84ddce06b72dacd212366686dd2cba1c65fa`, trace `3e4fad2c093df35c25ea52b1d70e0bd3b70b0a6895c62e9ba19dcdea25e4eb72`; seis projeções, stock dos três engines, cinco teachers, 441 chamadas/16.821 rows iguais (initial replay rows). Native 252 dispatch/readbacks, 56.352 rows, upload3.616.212/down4.508.160 B idênticos, sem erros/unknown/stale. 2 updates e 0/8 arrivals cada engine, ciência inconclusiva. Recusa de reserva confirmada, não ganho de cache.

**Continuação desktop 20D (n20-s0-u2):** mesmo run `51735650774`, job `159934576126` PASS, ZIP `17833788944`, 5.695 B SHA-256 `37aae7d3cb5ecc66ac4a15da62c7cd1ddacb50f03b7f68fb95d7770bbffcc875`, CRC6/6 e um nó literal aprovado. Cinco hashes iguais ao manifesto congelado, DTO SHA `a523bc0e3ffa7470db02c15bac244211084173c6c24643591554c6565c9044b7`. Requests0/256 MiB ambos grant0, transporte64 MiB, sem cache, todos os campos idênticos exceto request. Stock Python/Rust/MP todos true, seis projeções exatas, 4.030 arrays SHA `318f8d7e09bf3c0ce7d1e065231ba0891dd9bb7273430b52ce3da936a1d0a7ab`, trace canônico `6386320604a481781389b9ab75858b0e5e469c62ded0c0eb0cb00a9db6728b19`, cinco teachers, 918 chamadas/21.114 linhas iniciais em ambos. Native 422 dispatch/readbacks, 94.611 propostas/observadas, upload10.610.692/down10.596.432 B idênticos, zero erros/unknown/invalidações. 2 updates, 2/8 arrivals cada engine, ciência inconclusiva. Recusa de reserva confirmada, nenhum ganho de cache.

## 3. Limites, implantação e revisão

Conta de operações e memória modelada não equivalem a tempo físico, RSS, robustez ou desempenho qualificado. Worker real com software adapter Chromium (não dispositivo físico). Os resultados científicos originais negativos/inconclusivos permanecem; MP04, MP05 e qualquer promoção pública/Auto ficam pendentes. Os casos 12D e 20D são de recusa de reserva, não de performance. Os 25 arquivos do harness F9 permanecem no candidato pinado (diff exato verificado contra c0f13427, 24 arquivos V4 mais a adição prospectiva); não juntar testes experimentais com dependências ao CI público. Não há código novo de produto para integrar neste MP13: somente estado, handoff e conclusão aditiva na arquitetura. O produto privado padrão continua off; não muda seleção, roteamento, EPI/MEPI, MAX ou stable. Os resultados negativos V2/V3 e correção MP14 são preservados. Testes padrão E Firefox de exportação de configuração apresentaram falha intermitente pré-existente; não há evidência de regressão MP14, mas a publicação geral não fica aprovada por este gate.

## 4. Checklist Apêndice E

| Item | Critério | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | F9 | Caminho privado Workers, nenhuma mudança em DTO/public route | CONFORME |
| 2 | Status/diagnóstico/proveniência | F9 | Source/tree, 48 assets, browser, contadores de native/cache | CONFORME |
| 3 | Testes prévios | F9 | 69/69 e continuação 3/3 (cada nó separado) | CONFORME |
| 4 | Confronto independente | F9 | MP10/MP04 íntegros, 6D curto e VANT40/12D/20D exatos | CONFORME |
| 5 | Ownership | F9 | Apenas harness F9, produto MP14 já aceito | CONFORME |
| 6 | CPython/Pyodide | F9 | Gates anteriores CPython/ABI, Worker real Chromium software | CONFORME |
| 7 | Schema/migração | F9 | Sem schema/DTO/seleção pública | CONFORME |
| 8 | Evidências | F9 | Quatro ZIPs, CRC e hashes verificados; todas as células | CONFORME |
| 9 | Experimental | F9 | Cache default off, nenhuma afirmação de tempo/Auto | CONFORME |
| 10 | Limitações | F9 | MP04 inconclusivo, MP05/MP06 não aceitos, negativos preservados | CONFORME |

## 5. Parecer independente

Parecer F9: accepted.

Commit SHA auditado: e0d154b7a9dff2dc9e17ace633e1ea94bac19ef5.
Revisor independente: F9.
Data (UTC): 2026-12-25.

Aceite exclusivamente diagnóstico MP13, no Worker real com adaptador software, preservando MP04 inconclusivo e todas as limitações anteriores. Nenhum aceite de tempo, memória física, hardware, UI ou Automático.
