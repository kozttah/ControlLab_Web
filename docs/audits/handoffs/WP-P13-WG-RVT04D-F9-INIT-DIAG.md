# Parecer independente F9 — WP-P13-WG-RVT04D-F9-INIT-DIAG

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Diagnóstico privado aditivo ring9, `openPrivateRVT` exato A1, original75s absoluta/300s browser, nenhuma chamada de treino. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Native init prefix ordered; allowlisted phase start/end/error, monotonic ceil clamp75.000; counts, raw source pins and bounded receipt; timeout localizado. | CONFORME |
| 3 | Testes analíticos prévios | Sim | 26/26 sintéticos, early timeout/extra fields/bool/malformed/invalid order/ND/replay do prefixo, F7 lifecycle double real Pyodide full open classifica ND, não evidência nativa. | CONFORME |
| 4 | Confronto independente | Sim | Worker real software com API nativa observada, original A1 build idêntico, um await pendente pipeline_scan, original typed timeout, prova zero trabalho numérico e cleanup. | CONFORME |
| 5 | Ownership e expected values | Sim | Somente 6 arquivos novos F9 nos caminhos formalizados, nenhuma alteração F1/F6/F7, gate original, produto, matemática ou estado de aceites. | CONFORME |
| 6 | CPython/Pyodide | Sim | Literal CI/Chromium151/Pyodide0.27.5 Worker real software, zero proxies vivos; não execução física. | CONFORME |
| 7 | Versão e migração de schema | N/A público | Receipt separado `private_software_init_diagnostic_only`, nenhuma mudança RPC/default. | N/A |
| 8 | Evidências e resultados | Sim | Run único, artifact CRC/SHA e receipt exatos, 41 fases ordenadas, 5 pipelines completos e pipeline_scan pendente até original timeout. | CONFORME |
| 9 | Classificação experimental | Sim | Success apenas de localização de timeout, opened=false, science=false, training=false. Sem resultado numérico/performance ou qualidade. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Todos seis A1 0/6 negativos preservados, nenhuma A2; localização de await não prova causa interna do compilador, exige correção causal verificada antes de nova campanha. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora do kernel F7/F1.
- Commit SHA auditado: aca342bde70f12bcf89a0d92431aa552cf532ce1
- Tree auditada: 982dc3c4259bbda1bacd963e59e52e53f96189c6
- Base: 016e42e3e103b661801c457fa095293470982c65 (plano RVT04D e A1 negativo, 397/442/33).
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: somente diagnóstico de localização da falha de abertura do RVT04 A1 em uma execução Worker real software, sem treino, sem mudança matemática, sem alegação de desempenho, qualidade, produto, Auto, dispositivo físico, EPI/MEPI, ator, stable ou aprovação de RVT03/04/05. Nenhum A2 consumido.

## Identidade exata, literal e evidência

Diff remoto F9 confirma exatamente seis caminhos novos (nenhum anterior modificado), blobs verificados de forma independente e reconstrução SHA1 da árvore Git completa 2.318 entradas a partir de bf5826aa69741d4299d5f2abc3e307168940af96 e os 26 caminhos overlay exatos → 982dc3c4259bbda1bacd963e59e52e53f96189c6. `PROJECT_STATE.json` bbec799f5995bcb24483d3b5594452a167a6af1b permanece inalterado, 397/442/33, RVT04D e RVT03/04/05 PENDING antes deste parecer; A1 negativo audit blob f83c33183ab46a8168513b53d3b6d8b591ca4c9a preservado. Manifesto original 65 paths SHA9fb666e65d3401105b622f662b6729a4bc133bb97d78d3f5317ffc37954b02c0 blob67491204f8191fb101e21d27b334dc9a9a750a48 inalterado e todos hashes verificados. Manifesto diagnóstico de 6 paths SHA da165647c6564c416346480534d53d796cbdeae9370c112beb32ecc8312df9ab blob6340479789ee8df72af7b6750caa91a5ccd71269, verificação independente de todos conteúdos/pins.

