# Parecer independente F9 — WP-P13-WG-RVSP04-F9-REAL-WORKER

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Gate privado experimental de teacher isolado, variante A, seis células/cinco fronteiras cada, sem treino GPU ou rota pública. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Mesmo SHA/tree/35 fontes, seis jobs reais e receipts sanitizados, 18 snapshots CPU regenerados independentemente, hashes raw/represented/params/split/physics. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Prereg P01–P04, corpus 10k dot Fraction/Decimal sin, quatro witness h/k ±, zero/uncertain, protocolo e tolerâncias congelados antes de GPU. | CONFORME |
| 4 | Confronto independente | Sim | 30/30 fronteiras native software e CPU FP32/raw64/represented, 139.698 candidatos válidos, 4/4 divergências nativas corretivas construídas e uma natural. | CONFORME |
| 5 | Ownership e expected values | Sim | Harness F9 separado; modelo e oráculos RVI01/P01/P02 originais, F7 fonte invariável A1→A2; zero alteração produto/EPI/MEPI/Auto. | CONFORME |
| 6 | CPython/Pyodide | Sim | Literal remoto Worker dedicado software real Chromium151, Pyodide0.27.5, release49; CPython oráculo e independent receipt check. Hardware não qualificado. | CONFORME |
| 7 | Versão e migração de schema | Sim | ABI privada 100 palavras metadata e leitura terminal128 palavras, precisão seletiva A; sem migração pública/default. | CONFORME |
| 8 | Evidências e resultados | Sim | Seis jobs A2 success, 120 teacher maps/753 diagnostic maps, DS e dual reference regret abaixo de limites, faults e lifecycle aceitos. | CONFORME |
| 9 | Classificação experimental | Sim | Aceite de teacher/software isolado, sem heap real, timing comparativo, qualidade final de política, treino completo ou certificação universal. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | A1 três sucessos/três falhas preservadas integralmente, A2 correção exclusivamente harness e progresso, RVI04 negativos ainda PENDING; A3 sem uso. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora F7.
- Commit SHA auditado: 7ccd877ff22ecd769129aaecefe231221e7a5df9
- Tree auditada: 956853e6c16563e5e470b7502d16db220f2976c7
- Base: 9e38dbdc6cad952a3471ad7bf58f72e21f32532b, A1 mantida negativa.
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: P04 gate independente funcional/científico **somente teacher seletivo isolado**, Worker WebGPU software real e snapshots CPU RVI01 congelados, sem qualificação de GPU física, tempo, memória real, ator, produto, Auto ou treinamento completo. P03 pode ter aceite independente de engenharia no mesmo candidato invariável; não libera RVI04/RVI05/RVI06, u40 ou qualquer rota pública.

## Identidade, literal e histórico

GitHub Actions run A2 52040973921, manual uma execução da matriz completa, seis jobs todos completed/success. Manifesto de fonte SHA256 bd5d3590ab7fe1699cc79c9d2532241db6a8c535c729c36936d9e2bea4e4bf80 35/35. F9 verificou remote compare ahead1/behind0 exatamente quatro arquivos (PREREG append, worker/browser harness, manifest) sem alteração de fonte científica ou estado. F7 kernel SHA256 5fb89ed9e3f14eb365bb30873fe6bb9bd57727bd619aa66ce0b2dbfb535abfcb; session 044a68e2bec5f5631f3351377547c74a819c50ea18c18165dd44a6664b0fb201; testes f6e71515122835ffd19531927f34402887054c99d9d86b5ba288cbc2027149a1; inalterados A1→A2. F9 worker 74f2ede05f27d9acc535f08e61d86aa6162240c238d0a828ee809cf6b94ce47c, browser 2bb851d2547a0cff3c7b65fc26b8b35854b8c764413bc6ba7f68b2070a6e8948, CPU checker 3b9c2619079af5ea2ecd02e58e8d5094611e2e6cd37ed8ad102aba49b53d7846, fixtures d7c61008d0b6f9020d66158ac5ca969696a560bee37209cacd6be0ea126832f5, PREREG 7a908fb0098bd765ffc99f96a81e98656a03b7ae7358c2afd66698859145bff3, workflow 0957427a8b3bff11d06ce1c9148f67bad35978bbbd15e089e08ba8667493c9d2. Preamble original RVI03A e quatro RVS00 pins intactos. Todos seis releases idênticos, 49 assets, release manifest SHA08a035d4092a9dcc0440223406a169db6314580e7d09be46d124dc8a8a64b27f, wheel c77125e3e494c140edf5bee95980522165b11164fa3c57fd8004685dd415079d, production Worker c2720d8edd03499daeda84551d226c0421e6acc75c1bd8e91477577f2e7faf94, Pyodide0.27.5 e Chromium151.0.7922.34. Locked Node24.22.1/Python3.12.14/Rust1.100.1 conforme workflow, sem claim GPU hardware.

