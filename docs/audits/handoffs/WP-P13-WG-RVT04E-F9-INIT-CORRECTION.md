# Parecer independente F9 — WP-P13-WG-RVT04E-F9-INIT-CORRECTION

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Mesma sessão privada F1/F7, 75s absoluta/30s per-op/300s browser, ring9/64MiB/C256 exact; separação validator/serial scan, sem alterar RPC. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Source hashes77, proveniência A1/RVT04D, 66 fases do init real, contagens native, receipt initialized, science/training false. | CONFORME |
| 3 | Testes analíticos prévios | Sim | F6 55.862 sequências equivalentes, ordem/flags e alias todos64 tamanhos mini, contraexemplo OR antecipado; F9 reproduziu shader helper e substituição literal K70/79/90; 63 Node e26 classifier. | CONFORME |
| 4 | Confronto independente | Sim | F9 review source exato, Worker real software abertura completa dentro do prazo original; operação isolada sem teacher/optimizer, prova não extrapolada. | CONFORME |
| 5 | Ownership e expected values | Sim | Duas substituições F7 sob RVT03 PENDING e cinco fontes novas F9 sob RVT04E PENDING, prereg formal anterior, nenhum histórico/stock/schema/fixture/tolerância alterado. | CONFORME |
| 6 | CPython/Pyodide | Sim | CI literal e hardware software Worker Chromium151/Pyodide0.27.5, F1 initial identity/cleanup real, sem execução GPU física. | CONFORME |
| 7 | Versão e migração de schema | N/A público | Receipt diagnóstico separado; sessão original shape/cap/ABI pública inalterada. | N/A |
| 8 | Evidências e resultados | Sim | Literal CI rc0, run/manifest/tree/artifact exatos, init46.874ms, 21/21 buffers, 10 pipelines completos, zero qualquer treino. | CONFORME |
| 9 | Classificação experimental | Sim | Aceite de preflight de abertura, não matemática GPU integrada, ciência, qualidade, memória medida, benchmark ou promoção. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | A1 0/6 e RVT04D localização preservados; status intermediário confiável no encoder ordenado, não detector de corrupção arbitrária entre passes. A2 ainda não executada. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora da correção F7.
- Commit SHA auditado: 85754b4c8c989d65f8496357989c42ab80138546
- Tree auditada: 00af84d4850c8e42fad32b8d8ab6ba7ee571b6d3
- Base: 97a12fa7ebb2c5bbf4116086172aedb91a61809d (RVT04E plano/prereg prospectivos, 398/443/33, demais aceites históricos preservados).
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: **preflight de inicialização nativa software-only**, correção estrutural scan_split verificada na abertura em uma célula ring9; sem treino nativo/numerical claim, política/qualidade, desempenho físico, UI/Auto/produto, ator, EPI/MEPI/stable. A2 não consumida; eventual A2 exige GO separado e trace/fault harness prospectivo integral.

## Identidade e literal

Remote compare F9 exato sete mudanças somente (cinco adições F9 e duas substituições F7 autorizadas), base/commit/tree e todos blobs conferidos; árvore completa reconstruída independentemente 2.325 entradas de bf5826aa e33 overlay exatos =00af84d4850c8e42fad32b8d8ab6ba7ee571b6d3. `PROJECT_STATE.json` blob3198160454e817330760f8ed8369f8935fa9c969, unchanged 398/443/33; RVT04D accepted, RVT03/04/05/RVT04E PENDING antes deste parecer. Prereg blobd37b3cf161cd497ae0d853a1a739eef05ae7f6e8 SHA eea85549d1ff24938dde4d093fa6032c9fa88f0a92458a08aee193070145c683 já formalizado. Manifesto77 paths SHA 4135172dbb6a4e1b1ae26b2a25d9f0a7181ac94c4587a0f33ef7bae17457e34e, blob4604a7bcf53f9ebc4885c243b06c893d850a2c9a; 65 originais somente 2 digests abaixo mudam, originais65 manifesto literal blob67491204f8191fb101e21d27b334dc9a9a750a48 SHA9fb666e65d3401105b622f662b6729a4bc133bb97d78d3f5317ffc37954b02c0 e RVT04D6 manifesto6340479789ee8df72af7b6750caa91a5ccd71269 SHAda165647c6564c416346480534d53d796cbdeae9370c112beb32ecc8312df9ab inalterados (históricos no commit pinado; original manifesto não reinterpretado).