- `.github/workflows/wg-rvt-init-diagnostic.yml` blob114b66af5e769533d05f1cb513c78283c5458246 SHA c9cfecc728f3edeca797bd92aa0634fefc8518dbd09094db9e893552a7382695.
- `tests/performance/webgpu_rvi_selective_train/init_probe/PREREG.md` blob1613d08c59b152e1f8ee8245eff072c78e96ab28 SHA c00a71cf67047d961db52584344e51202db26972f9682812d234f2636ac0d267.
- `.../probe.py` blob51bf462c73db988fd349c6a7c56b624a3041ab64 SHA 88c6463f7aac6ac18e2b5db514e91ce16f540073a26ee4bd8261d22179aa05f4.
- `.../test_probe.py` blobbc1182aae29ed582932b1f7838d5752adb8577be SHA 46fbc4f02c364699a85394271fcf8c94bfe65ac3b44ea8bc8721d38280ba28ea.
- `.../worker_tail.mjs` blobabe93dcf0c9600cbdf4453c247b975171b37b701 SHA 3f3baeb67e00f2dd0dbf4743bc821d1cfe9d75a95ed86dada7ad5fa4583479d6.
- `.../SOURCE_SHA256.txt` manifesto diagnóstico acima.

Literal exatamente do WP (CI executou sem skip; release verify posterior também positivo):
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/performance/webgpu_rvi_selective_train/init_probe/test_probe.py && npm --prefix web run typecheck && npm --prefix web run build && RVT_INIT_RECEIPT=/tmp/wg-rvt-init-receipt.json timeout 300s python tests/performance/webgpu_rvi_selective_train/init_probe/probe.py
```
Local F9 preflight 397/442/33,435 strict Ruff, 26/26 testes de classificador sintéticos; YAML/bash/assembled Node syntax e Ruff check aprovados, build do Worker diagnóstico montado SHA ea0a378626d5ce763b5434bd646aebdaabb659aedf361c0c9ab6eefdd1c3e68a; 10 hashes de `make_site` correspondem aos recibos A1, bridge preflight12 SHA e3f65fa2d702a0cecf1e085b071ab750865d9c41f3ef669cfb309d02952b4182. Revisão independente F7 do código F9 e lifecycle double atual Pyodide/F1/Node: exatamente 60 phase packets,21/21 buffers,1/1 device,8 módulos/8 infos,9 pipelines completos,6 binds,5 writes e zero encoder/dispatch/copy/submit/map/range/unmap e proxy/sessões. Classificador corretamente ND_not_reproduced; **não evidência nativa**. Testes previamente congelados recusam early timeout (elapsed clamp final<75000 gera ND), count schema18 exato, bool/negativos/extras/malformed, fase incompleta ou fora de ordem, timeout em intervalo host não localizável, sucesso open classifica ND. Não se alterou nenhum prazo/algoritmo para obter a localização.

Única execução real manual `workflow_dispatch`, run52056804382 attempt1, único job ring9-opening-only ID160960415147, concluído `success`. Artifact17955195820, `wg-rvt-init-52056804382-1-ring-9`, ZIP1967 B SHA b9e5f1beb649c84a1faa288f5afb41f2ca69257b7ddbe1b557e170f709f00e1c, SHA também nos logs GitHub e metadados, CRC testado; somente receipt.json e status.json, receipt5261 B SHA adc96749d8490dd91d1abf1a3b438ea19a450e8bf41dd4e6cf7d9d66375bd6af, status `{stage:complete,success:true,science:false,training:false}`. Source SHA/tree/dispatch exatos, diagnostic manifest e original source/tree/manifest exatos. Original A1 ring9 fixture SHA9b72770bd9505c2bbebb4c1bc2b52d32953dda452fa72b1729bbe13aa88c7bcf; todos dez builds A1 recuperados exatamente (session c65103d8af1f0ca4089fcb392bf9d4aebc33d16998ab295c4b382f70d3c612a4, worker original16f57198599dcfd6306a06664241ed477355d0d9443b903b426b5dbce98ce250). Release original A1 **idêntica**, 49 assets, manifest85a8fa2a19f504bdb8e546bc1b2e6178d0f9ab55b8de245de6358618505a67c4, Worker de produção c2720d8edd03499daeda84551d226c0421e6acc75c1bd8e91477577f2e7faf94, wheel67a8df995daf4d07e88d6121c161fa91fe484dfc2abfbdbb92c21c7d853a78a1, Chromium151.0.7922.34, Pyodide0.27.5.

## Causa localizada (não root cause comprovada)

Receipt `scope=private_software_init_diagnostic_only`, ring9, `outcome=localized_timeout`, `localized=pipeline_scan`, `opened=false`, `reason=timeout`, `success=true` **diagnóstico**, `science=false`, `training=false`. F9 reexecutou classificador exact source diretamente do JSON sanitizado e obteve `('localized_timeout','pipeline_scan')`; verificou independentemente o serial prefixo e a aritmética temporal clamped. Uma abertura real software, deadline absoluta75s original, sem reset; instrumentação mede somente localização (não benchmark).

| Evento nativo/host observado | início ms | fim ms |
|---|---:|---:|
| opening |1|75.000 (erro, overDeadline=true)|
| requestAdapter |1|3|
| requestDevice |3|5|
| primeiro buffer |3.879|3.879|
| último buffer |3.881|3.881|
| module vjp / compilation info |3.882|3.906|
| module score / compilation info |3.906|3.918|
| module reduce / compilation info |3.918|3.920|
| pipeline score_lanes |3.921|5.356|
| pipeline reduce_initial |5.356|5.375|
| pipeline reduce_final |5.375|5.391|
| pipeline selected_vjp |5.391|43.064|
| module pack_witness / compilation info |43.065|43.068|
| pipeline pack_witness |43.069|43.136|
| module scan / compilation info |43.136|43.143|
| pipeline scan |43.143|**pendente** até 75.000|

O intervalo device→primeira alocação ~3.874ms inclui preparação F1 (não afirmar etapa interna específica). `selected_vjp` concluiu em ~37.673ms; `pack_witness` 67ms. `scan` compilation info 7ms mas `createComputePipelineAsync(scan)` permaneceu pendente durante os **31.857ms restantes** da janela, sem observar término. Não foi observada criação de `regression`, `adam`, `pack`; portanto falha não é cálculo Bellman/Adam, primeira amostra ou erro de convergência. Shader compilation-info bem-sucedida não significa pipeline compilado; localização não determina custo completo/raiz interna do Dawn/SwiftShader, nem prova que `scan` isolada demoraria mais que 75s. Não extrapolar performance física nem modificar orçamento/precisão/workload por causa disso. Causa plausível para investigação F7 é lowering/compilação do kernel scan e complexidade estática, sob o mesmo envelope e ordem; qualquer correção deve preservar semântica, guardas, contagens, tolerâncias, sementes, cargas e critérios de aceitação, validada antes de eventual A2.

Contadores observados reais: device1/destroy1, buffers21/destroy21, module5/info5, pipelines5 completos, binds3, writes5; encoder, dispatch, copy, submit, map, range, unmap, sync_pipeline, indirect todos **0**. Zero sessions Python, proxies, native errors, liveProxyAtNative. Nenhuma operação de treino/teacher/Adam/checkpoint/quality executada; sem nenhum dado bruto publicado. O awaited pending scan ficou tipado pelo timeout original, limpeza dos recursos realmente alocados comprovada.

## Disposição

Aceite estritamente diagnóstico RVT04D, uma única célula e uma chamada, sem consumo RVT04 A2. RVT04 A1 continua 0/6 negativo (documento `docs/audits/FASE_13_RVT04_A1_NEGATIVO.md` intacto), RVT03/04/05 continuam PENDING. A2 não é autorizado por este parecer: exige correção concreta causal e preflight independente, mesmas seis células/trabalho/75s, mesmos testes, limites, negatividade histórica e pins prospectivos. RVT05 proibido até RVT03/04 aceitos. Nenhuma alteração EPI/MEPI, produto/UI/Auto/stable, ator, desempenho físico, qualidade ou claim de execução integrada. RVI04A/RVI04 A1/A2 negativos anteriores preservados, A3 antiga intocada; P03/P04 aceites teacher-only originais preservados.
