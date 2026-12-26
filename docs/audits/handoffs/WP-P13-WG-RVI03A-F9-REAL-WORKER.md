# Parecer independente F9 — WP-P13-WG-RVI03A-F9-REAL-WORKER

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Gate privado congelado por SHA/árvore/manifesto, quatro fixtures RVS00 e sessão F1 real, sem RPC público. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Adaptador software confirmado explicitamente; receipt complete, primeiro resultado negativo preservado; identidade e 16 adversários verificadas. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Roster C256, tolerâncias RVS00, seis passes, reserva C64 e limites congelados prospectivamente antes da primeira execução. | CONFORME |
| 4 | Confronto independente | Sim | Comparadores RVS00 e oráculo RVI01 FP32, quatro reports e prova F1 em browser real; F9 recomputou contadores e predicados do receipt. | CONFORME |
| 5 | Ownership e expected values | Sim | Harness/workflow exclusivos F9, código F7 imutável desde candidato; fixtures e comparadores históricos intactos. | CONFORME |
| 6 | CPython/Pyodide | Sim | Gate prepara referência independente CPython e abre sessão RVI02 real em Pyodide, sem mocks para prova aceita; build completo e Node. | CONFORME |
| 7 | Versão e migração de schema | Sim | Gate privado sanitizado e versão RVI02 mantida; sem mudança de DTO público/migração. | CONFORME |
| 8 | Evidências e resultados | Sim | Run 52018634768, ZIP/receipt retidos, 26 dispatch e 16 copies/maps/submits, prova separada da sessão abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Dedicated_worker_software_functional_only, sem produto, Auto, stable, hardware ou desempenho. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Primeiro gate falhou e foi diagnosticado; qualidade RVI01 ND, RVI00/MP18 bloqueados; RVI04 ainda deve provar treino/Adam. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — revisão científica e de engenharia, não implementadora dos kernels F7.
- Commit SHA auditado: cd949e964a97034e3be547c6f34c49d2735c4afb
- Tree auditada: c7ffb79fd635543ae1e57cf399fcb0e6dcf5510e
- Data (UTC): 2026-12-26
- Veredito F9: accepted
- Escopo: Worker dedicado experimental real, WebGPU em adaptador **software** explicitamente rotulado, prova funcional privada. Não qualifica hardware, tempo físico, memória física, treinamento completo, qualidade de política, produto, UI ou Automático.

## Identidade imutável e evidência

Candidato corrigido na main, parent 56ad05e931304d6290a24e604077c297fd56fd36, árvore c7ffb79fd635543ae1e57cf399fcb0e6dcf5510e. Manifesto `tests/performance/webgpu_rvi_worker/SOURCE_SHA256.txt` SHA256 9eef5ddd7179498229ef026f039d99f626552b47c2d97b92781d918c7f93d781, 20/20 caminhos conferidos independentemente. Kernel F7 SHA256 224a5a4c6c9888d44a1667a14db7fdcedcde628e98715a6dae63224819d279fe, sessão 9438628e756be795a85f3983a6cb88c3a79b9de690233d57eb995e2b1f12d474, testes Node 530c01b7930c0ea3e5165e63d5f2a3270f476be03cdf480845ad84ea624246b8. Harness Worker 28cf9272006d1aa134cc38a07053488eac8e35f6f0e55a416008209be15b7992; browser gate f653d02bc6ad2e8465939e7b7066f11b4ae3b285241f82778909dfdc0210f75a; workflow 6a8327af4747ae5bfa7d95f834eb2354e6432a712e4160392bd1620e58a314ad. Os quatro hashes de fixtures RVS00 e comparador histórico permanecem os mesmos do manifesto prospectivo. Nenhum expected value regenerado pelo produtor.