- `web/worker/optimal_webgpu_rvi_selective_train.ts` 35.194B blob95f40a290cea32495bebc4f0c8de44787c7b1ec5 SHA2bb03989fe17b28200fbfc9ed16edb8f919c82cbdaf29ce888343562e5606a99.
- `tests/unit/f7/webgpu_rvi_selective_train.test.ts`26.385B blob41486208c5024ee21a11384a7d8dc7ba5b68638a SHAbf1c14312e09ca0e826ab5173e8f53d79d7c2a9c8fc04450e87960b06106ee3c.
- `.github/workflows/wg-rvt-init-correction.yml` blob943588baeaee17d93d7b762b83cfa9cd10e93dc3 SHAb334a0727472cb40dcb1a97f485d166528a7af625e1071f905509176e0a2b15f.
- `tests/performance/webgpu_rvi_selective_train/scan_split_preflight/probe.py` blob0552b7f0e322e5799b034a5e390e18dac06682e6 SHA5fe98c68269952cd9c5b635b71e2fc72ab8735bfeb287473a3c7b58928bf0adb; `test_probe.py` blobbd083e0ba8408498db2b42fd033f1d95abba3724 SHAbee6d17d5be9a8e3b66ce5430d1d32dc9b2495736b9ae150ccc93f14b551b37e; `worker_tail.mjs` blob268a084a9d4041da6b108ae852f71c8771ba3a5a SHA353dae8817ea379005e0c3eb9ca3e7e3207ffc90977fcacd176a83fdd0fe7b08; `SOURCE_SHA256.txt` manifesto77 acima.