Literal remoto conferido nas seis células, inclusive build e verificação da release, nenhum skip:
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts && npm --prefix web run build && RVSP_RECEIPT=/tmp/wg-rvsp-worker-receipt.json RVSP_PRIVATE=/tmp/wg-rvsp-worker-private.json timeout 300s python tests/performance/webgpu_rvi_selective/browser_gate.py && RVSP_RECEIPT=/tmp/wg-rvsp-worker-receipt.json RVSP_PRIVATE=/tmp/wg-rvsp-worker-private.json timeout 300s python tests/performance/webgpu_rvi_selective/cpu_check.py
```
F9 também executou localmente prefixo governança393/436/33, format427 strict/1982 legados/141 arquivos, typecheck e Node25/25 sem skips (rc0, SHA256 stdout+stderr 22b82e9523c3625ceb0a1240bd825478c336cb499683ccf2850d892d0b22abc7, 2484 B). Acomodações somente leitura PYTHONDONTWRITEBYTECODE=1, RUFF_NO_CACHE=true; full build e browser exigidos e efetivamente passaram remotamente, não inferidos do prefixo local. F9 verificador suplementar independente de receipts, script SHA256 caabdb8a7769bc85fea4e9b57b3cdca152f5423781fa3747dec28f8c5dc7b88f, rc0: abriu seis CRC ZIP e apenas receipt/status, comparou source/tree/manifest, release, regenerou 18 snapshots e hashes a partir de CPU RVI01, todos predicados, counts/masks e suplementares exatos. Nenhum conteúdo privado CPU/GPU persistido no artifact.

A1 run52039204870, candidato9e38dbdc6cad952a3471ad7bf58f72e21f32532b/treeb076b50aeda4c576c0d9db4aeca6a1fa9e5f0f49/manifestec8ec8ff76b5ee9c57baadd6a4442a4b70665f8aacfd56f2a77b3d7b2a82b27a: 3/6 pass (ring), VANT0 erro de input do harness arm softwareRefused, VANT9/17 watchdog. Histórico completo com seis artifacts/checksums e métricas preservado por append byte-exato em PREREG. VANT0 arm normal herdava 75000ms software diagnostic; independente F7 reproduziu timeout antes do adapter em Node/Pyodide real com lifecycle mock, normal 30000ms existente reconduz a software_refused. A2 corrigiu só input do arm demonstrado e introduziu progresso sanitizado com bounded/atomic receipt, sem alterar algoritmo, fonte F7, ordem, candidatos, duração ou tolerância principal. Mesmos deadlines285s Worker/300s browser+CPU separada, nenhuma redução. A1 permanece negativo: não reaproveitado para formar mosaico de aceite, A2 completou as seis células do mesmo SHA em execução própria. A3 não utilizada. Node/lifecycle mocks e preflight CPU sintetizado não utilizados como prova de ciência; somente receipts reais.

## Seis resultados A2 — evidências independentes

| Célula | Job | Artifact | ZIP bytes / SHA256 | Receipt bytes / SHA256 |
|---|---:|---:|---|---|
| ring0 |160909368532|17948661485|4398 / 78f7e49cfd0f7ea2fb9ca54a0047bacf0064d58bf49b71e0b208bfcd16e3dc04|15984 / a126309f598d4215e0c6398513e3ae77de082e4b2c44a5d095902585fd6a94f5|
| ring9 |160909368551|17947962771|4861 / 9b1ffecbd4a04b28e7894fa914e80ccaecc696b325b17142557b92acec9d7c6e|16984 / 2b11d616e40e7fca0fcea7a34fb6a4d89ecf86fe1fdbb0c32fa5268da4e71358|
| ring17 |160909368711|17947514359|4657 / 4c18962575dde13f29e4d40b77965ec5364830f429f834d5e455512c82a4d8a0|17297 / 90fb64f445f37e7cbefc3d26cd73e8803daec905c1ed4658d7ed805749b3b958|
| VANT0 |160909368397|17947773565|4365 / 914af50923707f03902b31c9bc81ce9bec87e56c2199a0524df76c1f0595417b|15939 / 41219fd4b263533b173d3ef1f36f73c1228f4f7633a7b777b4193819da8c4886|
| VANT9 |160909368570|17948492307|4479 / 250270dd39e55c9d85bd1b3bf9215480bfd6b90233d428ba96811298a0320d68|15734 / 48fdeb2978ebb6fb8abc5ef31333edc092f723dce2d2b9c9e93b27584eb61035|
| VANT17 |160909368492|17948038435|4365 / 4dc0df0852cd47c48ae5b8192ba6bedd53e56e8f2d4a93608f3fe01701122c40|15619 / 3bc85ddf8990ff0fdf160456934e193094eed4af69c1107befd6f5bd8251a71f|

Todos status complete/success/functional/science/software true, progresso complete/20 teacher e mesmo total diagnostic, zero native_errors/proxies/liveProxyAtNative/remaining_python. Guardar tempos de progresso apenas como observação do gate para verificar deadline, não benchmark: ring0 200940ms, ring9 166812ms, ring17 228731ms, VANT0 262297ms, VANT9 261932ms, VANT17 269789ms (<285000ms); incluem preparação, observador, bootstrap, diagnóstico e arms suplementares, não tempo do motor seletivo. Não atribuir motivo a VANT9/17 timeout A1 (não havia last-stage). Same deadline A2 completou, possivelmente variabilidade do runner, causalidade não demonstrada.

### Carga e métricas

Seis células, 18 snapshots CPU verdadeiros (antes updates 1/2, final), 30 fronteiras independentes, 28.800 origens, N1536/V96, 20 teacher chunks C256 por célula e 150 max de all_vjp diagnóstico separado por célula. Em todos os snapshots e comparadores, physique raw original e secundária FP32 promovida conferidas por bytes e params idênticos, não reproduzir pesos GPU A2 de RVI04 apagados. Candidatos originais e ordem estrita; nenhum candidato adicional do algoritmo. Diagnóstico posterior terminal, não feedback CPU. Stage-local sem incumbente, regret final contra ambos legados raw64/FP32, sem exclusões de regret.

| Célula | Origens | Candidatos | Guardados/resolvidos | Calls teacher/diag | Max DS h/k abs | Max final regret raw64 |
|---|---:|---:|---:|---|---:|---:|
| ring0 |4800|33600|36/36|20/132|4.218847493575595e-15|4.8366549099121414e-8|
| ring9 |4800|33645|25/25|20/135|4.6629367034256575e-15|6.280283082471527e-8|
| ring17 |4800|33654|24/24|20/135|6.439293542825908e-15|7.75193816915376e-8|
| VANT0 |4800|29472|21/21|20/117|5.717648576819556e-15|1.3363092055129755e-7|
| VANT9 |4800|29274|13/13|20/117|3.885780586188048e-15|1.3007996224612128e-7|
| VANT17 |4800|28926|12/12|20/117|7.549516567451064e-15|4.079999893491504e-8|
| Total |28800|188571|131/131|120/753|7.549516567451064e-15|1.3363092055129755e-7|

6.851 no-proposal, 7.092 initial terminal, 14.726 unguarded safe, 131 guarded/resolved, 0 unresolved natural, 0 false-negative; 131/14.857=0,88174% dos nonterminal admissíveis. 139.698 stage candidates valid, 42.380 excluídos somente suavidade gradient (97.318 restantes; não excluir regret), final 21.949 valid/5.732 gradient exclusions. Zero diferença nonbitwise no matching de ação projetada (delta0). Um caso de divergência h natural efetivo em VANT0 ordinal1 train (vencedor inicial antes update2 em snapshot CPU), 6 guards nessa fronteira, todos6 resolvidos/validados, false-negative0, h_disagreement1/k0, DS max5.551115123125783e-15, local raw64 regret2.86700186924449e-8, final raw64 2.8676499952418055e-8. O predicado de guard da linha1141 histórica passou nessa mesma fronteira, mas receipt sanitizado não guarda ordinal da divergência natural; não afirmar que foi exatamente linha1141, nem que checkpoint de treino GPU RVI04 foi reproduzido. Prova de ação/recovery não vacuamente positiva independente pelos quatro canários controlados também passa.

| Máximos por fronteira/grupo (não pool de percentis) | Score | Endpoint | Gradiente | Rel95 | Regret max | Regret p95 |
|---|---:|---:|---:|---:|---:|---:|
| Stage FP32 |1.1324882507324219e-6|7.063150405883789e-6|1.296401023864746e-6|4.5552224037237465e-6|1.1920928955078125e-7|0|
| Stage raw64 |1.1320439976536534e-6|7.06937207795022e-6|1.3103703517536314e-6|4.530722961240488e-6|1.1859748438869389e-7|0|
| Stage represented |1.134924780266111e-6|7.072137480412799e-6|1.3095674921137501e-6|4.509646308942709e-6|1.1859711146477991e-7|0|
| Final FP32 |1.1324882507324219e-6|7.063150405883789e-6|1.296401023864746e-6|4.871138571616029e-6|1.7881393432617188e-7|0|
| Final raw64 |1.0506461042281146e-6|7.06937207795022e-6|1.3103703517536314e-6|4.892551422933506e-6|1.3363092055129755e-7|2.3651086644704833e-9|
| Final represented |1.0505394016924186e-6|7.072137480412799e-6|1.3095674921137501e-6|4.8965609064908794e-6|1.3458221803652748e-7|2.3668974558077593e-9|

Todos ≤1e-4 e regret p95≤1e-5; max original e used du errors 1.341104507446289e-7. DS h/k abs≤1e-9. Não inferir paridade bitwise de parâmetros futuros ou estabilidade global.

### Prova nativa, conformance e arms suplementares

| Rota agregada natural, excluindo suplementares | Model uploads | Physics uploads | Dispatch | Submit | Copies | Terminal maps | Upload bytes | Download bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Teacher seletivo |18|18|720|120|240|120|740748|14745600|
| Diagnóstico original all_vjp |18|0|753|753|753|753|6069000|18102816|

Cada snapshot seletivo 7 buffers, binding6, 3 módulos/4 pipelines, 1 model+physics upload, 6 dispatch, 2 copies e 1 terminal map por chamada, input4+24n, staging512n; nenhum map intermediário, 0 proxies em await. Explicit GPU allocation 319.200 B ring /319.092 B VANT; original diagnostic resident 113.400/113.364 B. P02 reserva conservadora modelada 62.733.872/59.064.280 B, não heap ou RSS. Limites reais registrados maxBuffer268435456, storageBinding134217728, groups65535, invocations256, xsize256, storage buffers8. Insuficiente limite é evidência estrutural Node/P02, não fingir hardware inadequado. Sem coexistência de teacher/diag; 18 sessões e 18 residents distintos fechados, sem cache de compilação em A2. Nenhuma alegação de benefício computacional a partir de bytes/timing.

- Ring0 RVS00 core regression: 26 dispatch,16 submit/map,10 alloc/destroy,10 pipelines, upload100008/download287168 B, quatro fixtures originais.
- Ring9 conformance actual 10.000 dot cancellation: 0 refusals, 9.923 resolvíveis/77 marginais, max abs2.708944180085382e-14; sin1029 (2 refusals subnormal,1026 resolvíveis/1 marginal), max2.55351295663786e-15; edge18 (8 refusals/8 resolvíveis/2 marginais), max4.440892098500626e-16. Hashes input/truth exatamente prereg; um dispatch/map cada em rota aritmética separada. Sinais de todos os resolvíveis corretos, zero exato preservado e refusals tipados. Sem garantir DS além do domínio declarado ou em hardware físico.
- Ring17 todas quatro h+/h−/k+/k− observaram desacordo real do native original no mesmo estado/incumbente; cada um corrected=1, delta du 0.0001480897335568443 / 0.00014808976266067475 / 0.00014804478269070387 / 0.00014804476813878864; regret0 / 9.179115295410156e-6 /0 /9.179115295410156e-6. H/k e ambos sinais; VJP/direção corrigidos observáveis e score inicial preservado, mesmo conjunto de candidatos. Exact zero nenhum desacordo/du delta0/guard resolvido, uncertain typed numerically_uncertain, no partial. Confirma efeito real, não apenas contagem ou dot separado.
- VANT0 cap0 resource_limit; insuficiente RESOURCE_LIMIT; normal software_refused com prazo normal30000, ordem/stale/foreign/parallel unsupported_profile; signedZero identity/nativeBits true e 1 chunk, DTO/params/options caller modificados após open assíncrona não afetam dado destacado, binário −0 upload confirmado 0x80000000. Comparação identidade e no proxy.
- VANT9 cancel/timeout reais atingidos, motivos cancelled/timeout, last_completed=1, remaining=0, recuperação positiva; arm fault timeout1000ms congelado separadamente, prazo principal sem alteração.
- VANT17 loss e metadata fault reais atingidos, device_lost e invalid_readback, last_completed=1, remaining0, recuperação positiva.
Distribuição suplementar completa no conjunto, não afirmar repetida em todas seis células. Nenhum resultado parcial publicado em falha; raw temporário eliminado e somente receipts/status do artifact. A2 prova funcional/científica do escopo bem delimitado.

## Disposição

Aceito P04 no candidato exato para permitir aceite P03 no mesmo código. Q01 referência CPU não trivial e P01/P02 precisões estruturais preservados; mesmo P03/P04 aceitos **não** significam autorização automática de nova integração de treino/qualidade, u40, ator, RVI05/06 ou promoção do motor. RVI04/04A A1/A2 anteriores continuam PENDING bloqueados, A3 anterior não utilizada; desta campanha P04 A1 permanece registro negativo e A2 positivo independente seis inteiro, A3 P04 não utilizada. Necessária disposição explícita do coordenador para nova campanha de treino residente, mesmo modelo/carga/quality prereg, benchmark físico e decisão posterior; nenhuma afirmação de economia de tempo, memória real, autoridade sobre GPU física, controle geral ou produto. Stable e EPI/MEPI intactos, Rust/Auto inalterados.