Run GitHub Actions 52018634768, job 160837500661, tentativa 1 deste run (segunda execução real da campanha): todos os steps concluíram success, inclusive literal e upload. Artefato 17939143038, ZIP 2.275 B, CRC OK, SHA256 cbd4edd0cd2dc30131cd9a6f4e7e70e98ae6d3f172353ea4557ab8da285fc868; receipt.json 6.577 B SHA256 8c8d74a1ba2352708ca8308cd561d82a27d568829d3600a21030a0bd894fc218, status.json 36 B SHA256 d9abc57713907ec4806442ab3870fd24a264a0169f1bfc93a5f5113c5b17abcd, stage complete/success true. F9 baixou ZIP e conferiu independentemente integridade, esquema sanitizado, SHA/árvore/manifesto, roster, predicados numéricos e recomputou contadores do roster prospectivo. Chromium 151.0.7922.34, Pyodide 0.27.5, setup locked Node/Python/Rust/Playwright do workflow. Release manifest 00ec95a3e596edcbd096af3d58d665b460ef44c173ad5605127954983d135084 (48 assets), wheel 5f85ba5daa0c45469ac25429430fb432e6dac2350834fc564038b96f159b133f, production worker c2720d8edd03499daeda84551d226c0421e6acc75c1bd8e91477577f2e7faf94. O Worker de gate dedicado importa módulos compilados exatos: kernel 2a9eefba2d35c09aa8bcb2a83dda01706503f434d9e388bd6067d0f08a8a6137, sessão 387acfa4be7902dff31faa5ee518c26cb44dc0ee1c2990e47e8dfe6286b50ce3, registry ce741426a4df1cd9f2caad54eb58cedd95d0f9f6a6eef2245c18161bba72fb68, comparators 2d401ef63949665f59e2dc9f9437839308448b94f255ad707c06e837039da0f0, session fixture 352b3ec38dd99ebc2c90cbb589dc50a3969d530c3cdb539eca92a75acb9852fc. Não confundir este gate com caminho de despacho público do Worker de produção.

## Histórico negativo preservado

Primeira execução real 52017472821/job 160833773910, SHA 56ad05e931304d6290a24e604077c297fd56fd36, tree fe53df1814a18086ff2347787e980e8b7aafc6cd, manifesto 67628cec160a1a10fb7b6ab27726dcd1719534a5f9cf3e75226cc4a80aa37fd4. Literal terminou 1, artefato 17939302294, ZIP 429 B SHA256 d6610173f8b3bed5f0fae2b3ad85c9c10a2c6851c1155c59e45b8ce6fda0b811; receipt 179 B SHA256 2341fe8eec3acdb3603b1c0760ca3a600b34bd7d04ec4990f14b2953450d7fa2 stage worker_failure/session_positive/unsupported_profile. Não há aceite parcial ou prova positiva numérica desta tentativa. F7, F1 e F9 reproduziram independentemente na ponte Pyodide real que Python None virou undefined nos três campos passivos raw.cost, typed.cost e checkpoint.targets. A cópia owned() V2 recusava undefined antes da alocação. Revisão V3B normaliza para null exclusivamente na cópia destacada de PyProxy.toJs; valores JS ordinários undefined e NaN ainda recusados. F9 confirmou materialização byte a byte, delta somente sessão/teste/manifesto/registro negativo, 20/20 hashes, executou Node 11/11 e pré-verificação com distribuição Pyodide + wheel bloqueados real, DTO ring seed0, três folhas undefined→null, identidade/splits 1536/96 preservados e zero sessões restantes. F7 também verificou abertura/fechamento com dispositivo de ciclo de vida simulado; isso foi preparação, não prova GPU. Nenhuma mudança WGSL, fixture, comparador, tolerância, prazo ou workload no segundo gate. Dois de três ensaios máximos consumidos, sem terceiro necessário.

## Literal e critérios prospectivos

`python scripts/project_governance.py && python scripts/check_python_format.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_rvi_kernel_async.test.ts && npm --prefix web run build && RVI03_RECEIPT=/tmp/wg-rvi03-worker-receipt.json timeout 300s python tests/performance/webgpu_rvi_worker/browser_gate.py`. Execução real literal CI concluída sem skip ou relaxação. Pré-verificação local governança 430 registros/388 aceitos, Ruff 415 strict, typecheck e Node 11/11. Build/manifesto/release completo no gate remoto (setup Rust/WASM, locked assets). F9 conferiu independentemente 20/20 hashes e repetiu Node11/11. Limite externo browser 300 s, timer Worker 285 s, init/run internos preservados; não interpretar duração como benchmark.

## Prova numérica comparada às quatro fixtures RVS00