Literal explícita CI rc0 (e verify-release subsequente aprovou):
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/performance/webgpu_rvi_selective_train/scan_split_preflight/test_probe.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_rvi_selective_train.test.ts tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_critic.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts && npm --prefix web run build && RVT_SCAN_PREFLIGHT_RECEIPT=/tmp/wg-rvt-scan-preflight-receipt.json timeout 300s python tests/performance/webgpu_rvi_selective_train/scan_split_preflight/probe.py
```
Local F9 preflight independente governança398/443/33,437 arquivos strict Ruff e 1.982 blocos legados/141 arquivos, lint, typecheck rc0, Node63/63, pytest26/26, YAML/bash/assembled JS syntax. A1 originais nove de dez built artifact hashes permanecem exatamente, única mudança session bundle SHA19c2f744a74acca339210cbd8c0844e3ac6bc53af782e3728a902ecc17ea6e42 (novo pinado), probe assembled SHA dc0f744e942da4956715cb1c122603a299e5f84b275e6fdac65b48448918358a. Bridge12 SHA e3f65fa2d702a0cecf1e085b071ab750865d9c41f3ef669cfb309d02952b4182. F7 lifecycle double actual locked Pyodide/F1 66 phases, 21/21 buffers,1/1 device,9 modules/info,10 pipelines,7 bind,5 writes, zero trainer/dispatch/maps, classifier `initialized`; separado full u2 structural double prefixes [1280,1632,1280,1632,1280,1536], +6 validator native-shaped mock dispatch/250 total/58 maps/48 mini actual F1 2 structural commits; ambos **double**, nunca substituir gate de ciência real.

F9 importou módulos WGSL antigos do commit original e revisados, comparou para K70/79/90 byte a byte o helper `verify_meta` e scan body após somente `verify_meta(i)`→`validation_codes[i]` + fail closed código desconhecido, witness/stock regression/Adam/pack e todos21 tamanhos idênticos. F6 revisão independente 55.862 sequências abstratas equivalentes e provas todos64 comprimentos de minibatch, contraexemplo eager OR proibido (primeiro16 e posterior8 ⇒ original16, eager24). Validator escreve **cada** linha do prefixo processado, não altera sticky flags e não faz compactação ou seleção; scan serial retém ordem e prioridade de falhas, 0/8/16, unknown16, mesmas guardas/counters/plateau. Alias existente B*P*4=82.688 B, prefix S*4=6528B; reg escreve todo count*323 antes do Adam ler só esse prefixo, progress(false) inalterado. Mesmas alocações/transfer/map/submit, dois compute passes ordenados antes de um map128B. Status intermediário confiável no encoder; não alegar detecção de corrupção arbitrária que altere código0 válido entre passes ou mude metadado após validator. Future A2 old corruption injections devem ocorrer imediatamente antes de validator, novo unknown status adversary separado, exact all-row/masks/replay/quality preserved. Nenhuma prova da correção numérica nativa ainda.

## Execução real e abertura observada

Única chamada manual, run52058440593 attempt1, único job160965624996 `ring9-scan-split-opening-only`, conclusion success. Artifact17954928416 `wg-rvt-scan-preflight-52058440593-1-ring-9` ZIP2122B SHA5ba04f2847adaa0306de158e16f2497746220ee00ef11548a6e2855e571d9e47 (metadados GitHub e F9 bytes/CRC), somente status.json e receipt.json; receipt7137 B SHAa4e6ed13b52510ce0d7ed68b8c455bdfc3fae39b6fce239466a50a872c232f45. Todos source/tree/dispatch/preflight_manifest/original source/tree/manifest exatos, fixture ring9 SHA9b72770bd9505c2bbebb4c1bc2b52d32953dda452fa72b1729bbe13aa88c7bcf, builds9 originais+novo session e assembled probe pins confirmados. Release49 assets, manifest85a8fa2a19f504bdb8e546bc1b2e6178d0f9ab55b8de245de6358618505a67c4, production Worker c2720d8edd03499daeda84551d226c0421e6acc75c1bd8e91477577f2e7faf94, wheel67a8df995daf4d07e88d6121c161fa91fe484dfc2abfbdbb92c21c7d853a78a1 exatamente A1, Chromium151.0.7922.34/Pyodide0.27.5. FX initial raw/typed identity, reserve ready clock0/update0 confirmado pelo native observer; receipt scope private_software_scan_split_preflight_only, outcome initialized, opened true, localized null/reason null, status success true, **science=false, training=false**. F9 reexecutou exact classifier a partir do JSON e obteve `('initialized', None)`; 66 fases exact prefix completo, todas overDeadline false, sem tempo ampliado.

| fase | início ms | término ms |
|---|---:|---:|
| abertura |0|46.874|
| adapter/device |1|3|
| primeiro/último buffer |3.938|3.939|
| P03 modules/info/score_lanes/reducers |3.940|5.657|
| selected_vjp pipeline |5.657|45.224|
| pack_witness pipeline |45.227|45.295|
| validate_meta_rows pipeline |45.300|45.444|
| scan pipeline |45.447|46.762|
| restantes regression/adam/pack pipelines |46.765|46.871|
| conclusão após testemunho F1 |46.871|46.874|

A janela original75.000 respeitada; validação nova144ms e scan revisada1.315ms, ambos agora concluídos, em contraste à RVT04D original `scan` ainda pendente ao expirar o orçamento. Esses tempos são exclusivamente evidência de localização/abertura, não speedup de training nem benchmark físico. P03 selected_vjp continua custo majoritário39.567ms neste run. É uma demonstração concreta de superação do timeout **nessa abertura ring9** com correção prospectiva e sem alterar o prazo, não garantia universal de outros perfis ou compiladores.

Contadores nativos: 21/21 buffer alloc/destroy,1/1 device,9 módulos/9 infos,10 pipelines,7 binds,5 writes. Encoder, dispatch, copy, submit, map, range, unmap, sync_pipeline, indirect todos **zero**; proxies/sessions Python/native_errors/liveProxyAtNative0. Não houve regressão/Adam nem teacher/guard arithmetic/qualidade real executados. Nenhum raw publicado.

## Disposição

Aceite RVT04E **somente preflight**; não substitui RVT03/RVT04 gate integrado e não consome A2. A1 0/6 negativo mantém-se intacto, RVT04D localização accepted, A2 nova só após parecer prospectivo F9 do observer/negative suite/trace atualizado congelado com mesmas exact F7 blobs, seis originais u2 e todas condições anteriores; contabilidade nova +6 validator dispatch/célula u2, +82 u40, mesmas 20/286 chunks, clocks/map/copy/submit, cuidado na injeção anterior ao validator. Sem alargar prazo ou reduzir trabalho. RVT05 u40 bloqueado até RVT03/04 formalmente aceitos. Nenhuma alteração EPI/MEPI/produto/UI/Auto/stable/ator/físico. RVI04A/RVI04 históricos negativos preservados, P03/P04 aceitos teacher-only, sem reclassificação.