| Fixture | Candidatos | Admissíveis | Origens válidas | Excluídos grad. | Δ score máx | Δ endpoint máx | Δ grad. máx | rel95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Ring inicial | 405 | 405 | 81 | 139 | 1,21027e-7 | 4,47504e-7 | 1,36661e-7 | 1,57537e-6 |
| Ring descida | 162 | 162 | 54 | 82 | 1,19209e-7 | 4,38078e-7 | 1,34110e-7 | 1,44041e-6 |
| VANT inicial | 655 | 257 | 69 | 26 | 2,38419e-7 | 6,31809e-6 | 2,71946e-7 | 3,02632e-6 |
| VANT descida | 150 | 114 | 48 | 18 | 2,38419e-7 | 6,29900e-6 | 2,38818e-7 | 3,36936e-6 |

Predicados max score/endpoint/grad e relative p95 ≤1e-4, regret max ≤1e-4/p95≤1e-5. Regret máximo e p95 ambos zero em todas as fixtures, definido localmente por estágio sem incumbente. Máscaras, terminal e comandos exatos nas comparações correspondentes confirmados por gate. Same-shader greedy ação/score/grad erros exatamente zero (limites 2e-6/1e-6/1e-4). Ring 81 origens válidas, 405 iniciais/162 descida, 81+81 VJP tentadas, empates 17/17. VANT 131 origens,69 válidas,655/150 candidatos,69+69 VJP tentadas, empates 11/12. Compiladores: zero erros/avisos/info. Nenhum resultado qualifica dinâmica, controle ou treinamento de outra classe.

## Contadores nativos próprios e sessão real

C256, roster congelado (all_vjp positivo, greedy negativo somente nesta notação): ring [256,149,-81,256,149,162,162], VANT [256,256,143,-131,256,256,143,150,150]. Verificadas 26 dispatches (12 ring,14 VANT), 16 submits, copies/maps/unmaps, 100.008 B upload (inclusive dois uploads do modelo por perfil), 287.168 B download, 10 alocações/10 destruições, 10 pipelines. Transações greedy têm seis passos score/redução/VJP inicial, score descida/redução/VJP final, sem transferência intermediária; uma cópia/map/unmap por chamada. As demais são all_vjp. O Worker checou encoder order, bindings, tamanho/uso de cada buffer e writeBuffer/copyBufferToBuffer, upload do modelo, não há pipeline síncrono ou dispatch indireto. F9 recomputou bytes/dispatch/lanes por chunk do roster, independentemente. Inventário real de buffers alocados explicitamente: ring 113.400 B (modelo 1.780), VANT 113.364 B (modelo 1.744), cada 5 buffers, fórmula 4+436C+modelo. Não são heap, RSS/PSS nem memória de driver.

Prova separada C64 usando F1/RVI02 real, ring seed0, oráculo RVI01 FP32 independente: 64/64 válidas, erro score máx 1,1920928955078125e-7; identidade/scope private_structural_unverified, checkpoint update0/digest mantido, ticket geração1/update1, Python ready→active, sem publicação de treino. 320 candidatos iniciais,126 descida,64 VJPs iniciais/64 finais, 6 dispatch/1 submit/copy/map, 3.320 B upload/7.168 B download, 29.688 B buffers explicitamente alocados (modelo1.780, C64), reserva RVI02 modelada 32.208.112 B dentro de 64 MiB solicitados. 16/16 negativos/recuperação positivos: software refusal normal, cap zero, cap insuficiente, cancel pré-init, stale, foreign, offset, parallel, closed, cancel pendente, timeout, loss, corrupt, finite command corrupt, cancel in-flight do init, recovery. Canary em native pipeline/map alcançado, descarte/cleanup obrigatório e nova sessão. Zero PyProxy ativo nas fronteiras nativas, final0, Python sessions0, worker_errors0. Gate real de software, não simulação nem mocks. Reserva modelada não é memória física.

## Disposição

Aceite RVI03A apenas como verificação independente da integração privada no **mesmo candidato**, condicionando o aceite RVI03 F7 à fonte invariável. Não alterar EPI/MEPI, stable, Auto, despacho público, MP04/05/06, RVI00/MP18 bloqueados ou aceites históricos. RVI04 deve ainda comprovar treinamento modular residente, regressão/Adam, checkpoints e comparação com RVI01; não existe garantia de qualidade da função valor/política no u2. Nenhuma evidência temporal/física, qualificação ou promoção do motor.